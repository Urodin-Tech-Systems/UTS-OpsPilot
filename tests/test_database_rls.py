"""Runtime PostgreSQL RLS checks for a pre-migrated disposable database."""

import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError

RUN_INTEGRATION = os.getenv("RUN_DATABASE_INTEGRATION") == "1"
DATABASE_URL = os.getenv("DATABASE_URL")
pytestmark = pytest.mark.skipif(
    not RUN_INTEGRATION,
    reason="set RUN_DATABASE_INTEGRATION=1 to run PostgreSQL integration tests",
)


@pytest.fixture(scope="module")
def engine():
    if not DATABASE_URL:
        pytest.fail("DATABASE_URL must be set when database integration is enabled")
    result = create_engine(DATABASE_URL, pool_pre_ping=True)
    try:
        yield result
    finally:
        result.dispose()


@pytest.fixture
def db(engine) -> Connection:
    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            yield connection
        finally:
            if transaction.is_active:
                transaction.rollback()


def _tenant_context(db: Connection, tenant_id) -> None:
    db.execute(
        text("SELECT set_config('app.tenant_id', :tenant_id, true)"),
        {"tenant_id": str(tenant_id)},
    )


def _insert_tenant_rows(db: Connection, tenant_id, label: str) -> tuple[object, object]:
    member_id = uuid4()
    db.execute(
        text("INSERT INTO organisations (id, slug, name) VALUES (:id, :slug, :name)"),
        {"id": tenant_id, "slug": f"qa-{label}-{uuid4().hex}", "name": label},
    )
    db.execute(
        text("""INSERT INTO organisation_members
               (id, organisation_id, identity_subject, email, role)
               VALUES (:id, :tenant_id, :subject, :email, 'member')"""),
        {
            "id": member_id,
            "tenant_id": tenant_id,
            "subject": f"qa-subject-{uuid4().hex}",
            "email": f"qa-{uuid4().hex}@example.invalid",
        },
    )
    audit_id = uuid4()
    db.execute(
        text("""INSERT INTO audit_events
               (id, organisation_id, actor_member_id, action, entity_type)
               VALUES (:id, :tenant_id, :member_id, 'qa.synthetic', 'qa_test')"""),
        {"id": audit_id, "tenant_id": tenant_id, "member_id": member_id},
    )
    return member_id, audit_id


def _savepoint_denial(db: Connection, statement, parameters) -> None:
    savepoint = db.begin_nested()
    try:
        db.execute(statement, parameters)
    except DBAPIError as error:
        sqlstate = getattr(error.orig, "sqlstate", None)
        savepoint.rollback()
        assert sqlstate == "42501", f"expected PostgreSQL RLS denial, got SQLSTATE {sqlstate!r}"
    else:
        savepoint.rollback()
        pytest.fail("cross-tenant or context-free write unexpectedly succeeded")


def test_runtime_role_is_least_privileged_and_rls_is_forced(db: Connection) -> None:
    role = db.execute(
        text("""SELECT current_user, rolsuper, rolbypassrls, rolcreatedb,
                      rolcreaterole, rolinherit
               FROM pg_roles WHERE rolname = current_user""")
    ).one()
    assert role.current_user == "opspilot_app"
    assert role.rolsuper is False
    assert role.rolbypassrls is False
    assert role.rolcreatedb is False
    assert role.rolcreaterole is False
    assert role.rolinherit is False

    states = db.execute(
        text("""SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity
               FROM pg_class AS c JOIN pg_namespace AS n ON n.oid = c.relnamespace
               WHERE n.nspname = 'public'
                 AND c.relname IN (
                     'organisations', 'organisation_members', 'audit_events',
                     'sites', 'assets', 'organisation_onboarding'
                 )""")
    ).all()
    assert {row.relname: (row.relrowsecurity, row.relforcerowsecurity) for row in states} == {
        "organisations": (True, True),
        "organisation_members": (True, True),
        "audit_events": (True, True),
        "sites": (True, True),
        "assets": (True, True),
        "organisation_onboarding": (True, True),
    }
    assert not db.execute(
        text("SELECT has_table_privilege(current_user, 'sites', 'DELETE')")
    ).scalar_one()
    assert not db.execute(
        text("SELECT has_table_privilege(current_user, 'assets', 'DELETE')")
    ).scalar_one()
    assert not db.execute(
        text("SELECT has_table_privilege(current_user, 'organisation_onboarding', 'DELETE')")
    ).scalar_one()


def test_reads_are_scoped_to_each_synthetic_tenant(db: Connection) -> None:
    tenant_a, tenant_b = uuid4(), uuid4()
    for tenant_id, label in ((tenant_a, "a"), (tenant_b, "b")):
        _tenant_context(db, tenant_id)
        _insert_tenant_rows(db, tenant_id, label)

    for tenant_id in (tenant_a, tenant_b):
        _tenant_context(db, tenant_id)
        assert db.execute(text("SELECT id FROM organisations")).scalars().all() == [tenant_id]
        assert db.execute(
            text("SELECT organisation_id FROM organisation_members")
        ).scalars().all() == [tenant_id]
        assert db.execute(text("SELECT organisation_id FROM audit_events")).scalars().all() == [
            tenant_id
        ]


def test_cross_tenant_insert_and_update_are_denied(db: Connection) -> None:
    tenant_a, tenant_b = uuid4(), uuid4()
    _tenant_context(db, tenant_b)
    member_b, _ = _insert_tenant_rows(db, tenant_b, "write-target")

    _tenant_context(db, tenant_a)
    _savepoint_denial(
        db,
        text("INSERT INTO organisations (id, slug, name) VALUES (:id, :slug, 'forbidden')"),
        {"id": tenant_b, "slug": f"qa-cross-{uuid4().hex}"},
    )
    _savepoint_denial(
        db,
        text("""INSERT INTO organisation_members
               (organisation_id, identity_subject, email)
               VALUES (:tenant_id, :subject, :email)"""),
        {
            "tenant_id": tenant_b,
            "subject": f"qa-cross-{uuid4().hex}",
            "email": f"qa-cross-{uuid4().hex}@example.invalid",
        },
    )
    _savepoint_denial(
        db,
        text("""INSERT INTO audit_events
               (organisation_id, actor_member_id, action, entity_type)
               VALUES (:tenant_id, :member_id, 'qa.cross', 'qa_test')"""),
        {"tenant_id": tenant_b, "member_id": member_b},
    )
    _savepoint_denial(
        db,
        text("INSERT INTO organisation_onboarding (organisation_id) VALUES (:tenant_id)"),
        {"tenant_id": tenant_b},
    )
    assert db.execute(
        text(
            "UPDATE organisation_onboarding SET updated_at = now() "
            "WHERE organisation_id = :tenant_id"
        ),
        {"tenant_id": tenant_b},
    ).rowcount == 0

    changed = db.execute(
        text("UPDATE organisations SET name = 'changed' WHERE id = :id"), {"id": tenant_b}
    ).rowcount
    assert changed == 0
    changed = db.execute(
        text(
            "UPDATE organisation_members SET display_name = 'changed' WHERE organisation_id = :id"
        ),
        {"id": tenant_b},
    ).rowcount
    assert changed == 0


def test_missing_context_denies_reads_and_writes(db: Connection) -> None:
    tenant_id = uuid4()
    # Connection may be reused by the pool; clear any prior session-level residue explicitly.
    db.execute(text("SELECT set_config('app.tenant_id', '', false)"))
    assert db.execute(text("SELECT id FROM organisations")).all() == []
    assert db.execute(text("SELECT id FROM organisation_members")).all() == []
    assert db.execute(text("SELECT id FROM audit_events")).all() == []
    for statement, parameters in (
        (
            text("INSERT INTO organisations (id, slug, name) VALUES (:id, :slug, 'no context')"),
            {"id": tenant_id, "slug": f"qa-missing-{uuid4().hex}"},
        ),
        (
            text("""INSERT INTO organisation_members
                   (organisation_id, identity_subject, email)
                   VALUES (:tenant_id, :subject, :email)"""),
            {
                "tenant_id": tenant_id,
                "subject": f"qa-missing-{uuid4().hex}",
                "email": f"qa-missing-{uuid4().hex}@example.invalid",
            },
        ),
        (
            text("""INSERT INTO audit_events
                   (organisation_id, action, entity_type)
                   VALUES (:tenant_id, 'qa.no_context', 'qa_test')"""),
            {"tenant_id": tenant_id},
        ),
    ):
        _savepoint_denial(db, statement, parameters)


def test_inventory_rows_are_rls_scoped_and_archive_only(db: Connection) -> None:
    tenant_a, tenant_b = uuid4(), uuid4()
    _tenant_context(db, tenant_a)
    _insert_tenant_rows(db, tenant_a, "inventory-a")
    site_a, asset_a = uuid4(), uuid4()
    db.execute(
        text("INSERT INTO sites (id, organisation_id, name) VALUES (:id, :org, 'Site A')"),
        {"id": site_a, "org": tenant_a},
    )
    db.execute(
        text(
            "INSERT INTO assets "
            "  (id, organisation_id, site_id, name, asset_type) "
            "VALUES (:id, :org, :site, 'Asset A', 'server')"
        ),
        {"id": asset_a, "org": tenant_a, "site": site_a},
    )

    _tenant_context(db, tenant_b)
    _insert_tenant_rows(db, tenant_b, "inventory-b")
    assert db.execute(text("SELECT id FROM sites")).all() == []
    assert db.execute(text("SELECT id FROM assets")).all() == []
    assert (
        db.execute(
            text("UPDATE sites SET name = 'foreign' WHERE id = :id"), {"id": site_a}
        ).rowcount
        == 0
    )
    _savepoint_denial(
        db,
        text("INSERT INTO sites (organisation_id, name) VALUES (:org, 'Cross tenant')"),
        {"org": tenant_a},
    )

    _tenant_context(db, tenant_a)
    assert db.execute(text("SELECT id FROM sites")).all() == [(site_a,)]
    assert db.execute(text("SELECT id FROM assets")).all() == [(asset_a,)]


def test_transaction_local_context_is_cleared_after_commit(engine) -> None:
    tenant_id = uuid4()
    with engine.connect() as connection:
        with connection.begin():
            _tenant_context(connection, tenant_id)
            current = connection.execute(
                text("SELECT current_setting('app.tenant_id', true)")
            ).scalar_one()
            assert current == str(tenant_id)
        with connection.begin():
            value = connection.execute(
                text("SELECT current_setting('app.tenant_id', true)")
            ).scalar_one_or_none()
            assert value in (None, "")
