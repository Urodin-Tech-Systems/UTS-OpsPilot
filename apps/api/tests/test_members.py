"""Member administration API contracts and store security-rule tests.

API tests use a fake store (mirroring test_inventory.py). Store tests run
the real ``MembersStore`` against a fake SQLAlchemy session that emulates
the SQL the store issues, so the server-side scope rules (admin limits,
self-modification, last-owner protection, cross-tenant denial) and the
audit writes are exercised without a database.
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
    get_members_store,
    get_optional_principal,
)
from opspilot_api.main import app
from opspilot_api.members_store import (
    MemberPage,
    MemberRecord,
    MembersConflict,
    MembersNotFound,
    MembersStore,
    MembersValidationError,
    OrganisationRecord,
)
from opspilot_api.security import derive_csrf_token
from sqlalchemy.exc import IntegrityError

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


def member_record(organisation_id: UUID, **overrides) -> MemberRecord:
    values = {
        "id": uuid4(),
        "organisation_id": organisation_id,
        "email": "synthetic@example.invalid",
        "display_name": "Synthetic Member",
        "role": "member",
        "status": "invited",
        "linked": False,
        "is_self": False,
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(overrides)
    return MemberRecord(**values)


def organisation_record(organisation_id: UUID, **overrides) -> OrganisationRecord:
    values = {
        "id": organisation_id,
        "name": "Synthetic Organisation",
        "slug": "synthetic-org",
        "status": "active",
        "created_at": NOW,
        "updated_at": NOW,
        "role": "owner",
        "permissions": ("members.read", "organisation.manage"),
    }
    values.update(overrides)
    return OrganisationRecord(**values)


class FakeMembersStore:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.error: Exception | None = None
        self.member: MemberRecord | None = None
        self.members: list[MemberRecord] = []
        self.organisation: OrganisationRecord | None = None

    def _record(self, name: str, kwargs: dict) -> None:
        self.calls.append((name, kwargs))
        if self.error is not None:
            raise self.error

    def get_organisation(self, **kwargs):
        self._record("get_organisation", kwargs)
        if self.organisation is None:
            raise MembersNotFound()
        return self.organisation

    def update_organisation(self, **kwargs):
        self._record("update_organisation", kwargs)
        return self.organisation

    def list_members(self, **kwargs):
        self._record("list_members", kwargs)
        return MemberPage(items=self.members, total=len(self.members))

    def create_member(self, **kwargs):
        self._record("create_member", kwargs)
        if self.member is None:
            raise MembersNotFound()
        return self.member

    def update_member(self, **kwargs):
        self._record("update_member", kwargs)
        if self.member is None:
            raise MembersNotFound()
        return self.member


@pytest.fixture
def client():
    try:
        yield TestClient(app, base_url=ORIGIN)
    finally:
        app.dependency_overrides.clear()


def install(store, *, authenticated: bool = True):
    app.dependency_overrides[get_settings] = lambda: make_settings()
    app.dependency_overrides[get_members_store] = lambda: store
    app.dependency_overrides[get_optional_principal] = lambda: (
        principal() if authenticated else None
    )


def unsafe_headers(**extra) -> dict[str, str]:
    headers = {"Origin": ORIGIN, "X-CSRF-Token": CSRF}
    headers.update(extra)
    return headers


# ------------------------------------------------------------ API contracts


def test_member_routes_require_authentication(client) -> None:
    install(FakeMembersStore(), authenticated=False)
    organisation_id = uuid4()
    assert client.get(f"/api/v1/organisations/{organisation_id}/members").status_code == 401
    assert client.get(f"/api/v1/organisations/{organisation_id}/organisation").status_code == 401


def test_list_members_shape_and_no_store(client) -> None:
    organisation_id = uuid4()
    store = FakeMembersStore()
    store.members = [member_record(organisation_id, role="owner", is_self=True)]
    install(store)

    response = client.get(f"/api/v1/organisations/{organisation_id}/members")

    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["items"][0]["role"] == "owner"
    assert body["items"][0]["is_self"] is True
    assert body["items"][0]["linked"] is False


def test_create_member_requires_csrf_and_origin(client) -> None:
    organisation_id = uuid4()
    store = FakeMembersStore()
    store.member = member_record(organisation_id)
    install(store)
    payload = {
        "identity_subject": "synthetic-subject",
        "email": "synthetic@example.invalid",
        "role": "viewer",
    }

    missing = client.post(f"/api/v1/organisations/{organisation_id}/members", json=payload)
    assert missing.status_code == 403
    assert missing.json()["detail"]["code"] == "CSRF_REJECTED"

    ok = client.post(
        f"/api/v1/organisations/{organisation_id}/members",
        json=payload,
        headers=unsafe_headers(),
    )
    assert ok.status_code == 201, ok.text
    assert ok.json()["status"] == "invited"
    assert store.calls[-1][1]["identity_subject"] == "synthetic-subject"


def test_create_member_duplicate_maps_to_conflict(client) -> None:
    organisation_id = uuid4()
    store = FakeMembersStore()
    store.error = MembersConflict("duplicate_member")
    install(store)

    response = client.post(
        f"/api/v1/organisations/{organisation_id}/members",
        json={"identity_subject": "s", "email": "dup@example.invalid"},
        headers=unsafe_headers(),
    )

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "DUPLICATE_MEMBER"


def test_update_member_empty_patch_maps_to_validation(client) -> None:
    organisation_id = uuid4()
    store = FakeMembersStore()
    store.error = MembersValidationError("empty_update")
    install(store)

    response = client.patch(
        f"/api/v1/organisations/{organisation_id}/members/{uuid4()}",
        json={},
        headers=unsafe_headers(),
    )

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "EMPTY_UPDATE"


def test_update_member_missing_maps_to_not_found(client) -> None:
    organisation_id = uuid4()
    install(FakeMembersStore())

    response = client.patch(
        f"/api/v1/organisations/{organisation_id}/members/{uuid4()}",
        json={"status": "suspended"},
        headers=unsafe_headers(),
    )

    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "NOT_FOUND"


def test_get_organisation_returns_role_and_permissions(client) -> None:
    organisation_id = uuid4()
    store = FakeMembersStore()
    store.organisation = organisation_record(organisation_id)
    install(store)

    response = client.get(f"/api/v1/organisations/{organisation_id}/organisation")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["slug"] == "synthetic-org"
    assert body["role"] == "owner"
    assert "organisation.manage" in body["permissions"]


# ------------------------------------------------------- store security rules


class FakeResult:
    def __init__(self, row=None, rows=None):
        self._row = row
        self._rows = rows or []

    def mappings(self):
        return self

    def first(self):
        return self._row

    def one(self):
        return self._row

    def all(self):
        return self._rows


class FakeTransaction:
    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


def member_row(
    member_id,
    organisation_id,
    *,
    role="member",
    status="active",
    email="member@example.invalid",
    display_name="Member",
    account_id=None,
) -> dict:
    return {
        "id": member_id,
        "organisation_id": organisation_id,
        "identity_subject": f"subject-{member_id}",
        "email": email,
        "display_name": display_name,
        "role": role,
        "status": status,
        "account_id": account_id,
        "created_at": NOW,
        "updated_at": NOW,
    }


class FakeSession:
    """Emulates the SQL MembersStore issues; real authorize_organisation runs."""

    def __init__(self, *, organisation: dict, members: dict, actor_account_id):
        self.organisation = organisation
        self.members = members  # id -> row dict
        self.actor_account_id = actor_account_id
        self.calls: list[tuple[str, dict | None]] = []
        self.audit_calls: list[dict] = []

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def begin(self):
        return FakeTransaction()

    def rollback(self):
        return None

    def _actor_row(self, organisation_id, account_id=None):
        if str(self.organisation["id"]) != str(organisation_id):
            return None
        if account_id is not None and str(account_id) != str(self.actor_account_id):
            return None
        snapshot = getattr(self, "_actor_snapshot", None)
        if snapshot is not None:
            return {
                "membership_id": snapshot["id"],
                "role": snapshot["role"],
                "membership_status": snapshot["status"],
                "organisation_id": self.organisation["id"],
                "organisation_status": self.organisation["status"],
            }
        for row in self.members.values():
            if row["account_id"] == self.actor_account_id:
                return {
                    "membership_id": row["id"],
                    "role": row["role"],
                    "membership_status": row["status"],
                    "organisation_id": self.organisation["id"],
                    "organisation_status": self.organisation["status"],
                }
        return None

    def _public(self, row, *, is_self=False) -> dict:
        return {
            "id": row["id"],
            "organisation_id": row["organisation_id"],
            "email": row["email"],
            "display_name": row["display_name"],
            "role": row["role"],
            "status": row["status"],
            "linked": row["account_id"] is not None,
            "is_self": is_self,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def execute(self, statement, parameters=None):
        sql = str(statement)
        params = parameters or {}
        self.calls.append((sql, params))

        if "set_config" in sql:
            return FakeResult()
        if "FROM organisation_members AS m" in sql and "JOIN organisations" in sql:
            return FakeResult(
                row=self._actor_row(params["organisation_id"], params.get("account_id"))
            )
        if "INSERT INTO audit_events" in sql:
            self.audit_calls.append(params)
            return FakeResult()
        if "SELECT id FROM organisations" in sql:
            return FakeResult(row={"id": self.organisation["id"]})
        if "count(*) AS owner_count" in sql:
            count = sum(
                1
                for row in self.members.values()
                if row["role"] == "owner" and row["status"] == "active"
            )
            return FakeResult(row={"owner_count": count})
        if "count(*) AS total" in sql:
            count = sum(
                1
                for row in self.members.values()
                if row["organisation_id"] == UUID(str(params["organisation_id"]))
                and (params.get("status") is None or row["status"] == params["status"])
            )
            return FakeResult(row={"total": count})
        if "INSERT INTO organisation_members" in sql:
            for existing in self.members.values():
                if (
                    existing["email"] == params["email"]
                    or existing["identity_subject"] == params["identity_subject"]
                ):
                    raise IntegrityError("INSERT", {}, Exception("duplicate"))
            new_id = uuid4()
            row = member_row(
                new_id,
                UUID(str(params["organisation_id"])),
                role=params["role"],
                status="invited",
                email=params["email"],
                display_name=params["display_name"],
            )
            row["identity_subject"] = params["identity_subject"]
            self.members[new_id] = row
            return FakeResult(row=self._public(row))
        if "UPDATE organisation_members" in sql:
            row = self.members[UUID(str(params["member_id"]))]
            if params.get("email") is not None:
                for other in self.members.values():
                    if other["id"] != row["id"] and other["email"] == params["email"]:
                        raise IntegrityError("UPDATE", {}, Exception("duplicate"))
                row["email"] = params["email"]
            if params.get("display_name") is not None:
                row["display_name"] = params["display_name"]
            if params.get("role") is not None:
                row["role"] = params["role"]
            if params.get("status") is not None:
                row["status"] = params["status"]
            return FakeResult(row=self._public(row))
        if "UPDATE organisations" in sql:
            self.organisation["name"] = params["name"]
            return FakeResult(row=dict(self.organisation))
        if "ORDER BY COALESCE(display_name, email)" in sql:
            actor_id = params["actor_membership_id"]
            rows = [
                self._public(row, is_self=str(row["id"]) == str(actor_id))
                for row in self.members.values()
                if row["organisation_id"] == UUID(str(params["organisation_id"]))
                and (params.get("status") is None or row["status"] == params["status"])
            ]
            return FakeResult(rows=rows)
        if "FROM organisation_members" in sql and "FOR UPDATE" in sql:
            row = self.members.get(UUID(str(params["member_id"])))
            return FakeResult(row=self._public(row) if row else None)
        if "FROM organisations" in sql:
            if self.organisation["id"] == UUID(str(params["organisation_id"])):
                return FakeResult(row=dict(self.organisation))
            return FakeResult()
        return FakeResult()


class World:
    """A synthetic organisation with owner/admin/member/viewer accounts."""

    def __init__(self, *, actor_role: str = "owner"):
        self.organisation_id = uuid4()
        self.organisation = {
            "id": self.organisation_id,
            "name": "Synthetic Organisation",
            "slug": "synthetic-org",
            "status": "active",
            "created_at": NOW,
            "updated_at": NOW,
        }
        self.account_ids = {role: uuid4() for role in ("owner", "admin", "member", "viewer")}
        self.members: dict[UUID, dict] = {}
        for role, account_id in self.account_ids.items():
            member_id = uuid4()
            self.members[member_id] = member_row(
                member_id,
                self.organisation_id,
                role=role,
                email=f"{role}@example.invalid",
                display_name=role.title(),
                account_id=account_id,
            )
        self.actor_role = actor_role
        self.session = FakeSession(
            organisation=self.organisation,
            members=self.members,
            actor_account_id=self.account_ids[actor_role],
        )
        self.store = MembersStore(lambda: self.session)

    def member_id(self, role: str) -> UUID:
        return next(row["id"] for row in self.members.values() if row["role"] == role)

    @property
    def actor_account(self) -> UUID:
        return self.account_ids[self.actor_role]


def test_owner_lists_members_and_sees_self_row() -> None:
    world = World(actor_role="owner")

    page = world.store.list_members(
        account_id=world.actor_account, organisation_id=world.organisation_id
    )
    records = page.items
    assert page.total == 4

    assert len(records) == 4
    self_rows = [r for r in records if r.is_self]
    assert len(self_rows) == 1 and self_rows[0].role == "owner"
    assert all(r.linked for r in records)


def test_viewer_cannot_list_members() -> None:
    world = World(actor_role="viewer")

    with pytest.raises(TenantAuthorizationError):
        world.store.list_members(
            account_id=world.actor_account, organisation_id=world.organisation_id
        )


def test_cross_tenant_actor_is_denied() -> None:
    world = World(actor_role="owner")

    with pytest.raises(TenantAuthorizationError):
        world.store.list_members(account_id=uuid4(), organisation_id=world.organisation_id)


def test_admin_invites_viewer_and_audit_is_written() -> None:
    world = World(actor_role="admin")

    record = world.store.create_member(
        account_id=world.actor_account,
        organisation_id=world.organisation_id,
        identity_subject="subject-new",
        email="new@example.invalid",
        display_name="New Person",
        role="viewer",
    )

    assert record.status == "invited"
    assert record.linked is False
    assert world.session.audit_calls[-1]["action"] == "member.invited"


def test_admin_cannot_invite_owner_or_admin() -> None:
    world = World(actor_role="admin")

    for role in ("owner", "admin"):
        with pytest.raises(TenantAuthorizationError):
            world.store.create_member(
                account_id=world.actor_account,
                organisation_id=world.organisation_id,
                identity_subject=f"subject-{role}",
                email=f"{role}-invite@example.invalid",
                display_name=None,
                role=role,
            )


def test_owner_invite_duplicate_email_conflicts() -> None:
    world = World(actor_role="owner")

    with pytest.raises(MembersConflict) as excinfo:
        world.store.create_member(
            account_id=world.actor_account,
            organisation_id=world.organisation_id,
            identity_subject="subject-other",
            email="member@example.invalid",
            display_name=None,
            role="member",
        )

    assert excinfo.value.code == "duplicate_member"


def test_admin_suspends_member_but_not_owner() -> None:
    world = World(actor_role="admin")

    record = world.store.update_member(
        account_id=world.actor_account,
        organisation_id=world.organisation_id,
        member_id=world.member_id("member"),
        status="suspended",
    )
    assert record.status == "suspended"
    assert world.session.audit_calls[-1]["action"] == "member.updated"

    with pytest.raises(TenantAuthorizationError):
        world.store.update_member(
            account_id=world.actor_account,
            organisation_id=world.organisation_id,
            member_id=world.member_id("owner"),
            status="suspended",
        )


def test_admin_cannot_assign_admin_role() -> None:
    world = World(actor_role="admin")

    with pytest.raises(TenantAuthorizationError):
        world.store.update_member(
            account_id=world.actor_account,
            organisation_id=world.organisation_id,
            member_id=world.member_id("member"),
            role="admin",
        )


def test_owner_changes_role_and_audits_transition() -> None:
    world = World(actor_role="owner")

    record = world.store.update_member(
        account_id=world.actor_account,
        organisation_id=world.organisation_id,
        member_id=world.member_id("member"),
        role="viewer",
    )

    assert record.role == "viewer"
    assert world.session.audit_calls[-1]["details"] == ('{"role_from":"member","role_to":"viewer"}')


def test_self_modification_is_refused() -> None:
    world = World(actor_role="owner")

    with pytest.raises(MembersConflict) as excinfo:
        world.store.update_member(
            account_id=world.actor_account,
            organisation_id=world.organisation_id,
            member_id=world.member_id("owner"),
            role="admin",
        )

    assert excinfo.value.code == "cannot_modify_self"


def test_last_active_owner_cannot_be_demoted() -> None:
    world = World(actor_role="owner")
    # Crafted state: the acting owner's membership row is presented by the
    # authorization lookup as an active owner, but the owner-count query
    # (which reads the live members table) sees only the target as an
    # active owner, so the last-owner guard must refuse the demotion.
    actor_row = world.members[world.member_id("owner")]
    snapshot = dict(actor_row)
    world.session._actor_snapshot = snapshot  # noqa: SLF001 - fake seam
    actor_row["status"] = "suspended"
    target_id = uuid4()
    world.members[target_id] = member_row(
        target_id,
        world.organisation_id,
        role="owner",
        email="second-owner@example.invalid",
        account_id=uuid4(),
    )

    with pytest.raises(MembersConflict) as excinfo:
        world.store.update_member(
            account_id=world.actor_account,
            organisation_id=world.organisation_id,
            member_id=target_id,
            role="member",
        )

    assert excinfo.value.code == "last_owner"


def test_update_missing_member_not_found() -> None:
    world = World(actor_role="owner")

    with pytest.raises(MembersNotFound):
        world.store.update_member(
            account_id=world.actor_account,
            organisation_id=world.organisation_id,
            member_id=uuid4(),
            status="suspended",
        )


def test_empty_update_rejected_without_touching_store() -> None:
    world = World(actor_role="owner")

    with pytest.raises(MembersValidationError) as excinfo:
        world.store.update_member(
            account_id=world.actor_account,
            organisation_id=world.organisation_id,
            member_id=world.member_id("member"),
        )

    assert excinfo.value.code == "empty_update"
    assert world.session.audit_calls == []


def test_organisation_rename_owner_only_and_audited() -> None:
    owner_world = World(actor_role="owner")
    record = owner_world.store.update_organisation(
        account_id=owner_world.actor_account,
        organisation_id=owner_world.organisation_id,
        name="Renamed Organisation",
    )
    assert record.name == "Renamed Organisation"
    assert record.role == "owner"
    assert "organisation.manage" in record.permissions
    assert owner_world.session.audit_calls[-1]["action"] == "organisation.updated"

    admin_world = World(actor_role="admin")
    with pytest.raises(TenantAuthorizationError):
        admin_world.store.update_organisation(
            account_id=admin_world.actor_account,
            organisation_id=admin_world.organisation_id,
            name="Admin Rename Attempt",
        )
