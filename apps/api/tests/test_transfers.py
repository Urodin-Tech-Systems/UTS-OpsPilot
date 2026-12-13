"""Asset transfer (P0.4) API contracts and store lifecycle tests.

API tests use a fake transfers store (mirroring test_inventory.py). Store
tests run the real ``TransfersStore`` against a fake SQLAlchemy session that
emulates the SQL the store issues, so permission boundaries, destination
validation, the one-pending rule, stale-snapshot rejection, atomic
completion and cross-tenant denial are exercised without a database.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from opspilot_api.authz import TenantAuthorizationError
from opspilot_api.config import Settings, get_settings
from opspilot_api.dependencies import (
    SessionPrincipal,
    get_optional_principal,
    get_transfers_store,
)
from opspilot_api.inventory_store import (
    InventoryConflict,
    InventoryNotFound,
    InventoryValidationError,
)
from opspilot_api.main import app
from opspilot_api.security import derive_csrf_token
from opspilot_api.transfers_store import TransferRecord, TransfersStore

ORIGIN = "http://localhost:3000"
CSRF_SECRET = "csrf-secret-at-least-32-bytes-long"
SESSION_TOKEN = b"s" * 32
CSRF = derive_csrf_token(CSRF_SECRET, SESSION_TOKEN)
NOW = datetime.now(UTC)


def make_settings(**overrides) -> Settings:
    values = {
        "app_env": "development",
        "session_csrf_secret": CSRF_SECRET,
        "public_web_origin": ORIGIN,
        "session_cookie_secure": False,
        "_env_file": None,
    }
    values.update(overrides)
    return Settings(**values)


def principal(account_id: UUID | None = None) -> SessionPrincipal:
    return SessionPrincipal(
        account_id=account_id or uuid4(),
        session_id=uuid4(),
        idle_expires_at=NOW + timedelta(minutes=30),
        absolute_expires_at=NOW + timedelta(hours=12),
        session_token=SESSION_TOKEN,
        csrf_token=CSRF,
    )


def transfer_record(organisation_id: UUID, asset_id: UUID, **overrides) -> TransferRecord:
    values = {
        "id": uuid4(),
        "organisation_id": organisation_id,
        "asset_id": asset_id,
        "from_custodian_member_id": None,
        "to_custodian_member_id": uuid4(),
        "from_custodian_label": None,
        "to_custodian_label": "Synthetic Member",
        "from_site_id": None,
        "to_site_id": None,
        "from_site_label": None,
        "to_site_label": None,
        "status": "pending",
        "notes": None,
        "initiated_by_member_id": uuid4(),
        "initiated_by_label": "Synthetic Owner",
        "completed_by_member_id": None,
        "completed_by_label": None,
        "cancelled_by_member_id": None,
        "cancelled_by_label": None,
        "created_at": NOW,
        "completed_at": None,
        "cancelled_at": None,
    }
    values.update(overrides)
    return TransferRecord(**values)


class FakeTransfersStore:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.error: Exception | None = None
        self.transfer: TransferRecord | None = None
        self.transfers: list[TransferRecord] = []

    def _record(self, name: str, kwargs: dict) -> None:
        self.calls.append((name, kwargs))
        if self.error is not None:
            raise self.error

    def list_transfers(self, **kwargs):
        self._record("list_transfers", kwargs)
        return self.transfers

    def initiate_transfer(self, **kwargs):
        self._record("initiate_transfer", kwargs)
        if self.transfer is None:
            raise InventoryNotFound("asset_not_found")
        return self.transfer

    def complete_transfer(self, **kwargs):
        self._record("complete_transfer", kwargs)
        if self.transfer is None:
            raise InventoryNotFound("transfer_not_found")
        return self.transfer

    def cancel_transfer(self, **kwargs):
        self._record("cancel_transfer", kwargs)
        if self.transfer is None:
            raise InventoryNotFound("transfer_not_found")
        return self.transfer


@pytest.fixture
def client():
    try:
        yield TestClient(app, base_url=ORIGIN)
    finally:
        app.dependency_overrides.clear()


def install(store, *, authenticated: bool = True):
    app.dependency_overrides[get_settings] = lambda: make_settings()
    app.dependency_overrides[get_transfers_store] = lambda: store
    app.dependency_overrides[get_optional_principal] = lambda: (
        principal() if authenticated else None
    )


def unsafe_headers(**extra) -> dict[str, str]:
    headers = {"Origin": ORIGIN, "X-CSRF-Token": CSRF}
    headers.update(extra)
    return headers


def transfers_url(organisation_id, asset_id) -> str:
    return f"/api/v1/organisations/{organisation_id}/assets/{asset_id}/transfers"


# ------------------------------------------------------------ API contracts


def test_transfer_routes_require_authentication(client) -> None:
    install(FakeTransfersStore(), authenticated=False)
    org, asset = uuid4(), uuid4()
    assert client.get(transfers_url(org, asset)).status_code == 401
    assert (
        client.post(
            transfers_url(org, asset),
            json={},
            headers=unsafe_headers(),
        ).status_code
        == 401
    )


def test_list_transfers_shape_and_no_store(client) -> None:
    org, asset = uuid4(), uuid4()
    store = FakeTransfersStore()
    store.transfers = [transfer_record(org, asset)]
    install(store)

    response = client.get(transfers_url(org, asset))

    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["items"][0]["status"] == "pending"
    assert body["items"][0]["to_custodian_label"] == "Synthetic Member"
    assert body["items"][0]["completed_by_member_id"] is None


def test_initiate_transfer_requires_csrf_and_origin(client) -> None:
    org, asset = uuid4(), uuid4()
    store = FakeTransfersStore()
    store.transfer = transfer_record(org, asset)
    install(store)

    target = uuid4()
    assert (
        client.post(
            transfers_url(org, asset),
            json={"to_custodian_member_id": str(target)},
        ).status_code
        == 403
    )
    assert store.calls == []

    response = client.post(
        transfers_url(org, asset),
        json={"to_custodian_member_id": str(target), "notes": "  handover  "},
        headers=unsafe_headers(),
    )
    assert response.status_code == 201, response.text
    name, kwargs = store.calls[-1]
    assert name == "initiate_transfer"
    assert kwargs["to_custodian_member_id"] == target
    assert kwargs["to_custodian_provided"] is True
    assert kwargs["to_site_provided"] is False
    assert kwargs["notes"] == "handover"


def test_complete_and_cancel_require_csrf(client) -> None:
    org, asset = uuid4(), uuid4()
    store = FakeTransfersStore()
    store.transfer = transfer_record(org, asset, status="completed")
    install(store)
    url = f"{transfers_url(org, asset)}/{store.transfer.id}"

    assert client.post(f"{url}/complete").status_code == 403
    assert client.post(f"{url}/cancel", headers=unsafe_headers()).status_code == 200
    assert store.calls[-1][0] == "cancel_transfer"


@pytest.mark.parametrize(
    ("error", "expected_status"),
    [
        (TenantAuthorizationError("permission_denied"), 403),
        (InventoryNotFound("asset_not_found"), 404),
        (InventoryNotFound("transfer_not_found"), 404),
        (InventoryConflict("transfer_pending"), 409),
        (InventoryConflict("stale_transfer"), 409),
        (InventoryConflict("no_change"), 409),
        (InventoryValidationError("invalid_custodian"), 422),
        (InventoryValidationError("invalid_site"), 422),
    ],
)
def test_transfer_error_mapping(client, error, expected_status) -> None:
    org, asset = uuid4(), uuid4()
    store = FakeTransfersStore()
    store.error = error
    install(store)

    response = client.post(
        transfers_url(org, asset),
        json={"to_custodian_member_id": str(uuid4())},
        headers=unsafe_headers(),
    )
    assert response.status_code == expected_status, response.text


# ------------------------------------------------------------ store fake


class FakeResult:
    def __init__(self, row=None, rows=None):
        self._row = row
        self._rows = rows if rows is not None else ([row] if row is not None else [])

    def mappings(self):
        return self

    def first(self):
        return self._row

    def all(self):
        return list(self._rows)


class FakeTransaction:
    def __enter__(self):
        return None

    def __exit__(self, *_exc):
        return False


class TransferWorld:
    """In-memory SQL emulation for the exact statements TransfersStore issues."""

    def __init__(self, *, actor_role: str = "admin") -> None:
        self.organisation_id = uuid4()
        self.other_organisation_id = uuid4()
        self.actor_account_id = uuid4()
        self.actor_member_id = uuid4()
        self.asset_id = uuid4()
        self.site_id = uuid4()
        self.other_site_id = uuid4()
        self.members: dict[UUID, dict] = {
            self.actor_member_id: {
                "organisation_id": self.organisation_id,
                "role": actor_role,
                "status": "active",
                "account_id": self.actor_account_id,
                "label": "Actor",
            }
        }
        self.sites: dict[UUID, dict] = {
            self.site_id: {
                "organisation_id": self.organisation_id,
                "name": "Main Site",
                "status": "active",
            }
        }
        self.asset: dict = {
            "organisation_id": self.organisation_id,
            "id": self.asset_id,
            "status": "active",
            "site_id": self.site_id,
            "custodian_member_id": None,
        }
        self.transfers: dict[UUID, dict] = {}
        self.audit_calls: list[dict] = []
        self.sequence = 0

    def add_member(self, *, role="member", status="active", label="Member", organisation_id=None):
        member_id = uuid4()
        self.members[member_id] = {
            "organisation_id": organisation_id or self.organisation_id,
            "role": role,
            "status": status,
            "account_id": uuid4(),
            "label": label,
        }
        return member_id

    def store(self) -> TransfersStore:
        world = self

        class _Session(TransferWorldSession):
            pass

        _Session.world = world
        return TransfersStore(lambda: _Session())

    def label(self, member_id) -> str | None:
        if member_id is None:
            return None
        row = self.members.get(UUID(str(member_id)))
        return row["label"] if row else None

    def site_label(self, site_id) -> str | None:
        if site_id is None:
            return None
        row = self.sites.get(UUID(str(site_id)))
        return row["name"] if row else None

    def public_transfer(self, row: dict) -> dict:
        return {
            "id": row["id"],
            "organisation_id": row["organisation_id"],
            "asset_id": row["asset_id"],
            "from_custodian_member_id": row["from_custodian_member_id"],
            "to_custodian_member_id": row["to_custodian_member_id"],
            "from_custodian_label": self.label(row["from_custodian_member_id"]),
            "to_custodian_label": self.label(row["to_custodian_member_id"]),
            "from_site_id": row["from_site_id"],
            "to_site_id": row["to_site_id"],
            "from_site_label": self.site_label(row["from_site_id"]),
            "to_site_label": self.site_label(row["to_site_id"]),
            "status": row["status"],
            "notes": row["notes"],
            "initiated_by_member_id": row["initiated_by_member_id"],
            "initiated_by_label": self.label(row["initiated_by_member_id"]),
            "completed_by_member_id": row["completed_by_member_id"],
            "completed_by_label": self.label(row["completed_by_member_id"]),
            "cancelled_by_member_id": row["cancelled_by_member_id"],
            "cancelled_by_label": self.label(row["cancelled_by_member_id"]),
            "created_at": row["created_at"],
            "completed_at": row["completed_at"],
            "cancelled_at": row["cancelled_at"],
        }


class TransferWorldSession:
    world: TransferWorld

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def begin(self):
        return FakeTransaction()

    def execute(self, statement, parameters=None):
        world = self.world
        sql = str(statement)
        params = parameters or {}

        if "set_config" in sql:
            return FakeResult()
        if "FROM organisation_members AS m" in sql and "JOIN organisations" in sql:
            if str(params["account_id"]) != str(world.actor_account_id):
                return FakeResult()
            if str(params["organisation_id"]) != str(world.organisation_id):
                return FakeResult()
            actor = world.members[world.actor_member_id]
            return FakeResult(
                row={
                    "membership_id": world.actor_member_id,
                    "role": actor["role"],
                    "membership_status": actor["status"],
                    "organisation_id": world.organisation_id,
                    "organisation_status": "active",
                }
            )
        if "INSERT INTO audit_events" in sql:
            world.audit_calls.append(params)
            return FakeResult()
        if "INSERT INTO asset_transfers" in sql:
            world.sequence += 1
            row = {
                "id": UUID(str(params["id"])),
                "organisation_id": UUID(str(params["organisation_id"])),
                "asset_id": UUID(str(params["asset_id"])),
                "from_custodian_member_id": UUID(str(params["from_custodian"]))
                if params["from_custodian"]
                else None,
                "to_custodian_member_id": UUID(str(params["to_custodian"]))
                if params["to_custodian"]
                else None,
                "from_site_id": UUID(str(params["from_site"])) if params["from_site"] else None,
                "to_site_id": UUID(str(params["to_site"])) if params["to_site"] else None,
                "status": "pending",
                "notes": params["notes"],
                "initiated_by_member_id": UUID(str(params["initiated_by"])),
                "completed_by_member_id": None,
                "cancelled_by_member_id": None,
                "created_at": NOW,
                "completed_at": None,
                "cancelled_at": None,
                "_seq": world.sequence,
            }
            world.transfers[row["id"]] = row
            return FakeResult()
        if "UPDATE asset_transfers SET status = 'completed'" in sql:
            row = world.transfers[UUID(str(params["transfer_id"]))]
            row["status"] = "completed"
            row["completed_by_member_id"] = UUID(str(params["completed_by"]))
            row["completed_at"] = NOW
            return FakeResult()
        if "UPDATE asset_transfers SET status = 'cancelled'" in sql:
            row = world.transfers[UUID(str(params["transfer_id"]))]
            row["status"] = "cancelled"
            row["cancelled_by_member_id"] = UUID(str(params["cancelled_by"]))
            row["cancelled_at"] = NOW
            return FakeResult()
        if "UPDATE assets SET custodian_member_id" in sql:
            world.asset["custodian_member_id"] = (
                UUID(str(params["custodian"])) if params["custodian"] else None
            )
            world.asset["site_id"] = UUID(str(params["site_id"])) if params["site_id"] else None
            return FakeResult()
        if "SELECT 1 FROM asset_transfers" in sql:
            for row in world.transfers.values():
                if (
                    str(row["organisation_id"]) == str(params["organisation_id"])
                    and str(row["asset_id"]) == str(params["asset_id"])
                    and row["status"] == "pending"
                ):
                    return FakeResult(row={"?column?": 1})
            return FakeResult()
        if "FROM asset_transfers t" in sql:
            rows = [
                world.public_transfer(row)
                for row in sorted(world.transfers.values(), key=lambda r: -r["_seq"])
                if str(row["organisation_id"]) == str(params["organisation_id"])
                and (
                    (params.get("transfer_id") and str(row["id"]) == str(params["transfer_id"]))
                    or (params.get("asset_id") and str(row["asset_id"]) == str(params["asset_id"]))
                )
            ]
            return FakeResult(row=rows[0] if rows else None, rows=rows)
        if "SELECT status, from_custodian_member_id" in sql:
            row = world.transfers.get(UUID(str(params["transfer_id"])))
            if row is None or str(row["asset_id"]) != str(params["asset_id"]):
                return FakeResult()
            return FakeResult(
                row={
                    k: row[k]
                    for k in (
                        "status",
                        "from_custodian_member_id",
                        "to_custodian_member_id",
                        "from_site_id",
                        "to_site_id",
                    )
                }
            )
        if "SELECT status FROM asset_transfers" in sql:
            row = world.transfers.get(UUID(str(params["transfer_id"])))
            if row is None or str(row["asset_id"]) != str(params["asset_id"]):
                return FakeResult()
            return FakeResult(row={"status": row["status"]})
        if "FROM assets" in sql:
            if str(params["asset_id"]) != str(world.asset["id"]) or str(
                params["organisation_id"]
            ) != str(world.asset["organisation_id"]):
                return FakeResult()
            return FakeResult(
                row={
                    "status": world.asset["status"],
                    "site_id": world.asset["site_id"],
                    "custodian_member_id": world.asset["custodian_member_id"],
                }
            )
        if "FROM organisation_members" in sql and "FOR SHARE" in sql:
            row = world.members.get(UUID(str(params["member_id"])))
            if row is None or str(row["organisation_id"]) != str(params["organisation_id"]):
                return FakeResult()
            return FakeResult(row={"status": row["status"]})
        if "FROM sites" in sql and "FOR SHARE" in sql:
            row = world.sites.get(UUID(str(params["site_id"])))
            if row is None or str(row["organisation_id"]) != str(params["organisation_id"]):
                return FakeResult()
            return FakeResult(row={"status": row["status"]})
        raise AssertionError(f"unexpected SQL: {sql}")


def initiate(world: TransferWorld, **overrides):
    kwargs = {
        "account_id": world.actor_account_id,
        "organisation_id": world.organisation_id,
        "asset_id": world.asset_id,
    }
    kwargs.update(overrides)
    return world.store().initiate_transfer(**kwargs)


# ------------------------------------------------------------ store rules


def test_initiate_and_complete_custodian_transfer_is_atomic_and_audited() -> None:
    world = TransferWorld()
    custodian = world.add_member(label="New Custodian")

    transfer = initiate(
        world,
        to_custodian_member_id=custodian,
        to_custodian_provided=True,
        notes="handover",
    )
    assert transfer.status == "pending"
    assert transfer.from_custodian_member_id is None
    assert transfer.to_custodian_label == "New Custodian"
    assert transfer.initiated_by_label == "Actor"
    # Initiation alone must not move accountability.
    assert world.asset["custodian_member_id"] is None

    completed = world.store().complete_transfer(
        account_id=world.actor_account_id,
        organisation_id=world.organisation_id,
        asset_id=world.asset_id,
        transfer_id=transfer.id,
    )
    assert completed.status == "completed"
    assert completed.completed_by_label == "Actor"
    assert completed.completed_at is not None
    assert world.asset["custodian_member_id"] == custodian
    actions = [call["action"] for call in world.audit_calls]
    assert actions == ["asset.transfer.initiated", "asset.transfer.completed"]


def test_site_only_transfer_keeps_custodian() -> None:
    world = TransferWorld()
    custodian = world.add_member()
    world.asset["custodian_member_id"] = custodian
    new_site = uuid4()
    world.sites[new_site] = {
        "organisation_id": world.organisation_id,
        "name": "Second Site",
        "status": "active",
    }
    transfer = initiate(world, to_site_id=new_site, to_site_provided=True)
    assert transfer.from_custodian_member_id == custodian
    assert transfer.to_custodian_member_id == custodian
    world.store().complete_transfer(
        account_id=world.actor_account_id,
        organisation_id=world.organisation_id,
        asset_id=world.asset_id,
        transfer_id=transfer.id,
    )
    assert world.asset["site_id"] == new_site
    assert world.asset["custodian_member_id"] == custodian


def test_second_pending_transfer_is_refused() -> None:
    world = TransferWorld()
    custodian = world.add_member()
    initiate(world, to_custodian_member_id=custodian, to_custodian_provided=True)
    with pytest.raises(InventoryConflict, match="transfer_pending"):
        initiate(world, to_custodian_member_id=custodian, to_custodian_provided=True)


def test_no_change_transfer_is_refused() -> None:
    world = TransferWorld()
    with pytest.raises(InventoryConflict, match="no_change"):
        initiate(world)


def test_initiate_requires_inventory_manage_and_same_tenant() -> None:
    member_world = TransferWorld(actor_role="member")
    custodian = member_world.add_member()
    with pytest.raises(TenantAuthorizationError):
        initiate(
            member_world,
            to_custodian_member_id=custodian,
            to_custodian_provided=True,
        )

    world = TransferWorld()
    custodian = world.add_member()
    with pytest.raises(TenantAuthorizationError):
        world.store().initiate_transfer(
            account_id=world.actor_account_id,
            organisation_id=world.other_organisation_id,
            asset_id=world.asset_id,
            to_custodian_member_id=custodian,
            to_custodian_provided=True,
        )


def test_inactive_or_foreign_custodian_and_archived_site_are_refused() -> None:
    world = TransferWorld()
    invited = world.add_member(status="invited")
    with pytest.raises(InventoryValidationError, match="invalid_custodian"):
        initiate(world, to_custodian_member_id=invited, to_custodian_provided=True)

    foreign = world.add_member(organisation_id=world.other_organisation_id)
    with pytest.raises(InventoryValidationError, match="invalid_custodian"):
        initiate(world, to_custodian_member_id=foreign, to_custodian_provided=True)

    archived_site = uuid4()
    world.sites[archived_site] = {
        "organisation_id": world.organisation_id,
        "name": "Old Site",
        "status": "archived",
    }
    with pytest.raises(InventoryValidationError, match="invalid_site"):
        initiate(world, to_site_id=archived_site, to_site_provided=True)
    assert world.audit_calls == []


def test_stale_snapshot_and_completed_transfer_cannot_complete_again() -> None:
    world = TransferWorld()
    custodian = world.add_member()
    transfer = initiate(world, to_custodian_member_id=custodian, to_custodian_provided=True)
    # Asset moved by another path after initiation.
    world.asset["site_id"] = None
    with pytest.raises(InventoryConflict, match="stale_transfer"):
        world.store().complete_transfer(
            account_id=world.actor_account_id,
            organisation_id=world.organisation_id,
            asset_id=world.asset_id,
            transfer_id=transfer.id,
        )
    assert world.asset["custodian_member_id"] is None

    world.asset["site_id"] = world.site_id
    world.store().complete_transfer(
        account_id=world.actor_account_id,
        organisation_id=world.organisation_id,
        asset_id=world.asset_id,
        transfer_id=transfer.id,
    )
    with pytest.raises(InventoryConflict, match="transfer_not_pending"):
        world.store().complete_transfer(
            account_id=world.actor_account_id,
            organisation_id=world.organisation_id,
            asset_id=world.asset_id,
            transfer_id=transfer.id,
        )


def test_cancel_leaves_asset_untouched_and_records_actor() -> None:
    world = TransferWorld()
    custodian = world.add_member()
    transfer = initiate(world, to_custodian_member_id=custodian, to_custodian_provided=True)
    cancelled = world.store().cancel_transfer(
        account_id=world.actor_account_id,
        organisation_id=world.organisation_id,
        asset_id=world.asset_id,
        transfer_id=transfer.id,
    )
    assert cancelled.status == "cancelled"
    assert cancelled.cancelled_by_label == "Actor"
    assert world.asset["custodian_member_id"] is None
    assert [c["action"] for c in world.audit_calls] == [
        "asset.transfer.initiated",
        "asset.transfer.cancelled",
    ]
    # A cancelled transfer frees the asset for a fresh initiation.
    again = initiate(world, to_custodian_member_id=custodian, to_custodian_provided=True)
    assert again.status == "pending"


def test_archived_asset_and_unknown_transfer_are_refused() -> None:
    world = TransferWorld()
    world.asset["status"] = "archived"
    custodian = world.add_member()
    with pytest.raises(InventoryConflict, match="record_archived"):
        initiate(world, to_custodian_member_id=custodian, to_custodian_provided=True)

    world.asset["status"] = "active"
    with pytest.raises(InventoryNotFound, match="transfer_not_found"):
        world.store().complete_transfer(
            account_id=world.actor_account_id,
            organisation_id=world.organisation_id,
            asset_id=world.asset_id,
            transfer_id=uuid4(),
        )
