"""Unit tests for permission checks and trusted tenant-context establishment."""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from opspilot_api.authz import (
    TenantAuthorizationError,
    authorize_organisation,
    permissions_for_role,
)
from opspilot_api.main import create_app


class FakeResult:
    def __init__(self, row):
        self._row = row

    def mappings(self):
        return self

    def first(self):
        return self._row


class RecordingSession:
    def __init__(self, row):
        self._row = row
        self.calls: list[tuple[str, dict | None]] = []

    def execute(self, statement, parameters=None):
        self.calls.append((str(statement), parameters))
        return FakeResult(self._row)


def membership_row(**overrides) -> dict:
    values = {
        "membership_id": uuid4(),
        "role": "member",
        "membership_status": "active",
        "organisation_id": uuid4(),
        "organisation_status": "active",
    }
    values.update(overrides)
    return values


def test_authorized_operation_sets_user_then_tenant_context() -> None:
    account_id = uuid4()
    row = membership_row()
    session = RecordingSession(row)

    context = authorize_organisation(
        session,
        account_id=account_id,
        organisation_id=row["organisation_id"],
        permission="organisation.read",
    )

    assert context.account_id == account_id
    assert context.organisation_id == row["organisation_id"]
    assert context.role == "member"

    statements = [statement for statement, _ in session.calls]
    assert "app.user_id" in statements[0]
    assert "app.tenant_id" in statements[-1]
    assert session.calls[0][1] == {"account_id": str(account_id)}
    assert session.calls[-1][1] == {"tenant_id": str(row["organisation_id"])}


@pytest.mark.parametrize(
    "overrides",
    [
        {"membership_status": "invited"},
        {"membership_status": "suspended"},
        {"organisation_status": "suspended"},
        {"role": "viewer"},
        {"role": "unknown"},
    ],
)
def test_failed_checks_never_establish_tenant_context(overrides: dict) -> None:
    session = RecordingSession(membership_row(**overrides))

    with pytest.raises(TenantAuthorizationError):
        authorize_organisation(
            session,
            account_id=uuid4(),
            organisation_id=uuid4(),
            permission="members.manage",
        )

    assert all("app.tenant_id" not in statement for statement, _ in session.calls)


def test_missing_membership_never_establishes_tenant_context() -> None:
    session = RecordingSession(None)

    with pytest.raises(TenantAuthorizationError):
        authorize_organisation(
            session,
            account_id=uuid4(),
            organisation_id=uuid4(),
            permission="organisation.read",
        )

    assert all("app.tenant_id" not in statement for statement, _ in session.calls)


def test_owner_has_privileged_permissions_and_viewer_does_not() -> None:
    assert "members.manage" in permissions_for_role("owner")
    assert "members.manage" in permissions_for_role("admin")
    assert "members.manage" not in permissions_for_role("member")
    assert "members.manage" not in permissions_for_role("viewer")
    assert permissions_for_role("unknown") == frozenset()


def test_inventory_permission_matrix_matches_md_approval() -> None:
    assert permissions_for_role("owner") >= {
        "inventory.read",
        "inventory.write",
        "inventory.manage",
    }
    assert permissions_for_role("admin") >= {
        "inventory.read",
        "inventory.write",
        "inventory.manage",
    }
    assert "inventory.read" in permissions_for_role("member")
    assert "inventory.write" in permissions_for_role("member")
    assert "inventory.manage" not in permissions_for_role("member")
    assert permissions_for_role("viewer") == frozenset(
        {
            "organisation.read",
            "operations.read",
            "inventory.read",
            "services.read",
            "incidents.read",
            "notifications.read",
            "notifications.write",
            "reports.read",
            "integrations.read",
            "automations.read",
        }
    )
    assert "inventory.read" not in permissions_for_role("unknown")


def test_mvp2c_permission_matrix() -> None:
    # MVP 2C: notifications for every role (incl. viewer, own-only data),
    # reports.read for every role, reports.export for member+ only.
    assert "notifications.read" in permissions_for_role("viewer")
    assert "notifications.write" in permissions_for_role("viewer")
    assert "reports.read" in permissions_for_role("viewer")
    assert "reports.export" not in permissions_for_role("viewer")
    assert "reports.export" in permissions_for_role("member")
    assert "reports.export" in permissions_for_role("admin")
    assert "reports.export" in permissions_for_role("owner")
    assert "notifications.read" not in permissions_for_role("unknown")
    assert "reports.read" not in permissions_for_role("unknown")


def test_incidents_permission_matrix() -> None:
    # MVP 2B Incident Management: read for every role (incl. viewer), write
    # (create/ack/assign/note/resolve/reopen) for member+, manage
    # (severity change, closure) for owner/admin only.
    assert "incidents.read" in permissions_for_role("viewer")
    assert "incidents.write" not in permissions_for_role("viewer")
    assert "incidents.manage" not in permissions_for_role("viewer")
    assert "incidents.write" in permissions_for_role("member")
    assert "incidents.manage" not in permissions_for_role("member")
    assert "incidents.manage" in permissions_for_role("admin")
    assert "incidents.manage" in permissions_for_role("owner")
    assert "incidents.read" not in permissions_for_role("unknown")


def test_services_permission_matrix() -> None:
    # MVP 2A Service Registry: read for every role (incl. viewer), write for
    # member+, manage (archive/restore, token revoke) for owner/admin only.
    assert "services.read" in permissions_for_role("viewer")
    assert "services.write" not in permissions_for_role("viewer")
    assert "services.write" in permissions_for_role("member")
    assert "services.manage" not in permissions_for_role("member")
    assert "services.manage" in permissions_for_role("admin")
    assert "services.manage" in permissions_for_role("owner")
    assert "services.read" not in permissions_for_role("unknown")


def test_mvp2d_permission_matrix() -> None:
    # MVP 2D: integrations/automations readable by all roles; writes for
    # member+ only (viewer read-only), unknown roles deny all.
    for role in ("owner", "admin", "member", "viewer"):
        assert "integrations.read" in permissions_for_role(role)
        assert "automations.read" in permissions_for_role(role)
    for role in ("owner", "admin", "member"):
        assert "integrations.write" in permissions_for_role(role)
        assert "automations.write" in permissions_for_role(role)
    assert "integrations.write" not in permissions_for_role("viewer")
    assert "automations.write" not in permissions_for_role("viewer")
    assert "integrations.read" not in permissions_for_role("unknown")
    assert "automations.write" not in permissions_for_role("unknown")


def test_tenant_authorization_errors_map_to_forbidden() -> None:
    app = create_app()

    @app.get("/_test/tenant-forbidden")
    def _forbidden():
        raise TenantAuthorizationError("membership_missing")

    response = TestClient(app).get("/_test/tenant-forbidden")

    assert response.status_code == 403
    assert response.json() == {"detail": "Forbidden"}
    # SEC-OC-02: the 403 must carry the same no-store header as every
    # sibling authenticated-boundary error handler in main.py.
    assert response.headers["cache-control"] == "no-store"
