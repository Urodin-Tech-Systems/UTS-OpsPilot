"""Organisation-scoped inventory persistence and lifecycle rules.

Every operation first calls :func:`authorize_organisation` with the required
named permission. Only after the active membership, active organisation and
permission checks pass does the helper set transaction-local tenant context and
run tenant-scoped SQL under RLS.

Archive is an UPDATE, never a DELETE. There is no hard-delete path. A site may
not be archived while it still has active or maintenance assets. Each mutation
writes one tenant audit row in the same transaction, so an audit failure rolls
back the mutation.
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

from .authz import TenantAuthorizationError, authorize_organisation
from .request_context import current_request_id


class InventoryNotFound(Exception):
    """The record does not exist in the validated tenant."""


class InventoryConflict(Exception):
    """The request conflicts with the record lifecycle or an invariant."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class InventoryValidationError(Exception):
    """The request references a value outside the validated tenant contract."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _translate_integrity_error(exc: IntegrityError) -> Exception:
    """Map a database constraint violation to a safe domain error.

    The store must not claim every integrity failure is a duplicate name. Only a
    PostgreSQL unique violation (SQLSTATE ``23505``) is a name conflict. A
    foreign-key violation on the composite asset/site reference means the
    selected site is not usable in this tenant, and any other constraint
    violation is reported as a generic, client-safe validation failure.
    """

    original = exc.orig
    sqlstate = getattr(original, "sqlstate", None)
    diag = getattr(original, "diag", None)
    constraint_name = getattr(diag, "constraint_name", None)
    if sqlstate == "23505":
        return InventoryConflict("duplicate_name")
    if constraint_name == "assets_organisation_site_fk":
        return InventoryValidationError("invalid_site")
    return InventoryValidationError("constraint_violation")


@dataclass(frozen=True)
class SiteRecord:
    id: UUID
    organisation_id: UUID
    name: str
    address: str | None
    status: str
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class AssetRecord:
    id: UUID
    organisation_id: UUID
    site_id: UUID | None
    name: str
    asset_type: str
    status: str
    hostname: str | None
    serial_number: str | None
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime
    # Accountable custodian, managed only through the transfer lifecycle
    # (see transfers_store.py); the plain asset CRUD never sets it.
    custodian_member_id: UUID | None = None
    # Display label for the custodian (display_name or email), populated on
    # read paths only (list/get) via a LEFT JOIN, mirroring
    # transfers_store.py. Write paths return None; clients fall back to
    # their transferred-history label. This lets collapsed list rows show
    # who is accountable without requiring members.read (viewers included).
    custodian_label: str | None = None


@dataclass(frozen=True)
class SitePage:
    items: list[SiteRecord]
    total: int


@dataclass(frozen=True)
class AssetPage:
    items: list[AssetRecord]
    total: int


def _normalise_search(search: str | None) -> str | None:
    if search is None:
        return None
    stripped = search.strip()
    return stripped or None


def _search_pattern(term: str) -> str:
    # Escape LIKE wildcards so user input is matched literally; the value is
    # still bound as a query parameter (never interpolated into SQL text).
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


_SITE_COLUMNS = (
    "id, organisation_id, name, address, status, archived_at, created_at, updated_at"
)
_ASSET_COLUMNS = (
    "id, organisation_id, site_id, name, asset_type, status, hostname, "
    "serial_number, archived_at, created_at, updated_at, custodian_member_id"
)
# Read-path columns qualified with the assets alias so the custodian LEFT
# JOIN cannot make organisation_id (present on both tables) ambiguous.
_ASSET_READ_COLUMNS = (
    "a.id, a.organisation_id, a.site_id, a.name, a.asset_type, a.status, "
    "a.hostname, a.serial_number, a.archived_at, a.created_at, a.updated_at, "
    "a.custodian_member_id"
)


def _site(row: Any) -> SiteRecord:
    return SiteRecord(
        id=row["id"],
        organisation_id=row["organisation_id"],
        name=row["name"],
        address=row["address"],
        status=row["status"],
        archived_at=row["archived_at"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _asset(row: Any) -> AssetRecord:
    return AssetRecord(
        id=row["id"],
        organisation_id=row["organisation_id"],
        site_id=row["site_id"],
        name=row["name"],
        asset_type=row["asset_type"],
        status=row["status"],
        hostname=row["hostname"],
        serial_number=row["serial_number"],
        archived_at=row["archived_at"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        custodian_member_id=row["custodian_member_id"]
        if "custodian_member_id" in row
        else None,
        custodian_label=row["custodian_label"]
        if "custodian_label" in row
        else None,
    )


class InventoryStore:
    """Tenant inventory reads and mutations after session verification."""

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
                # BE15-03: correlate the audit row with the HTTP request
                # that caused it; fall back to a fresh ID outside a request.
                "request_id": current_request_id() or uuid4().hex,
                "details": json.dumps(details or {}, separators=(",", ":")),
            },
        )

    def _authorize(
        self,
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
    def _validate_site_status(status: str | None) -> None:
        if status is not None and status not in {"active", "archived"}:
            raise InventoryValidationError("invalid_status")

    @staticmethod
    def _validate_asset_status(status: str | None) -> None:
        if status is not None and status not in {"active", "maintenance"}:
            raise InventoryValidationError("invalid_status")

    # --------------------------------------------------------------- sites
    def list_sites(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> SitePage:
        self._validate_site_status(status)
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission="inventory.read",
            )
            params = {
                "organisation_id": str(context.organisation_id),
                "status": status,
                "limit": limit,
                "offset": offset,
            }
            total_row = (
                session.execute(
                    text(
                        "SELECT count(*) AS total FROM sites "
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
                        f"SELECT {_SITE_COLUMNS} FROM sites "
                        " WHERE organisation_id = :organisation_id "
                        "   AND (CAST(:status AS text) IS NULL OR status = :status) "
                        " ORDER BY name_key, id "
                        " LIMIT :limit OFFSET :offset"
                    ),
                    params,
                )
                .mappings()
                .all()
            )
        return SitePage(
            items=[_site(row) for row in rows], total=int(total_row["total"])
        )

    def get_site(
        self, *, account_id: UUID, organisation_id: UUID, site_id: UUID
    ) -> SiteRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission="inventory.read",
            )
            row = (
                session.execute(
                    text(
                        f"SELECT {_SITE_COLUMNS} FROM sites "
                        " WHERE organisation_id = :organisation_id AND id = :site_id"
                    ),
                    {
                        "organisation_id": str(context.organisation_id),
                        "site_id": str(site_id),
                    },
                )
                .mappings()
                .first()
            )
        if row is None:
            raise InventoryNotFound("site_not_found")
        return _site(row)

    def create_site(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        name: str,
        address: str | None,
    ) -> SiteRecord:
        try:
            with self._factory_for(account_id, organisation_id)() as session, session.begin():
                context = self._authorize(
                    session,
                    account_id=account_id,
                    organisation_id=organisation_id,
                    permission="inventory.manage",
                )
                row = (
                    session.execute(
                        text(
                            "INSERT INTO sites (organisation_id, name, address) "
                            "VALUES (:organisation_id, :name, :address) "
                            f"RETURNING {_SITE_COLUMNS}"
                        ),
                        {
                            "organisation_id": str(context.organisation_id),
                            "name": name,
                            "address": address,
                        },
                    )
                    .mappings()
                    .one()
                )
                self._audit(
                    session,
                    organisation_id=context.organisation_id,
                    membership_id=context.membership_id,
                    action="inventory.site.created",
                    entity_type="site",
                    entity_id=row["id"],
                )
        except IntegrityError as exc:
            raise _translate_integrity_error(exc) from None
        return _site(row)

    def update_site(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        site_id: UUID,
        name: str | None = None,
        address: str | None = None,
        address_provided: bool = False,
    ) -> SiteRecord:
        try:
            with self._factory_for(account_id, organisation_id)() as session, session.begin():
                context = self._authorize(
                    session,
                    account_id=account_id,
                    organisation_id=organisation_id,
                    permission="inventory.manage",
                )
                current = (
                    session.execute(
                        text(
                            "SELECT id, name, address, status FROM sites "
                            " WHERE organisation_id = :organisation_id AND id = :site_id "
                            " FOR UPDATE"
                        ),
                        {
                            "organisation_id": str(context.organisation_id),
                            "site_id": str(site_id),
                        },
                    )
                    .mappings()
                    .first()
                )
                if current is None:
                    raise InventoryNotFound("site_not_found")
                if current["status"] == "archived":
                    raise InventoryConflict("record_archived")

                new_name = name if name is not None else current["name"]
                new_address = address if address_provided else current["address"]
                row = (
                    session.execute(
                        text(
                            "UPDATE sites SET name = :name, address = :address, "
                            "       updated_at = now() "
                            " WHERE organisation_id = :organisation_id AND id = :site_id "
                            f"RETURNING {_SITE_COLUMNS}"
                        ),
                        {
                            "organisation_id": str(context.organisation_id),
                            "site_id": str(site_id),
                            "name": new_name,
                            "address": new_address,
                        },
                    )
                    .mappings()
                    .one()
                )
                self._audit(
                    session,
                    organisation_id=context.organisation_id,
                    membership_id=context.membership_id,
                    action="inventory.site.updated",
                    entity_type="site",
                    entity_id=row["id"],
                )
        except IntegrityError as exc:
            raise _translate_integrity_error(exc) from None
        return _site(row)

    def archive_site(
        self, *, account_id: UUID, organisation_id: UUID, site_id: UUID
    ) -> SiteRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission="inventory.manage",
            )
            current = (
                session.execute(
                    text(
                        "SELECT status FROM sites "
                        " WHERE organisation_id = :organisation_id AND id = :site_id "
                        " FOR UPDATE"
                    ),
                    {
                        "organisation_id": str(context.organisation_id),
                        "site_id": str(site_id),
                    },
                )
                .mappings()
                .first()
            )
            if current is None:
                raise InventoryNotFound("site_not_found")
            if current["status"] == "archived":
                raise InventoryConflict("record_archived")

            blocking_assets = session.execute(
                text(
                    "SELECT 1 FROM assets "
                    " WHERE organisation_id = :organisation_id AND site_id = :site_id "
                    "   AND status IN ('active', 'maintenance') "
                    " LIMIT 1"
                ),
                {
                    "organisation_id": str(context.organisation_id),
                    "site_id": str(site_id),
                },
            ).first()
            if blocking_assets is not None:
                raise InventoryConflict("site_has_active_assets")

            row = (
                session.execute(
                    text(
                        "UPDATE sites "
                        "   SET status = 'archived', archived_at = now(), updated_at = now() "
                        " WHERE organisation_id = :organisation_id AND id = :site_id "
                        f"RETURNING {_SITE_COLUMNS}"
                    ),
                    {
                        "organisation_id": str(context.organisation_id),
                        "site_id": str(site_id),
                    },
                )
                .mappings()
                .one()
            )
            self._audit(
                session,
                organisation_id=context.organisation_id,
                membership_id=context.membership_id,
                action="inventory.site.archived",
                entity_type="site",
                entity_id=row["id"],
            )
        return _site(row)

    def restore_site(
        self, *, account_id: UUID, organisation_id: UUID, site_id: UUID
    ) -> SiteRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission="inventory.manage",
            )
            current = (
                session.execute(
                    text(
                        "SELECT status FROM sites "
                        " WHERE organisation_id = :organisation_id AND id = :site_id "
                        " FOR UPDATE"
                    ),
                    {
                        "organisation_id": str(context.organisation_id),
                        "site_id": str(site_id),
                    },
                )
                .mappings()
                .first()
            )
            if current is None:
                raise InventoryNotFound("site_not_found")
            if current["status"] != "archived":
                raise InventoryConflict("record_not_archived")

            row = (
                session.execute(
                    text(
                        "UPDATE sites "
                        "   SET status = 'active', archived_at = NULL, updated_at = now() "
                        " WHERE organisation_id = :organisation_id AND id = :site_id "
                        f"RETURNING {_SITE_COLUMNS}"
                    ),
                    {
                        "organisation_id": str(context.organisation_id),
                        "site_id": str(site_id),
                    },
                )
                .mappings()
                .one()
            )
            self._audit(
                session,
                organisation_id=context.organisation_id,
                membership_id=context.membership_id,
                action="inventory.site.restored",
                entity_type="site",
                entity_id=row["id"],
            )
        return _site(row)

    # -------------------------------------------------------------- assets
    def _require_active_site(
        self, session: Session, *, organisation_id: UUID, site_id: UUID
    ) -> None:
        # FOR SHARE serialises asset writes against a concurrent site archive.
        # Without it, a site could be archived between this check and the asset
        # INSERT/UPDATE, leaving an active asset attached to an archived site.
        site = (
            session.execute(
                text(
                    "SELECT status FROM sites "
                    " WHERE organisation_id = :organisation_id AND id = :site_id "
                    " FOR SHARE"
                ),
                {"organisation_id": str(organisation_id), "site_id": str(site_id)},
            )
            .mappings()
            .first()
        )
        if site is None or site["status"] != "active":
            raise InventoryValidationError("invalid_site")

    def list_assets(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        status: str | None = None,
        site_id: UUID | None = None,
        search: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> AssetPage:
        self._validate_asset_status(status)
        term = _normalise_search(search)
        pattern = _search_pattern(term) if term is not None else None
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission="inventory.read",
            )
            params = {
                "organisation_id": str(context.organisation_id),
                "status": status,
                "site_id": str(site_id) if site_id is not None else None,
                "search_pattern": pattern,
                "limit": limit,
                "offset": offset,
            }
            # Search matches name, hostname, serial number, type and the
            # asset id text. The pattern is a bound parameter with LIKE
            # wildcards escaped, so input can never alter the query shape.
            search_clause = (
                "("
                " CAST(:search_pattern AS text) IS NULL OR ("
                "  a.name ILIKE :search_pattern ESCAPE '\\'"
                "  OR a.hostname ILIKE :search_pattern ESCAPE '\\'"
                "  OR a.serial_number ILIKE :search_pattern ESCAPE '\\'"
                "  OR a.asset_type ILIKE :search_pattern ESCAPE '\\'"
                "  OR CAST(a.id AS text) ILIKE :search_pattern ESCAPE '\\'"
                " )"
                ")"
            )
            total_row = (
                session.execute(
                    text(
                        "SELECT count(*) AS total FROM assets a "
                        " WHERE a.organisation_id = :organisation_id "
                        "   AND (CAST(:status AS text) IS NULL OR a.status = :status) "
                        "   AND ("
                        "        CAST(:site_id AS uuid) IS NULL "
                        "        OR a.site_id = CAST(:site_id AS uuid)"
                        "       ) "
                        f"   AND {search_clause}"
                    ),
                    params,
                )
                .mappings()
                .one()
            )
            rows = (
                session.execute(
                    text(
                        f"SELECT {_ASSET_READ_COLUMNS}, "
                        "       COALESCE(cm.display_name, cm.email) AS custodian_label "
                        "  FROM assets a "
                        "  LEFT JOIN organisation_members cm "
                        "    ON cm.id = a.custodian_member_id "
                        "   AND cm.organisation_id = a.organisation_id "
                        " WHERE a.organisation_id = :organisation_id "
                        "   AND (CAST(:status AS text) IS NULL OR a.status = :status) "
                        "   AND ("
                        "        CAST(:site_id AS uuid) IS NULL "
                        "        OR a.site_id = CAST(:site_id AS uuid)"
                        "       ) "
                        f"   AND {search_clause} "
                        " ORDER BY a.name_key, a.id "
                        " LIMIT :limit OFFSET :offset"
                    ),
                    params,
                )
                .mappings()
                .all()
            )
        return AssetPage(
            items=[_asset(row) for row in rows], total=int(total_row["total"])
        )

    def get_asset(
        self, *, account_id: UUID, organisation_id: UUID, asset_id: UUID
    ) -> AssetRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission="inventory.read",
            )
            row = (
                session.execute(
                    text(
                        f"SELECT {_ASSET_READ_COLUMNS}, "
                        "       COALESCE(cm.display_name, cm.email) AS custodian_label "
                        "  FROM assets a "
                        "  LEFT JOIN organisation_members cm "
                        "    ON cm.id = a.custodian_member_id "
                        "   AND cm.organisation_id = a.organisation_id "
                        " WHERE a.organisation_id = :organisation_id AND a.id = :asset_id"
                    ),
                    {
                        "organisation_id": str(context.organisation_id),
                        "asset_id": str(asset_id),
                    },
                )
                .mappings()
                .first()
            )
        if row is None:
            raise InventoryNotFound("asset_not_found")
        return _asset(row)

    def create_asset(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        name: str,
        asset_type: str,
        status: str,
        site_id: UUID | None,
        hostname: str | None,
        serial_number: str | None,
    ) -> AssetRecord:
        self._validate_asset_status(status)
        try:
            with self._factory_for(account_id, organisation_id)() as session, session.begin():
                context = self._authorize(
                    session,
                    account_id=account_id,
                    organisation_id=organisation_id,
                    permission="inventory.write",
                )
                if site_id is not None:
                    self._require_active_site(
                        session,
                        organisation_id=context.organisation_id,
                        site_id=site_id,
                    )
                row = (
                    session.execute(
                        text(
                            "INSERT INTO assets "
                            "  (organisation_id, site_id, name, asset_type, status, "
                            "   hostname, serial_number) "
                            "VALUES "
                            "  (:organisation_id, :site_id, :name, :asset_type, :status, "
                            "   :hostname, :serial_number) "
                            f"RETURNING {_ASSET_COLUMNS}"
                        ),
                        {
                            "organisation_id": str(context.organisation_id),
                            "site_id": str(site_id) if site_id is not None else None,
                            "name": name,
                            "asset_type": asset_type,
                            "status": status,
                            "hostname": hostname,
                            "serial_number": serial_number,
                        },
                    )
                    .mappings()
                    .one()
                )
                self._audit(
                    session,
                    organisation_id=context.organisation_id,
                    membership_id=context.membership_id,
                    action="inventory.asset.created",
                    entity_type="asset",
                    entity_id=row["id"],
                )
        except IntegrityError as exc:
            raise _translate_integrity_error(exc) from None
        return _asset(row)

    def update_asset(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        asset_id: UUID,
        name: str | None = None,
        asset_type: str | None = None,
        status: str | None = None,
        hostname: str | None = None,
        hostname_provided: bool = False,
        serial_number: str | None = None,
        serial_number_provided: bool = False,
        site_id: UUID | None = None,
        site_id_provided: bool = False,
    ) -> AssetRecord:
        self._validate_asset_status(status)
        try:
            with self._factory_for(account_id, organisation_id)() as session, session.begin():
                context = self._authorize(
                    session,
                    account_id=account_id,
                    organisation_id=organisation_id,
                    permission="inventory.write",
                )
                current = (
                    session.execute(
                        text(
                            "SELECT name, asset_type, status, hostname, serial_number, site_id "
                            "  FROM assets "
                            " WHERE organisation_id = :organisation_id AND id = :asset_id "
                            " FOR UPDATE"
                        ),
                        {
                            "organisation_id": str(context.organisation_id),
                            "asset_id": str(asset_id),
                        },
                    )
                    .mappings()
                    .first()
                )
                if current is None:
                    raise InventoryNotFound("asset_not_found")
                if current["status"] == "archived":
                    raise InventoryConflict("record_archived")

                new_site_id = site_id if site_id_provided else current["site_id"]
                if site_id_provided and new_site_id is not None:
                    self._require_active_site(
                        session,
                        organisation_id=context.organisation_id,
                        site_id=new_site_id,
                    )

                row = (
                    session.execute(
                        text(
                            "UPDATE assets SET "
                            "  name = :name, asset_type = :asset_type, status = :status, "
                            "  hostname = :hostname, serial_number = :serial_number, "
                            "  site_id = :site_id, updated_at = now() "
                            " WHERE organisation_id = :organisation_id AND id = :asset_id "
                            f"RETURNING {_ASSET_COLUMNS}"
                        ),
                        {
                            "organisation_id": str(context.organisation_id),
                            "asset_id": str(asset_id),
                            "name": name if name is not None else current["name"],
                            "asset_type": (
                                asset_type if asset_type is not None else current["asset_type"]
                            ),
                            "status": status if status is not None else current["status"],
                            "hostname": (
                                hostname if hostname_provided else current["hostname"]
                            ),
                            "serial_number": (
                                serial_number
                                if serial_number_provided
                                else current["serial_number"]
                            ),
                            "site_id": (
                                str(new_site_id) if new_site_id is not None else None
                            ),
                        },
                    )
                    .mappings()
                    .one()
                )
                self._audit(
                    session,
                    organisation_id=context.organisation_id,
                    membership_id=context.membership_id,
                    action="inventory.asset.updated",
                    entity_type="asset",
                    entity_id=row["id"],
                )
        except IntegrityError as exc:
            raise _translate_integrity_error(exc) from None
        return _asset(row)

    def archive_asset(
        self, *, account_id: UUID, organisation_id: UUID, asset_id: UUID
    ) -> AssetRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission="inventory.manage",
            )
            current = (
                session.execute(
                    text(
                        "SELECT status FROM assets "
                        " WHERE organisation_id = :organisation_id AND id = :asset_id "
                        " FOR UPDATE"
                    ),
                    {
                        "organisation_id": str(context.organisation_id),
                        "asset_id": str(asset_id),
                    },
                )
                .mappings()
                .first()
            )
            if current is None:
                raise InventoryNotFound("asset_not_found")
            if current["status"] == "archived":
                raise InventoryConflict("record_archived")

            row = (
                session.execute(
                    text(
                        "UPDATE assets "
                        "   SET status = 'archived', archived_at = now(), updated_at = now() "
                        " WHERE organisation_id = :organisation_id AND id = :asset_id "
                        f"RETURNING {_ASSET_COLUMNS}"
                    ),
                    {
                        "organisation_id": str(context.organisation_id),
                        "asset_id": str(asset_id),
                    },
                )
                .mappings()
                .one()
            )
            self._audit(
                session,
                organisation_id=context.organisation_id,
                membership_id=context.membership_id,
                action="inventory.asset.archived",
                entity_type="asset",
                entity_id=row["id"],
            )
        return _asset(row)

    def restore_asset(
        self, *, account_id: UUID, organisation_id: UUID, asset_id: UUID
    ) -> AssetRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission="inventory.manage",
            )
            current = (
                session.execute(
                    text(
                        "SELECT status, site_id FROM assets "
                        " WHERE organisation_id = :organisation_id AND id = :asset_id "
                        " FOR UPDATE"
                    ),
                    {
                        "organisation_id": str(context.organisation_id),
                        "asset_id": str(asset_id),
                    },
                )
                .mappings()
                .first()
            )
            if current is None:
                raise InventoryNotFound("asset_not_found")
            if current["status"] != "archived":
                raise InventoryConflict("record_not_archived")

            # A site can only be archived once all of its assets are archived.
            # Restoring an asset must not bypass that rule by re-activating an
            # asset beneath an archived site.
            if current["site_id"] is not None:
                site = (
                    session.execute(
                        text(
                            "SELECT status FROM sites "
                            " WHERE organisation_id = :organisation_id AND id = :site_id "
                            " FOR SHARE"
                        ),
                        {
                            "organisation_id": str(context.organisation_id),
                            "site_id": str(current["site_id"]),
                        },
                    )
                    .mappings()
                    .first()
                )
                if site is None or site["status"] != "active":
                    raise InventoryConflict("site_archived")

            row = (
                session.execute(
                    text(
                        "UPDATE assets "
                        "   SET status = 'active', archived_at = NULL, updated_at = now() "
                        " WHERE organisation_id = :organisation_id AND id = :asset_id "
                        f"RETURNING {_ASSET_COLUMNS}"
                    ),
                    {
                        "organisation_id": str(context.organisation_id),
                        "asset_id": str(asset_id),
                    },
                )
                .mappings()
                .one()
            )
            self._audit(
                session,
                organisation_id=context.organisation_id,
                membership_id=context.membership_id,
                action="inventory.asset.restored",
                entity_type="asset",
                entity_id=row["id"],
            )
        return _asset(row)


__all__ = [
    "AssetPage",
    "AssetRecord",
    "InventoryConflict",
    "InventoryNotFound",
    "InventoryStore",
    "InventoryValidationError",
    "SitePage",
    "SiteRecord",
    "TenantAuthorizationError",
]
