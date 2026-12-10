"""Production configuration and secret-hygiene contract tests."""

import pytest
from opspilot_api.config import Settings
from pydantic import ValidationError

PRODUCTION = {
    "app_env": "production",
    "public_web_origin": "https://app.example.test",
    "_env_file": None,
}


def settings(**overrides) -> Settings:
    return Settings(**{**PRODUCTION, **overrides})


def test_environment_is_normalised() -> None:
    assert settings(app_env="  Production ").app_env == "production"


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


def test_placeholder_secrets_remain_allowed_in_development() -> None:
    value = "replace-with-at-least-32-random-bytes-local-only"
    configured = Settings(
        app_env="development",
        oidc_state_secret=value,
        session_csrf_secret=value,
        _env_file=None,
    )
    assert configured.oidc_state_secret == value
