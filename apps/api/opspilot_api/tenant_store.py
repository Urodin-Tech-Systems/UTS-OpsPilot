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

from .db import set_authenticated_user_context


@dataclass(frozen=True)
class OrganisationMembership:
    organisation_id: UUID
    membership_id: UUID
    name: str
    slug: str
    role: str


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
