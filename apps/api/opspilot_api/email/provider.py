"""Common email provider contract and value objects (MVP 3.3).

Provider integrations implement :class:`EmailAdapter` so the delivery
pipeline is independent of any transport. Credentials are passed to adapters
as already-decrypted dictionaries and must never be logged or returned.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class EmailProviderType(StrEnum):
    """Supported provider types (maps to PostgreSQL enum email_provider_type)."""

    SMTP = "smtp"
    SENDGRID = "sendgrid"
    MAILGUN = "mailgun"
    SES = "ses"
    PLATFORM = "platform"
    BREVO = "brevo"
    RESEND = "resend"


class SmtpAuthMode(StrEnum):
    """SMTP authentication modes."""

    NONE = "none"
    LOGIN = "login"
    PLAIN = "plain"
    OAUTHBEARER = "oauth_bearer"


class EmailMessageCategory(StrEnum):
    """Message categories (maps to PostgreSQL enum email_message_category)."""

    ACCOUNT_VERIFICATION = "account_verification"
    INVITATION = "invitation"
    PASSWORD_RESET = "password_reset"
    LOGIN_SECURITY = "login_security"
    INCIDENT_CREATED = "incident_created"
    INCIDENT_ESCALATION = "incident_escalation"
    INCIDENT_ASSIGNED = "incident_assigned"
    INCIDENT_STATUS_CHANGE = "incident_status_change"
    SERVICE_HEALTH_ALERT = "service_health_alert"
    SCHEDULED_REPORT = "scheduled_report"
    ADMIN_NOTIFICATION = "admin_notification"


MESSAGE_CATEGORIES: tuple[str, ...] = tuple(c.value for c in EmailMessageCategory)
PROVIDER_TYPES: tuple[str, ...] = tuple(t.value for t in EmailProviderType)
FALLBACK_POLICIES: tuple[str, ...] = ("platform_if_available", "fail", "queue")


@dataclass(frozen=True)
class OutboundEmail:
    """A rendered message ready for a provider adapter."""

    recipient_email: str
    recipient_name: str | None
    sender_name: str
    sender_address: str
    reply_to_address: str | None
    subject: str
    html_body: str
    text_body: str
    headers: dict[str, str] = field(default_factory=dict)
    message_id: str | None = None


@dataclass(frozen=True)
class DeliveryResult:
    """Provider delivery outcome.

    ``permanent`` distinguishes retryable temporary failures from permanent
    failures (invalid sender/recipient, authentication rejected).
    """

    delivered: bool
    error_code: str | None = None
    permanent: bool = False
    response_status: int | None = None
    provider_message_id: str | None = None
    retry_after_seconds: int | None = None


@dataclass(frozen=True)
class VerificationResult:
    """Result of a provider connection/configuration verification."""

    ok: bool
    error_code: str | None = None
    response_status: int | None = None
    detail: str | None = None


class EmailAdapter(ABC):
    """Interface every email provider adapter implements."""

    provider_type: EmailProviderType

    @abstractmethod
    def send(
        self,
        message: OutboundEmail,
        config: dict[str, Any],
        credentials: dict[str, Any],
    ) -> DeliveryResult:
        """Attempt to deliver a rendered message."""

    @abstractmethod
    def verify(
        self,
        config: dict[str, Any],
        credentials: dict[str, Any],
    ) -> VerificationResult:
        """Verify connectivity and credentials without sending a message."""


class EmailConfigError(Exception):
    """Server/provider key material needed for email is missing or invalid."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def classify_smtp_code(code: int) -> tuple[str, bool, int | None]:
    """Return (error_code, permanent, retry_after_seconds) for an SMTP reply."""
    if code == 535 or code == 530 or code == 534:
        return "authentication_failed", True, None
    if code == 421:
        return "rate_limited", False, None
    if code == 429:
        return "throttled", False, None
    if code in (450, 451, 452):
        return "temporary_failure", False, None
    if code == 550:
        return "invalid_recipient", True, None
    if code == 551:
        return "recipient_unavailable", True, None
    if code == 552:
        return "mailbox_full", True, None
    if code == 553:
        return "mailbox_name_invalid", True, None
    if code == 554:
        return "transaction_rejected", True, None
    if 400 <= code < 500:
        return "smtp_temporary_error", False, None
    if 500 <= code < 600:
        return "smtp_permanent_error", True, None
    return "unknown_error", False, None


def classify_http_status(
    status_code: int, body: dict[str, Any] | None = None
) -> tuple[bool, str | None, bool]:
    """Classify a provider HTTP response as (delivered, error_code, permanent)."""
    if 200 <= status_code < 300:
        return True, None, False
    if status_code in (401, 403):
        return False, "authentication_failed", True
    if status_code in (400, 404, 405, 422):
        return False, "invalid_request", True
    if status_code == 413:
        return False, "message_too_large", True
    if status_code == 429:
        return False, "throttled", False
    if status_code == 408 or status_code >= 500:
        return False, f"provider_error_{status_code}", False
    return False, f"provider_error_{status_code}", False


def redact_error(value: str | None, *, limit: int = 200) -> str | None:
    """Return a bounded error string safe for storage in audit/history."""
    if not value:
        return None
    cleaned = " ".join(str(value).split())
    return cleaned[:limit] or None


def classify_smtp_error(error: Exception) -> tuple[str, bool]:
    """Classify an SMTP exception as (error_code, is_permanent)."""
    code = getattr(error, "smtp_code", None)
    if isinstance(code, int):
        error_code, permanent, _ = classify_smtp_code(code)
        return error_code, permanent
    text = str(error).lower()
    if isinstance(error, (TimeoutError, ConnectionError)):
        return "connection_error", False
    for candidate in ("550", "551", "552", "553", "554", "535", "530"):
        if candidate in text:
            error_code, permanent, _ = classify_smtp_code(int(candidate))
            return error_code, permanent
    for candidate in ("421", "450", "451", "452", "429"):
        if candidate in text:
            error_code, permanent, _ = classify_smtp_code(int(candidate))
            return error_code, permanent
    return "smtp_error", False


EMAIL_PROVIDER_TYPE_ENUM = "email_provider_type"


__all__ = [
    "EMAIL_PROVIDER_TYPE_ENUM",
    "DeliveryResult",
    "EmailAdapter",
    "EmailConfigError",
    "EmailMessageCategory",
    "EmailProviderType",
    "FALLBACK_POLICIES",
    "MESSAGE_CATEGORIES",
    "OutboundEmail",
    "PROVIDER_TYPES",
    "SmtpAuthMode",
    "VerificationResult",
    "classify_http_status",
    "classify_smtp_code",
    "classify_smtp_error",
    "redact_error",
]
