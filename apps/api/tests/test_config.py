"""Production configuration and secret-hygiene contract tests."""

import pytest
from opspilot_api.config import Settings
from pydantic import ValidationError

PRODUCTION = {
    "app_env": "production",
    "public_web_origin": "https://app.example.test",
    # SEC-001: production must use per-tenant databases (fail closed).
    "tenant_isolation_mode": "per_tenant_database",
    "control_database_url": "postgresql+psycopg://control:test@db/opspilot",
    "_env_file": None,
}

VALID_OIDC = {
    "oidc_issuer": "https://idp.example.test",
    "oidc_client_id": "opspilot",
    "oidc_client_secret": "client-secret-value-at-least-32-bytes",
    "oidc_callback_url": "https://app.example.test/api/v1/auth/oidc/callback",
    "auth_database_url": "postgresql+psycopg://auth:test@db/opspilot",
    "oidc_state_secret": "s" * 32,
    "session_csrf_secret": "c" * 32,
}


def settings(**overrides) -> Settings:
    return Settings(**{**PRODUCTION, **overrides})


def test_environment_is_normalised() -> None:
    assert settings(app_env="  Production ").app_env == "production"

def test_production_shared_mode_rejected_sec001() -> None:
    with pytest.raises(ValidationError):
        settings(tenant_isolation_mode="shared")

def test_per_tenant_requires_control_url() -> None:
    with pytest.raises(ValidationError):
        Settings(app_env="development", tenant_isolation_mode="per_tenant_database", control_database_url=None, _env_file=None)  # noqa: E501
    ok = Settings(app_env="development", tenant_isolation_mode="per_tenant_database", control_database_url="postgresql+psycopg://c:x@db/opspilot", _env_file=None)  # noqa: E501
    assert ok.tenant_isolation_mode == "per_tenant_database"

def test_invalid_tenant_mode_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(app_env="development", tenant_isolation_mode="bogus", _env_file=None)


def test_unknown_environment_is_rejected() -> None:
    with pytest.raises(ValidationError):
        settings(app_env="prod")


def test_debug_is_rejected_outside_development() -> None:
    with pytest.raises(ValidationError):
        settings(app_debug=True)


def test_placeholder_secrets_are_rejected_outside_development() -> None:
    for field in ("oidc_client_secret", "oidc_state_secret", "session_csrf_secret"):
        with pytest.raises(ValidationError):
            settings(**{field: "replace-with-at-least-32-random-bytes-local-only"})


def test_shared_state_and_csrf_secrets_are_rejected_outside_development() -> None:
    shared = "a" * 32
    with pytest.raises(ValidationError):
        settings(oidc_state_secret=shared, session_csrf_secret=shared)


def test_loopback_origins_are_rejected_outside_development() -> None:
    with pytest.raises(ValidationError):
        settings(public_web_origin="https://localhost:8443")

    with pytest.raises(ValidationError):
        settings(
            oidc_issuer="https://127.0.0.1",
            oidc_client_id="client",
            oidc_client_secret="b" * 32,
            oidc_callback_url="https://app.example.test/api/v1/auth/oidc/callback",
            auth_database_url="postgresql+psycopg://auth:test@db/opspilot",
            oidc_state_secret="c" * 32,
            session_csrf_secret="d" * 32,
        )


@pytest.mark.parametrize(
    "origin",
    [
        # SEC-OC-05: equivalent loopback spellings must not bypass the
        # outside-development loopback rejection.
        "https://localhost.:8443",
        "https://127.1",
        "https://2130706433",
        "https://[0:0:0:0:0:0:0:1]",
    ],
)
def test_loopback_spelling_variants_are_rejected_outside_development(origin: str) -> None:
    with pytest.raises(ValidationError):
        settings(public_web_origin=origin)


def test_placeholder_secrets_remain_allowed_in_development() -> None:
    value = "replace-with-at-least-32-random-bytes-local-only"
    configured = Settings(
        app_env="development",
        oidc_state_secret=value,
        session_csrf_secret=value,
        _env_file=None,
    )
    assert configured.oidc_state_secret == value


def oidc_settings(**overrides) -> Settings:
    return settings(**{**VALID_OIDC, **overrides})


def test_production_defaults_are_fail_closed() -> None:
    configured = oidc_settings()
    assert configured.oidc_enabled is True
    assert configured.session_cookie_secure is True
    assert configured.session_cookie_samesite == "lax"
    assert configured.resolved_session_cookie_name == "__Host-opspilot_session"
    assert (
        configured.resolved_oidc_binding_cookie_name
        == "__Secure-opspilot_oidc_binding"
    )


def test_development_defaults_are_local_and_explicit() -> None:
    configured = Settings(app_env="development", _env_file=None)
    assert configured.app_debug is False
    assert configured.public_web_origin == "http://localhost:3000"
    assert configured.resolved_session_cookie_name == "opspilot_session"
    assert configured.resolved_oidc_binding_cookie_name == "opspilot_oidc_binding"
    assert configured.session_cookie_secure is True
    assert configured.oidc_enabled is False


@pytest.mark.parametrize(
    "origin",
    [
        "http://app.example.test",
        "https://localhost:8443",
        "https://127.0.0.1",
        "https://app.example.test/path",
        "https://app.example.test?query=1",
        "https://app.example.test#fragment",
    ],
)
def test_public_origin_must_be_https_absolute_and_origin_only(origin: str) -> None:
    with pytest.raises(ValidationError):
        settings(public_web_origin=origin)


@pytest.mark.parametrize(
    "field,value",
    [
        ("oidc_issuer", "http://idp.example.test"),
        ("oidc_issuer", "https://127.0.0.1"),
        ("oidc_issuer", "https://idp.example.test/"),
        ("oidc_callback_url", "http://app.example.test/api/v1/auth/oidc/callback"),
        (
            "oidc_callback_url",
            "https://app.example.test/api/v1/auth/oidc/callback?next=https://evil.test",
        ),
        ("oidc_discovery_url", "http://idp.example.test/.well-known/openid-configuration"),
    ],
)
def test_oidc_urls_fail_closed_outside_development(field: str, value: str) -> None:
    with pytest.raises(ValidationError):
        oidc_settings(**{field: value})


def test_oidc_configuration_must_be_complete() -> None:
    with pytest.raises(ValidationError):
        oidc_settings(oidc_client_secret=None)
    with pytest.raises(ValidationError):
        oidc_settings(auth_database_url=None)
    with pytest.raises(ValidationError):
        oidc_settings(oidc_state_secret=None)


@pytest.mark.parametrize(
    "field", ["oidc_state_secret", "session_csrf_secret"]
)
def test_secrets_must_be_at_least_32_bytes(field: str) -> None:
    with pytest.raises(ValidationError):
        oidc_settings(**{field: "x" * 31})


@pytest.mark.parametrize(
    "overrides",
    [
        {"session_cookie_secure": False},
        {"session_cookie_name": "opspilot_session"},
        {"session_cookie_name": "__Host-invalid name"},
        {"session_cookie_samesite": "none", "session_cookie_secure": False},
        {"trusted_origins": "https://app.example.test/path"},
        {"trusted_origins": "http://app.example.test"},
        {"oidc_scopes": "profile email"},
        {"oidc_post_login_path": "//evil.example.test"},
        {"oidc_post_login_path": "https://evil.example.test"},
        {"oidc_post_login_path": "/safe\\evil"},
    ],
)
def test_unsafe_production_overrides_are_rejected(overrides: dict) -> None:
    with pytest.raises(ValidationError):
        oidc_settings(**overrides)


def test_development_allows_loopback_http_and_unprefixed_cookies() -> None:
    configured = Settings(
        app_env="development",
        public_web_origin="http://127.0.0.1:3000",
        session_cookie_secure=False,
        session_cookie_name="opspilot_session",
        oidc_issuer="http://localhost:9000",
        oidc_client_id="opspilot",
        oidc_client_secret="replace-with-local-only-value",
        oidc_callback_url="http://localhost:3000/api/v1/auth/oidc/callback",
        auth_database_url="postgresql+psycopg://auth:test@localhost/opspilot",
        oidc_state_secret="replace-with-local-only-state-secret",
        session_csrf_secret="replace-with-local-only-csrf-secret",
        _env_file=None,
    )
    assert configured.oidc_enabled is True
    assert configured.resolved_session_cookie_name == "opspilot_session"
    assert configured.resolved_oidc_binding_cookie_name == "opspilot_oidc_binding"
