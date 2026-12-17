"""MVP 3.3 email delivery store.

Tenant-scoped provider/configuration/template/branding administration plus the
outbox pipeline consumed by the background worker:

* Provider credentials are Fernet-encrypted at rest with
  ``OPSPILOT_INTEGRATION_KEY`` and never returned by any API. Ciphertext is
  decrypted only while attempting delivery.
* Enqueue resolves routing (explicit primary -> verified fallback -> platform
  fallback when allowed), renders the active template (or the built-in default)
  with safe escaping/branding, and inserts an idempotent ``email_outbox`` row
  keyed by ``(organisation_id, dedupe_key)``.
* ``claim_due_deliveries`` / ``attempt_claimed`` / ``release_claimed`` mirror
  the MVP 3.1 worker contract: ``FOR UPDATE SKIP LOCKED`` claim, fencing token,
  leases, bounded backoff and dead-lettering. Delivery happens outside any DB
  transaction; finish is a short guarded update plus attempt history.
* The platform provider is configured only from server environment settings;
  tenants can never read or create it.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from ..authz import authorize_organisation
from ..db import set_tenant_context
from ..request_context import current_request_id
from .adapters import (
    adapter_for,
    email_address_valid,
    validate_provider_config,
)
from .provider import (
    FALLBACK_POLICIES,
    MESSAGE_CATEGORIES,
    DeliveryResult,
    EmailConfigError,
    EmailProviderType,
    OutboundEmail,
    VerificationResult,
)
from .templates import (
    BRANDING_DEFAULTS,
    RenderedEmail,
    TemplateValidationError,
    default_template,
    render_email,
    sample_variables,
    validate_template,
)

READ = "email.read"
MANAGE = "email.manage"
HISTORY_READ = "email.history.read"
RETRY = "email.retry"
WORKER_READ = "worker.read"

CATEGORIES = frozenset(MESSAGE_CATEGORIES)
TENANT_PROVIDER_TYPES = frozenset(
    {
        EmailProviderType.SMTP.value,
        EmailProviderType.SENDGRID.value,
        EmailProviderType.MAILGUN.value,
        EmailProviderType.SES.value,
        EmailProviderType.BREVO.value,
        EmailProviderType.RESEND.value,
    }
)
_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


class EmailNotFound(Exception):
    """Resource does not exist in this tenant."""


class EmailConflict(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code

    @property
    def error_code(self) -> str:
        return self.code


class EmailValidationError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


# ------------------------------------------------------------------ records
@dataclass(frozen=True)
class EmailProviderRecord:
    id: UUID
    organisation_id: UUID
    name: str
    type: str
    status: str
    priority: int
    config: dict[str, Any]
    credentials_hint: str | None
    has_credentials: bool
    sender_name: str | None
    sender_address: str
    reply_to_address: str | None
    verified_at: datetime | None
    verification_error: str | None
    last_used_at: datetime | None
    created_by_member_id: UUID
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class EmailTemplateRecord:
    id: UUID
    organisation_id: UUID
    category: str
    name: str
    version: int
    subject_template: str
    html_template: str
    text_template: str
    sender_name_override: str | None
    sender_address_override: str | None
    is_active: bool
    is_system: bool
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class RoutingPolicyRecord:
    id: UUID
    organisation_id: UUID
    category: str
    primary_provider_id: UUID | None
    fallback_provider_id: UUID | None
    fallback_policy: str
    enabled: bool
    updated_by_member_id: UUID
    updated_at: datetime


@dataclass(frozen=True)
class BrandingRecord:
    organisation_id: UUID
    brand_name: str | None
    primary_color: str
    logo_url: str | None
    support_email: str | None
    updated_at: datetime


@dataclass(frozen=True)
class EmailOutboxRecord:
    id: UUID
    organisation_id: UUID
    notification_id: UUID | None
    category: str
    recipient_email: str
    recipient_name: str | None
    subject: str
    provider_id: UUID | None
    provider_type: str | None
    sender_name: str
    sender_address: str
    reply_to_address: str | None
    status: str
    attempts: int
    max_attempts: int
    next_attempt_at: datetime
    last_error: str | None
    last_response_status: int | None
    sent_at: datetime | None
    created_at: datetime
    updated_at: datetime
    dedupe_key: str | None
    template_id: UUID | None
    template_version: int | None
    routing_policy_id: UUID | None
    provider_message_id: str | None
    last_attempt_at: datetime | None
    fallback_used: bool
    fallback_reason: str | None
    lease_expires_at: datetime | None


@dataclass(frozen=True)
class EmailAttemptRecord:
    id: UUID
    outbox_id: UUID
    attempt_number: int
    provider_id: UUID | None
    provider_type: str | None
    sender_address: str
    recipient_email: str
    status: str
    error_code: str | None
    response_status: int | None
    provider_message_id: str | None
    started_at: datetime
    finished_at: datetime | None


@dataclass(frozen=True)
class ClaimedEmail:
    """An email_outbox row atomically claimed by one worker."""

    organisation_id: UUID
    outbox_id: UUID
    category: str
    recipient_email: str
    recipient_name: str | None
    subject: str
    html_body: str
    text_body: str
    attempts: int
    max_attempts: int
    claim_token: UUID
    provider_id: UUID | None
    provider_type: str | None
    sender_name: str
    sender_address: str
    reply_to_address: str | None
    routing_policy_id: UUID | None
    fallback_provider_id: UUID | None
    fallback_policy: str
    fallback_used: bool


@dataclass(frozen=True)
class WorkerHeartbeatRecord:
    worker_id: str
    status: str
    started_at: datetime | None
    last_poll_at: datetime
    last_success_at: datetime | None
    polls: int
    claimed: int
    delivered: int
    failed: int
    dead: int
    lost_lease: int
    released: int
    tenant_failures: int
    discovery_failures: int
    last_error_type: str | None


@dataclass(frozen=True)
class OperationsOverview:
    server_time: datetime
    outbox_counts: dict[str, int]
    outbox_due: int
    outbox_oldest_pending_at: datetime | None
    delivered_24h: int
    failed_24h: int
    worker_jobs_counts: dict[str, int]
    worker_jobs_by_type: dict[str, int]
    scheduled_enabled: int
    scheduled_due: int
    scheduled_by_last_status: dict[str, int]
    provider_counts: dict[str, int]
    workers: list[WorkerHeartbeatRecord]


@dataclass(frozen=True)
class PlatformProvider:
    provider_type: str
    config: dict[str, Any]
    credentials: dict[str, Any]
    sender_address: str
    sender_name: str
    reply_to_address: str | None


# -------------------------------------------------------------------- helpers
def _load_json(value: Any, default: Any = None) -> Any:
    if value is None:
        return default if default is not None else {}
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default if default is not None else {}


def _fernet():
    from cryptography.fernet import Fernet

    key = os.environ.get("OPSPILOT_INTEGRATION_KEY")
    if not key:
        raise EmailConfigError("email_credentials_key_not_configured")
    try:
        return Fernet(key.encode("utf-8"))
    except Exception:
        raise EmailConfigError("email_credentials_key_invalid") from None


def encrypt_credentials(credentials: dict[str, Any]) -> str:
    payload = json.dumps(credentials, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return _fernet().encrypt(payload).decode("utf-8")


def decrypt_credentials(ciphertext: str | None) -> dict[str, Any]:
    if not ciphertext:
        return {}
    from cryptography.fernet import InvalidToken

    try:
        raw = _fernet().decrypt(ciphertext.encode("utf-8"))
    except InvalidToken:
        raise EmailConfigError("email_credentials_undecryptable") from None
    value = _load_json(raw.decode("utf-8"))
    return value if isinstance(value, dict) else {}


def credentials_hint(provider_type: str, credentials: dict[str, Any]) -> str | None:
    if provider_type == EmailProviderType.SMTP.value:
        username = str(credentials.get("username") or "").strip()
        return f"username:{username[:80]}" if username else None
    for key_name in ("api_key", "access_key_id"):
        value = str(credentials.get(key_name) or "").strip()
        if value:
            return f"{key_name}:...{value[-4:]}" if len(value) > 4 else f"{key_name}:set"
    return None


def compute_backoff_seconds(attempts: int) -> int:
    return int(min(3600.0, 30.0 * (2 ** max(0, attempts - 1))))


def resolve_platform_provider(
    settings: Any,
) -> tuple[PlatformProvider | None, str | None]:
    """Resolve the centrally configured platform provider from settings."""
    provider_type = (getattr(settings, "email_platform_provider", None) or "").strip().lower()
    if not provider_type:
        return None, None
    if provider_type not in TENANT_PROVIDER_TYPES:
        return None, "invalid_platform_provider"
    sender_address = getattr(settings, "email_platform_sender_address", None)
    if not sender_address:
        return None, "platform_sender_not_configured"
    sender_name = getattr(settings, "email_platform_sender_name", None) or "UTS OpsPilot"
    reply_to = getattr(settings, "email_platform_reply_to_address", None) or None
    timeout = float(getattr(settings, "email_platform_timeout_seconds", 30.0))
    config: dict[str, Any] = {"timeout_seconds": timeout}
    credentials: dict[str, Any] = {}
    if provider_type == EmailProviderType.SMTP.value:
        host = getattr(settings, "smtp_host", None)
        if not host:
            return None, "platform_smtp_not_configured"
        port = int(getattr(settings, "smtp_port", 587) or 587)
        username = getattr(settings, "smtp_username", None)
        password = getattr(settings, "smtp_password", None)
        config.update(
            {
                "host": host,
                "port": port,
                "use_tls": True,
                "starttls_required": port != 465,
                "auth_mode": "login" if username else "none",
            }
        )
        if username:
            credentials = {"username": username, "password": password or ""}
    elif provider_type == EmailProviderType.SENDGRID.value:
        credentials = {"api_key": getattr(settings, "email_platform_sendgrid_api_key", None) or ""}
    elif provider_type == EmailProviderType.MAILGUN.value:
        config["domain"] = getattr(settings, "email_platform_mailgun_domain", None) or ""
        credentials = {"api_key": getattr(settings, "email_platform_mailgun_api_key", None) or ""}
    elif provider_type == EmailProviderType.BREVO.value:
        credentials = {"api_key": getattr(settings, "email_platform_brevo_api_key", None) or ""}
    elif provider_type == EmailProviderType.RESEND.value:
        credentials = {"api_key": getattr(settings, "email_platform_resend_api_key", None) or ""}
    elif provider_type == EmailProviderType.SES.value:
        config["region"] = getattr(settings, "email_platform_ses_region", None) or "us-east-1"
        credentials = {
            "access_key_id": getattr(settings, "email_platform_ses_access_key_id", None) or "",
            "secret_access_key": getattr(settings, "email_platform_ses_secret_access_key", None)
            or "",
        }
        token = getattr(settings, "email_platform_ses_session_token", None)
        if token:
            credentials["session_token"] = token
    try:
        normalized_config, normalized_credentials = validate_provider_config(
            provider_type, config, credentials, sender_address
        )
    except EmailConfigError as error:
        return None, error.code
    if reply_to is not None and not email_address_valid(reply_to):
        return None, "invalid_reply_to_address"
    return (
        PlatformProvider(
            provider_type=provider_type,
            config=normalized_config,
            credentials=normalized_credentials,
            sender_address=sender_address,
            sender_name=sender_name,
            reply_to_address=reply_to,
        ),
        None,
    )


def platform_provider_available(settings: Any) -> bool:
    provider, _ = resolve_platform_provider(settings)
    return provider is not None


# -------------------------------------------------------------------- mappers
def _provider_record(row: Any) -> EmailProviderRecord:
    return EmailProviderRecord(
        id=row["id"],
        organisation_id=row["organisation_id"],
        name=row["name"],
        type=str(row["type"]),
        status=row["status"],
        priority=int(row["priority"]),
        config=_load_json(row["config"]),
        credentials_hint=row["credentials_hint"],
        has_credentials=bool(row["credentials_enc"]),
        sender_name=row["sender_name"],
        sender_address=row["sender_address"],
        reply_to_address=row["reply_to_address"],
        verified_at=row["verified_at"],
        verification_error=row["verification_error"],
        last_used_at=row["last_used_at"],
        created_by_member_id=row["created_by_member_id"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _template_record(row: Any) -> EmailTemplateRecord:
    return EmailTemplateRecord(
        id=row["id"],
        organisation_id=row["organisation_id"],
        category=str(row["category"]),
        name=row["name"],
        version=int(row["version"]),
        subject_template=row["subject_template"],
        html_template=row["html_template"],
        text_template=row["text_template"],
        sender_name_override=row["sender_name_override"],
        sender_address_override=row["sender_address_override"],
        is_active=bool(row["is_active"]),
        is_system=bool(row["is_system"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _routing_record(row: Any) -> RoutingPolicyRecord:
    return RoutingPolicyRecord(
        id=row["id"],
        organisation_id=row["organisation_id"],
        category=str(row["category"]),
        primary_provider_id=row["primary_provider_id"],
        fallback_provider_id=row["fallback_provider_id"],
        fallback_policy=row["fallback_policy"],
        enabled=bool(row["enabled"]),
        updated_by_member_id=row["updated_by_member_id"],
        updated_at=row["updated_at"],
    )


def _branding_record(row: Any, organisation_id: UUID) -> BrandingRecord:
    if row is None:
        return BrandingRecord(
            organisation_id=organisation_id,
            brand_name=None,
            primary_color=str(BRANDING_DEFAULTS["primary_color"]),
            logo_url=None,
            support_email=None,
            updated_at=datetime.now(UTC),
        )
    return BrandingRecord(
        organisation_id=row["organisation_id"],
        brand_name=row["brand_name"],
        primary_color=row["primary_color"],
        logo_url=row["logo_url"],
        support_email=row["support_email"],
        updated_at=row["updated_at"],
    )


def _outbox_record(row: Any) -> EmailOutboxRecord:
    provider_type = row["provider_type"]
    return EmailOutboxRecord(
        id=row["id"],
        organisation_id=row["organisation_id"],
        notification_id=row["notification_id"],
        category=str(row["category"]),
        recipient_email=row["recipient_email"],
        recipient_name=row["recipient_name"],
        subject=row["subject"],
        provider_id=row["provider_id"],
        provider_type=str(provider_type) if provider_type else None,
        sender_name=row["sender_name"],
        sender_address=row["sender_address"],
        reply_to_address=row["reply_to_address"],
        status=row["status"],
        attempts=int(row["attempts"]),
        max_attempts=int(row["max_attempts"]),
        next_attempt_at=row["next_attempt_at"],
        last_error=row["last_error"],
        last_response_status=row["last_response_status"],
        sent_at=row["sent_at"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        dedupe_key=row["dedupe_key"],
        template_id=row["template_id"],
        template_version=row["template_version"],
        routing_policy_id=row["routing_policy_id"],
        provider_message_id=row["provider_message_id"],
        last_attempt_at=row["last_attempt_at"],
        fallback_used=bool(row["fallback_used"]),
        fallback_reason=row["fallback_reason"],
        lease_expires_at=row["lease_expires_at"],
    )


def _attempt_record(row: Any) -> EmailAttemptRecord:
    provider_type = row["provider_type"]
    return EmailAttemptRecord(
        id=row["id"],
        outbox_id=row["outbox_id"],
        attempt_number=int(row["attempt_number"]),
        provider_id=row["provider_id"],
        provider_type=str(provider_type) if provider_type else None,
        sender_address=row["sender_address"],
        recipient_email=row["recipient_email"],
        status=row["status"],
        error_code=row["error_code"],
        response_status=row["response_status"],
        provider_message_id=row["provider_message_id"],
        started_at=row["started_at"],
        finished_at=row["finished_at"],
    )


@dataclass(frozen=True)
class _SenderRoute:
    provider_id: UUID | None
    provider_type: str
    sender_name: str
    sender_address: str
    reply_to_address: str | None
    routing_policy_id: UUID | None


@dataclass
class _DeliveryTarget:
    provider_id: UUID | None
    db_provider_type: str
    transport_type: str
    config: dict[str, Any]
    credentials: dict[str, Any]
    sender_name: str
    sender_address: str
    reply_to_address: str | None
    credential_error: str | None = None


class EmailStore:
    """Tenant email administration, enqueueing and worker delivery pipeline."""

    def __init__(
        self,
        session_factory: sessionmaker[Session] | None = None,
        *,
        tenant_resolver: Any | None = None,
        adapter_factory: Any | None = None,
        settings_provider: Any | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._tenant_resolver = tenant_resolver
        self._adapter_factory = adapter_factory or (lambda ptype: adapter_for(ptype))
        self._settings_provider = settings_provider

    # ------------------------------------------------------------ factories
    def _settings(self):
        if self._settings_provider is not None:
            return self._settings_provider()
        from ..config import get_settings

        return get_settings()

    def _factory_for(self, account_id: UUID, organisation_id: UUID):
        if self._tenant_resolver is not None:
            return self._tenant_resolver.session_factory_for(account_id, organisation_id)
        assert self._session_factory is not None
        return self._session_factory

    def _factory_for_organisation(self, organisation_id: UUID):
        resolver = self._tenant_resolver
        if resolver is not None and not getattr(resolver, "is_shared", True):
            return resolver.session_factory_for_organisation(organisation_id)
        assert self._session_factory is not None
        return self._session_factory

    @staticmethod
    def _authorize(
        session: Session,
        *,
        account_id: UUID,
        organisation_id: UUID,
        permission: str,
    ):
        return authorize_organisation(
            session,
            account_id=account_id,
            organisation_id=organisation_id,
            permission=permission,
        )

    @staticmethod
    def _audit(
        session: Session,
        *,
        organisation_id: UUID,
        membership_id: UUID | None,
        action: str,
        entity_type: str,
        entity_id: UUID,
        details: dict[str, Any] | None = None,
    ) -> None:
        session.execute(
            text(
                "INSERT INTO audit_events "
                "  (organisation_id, actor_member_id, action, entity_type, "
                "   entity_id, request_id, details) "
                "VALUES "
                "  (:organisation_id, :actor_member_id, :action, :entity_type, "
                "   :entity_id, :request_id, CAST(:details AS jsonb))"
            ),
            {
                "organisation_id": str(organisation_id),
                "actor_member_id": str(membership_id) if membership_id else None,
                "action": action,
                "entity_type": entity_type,
                "entity_id": str(entity_id),
                "request_id": current_request_id() or uuid4().hex,
                "details": json.dumps(details or {}, separators=(",", ":")),
            },
        )

    @staticmethod
    def _org_name(session: Session, organisation_id: UUID) -> str:
        value = session.execute(
            text("SELECT name FROM organisations WHERE id = :org"),
            {"org": str(organisation_id)},
        ).scalar_one_or_none()
        return str(value or "Organisation")

    @staticmethod
    def _get_branding_row(session: Session, organisation_id: UUID) -> Any:
        return (
            session.execute(
                text("SELECT * FROM email_branding WHERE organisation_id = :org"),
                {"org": str(organisation_id)},
            )
            .mappings()
            .first()
        )

    # ------------------------------------------------------------ providers
    def list_providers(
        self, *, account_id: UUID, organisation_id: UUID
    ) -> list[EmailProviderRecord]:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=READ
            )
            rows = (
                session.execute(
                    text(
                        "SELECT * FROM email_providers WHERE organisation_id = :org "
                        "ORDER BY priority, created_at, id"
                    ),
                    {"org": str(context.organisation_id)},
                )
                .mappings()
                .all()
            )
            return [_provider_record(r) for r in rows]

    def get_provider(
        self, *, account_id: UUID, organisation_id: UUID, provider_id: UUID
    ) -> EmailProviderRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=READ
            )
            return self._require_provider(
                session,
                organisation_id=context.organisation_id,
                provider_id=provider_id,
            )

    @staticmethod
    def _require_provider(
        session: Session, *, organisation_id: UUID, provider_id: UUID
    ) -> EmailProviderRecord:
        row = (
            session.execute(
                text(
                    "SELECT * FROM email_providers WHERE organisation_id = :org AND id = :pid"
                ),
                {"org": str(organisation_id), "pid": str(provider_id)},
            )
            .mappings()
            .first()
        )
        if row is None:
            raise EmailNotFound("provider_not_found")
        return _provider_record(row)

    def create_provider(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        name: str,
        type: str,
        config: dict[str, Any] | None,
        credentials: dict[str, Any] | None,
        sender_name: str | None = None,
        sender_address: str,
        reply_to_address: str | None = None,
        priority: int = 100,
    ) -> EmailProviderRecord:
        provider_type = (type or "").strip().lower()
        if not isinstance(priority, int) or not 0 <= priority <= 1000:
            raise EmailValidationError("invalid_priority")
        if provider_type not in TENANT_PROVIDER_TYPES:
            if provider_type == EmailProviderType.PLATFORM.value:
                raise EmailValidationError("platform_provider_managed_centrally")
            raise EmailValidationError("invalid_provider_type")
        clean_name = (name or "").strip()
        if not 1 <= len(clean_name) <= 120:
            raise EmailValidationError("invalid_name")
        if not email_address_valid(sender_address):
            raise EmailValidationError("invalid_sender_address")
        if reply_to_address is not None and not email_address_valid(reply_to_address):
            raise EmailValidationError("invalid_reply_to_address")
        try:
            normalized_config, normalized_credentials = validate_provider_config(
                provider_type,
                dict(config or {}),
                dict(credentials or {}),
                sender_address,
            )
        except EmailConfigError as error:
            raise EmailValidationError(error.code) from None
        sender = (sender_name or "").strip() or None
        if sender is not None and len(sender) > 120:
            raise EmailValidationError("invalid_sender_name")
        encrypted = encrypt_credentials(normalized_credentials)
        hint = credentials_hint(provider_type, normalized_credentials)
        provider_id = uuid4()
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=MANAGE
            )
            org = context.organisation_id
            if sender is None:
                sender = self._org_name(session, org) or "Organisation"
            try:
                row = (
                    session.execute(
                        text(
                            "INSERT INTO email_providers "
                            "  (id, organisation_id, name, type, config, credentials_enc, "
                            "   credentials_hint, sender_name, sender_address, "
                            "   reply_to_address, status, priority, created_by_member_id) "
                            "VALUES "
                            "  (:id, :org, :name, CAST(:type AS email_provider_type), "
                            "   CAST(:config AS jsonb), :enc, :hint, :sender_name, "
                            "   :sender_address, :reply_to, 'configured', :priority, :member) "
                            "RETURNING *"
                        ),
                        {
                            "id": str(provider_id),
                            "org": str(org),
                            "name": clean_name,
                            "type": provider_type,
                            "config": json.dumps(normalized_config, separators=(",", ":")),
                            "enc": encrypted,
                            "hint": hint,
                            "sender_name": sender[:120],
                            "sender_address": sender_address,
                            "reply_to": reply_to_address,
                            "priority": priority,
                            "member": str(context.membership_id),
                        },
                    )
                    .mappings()
                    .one()
                )
            except IntegrityError:
                raise EmailConflict("duplicate_provider_name") from None
            self._audit(
                session,
                organisation_id=org,
                membership_id=context.membership_id,
                action="email_provider.created",
                entity_type="email_provider",
                entity_id=provider_id,
                details={"name": clean_name, "type": provider_type, "priority": priority},
            )
            return _provider_record(row)

    def update_provider(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        provider_id: UUID,
        name: str | None = None,
        config: dict[str, Any] | None = None,
        credentials: dict[str, Any] | None = None,
        sender_name: str | None = None,
        sender_address: str | None = None,
        reply_to_address: str | None = None,
        clear_reply_to: bool = False,
        priority: int | None = None,
    ) -> EmailProviderRecord:
        if priority is not None and (not isinstance(priority, int) or not 0 <= priority <= 1000):
            raise EmailValidationError("invalid_priority")
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=MANAGE
            )
            org = context.organisation_id
            existing_row = (
                session.execute(
                    text(
                        "SELECT * FROM email_providers "
                        " WHERE organisation_id = :org AND id = :pid FOR UPDATE"
                    ),
                    {"org": str(org), "pid": str(provider_id)},
                )
                .mappings()
                .first()
            )
            if existing_row is None:
                raise EmailNotFound("provider_not_found")
            existing = _provider_record(existing_row)
            new_name = existing.name if name is None else name.strip()
            if not 1 <= len(new_name) <= 120:
                raise EmailValidationError("invalid_name")
            new_sender_address = (
                existing.sender_address if sender_address is None else sender_address
            )
            if not email_address_valid(new_sender_address):
                raise EmailValidationError("invalid_sender_address")
            if clear_reply_to:
                new_reply_to = None
            elif reply_to_address is not None:
                if not email_address_valid(reply_to_address):
                    raise EmailValidationError("invalid_reply_to_address")
                new_reply_to = reply_to_address
            else:
                new_reply_to = existing.reply_to_address
            new_sender_name = existing.sender_name if sender_name is None else sender_name.strip()
            if new_sender_name is not None and len(new_sender_name) > 120:
                raise EmailValidationError("invalid_sender_name")
            new_config = existing.config if config is None else dict(config)
            if credentials is not None and not isinstance(credentials, dict):
                raise EmailValidationError("invalid_credentials")
            requires_existing = credentials is None or not (credentials or {})
            try:
                existing_credentials = (
                    decrypt_credentials(existing_row["credentials_enc"])
                    if requires_existing
                    else {}
                )
            except EmailConfigError as error:
                raise EmailValidationError(error.code) from None
            candidate_credentials = dict(existing_credentials)
            if credentials:
                candidate_credentials.update(credentials)
            try:
                normalized_config, normalized_credentials = validate_provider_config(
                    existing.type, new_config, candidate_credentials, new_sender_address
                )
            except EmailConfigError as error:
                raise EmailValidationError(error.code) from None
            encrypted = encrypt_credentials(normalized_credentials)
            hint = credentials_hint(existing.type, normalized_credentials)
            row = (
                session.execute(
                    text(
                        "UPDATE email_providers SET "
                        "  name = :name, config = CAST(:config AS jsonb), "
                        "  credentials_enc = :enc, credentials_hint = :hint, "
                        "  sender_name = :sender_name, sender_address = :sender_address, "
                        "  reply_to_address = :reply_to, priority = :priority, "
                        "  status = CASE WHEN status = 'disabled' THEN 'disabled' "
                        "               ELSE 'configured' END, "
                        "  verified_at = CASE WHEN status = 'disabled' THEN verified_at "
                        "                      ELSE NULL END, "
                        "  verification_error = NULL, updated_at = now() "
                        " WHERE organisation_id = :org AND id = :pid RETURNING *"
                    ),
                    {
                        "name": new_name,
                        "config": json.dumps(normalized_config, separators=(",", ":")),
                        "enc": encrypted,
                        "hint": hint,
                        "sender_name": new_sender_name,
                        "sender_address": new_sender_address,
                        "reply_to": new_reply_to,
                        "priority": existing.priority if priority is None else priority,
                        "org": str(org),
                        "pid": str(provider_id),
                    },
                )
                .mappings()
                .one()
            )
            self._audit(
                session,
                organisation_id=org,
                membership_id=context.membership_id,
                action="email_provider.updated",
                entity_type="email_provider",
                entity_id=provider_id,
                details={
                    "name": new_name,
                    "credentials_rotated": bool(credentials),
                    "priority": existing.priority if priority is None else priority,
                },
            )
            return _provider_record(row)

    def disable_provider(
        self, *, account_id: UUID, organisation_id: UUID, provider_id: UUID
    ) -> EmailProviderRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=MANAGE
            )
            org = context.organisation_id
            row = (
                session.execute(
                    text(
                        "UPDATE email_providers SET status = 'disabled', updated_at = now() "
                        " WHERE organisation_id = :org AND id = :pid RETURNING *"
                    ),
                    {"org": str(org), "pid": str(provider_id)},
                )
                .mappings()
                .first()
            )
            if row is None:
                raise EmailNotFound("provider_not_found")
            self._audit(
                session,
                organisation_id=org,
                membership_id=context.membership_id,
                action="email_provider.disabled",
                entity_type="email_provider",
                entity_id=provider_id,
                details={},
            )
            return _provider_record(row)

    def enable_provider(
        self, *, account_id: UUID, organisation_id: UUID, provider_id: UUID
    ) -> EmailProviderRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=MANAGE
            )
            org = context.organisation_id
            row = (
                session.execute(
                    text(
                        "UPDATE email_providers SET "
                        "  status = CASE WHEN verified_at IS NOT NULL THEN 'verified' "
                        "               ELSE 'configured' END, "
                        "  verification_error = NULL, updated_at = now() "
                        " WHERE organisation_id = :org AND id = :pid RETURNING *"
                    ),
                    {"org": str(org), "pid": str(provider_id)},
                )
                .mappings()
                .first()
            )
            if row is None:
                raise EmailNotFound("provider_not_found")
            self._audit(
                session,
                organisation_id=org,
                membership_id=context.membership_id,
                action="email_provider.enabled",
                entity_type="email_provider",
                entity_id=provider_id,
                details={},
            )
            return _provider_record(row)

    def test_send_provider(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        provider_id: UUID,
        recipient_email: str,
    ) -> tuple[EmailProviderRecord, DeliveryResult]:
        if not email_address_valid(recipient_email):
            raise EmailValidationError("invalid_recipient_email")
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=MANAGE
            )
            row = (
                session.execute(
                    text(
                        "SELECT * FROM email_providers WHERE organisation_id = :org AND id = :pid"
                    ),
                    {"org": str(context.organisation_id), "pid": str(provider_id)},
                )
                .mappings()
                .first()
            )
            if row is None:
                raise EmailNotFound("provider_not_found")
            provider = _provider_record(row)
            if provider.status == "disabled":
                raise EmailConflict("provider_disabled")
            credentials_enc = row["credentials_enc"]
        try:
            credentials = decrypt_credentials(credentials_enc)
            adapter = self._adapter_factory(provider.type)
            result = adapter.send(
                OutboundEmail(
                    recipient_email=recipient_email,
                    recipient_name="Test recipient",
                    sender_name=provider.sender_name or "Organisation",
                    sender_address=provider.sender_address,
                    reply_to_address=provider.reply_to_address,
                    subject="[OpsPilot] Test email",
                    html_body=(
                        "<p>This is a test email from OpsPilot. "
                        "No action is required.</p>"
                    ),
                    text_body=(
                        "This is a test email from OpsPilot. No action is required."
                    ),
                ),
                provider.config,
                credentials,
            )
        except EmailConfigError as error:
            result = DeliveryResult(
                delivered=False, error_code=error.code, permanent=False
            )
        except Exception:
            result = DeliveryResult(
                delivered=False, error_code="adapter_error", permanent=False
            )
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=MANAGE
            )
            org = context.organisation_id
            updated = (
                session.execute(
                    text(
                        "UPDATE email_providers SET "
                        "  last_used_at = CASE WHEN :ok THEN now() ELSE last_used_at END, "
                        "  updated_at = now() "
                        " WHERE organisation_id = :org AND id = :pid RETURNING *"
                    ),
                    {"ok": result.delivered, "org": str(org), "pid": str(provider_id)},
                )
                .mappings()
                .one()
            )
            self._audit(
                session,
                organisation_id=org,
                membership_id=context.membership_id,
                action=(
                    "email_provider.test_sent"
                    if result.delivered
                    else "email_provider.test_failed"
                ),
                entity_type="email_provider",
                entity_id=provider_id,
                details={
                    "ok": result.delivered,
                    "error_code": result.error_code,
                    "response_status": result.response_status,
                },
            )
            return _provider_record(updated), result

    def verify_provider(
        self, *, account_id: UUID, organisation_id: UUID, provider_id: UUID
    ) -> tuple[EmailProviderRecord, VerificationResult]:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=MANAGE
            )
            org = context.organisation_id
            row = (
                session.execute(
                    text(
                        "SELECT * FROM email_providers WHERE organisation_id = :org AND id = :pid"
                    ),
                    {"org": str(org), "pid": str(provider_id)},
                )
                .mappings()
                .first()
            )
            if row is None:
                raise EmailNotFound("provider_not_found")
            provider = _provider_record(row)
            credentials_enc = row["credentials_enc"]
        try:
            credentials = decrypt_credentials(credentials_enc)
            config = {**provider.config, "sender_address": provider.sender_address}
            adapter = self._adapter_factory(provider.type)
            result = adapter.verify(config, credentials)
        except EmailConfigError as error:
            result = VerificationResult(ok=False, error_code=error.code)
        except Exception:
            result = VerificationResult(ok=False, error_code="verification_failed")
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=MANAGE
            )
            org = context.organisation_id
            updated = (
                session.execute(
                    text(
                        "UPDATE email_providers SET "
                        "  status = :status, "
                        "  verified_at = CASE WHEN :ok THEN now() ELSE NULL END, "
                        "  verification_error = :error, updated_at = now() "
                        " WHERE organisation_id = :org AND id = :pid RETURNING *"
                    ),
                    {
                        "status": "verified" if result.ok else "error",
                        "ok": result.ok,
                        "error": None if result.ok else (result.error_code or "error")[:100],
                        "org": str(org),
                        "pid": str(provider_id),
                    },
                )
                .mappings()
                .one()
            )
            self._audit(
                session,
                organisation_id=org,
                membership_id=context.membership_id,
                action=(
                    "email_provider.verified"
                    if result.ok
                    else "email_provider.verification_failed"
                ),
                entity_type="email_provider",
                entity_id=provider_id,
                details={"ok": result.ok, "error_code": result.error_code},
            )
            return _provider_record(updated), result

    # -------------------------------------------------------------- routing
    def list_routing_policies(
        self, *, account_id: UUID, organisation_id: UUID
    ) -> list[RoutingPolicyRecord]:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=READ
            )
            rows = (
                session.execute(
                    text(
                        "SELECT * FROM email_routing_policies WHERE organisation_id = :org "
                        "ORDER BY category"
                    ),
                    {"org": str(context.organisation_id)},
                )
                .mappings()
                .all()
            )
            return [_routing_record(r) for r in rows]

    def upsert_routing_policy(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        category: str,
        primary_provider_id: UUID | None,
        fallback_provider_id: UUID | None = None,
        fallback_policy: str = "platform_if_available",
        enabled: bool = True,
    ) -> RoutingPolicyRecord:
        if category not in CATEGORIES:
            raise EmailValidationError("invalid_category")
        if fallback_policy not in FALLBACK_POLICIES:
            raise EmailValidationError("invalid_fallback_policy")
        if (
            primary_provider_id is not None
            and fallback_provider_id is not None
            and primary_provider_id == fallback_provider_id
        ):
            raise EmailValidationError("primary_equals_fallback")
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=MANAGE
            )
            org = context.organisation_id
            for candidate in (primary_provider_id, fallback_provider_id):
                if candidate is None:
                    continue
                exists = session.execute(
                    text(
                        "SELECT 1 FROM email_providers "
                        " WHERE organisation_id = :org AND id = :pid"
                    ),
                    {"org": str(org), "pid": str(candidate)},
                ).first()
                if exists is None:
                    raise EmailValidationError("provider_not_found")
            row = (
                session.execute(
                    text(
                        "INSERT INTO email_routing_policies "
                        "  (organisation_id, category, primary_provider_id, "
                        "   fallback_provider_id, fallback_policy, enabled, "
                        "   updated_by_member_id) "
                        "VALUES "
                        "  (:org, CAST(:category AS email_message_category), :primary, "
                        "   :fallback, :policy, :enabled, :member) "
                        "ON CONFLICT (organisation_id, category) DO UPDATE SET "
                        "  primary_provider_id = EXCLUDED.primary_provider_id, "
                        "  fallback_provider_id = EXCLUDED.fallback_provider_id, "
                        "  fallback_policy = EXCLUDED.fallback_policy, "
                        "  enabled = EXCLUDED.enabled, "
                        "  updated_by_member_id = EXCLUDED.updated_by_member_id, "
                        "  updated_at = now() "
                        "RETURNING *"
                    ),
                    {
                        "org": str(org),
                        "category": category,
                        "primary": str(primary_provider_id) if primary_provider_id else None,
                        "fallback": (
                            str(fallback_provider_id) if fallback_provider_id else None
                        ),
                        "policy": fallback_policy,
                        "enabled": enabled,
                        "member": str(context.membership_id),
                    },
                )
                .mappings()
                .one()
            )
            record = _routing_record(row)
            self._audit(
                session,
                organisation_id=org,
                membership_id=context.membership_id,
                action="email_routing.updated",
                entity_type="email_routing_policy",
                entity_id=record.id,
                details={
                    "category": category,
                    "primary_provider_id": (
                        str(primary_provider_id) if primary_provider_id else None
                    ),
                    "fallback_provider_id": (
                        str(fallback_provider_id) if fallback_provider_id else None
                    ),
                    "fallback_policy": fallback_policy,
                    "enabled": enabled,
                },
            )
            return record

    # ------------------------------------------------------------ templates
    def list_templates(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        category: str | None = None,
    ) -> list[EmailTemplateRecord]:
        if category is not None and category not in CATEGORIES:
            raise EmailValidationError("invalid_category")
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=READ
            )
            rows = (
                session.execute(
                    text(
                        "SELECT * FROM email_templates WHERE organisation_id = :org "
                        " AND (CAST(:category AS text) IS NULL OR category = "
                        "      CAST(:category AS email_message_category)) "
                        "ORDER BY category, version DESC"
                    ),
                    {"org": str(context.organisation_id), "category": category},
                )
                .mappings()
                .all()
            )
            return [_template_record(r) for r in rows]

    def get_template(
        self, *, account_id: UUID, organisation_id: UUID, template_id: UUID
    ) -> EmailTemplateRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=READ
            )
            return self._require_template(
                session, organisation_id=context.organisation_id, template_id=template_id
            )

    @staticmethod
    def _require_template(
        session: Session, *, organisation_id: UUID, template_id: UUID
    ) -> EmailTemplateRecord:
        row = (
            session.execute(
                text(
                    "SELECT * FROM email_templates WHERE organisation_id = :org AND id = :tid"
                ),
                {"org": str(organisation_id), "tid": str(template_id)},
            )
            .mappings()
            .first()
        )
        if row is None:
            raise EmailNotFound("template_not_found")
        return _template_record(row)

    def create_template(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        category: str,
        name: str,
        subject_template: str,
        html_template: str,
        text_template: str,
        sender_name_override: str | None = None,
        sender_address_override: str | None = None,
    ) -> EmailTemplateRecord:
        if category not in CATEGORIES:
            raise EmailValidationError("invalid_category")
        clean_name = (name or "").strip()
        if not 1 <= len(clean_name) <= 120:
            raise EmailValidationError("invalid_name")
        try:
            validate_template(subject_template, html_template, text_template)
        except TemplateValidationError as error:
            raise EmailValidationError(error.code) from None
        if sender_name_override is not None:
            sender_name_override = sender_name_override.strip() or None
            if sender_name_override is not None and len(sender_name_override) > 120:
                raise EmailValidationError("invalid_sender_name_override")
        if sender_address_override is not None:
            if not email_address_valid(sender_address_override):
                raise EmailValidationError("invalid_sender_address_override")
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=MANAGE
            )
            org = context.organisation_id
            session.execute(
                text(
                    "SELECT id FROM organisations WHERE id = :org FOR UPDATE"
                ),
                {"org": str(org)},
            )
            version = int(
                session.execute(
                    text(
                        "SELECT COALESCE(MAX(version), 0) + 1 FROM email_templates "
                        " WHERE organisation_id = :org AND category = "
                        " CAST(:category AS email_message_category)"
                    ),
                    {"org": str(org), "category": category},
                ).scalar_one()
            )
            session.execute(
                text(
                    "UPDATE email_templates SET is_active = false, updated_at = now() "
                    " WHERE organisation_id = :org AND category = "
                    " CAST(:category AS email_message_category) AND is_active"
                ),
                {"org": str(org), "category": category},
            )
            row = (
                session.execute(
                    text(
                        "INSERT INTO email_templates "
                        "  (organisation_id, category, name, version, subject_template, "
                        "   html_template, text_template, sender_name_override, "
                        "   sender_address_override, is_active, created_by_member_id) "
                        "VALUES "
                        "  (:org, CAST(:category AS email_message_category), :name, :version, "
                        "   :subject, :html, :text_body, :sender_name, :sender_address, "
                        "   true, :member) "
                        "RETURNING *"
                    ),
                    {
                        "org": str(org),
                        "category": category,
                        "name": clean_name,
                        "version": version,
                        "subject": subject_template.strip(),
                        "html": html_template,
                        "text_body": text_template,
                        "sender_name": sender_name_override,
                        "sender_address": sender_address_override,
                        "member": str(context.membership_id),
                    },
                )
                .mappings()
                .one()
            )
            record = _template_record(row)
            self._audit(
                session,
                organisation_id=org,
                membership_id=context.membership_id,
                action="email_template.created",
                entity_type="email_template",
                entity_id=record.id,
                details={"category": category, "version": version, "name": clean_name},
            )
            return record

    def preview_template(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        template_id: UUID,
        variables: dict[str, Any] | None = None,
    ) -> RenderedEmail:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=READ
            )
            org = context.organisation_id
            template = self._require_template(
                session, organisation_id=org, template_id=template_id
            )
            branding_row = self._get_branding_row(session, org)
            org_name = self._org_name(session, org)
        branding = dict(BRANDING_DEFAULTS)
        branding.update(
            {
                "brand_name": branding_row["brand_name"] if branding_row else None,
                "primary_color": (
                    branding_row["primary_color"]
                    if branding_row
                    else BRANDING_DEFAULTS["primary_color"]
                ),
                "logo_url": branding_row["logo_url"] if branding_row else None,
                "support_email": branding_row["support_email"] if branding_row else None,
            }
        )
        merged = sample_variables(template.category, organisation_name=org_name)
        for key, value in (variables or {}).items():
            if isinstance(key, str) and re.match(r"^[a-zA-Z0-9_]+$", key):
                if value is None or isinstance(value, (str, int, float, bool)):
                    merged[key] = "" if value is None else str(value)
        try:
            return render_email(
                subject_template=template.subject_template,
                html_template=template.html_template,
                text_template=template.text_template,
                variables=merged,
                branding=branding,
            )
        except TemplateValidationError as error:
            raise EmailValidationError(error.code) from None

    # ------------------------------------------------------------- branding
    def get_branding(self, *, account_id: UUID, organisation_id: UUID) -> BrandingRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=READ
            )
            row = self._get_branding_row(session, context.organisation_id)
            return _branding_record(row, context.organisation_id)

    def update_branding(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        brand_name: str | None = None,
        primary_color: str | None = None,
        logo_url: str | None = None,
        support_email: str | None = None,
    ) -> BrandingRecord:
        if brand_name is not None:
            brand_name = brand_name.strip() or None
            if brand_name is not None and len(brand_name) > 120:
                raise EmailValidationError("invalid_brand_name")
        if primary_color is not None and not _COLOR_RE.match(primary_color):
            raise EmailValidationError("invalid_primary_color")
        if logo_url is not None:
            if len(logo_url) > 2048 or not re.match(r"^https?://[^\s]+$", logo_url):
                raise EmailValidationError("invalid_logo_url")
        if support_email is not None and not email_address_valid(support_email):
            raise EmailValidationError("invalid_support_email")
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=MANAGE
            )
            org = context.organisation_id
            existing = self._get_branding_row(session, org)
            current = _branding_record(existing, org)
            new_brand_name = brand_name if brand_name is not None else current.brand_name
            new_color = primary_color or current.primary_color
            new_logo = logo_url if logo_url is not None else current.logo_url
            new_support = support_email if support_email is not None else current.support_email
            row = (
                session.execute(
                    text(
                        "INSERT INTO email_branding "
                        "  (organisation_id, brand_name, primary_color, logo_url, "
                        "   support_email, updated_at) "
                        "VALUES (:org, :brand, :color, :logo, :support, now()) "
                        "ON CONFLICT (organisation_id) DO UPDATE SET "
                        "  brand_name = EXCLUDED.brand_name, "
                        "  primary_color = EXCLUDED.primary_color, "
                        "  logo_url = EXCLUDED.logo_url, "
                        "  support_email = EXCLUDED.support_email, "
                        "  updated_at = now() RETURNING *"
                    ),
                    {
                        "org": str(org),
                        "brand": new_brand_name,
                        "color": new_color,
                        "logo": new_logo,
                        "support": new_support,
                    },
                )
                .mappings()
                .one()
            )
            self._audit(
                session,
                organisation_id=org,
                membership_id=context.membership_id,
                action="email_branding.updated",
                entity_type="email_branding",
                entity_id=org,
                details={"brand_name": new_brand_name},
            )
            return _branding_record(row, org)

    # ------------------------------------------------------- route resolution
    def _verified_provider_row(
        self, session: Session, *, organisation_id: UUID, provider_id: UUID | None
    ) -> Any:
        if provider_id is None:
            return None
        row = (
            session.execute(
                text(
                    "SELECT * FROM email_providers "
                    " WHERE organisation_id = :org AND id = :pid"
                ),
                {"org": str(organisation_id), "pid": str(provider_id)},
            )
            .mappings()
            .first()
        )
        if row is None or row["status"] != "verified":
            return None
        return row

    def _platform_route(
        self, organisation_id: UUID, routing_policy_id: UUID | None
    ) -> _SenderRoute | None:
        platform, _ = resolve_platform_provider(self._settings())
        if platform is None:
            return None
        return _SenderRoute(
            provider_id=None,
            provider_type=EmailProviderType.PLATFORM.value,
            sender_name=platform.sender_name,
            sender_address=platform.sender_address,
            reply_to_address=platform.reply_to_address,
            routing_policy_id=routing_policy_id,
        )

    @staticmethod
    def _provider_route(row: Any, routing_policy_id: UUID | None) -> _SenderRoute:
        return _SenderRoute(
            provider_id=row["id"],
            provider_type=str(row["type"]),
            sender_name=row["sender_name"] or "Organisation",
            sender_address=row["sender_address"],
            reply_to_address=row["reply_to_address"],
            routing_policy_id=routing_policy_id,
        )

    def _resolve_route(
        self, session: Session, *, organisation_id: UUID, category: str
    ) -> _SenderRoute:
        policy = (
            session.execute(
                text(
                    "SELECT * FROM email_routing_policies "
                    " WHERE organisation_id = :org AND category = "
                    " CAST(:category AS email_message_category)"
                ),
                {"org": str(organisation_id), "category": category},
            )
            .mappings()
            .first()
        )
        policy_id = policy["id"] if policy and policy["enabled"] else None
        if policy and policy["enabled"]:
            primary = self._verified_provider_row(
                session,
                organisation_id=organisation_id,
                provider_id=policy["primary_provider_id"],
            )
            if primary is not None:
                return self._provider_route(primary, policy_id)
            fallback = self._verified_provider_row(
                session,
                organisation_id=organisation_id,
                provider_id=policy["fallback_provider_id"],
            )
            if fallback is not None:
                return self._provider_route(fallback, policy_id)
            if policy["fallback_policy"] == "platform_if_available":
                platform_route = self._platform_route(organisation_id, policy_id)
                if platform_route is not None:
                    return platform_route
            raise EmailConflict("no_provider_available")
        first = (
            session.execute(
                text(
                    "SELECT * FROM email_providers "
                    " WHERE organisation_id = :org AND status = 'verified' "
                    " ORDER BY priority, created_at, id LIMIT 1"
                ),
                {"org": str(organisation_id)},
            )
            .mappings()
            .first()
        )
        if first is not None:
            return self._provider_route(first, None)
        platform_route = self._platform_route(organisation_id, None)
        if platform_route is not None:
            return platform_route
        raise EmailConflict("no_provider_available")

    # --------------------------------------------------------------- enqueue
    def _enqueue_in_session(
        self,
        session: Session,
        *,
        organisation_id: UUID,
        category: str,
        recipient_email: str,
        recipient_name: str | None,
        variables: dict[str, Any] | None,
        dedupe_key: str | None,
        notification_id: UUID | None = None,
        template_id: UUID | None = None,
        actor_member_id: UUID | None = None,
    ) -> tuple[UUID, bool]:
        if category not in CATEGORIES:
            raise EmailValidationError("invalid_category")
        if not email_address_valid(recipient_email):
            raise EmailValidationError("invalid_recipient_email")
        if recipient_name is not None and len(recipient_name) > 200:
            recipient_name = recipient_name[:200]
        if dedupe_key is not None:
            dedupe_key = dedupe_key.strip()[:256] or None
        template_row: Any = None
        if template_id is not None:
            template_row = (
                session.execute(
                    text(
                        "SELECT * FROM email_templates "
                        " WHERE organisation_id = :org AND id = :tid AND is_active"
                    ),
                    {"org": str(organisation_id), "tid": str(template_id)},
                )
                .mappings()
                .first()
            )
            if template_row is None:
                raise EmailNotFound("template_not_found")
            if str(template_row["category"]) != category:
                raise EmailValidationError("template_category_mismatch")
        else:
            template_row = (
                session.execute(
                    text(
                        "SELECT * FROM email_templates "
                        " WHERE organisation_id = :org AND category = "
                        " CAST(:category AS email_message_category) AND is_active "
                        " ORDER BY version DESC, created_at DESC LIMIT 1"
                    ),
                    {"org": str(organisation_id), "category": category},
                )
                .mappings()
                .first()
            )
        if template_row is not None:
            template = _template_record(template_row)
            subject_tpl = template.subject_template
            html_tpl = template.html_template
            text_tpl = template.text_template
        else:
            defaults = default_template(category)
            subject_tpl = defaults["subject"]
            html_tpl = defaults["html"]
            text_tpl = defaults["text"]

        route = self._resolve_route(
            session, organisation_id=organisation_id, category=category
        )
        sender_name = route.sender_name
        sender_address = route.sender_address
        reply_to = route.reply_to_address
        if template_row is not None:
            if template_row["sender_name_override"]:
                sender_name = str(template_row["sender_name_override"])
            if template_row["sender_address_override"]:
                sender_address = str(template_row["sender_address_override"])

        branding_row = self._get_branding_row(session, organisation_id)
        branding = dict(BRANDING_DEFAULTS)
        if branding_row is not None:
            branding.update(
                {
                    "brand_name": branding_row["brand_name"],
                    "primary_color": branding_row["primary_color"],
                    "logo_url": branding_row["logo_url"],
                    "support_email": branding_row["support_email"],
                }
            )
        org_name = self._org_name(session, organisation_id)
        merged_variables: dict[str, Any] = {
            "recipient_name": recipient_name or recipient_email,
            "recipient_email": recipient_email,
            "organisation_name": org_name,
            "category": category,
        }
        for key, value in (variables or {}).items():
            if isinstance(key, str) and re.match(r"^[a-zA-Z0-9_]+$", key):
                if value is None or isinstance(value, (str, int, float, bool)):
                    merged_variables[key] = "" if value is None else str(value)
        try:
            rendered = render_email(
                subject_template=subject_tpl,
                html_template=html_tpl,
                text_template=text_tpl,
                variables=merged_variables,
                branding=branding,
            )
        except TemplateValidationError as error:
            raise EmailValidationError(error.code) from None

        outbox_id = uuid4()
        inserted = session.execute(
            text(
                "INSERT INTO email_outbox "
                "  (id, organisation_id, notification_id, category, recipient_email, "
                "   recipient_name, subject, html_body, text_body, provider_id, "
                "   provider_type, sender_name, sender_address, reply_to_address, "
                "   status, dedupe_key, template_id, template_version, "
                "   routing_policy_id, max_attempts, next_attempt_at) "
                "VALUES "
                "  (:id, :org, :notification_id, CAST(:category AS email_message_category), "
                "   :recipient_email, :recipient_name, :subject, :html, :text_body, "
                "   :provider_id, CAST(:provider_type AS email_provider_type), "
                "   :sender_name, :sender_address, :reply_to, 'pending', :dedupe_key, "
                "   :template_id, :template_version, :routing_policy_id, 5, now()) "
                "ON CONFLICT (organisation_id, dedupe_key) "
                "  WHERE dedupe_key IS NOT NULL DO NOTHING "
                "RETURNING id"
            ),
            {
                "id": str(outbox_id),
                "org": str(organisation_id),
                "notification_id": str(notification_id) if notification_id else None,
                "category": category,
                "recipient_email": recipient_email,
                "recipient_name": recipient_name,
                "subject": rendered.subject,
                "html": rendered.html_body,
                "text_body": rendered.text_body,
                "provider_id": str(route.provider_id) if route.provider_id else None,
                "provider_type": route.provider_type,
                "sender_name": sender_name[:200],
                "sender_address": sender_address,
                "reply_to": reply_to,
                "dedupe_key": dedupe_key,
                "template_id": (
                    str(template_row["id"]) if template_row is not None else None
                ),
                "template_version": (
                    int(template_row["version"]) if template_row is not None else None
                ),
                "routing_policy_id": (
                    str(route.routing_policy_id) if route.routing_policy_id else None
                ),
            },
        ).first()
        created = inserted is not None
        if not created:
            existing_id = session.execute(
                text(
                    "SELECT id FROM email_outbox "
                    " WHERE organisation_id = :org AND dedupe_key = :dk"
                ),
                {"org": str(organisation_id), "dk": dedupe_key},
            ).scalar_one()
            return (
                existing_id if isinstance(existing_id, UUID) else UUID(str(existing_id)),
                False,
            )
        if actor_member_id is not None:
            self._audit(
                session,
                organisation_id=organisation_id,
                membership_id=actor_member_id,
                action="email.queued",
                entity_type="email_outbox",
                entity_id=outbox_id,
                details={"category": category, "dedupe_key": dedupe_key},
            )
        return outbox_id, True

    def enqueue_email(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        category: str,
        recipient_email: str,
        recipient_name: str | None = None,
        variables: dict[str, Any] | None = None,
        dedupe_key: str | None = None,
        template_id: UUID | None = None,
    ) -> tuple[EmailOutboxRecord, bool]:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=MANAGE
            )
            outbox_id, created = self._enqueue_in_session(
                session,
                organisation_id=context.organisation_id,
                category=category,
                recipient_email=recipient_email,
                recipient_name=recipient_name,
                variables=variables,
                dedupe_key=dedupe_key,
                template_id=template_id,
                actor_member_id=context.membership_id,
            )
            row = (
                session.execute(
                    text("SELECT * FROM email_outbox WHERE organisation_id = :org AND id = :id"),
                    {"org": str(context.organisation_id), "id": str(outbox_id)},
                )
                .mappings()
                .one()
            )
            return _outbox_record(row), created

    def enqueue_internal(
        self,
        session: Session,
        *,
        organisation_id: UUID,
        category: str,
        recipient_email: str,
        recipient_name: str | None = None,
        variables: dict[str, Any] | None = None,
        dedupe_key: str | None = None,
        notification_id: UUID | None = None,
        template_id: UUID | None = None,
    ) -> tuple[UUID, bool] | None:
        """Enqueue inside a caller-owned tenant transaction.

        Returns None when no verified/platform provider is available or the
        caller's template/config is invalid: transactional callers (incident
        notifications, invitations) must never fail because email is not
        configured. Unexpected database errors propagate to the caller's
        savepoint handler.
        """
        try:
            return self._enqueue_in_session(
                session,
                organisation_id=organisation_id,
                category=category,
                recipient_email=recipient_email,
                recipient_name=recipient_name,
                variables=variables,
                dedupe_key=dedupe_key,
                notification_id=notification_id,
                template_id=template_id,
            )
        except (EmailConflict, EmailValidationError, EmailNotFound):
            return None

    # ---------------------------------------------------------- outbox reads
    def list_outbox(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        status: str | None = None,
        category: str | None = None,
        provider_id: UUID | None = None,
        recipient: str | None = None,
        created_from: datetime | None = None,
        created_to: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[EmailOutboxRecord], int]:
        if status is not None and status not in {
            "pending",
            "processing",
            "delivered",
            "failed",
            "dead",
        }:
            raise EmailValidationError("invalid_status")
        if category is not None and category not in CATEGORIES:
            raise EmailValidationError("invalid_category")
        if created_from is not None and created_to is not None and created_from > created_to:
            raise EmailValidationError("invalid_date_range")
        recipient = (recipient or "").strip()[:200] or None
        limit = max(1, min(200, int(limit)))
        offset = max(0, int(offset))
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission=HISTORY_READ,
            )
            params: dict[str, Any] = {
                "org": str(context.organisation_id),
                "status": status,
                "category": category,
                "provider_id": str(provider_id) if provider_id else None,
                "recipient": (
                    "%"
                    + recipient.replace("\\", "\\\\")
                    .replace("%", "\\%")
                    .replace("_", "\\_")
                    + "%"
                    if recipient
                    else None
                ),
                "created_from": created_from,
                "created_to": created_to,
                "limit": limit,
                "offset": offset,
            }
            where = (
                "organisation_id = :org "
                "AND (CAST(:status AS text) IS NULL OR status = :status) "
                "AND (CAST(:category AS text) IS NULL OR category = "
                "     CAST(:category AS email_message_category)) "
                "AND (CAST(:provider_id AS uuid) IS NULL "
                "     OR provider_id = CAST(:provider_id AS uuid)) "
                "AND (CAST(:recipient AS text) IS NULL "
                "     OR recipient_email ILIKE :recipient ESCAPE '\\') "
                "AND (CAST(:created_from AS timestamptz) IS NULL "
                "     OR created_at >= CAST(:created_from AS timestamptz)) "
                "AND (CAST(:created_to AS timestamptz) IS NULL "
                "     OR created_at <= CAST(:created_to AS timestamptz))"
            )
            total = int(
                session.execute(
                    text(f"SELECT count(*) FROM email_outbox WHERE {where}"),
                    params,
                ).scalar_one()
            )
            rows = (
                session.execute(
                    text(
                        f"SELECT * FROM email_outbox WHERE {where} "
                        "ORDER BY created_at DESC, id DESC LIMIT :limit OFFSET :offset"
                    ),
                    params,
                )
                .mappings()
                .all()
            )
            return [_outbox_record(r) for r in rows], total

    def get_outbox(
        self, *, account_id: UUID, organisation_id: UUID, outbox_id: UUID
    ) -> tuple[EmailOutboxRecord, list[EmailAttemptRecord]]:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission=HISTORY_READ,
            )
            org = context.organisation_id
            row = (
                session.execute(
                    text("SELECT * FROM email_outbox WHERE organisation_id = :org AND id = :id"),
                    {"org": str(org), "id": str(outbox_id)},
                )
                .mappings()
                .first()
            )
            if row is None:
                raise EmailNotFound("message_not_found")
            attempts = (
                session.execute(
                    text(
                        "SELECT * FROM email_delivery_attempts "
                        " WHERE organisation_id = :org AND outbox_id = :id "
                        " ORDER BY started_at, attempt_number, id"
                    ),
                    {"org": str(org), "id": str(outbox_id)},
                )
                .mappings()
                .all()
            )
            return _outbox_record(row), [_attempt_record(a) for a in attempts]

    def retry_outbox(
        self, *, account_id: UUID, organisation_id: UUID, outbox_id: UUID
    ) -> EmailOutboxRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission=RETRY,
            )
            org = context.organisation_id
            row = (
                session.execute(
                    text(
                        "SELECT * FROM email_outbox "
                        " WHERE organisation_id = :org AND id = :id FOR UPDATE"
                    ),
                    {"org": str(org), "id": str(outbox_id)},
                )
                .mappings()
                .first()
            )
            if row is None:
                raise EmailNotFound("message_not_found")
            if row["status"] not in ("failed", "dead"):
                raise EmailConflict("message_not_retryable")
            updated = (
                session.execute(
                    text(
                        "UPDATE email_outbox SET status = 'pending', attempts = 0, "
                        "  next_attempt_at = now(), last_error = NULL, "
                        "  last_response_status = NULL, provider_message_id = NULL, "
                        "  fallback_used = false, fallback_reason = NULL, "
                        "  claimed_by = NULL, claim_token = NULL, lease_expires_at = NULL, "
                        "  updated_at = now() "
                        " WHERE organisation_id = :org AND id = :id RETURNING *"
                    ),
                    {"org": str(org), "id": str(outbox_id)},
                )
                .mappings()
                .one()
            )
            self._audit(
                session,
                organisation_id=org,
                membership_id=context.membership_id,
                action="email.retried",
                entity_type="email_outbox",
                entity_id=outbox_id,
                details={},
            )
            return _outbox_record(updated)

    # ----------------------------------------------------------- operations
    def operations_overview(
        self, *, account_id: UUID, organisation_id: UUID
    ) -> OperationsOverview:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission=WORKER_READ,
            )
            org = str(context.organisation_id)
            server_time = session.execute(text("SELECT now()")).scalar_one()

            def grouped(table: str, column: str, where: str = "") -> dict[str, int]:
                rows = session.execute(
                    text(
                        f"SELECT {column}::text AS name, count(*) AS count "
                        f"FROM {table} WHERE organisation_id = :org {where} GROUP BY 1"
                    ),
                    {"org": org},
                ).all()
                return {str(row[0]): int(row[1]) for row in rows}

            outbox_counts = {
                key: 0 for key in ("pending", "processing", "delivered", "failed", "dead")
            }
            outbox_counts.update(grouped("email_outbox", "status"))
            provider_counts = {
                key: 0 for key in ("configured", "verified", "disabled", "error")
            }
            provider_counts.update(grouped("email_providers", "status"))
            job_counts = {
                key: 0
                for key in ("pending", "processing", "completed", "failed", "dead")
            }
            job_counts.update(grouped("worker_jobs", "status"))
            by_type = grouped("worker_jobs", "job_type")
            schedule_status = {
                key: 0 for key in ("success", "partial", "failed")
            }
            schedule_status.update(
                grouped(
                    "scheduled_reports",
                    "last_run_status",
                    "AND last_run_status IS NOT NULL",
                )
            )
            outbox_totals = (
                session.execute(
                    text(
                        "SELECT "
                        "  count(*) FILTER (WHERE status IN ('pending','failed') "
                        "    AND next_attempt_at <= now()) AS due, "
                        "  min(created_at) FILTER (WHERE status IN ('pending','failed')) "
                        "    AS oldest_pending, "
                        "  count(*) FILTER (WHERE status = 'delivered' "
                        "    AND sent_at >= now() - interval '24 hours') AS delivered_24h, "
                        "  count(*) FILTER (WHERE status IN ('failed','dead') "
                        "    AND updated_at >= now() - interval '24 hours') AS failed_24h "
                        "FROM email_outbox WHERE organisation_id = :org"
                    ),
                    {"org": org},
                )
                .mappings()
                .one()
            )
            schedule_totals = (
                session.execute(
                    text(
                        "SELECT "
                        "  count(*) FILTER (WHERE enabled) AS enabled, "
                        "  count(*) FILTER (WHERE enabled AND next_run_at <= now()) AS due "
                        "FROM scheduled_reports WHERE organisation_id = :org"
                    ),
                    {"org": org},
                )
                .mappings()
                .one()
            )
            worker_rows = (
                session.execute(
                    text(
                        "SELECT * FROM worker_heartbeats WHERE organisation_id = :org "
                        "ORDER BY last_poll_at DESC, worker_id LIMIT 20"
                    ),
                    {"org": org},
                )
                .mappings()
                .all()
            )
            workers = [
                WorkerHeartbeatRecord(
                    worker_id=row["worker_id"],
                    status=row["status"],
                    started_at=row["started_at"],
                    last_poll_at=row["last_poll_at"],
                    last_success_at=row["last_success_at"],
                    polls=int(row["polls"]),
                    claimed=int(row["claimed"]),
                    delivered=int(row["delivered"]),
                    failed=int(row["failed"]),
                    dead=int(row["dead"]),
                    lost_lease=int(row["lost_lease"]),
                    released=int(row["released"]),
                    tenant_failures=int(row["tenant_failures"]),
                    discovery_failures=int(row["discovery_failures"]),
                    last_error_type=row["last_error_type"],
                )
                for row in worker_rows
            ]
            return OperationsOverview(
                server_time=server_time,
                outbox_counts=outbox_counts,
                outbox_due=int(outbox_totals["due"] or 0),
                outbox_oldest_pending_at=outbox_totals["oldest_pending"],
                delivered_24h=int(outbox_totals["delivered_24h"] or 0),
                failed_24h=int(outbox_totals["failed_24h"] or 0),
                worker_jobs_counts=job_counts,
                worker_jobs_by_type=by_type,
                scheduled_enabled=int(schedule_totals["enabled"] or 0),
                scheduled_due=int(schedule_totals["due"] or 0),
                scheduled_by_last_status=schedule_status,
                provider_counts=provider_counts,
                workers=workers,
            )

    def record_worker_heartbeat(
        self,
        *,
        organisation_id: UUID,
        worker_id: str,
        status: str = "running",
        started_at: datetime | None = None,
        last_poll_at: datetime | None = None,
        last_success_at: datetime | None = None,
        counts: dict[str, Any] | None = None,
        last_error_type: str | None = None,
    ) -> None:
        if status not in {"running", "idle", "stopped", "error"}:
            raise EmailValidationError("invalid_worker_status")
        worker_id = (worker_id or "").strip()[:128]
        if not worker_id:
            raise EmailValidationError("invalid_worker_id")
        now = datetime.now(UTC)
        counts = counts or {}
        error_type = str(last_error_type or "")[:100] or None
        with self._factory_for_organisation(organisation_id)() as session, session.begin():
            set_tenant_context(session, organisation_id)
            session.execute(
                text(
                    "INSERT INTO worker_heartbeats "
                    "  (organisation_id, worker_id, status, started_at, last_poll_at, "
                    "   last_success_at, polls, claimed, delivered, failed, dead, "
                    "   lost_lease, released, tenant_failures, discovery_failures, "
                    "   last_error_type, updated_at) "
                    "VALUES "
                    "  (:org, :worker, :status, :started, :polled, :succeeded, "
                    "   :polls, :claimed, :delivered, :failed, :dead, :lost, :released, "
                    "   :tenant_failures, :discovery_failures, :error, now()) "
                    "ON CONFLICT (organisation_id, worker_id) DO UPDATE SET "
                    "  status = EXCLUDED.status, "
                    "  started_at = COALESCE(EXCLUDED.started_at, worker_heartbeats.started_at), "
                    "  last_poll_at = EXCLUDED.last_poll_at, "
                    "  last_success_at = COALESCE(EXCLUDED.last_success_at, "
                    "    worker_heartbeats.last_success_at), "
                    "  polls = EXCLUDED.polls, claimed = EXCLUDED.claimed, "
                    "  delivered = EXCLUDED.delivered, failed = EXCLUDED.failed, "
                    "  dead = EXCLUDED.dead, lost_lease = EXCLUDED.lost_lease, "
                    "  released = EXCLUDED.released, "
                    "  tenant_failures = EXCLUDED.tenant_failures, "
                    "  discovery_failures = EXCLUDED.discovery_failures, "
                    "  last_error_type = EXCLUDED.last_error_type, updated_at = now()"
                ),
                {
                    "org": str(organisation_id),
                    "worker": worker_id,
                    "status": status,
                    "started": started_at,
                    "polled": last_poll_at or now,
                    "succeeded": last_success_at,
                    "polls": max(0, int(counts.get("polls", 0) or 0)),
                    "claimed": max(0, int(counts.get("claimed", 0) or 0)),
                    "delivered": max(0, int(counts.get("delivered", 0) or 0)),
                    "failed": max(0, int(counts.get("failed", 0) or 0)),
                    "dead": max(0, int(counts.get("dead", 0) or 0)),
                    "lost": max(0, int(counts.get("lost_lease", 0) or 0)),
                    "released": max(0, int(counts.get("released", 0) or 0)),
                    "tenant_failures": max(0, int(counts.get("tenant_failures", 0) or 0)),
                    "discovery_failures": max(
                        0, int(counts.get("discovery_failures", 0) or 0)
                    ),
                    "error": error_type,
                },
            )

    # ------------------------------------------------------------- worker API
    def claim_due_deliveries(
        self,
        *,
        organisation_id: UUID,
        worker_id: str,
        lease_seconds: int = 60,
        limit: int = 20,
    ) -> list[ClaimedEmail]:
        org = organisation_id
        with self._factory_for_organisation(org)() as session, session.begin():
            set_tenant_context(session, org)
            session.execute(
                text(
                    "UPDATE email_outbox SET status = 'dead', "
                    "claimed_by = NULL, claim_token = NULL, lease_expires_at = NULL, "
                    "last_error = 'max_attempts_exceeded', updated_at = now() "
                    "WHERE organisation_id = :org AND status = 'processing' "
                    "AND lease_expires_at <= now() AND attempts >= max_attempts"
                ),
                {"org": str(org)},
            )
            rows = (
                session.execute(
                    text(
                        "WITH due AS ("
                        "  SELECT e.id, r.fallback_provider_id, r.fallback_policy "
                        "    FROM email_outbox e "
                        "    LEFT JOIN email_routing_policies r "
                        "      ON r.organisation_id = e.organisation_id "
                        "     AND r.id = e.routing_policy_id "
                        "   WHERE e.organisation_id = :org "
                        "     AND e.attempts < e.max_attempts "
                        "     AND ((e.status IN ('pending','failed') "
                        "           AND e.next_attempt_at <= now() "
                        "           AND (e.lease_expires_at IS NULL "
                        "                OR e.lease_expires_at <= now())) "
                        "          OR (e.status = 'processing' "
                        "              AND e.lease_expires_at <= now())) "
                        "   ORDER BY e.next_attempt_at, e.created_at, e.id "
                        "   LIMIT :limit FOR UPDATE OF e SKIP LOCKED"
                        ") "
                        "UPDATE email_outbox e "
                        "SET status = 'processing', attempts = e.attempts + 1, "
                        "    claimed_by = :worker, claim_token = gen_random_uuid(), "
                        "    lease_expires_at = now() + (:lease || ' seconds')::interval, "
                        "    last_attempt_at = now(), updated_at = now() "
                        "FROM due WHERE e.id = due.id AND e.organisation_id = :org "
                        "RETURNING e.*, due.fallback_provider_id, due.fallback_policy"
                    ),
                    {
                        "org": str(org),
                        "worker": worker_id[:128],
                        "lease": str(max(1, int(lease_seconds))),
                        "limit": max(1, int(limit)),
                    },
                )
                .mappings()
                .all()
            )
            results: list[ClaimedEmail] = []
            for row in rows:
                provider_type = row["provider_type"]
                results.append(
                    ClaimedEmail(
                        organisation_id=org,
                        outbox_id=row["id"],
                        category=str(row["category"]),
                        recipient_email=row["recipient_email"],
                        recipient_name=row["recipient_name"],
                        subject=row["subject"],
                        html_body=row["html_body"],
                        text_body=row["text_body"],
                        attempts=int(row["attempts"]),
                        max_attempts=int(row["max_attempts"]),
                        claim_token=row["claim_token"],
                        provider_id=row["provider_id"],
                        provider_type=str(provider_type) if provider_type else None,
                        sender_name=row["sender_name"],
                        sender_address=row["sender_address"],
                        reply_to_address=row["reply_to_address"],
                        routing_policy_id=row["routing_policy_id"],
                        fallback_provider_id=row["fallback_provider_id"],
                        fallback_policy=row["fallback_policy"] or "fail",
                        fallback_used=bool(row["fallback_used"]),
                    )
                )
        return results

    def _tenant_target(
        self, session: Session, *, organisation_id: UUID, provider_id: UUID | None
    ) -> _DeliveryTarget | None:
        if provider_id is None:
            return None
        row = (
            session.execute(
                text(
                    "SELECT * FROM email_providers "
                    " WHERE organisation_id = :org AND id = :pid"
                ),
                {"org": str(organisation_id), "pid": str(provider_id)},
            )
            .mappings()
            .first()
        )
        if row is None or row["status"] in ("disabled", "error"):
            return None
        provider_type = str(row["type"])
        target = _DeliveryTarget(
            provider_id=row["id"],
            db_provider_type=provider_type,
            transport_type=provider_type,
            config=_load_json(row["config"]),
            credentials={},
            sender_name=row["sender_name"] or "Organisation",
            sender_address=row["sender_address"],
            reply_to_address=row["reply_to_address"],
        )
        try:
            target.credentials = decrypt_credentials(row["credentials_enc"])
        except EmailConfigError as error:
            target.credential_error = error.code
        return target

    def _platform_target(self, claimed: ClaimedEmail) -> _DeliveryTarget | None:
        platform, _ = resolve_platform_provider(self._settings())
        if platform is None:
            return None
        return _DeliveryTarget(
            provider_id=None,
            db_provider_type=EmailProviderType.PLATFORM.value,
            transport_type=platform.provider_type,
            config=platform.config,
            credentials=platform.credentials,
            sender_name=claimed.sender_name or platform.sender_name,
            sender_address=claimed.sender_address or platform.sender_address,
            reply_to_address=(
                claimed.reply_to_address
                if claimed.reply_to_address is not None
                else platform.reply_to_address
            ),
        )

    def _build_targets(
        self, *, organisation_id: UUID, claimed: ClaimedEmail
    ) -> tuple[list[_DeliveryTarget], list[str]]:
        targets: list[_DeliveryTarget] = []
        notes: list[str] = []
        with self._factory_for_organisation(organisation_id)() as session, session.begin():
            set_tenant_context(session, organisation_id)
            if claimed.provider_type == EmailProviderType.PLATFORM.value:
                primary = self._platform_target(claimed)
                if primary is not None:
                    targets.append(primary)
                else:
                    notes.append("platform_provider_unavailable")
            else:
                primary = self._tenant_target(
                    session,
                    organisation_id=organisation_id,
                    provider_id=claimed.provider_id,
                )
                if primary is not None:
                    targets.append(primary)
                else:
                    notes.append("provider_unavailable")
                if claimed.fallback_provider_id is not None:
                    fallback = self._tenant_target(
                        session,
                        organisation_id=organisation_id,
                        provider_id=claimed.fallback_provider_id,
                    )
                    if fallback is not None and all(
                        t.provider_id != fallback.provider_id for t in targets
                    ):
                        targets.append(fallback)
                    elif fallback is None:
                        notes.append("fallback_provider_unavailable")
        if (
            claimed.fallback_provider_id is None
            and claimed.fallback_policy == "platform_if_available"
            and claimed.provider_type != EmailProviderType.PLATFORM.value
        ):
            platform_target = self._platform_target(claimed)
            if platform_target is not None:
                targets.append(platform_target)
        return targets, notes

    def attempt_claimed(self, claimed: ClaimedEmail) -> str:
        """Attempt delivery for one claimed email outside any DB transaction."""
        targets, notes = self._build_targets(
            organisation_id=claimed.organisation_id, claimed=claimed
        )
        message = OutboundEmail(
            recipient_email=claimed.recipient_email,
            recipient_name=claimed.recipient_name,
            sender_name=claimed.sender_name,
            sender_address=claimed.sender_address,
            reply_to_address=claimed.reply_to_address,
            subject=claimed.subject,
            html_body=claimed.html_body,
            text_body=claimed.text_body,
        )
        started_at = datetime.now(UTC)
        attempts: list[dict[str, Any]] = []
        final_result: DeliveryResult | None = None
        used_target: _DeliveryTarget | None = None
        fallback_used = False
        fallback_reason: str | None = None
        first_error: str | None = None
        primary_target = targets[0] if targets else None
        for index, target in enumerate(targets):
            if target.credential_error:
                result = DeliveryResult(
                    delivered=False,
                    error_code=target.credential_error,
                    permanent=False,
                )
            else:
                try:
                    if target.provider_id is not None:
                        message = OutboundEmail(
                            recipient_email=claimed.recipient_email,
                            recipient_name=claimed.recipient_name,
                            sender_name=target.sender_name,
                            sender_address=target.sender_address,
                            reply_to_address=target.reply_to_address,
                            subject=claimed.subject,
                            html_body=claimed.html_body,
                            text_body=claimed.text_body,
                        )
                    adapter = self._adapter_factory(target.transport_type)
                    result = adapter.send(message, target.config, target.credentials)
                except EmailConfigError as error:
                    result = DeliveryResult(
                        delivered=False, error_code=error.code, permanent=False
                    )
                except Exception:
                    result = DeliveryResult(
                        delivered=False, error_code="adapter_error", permanent=False
                    )
            is_fallback = index > 0 or (
                primary_target is not None
                and target.provider_id != claimed.provider_id
                and target.db_provider_type == EmailProviderType.PLATFORM.value
            )
            if is_fallback and not result.delivered:
                fallback_used = True
            if is_fallback and first_error is not None and fallback_reason is None:
                fallback_reason = first_error
            attempts.append(
                {
                    "target": target,
                    "result": result,
                    "status": (
                        "delivered"
                        if result.delivered
                        else ("permanent" if result.permanent else "failed")
                    ),
                }
            )
            if result.delivered:
                used_target = target
                final_result = result
                if is_fallback:
                    fallback_used = True
                break
            if first_error is None:
                first_error = result.error_code or "delivery_failed"
            final_result = result
            if claimed.fallback_policy == "fail" and claimed.fallback_provider_id is None:
                break

        if final_result is None:
            error_code = notes[0] if notes else "no_provider_available"
            final_result = DeliveryResult(
                delivered=False, error_code=error_code, permanent=False
            )
            attempts.append(
                {
                    "target": None,
                    "result": final_result,
                    "status": "failed",
                }
            )
        delivered = bool(final_result.delivered and used_target is not None)
        permanent_failure = (not delivered) and bool(final_result.permanent)
        if not delivered and claimed.fallback_policy == "fail":
            permanent_failure = True
        org = claimed.organisation_id
        with self._factory_for_organisation(org)() as session, session.begin():
            set_tenant_context(session, org)
            if delivered and used_target is not None:
                result_update = session.execute(
                    text(
                        "UPDATE email_outbox SET status = 'delivered', "
                        "  claimed_by = NULL, claim_token = NULL, lease_expires_at = NULL, "
                        "  provider_id = :provider_id, "
                        "  provider_type = CAST(:provider_type AS email_provider_type), "
                        "  sender_name = :sender_name, sender_address = :sender_address, "
                        "  reply_to_address = :reply_to, provider_message_id = :message_id, "
                        "  last_error = NULL, last_response_status = :code, sent_at = now(), "
                        "  fallback_used = :fallback_used, fallback_reason = :fallback_reason, "
                        "  updated_at = now() "
                        " WHERE organisation_id = :org AND id = :id "
                        "   AND status = 'processing' AND claim_token = :token"
                    ),
                    {
                        "provider_id": (
                            str(used_target.provider_id)
                            if used_target.provider_id is not None
                            else None
                        ),
                        "provider_type": used_target.db_provider_type,
                        "sender_name": used_target.sender_name[:200],
                        "sender_address": used_target.sender_address,
                        "reply_to": used_target.reply_to_address,
                        "message_id": (
                            (final_result.provider_message_id or "")[:255] or None
                        ),
                        "code": final_result.response_status,
                        "fallback_used": fallback_used,
                        "fallback_reason": fallback_reason,
                        "org": str(org),
                        "id": str(claimed.outbox_id),
                        "token": str(claimed.claim_token),
                    },
                )
                outcome = "delivered"
            else:
                error_code = (final_result.error_code or "delivery_failed")[:200]
                if claimed.attempts >= claimed.max_attempts or permanent_failure:
                    new_status = "dead"
                else:
                    new_status = "failed"
                delay = (
                    final_result.retry_after_seconds
                    if final_result.retry_after_seconds is not None
                    else compute_backoff_seconds(claimed.attempts)
                )
                result_update = session.execute(
                    text(
                        "UPDATE email_outbox SET status = :new_status, "
                        "  claimed_by = NULL, claim_token = NULL, lease_expires_at = NULL, "
                        "  next_attempt_at = now() + (:delay || ' seconds')::interval, "
                        "  last_error = :error, last_response_status = :code, "
                        "  updated_at = now() "
                        " WHERE organisation_id = :org AND id = :id "
                        "   AND status = 'processing' AND claim_token = :token"
                    ),
                    {
                        "new_status": new_status,
                        "delay": str(max(1, int(delay))),
                        "error": error_code,
                        "code": final_result.response_status,
                        "org": str(org),
                        "id": str(claimed.outbox_id),
                        "token": str(claimed.claim_token),
                    },
                )
                outcome = new_status
            if int(result_update.rowcount or 0) == 0:
                return "lost_lease"
            for attempt_index, entry in enumerate(attempts):
                target = entry["target"]
                result = entry["result"]
                session.execute(
                    text(
                        "INSERT INTO email_delivery_attempts "
                        "  (organisation_id, outbox_id, attempt_number, provider_id, "
                        "   provider_type, sender_address, recipient_email, status, "
                        "   error_code, response_status, provider_message_id, "
                        "   started_at, finished_at) "
                        "VALUES "
                        "  (:org, :outbox, :number, :provider_id, "
                        "   CAST(:provider_type AS email_provider_type), "
                        "   :sender_address, :recipient_email, :status, "
                        "   :error_code, :code, :message_id, :started_at, now())"
                    ),
                    {
                        "org": str(org),
                        "outbox": str(claimed.outbox_id),
                        "number": claimed.attempts,
                        "provider_id": (
                            str(target.provider_id)
                            if target is not None and target.provider_id is not None
                            else None
                        ),
                        "provider_type": (
                            target.db_provider_type
                            if target is not None
                            else claimed.provider_type
                        ),
                        "sender_address": (
                            target.sender_address
                            if target is not None
                            else claimed.sender_address
                        ),
                        "recipient_email": claimed.recipient_email,
                        "status": entry["status"],
                        "error_code": (
                            (result.error_code or "")[:100] or None
                            if not result.delivered
                            else None
                        ),
                        "code": result.response_status,
                        "message_id": (
                            (result.provider_message_id or "")[:255] or None
                        ),
                        "started_at": started_at + timedelta(microseconds=attempt_index),
                    },
                )
            if outcome == "delivered" and used_target is not None:
                if used_target.provider_id is not None:
                    session.execute(
                        text(
                            "UPDATE email_providers SET last_used_at = now(), "
                            "  updated_at = now() "
                            " WHERE organisation_id = :org AND id = :pid"
                        ),
                        {"org": str(org), "pid": str(used_target.provider_id)},
                    )
            if (
                not delivered
                and used_target is None
                and claimed.provider_id is not None
                and final_result.error_code
                in ("authentication_failed", "invalid_sender", "missing_api_key")
            ):
                session.execute(
                    text(
                        "UPDATE email_providers SET status = 'error', "
                        "  verification_error = :code, updated_at = now() "
                        " WHERE organisation_id = :org AND id = :pid "
                        "   AND status <> 'disabled'"
                    ),
                    {
                        "org": str(org),
                        "pid": str(claimed.provider_id),
                        "code": (final_result.error_code or "")[:100],
                    },
                )
        return outcome

    def release_claimed(self, claimed: ClaimedEmail, *, defer_seconds: int = 0) -> bool:
        org = claimed.organisation_id
        with self._factory_for_organisation(org)() as session, session.begin():
            set_tenant_context(session, org)
            result = session.execute(
                text(
                    "UPDATE email_outbox SET "
                    "  status = CASE WHEN attempts <= 1 THEN 'pending' ELSE 'failed' END, "
                    "  attempts = GREATEST(attempts - 1, 0), "
                    "  claimed_by = NULL, claim_token = NULL, lease_expires_at = NULL, "
                    "  next_attempt_at = now() + (:delay || ' seconds')::interval, "
                    "  updated_at = now() "
                    " WHERE organisation_id = :org AND id = :id "
                    "   AND status = 'processing' AND claim_token = :token"
                ),
                {
                    "delay": str(max(0, int(defer_seconds))),
                    "org": str(org),
                    "id": str(claimed.outbox_id),
                    "token": str(claimed.claim_token),
                },
            )
            return int(result.rowcount or 0) == 1

    def process_due(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        limit: int = 20,
    ) -> dict[str, int]:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=MANAGE
            )
            org = context.organisation_id
        summary = {"attempted": 0, "delivered": 0, "failed": 0, "dead": 0}
        claimed_rows = self.claim_due_deliveries(
            organisation_id=org, worker_id="api-email", limit=limit
        )
        summary["attempted"] = len(claimed_rows)
        for claimed in claimed_rows:
            outcome = self.attempt_claimed(claimed)
            if outcome in summary:
                summary[outcome] += 1
        return summary

    # ------------------------------------------------------ internal helpers
    def enqueue_for_member(
        self,
        session: Session,
        *,
        organisation_id: UUID,
        member_id: UUID,
        category: str,
        event_type: str,
        variables: dict[str, Any],
        dedupe_key: str,
        notification_id: UUID | None = None,
        template_id: UUID | None = None,
    ) -> UUID | None:
        """Best-effort enqueue to a member's address inside a transaction.

        Uses a savepoint so a failure never aborts the originating incident or
        invitation transaction.
        """
        try:
            with session.begin_nested():
                recipient = (
                    session.execute(
                        text(
                            "SELECT email, display_name FROM organisation_members "
                            " WHERE organisation_id = :org AND id = :mid"
                        ),
                        {"org": str(organisation_id), "mid": str(member_id)},
                    )
                    .mappings()
                    .first()
                )
                if recipient is None or not recipient["email"]:
                    return None
                merged_vars = {"event_type": event_type, **variables}
                enqueued = self.enqueue_internal(
                    session,
                    organisation_id=organisation_id,
                    category=category,
                    recipient_email=str(recipient["email"]),
                    recipient_name=recipient["display_name"],
                    variables=merged_vars,
                    dedupe_key=dedupe_key,
                    notification_id=notification_id,
                    template_id=template_id,
                )
                return enqueued[0] if enqueued is not None else None
        except Exception:
            return None


__all__ = [
    "BrandingRecord",
    "ClaimedEmail",
    "EmailAttemptRecord",
    "EmailConfigError",
    "EmailConflict",
    "EmailNotFound",
    "EmailOutboxRecord",
    "EmailProviderRecord",
    "EmailStore",
    "EmailTemplateRecord",
    "EmailValidationError",
    "OperationsOverview",
    "PlatformProvider",
    "RoutingPolicyRecord",
    "WorkerHeartbeatRecord",
    "compute_backoff_seconds",
    "credentials_hint",
    "decrypt_credentials",
    "encrypt_credentials",
    "platform_provider_available",
    "resolve_platform_provider",
]
