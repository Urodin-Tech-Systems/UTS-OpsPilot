"""Asset accountability transfers (custodian and/or site changes).

Every operation first calls :func:`authorize_organisation` with the required
named permission (``inventory.read`` to list, ``inventory.manage`` to
initiate/complete/cancel), then sets transaction-local tenant context and
runs tenant-scoped SQL under RLS, exactly like inventory and members.

Lifecycle: a transfer is initiated as ``pending`` with a snapshot of the
asset's current custodian/site. Completion locks the asset and transfer
rows, re-checks that the asset still matches the snapshot and that the
destination custodian/site are still valid, then applies the asset update,
the transfer update and the audit row in one transaction. A stale snapshot,
an archived asset, an invalid destination or a second pending transfer is
refused without changing anything. Cancellation never touches the asset.
There is no hard delete anywhere in this lifecycle.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from .authz import authorize_organisation
from .inventory_store import (
    InventoryConflict,
    InventoryNotFound,
    InventoryValidationError,
)
from .request_context import current_request_id


@dataclass(frozen=True)
class TransferRecord:
    id: UUID
    organisation_id: UUID
    asset_id: UUID
    from_custodian_member_id: UUID | None
    to_custodian_member_id: UUID | None
    from_custodian_label: str | None
    to_custodian_label: str | None
    from_site_id: UUID | None
    to_site_id: UUID | None
    from_site_label: str | None
    to_site_label: str | None
    status: str
    notes: str | None
    initiated_by_member_id: UUID
    initiated_by_label: str | None
    completed_by_member_id: UUID | None
    completed_by_label: str | None
    cancelled_by_member_id: UUID | None
    cancelled_by_label: str | None
    created_at: datetime
    completed_at: datetime | None
    cancelled_at: datetime | None


_TRANSFER_COLUMNS = (
    "t.id, t.organisation_id, t.asset_id, "
    "t.from_custodian_member_id, t.to_custodian_member_id, "
    "COALESCE(fc.display_name, fc.email) AS from_custodian_label, "
    "COALESCE(tc.display_name, tc.email) AS to_custodian_label, "
    "t.from_site_id, t.to_site_id, "
    "fs.name AS from_site_label, ts.name AS to_site_label, "
    "t.status, t.notes, "
    "t.initiated_by_member_id, "
    "COALESCE(ib.display_name, ib.email) AS initiated_by_label, "
    "t.completed_by_member_id, "
    "COALESCE(cb.display_name, cb.email) AS completed_by_label, "
    "t.cancelled_by_member_id, "
    "COALESCE(xb.display_name, xb.email) AS cancelled_by_label, "
    "t.created_at, t.completed_at, t.cancelled_at"
)
_TRANSFER_JOINS = (
    "FROM asset_transfers t "
    "LEFT JOIN organisation_members fc "
    "  ON fc.id = t.from_custodian_member_id AND fc.organisation_id = t.organisation_id "
    "LEFT JOIN organisation_members tc "
    "  ON tc.id = t.to_custodian_member_id AND tc.organisation_id = t.organisation_id "
    "LEFT JOIN sites fs "
    "  ON fs.id = t.from_site_id AND fs.organisation_id = t.organisation_id "
    "LEFT JOIN sites ts "
    "  ON ts.id = t.to_site_id AND ts.organisation_id = t.organisation_id "
    "LEFT JOIN organisation_members ib "
    "  ON ib.id = t.initiated_by_member_id AND ib.organisation_id = t.organisation_id "
    "LEFT JOIN organisation_members cb "
    "  ON cb.id = t.completed_by_member_id AND cb.organisation_id = t.organisation_id "
    "LEFT JOIN organisation_members xb "
    "  ON xb.id = t.cancelled_by_member_id AND xb.organisation_id = t.organisation_id "
)


def _transfer(row: Any) -> TransferRecord:
    return TransferRecord(
        id=row["id"],
        organisation_id=row["organisation_id"],
        asset_id=row["asset_id"],
        from_custodian_member_id=row["from_custodian_member_id"],
        to_custodian_member_id=row["to_custodian_member_id"],
        from_custodian_label=row["from_custodian_label"],
        to_custodian_label=row["to_custodian_label"],
        from_site_id=row["from_site_id"],
        to_site_id=row["to_site_id"],
        from_site_label=row["from_site_label"],
        to_site_label=row["to_site_label"],
        status=row["status"],
        notes=row["notes"],
        initiated_by_member_id=row["initiated_by_member_id"],
        initiated_by_label=row["initiated_by_label"],
        completed_by_member_id=row["completed_by_member_id"],
        completed_by_label=row["completed_by_label"],
        cancelled_by_member_id=row["cancelled_by_member_id"],
        cancelled_by_label=row["cancelled_by_label"],
        created_at=row["created_at"],
        completed_at=row["completed_at"],
        cancelled_at=row["cancelled_at"],
    )


class TransfersStore:
    """Tenant asset-transfer reads and lifecycle mutations after verification."""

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

    @staticmethod
    def _audit(
        session: Session,
        *,
        organisation_id: UUID,
        membership_id: UUID,
        action: str,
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
                "entity_type": "asset_transfer",
                "entity_id": str(entity_id),
                "request_id": current_request_id() or uuid4().hex,
                "details": json.dumps(details or {}, separators=(",", ":")),
            },
        )

    @staticmethod
    def _authorize(session: Session, *, account_id: UUID, organisation_id: UUID, permission: str):
        return authorize_organisation(
            session,
            account_id=account_id,
            organisation_id=organisation_id,
            permission=permission,
        )

    @staticmethod
    def _require_active_custodian(
        session: Session, *, organisation_id: UUID, member_id: UUID
    ) -> None:
        row = (
            session.execute(
                text(
                    "SELECT status FROM organisation_members "
                    " WHERE organisation_id = :organisation_id AND id = :member_id "
                    " FOR SHARE"
                ),
                {"organisation_id": str(organisation_id), "member_id": str(member_id)},
            )
            .mappings()
            .first()
        )
        if row is None or row["status"] != "active":
            raise InventoryValidationError("invalid_custodian")

    @staticmethod
    def _require_active_site(session: Session, *, organisation_id: UUID, site_id: UUID) -> None:
        row = (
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
        if row is None or row["status"] != "active":
            raise InventoryValidationError("invalid_site")

    def _get_transfer(
        self, session: Session, *, organisation_id: UUID, transfer_id: UUID
    ) -> TransferRecord:
        row = (
            session.execute(
                text(
                    f"SELECT {_TRANSFER_COLUMNS} {_TRANSFER_JOINS} "
                    " WHERE t.organisation_id = :organisation_id AND t.id = :transfer_id"
                ),
                {"organisation_id": str(organisation_id), "transfer_id": str(transfer_id)},
            )
            .mappings()
            .first()
        )
        if row is None:
            raise InventoryNotFound("transfer_not_found")
        return _transfer(row)

    # ------------------------------------------------------------- queries
    def list_transfers(
        self, *, account_id: UUID, organisation_id: UUID, asset_id: UUID
    ) -> list[TransferRecord]:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission="inventory.read",
            )
            rows = (
                session.execute(
                    text(
                        f"SELECT {_TRANSFER_COLUMNS} {_TRANSFER_JOINS} "
                        " WHERE t.organisation_id = :organisation_id "
                        "   AND t.asset_id = :asset_id "
                        " ORDER BY t.created_at DESC, t.id"
                    ),
                    {
                        "organisation_id": str(context.organisation_id),
                        "asset_id": str(asset_id),
                    },
                )
                .mappings()
                .all()
            )
        return [_transfer(row) for row in rows]

    # ---------------------------------------------------------- initiate
    def initiate_transfer(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        asset_id: UUID,
        to_custodian_member_id: UUID | None = None,
        to_custodian_provided: bool = False,
        to_site_id: UUID | None = None,
        to_site_provided: bool = False,
        notes: str | None = None,
    ) -> TransferRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission="inventory.manage",
            )
            asset = (
                session.execute(
                    text(
                        "SELECT status, site_id, custodian_member_id FROM assets "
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
            if asset is None:
                raise InventoryNotFound("asset_not_found")
            if asset["status"] == "archived":
                raise InventoryConflict("record_archived")

            pending = session.execute(
                text(
                    "SELECT 1 FROM asset_transfers "
                    " WHERE organisation_id = :organisation_id AND asset_id = :asset_id "
                    "   AND status = 'pending' LIMIT 1"
                ),
                {
                    "organisation_id": str(context.organisation_id),
                    "asset_id": str(asset_id),
                },
            ).first()
            if pending is not None:
                raise InventoryConflict("transfer_pending")

            new_custodian = (
                to_custodian_member_id if to_custodian_provided else asset["custodian_member_id"]
            )
            new_site = to_site_id if to_site_provided else asset["site_id"]
            if new_custodian == asset["custodian_member_id"] and new_site == asset["site_id"]:
                raise InventoryConflict("no_change")
            if to_custodian_provided and to_custodian_member_id is not None:
                self._require_active_custodian(
                    session,
                    organisation_id=context.organisation_id,
                    member_id=to_custodian_member_id,
                )
            if to_site_provided and to_site_id is not None:
                self._require_active_site(
                    session,
                    organisation_id=context.organisation_id,
                    site_id=to_site_id,
                )

            transfer_id = uuid4()
            session.execute(
                text(
                    "INSERT INTO asset_transfers "
                    "  (id, organisation_id, asset_id, from_custodian_member_id, "
                    "   to_custodian_member_id, from_site_id, to_site_id, notes, "
                    "   initiated_by_member_id) "
                    "VALUES "
                    "  (:id, :organisation_id, :asset_id, :from_custodian, :to_custodian, "
                    "   :from_site, :to_site, :notes, :initiated_by)"
                ),
                {
                    "id": str(transfer_id),
                    "organisation_id": str(context.organisation_id),
                    "asset_id": str(asset_id),
                    "from_custodian": str(asset["custodian_member_id"])
                    if asset["custodian_member_id"] is not None
                    else None,
                    "to_custodian": str(new_custodian) if new_custodian is not None else None,
                    "from_site": str(asset["site_id"]) if asset["site_id"] is not None else None,
                    "to_site": str(new_site) if new_site is not None else None,
                    "notes": notes,
                    "initiated_by": str(context.membership_id),
                },
            )
            self._audit(
                session,
                organisation_id=context.organisation_id,
                membership_id=context.membership_id,
                action="asset.transfer.initiated",
                entity_id=transfer_id,
                details={
                    "asset_id": str(asset_id),
                    "from_custodian_member_id": str(asset["custodian_member_id"])
                    if asset["custodian_member_id"] is not None
                    else None,
                    "to_custodian_member_id": str(new_custodian)
                    if new_custodian is not None
                    else None,
                    "from_site_id": str(asset["site_id"]) if asset["site_id"] is not None else None,
                    "to_site_id": str(new_site) if new_site is not None else None,
                },
            )
            return self._get_transfer(
                session, organisation_id=context.organisation_id, transfer_id=transfer_id
            )

    # ----------------------------------------------------------- complete
    def complete_transfer(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        asset_id: UUID,
        transfer_id: UUID,
    ) -> TransferRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission="inventory.manage",
            )
            transfer = (
                session.execute(
                    text(
                        "SELECT status, from_custodian_member_id, to_custodian_member_id, "
                        "       from_site_id, to_site_id "
                        "  FROM asset_transfers "
                        " WHERE organisation_id = :organisation_id AND id = :transfer_id "
                        "   AND asset_id = :asset_id "
                        " FOR UPDATE"
                    ),
                    {
                        "organisation_id": str(context.organisation_id),
                        "transfer_id": str(transfer_id),
                        "asset_id": str(asset_id),
                    },
                )
                .mappings()
                .first()
            )
            if transfer is None:
                raise InventoryNotFound("transfer_not_found")
            if transfer["status"] != "pending":
                raise InventoryConflict("transfer_not_pending")

            asset = (
                session.execute(
                    text(
                        "SELECT status, site_id, custodian_member_id FROM assets "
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
            if asset is None:
                raise InventoryNotFound("asset_not_found")
            if asset["status"] == "archived":
                raise InventoryConflict("record_archived")
            if (
                asset["custodian_member_id"] != transfer["from_custodian_member_id"]
                or asset["site_id"] != transfer["from_site_id"]
            ):
                raise InventoryConflict("stale_transfer")

            if transfer["to_custodian_member_id"] is not None:
                self._require_active_custodian(
                    session,
                    organisation_id=context.organisation_id,
                    member_id=transfer["to_custodian_member_id"],
                )
            if transfer["to_site_id"] is not None:
                self._require_active_site(
                    session,
                    organisation_id=context.organisation_id,
                    site_id=transfer["to_site_id"],
                )

            session.execute(
                text(
                    "UPDATE assets SET custodian_member_id = :custodian, "
                    "       site_id = :site_id, updated_at = now() "
                    " WHERE organisation_id = :organisation_id AND id = :asset_id"
                ),
                {
                    "custodian": str(transfer["to_custodian_member_id"])
                    if transfer["to_custodian_member_id"] is not None
                    else None,
                    "site_id": str(transfer["to_site_id"])
                    if transfer["to_site_id"] is not None
                    else None,
                    "organisation_id": str(context.organisation_id),
                    "asset_id": str(asset_id),
                },
            )
            session.execute(
                text(
                    "UPDATE asset_transfers SET status = 'completed', "
                    "       completed_by_member_id = :completed_by, completed_at = now() "
                    " WHERE organisation_id = :organisation_id AND id = :transfer_id"
                ),
                {
                    "completed_by": str(context.membership_id),
                    "organisation_id": str(context.organisation_id),
                    "transfer_id": str(transfer_id),
                },
            )
            self._audit(
                session,
                organisation_id=context.organisation_id,
                membership_id=context.membership_id,
                action="asset.transfer.completed",
                entity_id=transfer_id,
                details={
                    "asset_id": str(asset_id),
                    "from_custodian_member_id": str(transfer["from_custodian_member_id"])
                    if transfer["from_custodian_member_id"] is not None
                    else None,
                    "to_custodian_member_id": str(transfer["to_custodian_member_id"])
                    if transfer["to_custodian_member_id"] is not None
                    else None,
                    "from_site_id": str(transfer["from_site_id"])
                    if transfer["from_site_id"] is not None
                    else None,
                    "to_site_id": str(transfer["to_site_id"])
                    if transfer["to_site_id"] is not None
                    else None,
                },
            )
            return self._get_transfer(
                session, organisation_id=context.organisation_id, transfer_id=transfer_id
            )

    # ------------------------------------------------------------- cancel
    def cancel_transfer(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        asset_id: UUID,
        transfer_id: UUID,
    ) -> TransferRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission="inventory.manage",
            )
            transfer = (
                session.execute(
                    text(
                        "SELECT status FROM asset_transfers "
                        " WHERE organisation_id = :organisation_id AND id = :transfer_id "
                        "   AND asset_id = :asset_id "
                        " FOR UPDATE"
                    ),
                    {
                        "organisation_id": str(context.organisation_id),
                        "transfer_id": str(transfer_id),
                        "asset_id": str(asset_id),
                    },
                )
                .mappings()
                .first()
            )
            if transfer is None:
                raise InventoryNotFound("transfer_not_found")
            if transfer["status"] != "pending":
                raise InventoryConflict("transfer_not_pending")
            session.execute(
                text(
                    "UPDATE asset_transfers SET status = 'cancelled', "
                    "       cancelled_by_member_id = :cancelled_by, cancelled_at = now() "
                    " WHERE organisation_id = :organisation_id AND id = :transfer_id"
                ),
                {
                    "cancelled_by": str(context.membership_id),
                    "organisation_id": str(context.organisation_id),
                    "transfer_id": str(transfer_id),
                },
            )
            self._audit(
                session,
                organisation_id=context.organisation_id,
                membership_id=context.membership_id,
                action="asset.transfer.cancelled",
                entity_id=transfer_id,
                details={"asset_id": str(asset_id)},
            )
            return self._get_transfer(
                session, organisation_id=context.organisation_id, transfer_id=transfer_id
            )


__all__ = ["TransferRecord", "TransfersStore"]
