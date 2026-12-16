"""MVP 2D integrations & automation store.

Tenant boundary (SEC-001/ADR-010) is unchanged: session-backed
management calls authorize server-side and run tenant-scoped SQL in
the per-tenant database. Inbound webhook ingestion has no OpsPilot
session; authority comes from a per-integration bearer token whose
SHA-256 hash is resolved through the control-plane index
(``tenant_routing``), exactly like monitoring ingestion tokens. A
caller-supplied organisation id is never authority.

Secrets: inbound tokens are stored only as SHA-256 hashes (plaintext
shown once). Outbound signing secrets are Fernet-encrypted at rest
with OPSPILOT_INTEGRATION_KEY and are never returned after creation.

Outbound delivery is an outbox: rows are enqueued inside the
originating transaction (``emit_ops_event``), then delivered by
``process_due_deliveries`` with bounded retries. Destination URLs are
SSRF-validated at configuration and again at delivery time. Residual
risk: DNS is resolved for validation and the connection then resolves
the name again (rebinding TOCTOU); documented, not hidden.

Automation rules are intentionally narrow: trigger + optional
severity/service conditions + one allowed internal action
(``create_incident`` / ``notify_admins``). Automation-sourced events
never re-trigger rules, and execution rows are unique on
(organisation, rule, dedupe_key).
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import os
import random
import secrets
import socket
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from .authz import TenantAuthorizationError, authorize_organisation
from .db import set_tenant_context
from .request_context import current_request_id
from .services_store import _apply_monitoring_incident, derive_health, hash_token

SUPPORTED_EVENTS = {
    "incident.created",
    "incident.acknowledged",
    "incident.assigned",
    "incident.severity_changed",
    "incident.resolved",
    "incident.reopened",
    "incident.closed",
    "service.health_changed",
    "integration.event",
    "monitoring.event",
}
INTEGRATION_TYPES = {"inbound_webhook", "outbound_webhook"}
INCIDENT_SEVERITIES = {"low", "medium", "high", "critical"}
EVENT_SEVERITIES = {"ok", "warning", "critical"}
TOKEN_PREFIX = "opspilot_int_"
SIGNATURE_TOLERANCE = timedelta(minutes=5)

READ = "integrations.read"
WRITE = "integrations.write"
AUTO_READ = "automations.read"
AUTO_WRITE = "automations.write"


class IntegrationsNotFound(Exception):
    """The integration/rule/delivery does not exist in this tenant."""


class IntegrationsConflict(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class IntegrationsValidationError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class IntegrationsConfigError(Exception):
    """Server configuration needed by integrations is missing (503)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class IntegrationAuthError(Exception):
    def __init__(self, code: str = "invalid_token") -> None:
        super().__init__(code)
        self.code = code


class _InboundRejected(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class IntegrationRecord:
    id: UUID
    organisation_id: UUID
    name: str
    description: str
    type: str
    status: str
    config: dict[str, Any]
    secret_hint: str | None
    has_secret: bool
    last_success_at: datetime | None
    last_failure_at: datetime | None
    last_error_code: str | None
    created_by_member_id: UUID
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class CreatedIntegration:
    record: IntegrationRecord
    secret: str | None


@dataclass(frozen=True)
class InboundDeliveryRecord:
    id: UUID
    integration_id: UUID
    provider_event_id: str
    status: str
    service_id: UUID | None
    incident_id: UUID | None
    monitoring_event_id: UUID | None
    error_code: str | None
    received_at: datetime
    processed_at: datetime | None


@dataclass(frozen=True)
class OutboundDeliveryRecord:
    id: UUID
    integration_id: UUID
    event_type: str
    dedupe_key: str
    status: str
    attempts: int
    max_attempts: int
    next_attempt_at: datetime
    last_response_status: int | None
    last_error: str | None
    delivered_at: datetime | None
    created_at: datetime
    updated_at: datetime
    # MVP 3.1 lease state (0018). claimed_by is internal worker identity
    # and is never exposed through the API.
    claimed_by: str | None = None
    lease_expires_at: datetime | None = None


@dataclass(frozen=True)
class ClaimedDelivery:
    """A delivery atomically claimed by one worker (fencing token held)."""

    organisation_id: UUID
    delivery_id: UUID
    integration_id: UUID
    event_type: str
    payload: dict[str, Any]
    attempts: int
    max_attempts: int
    claim_token: UUID
    integration_status: str
    integration_config: dict[str, Any]
    signing_secret_enc: str | None


def compute_backoff_seconds(attempts: int, *, jitter: float | None = None) -> float:
    """Bounded exponential backoff: 30s * 2^(attempts-1), capped at 3600s.

    Adds up to 20% jitter by default so fleets of workers do not retry
    in lockstep; the cap applies after jitter.
    """
    base = min(3600.0, 30.0 * (2 ** max(0, attempts - 1)))
    if jitter is None:
        jitter = random.uniform(0.0, base * 0.2)
    return min(3600.0, base + max(0.0, jitter))


def classify_http_outcome(status_code: int) -> tuple[bool, str | None, bool]:
    """Return (delivered, error_code, permanent) for an HTTP status.

    2xx delivers. Redirects and non-retryable 4xx are permanent. 408,
    425, 429 and 5xx are retryable within the bounded attempt budget.
    """
    if 200 <= status_code < 300:
        return True, None, False
    error = f"http_{status_code}"
    if 300 <= status_code < 400:
        return False, "redirect_rejected", True
    if status_code in (408, 425, 429) or status_code >= 500:
        return False, error, False
    return False, error, True


@dataclass(frozen=True)
class AutomationRuleRecord:
    id: UUID
    organisation_id: UUID
    name: str
    description: str
    trigger_event_type: str
    conditions: dict[str, Any]
    action_type: str
    action_config: dict[str, Any]
    status: str
    created_by_member_id: UUID
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class AutomationExecutionRecord:
    id: UUID
    rule_id: UUID
    trigger_event_type: str
    trigger_ref: str
    status: str
    detail: str | None
    error_code: str | None
    incident_id: UUID | None
    executed_at: datetime


@dataclass(frozen=True)
class IngestResult:
    delivery_id: UUID
    status: str
    incident_id: UUID | None
    monitoring_event_id: UUID | None


def generate_integration_token() -> str:
    return TOKEN_PREFIX + secrets.token_urlsafe(32)


def _fernet():
    from cryptography.fernet import Fernet

    key = os.environ.get("OPSPILOT_INTEGRATION_KEY")
    if not key:
        raise IntegrationsConfigError("integration_key_not_configured")
    try:
        return Fernet(key.encode("utf-8"))
    except Exception:
        raise IntegrationsConfigError("integration_key_invalid") from None


def _encrypt_secret(plaintext: str) -> str:
    return _fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def _decrypt_secret(ciphertext: str) -> str:
    from cryptography.fernet import InvalidToken

    try:
        return _fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        raise IntegrationsConfigError("integration_secret_undecryptable") from None


def _default_resolver(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    return sorted({str(info[4][0]) for info in infos})


def validate_outbound_url(
    url: str,
    *,
    allow_insecure: bool = False,
    resolver: Any = None,
) -> str:
    """Validate an outbound webhook destination, rejecting SSRF targets."""
    if not isinstance(url, str) or not url.strip() or len(url) > 2048:
        raise IntegrationsValidationError("invalid_url")
    parsed = urlsplit(url.strip())
    scheme = parsed.scheme.lower()
    if scheme != "https" and not (allow_insecure and scheme == "http"):
        raise IntegrationsValidationError("unsafe_destination")
    host = parsed.hostname
    if not host or parsed.username or parsed.password or parsed.fragment:
        raise IntegrationsValidationError("unsafe_destination")
    try:
        port = parsed.port or (443 if scheme == "https" else 80)
    except ValueError:
        raise IntegrationsValidationError("invalid_url") from None
    try:
        addresses = [str(ipaddress.ip_address(host))]
    except ValueError:
        resolve = resolver or _default_resolver
        try:
            addresses = list(resolve(host, port))
        except Exception:
            raise IntegrationsValidationError("destination_unresolvable") from None
    if not addresses:
        raise IntegrationsValidationError("destination_unresolvable")
    for value in addresses:
        try:
            ip = ipaddress.ip_address(value)
        except ValueError:
            raise IntegrationsValidationError("unsafe_destination") from None
        if not ip.is_global:
            raise IntegrationsValidationError("unsafe_destination")
    default_port = (scheme == "https" and port == 443) or (scheme == "http" and port == 80)
    netloc = host if default_port else f"{host}:{port}"
    path = parsed.path or "/"
    query = f"?{parsed.query}" if parsed.query else ""
    return f"{scheme}://{netloc}{path}{query}"


def sign_outbound(secret: str, timestamp: str, body: bytes) -> str:
    mac = hmac.new(
        secret.encode("utf-8"),
        timestamp.encode("utf-8") + b"." + body,
        hashlib.sha256,
    )
    return "sha256=" + mac.hexdigest()


def verify_inbound_signature(
    token: str,
    timestamp: str | None,
    signature: str | None,
    body: bytes,
    *,
    now: datetime | None = None,
) -> bool:
    if signature is None:
        return True
    if not timestamp:
        return False
    try:
        ts = int(timestamp)
    except ValueError:
        return False
    current = now or datetime.now(UTC)
    if abs(current - datetime.fromtimestamp(ts, UTC)) > SIGNATURE_TOLERANCE:
        return False
    expected = sign_outbound(token, timestamp, body)
    return hmac.compare_digest(expected, signature.strip().lower())


def _load_json(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except ValueError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def _integration(row: Any) -> IntegrationRecord:
    return IntegrationRecord(
        id=row["id"],
        organisation_id=row["organisation_id"],
        name=row["name"],
        description=row["description"],
        type=row["type"],
        status=row["status"],
        config=_load_json(row["config"]),
        secret_hint=row["secret_hint"],
        has_secret=bool(row["secret_hash"] or row["signing_secret_enc"]),
        last_success_at=row["last_success_at"],
        last_failure_at=row["last_failure_at"],
        last_error_code=row["last_error_code"],
        created_by_member_id=row["created_by_member_id"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _inbound(row: Any) -> InboundDeliveryRecord:
    return InboundDeliveryRecord(
        id=row["id"],
        integration_id=row["integration_id"],
        provider_event_id=row["provider_event_id"],
        status=row["status"],
        service_id=row["service_id"],
        incident_id=row["incident_id"],
        monitoring_event_id=row["monitoring_event_id"],
        error_code=row["error_code"],
        received_at=row["received_at"],
        processed_at=row["processed_at"],
    )


def _outbound(row: Any) -> OutboundDeliveryRecord:
    return OutboundDeliveryRecord(
        id=row["id"],
        integration_id=row["integration_id"],
        event_type=row["event_type"],
        dedupe_key=row["dedupe_key"],
        status=row["status"],
        attempts=row["attempts"],
        max_attempts=row["max_attempts"],
        next_attempt_at=row["next_attempt_at"],
        last_response_status=row["last_response_status"],
        last_error=row["last_error"],
        delivered_at=row["delivered_at"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        claimed_by=row["claimed_by"] if "claimed_by" in row else None,
        lease_expires_at=row["lease_expires_at"] if "lease_expires_at" in row else None,
    )


def _rule(row: Any) -> AutomationRuleRecord:
    return AutomationRuleRecord(
        id=row["id"],
        organisation_id=row["organisation_id"],
        name=row["name"],
        description=row["description"],
        trigger_event_type=row["trigger_event_type"],
        conditions=_load_json(row["conditions"]),
        action_type=row["action_type"],
        action_config=_load_json(row["action_config"]),
        status=row["status"],
        created_by_member_id=row["created_by_member_id"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _execution(row: Any) -> AutomationExecutionRecord:
    return AutomationExecutionRecord(
        id=row["id"],
        rule_id=row["rule_id"],
        trigger_event_type=row["trigger_event_type"],
        trigger_ref=row["trigger_ref"],
        status=row["status"],
        detail=row["detail"],
        error_code=row["error_code"],
        incident_id=row["incident_id"],
        executed_at=row["executed_at"],
    )


def _audit(
    session: Session,
    *,
    organisation_id: UUID,
    actor_member_id: UUID | None,
    action: str,
    entity_type: str,
    entity_id: UUID,
    details: dict[str, Any] | None = None,
) -> None:
    session.execute(
        text(
            "INSERT INTO audit_events "
            "  (organisation_id, actor_member_id, action, entity_type, "
            "   entity_id, request_id, details) VALUES "
            "  (:org,:actor,:action,:etype,:eid,:req,CAST(:details AS jsonb))"
        ),
        {
            "org": str(organisation_id),
            "actor": str(actor_member_id) if actor_member_id else None,
            "action": action,
            "etype": entity_type,
            "eid": str(entity_id),
            "req": current_request_id() or uuid4().hex,
            "details": json.dumps(details or {}, separators=(",", ":")),
        },
    )


def _translate(exc: IntegrityError) -> Exception:
    if getattr(exc.orig, "sqlstate", None) == "23505":
        return IntegrationsConflict("duplicate")
    return IntegrationsValidationError("constraint_violation")


def _allow_insecure() -> bool:
    return os.environ.get("OPSPILOT_ALLOW_INSECURE_WEBHOOK_URLS") == "1"


def _validate_outbound_config(config: dict[str, Any]) -> dict[str, Any]:
    url = config.get("url")
    if not isinstance(url, str) or not url:
        raise IntegrationsValidationError("invalid_url")
    events = config.get("events", [])
    if not isinstance(events, list) or not all(
        isinstance(e, str) and e in SUPPORTED_EVENTS for e in events
    ):
        raise IntegrationsValidationError("invalid_events")
    return {
        "url": validate_outbound_url(url, allow_insecure=_allow_insecure()),
        "events": sorted(set(events)),
    }


def _conditions_match(conditions: dict[str, Any], payload: dict[str, Any]) -> bool:
    severities = conditions.get("severity_in")
    if severities is not None:
        if not isinstance(severities, list):
            return False
        if str(payload.get("severity") or "") not in severities:
            return False
    service_id = conditions.get("service_id")
    if service_id:
        if str(payload.get("service_id") or "") != str(service_id):
            return False
    return True


def _validate_rule_inputs(
    trigger: str,
    conditions: Any,
    action: str,
    action_config: Any,
) -> tuple[dict, dict]:
    if trigger not in SUPPORTED_EVENTS:
        raise IntegrationsValidationError("invalid_trigger")
    if action not in ("create_incident", "notify_admins"):
        raise IntegrationsValidationError("invalid_action")
    if conditions is None:
        conditions = {}
    if action_config is None:
        action_config = {}
    if not isinstance(conditions, dict) or not isinstance(action_config, dict):
        raise IntegrationsValidationError("invalid_config")
    if set(conditions) - {"severity_in", "service_id"}:
        raise IntegrationsValidationError("invalid_conditions")
    severities = conditions.get("severity_in")
    if severities is not None and (
        not isinstance(severities, list) or not all(s in INCIDENT_SEVERITIES for s in severities)
    ):
        raise IntegrationsValidationError("invalid_conditions")
    if conditions.get("service_id"):
        try:
            UUID(str(conditions["service_id"]))
        except ValueError:
            raise IntegrationsValidationError("invalid_conditions") from None
    if action == "create_incident":
        severity = action_config.get("severity")
        if severity is not None and severity not in INCIDENT_SEVERITIES:
            raise IntegrationsValidationError("invalid_action_config")
        prefix = action_config.get("title_prefix", "")
        if not isinstance(prefix, str) or len(prefix) > 80:
            raise IntegrationsValidationError("invalid_action_config")
    return conditions, action_config


def emit_ops_event(
    session: Session,
    *,
    organisation_id: UUID,
    event_type: str,
    payload: dict[str, Any],
    source: str,
    dedupe_ref: str,
) -> dict[str, int]:
    """Enqueue outbound deliveries and evaluate automation rules.

    Runs in the caller's transaction. Risky sections use savepoints so
    an automation failure cannot poison the originating operation.
    Automation-sourced events still enqueue outbound deliveries but
    never re-trigger rules (loop prevention).
    """
    from .notifications_store import notify, resolve_recipients

    org = str(organisation_id)
    counts = {"outbound_enqueued": 0, "rules_executed": 0, "rules_failed": 0}
    body = json.dumps(
        {"event_type": event_type, "source": source, "payload": payload},
        separators=(",", ":"),
        default=str,
    )
    dedupe_key = f"{event_type}:{dedupe_ref}"[:256]
    try:
        with session.begin_nested():
            rows = (
                session.execute(
                    text(
                        "SELECT id, config FROM integrations "
                        "WHERE organisation_id=:org AND type='outbound_webhook' "
                        "AND status='enabled'"
                    ),
                    {"org": org},
                )
                .mappings()
                .all()
            )
            for row in rows:
                events = _load_json(row["config"]).get("events", [])
                if event_type not in events:
                    continue
                result = session.execute(
                    text(
                        "INSERT INTO outbound_deliveries "
                        "  (organisation_id, integration_id, event_type, "
                        "   payload, dedupe_key) VALUES "
                        "  (:org,:iid,:etype,CAST(:payload AS jsonb),:dedupe) "
                        "ON CONFLICT (organisation_id, integration_id, "
                        "  dedupe_key) DO NOTHING"
                    ),
                    {
                        "org": org,
                        "iid": str(row["id"]),
                        "etype": event_type,
                        "payload": body,
                        "dedupe": dedupe_key,
                    },
                )
                counts["outbound_enqueued"] += int(result.rowcount or 0)
    except Exception:
        counts["outbound_enqueued"] = 0
    if source == "automation" or event_type not in SUPPORTED_EVENTS:
        return counts
    rules = (
        session.execute(
            text(
                "SELECT * FROM automation_rules WHERE organisation_id=:org "
                "AND trigger_event_type=:etype AND status='enabled' "
                "ORDER BY created_at, id"
            ),
            {"org": org, "etype": event_type},
        )
        .mappings()
        .all()
    )
    trigger_ref = f"{event_type}:{dedupe_ref}"[:256]
    for raw in rules:
        rule = _rule(raw)
        if not _conditions_match(rule.conditions, payload):
            continue
        exec_dedupe = f"{event_type}:{dedupe_ref}"[:256]
        inserted = session.execute(
            text(
                "INSERT INTO automation_executions "
                "  (organisation_id, rule_id, trigger_event_type, "
                "   trigger_ref, dedupe_key, status, detail) VALUES "
                "  (:org,:rule,:etype,:ref,:dedupe,'failed','running') "
                "ON CONFLICT (organisation_id, rule_id, dedupe_key) "
                "DO NOTHING RETURNING id"
            ),
            {
                "org": org,
                "rule": str(rule.id),
                "etype": event_type,
                "ref": trigger_ref,
                "dedupe": exec_dedupe,
            },
        ).first()
        if inserted is None:
            continue
        execution_id = inserted[0]
        try:
            with session.begin_nested():
                incident_id: UUID | None = None
                detail = "ok"
                if rule.action_type == "notify_admins":
                    recipients = resolve_recipients(
                        session,
                        organisation_id=organisation_id,
                        roles=("owner", "admin"),
                    )
                    notify(
                        session,
                        organisation_id=organisation_id,
                        recipients=recipients,
                        category="incidents",
                        event_type="automation_notification",
                        title=f"Automation rule {rule.name} triggered",
                        message=f"{event_type} matched rule conditions.",
                        dedupe_key=f"automation:{rule.id}:{exec_dedupe}",
                    )
                elif rule.action_type == "create_incident":
                    incident_id, detail = _run_create_incident_action(
                        session,
                        organisation_id=organisation_id,
                        rule=rule,
                        payload=payload,
                        event_type=event_type,
                        dedupe_ref=dedupe_ref,
                    )
                session.execute(
                    text(
                        "UPDATE automation_executions SET status='succeeded', "
                        "detail=:detail, incident_id=:incident, "
                        "error_code=NULL "
                        "WHERE organisation_id=:org AND id=:eid"
                    ),
                    {
                        "org": org,
                        "eid": str(execution_id),
                        "detail": detail[:500],
                        "incident": str(incident_id) if incident_id else None,
                    },
                )
                counts["rules_executed"] += 1
        except Exception as exc:
            counts["rules_failed"] += 1
            code = getattr(exc, "code", None) or exc.__class__.__name__.lower()
            try:
                session.execute(
                    text(
                        "UPDATE automation_executions SET status='failed', "
                        "error_code=:code "
                        "WHERE organisation_id=:org AND id=:eid"
                    ),
                    {
                        "org": org,
                        "eid": str(execution_id),
                        "code": str(code)[:64],
                    },
                )
            except Exception:
                pass
    return counts


def _map_severity(payload: dict[str, Any]) -> str:
    raw = str(payload.get("severity") or "").lower()
    if raw in INCIDENT_SEVERITIES:
        return raw
    return {"warning": "high", "critical": "critical", "ok": "low"}.get(raw, "high")


def _run_create_incident_action(
    session: Session,
    *,
    organisation_id: UUID,
    rule: AutomationRuleRecord,
    payload: dict[str, Any],
    event_type: str,
    dedupe_ref: str,
) -> tuple[UUID, str]:
    from .incidents_store import IncidentsStore

    service_raw = payload.get("service_id")
    if not service_raw:
        raise IntegrationsValidationError("no_service_context")
    try:
        service_id = UUID(str(service_raw))
    except ValueError:
        raise IntegrationsValidationError("no_service_context") from None
    org = str(organisation_id)
    service = (
        session.execute(
            text(
                "SELECT name, status, primary_site_id FROM services "
                "WHERE organisation_id=:org AND id=:sid"
            ),
            {"org": org, "sid": str(service_id)},
        )
        .mappings()
        .first()
    )
    if service is None or service["status"] != "active":
        raise IntegrationsValidationError("invalid_service")
    severity = rule.action_config.get("severity") or _map_severity(payload)
    prefix = str(rule.action_config.get("title_prefix") or "Automation").strip()
    title = f"{prefix}: {service['name']} ({event_type})"[:200]
    store = IncidentsStore()
    record = store._insert_incident(
        session,
        organisation_id=organisation_id,
        title=title,
        description=f"Created by automation rule {rule.name} from {event_type}.",
        severity=severity,
        service_id=service_id,
        site_id=service["primary_site_id"],
        asset_id=None,
        source="automation",
        triggering_event_id=None,
        creator_member_id=rule.created_by_member_id,
        assignee_member_id=None,
    )
    store._activity(
        session,
        organisation_id=organisation_id,
        incident_id=record.id,
        actor_member_id=rule.created_by_member_id,
        action="created",
        note=f"Incident created by automation rule {rule.name}.",
        to_status="open",
        to_severity=severity,
    )
    store._audit(
        session,
        organisation_id=organisation_id,
        actor_member_id=rule.created_by_member_id,
        action="incident.created",
        incident_id=record.id,
        details={
            "reference": record.reference,
            "severity": severity,
            "source": "automation",
            "rule_id": str(rule.id),
        },
    )
    emit_ops_event(
        session,
        organisation_id=organisation_id,
        event_type="incident.created",
        payload={
            "incident_id": str(record.id),
            "reference": record.reference,
            "severity": severity,
            "status": "open",
            "service_id": str(service_id),
        },
        source="automation",
        dedupe_ref=f"automation:{rule.id}:{dedupe_ref}",
    )
    return record.id, f"created {record.reference}"


class IntegrationsStore:
    """Integration registry, webhook delivery and automation rules."""

    def __init__(
        self,
        session_factory: sessionmaker[Session] | None = None,
        *,
        tenant_resolver: Any | None = None,
        http_post: Any = None,
    ) -> None:
        self._session_factory = session_factory
        self._tenant_resolver = tenant_resolver
        self.http_post = http_post or self._default_http_post

    @staticmethod
    def _default_http_post(url: str, body: bytes, headers: dict[str, str]) -> int:
        import httpx

        response = httpx.post(
            url, content=body, headers=headers, timeout=5.0, follow_redirects=False
        )
        return int(response.status_code)

    def _factory_for(self, account_id: UUID, organisation_id: UUID):
        if self._tenant_resolver is not None:
            return self._tenant_resolver.session_factory_for(account_id, organisation_id)
        assert self._session_factory is not None
        return self._session_factory

    def _factory_for_organisation(self, organisation_id: UUID):
        """Worker factory: no account authority (mirror ingestion routing).

        Per-tenant mode resolves via the control plane (active tenants
        only, identity-verified engines); shared mode uses the legacy
        factory. Tenant context is still set per transaction (RLS).
        """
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

    # ------------------------------------------------------ token index
    def _sync_token(
        self,
        *,
        token_hash_value: str,
        organisation_id: UUID,
        integration_id: UUID,
        status: str,
    ) -> None:
        resolver = self._tenant_resolver
        if resolver is None or getattr(resolver, "is_shared", True):
            return
        resolver.sync_integration_token(
            token_hash=token_hash_value,
            organisation_id=organisation_id,
            integration_id=integration_id,
            status=status,
        )

    def _locate_by_token(self, token_hash_value: str) -> tuple[UUID, UUID] | None:
        resolver = self._tenant_resolver
        if resolver is not None and not getattr(resolver, "is_shared", True):
            return resolver.resolve_integration_token(token_hash_value)
        factory = self._session_factory
        if factory is None:
            return None
        with factory() as session, session.begin():
            row = (
                session.execute(
                    text(
                        "SELECT organisation_id, integration_id "
                        "FROM integration_token_lookup(:hash)"
                    ),
                    {"hash": token_hash_value},
                )
                .mappings()
                .first()
            )
        if row is None:
            return None
        return (
            UUID(str(row["organisation_id"])),
            UUID(str(row["integration_id"])),
        )

    def _ingestion_factory(self, organisation_id: UUID):
        resolver = self._tenant_resolver
        if resolver is not None and not getattr(resolver, "is_shared", True):
            return resolver.session_factory_for_organisation(organisation_id)
        return self._session_factory

    # ----------------------------------------------------- integrations
    def _fetch_integration(
        self, session: Session, *, organisation_id: UUID, integration_id: UUID
    ) -> Any:
        return (
            session.execute(
                text("SELECT * FROM integrations WHERE organisation_id=:org AND id=:iid"),
                {"org": str(organisation_id), "iid": str(integration_id)},
            )
            .mappings()
            .first()
        )

    def _require_integration(
        self, session: Session, *, organisation_id: UUID, integration_id: UUID
    ) -> IntegrationRecord:
        row = self._fetch_integration(
            session, organisation_id=organisation_id, integration_id=integration_id
        )
        if row is None:
            raise IntegrationsNotFound("integration_not_found")
        return _integration(row)

    def list_integrations(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        search: str | None = None,
        status: str | None = None,
        type: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[IntegrationRecord], int]:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=READ
            )
            params: dict[str, Any] = {"org": str(context.organisation_id)}
            clauses = "WHERE organisation_id=:org"
            if status:
                clauses += " AND status=:status"
                params["status"] = status
            if type:
                clauses += " AND type=:type"
                params["type"] = type
            if search:
                pattern = (
                    "%" + search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
                )
                clauses += " AND name ILIKE :search ESCAPE '\\'"
                params["search"] = pattern
            total = session.execute(
                text(f"SELECT count(*) FROM integrations {clauses}"), params
            ).scalar_one()
            rows = (
                session.execute(
                    text(
                        f"SELECT * FROM integrations {clauses} "
                        "ORDER BY created_at DESC, id DESC "
                        "LIMIT :limit OFFSET :offset"
                    ),
                    {**params, "limit": limit, "offset": offset},
                )
                .mappings()
                .all()
            )
        return [_integration(r) for r in rows], int(total)

    def get_integration(
        self, *, account_id: UUID, organisation_id: UUID, integration_id: UUID
    ) -> IntegrationRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=READ
            )
            return self._require_integration(
                session, organisation_id=context.organisation_id, integration_id=integration_id
            )

    def create_integration(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        name: str,
        description: str,
        type: str,
        config: dict[str, Any] | None,
    ) -> CreatedIntegration:
        if type not in INTEGRATION_TYPES:
            raise IntegrationsValidationError("invalid_type")
        if not name.strip() or len(name) > 120 or len(description or "") > 1000:
            raise IntegrationsValidationError("invalid_fields")
        cfg: dict[str, Any] = dict(config or {})
        secret: str | None = None
        token_hash_value: str | None = None
        hint: str | None = None
        signing_enc: str | None = None
        if type == "outbound_webhook":
            cfg = _validate_outbound_config(cfg)
            secret = secrets.token_urlsafe(32)
            signing_enc = _encrypt_secret(secret)
        else:
            secret = generate_integration_token()
            token_hash_value = hash_token(secret)
            hint = "…" + secret[-4:]
            cfg = {}
        integration_id = uuid4()
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=WRITE
            )
            org = context.organisation_id
            try:
                session.execute(
                    text(
                        "INSERT INTO integrations "
                        "  (id, organisation_id, name, description, type, "
                        "   config, secret_hash, secret_hint, "
                        "   signing_secret_enc, created_by_member_id) VALUES "
                        "  (:id,:org,:name,:desc,:type,CAST(:config AS jsonb),"
                        "   :hash,:hint,:enc,:creator)"
                    ),
                    {
                        "id": str(integration_id),
                        "org": str(org),
                        "name": name.strip(),
                        "desc": description or "",
                        "type": type,
                        "config": json.dumps(cfg),
                        "hash": token_hash_value,
                        "hint": hint,
                        "enc": signing_enc,
                        "creator": str(context.membership_id),
                    },
                )
            except IntegrityError as exc:
                raise _translate(exc) from None
            _audit(
                session,
                organisation_id=org,
                actor_member_id=context.membership_id,
                action="integration.created",
                entity_type="integration",
                entity_id=integration_id,
                details={"type": type},
            )
            record = self._require_integration(
                session, organisation_id=org, integration_id=integration_id
            )
        if token_hash_value is not None:
            self._sync_token(
                token_hash_value=token_hash_value,
                organisation_id=record.organisation_id,
                integration_id=integration_id,
                status="active",
            )
        return CreatedIntegration(record=record, secret=secret)

    def update_integration(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        integration_id: UUID,
        name: str | None,
        description: str | None,
        config: dict[str, Any] | None,
    ) -> IntegrationRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=WRITE
            )
            org = context.organisation_id
            record = self._require_integration(
                session, organisation_id=org, integration_id=integration_id
            )
            new_config = record.config
            if config is not None and record.type == "outbound_webhook":
                new_config = _validate_outbound_config({**record.config, **config})
            if name is not None and (not name.strip() or len(name) > 120):
                raise IntegrationsValidationError("invalid_fields")
            if description is not None and len(description) > 1000:
                raise IntegrationsValidationError("invalid_fields")
            session.execute(
                text(
                    "UPDATE integrations SET name=:name, description=:desc, "
                    "config=CAST(:config AS jsonb), updated_at=now() "
                    "WHERE organisation_id=:org AND id=:iid"
                ),
                {
                    "name": name.strip() if name is not None else record.name,
                    "desc": (description if description is not None else record.description),
                    "config": json.dumps(new_config),
                    "org": str(org),
                    "iid": str(integration_id),
                },
            )
            _audit(
                session,
                organisation_id=org,
                actor_member_id=context.membership_id,
                action="integration.updated",
                entity_type="integration",
                entity_id=integration_id,
            )
            return self._require_integration(
                session, organisation_id=org, integration_id=integration_id
            )

    def set_integration_status(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        integration_id: UUID,
        status: str,
    ) -> IntegrationRecord:
        if status not in ("enabled", "disabled"):
            raise IntegrationsValidationError("invalid_status")
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=WRITE
            )
            org = context.organisation_id
            self._require_integration(session, organisation_id=org, integration_id=integration_id)
            session.execute(
                text(
                    "UPDATE integrations SET status=:status, updated_at=now() "
                    "WHERE organisation_id=:org AND id=:iid"
                ),
                {"status": status, "org": str(org), "iid": str(integration_id)},
            )
            _audit(
                session,
                organisation_id=org,
                actor_member_id=context.membership_id,
                action=f"integration.{status}",
                entity_type="integration",
                entity_id=integration_id,
            )
            return self._require_integration(
                session, organisation_id=org, integration_id=integration_id
            )

    def rotate_integration_secret(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        integration_id: UUID,
    ) -> CreatedIntegration:
        old_hash: str | None = None
        new_hash: str | None = None
        secret: str
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=WRITE
            )
            org = context.organisation_id
            row = self._fetch_integration(
                session, organisation_id=org, integration_id=integration_id
            )
            if row is None:
                raise IntegrationsNotFound("integration_not_found")
            if row["type"] == "inbound_webhook":
                old_hash = row["secret_hash"]
                secret = generate_integration_token()
                new_hash = hash_token(secret)
                session.execute(
                    text(
                        "UPDATE integrations SET secret_hash=:hash, "
                        "secret_hint=:hint, updated_at=now() "
                        "WHERE organisation_id=:org AND id=:iid"
                    ),
                    {
                        "hash": new_hash,
                        "hint": "…" + secret[-4:],
                        "org": str(org),
                        "iid": str(integration_id),
                    },
                )
            else:
                secret = secrets.token_urlsafe(32)
                session.execute(
                    text(
                        "UPDATE integrations SET signing_secret_enc=:enc, "
                        "updated_at=now() "
                        "WHERE organisation_id=:org AND id=:iid"
                    ),
                    {
                        "enc": _encrypt_secret(secret),
                        "org": str(org),
                        "iid": str(integration_id),
                    },
                )
            _audit(
                session,
                organisation_id=org,
                actor_member_id=context.membership_id,
                action="integration.secret_rotated",
                entity_type="integration",
                entity_id=integration_id,
            )
            record = self._require_integration(
                session, organisation_id=org, integration_id=integration_id
            )
        if old_hash:
            self._sync_token(
                token_hash_value=old_hash,
                organisation_id=record.organisation_id,
                integration_id=integration_id,
                status="revoked",
            )
        if new_hash:
            self._sync_token(
                token_hash_value=new_hash,
                organisation_id=record.organisation_id,
                integration_id=integration_id,
                status="active",
            )
        return CreatedIntegration(record=record, secret=secret)

    # --------------------------------------------------------- deliveries
    def list_inbound_deliveries(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        integration_id: UUID | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[InboundDeliveryRecord], int]:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=READ
            )
            params: dict[str, Any] = {"org": str(context.organisation_id)}
            clauses = "WHERE organisation_id=:org"
            if integration_id:
                clauses += " AND integration_id=:iid"
                params["iid"] = str(integration_id)
            total = session.execute(
                text(f"SELECT count(*) FROM inbound_deliveries {clauses}"),
                params,
            ).scalar_one()
            rows = (
                session.execute(
                    text(
                        f"SELECT * FROM inbound_deliveries {clauses} "
                        "ORDER BY received_at DESC, id DESC "
                        "LIMIT :limit OFFSET :offset"
                    ),
                    {**params, "limit": limit, "offset": offset},
                )
                .mappings()
                .all()
            )
        return [_inbound(r) for r in rows], int(total)

    def list_outbound_deliveries(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        integration_id: UUID | None = None,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[OutboundDeliveryRecord], int]:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=READ
            )
            params: dict[str, Any] = {"org": str(context.organisation_id)}
            clauses = "WHERE organisation_id=:org"
            if integration_id:
                clauses += " AND integration_id=:iid"
                params["iid"] = str(integration_id)
            if status:
                clauses += " AND status=:status"
                params["status"] = status
            total = session.execute(
                text(f"SELECT count(*) FROM outbound_deliveries {clauses}"),
                params,
            ).scalar_one()
            rows = (
                session.execute(
                    text(
                        f"SELECT * FROM outbound_deliveries {clauses} "
                        "ORDER BY created_at DESC, id DESC "
                        "LIMIT :limit OFFSET :offset"
                    ),
                    {**params, "limit": limit, "offset": offset},
                )
                .mappings()
                .all()
            )
        return [_outbound(r) for r in rows], int(total)

    def retry_outbound_delivery(
        self, *, account_id: UUID, organisation_id: UUID, delivery_id: UUID
    ) -> OutboundDeliveryRecord:
        """Manually requeue a delivery. Dead rows reset their attempt
        budget explicitly here; delivered rows cannot be resent."""
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=WRITE
            )
            org = context.organisation_id
            row = (
                session.execute(
                    text(
                        "SELECT * FROM outbound_deliveries WHERE organisation_id=:org AND id=:did"
                    ),
                    {"org": str(org), "did": str(delivery_id)},
                )
                .mappings()
                .first()
            )
            if row is None:
                raise IntegrationsNotFound("delivery_not_found")
            if row["status"] == "delivered":
                raise IntegrationsConflict("already_delivered")
            if row["status"] == "processing":
                lease = row["lease_expires_at"] if "lease_expires_at" in row else None
                if lease is not None and lease > datetime.now(UTC):
                    raise IntegrationsConflict("delivery_in_progress")
            session.execute(
                text(
                    "UPDATE outbound_deliveries SET status='pending', "
                    "attempts=CASE WHEN status='dead' OR attempts>=max_attempts THEN 0 "
                    "ELSE attempts END, next_attempt_at=now(), "
                    "claimed_by=NULL, claim_token=NULL, lease_expires_at=NULL, "
                    "updated_at=now() "
                    "WHERE organisation_id=:org AND id=:did"
                ),
                {"org": str(org), "did": str(delivery_id)},
            )
            _audit(
                session,
                organisation_id=org,
                actor_member_id=context.membership_id,
                action="integration.delivery_retried",
                entity_type="integration",
                entity_id=row["integration_id"],
                details={"delivery_id": str(delivery_id)},
            )
            updated = (
                session.execute(
                    text(
                        "SELECT * FROM outbound_deliveries WHERE organisation_id=:org AND id=:did"
                    ),
                    {"org": str(org), "did": str(delivery_id)},
                )
                .mappings()
                .one()
            )
        return _outbound(updated)

    # ------------------------------------------------- worker claim/attempt
    def claim_due_deliveries(
        self,
        *,
        organisation_id: UUID,
        worker_id: str,
        lease_seconds: int = 60,
        limit: int = 20,
    ) -> list[ClaimedDelivery]:
        """Atomically claim due deliveries for one tenant (MVP 3.1).

        A single short transaction dead-letters expired leases whose
        attempt budget is spent, then claims rows with
        ``SELECT ... FOR UPDATE SKIP LOCKED`` so concurrent workers
        never claim the same row. Attempts are incremented at claim
        time (a crashed final attempt still counts). The claim commits
        before any network I/O. No account authority is required: in
        per-tenant mode the control-plane resolver is the authority,
        exactly as for token ingestion.
        """
        org = organisation_id
        with self._factory_for_organisation(org)() as session, session.begin():
            set_tenant_context(session, org)
            session.execute(
                text(
                    "UPDATE outbound_deliveries SET status='dead', "
                    "claimed_by=NULL, claim_token=NULL, lease_expires_at=NULL, "
                    "last_error='max_attempts_exceeded', updated_at=now() "
                    "WHERE organisation_id=:org AND status='processing' "
                    "AND lease_expires_at <= now() AND attempts >= max_attempts"
                ),
                {"org": str(org)},
            )
            claimed = (
                session.execute(
                    text(
                        "WITH due AS ("
                        "  SELECT d.id FROM outbound_deliveries d "
                        "  WHERE d.organisation_id=:org "
                        "  AND d.attempts < d.max_attempts "
                        "  AND ((d.status IN ('pending','failed') "
                        "        AND d.next_attempt_at <= now() "
                        "        AND (d.lease_expires_at IS NULL "
                        "             OR d.lease_expires_at <= now())) "
                        "       OR (d.status='processing' "
                        "           AND d.lease_expires_at <= now())) "
                        "  ORDER BY d.next_attempt_at, d.created_at, d.id "
                        "  LIMIT :limit FOR UPDATE SKIP LOCKED"
                        ") "
                        "UPDATE outbound_deliveries d "
                        "SET status='processing', attempts=d.attempts+1, "
                        "    claimed_by=:worker, claim_token=gen_random_uuid(), "
                        "    lease_expires_at=now() + (:lease || ' seconds')::interval, "
                        "    updated_at=now() "
                        "FROM due WHERE d.id=due.id AND d.organisation_id=:org "
                        "RETURNING d.id AS delivery_id, d.integration_id, "
                        "  d.event_type, d.payload, d.attempts, d.max_attempts, "
                        "  d.claim_token"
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
            results: list[ClaimedDelivery] = []
            for row in claimed:
                info = (
                    session.execute(
                        text(
                            "SELECT status, config, signing_secret_enc "
                            "FROM integrations WHERE organisation_id=:org AND id=:iid"
                        ),
                        {"org": str(org), "iid": str(row["integration_id"])},
                    )
                    .mappings()
                    .first()
                )
                if info is None:
                    continue
                results.append(
                    ClaimedDelivery(
                        organisation_id=org,
                        delivery_id=row["delivery_id"],
                        integration_id=row["integration_id"],
                        event_type=row["event_type"],
                        payload=_load_json(row["payload"]),
                        attempts=int(row["attempts"]),
                        max_attempts=int(row["max_attempts"]),
                        claim_token=row["claim_token"],
                        integration_status=str(info["status"]),
                        integration_config=_load_json(info["config"]),
                        signing_secret_enc=info["signing_secret_enc"],
                    )
                )
        return results

    def finish_claimed(
        self,
        claimed: ClaimedDelivery,
        *,
        delivered: bool,
        error: str | None,
        status_code: int | None,
        permanent: bool = False,
    ) -> str:
        """Finish a claimed delivery; only the fencing-token holder may.

        Returns delivered/failed/dead, or ``lost_lease`` when this
        worker no longer holds the claim (lease expired and another
        worker reclaimed it). Losing a lease never overwrites the new
        owner's state.
        """
        attempts = claimed.attempts
        if delivered:
            new_status = "delivered"
        elif permanent or attempts >= claimed.max_attempts:
            new_status = "dead"
        else:
            new_status = "failed"
        org = claimed.organisation_id
        with self._factory_for_organisation(org)() as session, session.begin():
            set_tenant_context(session, org)
            result = session.execute(
                text(
                    "UPDATE outbound_deliveries SET status=:status, "
                    "claimed_by=NULL, claim_token=NULL, lease_expires_at=NULL, "
                    "next_attempt_at=now() + (:delay || ' seconds')::interval, "
                    "last_response_status=:code, last_error=:error, "
                    "delivered_at=CASE WHEN :status='delivered' THEN now() "
                    "ELSE delivered_at END, updated_at=now() "
                    "WHERE organisation_id=:org AND id=:did "
                    "AND status='processing' AND claim_token=:token"
                ),
                {
                    "status": new_status,
                    "delay": str(compute_backoff_seconds(attempts)),
                    "code": status_code,
                    "error": (error or "")[:200] or None,
                    "org": str(org),
                    "did": str(claimed.delivery_id),
                    "token": str(claimed.claim_token),
                },
            )
            if int(result.rowcount or 0) == 0:
                return "lost_lease"
            session.execute(
                text(
                    "UPDATE integrations SET "
                    "last_success_at=CASE WHEN :ok THEN now() "
                    "ELSE last_success_at END, "
                    "last_failure_at=CASE WHEN :ok THEN last_failure_at "
                    "ELSE now() END, "
                    "last_error_code=CASE WHEN :ok THEN NULL ELSE :error END, "
                    "updated_at=now() WHERE organisation_id=:org AND id=:iid"
                ),
                {
                    "ok": delivered,
                    "error": (error or "")[:64] or None,
                    "org": str(org),
                    "iid": str(claimed.integration_id),
                },
            )
        return new_status if new_status in ("delivered", "dead") else "failed"

    def release_claimed(self, claimed: ClaimedDelivery, *, defer_seconds: int = 0) -> bool:
        """Release a claim without attempting delivery (not counted).

        Used for disabled integrations and graceful shutdown before an
        attempt starts: the claim-time increment is rolled back.
        Returns False when the lease was lost meanwhile.
        """
        org = claimed.organisation_id
        with self._factory_for_organisation(org)() as session, session.begin():
            set_tenant_context(session, org)
            result = session.execute(
                text(
                    "UPDATE outbound_deliveries "
                    "SET status=CASE WHEN attempts<=1 THEN 'pending' "
                    "  ELSE 'failed' END, "
                    "attempts=GREATEST(attempts-1,0), "
                    "claimed_by=NULL, claim_token=NULL, lease_expires_at=NULL, "
                    "next_attempt_at=now() + (:delay || ' seconds')::interval, "
                    "updated_at=now() "
                    "WHERE organisation_id=:org AND id=:did "
                    "AND status='processing' AND claim_token=:token"
                ),
                {
                    "delay": str(max(0, int(defer_seconds))),
                    "org": str(org),
                    "did": str(claimed.delivery_id),
                    "token": str(claimed.claim_token),
                },
            )
            return int(result.rowcount or 0) == 1

    def attempt_claimed(self, claimed: ClaimedDelivery) -> str:
        """Deliver one claimed row outside any DB transaction, then finish.

        Preserves MVP 2D behaviour: SSRF re-validation at delivery
        time, Fernet signing secret, signed body, no redirect
        following in the default transport. Exceptions from the
        transport (DNS, connect, TLS, timeout) are recorded as
        ``transport_error`` without leaking exception text, URLs or
        payloads into logs or last_error.
        """
        if claimed.integration_status != "enabled":
            self.release_claimed(claimed, defer_seconds=300)
            return "failed"
        try:
            url = validate_outbound_url(
                claimed.integration_config.get("url", ""), allow_insecure=_allow_insecure()
            )
        except IntegrationsValidationError:
            return self.finish_claimed(
                claimed,
                delivered=False,
                error="unsafe_destination",
                status_code=None,
                permanent=True,
            )
        error: str | None = None
        status_code: int | None = None
        delivered = False
        permanent = False
        secret: str | None = None
        try:
            secret = _decrypt_secret(str(claimed.signing_secret_enc))
        except IntegrationsConfigError:
            error = "signing_key_unavailable"
        if secret is not None:
            body = json.dumps(
                {
                    "delivery_id": str(claimed.delivery_id),
                    "event_type": claimed.event_type,
                    "payload": claimed.payload,
                },
                separators=(",", ":"),
                default=str,
            ).encode("utf-8")
            timestamp = str(int(datetime.now(UTC).timestamp()))
            headers = {
                "Content-Type": "application/json",
                "X-OpsPilot-Delivery-Id": str(claimed.delivery_id),
                "X-OpsPilot-Event-Type": claimed.event_type,
                "X-OpsPilot-Timestamp": timestamp,
                "X-OpsPilot-Signature": sign_outbound(secret, timestamp, body),
            }
            try:
                status_code = int(self.http_post(url, body, headers))
            except Exception:
                error = "transport_error"
            else:
                delivered, error, permanent = classify_http_outcome(status_code)
        return self.finish_claimed(
            claimed,
            delivered=delivered,
            error=error,
            status_code=status_code,
            permanent=permanent,
        )

    def process_due_deliveries(
        self, *, account_id: UUID, organisation_id: UUID, limit: int = 20
    ) -> dict[str, int]:
        """Attempt due outbound deliveries for one tenant (bounded).

        Authorizes as before, then uses the same atomic claim path as
        the background worker so the manual action and the worker
        cannot double-deliver.
        """
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=WRITE
            )
            org = context.organisation_id
        summary = {"attempted": 0, "delivered": 0, "failed": 0, "dead": 0}
        claimed_rows = self.claim_due_deliveries(
            organisation_id=org, worker_id="api-process", limit=limit
        )
        summary["attempted"] = len(claimed_rows)
        for claimed in claimed_rows:
            outcome = self.attempt_claimed(claimed)
            if outcome in summary:
                summary[outcome] += 1
        return summary

    # ------------------------------------------------------ inbound ingest
    def ingest_inbound(
        self,
        *,
        token: str | None,
        raw_body: bytes,
        signature: str | None,
        timestamp: str | None,
        payload: Any,
    ) -> IngestResult:
        if not token or not token.startswith(TOKEN_PREFIX):
            raise IntegrationAuthError("invalid_token")
        token_hash_value = hash_token(token)
        located = self._locate_by_token(token_hash_value)
        if located is None:
            raise IntegrationAuthError("invalid_token")
        organisation_id, integration_id = located
        if not verify_inbound_signature(token, timestamp, signature, raw_body):
            raise IntegrationAuthError("invalid_signature")
        payload_hash = hashlib.sha256(raw_body).hexdigest()
        provider_hint = "unknown:" + payload_hash[:16]
        if isinstance(payload, dict):
            candidate = payload.get("source_event_id")
            if isinstance(candidate, str) and candidate.strip():
                provider_hint = candidate.strip()[:128]
        if not isinstance(payload, dict):
            self._record_rejected(
                organisation_id=organisation_id,
                integration_id=integration_id,
                provider_event_id=provider_hint,
                payload_hash=payload_hash,
                error_code="invalid_payload",
            )
            raise _InboundRejected("invalid_payload")
        try:
            normalized = self._validate_inbound_payload(payload)
        except IntegrationsValidationError as exc:
            self._record_rejected(
                organisation_id=organisation_id,
                integration_id=integration_id,
                provider_event_id=provider_hint,
                payload_hash=payload_hash,
                error_code=exc.code,
            )
            raise _InboundRejected(exc.code) from None
        factory = self._ingestion_factory(organisation_id)
        if factory is None:
            raise IntegrationAuthError("invalid_token")
        try:
            with factory() as session, session.begin():
                set_tenant_context(session, organisation_id)
                org_row = (
                    session.execute(
                        text("SELECT status FROM organisations WHERE id=:org"),
                        {"org": str(organisation_id)},
                    )
                    .mappings()
                    .first()
                )
                if org_row is None or org_row["status"] != "active":
                    raise IntegrationAuthError("tenant_inactive")
                integration = (
                    session.execute(
                        text("SELECT * FROM integrations WHERE organisation_id=:org AND id=:iid"),
                        {"org": str(organisation_id), "iid": str(integration_id)},
                    )
                    .mappings()
                    .first()
                )
                if (
                    integration is None
                    or integration["status"] != "enabled"
                    or integration["type"] != "inbound_webhook"
                    or not hmac.compare_digest(str(integration["secret_hash"]), token_hash_value)
                ):
                    raise IntegrationAuthError("invalid_token")
                existing = (
                    session.execute(
                        text(
                            "SELECT * FROM inbound_deliveries "
                            "WHERE organisation_id=:org AND integration_id=:iid "
                            "AND dedupe_key=:dedupe"
                        ),
                        {
                            "org": str(organisation_id),
                            "iid": str(integration_id),
                            "dedupe": normalized["source_event_id"],
                        },
                    )
                    .mappings()
                    .first()
                )
                if existing is not None:
                    session.execute(
                        text(
                            "INSERT INTO inbound_deliveries "
                            "  (organisation_id, integration_id, "
                            "   provider_event_id, dedupe_key, payload_hash, "
                            "   status, error_code) VALUES "
                            "  (:org,:iid,:provider,:dedupe,:hash,"
                            "   'duplicate','duplicate_delivery') "
                            "ON CONFLICT (organisation_id, integration_id, "
                            "  dedupe_key) DO NOTHING"
                        ),
                        {
                            "org": str(organisation_id),
                            "iid": str(integration_id),
                            "provider": normalized["source_event_id"],
                            "dedupe": f"{normalized['source_event_id']}#dup:{payload_hash[:8]}",
                            "hash": payload_hash,
                        },
                    )
                    return IngestResult(
                        delivery_id=existing["id"],
                        status="duplicate",
                        incident_id=existing["incident_id"],
                        monitoring_event_id=existing["monitoring_event_id"],
                    )
                service = self._resolve_service(
                    session, organisation_id=organisation_id, service_ref=normalized["service_ref"]
                )
                if service is None or service["status"] != "active":
                    self._insert_inbound_row(
                        session,
                        organisation_id=organisation_id,
                        integration_id=integration_id,
                        normalized=normalized,
                        payload_hash=payload_hash,
                        status="rejected",
                        error_code="service_inactive",
                    )
                    raise _InboundRejected("service_inactive")
                service_id = service["id"]
                asset_id = normalized["asset_id"]
                if asset_id is not None:
                    linked = session.execute(
                        text(
                            "SELECT asset_id FROM service_assets "
                            "WHERE organisation_id=:org AND service_id=:sid "
                            "AND asset_id=:aid"
                        ),
                        {
                            "org": str(organisation_id),
                            "sid": str(service_id),
                            "aid": str(asset_id),
                        },
                    ).first()
                    if linked is None:
                        self._insert_inbound_row(
                            session,
                            organisation_id=organisation_id,
                            integration_id=integration_id,
                            normalized=normalized,
                            payload_hash=payload_hash,
                            status="rejected",
                            error_code="invalid_asset",
                            service_id=service_id,
                        )
                        raise _InboundRejected("invalid_asset")
                event_row = (
                    session.execute(
                        text(
                            "INSERT INTO monitoring_events "
                            "  (organisation_id, service_id, asset_id, source_id, "
                            "   source_event_id, event_type, severity, message, "
                            "   occurred_at) VALUES "
                            "  (:org,:sid,:aid,NULL,:seid,'alert',:sev,:msg,:occ) "
                            "RETURNING *"
                        ),
                        {
                            "org": str(organisation_id),
                            "sid": str(service_id),
                            "aid": str(asset_id) if asset_id else None,
                            "seid": f"int:{integration_id}:{normalized['source_event_id']}"[:128],
                            "sev": normalized["severity"],
                            "msg": normalized["message"],
                            "occ": normalized["occurred_at"],
                        },
                    )
                    .mappings()
                    .one()
                )
                _apply_monitoring_incident(
                    session,
                    organisation_id=organisation_id,
                    service_name=str(service["name"]),
                    service_site_id=service["primary_site_id"],
                    event=event_row,
                )
                incident_row = session.execute(
                    text(
                        "SELECT id FROM incidents WHERE organisation_id=:org "
                        "AND service_id=:sid AND status IN "
                        "('open','acknowledged','investigating') "
                        "ORDER BY updated_at DESC, created_at DESC LIMIT 1"
                    ),
                    {"org": str(organisation_id), "sid": str(service_id)},
                ).first()
                incident_id = incident_row[0] if incident_row else None
                delivery_id = self._insert_inbound_row(
                    session,
                    organisation_id=organisation_id,
                    integration_id=integration_id,
                    normalized=normalized,
                    payload_hash=payload_hash,
                    status="processed",
                    service_id=service_id,
                    incident_id=incident_id,
                    monitoring_event_id=event_row["id"],
                )
                session.execute(
                    text(
                        "UPDATE integrations SET last_success_at=now(), "
                        "last_error_code=NULL, updated_at=now() "
                        "WHERE organisation_id=:org AND id=:iid"
                    ),
                    {"org": str(organisation_id), "iid": str(integration_id)},
                )
                event_payload = {
                    "service_id": str(service_id),
                    "severity": normalized["severity"],
                    "provider_event_id": normalized["source_event_id"],
                    "integration_id": str(integration_id),
                }
                if incident_id:
                    event_payload["incident_id"] = str(incident_id)
                emit_ops_event(
                    session,
                    organisation_id=organisation_id,
                    event_type="integration.event",
                    payload=event_payload,
                    source="integration",
                    dedupe_ref=f"{integration_id}:{normalized['source_event_id']}",
                )
                emit_ops_event(
                    session,
                    organisation_id=organisation_id,
                    event_type="monitoring.event",
                    payload=event_payload,
                    source="integration",
                    dedupe_ref=f"{integration_id}:{normalized['source_event_id']}",
                )
                return IngestResult(
                    delivery_id=delivery_id,
                    status="processed",
                    incident_id=incident_id,
                    monitoring_event_id=event_row["id"],
                )
        except _InboundRejected:
            raise
        except IntegrationAuthError:
            raise
        except Exception:
            self._record_rejected(
                organisation_id=organisation_id,
                integration_id=integration_id,
                provider_event_id=normalized["source_event_id"],
                payload_hash=payload_hash,
                error_code="processing_failed",
            )
            raise

    @staticmethod
    def _validate_inbound_payload(payload: dict[str, Any]) -> dict[str, Any]:
        def reject(code: str) -> None:
            raise IntegrationsValidationError(code)

        if payload.get("event_type") != "monitoring.event":
            reject("unsupported_event_type")
        source_event_id = payload.get("source_event_id")
        if (
            not isinstance(source_event_id, str)
            or not source_event_id.strip()
            or len(source_event_id) > 128
        ):
            reject("invalid_source_event_id")
        severity = payload.get("severity")
        if severity not in EVENT_SEVERITIES:
            reject("invalid_severity")
        occurred_raw = payload.get("occurred_at")
        if not isinstance(occurred_raw, str) or not occurred_raw:
            reject("invalid_occurred_at")
        try:
            occurred = datetime.fromisoformat(occurred_raw.replace("Z", "+00:00"))
        except ValueError:
            reject("invalid_occurred_at")
        if occurred.tzinfo is None:
            occurred = occurred.replace(tzinfo=UTC)
        now = datetime.now(UTC)
        if occurred - now > timedelta(minutes=10):
            reject("event_in_future")
        if now - occurred > timedelta(days=30):
            reject("event_too_old")
        service_ref = payload.get("service_id") or payload.get("service_identifier")
        if not isinstance(service_ref, str) or not service_ref.strip():
            reject("invalid_service")
        asset_id: UUID | None = None
        if payload.get("asset_id"):
            try:
                asset_id = UUID(str(payload["asset_id"]))
            except ValueError:
                reject("invalid_asset")
        message = payload.get("message")
        if message is not None and (not isinstance(message, str) or len(message) > 1000):
            reject("invalid_message")
        return {
            "source_event_id": source_event_id.strip(),
            "severity": severity,
            "occurred_at": occurred,
            "service_ref": service_ref.strip(),
            "asset_id": asset_id,
            "message": message,
        }

    @staticmethod
    def _resolve_service(session: Session, *, organisation_id: UUID, service_ref: str) -> Any:
        by_id: UUID | None = None
        try:
            by_id = UUID(service_ref)
        except ValueError:
            by_id = None
        if by_id is not None:
            row = (
                session.execute(
                    text("SELECT * FROM services WHERE organisation_id=:org AND id=:sid"),
                    {"org": str(organisation_id), "sid": str(by_id)},
                )
                .mappings()
                .first()
            )
            if row is not None:
                return row
        return (
            session.execute(
                text(
                    "SELECT * FROM services WHERE organisation_id=:org AND identifier=:identifier"
                ),
                {"org": str(organisation_id), "identifier": service_ref},
            )
            .mappings()
            .first()
        )

    def _insert_inbound_row(
        self,
        session: Session,
        *,
        organisation_id: UUID,
        integration_id: UUID,
        normalized: dict[str, Any],
        payload_hash: str,
        status: str,
        error_code: str | None = None,
        service_id: UUID | None = None,
        incident_id: UUID | None = None,
        monitoring_event_id: UUID | None = None,
    ) -> UUID:
        delivery_id = uuid4()
        session.execute(
            text(
                "INSERT INTO inbound_deliveries "
                "  (id, organisation_id, integration_id, provider_event_id, "
                "   dedupe_key, payload_hash, status, service_id, "
                "   incident_id, monitoring_event_id, error_code, "
                "   processed_at) VALUES "
                "  (:id,:org,:iid,:provider,:dedupe,:hash,:status,:sid,"
                "   :incident,:event,:error,"
                "   CASE WHEN :status='processed' THEN now() "
                "   ELSE NULL END)"
            ),
            {
                "id": str(delivery_id),
                "org": str(organisation_id),
                "iid": str(integration_id),
                "provider": normalized["source_event_id"],
                "dedupe": normalized["source_event_id"],
                "hash": payload_hash,
                "status": status,
                "sid": str(service_id) if service_id else None,
                "incident": str(incident_id) if incident_id else None,
                "event": (str(monitoring_event_id) if monitoring_event_id else None),
                "error": error_code,
            },
        )
        return delivery_id

    def _record_rejected(
        self,
        *,
        organisation_id: UUID,
        integration_id: UUID,
        provider_event_id: str,
        payload_hash: str,
        error_code: str,
    ) -> None:
        factory = self._ingestion_factory(organisation_id)
        if factory is None:
            return
        try:
            with factory() as session, session.begin():
                set_tenant_context(session, organisation_id)
                session.execute(
                    text(
                        "INSERT INTO inbound_deliveries "
                        "  (organisation_id, integration_id, "
                        "   provider_event_id, dedupe_key, payload_hash, "
                        "   status, error_code) VALUES "
                        "  (:org,:iid,:provider,:dedupe,:hash,"
                        "     'rejected',:error) "
                        "ON CONFLICT (organisation_id, integration_id, "
                        "  dedupe_key) DO NOTHING"
                    ),
                    {
                        "org": str(organisation_id),
                        "iid": str(integration_id),
                        "provider": provider_event_id[:128],
                        "dedupe": provider_event_id[:256],
                        "hash": payload_hash,
                        "error": error_code[:64],
                    },
                )
                session.execute(
                    text(
                        "UPDATE integrations SET last_failure_at=now(), "
                        "last_error_code=:error, updated_at=now() "
                        "WHERE organisation_id=:org AND id=:iid"
                    ),
                    {
                        "org": str(organisation_id),
                        "iid": str(integration_id),
                        "error": error_code[:64],
                    },
                )
        except Exception:
            pass

    # ------------------------------------------------------ automation rules
    def list_rules(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[AutomationRuleRecord], int]:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission=AUTO_READ,
            )
            org = str(context.organisation_id)
            total = session.execute(
                text("SELECT count(*) FROM automation_rules WHERE organisation_id=:org"),
                {"org": org},
            ).scalar_one()
            rows = (
                session.execute(
                    text(
                        "SELECT * FROM automation_rules "
                        "WHERE organisation_id=:org "
                        "ORDER BY created_at DESC, id DESC "
                        "LIMIT :limit OFFSET :offset"
                    ),
                    {"org": org, "limit": limit, "offset": offset},
                )
                .mappings()
                .all()
            )
        return [_rule(r) for r in rows], int(total)

    def _require_rule(
        self, session: Session, *, organisation_id: UUID, rule_id: UUID
    ) -> AutomationRuleRecord:
        row = (
            session.execute(
                text("SELECT * FROM automation_rules WHERE organisation_id=:org AND id=:rid"),
                {"org": str(organisation_id), "rid": str(rule_id)},
            )
            .mappings()
            .first()
        )
        if row is None:
            raise IntegrationsNotFound("rule_not_found")
        return _rule(row)

    def create_rule(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        name: str,
        description: str,
        trigger_event_type: str,
        conditions: dict[str, Any] | None,
        action_type: str,
        action_config: dict[str, Any] | None,
    ) -> AutomationRuleRecord:
        if not name.strip() or len(name) > 120 or len(description or "") > 1000:
            raise IntegrationsValidationError("invalid_fields")
        conditions, action_config = _validate_rule_inputs(
            trigger_event_type, conditions, action_type, action_config
        )
        rule_id = uuid4()
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission=AUTO_WRITE,
            )
            org = context.organisation_id
            if conditions.get("service_id"):
                service = session.execute(
                    text("SELECT id FROM services WHERE organisation_id=:org AND id=:sid"),
                    {"org": str(org), "sid": str(conditions["service_id"])},
                ).first()
                if service is None:
                    raise IntegrationsValidationError("invalid_service")
            try:
                session.execute(
                    text(
                        "INSERT INTO automation_rules "
                        "  (id, organisation_id, name, description, "
                        "   trigger_event_type, conditions, action_type, "
                        "   action_config, created_by_member_id) VALUES "
                        "  (:id,:org,:name,:desc,:trigger,"
                        "   CAST(:conditions AS jsonb),:action,"
                        "   CAST(:aconfig AS jsonb),:creator)"
                    ),
                    {
                        "id": str(rule_id),
                        "org": str(org),
                        "name": name.strip(),
                        "desc": description or "",
                        "trigger": trigger_event_type,
                        "conditions": json.dumps(conditions),
                        "action": action_type,
                        "aconfig": json.dumps(action_config),
                        "creator": str(context.membership_id),
                    },
                )
            except IntegrityError as exc:
                raise _translate(exc) from None
            _audit(
                session,
                organisation_id=org,
                actor_member_id=context.membership_id,
                action="automation_rule.created",
                entity_type="automation_rule",
                entity_id=rule_id,
                details={"trigger": trigger_event_type},
            )
            return self._require_rule(session, organisation_id=org, rule_id=rule_id)

    def update_rule(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        rule_id: UUID,
        name: str | None,
        description: str | None,
        trigger_event_type: str | None,
        conditions: dict[str, Any] | None,
        action_type: str | None,
        action_config: dict[str, Any] | None,
    ) -> AutomationRuleRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission=AUTO_WRITE,
            )
            org = context.organisation_id
            rule = self._require_rule(session, organisation_id=org, rule_id=rule_id)
            new_trigger = trigger_event_type or rule.trigger_event_type
            new_action = action_type or rule.action_type
            new_conditions, new_aconfig = _validate_rule_inputs(
                new_trigger,
                conditions if conditions is not None else rule.conditions,
                new_action,
                action_config if action_config is not None else rule.action_config,
            )
            if name is not None and (not name.strip() or len(name) > 120):
                raise IntegrationsValidationError("invalid_fields")
            if description is not None and len(description) > 1000:
                raise IntegrationsValidationError("invalid_fields")
            session.execute(
                text(
                    "UPDATE automation_rules SET name=:name, "
                    "description=:desc, trigger_event_type=:trigger, "
                    "conditions=CAST(:conditions AS jsonb), "
                    "action_type=:action, "
                    "action_config=CAST(:aconfig AS jsonb), "
                    "updated_at=now() "
                    "WHERE organisation_id=:org AND id=:rid"
                ),
                {
                    "name": name.strip() if name is not None else rule.name,
                    "desc": (description if description is not None else rule.description),
                    "trigger": new_trigger,
                    "conditions": json.dumps(new_conditions),
                    "action": new_action,
                    "aconfig": json.dumps(new_aconfig),
                    "org": str(org),
                    "rid": str(rule_id),
                },
            )
            _audit(
                session,
                organisation_id=org,
                actor_member_id=context.membership_id,
                action="automation_rule.updated",
                entity_type="automation_rule",
                entity_id=rule_id,
            )
            return self._require_rule(session, organisation_id=org, rule_id=rule_id)

    def set_rule_status(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        rule_id: UUID,
        status: str,
    ) -> AutomationRuleRecord:
        if status not in ("enabled", "disabled"):
            raise IntegrationsValidationError("invalid_status")
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission=AUTO_WRITE,
            )
            org = context.organisation_id
            self._require_rule(session, organisation_id=org, rule_id=rule_id)
            session.execute(
                text(
                    "UPDATE automation_rules SET status=:status, "
                    "updated_at=now() "
                    "WHERE organisation_id=:org AND id=:rid"
                ),
                {"status": status, "org": str(org), "rid": str(rule_id)},
            )
            _audit(
                session,
                organisation_id=org,
                actor_member_id=context.membership_id,
                action=f"automation_rule.{status}",
                entity_type="automation_rule",
                entity_id=rule_id,
            )
            return self._require_rule(session, organisation_id=org, rule_id=rule_id)

    def list_executions(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        rule_id: UUID | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[AutomationExecutionRecord], int]:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission=AUTO_READ,
            )
            org = str(context.organisation_id)
            clauses = "WHERE organisation_id=:org"
            params: dict[str, Any] = {"org": org}
            if rule_id:
                clauses += " AND rule_id=:rid"
                params["rid"] = str(rule_id)
            total = session.execute(
                text(f"SELECT count(*) FROM automation_executions {clauses}"),
                params,
            ).scalar_one()
            rows = (
                session.execute(
                    text(
                        f"SELECT * FROM automation_executions {clauses} "
                        "ORDER BY executed_at DESC, id DESC "
                        "LIMIT :limit OFFSET :offset"
                    ),
                    {**params, "limit": limit, "offset": offset},
                )
                .mappings()
                .all()
            )
        return [_execution(r) for r in rows], int(total)


__all__ = [
    "SUPPORTED_EVENTS",
    "AutomationExecutionRecord",
    "AutomationRuleRecord",
    "CreatedIntegration",
    "InboundDeliveryRecord",
    "IngestResult",
    "IntegrationAuthError",
    "IntegrationRecord",
    "IntegrationsConfigError",
    "IntegrationsConflict",
    "IntegrationsNotFound",
    "IntegrationsStore",
    "IntegrationsValidationError",
    "OutboundDeliveryRecord",
    "TenantAuthorizationError",
    "derive_health",
    "emit_ops_event",
    "generate_integration_token",
    "hash_token",
    "sign_outbound",
    "validate_outbound_url",
    "verify_inbound_signature",
]
