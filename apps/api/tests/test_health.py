"""Health endpoint contract tests."""

from fastapi.testclient import TestClient
from opspilot_api.config import Settings
from opspilot_api.db import check_database_connection, set_tenant_context
from opspilot_api.main import app


def test_liveness_does_not_require_database() -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readiness_reports_database_available(monkeypatch) -> None:
    monkeypatch.setattr("opspilot_api.health.check_database_connection", lambda: True)

    with TestClient(app) as client:
        response = client.get("/api/v1/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "available"}


def test_readiness_reports_database_unavailable(monkeypatch) -> None:
    monkeypatch.setattr("opspilot_api.health.check_database_connection", lambda: False)

    with TestClient(app) as client:
        response = client.get("/api/v1/health/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "not_ready", "database": "unavailable"}


def test_database_probe_handles_connection_error(monkeypatch) -> None:
    from sqlalchemy.exc import OperationalError

    class BrokenEngine:
        def connect(self):
            raise OperationalError("connect", {}, RuntimeError("unavailable"))

    monkeypatch.setattr("opspilot_api.db.get_engine", lambda: BrokenEngine())

    assert check_database_connection() is False


def test_readiness_reports_unexpected_probe_errors_as_unavailable(monkeypatch) -> None:
    def broken_probe() -> bool:
        raise RuntimeError("unexpected probe failure")

    monkeypatch.setattr("opspilot_api.health.check_database_connection", broken_probe)
    with TestClient(app) as client:
        response = client.get("/api/v1/health/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "not_ready", "database": "unavailable"}


def test_api_docs_disabled_outside_development(monkeypatch) -> None:
    """BE15-01: interactive docs/OpenAPI must not be exposed outside development."""
    from opspilot_api.main import create_app

    monkeypatch.setattr(
        "opspilot_api.main.get_settings",
        lambda: Settings(
            app_env="test",
            public_web_origin="https://example.invalid",
            tenant_isolation_mode="per_tenant_database",
            control_database_url="postgresql+psycopg://control:test@db/opspilot",
            _env_file=None,
        ),
    )
    with TestClient(create_app()) as client:
        assert client.get("/openapi.json").status_code == 404
        assert client.get("/docs").status_code == 404
        assert client.get("/redoc").status_code == 404
        # Health routes are unaffected by the docs restriction.
        assert client.get("/api/v1/health/live").status_code == 200


def test_api_docs_enabled_in_development(monkeypatch) -> None:
    from opspilot_api.main import create_app

    monkeypatch.setattr(
        "opspilot_api.main.get_settings",
        lambda: Settings(app_env="development", _env_file=None),
    )
    with TestClient(create_app()) as client:
        assert client.get("/openapi.json").status_code == 200


def test_settings_validate_api_prefix_and_log_level() -> None:
    settings = Settings(api_v1_prefix="/v2", log_level="warning")
    assert settings.api_v1_prefix == "/v2"
    assert settings.log_level == "WARNING"


def test_settings_reject_invalid_api_prefix() -> None:
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        Settings(api_v1_prefix="api/v1")


def test_tenant_context_uses_transaction_local_bound_value() -> None:
    from uuid import UUID

    class RecordingSession:
        statement = None
        parameters = None

        def execute(self, statement, parameters):
            self.statement = statement
            self.parameters = parameters

    session = RecordingSession()
    tenant_id = UUID("f5f78f0b-8237-4f60-8ca6-d531bed076e9")
    set_tenant_context(session, tenant_id)  # type: ignore[arg-type]

    assert str(session.statement) == "SELECT set_config('app.tenant_id', :tenant_id, true)"
    assert session.parameters == {"tenant_id": str(tenant_id)}
