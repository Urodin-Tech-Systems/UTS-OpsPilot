"""Tenant-side reads that require an already verified account.

Membership discovery uses only the account UUID returned by a validated session.
It never reads an account or tenant identifier from the request. The
transaction-local ``app.user_id`` value is set from the verified account before
querying; the database's self-membership policy limits rows to that account.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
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

    def __init__(
        self,
        session_factory: sessionmaker[Session] | None = None,
        *,
        tenant_resolver: Any | None = None,
    ) -> None:
        # SEC-001: in per-tenant mode discovery fans out via the control
        # membership_index (resolver.tenant_ids_for_account) and each
        # organisation row is read from that tenant's own database. The
        # legacy shared factory remains for shared-mode demo/dev/tests.
        self._session_factory = session_factory
        self._tenant_resolver = tenant_resolver

    def list_active_organisations(self, account_id: UUID) -> list[OrganisationMembership]:
        """Return only organisations the verified account actively belongs to."""
        if self._tenant_resolver is not None and not getattr(
            self._tenant_resolver, "is_shared", False
        ):
            return self._list_active_organisations_per_tenant(account_id)
        with self._session_factory() as session, session.begin():  # type: ignore[misc]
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

    def _list_active_organisations_per_tenant(
        self, account_id: UUID
    ) -> list[OrganisationMembership]:
        results: list[OrganisationMembership] = []
        for organisation_id in self._tenant_resolver.tenant_ids_for_account(account_id):
            factory = self._tenant_resolver.session_factory_for(account_id, organisation_id)
            with factory() as session, session.begin():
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
                            "   AND m.organisation_id = :organisation_id "
                            "   AND m.status = 'active' "
                            "   AND o.status = 'active' "
                            " ORDER BY o.name, o.id"
                        ),
                        {
                            "account_id": str(account_id),
                            "organisation_id": str(organisation_id),
                        },
                    )
                    .mappings()
                    .all()
                )
            results.extend(
                OrganisationMembership(
                    organisation_id=row["organisation_id"],
                    membership_id=row["membership_id"],
                    name=row["name"],
                    slug=row["slug"],
                    role=row["role"],
                )
                for row in rows
            )
        results.sort(key=lambda item: (item.name, str(item.organisation_id)))
        return results

    def get_inventory_access(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
    ) -> InventoryAccess:
        return self._get_access(
            account_id=account_id,
            organisation_id=organisation_id,
            permission="inventory.read",
            prefix="inventory.",
        )

    def get_services_access(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
    ) -> InventoryAccess:
        return self._get_access(
            account_id=account_id,
            organisation_id=organisation_id,
            permission="services.read",
            prefix="services.",
        )

    def get_incidents_access(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
    ) -> InventoryAccess:
        return self._get_access(
            account_id=account_id,
            organisation_id=organisation_id,
            permission="incidents.read",
            prefix="incidents.",
            extra_permissions=("members.read",),
        )

    def get_notifications_access(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
    ) -> InventoryAccess:
        return self._get_access(
            account_id=account_id,
            organisation_id=organisation_id,
            permission="notifications.read",
            prefix="notifications.",
        )

    def get_reports_access(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
    ) -> InventoryAccess:
        return self._get_access(
            account_id=account_id,
            organisation_id=organisation_id,
            permission="reports.read",
            prefix="reports.",
        )

    def get_integrations_access(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
    ) -> InventoryAccess:
        return self._get_access(
            account_id=account_id,
            organisation_id=organisation_id,
            permission="integrations.read",
            prefix="integrations.",
        )

    def get_automations_access(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
    ) -> InventoryAccess:
        return self._get_access(
            account_id=account_id,
            organisation_id=organisation_id,
            permission="automations.read",
            prefix="automations.",
        )

    def get_email_access(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
    ) -> InventoryAccess:
        return self._get_access(
            account_id=account_id,
            organisation_id=organisation_id,
            permission="email.read",
            prefix="email.",
            extra_permissions=(
                "worker.read",
                "scheduled_reports.read",
                "scheduled_reports.manage",
            ),
        )

    def _get_access(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        permission: str,
        prefix: str,
        extra_permissions: tuple[str, ...] = (),
    ) -> InventoryAccess:
        """Return safe access metadata for the validated tenant only.

        ``authorize_organisation`` validates the active membership, active
        organisation and the requested read permission before it sets
        transaction-local
        tenant context. The organisation query then runs under RLS.
        """
        factory = (
            self._tenant_resolver.session_factory_for(account_id, organisation_id)
            if self._tenant_resolver is not None
            else self._session_factory
        )
        with factory() as session, session.begin():  # type: ignore[misc]
            context = authorize_organisation(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission=permission,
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
                    if permission.startswith(prefix)
                    or permission in extra_permissions
                )
            ),
        )
