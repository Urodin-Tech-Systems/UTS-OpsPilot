"""Tenant-side reads that require an already verified account.

Membership discovery uses only the account UUID returned by a validated session.
It never reads an account or tenant identifier from the request. The
transaction-local ``app.user_id`` value is set from the verified account before
querying; the database's self-membership policy limits rows to that account.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from .authz import (
    TenantAuthorizationError,
    authorize_organisation,
    permissions_for_role,
)
from .db import set_authenticated_user_context


@dataclass(frozen=True)
class OrganisationMembership:
    organisation_id: UUID
    membership_id: UUID
    name: str
    slug: str
    role: str


@dataclass(frozen=True)
class InventoryAccess:
    organisation_id: UUID
    name: str
    slug: str
    role: str
    permissions: tuple[str, ...]


class TenantStore:
    """Tenant-pool reads performed after session verification."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def list_active_organisations(self, account_id: UUID) -> list[OrganisationMembership]:
        """Return only organisations the verified account actively belongs to."""
        with self._session_factory() as session, session.begin():
            set_authenticated_user_context(session, account_id)
            rows = (
                session.execute(
                    text(
                        "SELECT o.id AS organisation_id, "
                        "       m.id AS membership_id, "
                        "       o.name, o.slug, m.role "
                        "  FROM organisation_members AS m "
                        "  JOIN organisations AS o ON o.id = m.organisation_id "
                        " WHERE m.account_id = :account_id "
                        "   AND m.status = 'active' "
                        "   AND o.status = 'active' "
                        " ORDER BY o.name, o.id"
                    ),
                    {"account_id": str(account_id)},
                )
                .mappings()
                .all()
            )
        return [
            OrganisationMembership(
                organisation_id=row["organisation_id"],
                membership_id=row["membership_id"],
                name=row["name"],
                slug=row["slug"],
                role=row["role"],
            )
            for row in rows
        ]

    def get_inventory_access(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
    ) -> InventoryAccess:
        """Return safe inventory access metadata for the validated tenant only.

        ``authorize_organisation`` validates the active membership, active
        organisation and ``inventory.read`` before it sets transaction-local
        tenant context. The organisation query then runs under RLS.
        """
        with self._session_factory() as session, session.begin():
            context = authorize_organisation(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission="inventory.read",
            )
            row = (
                session.execute(
                    text(
                        "SELECT id AS organisation_id, name, slug "
                        "FROM organisations WHERE id = :organisation_id"
                    ),
                    {"organisation_id": str(context.organisation_id)},
                )
                .mappings()
                .first()
            )
        if row is None:
            raise TenantAuthorizationError("organisation_not_found")
        return InventoryAccess(
            organisation_id=row["organisation_id"],
            name=row["name"],
            slug=row["slug"],
            role=context.role,
            permissions=tuple(
                sorted(
                    permission
                    for permission in permissions_for_role(context.role)
                    if permission.startswith("inventory.")
                )
            ),
        )
