"""Request correlation and structured access-log contract tests."""

import logging
import re

import pytest
import structlog
from fastapi.testclient import TestClient
from opspilot_api.main import app
from opspilot_api.request_context import current_request_id, resolve_request_id

HEX_ID = re.compile(r"^[0-9a-f]{32}$")


@pytest.mark.parametrize(
    "value",
    ["req-123", "0123456789abcdef0123456789abcdef", "trace.id:span-1", "A" * 128],
)
def test_well_formed_request_ids_are_preserved(value: str) -> None:
    assert resolve_request_id(value) == value


@pytest.mark.parametrize(
    "value",
    [None, "", " ", "A" * 129, "line\nbreak", "semi;colon", "space value", "caf\u00e9"],
)
def test_malformed_request_ids_are_replaced(value: str | None) -> None:
    generated = resolve_request_id(value)
    assert HEX_ID.fullmatch(generated)
    assert generated != value


def test_request_id_is_echoed_on_every_response() -> None:
    with TestClient(app) as client:
        response = client.get(
            "/api/v1/health/live", headers={"X-Request-ID": "client-correlation-1"}
        )

    assert response.status_code == 200
    assert response.headers["x-request-id"] == "client-correlation-1"


def test_missing_or_malformed_request_id_is_generated() -> None:
    with TestClient(app) as client:
        missing = client.get("/api/v1/health/live")
        malformed = client.get(
            "/api/v1/health/live", headers={"X-Request-ID": "bad value\n"}
        )

    assert HEX_ID.fullmatch(missing.headers["x-request-id"])
    assert HEX_ID.fullmatch(malformed.headers["x-request-id"])
    assert malformed.headers["x-request-id"] != "bad value\n"


def test_request_id_is_present_on_not_found_responses() -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/does-not-exist")

    assert response.status_code == 404
    assert HEX_ID.fullmatch(response.headers["x-request-id"])


def test_uvicorn_access_log_is_disabled() -> None:
    """The OIDC callback carries a code and state in its query string."""

    with TestClient(app):
        pass

    assert logging.getLogger("uvicorn.access").disabled is True


def test_current_request_id_returns_bound_correlation_id() -> None:
    """BE15-03: audit writers must be able to read the middleware-bound ID."""
    structlog.contextvars.clear_contextvars()
    try:
        assert current_request_id() is None
        structlog.contextvars.bind_contextvars(request_id="client-correlation-1")
        assert current_request_id() == "client-correlation-1"
    finally:
        structlog.contextvars.clear_contextvars()
