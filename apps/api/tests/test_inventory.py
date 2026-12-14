"""Inventory Core API contract tests (auth, CSRF, error mapping, pagination)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from opspilot_api.authz import TenantAuthorizationError
from opspilot_api.config import Settings, get_settings
from opspilot_api.dependencies import (
    SessionPrincipal,
    get_inventory_store,
    get_optional_principal,
)
from opspilot_api.inventory_store import (
    AssetPage,
    AssetRecord,
    InventoryConflict,
    InventoryNotFound,
    InventoryValidationError,
    SitePage,
    SiteRecord,
)
from opspilot_api.main import app
from opspilot_api.security import derive_csrf_token
from sqlalchemy.exc import SQLAlchemyError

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


def site_record(organisation_id: UUID, **overrides) -> SiteRecord:
    values = {
        "id": uuid4(),
        "organisation_id": organisation_id,
        "name": "Synthetic Site",
        "address": None,
        "status": "active",
        "archived_at": None,
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(overrides)
    return SiteRecord(**values)


def asset_record(organisation_id: UUID, **overrides) -> AssetRecord:
    values = {
        "id": uuid4(),
        "organisation_id": organisation_id,
        "site_id": None,
        "name": "Synthetic Asset",
        "asset_type": "server",
        "status": "active",
        "hostname": None,
        "serial_number": None,
        "archived_at": None,
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(overrides)
    return AssetRecord(**values)


class FakeInventoryStore:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.error: Exception | None = None
        self.site: SiteRecord | None = None
        self.asset: AssetRecord | None = None
        self.sites: list[SiteRecord] = []
        self.assets: list[AssetRecord] = []

    def _record(self, name: str, kwargs: dict) -> None:
        self.calls.append((name, kwargs))
        if self.error is not None:
            raise self.error

    def list_sites(self, **kwargs):
        self._record("list_sites", kwargs)
        return SitePage(
            items=self.sites, total=getattr(self, "sites_total", len(self.sites))
        )

    def get_site(self, **kwargs):
        self._record("get_site", kwargs)
        if self.site is None:
            raise InventoryNotFound("site_not_found")
        return self.site

    def create_site(self, **kwargs):
        self._record("create_site", kwargs)
        return self.site

    def update_site(self, **kwargs):
        self._record("update_site", kwargs)
        return self.site

    def archive_site(self, **kwargs):
        self._record("archive_site", kwargs)
        return self.site

    def restore_site(self, **kwargs):
        self._record("restore_site", kwargs)
        return self.site

    def list_assets(self, **kwargs):
        self._record("list_assets", kwargs)
        return AssetPage(
            items=self.assets,
            total=getattr(self, "assets_total", len(self.assets)),
        )

    def get_asset(self, **kwargs):
        self._record("get_asset", kwargs)
        if self.asset is None:
            raise InventoryNotFound("asset_not_found")
        return self.asset

    def create_asset(self, **kwargs):
        self._record("create_asset", kwargs)
        return self.asset

    def update_asset(self, **kwargs):
        self._record("update_asset", kwargs)
        return self.asset

    def archive_asset(self, **kwargs):
        self._record("archive_asset", kwargs)
        return self.asset

    def restore_asset(self, **kwargs):
        self._record("restore_asset", kwargs)
        return self.asset


@pytest.fixture
def client():
    try:
        yield TestClient(app, base_url=ORIGIN)
    finally:
        app.dependency_overrides.clear()


def install(store, *, authenticated: bool = True):
    app.dependency_overrides[get_settings] = lambda: make_settings()
    app.dependency_overrides[get_inventory_store] = lambda: store
    app.dependency_overrides[get_optional_principal] = lambda: (
        principal() if authenticated else None
    )


def unsafe_headers(**extra) -> dict[str, str]:
    headers = {"Origin": ORIGIN, "X-CSRF-Token": CSRF}
    headers.update(extra)
    return headers


def site_payload() -> dict:
    return {"name": "  Synthetic Site  ", "address": "  "}


def test_inventory_routes_require_authentication(client) -> None:
    install(FakeInventoryStore(), authenticated=False)
    organisation_id = uuid4()
    assert client.get(f"/api/v1/organisations/{organisation_id}/sites").status_code == 401
    assert client.get(f"/api/v1/organisations/{organisation_id}/assets").status_code == 401


def test_list_sites_returns_safe_shape_and_pagination(client) -> None:
    organisation_id = uuid4()
    store = FakeInventoryStore()
    store.sites = [site_record(organisation_id)]
    install(store)

    response = client.get(
        f"/api/v1/organisations/{organisation_id}/sites?status=active&limit=10&offset=5"
    )

    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["limit"] == 10 and body["offset"] == 5
    assert body["total"] == 1
    assert body["items"][0]["organisation_id"] == str(organisation_id)
    assert store.calls[-1][1]["status"] == "active"
    assert store.calls[-1][1]["limit"] == 10


def test_create_site_requires_csrf_and_origin(client) -> None:
    organisation_id = uuid4()
    store = FakeInventoryStore()
    store.site = site_record(organisation_id)
    install(store)

    missing = client.post(
        f"/api/v1/organisations/{organisation_id}/sites", json=site_payload()
    )
    assert missing.status_code == 403
    assert missing.json()["detail"]["code"] == "CSRF_REJECTED"

    wrong_origin = client.post(
        f"/api/v1/organisations/{organisation_id}/sites",
        json=site_payload(),
        headers=unsafe_headers(Origin="https://evil.example"),
    )
    assert wrong_origin.status_code == 403

    ok = client.post(
        f"/api/v1/organisations/{organisation_id}/sites",
        json=site_payload(),
        headers=unsafe_headers(),
    )
    assert ok.status_code == 201, ok.text
    assert ok.json()["name"] == "Synthetic Site"
    assert store.calls[-1][1]["name"] == "Synthetic Site"
    assert store.calls[-1][1]["address"] is None


def test_create_site_duplicate_maps_to_conflict(client) -> None:
    organisation_id = uuid4()
    store = FakeInventoryStore()
    store.error = InventoryConflict("duplicate_name")
    install(store)

    response = client.post(
        f"/api/v1/organisations/{organisation_id}/sites",
        json=site_payload(),
        headers=unsafe_headers(),
    )

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "DUPLICATE_NAME"


def test_get_site_missing_maps_to_not_found(client) -> None:
    organisation_id = uuid4()
    install(FakeInventoryStore())

    response = client.get(
        f"/api/v1/organisations/{organisation_id}/sites/{uuid4()}"
    )

    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "NOT_FOUND"


def test_authorization_denial_maps_to_forbidden(client) -> None:
    organisation_id = uuid4()
    store = FakeInventoryStore()
    store.error = TenantAuthorizationError("permission_denied")
    install(store)

    response = client.get(f"/api/v1/organisations/{organisation_id}/sites")

    assert response.status_code == 403
    assert response.json() == {"detail": "Forbidden"}


def test_invalid_site_reference_maps_to_unprocessable(client) -> None:
    organisation_id = uuid4()
    store = FakeInventoryStore()
    store.error = InventoryValidationError("invalid_site")
    install(store)

    response = client.post(
        f"/api/v1/organisations/{organisation_id}/assets",
        json={"name": "Asset", "asset_type": "server", "site_id": str(uuid4())},
        headers=unsafe_headers(),
    )

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "INVALID_SITE"


def test_archive_site_active_assets_maps_to_conflict(client) -> None:
    organisation_id = uuid4()
    store = FakeInventoryStore()
    store.error = InventoryConflict("site_has_active_assets")
    install(store)

    response = client.post(
        f"/api/v1/organisations/{organisation_id}/sites/{uuid4()}/archive",
        headers=unsafe_headers(),
    )

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "SITE_HAS_ACTIVE_ASSETS"


def test_restore_asset_under_archived_site_maps_to_conflict(client) -> None:
    organisation_id = uuid4()
    store = FakeInventoryStore()
    store.error = InventoryConflict("site_archived")
    install(store)

    response = client.post(
        f"/api/v1/organisations/{organisation_id}/assets/{uuid4()}/restore",
        headers=unsafe_headers(),
    )

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "SITE_ARCHIVED"


def test_database_failure_maps_to_service_unavailable(client) -> None:
    organisation_id = uuid4()
    store = FakeInventoryStore()
    store.error = SQLAlchemyError("synthetic database failure")
    install(store)

    response = client.get(f"/api/v1/organisations/{organisation_id}/assets")

    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "SERVICE_UNAVAILABLE"


def test_list_assets_filters_and_pagination(client) -> None:
    organisation_id = uuid4()
    site_id = uuid4()
    store = FakeInventoryStore()
    custodian_id = uuid4()
    store.assets = [
        asset_record(organisation_id, site_id=site_id),
        asset_record(
            organisation_id,
            custodian_member_id=custodian_id,
            custodian_label="Synthetic Member",
        ),
    ]
    install(store)

    response = client.get(
        f"/api/v1/organisations/{organisation_id}/assets"
        f"?status=maintenance&site_id={site_id}&limit=20&offset=2"
    )

    assert response.status_code == 200, response.text
    assert response.json()["items"][0]["site_id"] == str(site_id)
    # Custodian label is exposed on the read path so collapsed list rows can
    # name the accountable member without a members.read permission.
    assert response.json()["items"][0]["custodian_label"] is None
    assert response.json()["items"][1]["custodian_member_id"] == str(custodian_id)
    assert response.json()["items"][1]["custodian_label"] == "Synthetic Member"
    last = store.calls[-1][1]
    assert last["status"] == "maintenance"
    assert last["site_id"] == site_id
    assert last["search"] is None
    assert response.json()["total"] == 2
    assert last["limit"] == 20 and last["offset"] == 2


def test_list_assets_passes_search_and_total(client) -> None:
    organisation_id = uuid4()
    store = FakeInventoryStore()
    store.assets = [asset_record(organisation_id, hostname="core-switch-01")]
    store.assets_total = 42
    install(store)

    response = client.get(
        f"/api/v1/organisations/{organisation_id}/assets"
        "?search=%20Core-Switch%20&limit=20&offset=0"
    )

    assert response.status_code == 200, response.text
    assert response.json()["total"] == 42
    # Raw value reaches the store, which trims/normalises before binding it
    # as an escaped ILIKE parameter; the API never interpolates it into SQL.
    assert store.calls[-1][1]["search"] == " Core-Switch "


def test_list_assets_rejects_overlong_search(client) -> None:
    install(FakeInventoryStore())
    response = client.get(
        f"/api/v1/organisations/{uuid4()}/assets?search={'x' * 121}"
    )
    assert response.status_code == 422


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "offset=-1", "status=deleted"])
def test_invalid_query_parameters_are_rejected(client, query: str) -> None:
    install(FakeInventoryStore())
    response = client.get(f"/api/v1/organisations/{uuid4()}/sites?{query}")
    assert response.status_code == 422


def test_asset_patch_passes_site_clear_and_field_presence(client) -> None:
    organisation_id = uuid4()
    store = FakeInventoryStore()
    store.asset = asset_record(organisation_id)
    install(store)

    response = client.patch(
        f"/api/v1/organisations/{organisation_id}/assets/{store.asset.id}",
        json={"site_id": None, "hostname": ""},
        headers=unsafe_headers(),
    )

    assert response.status_code == 200, response.text
    last = store.calls[-1][1]
    assert last["site_id_provided"] is True
    assert last["site_id"] is None
    assert last["hostname_provided"] is True
    assert last["hostname"] is None


def test_empty_site_patch_is_rejected_without_store_call(client) -> None:
    """BE15-02: a field-less PATCH must not write an update or audit event."""
    organisation_id = uuid4()
    store = FakeInventoryStore()
    install(store)

    response = client.patch(
        f"/api/v1/organisations/{organisation_id}/sites/{uuid4()}",
        json={},
        headers=unsafe_headers(),
    )

    assert response.status_code == 422, response.text
    assert response.json() == {"detail": {"code": "EMPTY_UPDATE"}}
    assert store.calls == []


def test_empty_asset_patch_is_rejected_without_store_call(client) -> None:
    """BE15-02: a field-less PATCH must not write an update or audit event."""
    organisation_id = uuid4()
    store = FakeInventoryStore()
    install(store)

    response = client.patch(
        f"/api/v1/organisations/{organisation_id}/assets/{uuid4()}",
        json={},
        headers=unsafe_headers(),
    )

    assert response.status_code == 422, response.text
    assert response.json() == {"detail": {"code": "EMPTY_UPDATE"}}
    assert store.calls == []
