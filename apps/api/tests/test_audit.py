"""Audit viewer (P0.5) API contracts, CSV safety and store isolation tests.

API tests use a fake audit store. Store tests run the real ``AuditStore``
against a fake SQLAlchemy session that emulates the audit queries, so
tenant scoping, ``audit.read`` gating, filtering/pagination, sensitive-key
stripping and cross-tenant denial are exercised without a database.
"""

from __future__ import annotations

import csv
import inspect
import io
from collections import Counter
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from opspilot_api.audit import audit_events_to_csv, sanitize_csv_cell
from opspilot_api.audit_store import (
    AuditEventRecord,
    AuditPage,
    AuditStore,
    AuditSummary,
    AuditValidationError,
    sanitize_details,
)
from opspilot_api.authz import TenantAuthorizationError, permissions_for_role
from opspilot_api.config import Settings, get_settings
from opspilot_api.dependencies import (
    SessionPrincipal,
    get_audit_store,
    get_optional_principal,
)
from opspilot_api.main import app
from opspilot_api.security import derive_csrf_token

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


def event_record(organisation_id: UUID, **overrides) -> AuditEventRecord:
    values = {
        "id": uuid4(),
        "organisation_id": organisation_id,
        "actor_member_id": uuid4(),
        "actor_label": "Synthetic Owner",
        "action": "member.updated",
        "entity_type": "organisation_member",
        "entity_id": uuid4(),
        "request_id": "req-123",
        "details": {"role_from": "member", "role_to": "viewer"},
        "occurred_at": NOW,
    }
    values.update(overrides)
    return AuditEventRecord(**values)


class FakeAuditStore:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.error: Exception | None = None
        self.page = AuditPage(items=[], total=0)
        self.exported: list[AuditEventRecord] = []
        self.summary: AuditSummary | None = None

    def _record(self, name, kwargs):
        self.calls.append((name, kwargs))
        if self.error is not None:
            raise self.error

    def list_events(self, **kwargs):
        self._record("list_events", kwargs)
        return self.page

    def export_events(self, **kwargs):
        self._record("export_events", kwargs)
        return self.exported

    def get_summary(self, **kwargs):
        self._record("get_summary", kwargs)
        assert self.summary is not None
        return self.summary


@pytest.fixture
def client():
    try:
        yield TestClient(app, base_url=ORIGIN)
    finally:
        app.dependency_overrides.clear()


def install(store, *, authenticated=True):
    app.dependency_overrides[get_settings] = lambda: make_settings()
    app.dependency_overrides[get_audit_store] = lambda: store
    app.dependency_overrides[get_optional_principal] = lambda: (
        principal() if authenticated else None
    )


def audit_url(org, suffix="events"):
    return f"/api/v1/organisations/{org}/audit/{suffix}"


# ------------------------------------------------------------ API contracts


def test_audit_routes_require_authentication(client) -> None:
    install(FakeAuditStore(), authenticated=False)
    org = uuid4()
    assert client.get(audit_url(org)).status_code == 401
    assert client.get(audit_url(org, "summary")).status_code == 401
    assert client.get(audit_url(org, "export.csv")).status_code == 401


def test_list_events_shape_filters_and_no_store(client) -> None:
    org = uuid4()
    store = FakeAuditStore()
    store.page = AuditPage(items=[event_record(org)], total=7)
    install(store)

    response = client.get(
        audit_url(org),
        params={
            "action": "member.updated",
            "entity_type": "organisation_member",
            "limit": 5,
            "offset": 5,
        },
    )
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["total"] == 7 and body["limit"] == 5 and body["offset"] == 5
    assert body["items"][0]["action"] == "member.updated"
    assert body["items"][0]["actor_label"] == "Synthetic Owner"
    _, kwargs = store.calls[-1]
    assert kwargs["organisation_id"] == org
    assert kwargs["action"] == "member.updated"
    assert kwargs["entity_type"] == "organisation_member"


def test_summary_shape(client) -> None:
    org = uuid4()
    store = FakeAuditStore()
    store.summary = AuditSummary(
        total_events=3,
        events_last_24_hours=2,
        events_last_7_days=3,
        events_last_30_days=3,
        distinct_actions=2,
        first_event_at=NOW,
        last_event_at=NOW,
        by_action=(("member.updated", 2),),
        by_entity_type=(("organisation_member", 3),),
        by_actor=((uuid4(), "Synthetic Owner", 3),),
    )
    install(store)
    response = client.get(audit_url(org, "summary"))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total_events"] == 3
    assert body["by_action"] == [{"name": "member.updated", "count": 2}]
    assert body["by_actor"][0]["actor_label"] == "Synthetic Owner"


def test_export_csv_headers_content_and_formula_protection(client) -> None:
    org = uuid4()
    store = FakeAuditStore()
    store.exported = [
        event_record(
            org,
            actor_label="=cmd|' /C calc'!A0",
            action="+2+2",
            details={"name": "@evil", "note": "-formula", "password": "never-leak", "ok": "plain"},
        ),
        event_record(
            org,
            action="asset.transfer.completed",
            entity_type="asset_transfer",
            actor_label="Plain Actor",
            details={},
        ),
    ]
    install(store)
    response = client.get(audit_url(org, "export.csv"), params={"entity_type": "asset_transfer"})
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "never-leak" not in response.text
    rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
    assert rows[0] == [
        "occurred_at",
        "action",
        "actor_label",
        "actor_member_id",
        "entity_type",
        "entity_id",
        "request_id",
        "details",
    ]
    assert rows[1][1] == "'+2+2"
    assert rows[1][2] == "'=cmd|' /C calc'!A0"
    # The details cell is JSON starting with "{" so it cannot be evaluated
    # as a formula itself; its contents are preserved verbatim.
    assert '"name":"@evil"' in rows[1][7]
    assert rows[1][7].startswith("{")
    assert rows[2][1] == "asset.transfer.completed"
    _, kwargs = store.calls[-1]
    assert kwargs["entity_type"] == "asset_transfer"


@pytest.mark.parametrize(
    "error,expected",
    [
        (TenantAuthorizationError("permission_denied"), 403),
        (TenantAuthorizationError("membership_not_found"), 403),
        (AuditValidationError("invalid_filter"), 422),
        (AuditValidationError("invalid_date_range"), 422),
    ],
)
def test_audit_error_mapping(client, error, expected) -> None:
    store = FakeAuditStore()
    store.error = error
    install(store)
    org = uuid4()
    assert client.get(audit_url(org)).status_code == expected
    assert client.get(audit_url(org, "summary")).status_code == expected
    assert client.get(audit_url(org, "export.csv")).status_code == expected


def test_audit_pagination_validation(client) -> None:
    install(FakeAuditStore())
    org = uuid4()
    assert client.get(audit_url(org), params={"limit": 0}).status_code == 422
    assert client.get(audit_url(org), params={"limit": 101}).status_code == 422
    assert client.get(audit_url(org), params={"offset": -1}).status_code == 422
    assert client.get(audit_url(org), params={"entity_id": "not-a-uuid"}).status_code == 422
    assert client.get(audit_url(org), params={"occurred_from": "not-a-date"}).status_code == 422


def test_audit_has_no_mutation_routes(client) -> None:
    install(FakeAuditStore())
    org, event_id = uuid4(), uuid4()
    for method in ("post", "patch", "put", "delete"):
        func = getattr(client, method)
        assert func(audit_url(org)).status_code == 405
        assert func(f"{audit_url(org)}/{event_id}").status_code in (404, 405)


def test_csv_cell_formula_guard_units() -> None:
    assert sanitize_csv_cell("=1+1") == "'=1+1"
    assert sanitize_csv_cell("  @SUM(A1)") == "'  @SUM(A1)"
    assert sanitize_csv_cell("\t-2+2") == "'\t-2+2"
    assert sanitize_csv_cell("member.updated") == "member.updated"
    assert sanitize_csv_cell(None) == ""
    assert sanitize_csv_cell(42) == "42"


def test_sanitize_details_strips_sensitive_keys_recursively() -> None:
    clean = sanitize_details(
        {
            "name": "x",
            "password": "p",
            "nested": {"session_token": "t", "role": "viewer"},
            "list": [{"api_key": "k", "ok": 1}],
        }
    )
    assert clean == {"name": "x", "nested": {"role": "viewer"}, "list": [{"ok": 1}]}


def test_audit_read_permission_is_owner_admin_only() -> None:
    assert "audit.read" in permissions_for_role("owner")
    assert "audit.read" in permissions_for_role("admin")
    assert "audit.read" not in permissions_for_role("member")
    assert "audit.read" not in permissions_for_role("viewer")


def test_audit_store_is_read_only() -> None:
    source = inspect.getsource(AuditStore)
    assert "INSERT INTO audit_events" not in source
    assert "UPDATE audit_events" not in source
    assert "DELETE FROM audit_events" not in source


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


class AuditWorld:
    def __init__(self, *, actor_role="owner"):
        self.organisation_id = uuid4()
        self.other_organisation_id = uuid4()
        self.actor_account_id = uuid4()
        self.actor_member_id = uuid4()
        self.actor_label = "Synthetic Owner"
        self.actor_role = actor_role
        self.events: list[dict] = []
        self._seed()

    def _add(self, *, days_ago=0, **overrides):
        values = {
            "id": uuid4(),
            "organisation_id": self.organisation_id,
            "actor_member_id": self.actor_member_id,
            "actor_label": self.actor_label,
            "action": "member.updated",
            "entity_type": "organisation_member",
            "entity_id": uuid4(),
            "request_id": "req",
            "details": {"role_to": "viewer"},
            "occurred_at": NOW - timedelta(days=days_ago),
        }
        values.update(overrides)
        self.events.append(values)
        return values

    def _seed(self):
        self.member_event = self._add()
        self.transfer_event = self._add(
            action="asset.transfer.completed",
            entity_type="asset_transfer",
            details={
                "asset_id": str(uuid4()),
                "session_token": "never",
                "to_custodian_member_id": str(uuid4()),
            },
        )
        self._add(action="inventory.asset.created", entity_type="asset", days_ago=2)
        self._add(days_ago=40)
        self._add(organisation_id=self.other_organisation_id, action="member.invited")

    def store(self):
        world = self

        class _Session(AuditWorldSession):
            pass

        _Session.world = world
        return AuditStore(lambda: _Session())

    def filtered(self, params):
        rows = [
            e for e in self.events if str(e["organisation_id"]) == str(params["organisation_id"])
        ]
        if params.get("action"):
            rows = [e for e in rows if e["action"] == params["action"]]
        if params.get("entity_type"):
            rows = [e for e in rows if e["entity_type"] == params["entity_type"]]
        if params.get("entity_id"):
            rows = [e for e in rows if str(e["entity_id"]) == str(params["entity_id"])]
        if params.get("actor_member_id"):
            rows = [e for e in rows if str(e["actor_member_id"]) == str(params["actor_member_id"])]
        if params.get("occurred_from"):
            rows = [e for e in rows if e["occurred_at"] >= params["occurred_from"]]
        if params.get("occurred_to"):
            rows = [e for e in rows if e["occurred_at"] <= params["occurred_to"]]
        return sorted(rows, key=lambda e: e["occurred_at"], reverse=True)


class AuditWorldSession:
    world: AuditWorld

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
            if str(params.get("account_id")) != str(world.actor_account_id):
                return FakeResult()
            if str(params.get("organisation_id")) != str(world.organisation_id):
                return FakeResult()
            return FakeResult(
                row={
                    "membership_id": world.actor_member_id,
                    "role": world.actor_role,
                    "membership_status": "active",
                    "organisation_id": world.organisation_id,
                    "organisation_status": "active",
                }
            )
        if "FILTER" in sql:
            rows = world.filtered({**params, "organisation_id": params["organisation_id"]})
            return FakeResult(
                row={
                    "total": len(rows),
                    "last_24h": sum(1 for r in rows if r["occurred_at"] >= params["since_24h"]),
                    "last_7d": sum(1 for r in rows if r["occurred_at"] >= params["since_7d"]),
                    "last_30d": sum(1 for r in rows if r["occurred_at"] >= params["since_30d"]),
                    "distinct_actions": len({r["action"] for r in rows}),
                    "first_at": min((r["occurred_at"] for r in rows), default=None),
                    "last_at": max((r["occurred_at"] for r in rows), default=None),
                }
            )
        if "count(*) AS total" in sql and "FROM audit_events" in sql:
            return FakeResult(row={"total": len(world.filtered(params))})
        if "FROM audit_events AS e" in sql and "GROUP BY e.actor_member_id" in sql:
            rows = world.filtered(params)
            counts = Counter((r["actor_member_id"], r["actor_label"]) for r in rows)
            return FakeResult(
                rows=[
                    {"actor_member_id": k[0], "actor_label": k[1], "n": v}
                    for k, v in counts.items()
                ]
            )
        if "GROUP BY action" in sql:
            rows = world.filtered(params)
            return FakeResult(
                rows=[{"action": k, "n": v} for k, v in Counter(r["action"] for r in rows).items()]
            )
        if "GROUP BY entity_type" in sql:
            rows = world.filtered(params)
            return FakeResult(
                rows=[
                    {"entity_type": k, "n": v}
                    for k, v in Counter(r["entity_type"] for r in rows).items()
                ]
            )
        if "FROM audit_events AS e" in sql:
            rows = world.filtered(params)[params["offset"] : params["offset"] + params["limit"]]
            return FakeResult(rows=[dict(r) for r in rows])
        raise AssertionError(f"unexpected SQL: {sql[:200]}")


def test_store_lists_only_own_org_and_strips_sensitive_details() -> None:
    world = AuditWorld()
    page = world.store().list_events(
        account_id=world.actor_account_id, organisation_id=world.organisation_id, limit=50, offset=0
    )
    assert page.total == 4  # other-tenant event excluded
    transfer = next(e for e in page.items if e.action == "asset.transfer.completed")
    assert "session_token" not in transfer.details
    assert "never" not in str(transfer.details)


def test_store_filtering_and_pagination() -> None:
    world = AuditWorld()
    store = world.store()
    base = {"account_id": world.actor_account_id, "organisation_id": world.organisation_id}
    assert store.list_events(**base, action="member.updated").total == 2
    assert store.list_events(**base, entity_type="asset_transfer").total == 1
    assert store.list_events(**base, entity_id=world.transfer_event["entity_id"]).total == 1
    assert store.list_events(**base, actor_member_id=world.actor_member_id).total == 4
    assert store.list_events(**base, actor_member_id=uuid4()).total == 0
    recent = store.list_events(
        **base, occurred_from=NOW - timedelta(days=30), occurred_to=NOW + timedelta(days=1)
    )
    assert recent.total == 3
    page1 = store.list_events(**base, limit=2, offset=0)
    page2 = store.list_events(**base, limit=2, offset=2)
    assert page1.total == page2.total == 4
    assert {e.id for e in page1.items}.isdisjoint({e.id for e in page2.items})


def test_store_export_respects_filters_and_caps_limit() -> None:
    world = AuditWorld()
    exported = world.store().export_events(
        account_id=world.actor_account_id,
        organisation_id=world.organisation_id,
        action="member.updated",
        limit=99999,
    )
    assert len(exported) == 2
    assert all(e.action == "member.updated" for e in exported)


def test_store_summary_counts_only_own_org() -> None:
    world = AuditWorld()
    summary = world.store().get_summary(
        account_id=world.actor_account_id, organisation_id=world.organisation_id
    )
    assert summary.total_events == 4
    assert summary.events_last_30_days == 3
    assert ("member.updated", 2) in summary.by_action
    assert ("asset_transfer", 1) in summary.by_entity_type
    assert summary.by_actor[0][2] == 4


@pytest.mark.parametrize("role", ["member", "viewer"])
def test_store_denies_roles_without_audit_read(role) -> None:
    world = AuditWorld(actor_role=role)
    store = world.store()
    with pytest.raises(TenantAuthorizationError):
        store.list_events(account_id=world.actor_account_id, organisation_id=world.organisation_id)
    with pytest.raises(TenantAuthorizationError):
        store.get_summary(account_id=world.actor_account_id, organisation_id=world.organisation_id)


def test_store_cross_tenant_selector_denied() -> None:
    world = AuditWorld()
    with pytest.raises(TenantAuthorizationError):
        world.store().list_events(
            account_id=world.actor_account_id, organisation_id=world.other_organisation_id
        )


def test_store_invalid_filter_and_date_range() -> None:
    world = AuditWorld()
    store = world.store()
    base = {"account_id": world.actor_account_id, "organisation_id": world.organisation_id}
    with pytest.raises(AuditValidationError):
        store.list_events(**base, action="   ")
    with pytest.raises(AuditValidationError):
        store.list_events(**base, occurred_from=NOW, occurred_to=NOW - timedelta(days=1))


def test_store_empty_dataset_summary_and_list() -> None:
    world = AuditWorld()
    world.events = [
        e for e in world.events if str(e["organisation_id"]) == str(world.other_organisation_id)
    ]
    store = world.store()
    base = {"account_id": world.actor_account_id, "organisation_id": world.organisation_id}
    assert store.list_events(**base).total == 0
    summary = store.get_summary(**base)
    assert summary.total_events == 0
    assert summary.first_event_at is None and summary.last_event_at is None
    assert audit_events_to_csv([]).startswith("occurred_at,action,")
