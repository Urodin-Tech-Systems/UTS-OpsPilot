"""Opt-in Inventory Core store integration tests against a migrated database.

These tests exercise the real ``InventoryStore`` SQL as ``opspilot_app`` against
a disposable, migrated database. Seeding uses a separate administrative
connection supplied through ``INVENTORY_ADMIN_DATABASE_URL``; the store itself
never runs as a superuser or a BYPASSRLS role.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable
from threading import Event, Thread

import pytest
from opspilot_api.authz import TenantAuthorizationError
from opspilot_api.inventory_store import (
    InventoryConflict,
    InventoryNotFound,
    InventoryStore,
    InventoryValidationError,
)
from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

RUN_INTEGRATION = os.getenv("RUN_INVENTORY_DATABASE_INTEGRATION") == "1"
DATABASE_URL = os.getenv("DATABASE_URL")
ADMIN_DATABASE_URL = os.getenv("INVENTORY_ADMIN_DATABASE_URL")

pytestmark = pytest.mark.skipif(
    not RUN_INTEGRATION,
    reason="set RUN_INVENTORY_DATABASE_INTEGRATION=1 to run inventory database tests",
)


@pytest.fixture(scope="module")
def engines():
    if not DATABASE_URL or not ADMIN_DATABASE_URL:
        pytest.fail(
            "DATABASE_URL and INVENTORY_ADMIN_DATABASE_URL must be set "
            "when inventory database integration is enabled"
        )
    app = create_engine(DATABASE_URL, pool_pre_ping=True)
    admin = create_engine(ADMIN_DATABASE_URL, pool_pre_ping=True)
    try:
        yield app, admin
    finally:
        app.dispose()
        admin.dispose()


def seed_organisation(admin, roles: dict[str, uuid.UUID]) -> uuid.UUID:
    """Create one organisation and active memberships for the supplied roles."""
    organisation_id = uuid.uuid4()
    suffix = uuid.uuid4().hex
    with admin.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO organisations (id, slug, name) "
                "VALUES (:id, :slug, :name)"
            ),
            {
                "id": organisation_id,
                "slug": f"inv-{suffix}",
                "name": f"Inventory {suffix}",
            },
        )
        for role, account_id in roles.items():
            connection.execute(
                text(
                    "INSERT INTO auth.accounts (id, status) VALUES (:id, 'active') "
                    "ON CONFLICT (id) DO NOTHING"
                ),
                {"id": account_id},
            )
            connection.execute(
                text(
                    "INSERT INTO organisation_members "
                    "  (organisation_id, identity_subject, email, display_name, "
                    "   role, status, account_id) "
                    "VALUES "
                    "  (:org, :subject, :email, :display, :role, 'active', :account)"
                ),
                {
                    "org": organisation_id,
                    "subject": f"inv-{role}-{suffix}",
                    "email": f"{role}-{suffix}@example.invalid",
                    "display": f"Inventory {role}",
                    "role": role,
                    "account": account_id,
                },
            )
    return organisation_id


def audit_count(admin, organisation_id: uuid.UUID) -> int:
    with admin.connect() as connection:
        return connection.execute(
            text("SELECT count(*) FROM audit_events WHERE organisation_id = :org"),
            {"org": organisation_id},
        ).scalar_one()


def test_inventory_store_rbac_lifecycle_and_tenant_isolation(engines) -> None:
    app_engine, admin = engines
    store = InventoryStore(sessionmaker(bind=app_engine, expire_on_commit=False))

    owner = uuid.uuid4()
    member = uuid.uuid4()
    viewer = uuid.uuid4()
    org_a = seed_organisation(
        admin, {"owner": owner, "member": member, "viewer": viewer}
    )
    outsider = uuid.uuid4()
    org_b = seed_organisation(admin, {"owner": outsider})

    site = store.create_site(
        account_id=owner,
        organisation_id=org_a,
        name="Head Office",
        address="Synthetic address",
    )
    assert site.organisation_id == org_a
    assert site.status == "active"

    with pytest.raises(TenantAuthorizationError):
        store.create_site(
            account_id=member,
            organisation_id=org_a,
            name="Member Site",
            address=None,
        )

    asset = store.create_asset(
        account_id=member,
        organisation_id=org_a,
        name="Core Switch",
        asset_type="network",
        status="active",
        site_id=site.id,
        hostname="core-switch.invalid",
        serial_number=None,
    )
    assert asset.site_id == site.id

    with pytest.raises(TenantAuthorizationError):
        store.create_asset(
            account_id=viewer,
            organisation_id=org_a,
            name="Viewer Asset",
            asset_type="server",
            status="active",
            site_id=None,
            hostname=None,
            serial_number=None,
        )

    with pytest.raises(TenantAuthorizationError):
        store.archive_asset(
            account_id=member, organisation_id=org_a, asset_id=asset.id
        )

    with pytest.raises(InventoryConflict) as conflict:
        store.archive_site(
            account_id=owner, organisation_id=org_a, site_id=site.id
        )
    assert conflict.value.code == "site_has_active_assets"

    # A foreign tenant owner cannot read or mutate another tenant's records.
    with pytest.raises(InventoryNotFound):
        store.get_asset(
            account_id=outsider, organisation_id=org_b, asset_id=asset.id
        )
    with pytest.raises(TenantAuthorizationError):
        store.get_asset(
            account_id=owner, organisation_id=org_b, asset_id=asset.id
        )

    archived_asset = store.archive_asset(
        account_id=owner, organisation_id=org_a, asset_id=asset.id
    )
    assert archived_asset.status == "archived"
    archived_site = store.archive_site(
        account_id=owner, organisation_id=org_a, site_id=site.id
    )
    assert archived_site.status == "archived"

    with pytest.raises(InventoryConflict) as conflict:
        store.update_site(
            account_id=owner,
            organisation_id=org_a,
            site_id=site.id,
            name="Reopened without restore",
        )
    assert conflict.value.code == "record_archived"

    restored = store.restore_site(
        account_id=owner, organisation_id=org_a, site_id=site.id
    )
    assert restored.status == "active"

    # Every mutation above that succeeded wrote exactly one tenant audit row:
    # site created, asset created, asset archived, site archived, site restored.
    assert audit_count(admin, org_a) == 5
    assert audit_count(admin, org_b) == 0


def test_inventory_store_rejects_archived_site_assignment(engines) -> None:
    app_engine, admin = engines
    store = InventoryStore(sessionmaker(bind=app_engine, expire_on_commit=False))
    owner = uuid.uuid4()
    organisation_id = seed_organisation(admin, {"owner": owner})

    site = store.create_site(
        account_id=owner,
        organisation_id=organisation_id,
        name="Archived Site",
        address=None,
    )
    store.archive_site(
        account_id=owner, organisation_id=organisation_id, site_id=site.id
    )

    from opspilot_api.inventory_store import InventoryValidationError

    with pytest.raises(InventoryValidationError) as error:
        store.create_asset(
            account_id=owner,
            organisation_id=organisation_id,
            name="New Asset",
            asset_type="server",
            status="active",
            site_id=site.id,
            hostname=None,
            serial_number=None,
        )
    assert error.value.code == "invalid_site"


def test_restore_asset_requires_an_active_site(engines) -> None:
    """An asset may not be re-activated underneath an archived site.

    ``archive_site`` only succeeds once every asset at the site is archived. The
    restore path must enforce the same invariant, otherwise an archived site can
    silently regain an active asset.
    """
    app_engine, admin = engines
    store = InventoryStore(sessionmaker(bind=app_engine, expire_on_commit=False))
    owner = uuid.uuid4()
    organisation_id = seed_organisation(admin, {"owner": owner})

    site = store.create_site(
        account_id=owner,
        organisation_id=organisation_id,
        name="Restore Guard Site",
        address=None,
    )
    asset = store.create_asset(
        account_id=owner,
        organisation_id=organisation_id,
        name="Restore Guard Asset",
        asset_type="server",
        status="active",
        site_id=site.id,
        hostname=None,
        serial_number=None,
    )
    store.archive_asset(
        account_id=owner, organisation_id=organisation_id, asset_id=asset.id
    )
    store.archive_site(
        account_id=owner, organisation_id=organisation_id, site_id=site.id
    )
    audits_before = audit_count(admin, organisation_id)

    with pytest.raises(InventoryConflict) as conflict:
        store.restore_asset(
            account_id=owner, organisation_id=organisation_id, asset_id=asset.id
        )
    assert conflict.value.code == "site_archived"
    assert audit_count(admin, organisation_id) == audits_before
    assert (
        store.get_asset(
            account_id=owner, organisation_id=organisation_id, asset_id=asset.id
        ).status
        == "archived"
    )

    store.restore_site(
        account_id=owner, organisation_id=organisation_id, site_id=site.id
    )
    restored = store.restore_asset(
        account_id=owner, organisation_id=organisation_id, asset_id=asset.id
    )
    assert restored.status == "active"
    assert restored.archived_at is None


def _pausing_session_factory(
    engine, predicate: Callable[[str], bool]
) -> tuple[sessionmaker, Event, Event]:
    """Return a session factory that pauses after a matching statement.

    The listener fires after PostgreSQL has executed the statement, so the row
    lock is already held when ``acquired`` is set. The competing test thread then
    blocks inside ``release.wait`` until the main thread has finished probing the
    database. No timing assumptions are involved.
    """

    acquired = Event()
    release = Event()

    @event.listens_for(engine, "after_cursor_execute")
    def _pause_after_locking_statement(
        _conn, _cursor, statement: str, _parameters, _context, _executemany
    ) -> None:
        if predicate(statement.lower()):
            acquired.set()
            release.wait(timeout=30)

    return sessionmaker(bind=engine, expire_on_commit=False, autoflush=False), acquired, release


def _run_in_thread(target: Callable[[], None], errors: list[BaseException]) -> Thread:
    def _wrapped() -> None:
        try:
            target()
        except BaseException as exc:  # noqa: BLE001 - re-raised after join
            errors.append(exc)

    thread = Thread(target=_wrapped, daemon=True)
    thread.start()
    return thread


def _assert_lock_timeout(connection, statement: str, parameters: dict) -> None:
    connection.execute(text("SET LOCAL lock_timeout = '750ms'"))
    with pytest.raises(OperationalError) as excinfo:
        connection.execute(text(statement), parameters)
    connection.rollback()
    assert getattr(excinfo.value.orig, "sqlstate", None) == "55P03"


def test_asset_write_serialises_against_site_archive(engines) -> None:
    """An in-flight asset write must hold the site lock an archive needs.

    This is the deterministic form of finding R-02. The asset write is paused
    *after* it has taken its site lock. A competing archive transaction must then
    wait for that lock rather than archiving the site underneath the write.
    Removing the ``FOR SHARE`` lock makes the pause never happen, so the test
    fails instead of silently passing.
    """

    app_engine, admin = engines
    owner = uuid.uuid4()
    organisation_id = seed_organisation(admin, {"owner": owner})
    store = InventoryStore(sessionmaker(bind=app_engine, expire_on_commit=False))
    site = store.create_site(
        account_id=owner,
        organisation_id=organisation_id,
        name="Concurrency Site",
        address=None,
    )

    writer_engine = create_engine(DATABASE_URL, pool_pre_ping=True)
    writer_factory, acquired, release = _pausing_session_factory(
        writer_engine,
        lambda sql: "from sites" in sql and "for share" in sql,
    )
    writer_store = InventoryStore(writer_factory)
    errors: list[BaseException] = []

    def _write_asset() -> None:
        writer_store.create_asset(
            account_id=owner,
            organisation_id=organisation_id,
            name="Concurrent Asset",
            asset_type="server",
            status="active",
            site_id=site.id,
            hostname=None,
            serial_number=None,
        )

    thread = _run_in_thread(_write_asset, errors)
    probe_engine = create_engine(DATABASE_URL, pool_pre_ping=True)
    try:
        assert acquired.wait(timeout=30), (
            "the asset write did not take a share lock on the site row; a "
            "concurrent archive could interleave with it"
        )

        with probe_engine.connect() as connection:
            connection.execute(
                text("SELECT set_config('app.tenant_id', :tenant, true)"),
                {"tenant": str(organisation_id)},
            )
            _assert_lock_timeout(
                connection,
                "SELECT status FROM sites "
                " WHERE organisation_id = :org AND id = :site_id "
                " FOR UPDATE",
                {"org": str(organisation_id), "site_id": str(site.id)},
            )
    finally:
        release.set()
        thread.join(timeout=30)
        probe_engine.dispose()
        writer_engine.dispose()

    assert not thread.is_alive()
    assert errors == []

    with pytest.raises(InventoryConflict) as conflict:
        store.archive_site(
            account_id=owner, organisation_id=organisation_id, site_id=site.id
        )
    assert conflict.value.code == "site_has_active_assets"

    assert (
        store.get_site(
            account_id=owner, organisation_id=organisation_id, site_id=site.id
        ).status
        == "active"
    )
    page = store.list_assets(account_id=owner, organisation_id=organisation_id)
    assert [asset.status for asset in page.items] == ["active"]
    assert page.total == 1
    # site created + asset created; the refused archive wrote no audit row.
    assert audit_count(admin, organisation_id) == 2


def test_asset_search_is_tenant_scoped_case_insensitive_and_literal(engines) -> None:
    app_engine, admin = engines
    store = InventoryStore(sessionmaker(bind=app_engine, expire_on_commit=False))
    owner = uuid.uuid4()
    outsider = uuid.uuid4()
    org_a = seed_organisation(admin, {"owner": owner})
    org_b = seed_organisation(admin, {"owner": outsider})

    store.create_asset(
        account_id=owner,
        organisation_id=org_a,
        name="Core Switch",
        asset_type="network",
        status="active",
        site_id=None,
        hostname="core-sw-01",
        serial_number="SN-100%_X",
    )
    store.create_asset(
        account_id=owner,
        organisation_id=org_a,
        name="Fileserver",
        asset_type="server",
        status="active",
        site_id=None,
        hostname="file-01",
        serial_number="SN-200",
    )
    # Same searchable text in another tenant must never leak into org A.
    other = store.create_asset(
        account_id=outsider,
        organisation_id=org_b,
        name="Core Switch Clone",
        asset_type="network",
        status="active",
        site_id=None,
        hostname="core-sw-99",
        serial_number="SN-100%_X",
    )

    by_hostname = store.list_assets(
        account_id=owner, organisation_id=org_a, search="CORE-SW"
    )
    assert by_hostname.total == 1
    assert by_hostname.items[0].hostname == "core-sw-01"

    by_serial_literal = store.list_assets(
        account_id=owner, organisation_id=org_a, search="100%_x"
    )
    assert by_serial_literal.total == 1

    # "%" alone must match literally, not act as a wildcard: only the asset
    # whose serial contains a literal percent sign qualifies.
    wildcard = store.list_assets(
        account_id=owner, organisation_id=org_a, search="%"
    )
    assert wildcard.total == 1

    by_id = store.list_assets(
        account_id=owner, organisation_id=org_a, search=str(other.id)
    )
    assert by_id.total == 0

    sites = store.list_sites(account_id=owner, organisation_id=org_a)
    assert sites.total == 0 and sites.items == []


def test_site_archive_serialises_against_asset_assignment(engines) -> None:
    """An in-flight site archive must make a competing asset write wait.

    The archive transaction is paused while it holds the site row exclusively.
    An asset assignment that would attach an active asset to that site must not
    proceed; it either waits for the archive or is rejected once the site is
    archived. The final state never contains an active asset under an archived
    site.
    """

    app_engine, admin = engines
    owner = uuid.uuid4()
    organisation_id = seed_organisation(admin, {"owner": owner})
    store = InventoryStore(sessionmaker(bind=app_engine, expire_on_commit=False))
    site = store.create_site(
        account_id=owner,
        organisation_id=organisation_id,
        name="Archive Race Site",
        address=None,
    )

    archiver_engine = create_engine(DATABASE_URL, pool_pre_ping=True)
    archiver_factory, acquired, release = _pausing_session_factory(
        archiver_engine,
        lambda sql: "from sites" in sql and "for update" in sql,
    )
    archiver = InventoryStore(archiver_factory)
    errors: list[BaseException] = []

    thread = _run_in_thread(
        lambda: archiver.archive_site(
            account_id=owner, organisation_id=organisation_id, site_id=site.id
        ),
        errors,
    )
    blocked_engine = create_engine(
        DATABASE_URL,
        pool_pre_ping=True,
        connect_args={"options": "-c lock_timeout=750"},
    )
    blocked_store = InventoryStore(
        sessionmaker(bind=blocked_engine, expire_on_commit=False)
    )
    try:
        assert acquired.wait(timeout=30), (
            "the archive did not take an exclusive lock on the site row"
        )

        with pytest.raises(OperationalError) as excinfo:
            blocked_store.create_asset(
                account_id=owner,
                organisation_id=organisation_id,
                name="Blocked Asset",
                asset_type="server",
                status="active",
                site_id=site.id,
                hostname=None,
                serial_number=None,
            )
        assert getattr(excinfo.value.orig, "sqlstate", None) == "55P03"
    finally:
        release.set()
        thread.join(timeout=30)
        archiver_engine.dispose()

    try:
        assert not thread.is_alive()
        assert errors == []

        with pytest.raises(InventoryValidationError) as invalid:
            blocked_store.create_asset(
                account_id=owner,
                organisation_id=organisation_id,
                name="Rejected Asset",
                asset_type="server",
                status="active",
                site_id=site.id,
                hostname=None,
                serial_number=None,
            )
        assert invalid.value.code == "invalid_site"
    finally:
        blocked_engine.dispose()

    assert (
        store.get_site(
            account_id=owner, organisation_id=organisation_id, site_id=site.id
        ).status
        == "archived"
    )
    assert (
        store.list_assets(account_id=owner, organisation_id=organisation_id).items
        == []
    )
    # site created + site archived; neither asset attempt wrote an audit row.
    assert audit_count(admin, organisation_id) == 2
