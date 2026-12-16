"""Application-triggered email enqueue helpers (MVP 3.3).

These helpers run inside the caller's existing tenant transaction (invitation
creation, incident/service notification outbox) and use savepoints so email
configuration or rendering problems can never roll back the originating
business operation. No provider configured means the call is a no-op.

Keycloak owns credentials, verification and password reset; OpsPilot emits
invitation and security notice emails around those flows where it has the
account/organisation context.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session

from .provider import EmailMessageCategory
from .store import EmailStore

_EVENT_CATEGORY = {
    "incident_created": EmailMessageCategory.INCIDENT_CREATED.value,
    "severity_escalated": EmailMessageCategory.INCIDENT_ESCALATION.value,
    "incident_assigned": EmailMessageCategory.INCIDENT_ASSIGNED.value,
    "incident_acknowledged": EmailMessageCategory.INCIDENT_STATUS_CHANGE.value,
    "incident_resolved": EmailMessageCategory.INCIDENT_STATUS_CHANGE.value,
    "incident_reopened": EmailMessageCategory.INCIDENT_STATUS_CHANGE.value,
    "incident_closed": EmailMessageCategory.INCIDENT_STATUS_CHANGE.value,
    "health_changed": EmailMessageCategory.SERVICE_HEALTH_ALERT.value,
    "automation_notification": EmailMessageCategory.ADMIN_NOTIFICATION.value,
}


def notification_email_category(category: str, event_type: str) -> str:
    mapped = _EVENT_CATEGORY.get(event_type)
    if mapped:
        return mapped
    if category == "assignments":
        return EmailMessageCategory.INCIDENT_ASSIGNED.value
    if category == "health":
        return EmailMessageCategory.SERVICE_HEALTH_ALERT.value
    if category == "incidents":
        return EmailMessageCategory.INCIDENT_STATUS_CHANGE.value
    return EmailMessageCategory.ADMIN_NOTIFICATION.value


def _settings():
    from ..config import get_settings

    return get_settings()


def _action_url(path: str = "/") -> str:
    origin = str(_settings().public_web_origin).rstrip("/")
    return f"{origin}{path}" if path.startswith("/") else f"{origin}/{path}"


def enqueue_invitation_email(
    session: Session,
    *,
    organisation_id: UUID,
    membership_id: UUID,
    email: str,
    display_name: str | None,
    role: str,
    invited_by_member_id: UUID,
) -> UUID | None:
    """Enqueue an invitation email for a newly created invited membership."""
    try:
        organisation_name = session.execute(
            text("SELECT name FROM organisations WHERE id = :org"),
            {"org": str(organisation_id)},
        ).scalar_one_or_none() or "Organisation"
        inviter = session.execute(
            text(
                "SELECT COALESCE(display_name, email) FROM organisation_members "
                " WHERE organisation_id = :org AND id = :mid"
            ),
            {"org": str(organisation_id), "mid": str(invited_by_member_id)},
        ).scalar_one_or_none()
        store = EmailStore()
        variables: dict[str, Any] = {
            "organisation_name": organisation_name,
            "role": role,
            "invited_by": inviter or "An organisation administrator",
            "action_url": _action_url("/"),
            "support_email": None,
        }
        enqueued = store.enqueue_for_member(
            session,
            organisation_id=organisation_id,
            member_id=membership_id,
            category=EmailMessageCategory.INVITATION.value,
            event_type="member_invited",
            variables=variables,
            dedupe_key=f"invitation:{membership_id}",
        )
        return enqueued
    except Exception:
        return None


def enqueue_security_email(
    session: Session,
    *,
    organisation_id: UUID,
    member_id: UUID,
    event_type: str,
    action_url: str | None = None,
) -> UUID | None:
    """Enqueue a login-security notice for a member (Keycloak login flow)."""
    try:
        store = EmailStore()
        return store.enqueue_for_member(
            session,
            organisation_id=organisation_id,
            member_id=member_id,
            category=EmailMessageCategory.LOGIN_SECURITY.value,
            event_type=event_type,
            variables={
                "event_type": event_type,
                "action_url": action_url or _action_url("/"),
            },
            dedupe_key=f"security:{member_id}:{event_type}:{uuid4().hex}"[:256],
        )
    except Exception:
        return None


def enqueue_account_verification_email(
    session: Session,
    *,
    organisation_id: UUID,
    member_id: UUID,
    action_url: str,
    dedupe_key: str | None = None,
) -> UUID | None:
    try:
        store = EmailStore()
        return store.enqueue_for_member(
            session,
            organisation_id=organisation_id,
            member_id=member_id,
            category=EmailMessageCategory.ACCOUNT_VERIFICATION.value,
            event_type="account_verification",
            variables={"action_url": action_url},
            dedupe_key=dedupe_key or f"verify:{member_id}:{uuid4().hex}"[:256],
        )
    except Exception:
        return None


def enqueue_password_reset_email(
    session: Session,
    *,
    organisation_id: UUID,
    member_id: UUID,
    action_url: str,
    dedupe_key: str | None = None,
) -> UUID | None:
    try:
        store = EmailStore()
        return store.enqueue_for_member(
            session,
            organisation_id=organisation_id,
            member_id=member_id,
            category=EmailMessageCategory.PASSWORD_RESET.value,
            event_type="password_reset",
            variables={"action_url": action_url},
            dedupe_key=dedupe_key or f"password-reset:{member_id}:{uuid4().hex}"[:256],
        )
    except Exception:
        return None


def enqueue_notification_email(
    session: Session,
    *,
    organisation_id: UUID,
    notification_id: UUID,
    recipient_member_id: UUID,
    category: str,
    event_type: str,
    title: str,
    message: str,
    incident_id: UUID | None = None,
    service_id: UUID | None = None,
) -> UUID | None:
    """Enqueue the email counterpart of an in-app notification."""
    try:
        email_category = notification_email_category(category, event_type)
        variables: dict[str, Any] = {
            "title": title,
            "message": message,
            "event_type": event_type,
            "category": email_category,
            "action_url": _action_url("/"),
        }
        if incident_id is not None:
            incident = (
                session.execute(
                    text(
                        "SELECT reference, severity FROM incidents "
                        " WHERE organisation_id = :org AND id = :iid"
                    ),
                    {"org": str(organisation_id), "iid": str(incident_id)},
                )
                .mappings()
                .first()
            )
            if incident is not None:
                variables["incident_reference"] = incident["reference"]
                variables["incident_severity"] = incident["severity"]
        if service_id is not None:
            service = (
                session.execute(
                    text(
                        "SELECT name, identifier FROM services "
                        " WHERE organisation_id = :org AND id = :sid"
                    ),
                    {"org": str(organisation_id), "sid": str(service_id)},
                )
                .mappings()
                .first()
            )
            if service is not None:
                variables["service_name"] = service["name"]
                variables["service_identifier"] = service["identifier"]
        store = EmailStore()
        return store.enqueue_for_member(
            session,
            organisation_id=organisation_id,
            member_id=recipient_member_id,
            category=email_category,
            event_type=event_type,
            variables=variables,
            dedupe_key=f"notification:{notification_id}:{recipient_member_id}"[:256],
            notification_id=notification_id,
        )
    except Exception:
        return None


__all__ = [
    "enqueue_account_verification_email",
    "enqueue_invitation_email",
    "enqueue_notification_email",
    "enqueue_password_reset_email",
    "enqueue_security_email",
    "notification_email_category",
]
