"""Tenant-scoped inventory access endpoint and store boundary tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from opspilot_api.authz import TenantAuthorizationError
from opspilot_api.dependencies import (
    SessionPrincipal,
    get_optional_principal,
    get_tenant_store,
)
from opspilot_api.main import app
from opspilot_api.tenant_store import TenantStore
from sqlalchemy.exc import SQLAlchemyError

ORIGIN = "http://localhost:3000"


class FakeResult:
    def __init__(self, row):
        self._row = row

    def mappings(self):
        return self

    def first(self):
        return self._row


class FakeTransaction:
    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class FakeSession:
    def __init__(self, *, membership, organisation, fail_organisation=False):
        self._membership = membership
        self._organisation = organisation
        self._fail_organisation = fail_organisation
        self.calls: list[tuple[str, dict | None]] = []

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def begin(self):
        return FakeTransaction()

    def execute(self, statement, parameters=None):
        sql = str(statement)
        self.calls.append((sql, parameters))
        requested_id = (parameters or {}).get("organisation_id")
        if "FROM organisation_members" in sql:
            if (
                self._membership is not None
                and str(self._membership["organisation_id"]) != str(requested_id)
            ):
                return FakeResult(None)
            return FakeResult(self._membership)
        if "FROM organisations" in sql:
            if self._fail_organisation:
                raise SQLAlchemyError("synthetic database failure")
            if (
                self._organisation is not None
                and str(self._organisation["organisation_id"]) != str(requested_id)
            ):
                return FakeResult(None)
            return FakeResult(self._organisation)
        return FakeResult(None)


class FakeSessionFactory:
    def __init__(self, session):
        self._session = session

    def __call__(self):
        return self._session


class FakeTenantStore:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.requested: list[tuple[UUID, UUID]] = []

    def get_inventory_access(self, *, account_id, organisation_id):
        self.requested.append((account_id, organisation_id))
        if self.error is not None:
            raise self.error
        return self.result

    def get_services_access(self, *, account_id, organisation_id):
        self.requested.append((account_id, organisation_id))
        if self.error is not None:
            raise self.error
        return self.result

    def get_incidents_access(self, *, account_id, organisation_id):
        self.requested.append((account_id, organisation_id))
        if self.error is not None:
            raise self.error
        return self.result


def membership_row(*, role="member", organisation_id=None, membership_status="active"):
    return {
        "membership_id": uuid4(),
        "role": role,
        "membership_status": membership_status,
        "organisation_id": organisation_id or uuid4(),
        "organisation_status": "active",
    }


def organisation_row(organisation_id):
    return {
        "organisation_id": organisation_id,
        "name": "Synthetic Organisation",
        "slug": "synthetic-organisation",
    }


def principal(account_id=None):
    now = datetime.now(UTC)
    return SessionPrincipal(
        account_id=account_id or uuid4(),
        session_id=uuid4(),
        idle_expires_at=now + timedelta(minutes=30),
        absolute_expires_at=now + timedelta(hours=12),
        session_token=b"x" * 32,
        csrf_token="synthetic-csrf",
    )


@pytest.fixture
def client():
    try:
        yield TestClient(app, base_url=ORIGIN)
    finally:
        app.dependency_overrides.clear()


def _install(principal_value, store):
    app.dependency_overrides[get_optional_principal] = lambda: principal_value
    app.dependency_overrides[get_tenant_store] = lambda: store


def _get(client, organisation_id):
    return client.get(f"/api/v1/organisations/{organisation_id}/inventory/access")


def test_inventory_access_requires_authentication(client) -> None:
    _install(None, FakeTenantStore())
    response = _get(client, uuid4())
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "UNAUTHENTICATED"


def test_inventory_access_returns_safe_member_metadata(client) -> None:
    account_id = uuid4()
    organisation_id = uuid4()

    from opspilot_api.tenant_store import InventoryAccess

    store = FakeTenantStore(
        InventoryAccess(
            organisation_id=organisation_id,
            name="Synthetic Organisation",
            slug="synthetic-organisation",
            role="member",
            permissions=("inventory.read", "inventory.write"),
        )
    )
    _install(principal(account_id), store)

    response = _get(client, organisation_id)

    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {
        "organisation_id": str(organisation_id),
        "name": "Synthetic Organisation",
        "slug": "synthetic-organisation",
        "role": "member",
        "permissions": ["inventory.read", "inventory.write"],
    }
    assert store.requested == [(account_id, organisation_id)]


def test_inventory_access_maps_authorization_denial_to_forbidden(client) -> None:
    _install(
        principal(),
        FakeTenantStore(error=TenantAuthorizationError("permission_denied")),
    )
    response = _get(client, uuid4())
    assert response.status_code == 403
    assert response.json() == {"detail": "Forbidden"}


def test_inventory_access_maps_database_failure_to_service_unavailable(client) -> None:
    _install(
        principal(),
        FakeTenantStore(error=SQLAlchemyError("synthetic database failure")),
    )
    response = _get(client, uuid4())
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "TENANT_UNAVAILABLE"


def test_services_access_requires_authentication(client) -> None:
    _install(None, FakeTenantStore())
    response = client.get(f"/api/v1/organisations/{uuid4()}/services/access")
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "UNAUTHENTICATED"


def test_services_access_returns_safe_member_metadata(client) -> None:
    account_id = uuid4()
    organisation_id = uuid4()

    from opspilot_api.tenant_store import InventoryAccess

    store = FakeTenantStore(
        InventoryAccess(
            organisation_id=organisation_id,
            name="Synthetic Organisation",
            slug="synthetic-organisation",
            role="viewer",
            permissions=("services.read",),
        )
    )
    _install(principal(account_id), store)

    response = client.get(f"/api/v1/organisations/{organisation_id}/services/access")

    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {
        "organisation_id": str(organisation_id),
        "name": "Synthetic Organisation",
        "slug": "synthetic-organisation",
        "role": "viewer",
        "permissions": ["services.read"],
    }
    assert store.requested == [(account_id, organisation_id)]


def test_incidents_access_requires_authentication(client) -> None:
    _install(None, FakeTenantStore())
    response = client.get(f"/api/v1/organisations/{uuid4()}/incidents/access")
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "UNAUTHENTICATED"


def test_incidents_access_returns_safe_member_metadata(client) -> None:
    account_id = uuid4()
    organisation_id = uuid4()

    from opspilot_api.tenant_store import InventoryAccess

    store = FakeTenantStore(
        InventoryAccess(
            organisation_id=organisation_id,
            name="Synthetic Organisation",
            slug="synthetic-organisation",
            role="viewer",
            permissions=("incidents.read",),
        )
    )
    _install(principal(account_id), store)

    response = client.get(f"/api/v1/organisations/{organisation_id}/incidents/access")

    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {
        "organisation_id": str(organisation_id),
        "name": "Synthetic Organisation",
        "slug": "synthetic-organisation",
        "role": "viewer",
        "permissions": ["incidents.read"],
    }
    assert store.requested == [(account_id, organisation_id)]


@pytest.mark.parametrize(
    ("role", "expected"),
    [
        ("owner", ["inventory.manage", "inventory.read", "inventory.write"]),
        ("admin", ["inventory.manage", "inventory.read", "inventory.write"]),
        ("member", ["inventory.read", "inventory.write"]),
        ("viewer", ["inventory.read"]),
    ],
)
def test_tenant_store_authorizes_and_sets_context_before_org_query(
    client,
    role: str,
    expected: list[str],
) -> None:
    account_id = uuid4()
    organisation_id = uuid4()
    session = FakeSession(
        membership=membership_row(role=role, organisation_id=organisation_id),
        organisation=organisation_row(organisation_id),
    )
    store = TenantStore(FakeSessionFactory(session))
    _install(principal(account_id), store)

    response = _get(client, organisation_id)

    assert response.status_code == 200, response.text
    assert response.json()["permissions"] == expected
    assert response.json()["role"] == role
    statements = [sql for sql, _ in session.calls]
    assert "app.user_id" in statements[0]
    membership_index = next(
        index for index, sql in enumerate(statements) if "FROM organisation_members" in sql
    )
    tenant_index = next(
        index for index, sql in enumerate(statements) if "app.tenant_id" in sql
    )
    organisation_index = next(
        index
        for index, sql in enumerate(statements)
        if "FROM organisations" in sql and "FROM organisation_members" not in sql
    )
    assert membership_index < tenant_index < organisation_index


@pytest.mark.parametrize(
    "membership",
    [
        None,
        membership_row(membership_status="invited"),
        membership_row(membership_status="suspended"),
        membership_row(role="unknown"),
    ],
)
def test_tenant_store_denies_inactive_unknown_or_missing_membership_without_context(
    client,
    membership,
) -> None:
    organisation_id = uuid4()
    session = FakeSession(
        membership=membership,
        organisation=organisation_row(organisation_id),
    )
    _install(principal(), TenantStore(FakeSessionFactory(session)))

    response = _get(client, organisation_id)

    assert response.status_code == 403
    assert response.json() == {"detail": "Forbidden"}
    assert all("app.tenant_id" not in sql for sql, _ in session.calls)


def test_tenant_store_rejects_foreign_organisation_selector_without_context(
    client,
) -> None:
    organisation_a = uuid4()
    organisation_b = uuid4()
    session = FakeSession(
        membership=membership_row(organisation_id=organisation_a),
        organisation=organisation_row(organisation_a),
    )
    _install(principal(), TenantStore(FakeSessionFactory(session)))

    response = _get(client, organisation_b)

    assert response.status_code == 403
    assert response.json() == {"detail": "Forbidden"}
    assert all("app.tenant_id" not in sql for sql, _ in session.calls)


def test_tenant_store_does_not_return_a_foreign_org_row(client) -> None:
    organisation_id = uuid4()
    session = FakeSession(
        membership=membership_row(organisation_id=organisation_id),
        organisation=None,
    )
    _install(principal(), TenantStore(FakeSessionFactory(session)))

    response = _get(client, organisation_id)

    assert response.status_code == 403
    assert response.json() == {"detail": "Forbidden"}
