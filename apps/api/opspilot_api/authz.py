"""Named organisation permissions and trusted tenant-context establishment.

The request-supplied organisation UUID is only a selector. Tenant context is set
from the database membership row only after the verified account, active
membership, active organisation, and required permission have all been checked.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from .db import set_authenticated_user_context, set_tenant_context

PERMISSION_MATRIX: dict[str, frozenset[str]] = {
    "owner": frozenset(
        {
            "organisation.read",
            "operations.read",
            "operations.write",
            "inventory.read",
            "inventory.write",
            "inventory.manage",
            "services.read",
            "services.write",
            "services.manage",
            "incidents.read",
            "incidents.write",
            "incidents.manage",
            "notifications.read",
            "notifications.write",
            "reports.read",
            "reports.export",
            "integrations.read",
            "integrations.write",
            "automations.read",
            "automations.write",
            "email.read",
            "email.manage",
            "email.history.read",
            "email.retry",
            "worker.read",
            "scheduled_reports.read",
            "scheduled_reports.manage",
            "members.read",
            "members.invite",
            "members.manage",
            "audit.read",
            "organisation.manage",
            "owner.transfer",
        }
    ),
    "admin": frozenset(
        {
            "organisation.read",
            "operations.read",
            "operations.write",
            "inventory.read",
            "inventory.write",
            "inventory.manage",
            "services.read",
            "services.write",
            "services.manage",
            "incidents.read",
            "incidents.write",
            "incidents.manage",
            "notifications.read",
            "notifications.write",
            "reports.read",
            "reports.export",
            "integrations.read",
            "integrations.write",
            "automations.read",
            "automations.write",
            "email.read",
            "email.manage",
            "email.history.read",
            "email.retry",
            "worker.read",
            "scheduled_reports.read",
            "scheduled_reports.manage",
            "members.read",
            "members.invite",
            "members.manage",
            "audit.read",
        }
    ),
    "member": frozenset(
        {
            "organisation.read",
            "operations.read",
            "operations.write",
            "inventory.read",
            "inventory.write",
            "services.read",
            "services.write",
            "incidents.read",
            "incidents.write",
            "notifications.read",
            "notifications.write",
            "reports.read",
            "reports.export",
            "integrations.read",
            "integrations.write",
            "automations.read",
            "automations.write",
        }
    ),
    "viewer": frozenset(
        {
            "organisation.read",
            "operations.read",
            "inventory.read",
            "services.read",
            "incidents.read",
            "notifications.read",
            "notifications.write",
            "reports.read",
            "integrations.read",
            "automations.read",
        }
    ),
}


class TenantAuthorizationError(Exception):
    """Raised when a verified account is not authorised for an organisation."""


@dataclass(frozen=True)
class TenantContext:
    organisation_id: UUID
    account_id: UUID
    membership_id: UUID
    role: str


def permissions_for_role(role: str) -> frozenset[str]:
    """Return the named permissions for a role; unknown roles deny by default."""
    return PERMISSION_MATRIX.get(role, frozenset())


def authorize_organisation(
    session: Session,
    *,
    account_id: UUID,
    organisation_id: UUID,
    permission: str,
) -> TenantContext:
    """Validate membership and permission, then set transaction-local tenant context.

    The caller must already have an open transaction. ``account_id`` must come
    from a validated session; ``organisation_id`` is only a selector.
    """
    set_authenticated_user_context(session, account_id)

    row = (
        session.execute(
            text(
                "SELECT m.id AS membership_id, "
                "       m.role, "
                "       m.status AS membership_status, "
                "       o.id AS organisation_id, "
                "       o.status AS organisation_status "
                "  FROM organisation_members AS m "
                "  JOIN organisations AS o ON o.id = m.organisation_id "
                " WHERE m.organisation_id = :organisation_id "
                "   AND m.account_id = :account_id"
            ),
            {
                "organisation_id": str(organisation_id),
                "account_id": str(account_id),
            },
        )
        .mappings()
        .first()
    )

    if row is None:
        raise TenantAuthorizationError("membership_not_found")
    if row["membership_status"] != "active":
        raise TenantAuthorizationError("membership_inactive")
    if row["organisation_status"] != "active":
        raise TenantAuthorizationError("organisation_inactive")
    if permission not in permissions_for_role(row["role"]):
        raise TenantAuthorizationError("permission_denied")

    validated_tenant = UUID(str(row["organisation_id"]))
    set_tenant_context(session, validated_tenant)
    return TenantContext(
        organisation_id=validated_tenant,
        account_id=account_id,
        membership_id=row["membership_id"],
        role=row["role"],
    )
