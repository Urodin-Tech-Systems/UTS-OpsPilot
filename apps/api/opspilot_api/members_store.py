"""Organisation-scoped member administration and organisation profile rules.

Every operation first calls :func:`authorize_organisation` with the required
named permission (``members.read`` / ``members.invite`` / ``members.manage``
/ ``organisation.read`` / ``organisation.manage``). Only after the active
membership, active organisation and permission checks pass does the helper
set transaction-local tenant context and run tenant-scoped SQL under RLS.

Scope rules from the identity and access architecture permission matrix are
enforced here on the server, never by the browser:

* an ``admin`` may invite or manage only ``member``/``viewer`` accounts and
  may assign only ``member``/``viewer`` roles;
* an ``owner`` may manage any membership, but the last active owner can
  never be demoted, suspended or removed;
* nobody may modify their own membership through this API, so privilege
  escalation by self-service role change is impossible;
* removal is a terminal ``removed`` status UPDATE, never a DELETE, and
  ``account_id`` linking stays an operator provisioning action (the tenant
  runtime role cannot write it, per migration 0003).

Each mutation writes one tenant audit row in the same transaction, so an
audit failure rolls back the mutation.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from .authz import (
    TenantAuthorizationError,
    authorize_organisation,
    permissions_for_role,
)
from .request_context import current_request_id

try:  # structlog is a runtime dependency; keep import style consistent
    import structlog

    _logger = structlog.get_logger(__name__)
except Exception:  # pragma: no cover
    _logger = None  # type: ignore[assignment]

ROLES = frozenset({"owner", "admin", "member", "viewer"})
STATUSES = frozenset({"active", "invited", "suspended", "removed"})
# Roles an administrator may invite, assign and manage (architecture matrix).
ADMIN_MANAGEABLE_ROLES = frozenset({"member", "viewer"})


class MembersNotFound(Exception):
    """The membership or organisation does not exist in the validated tenant."""


class MembersConflict(Exception):
    """The request conflicts with a membership lifecycle invariant."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class MembersValidationError(Exception):
    """The request references a value outside the validated member contract."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class MemberRecord:
    id: UUID
    organisation_id: UUID
    email: str
    display_name: str | None
    role: str
    status: str
    # Whether an operator has linked a verified account to this membership.
    # The raw account UUID and the legacy identity subject are not exposed.
    linked: bool
    # True only for the caller's own membership row (list endpoint).
    is_self: bool
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class MemberPage:
    items: list[MemberRecord]
    total: int


@dataclass(frozen=True)
class OrganisationRecord:
    id: UUID
    name: str
    slug: str
    status: str
    created_at: datetime
    updated_at: datetime
    # Caller's validated role and member/organisation permissions, so the
    # frontend can scope admin controls without weakening server checks.
    role: str
    permissions: tuple[str, ...]


_MEMBER_COLUMNS = (
    "id, organisation_id, email, display_name, role, status, "
    "account_id IS NOT NULL AS linked, created_at, updated_at"
)
_ORGANISATION_COLUMNS = "id, name, slug, status, created_at, updated_at"


def _member(row: Any) -> MemberRecord:
    return MemberRecord(
        id=row["id"],
        organisation_id=row["organisation_id"],
        email=row["email"],
        display_name=row["display_name"],
        role=row["role"],
        status=row["status"],
        linked=bool(row["linked"]),
        is_self=bool(row["is_self"]) if "is_self" in row else False,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _organisation(row: Any, role: str) -> OrganisationRecord:
    return OrganisationRecord(
        id=row["id"],
        name=row["name"],
        slug=row["slug"],
        status=row["status"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        role=role,
        permissions=tuple(
            sorted(
                permission
                for permission in permissions_for_role(role)
                if permission.startswith(("organisation.", "members.", "audit."))
            )
        ),
    )


class MembersStore:
    """Tenant member-administration reads and mutations after verification."""

    def __init__(
        self,
        session_factory: sessionmaker[Session] | None = None,
        *,
        tenant_resolver: Any | None = None,
    ) -> None:
        # SEC-001: when a tenant resolver is supplied, every operation opens
        # its session on the verified tenant database (tenant_routing.py);
        # the legacy factory path remains for shared-mode tests/demo.
        self._session_factory = session_factory
        self._tenant_resolver = tenant_resolver

    def _factory_for(self, account_id: UUID, organisation_id: UUID):
        if self._tenant_resolver is not None:
            return self._tenant_resolver.session_factory_for(account_id, organisation_id)
        return self._session_factory

    # ------------------------------------------------------------- helpers
    @staticmethod
    def _audit(
        session: Session,
        *,
        organisation_id: UUID,
        membership_id: UUID,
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
                "actor_member_id": str(membership_id),
                "action": action,
                "entity_type": entity_type,
                "entity_id": str(entity_id),
                # Correlate the audit row with the originating HTTP request.
                "request_id": current_request_id() or uuid4().hex,
                "details": json.dumps(details or {}, separators=(",", ":")),
            },
        )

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

    # -------------------------------------------------------- organisation
    def get_organisation(self, *, account_id: UUID, organisation_id: UUID) -> OrganisationRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission="organisation.read",
            )
            row = (
                session.execute(
                    text(
                        f"SELECT {_ORGANISATION_COLUMNS} FROM organisations "
                        " WHERE id = :organisation_id"
                    ),
                    {"organisation_id": str(context.organisation_id)},
                )
                .mappings()
                .first()
            )
        if row is None:
            raise MembersNotFound()
        return _organisation(row, context.role)

    def update_organisation(
        self, *, account_id: UUID, organisation_id: UUID, name: str
    ) -> OrganisationRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission="organisation.manage",
            )
            row = (
                session.execute(
                    text(
                        "UPDATE organisations SET name = :name, "
                        "       updated_at = now() "
                        " WHERE id = :organisation_id "
                        f"RETURNING {_ORGANISATION_COLUMNS}"
                    ),
                    {
                        "organisation_id": str(context.organisation_id),
                        "name": name,
                    },
                )
                .mappings()
                .first()
            )
            if row is None:
                raise MembersNotFound()
            self._audit(
                session,
                organisation_id=context.organisation_id,
                membership_id=context.membership_id,
                action="organisation.updated",
                entity_type="organisation",
                entity_id=context.organisation_id,
                details={"name": name},
            )
            return _organisation(row, context.role)

    # ------------------------------------------------------------- members
    def list_members(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> MemberPage:
        if status is not None and status not in STATUSES:
            raise MembersValidationError("invalid_status")
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission="members.read",
            )
            params = {
                "organisation_id": str(context.organisation_id),
                "actor_membership_id": str(context.membership_id),
                "status": status,
                "limit": limit,
                "offset": offset,
            }
            total_row = (
                session.execute(
                    text(
                        "SELECT count(*) AS total FROM organisation_members "
                        " WHERE organisation_id = :organisation_id "
                        "   AND (CAST(:status AS text) IS NULL OR status = :status)"
                    ),
                    params,
                )
                .mappings()
                .one()
            )
            rows = (
                session.execute(
                    text(
                        "SELECT id, organisation_id, email, display_name, "
                        "       role, status, "
                        "       account_id IS NOT NULL AS linked, "
                        "       id = :actor_membership_id AS is_self, "
                        "       created_at, updated_at "
                        "  FROM organisation_members "
                        " WHERE organisation_id = :organisation_id "
                        "   AND (CAST(:status AS text) IS NULL OR status = :status) "
                        " ORDER BY COALESCE(display_name, email), id "
                        " LIMIT :limit OFFSET :offset"
                    ),
                    params,
                )
                .mappings()
                .all()
            )
        return MemberPage(
            items=[_member(row) for row in rows], total=int(total_row["total"])
        )

    def create_member(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        identity_subject: str,
        email: str,
        display_name: str | None,
        role: str,
    ) -> MemberRecord:
        if role not in ROLES:
            raise MembersValidationError("invalid_role")
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission="members.invite",
            )
            if context.role == "admin" and role not in ADMIN_MANAGEABLE_ROLES:
                raise TenantAuthorizationError("permission_denied")
            try:
                row = (
                    session.execute(
                        text(
                            "INSERT INTO organisation_members "
                            "  (organisation_id, identity_subject, email, "
                            "   display_name, role, status) "
                            "VALUES "
                            "  (:organisation_id, :identity_subject, :email, "
                            "   :display_name, :role, 'invited') "
                            f"RETURNING {_MEMBER_COLUMNS}"
                        ),
                        {
                            "organisation_id": str(context.organisation_id),
                            "identity_subject": identity_subject,
                            "email": email,
                            "display_name": display_name,
                            "role": role,
                        },
                    )
                    .mappings()
                    .first()
                )
            except IntegrityError:
                session.rollback()
                raise MembersConflict("duplicate_member") from None
            if row is None:  # pragma: no cover - INSERT ... RETURNING always rows
                raise MembersConflict("duplicate_member")
            record = _member(row)
            self._audit(
                session,
                organisation_id=context.organisation_id,
                membership_id=context.membership_id,
                action="member.invited",
                entity_type="organisation_member",
                entity_id=record.id,
                details={"role": role, "status": "invited"},
            )
            try:
                from .email.auth_emails import enqueue_invitation_email

                enqueue_invitation_email(
                    session,
                    organisation_id=context.organisation_id,
                    membership_id=record.id,
                    email=record.email,
                    display_name=record.display_name,
                    role=role,
                    invited_by_member_id=context.membership_id,
                )
            except Exception:
                pass
            return record

    def update_member(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        member_id: UUID,
        role: str | None = None,
        status: str | None = None,
        display_name: str | None = None,
        email: str | None = None,
    ) -> MemberRecord:
        if role is None and status is None and display_name is None and email is None:
            raise MembersValidationError("empty_update")
        if role is not None and role not in ROLES:
            raise MembersValidationError("invalid_role")
        if status is not None and status not in STATUSES:
            raise MembersValidationError("invalid_status")
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission="members.manage",
            )
            if member_id == context.membership_id:
                raise MembersConflict("cannot_modify_self")
            # Serialise concurrent membership administration for this
            # organisation so the last-owner check below cannot race a
            # parallel demotion of another owner.
            session.execute(
                text("SELECT id FROM organisations  WHERE id = :organisation_id FOR UPDATE"),
                {"organisation_id": str(context.organisation_id)},
            )
            target = (
                session.execute(
                    text(
                        f"SELECT {_MEMBER_COLUMNS} FROM organisation_members "
                        " WHERE organisation_id = :organisation_id "
                        "   AND id = :member_id FOR UPDATE"
                    ),
                    {
                        "organisation_id": str(context.organisation_id),
                        "member_id": str(member_id),
                    },
                )
                .mappings()
                .first()
            )
            if target is None:
                raise MembersNotFound()
            if context.role == "admin" and (
                target["role"] not in ADMIN_MANAGEABLE_ROLES
                or (role is not None and role not in ADMIN_MANAGEABLE_ROLES)
            ):
                raise TenantAuthorizationError("permission_denied")
            if target["role"] == "owner" and context.role == "owner":
                demotes_owner = role is not None and role != "owner"
                disables_owner = status in {"suspended", "removed"}
                if demotes_owner or disables_owner:
                    active_owners = (
                        session.execute(
                            text(
                                "SELECT count(*) AS owner_count "
                                "  FROM organisation_members "
                                " WHERE organisation_id = :organisation_id "
                                "   AND role = 'owner' AND status = 'active'"
                            ),
                            {"organisation_id": str(context.organisation_id)},
                        )
                        .mappings()
                        .first()
                    )
                    if active_owners is None or int(active_owners["owner_count"]) <= 1:
                        raise MembersConflict("last_owner")
            details: dict[str, Any] = {}
            if role is not None and role != target["role"]:
                details["role_from"] = target["role"]
                details["role_to"] = role
            if status is not None and status != target["status"]:
                details["status_from"] = target["status"]
                details["status_to"] = status
            try:
                row = (
                    session.execute(
                        text(
                            "UPDATE organisation_members SET "
                            "       email = COALESCE(:email, email), "
                            "       display_name = COALESCE(:display_name, display_name), "
                            "       role = COALESCE(:role, role), "
                            "       status = COALESCE(:status, status), "
                            "       updated_at = now() "
                            " WHERE organisation_id = :organisation_id "
                            "   AND id = :member_id "
                            f"RETURNING {_MEMBER_COLUMNS}"
                        ),
                        {
                            "organisation_id": str(context.organisation_id),
                            "member_id": str(member_id),
                            "email": email,
                            "display_name": display_name,
                            "role": role,
                            "status": status,
                        },
                    )
                    .mappings()
                    .first()
                )
            except IntegrityError:
                session.rollback()
                raise MembersConflict("duplicate_member") from None
            if row is None:  # pragma: no cover - row was locked above
                raise MembersNotFound()
            record = _member(row)
            self._audit(
                session,
                organisation_id=context.organisation_id,
                membership_id=context.membership_id,
                action="member.updated",
                entity_type="organisation_member",
                entity_id=record.id,
                details=details,
            )
            # Capture the linked account (if any) for control-index sync.
            # account_id is not exposed in MemberRecord.
            _linked_account = None
            try:
                _linked_row = (
                    session.execute(
                        text(
                            "SELECT account_id, role, status FROM organisation_members "
                            " WHERE organisation_id = :organisation_id AND id = :member_id"
                        ),
                        {
                            "organisation_id": str(context.organisation_id),
                            "member_id": str(member_id),
                        },
                    )
                    .mappings()
                    .first()
                )
                if _linked_row is not None:
                    _linked_account = (
                        str(_linked_row["account_id"]) if _linked_row["account_id"] else None,
                        _linked_row["role"],
                        _linked_row["status"],
                    )
            except Exception:
                _linked_account = None
            result_record = record
        # After tenant transaction commits: best-effort routing-index sync.
        # Failure here never rolls back the tenant mutation; the tenant DB
        # remains authoritative and reconciliation (provision CLI) repairs
        # the index. Revocation still fails closed because
        # authorize_organisation re-checks inside the tenant database.
        if self._tenant_resolver is not None and _linked_account is not None:
            try:
                self._tenant_resolver.sync_membership(
                    account_id=UUID(_linked_account[0]),
                    organisation_id=organisation_id,
                    membership_id=result_record.id,
                    role=_linked_account[1],
                    status=_linked_account[2],
                )
            except Exception:
                if _logger is not None:
                    _logger.warning("membership_index_sync_failed")
        return result_record


__all__ = [
    "MemberPage",
    "MemberRecord",
    "MembersConflict",
    "MembersNotFound",
    "MembersStore",
    "MembersValidationError",
    "OrganisationRecord",
]
