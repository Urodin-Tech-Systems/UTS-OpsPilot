"""Notifications persistence (MVP 2C).

In-app notifications generated inside incident/service transactions.
Idempotent via (organisation_id, recipient_member_id, dedupe_key) unique.
Outbox pattern: in_app delivered immediately; email rows pending only
when SMTP is configured, else skipped_not_configured.
External delivery never fails the originating transaction.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from .authz import authorize_organisation

CATEGORIES = {"incidents", "assignments", "health"}
CHANNELS = {"in_app", "email"}
STATUSES = {"pending", "delivered", "failed", "skipped_not_configured"}

READ = "notifications.read"
WRITE = "notifications.write"
EXPORT = "reports.export"


class NotificationsNotFound(Exception):
    """Notification not found in this tenant."""


class NotificationsConflict(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class NotificationsValidationError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class NotificationRecord:
    id: UUID
    organisation_id: UUID
    recipient_member_id: UUID
    recipient_label: str | None
    category: str
    event_type: str
    title: str
    message: str
    incident_id: UUID | None
    incident_reference: str | None
    service_id: UUID | None
    service_identifier: str | None
    service_name: str | None
    read_at: datetime | None
    created_at: datetime


@dataclass(frozen=True)
class NotificationPage:
    items: list[NotificationRecord]
    total: int
    unread_total: int


@dataclass(frozen=True)
class PreferenceRecord:
    organisation_id: UUID
    member_id: UUID
    member_label: str | None
    incidents_enabled: bool
    assignments_enabled: bool
    health_enabled: bool
    updated_at: datetime


@dataclass(frozen=True)
class OutboxRecord:
    id: UUID
    organisation_id: UUID
    notification_id: UUID
    channel: str
    status: str
    recipient_email: str | None
    attempts: int
    last_error: str | None
    created_at: datetime
    updated_at: datetime


_NOTIFICATION_SELECT = """
    SELECT n.id, n.organisation_id, n.recipient_member_id,
           m.display_name AS recipient_label,
           n.category, n.event_type, n.title, n.message,
           n.incident_id, i.reference AS incident_reference,
           n.service_id, s.identifier AS service_identifier,
           s.name AS service_name,
           n.read_at, n.created_at
      FROM notifications n
      LEFT JOIN organisation_members m
        ON m.id = n.recipient_member_id AND m.organisation_id = n.organisation_id
      LEFT JOIN incidents i
        ON i.id = n.incident_id AND i.organisation_id = n.organisation_id
      LEFT JOIN services s
        ON s.id = n.service_id AND s.organisation_id = n.organisation_id
"""

_PREFERENCE_SELECT = """
    SELECT p.organisation_id, p.member_id,
           m.display_name AS member_label,
           p.incidents_enabled, p.assignments_enabled, p.health_enabled,
           p.updated_at
      FROM notification_preferences p
      LEFT JOIN organisation_members m
        ON m.id = p.member_id AND m.organisation_id = p.organisation_id
"""

_OUTBOX_SELECT = """
    SELECT id, organisation_id, notification_id, channel, status,
           recipient_email, attempts, last_error, created_at, updated_at
      FROM notification_outbox
"""


def _notification(row: Any) -> NotificationRecord:
    return NotificationRecord(
        id=row["id"],
        organisation_id=row["organisation_id"],
        recipient_member_id=row["recipient_member_id"],
        recipient_label=row["recipient_label"],
        category=row["category"],
        event_type=row["event_type"],
        title=row["title"],
        message=row["message"],
        incident_id=row["incident_id"],
        incident_reference=row["incident_reference"],
        service_id=row["service_id"],
        service_identifier=row["service_identifier"],
        service_name=row["service_name"],
        read_at=row["read_at"],
        created_at=row["created_at"],
    )


def _preference(row: Any) -> PreferenceRecord:
    return PreferenceRecord(
        organisation_id=row["organisation_id"],
        member_id=row["member_id"],
        member_label=row["member_label"],
        incidents_enabled=row["incidents_enabled"],
        assignments_enabled=row["assignments_enabled"],
        health_enabled=row["health_enabled"],
        updated_at=row["updated_at"],
    )


def _outbox(row: Any) -> OutboxRecord:
    return OutboxRecord(
        id=row["id"],
        organisation_id=row["organisation_id"],
        notification_id=row["notification_id"],
        channel=row["channel"],
        status=row["status"],
        recipient_email=row["recipient_email"],
        attempts=row["attempts"],
        last_error=row["last_error"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


class NotificationsStore:
    """Tenant notifications, preferences and outbox operations."""

    def __init__(
        self,
        session_factory: sessionmaker[Session] | None = None,
        *,
        tenant_resolver: Any | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._tenant_resolver = tenant_resolver

    def _factory_for(self, account_id: UUID, organisation_id: UUID):
        if self._tenant_resolver is not None:
            return self._tenant_resolver.session_factory_for(account_id, organisation_id)
        return self._session_factory

    @staticmethod
    def _authorize(session: Session, *, account_id: UUID, organisation_id: UUID, permission: str):
        return authorize_organisation(
            session, account_id=account_id, organisation_id=organisation_id, permission=permission
        )

    # ---------------------------------------------------------- notifications
    def list_notifications(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        unread_only: bool = False,
        category: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> NotificationPage:
        with self._factory_for(account_id, organisation_id)() as session:
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=READ
            )
            org = context.organisation_id
            params = {
                "org": str(org),
                "rid": str(context.membership_id),
                "limit": limit,
                "offset": offset,
            }
            where = ["n.organisation_id = :org", "n.recipient_member_id = :rid"]
            if unread_only:
                where.append("n.read_at IS NULL")
            if category:
                where.append("n.category = :cat")
                params["cat"] = category
            where_sql = " AND ".join(where)
            # Total count
            total = session.execute(
                text(f"SELECT count(*) FROM notifications n WHERE {where_sql}"),
                params,
            ).scalar_one()
            unread_total = session.execute(
                text(
                    "SELECT count(*) FROM notifications WHERE organisation_id = :org AND "
                    "recipient_member_id = :rid AND read_at IS NULL"
                ),
                {"org": str(org), "rid": str(context.membership_id)},
            ).scalar_one()
            rows = (
                session.execute(
                    text(
                        f"{_NOTIFICATION_SELECT} WHERE {where_sql} ORDER BY n.created_at DESC, "
                        "n.id DESC LIMIT :limit OFFSET :offset"
                    ),
                    params,
                )
                .mappings()
                .all()
            )
            return NotificationPage(
                items=[_notification(r) for r in rows],
                total=int(total or 0),
                unread_total=int(unread_total or 0),
            )

    def mark_read(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        notification_id: UUID,
    ) -> NotificationRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=WRITE
            )
            org = context.organisation_id
            session.execute(
                text(
                    "UPDATE notifications SET read_at=now() WHERE organisation_id=:org AND "
                    "recipient_member_id=:rid AND id=:nid"
                ),
                {"org": str(org), "rid": str(context.membership_id), "nid": str(notification_id)},
            )
            row = (
                session.execute(
                    text(
                        f"{_NOTIFICATION_SELECT} WHERE n.organisation_id = :org AND "
                        "n.recipient_member_id = :rid AND n.id = :nid"
                    ),
                    {
                        "org": str(org),
                        "rid": str(context.membership_id),
                        "nid": str(notification_id),
                    },
                )
                .mappings()
                .first()
            )
            if row is None:
                raise NotificationsNotFound("notification_not_found")
            return _notification(row)

    def mark_all_read(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
    ) -> int:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=WRITE
            )
            org = context.organisation_id
            result = session.execute(
                text(
                    "UPDATE notifications SET read_at=now() WHERE organisation_id=:org AND "
                    "recipient_member_id=:rid AND read_at IS NULL"
                ),
                {"org": str(org), "rid": str(context.membership_id)},
            )
            return result.rowcount

    # ---------------------------------------------------------- preferences
    def get_preferences(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
    ) -> PreferenceRecord:
        with self._factory_for(account_id, organisation_id)() as session:
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=READ
            )
            org = context.organisation_id
            row = (
                session.execute(
                    text(
                        f"{_PREFERENCE_SELECT} WHERE p.organisation_id = :org AND p.member_id = "
                        ":mid"
                    ),
                    {"org": str(org), "mid": str(context.membership_id)},
                )
                .mappings()
                .first()
            )
            if row is None:
                return PreferenceRecord(
                    organisation_id=org,
                    member_id=context.membership_id,
                    member_label=None,
                    incidents_enabled=True,
                    assignments_enabled=True,
                    health_enabled=True,
                    updated_at=datetime.now(UTC),
                )
            return _preference(row)

    def update_preferences(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        incidents_enabled: bool | None = None,
        assignments_enabled: bool | None = None,
        health_enabled: bool | None = None,
    ) -> PreferenceRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session, account_id=account_id, organisation_id=organisation_id, permission=WRITE
            )
            org = context.organisation_id
            current = (
                session.execute(
                    text(
                        f"{_PREFERENCE_SELECT} WHERE p.organisation_id = :org AND p.member_id = "
                        ":mid"
                    ),
                    {"org": str(org), "mid": str(context.membership_id)},
                )
                .mappings()
                .first()
            )
            if current is None:
                session.execute(
                    text("""
                        INSERT INTO notification_preferences
                        (organisation_id, member_id, incidents_enabled, assignments_enabled,
                        health_enabled)
                        VALUES (:org, :mid, :inc, :ass, :hea)
                    """),
                    {
                        "org": str(org),
                        "mid": str(context.membership_id),
                        "inc": incidents_enabled if incidents_enabled is not None else True,
                        "ass": assignments_enabled if assignments_enabled is not None else True,
                        "hea": health_enabled if health_enabled is not None else True,
                    },
                )
            else:
                updates = []
                params = {"org": str(org), "mid": str(context.membership_id)}
                if incidents_enabled is not None:
                    updates.append("incidents_enabled = :inc")
                    params["inc"] = incidents_enabled
                if assignments_enabled is not None:
                    updates.append("assignments_enabled = :ass")
                    params["ass"] = assignments_enabled
                if health_enabled is not None:
                    updates.append("health_enabled = :hea")
                    params["hea"] = health_enabled
                if updates:
                    updates.append("updated_at = now()")
                    session.execute(
                        text(
                            f"UPDATE notification_preferences SET {', '.join(updates)} WHERE "
                            "organisation_id = :org AND member_id = :mid"
                        ),
                        params,
                    )
            row = (
                session.execute(
                    text(
                        f"{_PREFERENCE_SELECT} WHERE p.organisation_id = :org AND p.member_id = "
                        ":mid"
                    ),
                    {"org": str(org), "mid": str(context.membership_id)},
                )
                .mappings()
                .first()
            )
            return _preference(row)

    # ---------------------------------------------------------- internal: create notification +
    # outbox
    def _create_notification(
        self,
        session: Session,
        *,
        organisation_id: UUID,
        recipient_member_id: UUID,
        category: str,
        event_type: str,
        title: str,
        message: str,
        incident_id: UUID | None = None,
        service_id: UUID | None = None,
        dedupe_key: str,
        smtp_configured: bool,
    ) -> tuple[NotificationRecord, bool]:
        """Create notification and outbox rows. Returns (record, created)."""
        if category not in CATEGORIES:
            raise NotificationsValidationError("invalid_category")
        notification_id = uuid4()
        # ON CONFLICT DO NOTHING keeps the caller's transaction usable on
        # replayed events (a plain IntegrityError would abort it in PG).
        inserted = session.execute(
            text("""
                INSERT INTO notifications
                (id, organisation_id, recipient_member_id, category, event_type,
                 title, message, incident_id, service_id, dedupe_key)
                VALUES (:id, :org, :rid, :cat, :evt, :title, :msg, :iid, :sid, :dk)
                ON CONFLICT (organisation_id, recipient_member_id, dedupe_key) DO NOTHING
                RETURNING id
            """),
            {
                "id": str(notification_id),
                "org": str(organisation_id),
                "rid": str(recipient_member_id),
                "cat": category,
                "evt": event_type,
                "title": title[:200],
                "msg": message[:500],
                "iid": str(incident_id) if incident_id else None,
                "sid": str(service_id) if service_id else None,
                "dk": dedupe_key[:256],
            },
        ).first()
        created = inserted is not None

        if not created:
            row = (
                session.execute(
                    text(
                        f"{_NOTIFICATION_SELECT} WHERE n.organisation_id = :org AND "
                        "n.recipient_member_id = :rid AND n.dedupe_key = :dk"
                    ),
                    {
                        "org": str(organisation_id),
                        "rid": str(recipient_member_id),
                        "dk": dedupe_key[:256],
                    },
                )
                .mappings()
                .first()
            )
            if row is None:
                raise NotificationsNotFound("notification_not_found_after_conflict")
            return _notification(row), False

        # Outbox rows
        session.execute(
            text("""
                INSERT INTO notification_outbox
                (organisation_id, notification_id, channel, status)
                VALUES (:org, :nid, 'in_app', 'delivered')
            """),
            {"org": str(organisation_id), "nid": str(notification_id)},
        )
        if smtp_configured:
            # Email row will be populated by external worker with recipient email
            session.execute(
                text("""
                    INSERT INTO notification_outbox
                    (organisation_id, notification_id, channel, status)
                    VALUES (:org, :nid, 'email', 'pending')
                """),
                {"org": str(organisation_id), "nid": str(notification_id)},
            )
        else:
            session.execute(
                text("""
                    INSERT INTO notification_outbox
                    (organisation_id, notification_id, channel, status)
                    VALUES (:org, :nid, 'email', 'skipped_not_configured')
                """),
                {"org": str(organisation_id), "nid": str(notification_id)},
            )

        row = (
            session.execute(
                text(f"{_NOTIFICATION_SELECT} WHERE n.organisation_id = :org AND n.id = :nid"),
                {"org": str(organisation_id), "nid": str(notification_id)},
            )
            .mappings()
            .one()
        )
        return _notification(row), True

    # ---------------------------------------------------------- outbox processing (called by
    # worker)
    def get_pending_email_outbox(
        self,
        *,
        organisation_id: UUID,
        limit: int = 100,
    ) -> list[OutboxRecord]:
        # Worker helper: caller supplies a tenant-bound session factory.
        if self._session_factory is None:
            raise NotificationsValidationError("session_factory_required")
        with self._session_factory() as session:
            rows = (
                session.execute(
                    text(
                        f"{_OUTBOX_SELECT} WHERE organisation_id = :org AND channel = 'email' "
                        "AND status = 'pending' ORDER BY created_at LIMIT :limit"
                    ),
                    {"org": str(organisation_id), "limit": limit},
                )
                .mappings()
                .all()
            )
            return [_outbox(r) for r in rows]

    def update_outbox_status(
        self,
        *,
        organisation_id: UUID,
        outbox_id: UUID,
        status: str,
        error: str | None = None,
    ) -> OutboxRecord:
        if self._session_factory is None:
            raise NotificationsValidationError("session_factory_required")
        with self._session_factory() as session, session.begin():
            session.execute(
                text("""
                    UPDATE notification_outbox
                    SET status = :status, attempts = attempts + 1,
                        last_error = :error, updated_at = now()
                    WHERE organisation_id = :org AND id = :oid
                """),
                {
                    "org": str(organisation_id),
                    "oid": str(outbox_id),
                    "status": status,
                    "error": error,
                },
            )
            row = (
                session.execute(
                    text(f"{_OUTBOX_SELECT} WHERE organisation_id = :org AND id = :oid"),
                    {"org": str(organisation_id), "oid": str(outbox_id)},
                )
                .mappings()
                .first()
            )
            if row is None:
                raise NotificationsNotFound("outbox_not_found")
            return _outbox(row)


def resolve_recipients(
    session: Session,
    *,
    organisation_id: UUID,
    roles: tuple[str, ...] = (),
    member_ids: Any = (),
    exclude_member_id: UUID | None = None,
) -> list[UUID]:
    """Active same-tenant members matching roles and/or explicit ids."""
    ids = {str(m) for m in member_ids if m is not None}
    if not roles and not ids:
        return []
    rows = (
        session.execute(
            text(
                "SELECT id FROM organisation_members "
                "WHERE organisation_id = :org AND status = 'active' "
                "AND (role = ANY(:roles) OR id = ANY(:ids))"
            ),
            {"org": str(organisation_id), "roles": list(roles), "ids": list(ids)},
        )
        .scalars()
        .all()
    )
    out: list[UUID] = []
    for r in rows:
        rid = r if isinstance(r, UUID) else UUID(str(r))
        if exclude_member_id is not None and rid == exclude_member_id:
            continue
        if rid not in out:
            out.append(rid)
    return out


def notify(
    session: Session,
    *,
    organisation_id: UUID,
    recipients: Any,
    category: str,
    event_type: str,
    title: str,
    message: str,
    incident_id: UUID | None = None,
    service_id: UUID | None = None,
    dedupe_key: str,
) -> int:
    """Create notifications for recipients whose preferences allow category.

    Returns number created. Runs in the caller's transaction; inserts are
    idempotent on (org, recipient, dedupe_key). Email outbox rows are
    pending only when SMTP_HOST is set in the environment, else
    skipped_not_configured. Never raises for preference/duplicate cases.
    """
    import os

    smtp_configured = bool(os.getenv("SMTP_HOST"))
    org = organisation_id
    recipient_list = [r for r in recipients if r is not None]
    if not recipient_list:
        return 0
    pref_rows = (
        session.execute(
            text(
                "SELECT member_id, incidents_enabled, assignments_enabled, health_enabled "
                "FROM notification_preferences WHERE organisation_id = :org AND member_id ="
                "ANY(:ids)"
            ),
            {"org": str(org), "ids": [str(r) for r in recipient_list]},
        )
        .mappings()
        .all()
    )
    prefs = {str(p["member_id"]): p for p in pref_rows}
    col = {
        "incidents": "incidents_enabled",
        "assignments": "assignments_enabled",
        "health": "health_enabled",
    }.get(category)
    store = NotificationsStore()
    created = 0
    for rid in recipient_list:
        pref = prefs.get(str(rid))
        if pref is not None and col is not None and not pref[col]:
            continue
        record, was_created = store._create_notification(
            session,
            organisation_id=org,
            recipient_member_id=rid,
            category=category,
            event_type=event_type,
            title=title,
            message=message,
            incident_id=incident_id,
            service_id=service_id,
            dedupe_key=dedupe_key,
            smtp_configured=smtp_configured,
        )
        if was_created:
            created += 1
            try:
                from .email.auth_emails import enqueue_notification_email

                enqueue_notification_email(
                    session,
                    organisation_id=org,
                    notification_id=record.id,
                    recipient_member_id=rid,
                    category=category,
                    event_type=event_type,
                    title=title,
                    message=message,
                    incident_id=incident_id,
                    service_id=service_id,
                )
            except Exception:
                pass
    return created


__all__ = [
    "NotificationRecord",
    "NotificationPage",
    "PreferenceRecord",
    "OutboxRecord",
    "NotificationsConflict",
    "NotificationsNotFound",
    "NotificationsStore",
    "NotificationsValidationError",
    "notify",
    "resolve_recipients",
]
