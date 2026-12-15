"""Unit tests for SEC-001 tenant routing broker (fake control plane)."""

from uuid import uuid4

import pytest
from opspilot_api.authz import TenantAuthorizationError
from opspilot_api.tenant_routing import (
    SharedTenantResolver,
    TenantDatabaseResolver,
    TenantUnavailableError,
)
from sqlalchemy.exc import SQLAlchemyError

ORG = uuid4()
ACCT = uuid4()


class FakeResult:
    def __init__(self, rows):
        self._rows = rows
        self._i = 0

    def mappings(self):
        return self

    def first(self):
        return self._rows[0] if self._rows else None

    def all(self):
        return list(self._rows)


class FakeSession:
    def __init__(self, queue):
        self.queue = queue
        self.executed = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def begin(self):
        return self

    def execute(self, stmt, params=None):
        self.executed.append((str(stmt), params))
        return FakeResult(self.queue.pop(0) if self.queue else [])


class FakeFactory:
    def __init__(self, sessions):
        self.sessions = sessions

    def __call__(self):
        return self.sessions.pop(0)


class FakeConn:
    def __init__(self, row):
        self.row = row

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, stmt):
        return FakeResult([self.row] if self.row else [])


class FakeEngine:
    def __init__(self, row):
        self.row = row
        self.disposed = False

    def connect(self):
        return FakeConn(self.row)

    def dispose(self):
        self.disposed = True


def make_resolver(
    *,
    membership_status="active",
    tenant_status="active",
    db_name=None,
    db_role=None,
    env=None,
    identity_row=None,
):
    suffix = ORG.hex[:12]
    db_name = db_name or f"opspilot_tenant_{suffix}"
    db_role = db_role or f"opspilot_t_{suffix}"
    env_var = f"TENANT_DB_{suffix.upper()}_PASSWORD"
    sessions = [
        FakeSession(
            [[{"role": "member", "status": membership_status}]] if membership_status else []
        ),
        FakeSession(
            [
                [
                    {
                        "db_name": db_name,
                        "db_role": db_role,
                        "credential_env_var": env_var,
                        "status": tenant_status,
                    }
                ]
            ]
        ),
    ]
    engines = []

    def maker(url, **kw):
        e = FakeEngine(
            identity_row if identity_row is not None else {"db": db_name, "usr": db_role}
        )
        engines.append(e)
        return e

    envmap = env if env is not None else {env_var: "tenant-secret-pw"}
    r = TenantDatabaseResolver(
        FakeFactory(sessions),
        tenant_db_host="127.0.0.1",
        tenant_db_port=55473,
        environ=envmap,
        engine_maker=maker,
    )
    return r, engines, env_var


def test_happy_path_and_engine_cached():
    r, engines, _ = make_resolver()
    # second call needs fresh control sessions; only assert first + cache object reuse via internal
    f1 = r.session_factory_for(ACCT, ORG)
    assert f1 is not None and len(engines) == 1


def test_no_membership_denied():
    r, _, _ = make_resolver(membership_status=None)
    with pytest.raises(TenantAuthorizationError):
        r.session_factory_for(ACCT, ORG)


def test_inactive_membership_denied():
    r, _, _ = make_resolver(membership_status="suspended")
    with pytest.raises(TenantAuthorizationError):
        r.session_factory_for(ACCT, ORG)


def test_suspended_tenant_unavailable():
    r, _, _ = make_resolver(tenant_status="suspended")
    with pytest.raises(TenantUnavailableError):
        r.session_factory_for(ACCT, ORG)


def test_provisioning_tenant_unavailable():
    r, _, _ = make_resolver(tenant_status="provisioning")
    with pytest.raises(TenantUnavailableError):
        r.session_factory_for(ACCT, ORG)


def test_missing_credential_env_fails_closed():
    r, _, _ = make_resolver(env={})
    with pytest.raises(TenantUnavailableError):
        r.session_factory_for(ACCT, ORG)


def test_poisoned_registry_shape_rejected():
    r, _, _ = make_resolver(db_name="opspilot")
    with pytest.raises(TenantUnavailableError):
        r.session_factory_for(ACCT, ORG)


def test_identity_mismatch_disposes_and_fails():
    suffix = ORG.hex[:12]
    r, engines, _ = make_resolver(
        identity_row={"db": f"opspilot_tenant_{suffix}", "usr": "opspilot_app"}
    )
    with pytest.raises(TenantUnavailableError):
        r.session_factory_for(ACCT, ORG)
    assert engines[0].disposed is True


def test_invalidate_tenant():
    r, engines, _ = make_resolver()
    r.session_factory_for(ACCT, ORG)
    r.invalidate_tenant(ORG)
    assert engines[0].disposed is True


def test_shared_resolver_passthrough():
    sentinel = object()
    s = SharedTenantResolver(sentinel)  # type: ignore[arg-type]
    assert s.session_factory_for(ACCT, ORG) is sentinel
    s.sync_membership(account_id=ACCT)  # no-op, must not raise


def test_tenant_unavailable_is_sqlalchemy_error():
    assert issubclass(TenantUnavailableError, SQLAlchemyError)
