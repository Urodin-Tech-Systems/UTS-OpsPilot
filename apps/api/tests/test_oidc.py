"""Controlled-issuer tests for the provider-neutral OIDC client.

The issuer is an in-process ``httpx.MockTransport``. No external identity
provider, network access, or real credentials are required.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import time
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from joserfc import jwt
from joserfc.jwk import OctKey, RSAKey
from opspilot_api.config import Settings
from opspilot_api.oidc import (
    OidcDiscoveryError,
    OidcError,
    OidcProvider,
    OidcTokenError,
    OidcValidationError,
    ProviderMetadata,
)
from opspilot_api.security import (
    compute_pkce_challenge,
    derive_csrf_token,
    generate_oidc_transaction,
    is_well_formed_oidc_value,
    safe_return_path,
    session_cookie_max_age,
    verify_csrf_token,
)
from pydantic import ValidationError

ISSUER = "http://localhost:9000"
CLIENT_ID = "opspilot-test-client"
CLIENT_SECRET = "opspilot-test-secret"
CALLBACK = "http://localhost:3000/api/v1/auth/oidc/callback"
DISCOVERY = f"{ISSUER}/.well-known/openid-configuration"
AUTHORIZATION_ENDPOINT = f"{ISSUER}/authorize"
TOKEN_ENDPOINT = f"{ISSUER}/token"
JWKS_URI = f"{ISSUER}/jwks"


def make_settings(**overrides) -> Settings:
    values = {
        "app_env": "development",
        "oidc_issuer": ISSUER,
        "oidc_client_id": CLIENT_ID,
        "oidc_client_secret": CLIENT_SECRET,
        "oidc_callback_url": CALLBACK,
        "oidc_state_secret": "state-secret-at-least-32-bytes-long",
        "session_csrf_secret": "csrf-secret-at-least-32-bytes-long",
        "auth_database_url": "postgresql+psycopg://auth:test@localhost/opspilot",
        "public_web_origin": "http://localhost:3000",
        "session_cookie_secure": False,
        "_env_file": None,
    }
    values.update(overrides)
    return Settings(**values)


def claims(**overrides) -> dict:
    now = int(time.time())
    values = {
        "iss": ISSUER,
        "sub": "synthetic-subject-1",
        "aud": CLIENT_ID,
        "exp": now + 300,
        "iat": now,
        "nonce": "synthetic-nonce",
    }
    values.update(overrides)
    return values


class ControlledIssuer:
    """A minimal issuer backed by an in-process httpx transport."""

    def __init__(self) -> None:
        self.primary = RSAKey.generate_key(2048, {"kid": "primary"}, private=True)
        self.keys = [self.primary]
        self.id_token = ""
        self.token_status = 200
        self.token_requests: list[dict[str, list[str]]] = []
        self.metadata_override: dict | None = None
        self.metadata_status = 200
        self.metadata_body: str | None = None
        self.metadata_error: Exception | None = None

    def metadata(self) -> dict:
        if self.metadata_override is not None:
            return self.metadata_override
        return {
            "issuer": ISSUER,
            "authorization_endpoint": AUTHORIZATION_ENDPOINT,
            "token_endpoint": TOKEN_ENDPOINT,
            "end_session_endpoint": f"{ISSUER}/logout",
            "jwks_uri": JWKS_URI,
            "id_token_signing_alg_values_supported": ["RS256"],
            "code_challenge_methods_supported": ["S256"],
        }

    def jwks(self) -> dict:
        return {"keys": [key.as_dict(private=False) for key in self.keys]}

    def sign(
        self,
        value: dict,
        *,
        key: RSAKey | None = None,
        algorithm: str = "RS256",
        kid: str = "primary",
    ) -> str:
        if algorithm == "HS256":
            return jwt.encode(
                {"alg": "HS256", "kid": kid},
                value,
                OctKey.import_key(CLIENT_SECRET),
            )
        return jwt.encode(
            {"alg": algorithm, "kid": kid},
            value,
            key or self.primary,
        )

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/.well-known/openid-configuration":
            if self.metadata_error is not None:
                raise self.metadata_error
            if self.metadata_body is not None:
                return httpx.Response(self.metadata_status, text=self.metadata_body)
            return httpx.Response(self.metadata_status, json=self.metadata())
        if path == "/jwks":
            return httpx.Response(200, json=self.jwks())
        if path == "/token":
            self.token_requests.append(
                parse_qs(request.content.decode("utf-8"), keep_blank_values=True)
            )
            if self.token_status != 200:
                return httpx.Response(self.token_status, json={"error": "invalid_grant"})
            return httpx.Response(
                200,
                json={"token_type": "Bearer", "id_token": self.id_token},
            )
        return httpx.Response(404, json={"error": "not_found"})

    def factory(self):
        return lambda: httpx.AsyncClient(
            transport=httpx.MockTransport(self.handler),
            follow_redirects=False,
        )


def provider_for(issuer: ControlledIssuer, settings: Settings | None = None) -> OidcProvider:
    return OidcProvider(settings or make_settings(), http_client_factory=issuer.factory())


def test_discovery_requires_exact_configured_issuer() -> None:
    issuer = ControlledIssuer()
    issuer.metadata_override = {
        **issuer.metadata(),
        "issuer": "http://localhost:9999",
    }
    with pytest.raises(OidcDiscoveryError):
        asyncio.run(provider_for(issuer).discover())


def test_discovery_rejects_issuer_without_permitted_algorithm() -> None:
    issuer = ControlledIssuer()
    issuer.metadata_override = {
        **issuer.metadata(),
        "id_token_signing_alg_values_supported": ["HS256", "none"],
    }
    with pytest.raises(OidcDiscoveryError):
        asyncio.run(provider_for(issuer).discover())


def test_discovery_accepts_and_records_advertised_s256_support() -> None:
    issuer = ControlledIssuer()
    metadata = asyncio.run(provider_for(issuer).discover())

    assert metadata.code_challenge_methods_supported == ("S256",)


def test_discovery_rejects_metadata_without_pkce_methods() -> None:
    issuer = ControlledIssuer()
    metadata = dict(issuer.metadata())
    metadata.pop("code_challenge_methods_supported")
    issuer.metadata_override = metadata

    with pytest.raises(OidcDiscoveryError):
        asyncio.run(provider_for(issuer).discover())


@pytest.mark.parametrize(
    "advertised",
    [
        "S256",
        {"S256": True},
        None,
        [],
        [None],
        ["S256", 1],
        [True],
    ],
)
def test_discovery_rejects_malformed_pkce_methods(advertised) -> None:
    issuer = ControlledIssuer()
    issuer.metadata_override = {
        **issuer.metadata(),
        "code_challenge_methods_supported": advertised,
    }

    with pytest.raises(OidcDiscoveryError):
        asyncio.run(provider_for(issuer).discover())


@pytest.mark.parametrize(
    "advertised",
    [
        ["plain"],
        ["s256"],
        ["S512"],
        ["plain", "S512"],
    ],
)
def test_discovery_rejects_pkce_methods_without_s256(advertised: list[str]) -> None:
    issuer = ControlledIssuer()
    issuer.metadata_override = {
        **issuer.metadata(),
        "code_challenge_methods_supported": advertised,
    }

    with pytest.raises(OidcDiscoveryError):
        asyncio.run(provider_for(issuer).discover())


def test_authorization_url_refuses_metadata_without_s256() -> None:
    issuer = ControlledIssuer()
    provider = provider_for(issuer)
    metadata = asyncio.run(provider.discover())
    unsupported = ProviderMetadata(
        issuer=metadata.issuer,
        authorization_endpoint=metadata.authorization_endpoint,
        token_endpoint=metadata.token_endpoint,
        jwks_uri=metadata.jwks_uri,
        id_token_signing_alg_values_supported=metadata.id_token_signing_alg_values_supported,
        code_challenge_methods_supported=("plain",),
    )

    with pytest.raises(OidcDiscoveryError):
        provider.build_authorization_url(unsupported, generate_oidc_transaction())


@pytest.mark.parametrize(
    ("status", "body"),
    [
        (500, '{"detail": "sensitive-provider-body"}'),
        (404, '{"error": "sensitive-provider-body"}'),
        (200, "not-json-sensitive-provider-body"),
        (200, '["sensitive-provider-body"]'),
    ],
)
def test_discovery_failures_are_generic_and_hide_provider_details(status: int, body: str) -> None:
    issuer = ControlledIssuer()
    issuer.metadata_status = status
    issuer.metadata_body = body

    with pytest.raises(OidcDiscoveryError) as error:
        asyncio.run(provider_for(issuer).discover())

    message = str(error.value)
    assert ISSUER not in message
    assert DISCOVERY not in message
    assert "sensitive-provider-body" not in message


def test_discovery_connection_failure_is_generic() -> None:
    issuer = ControlledIssuer()
    issuer.metadata_error = httpx.ConnectError("connection refused to sensitive-provider-body")

    with pytest.raises(OidcDiscoveryError) as error:
        asyncio.run(provider_for(issuer).discover())

    message = str(error.value)
    assert ISSUER not in message
    assert "sensitive-provider-body" not in message


def test_authorization_url_contains_state_nonce_and_pkce_s256() -> None:
    issuer = ControlledIssuer()
    provider = provider_for(issuer)
    metadata = asyncio.run(provider.discover())
    transaction = generate_oidc_transaction()

    url = provider.build_authorization_url(metadata, transaction)
    parsed = urlsplit(url)
    query = parse_qs(parsed.query)

    assert f"{parsed.scheme}://{parsed.netloc}{parsed.path}" == AUTHORIZATION_ENDPOINT
    assert query["response_type"] == ["code"]
    assert query["client_id"] == [CLIENT_ID]
    assert query["redirect_uri"] == [CALLBACK]
    # Explicit sign-in always re-authenticates at the provider, so a
    # surviving SSO session cannot silently resume the previous identity.
    assert query["prompt"] == ["login"]
    assert query["state"] == [transaction.state]
    assert query["nonce"] == [transaction.nonce]
    assert query["code_challenge_method"] == ["S256"]
    assert query["code_challenge"] == [transaction.code_challenge]
    assert transaction.code_challenge == compute_pkce_challenge(transaction.code_verifier)
    assert set(query["scope"][0].split()) == {"openid", "profile", "email"}


def test_discovery_records_end_session_endpoint() -> None:
    issuer = ControlledIssuer()
    metadata = asyncio.run(provider_for(issuer).discover())
    assert metadata.end_session_endpoint == f"{ISSUER}/logout"


def test_discovery_without_end_session_endpoint_is_allowed() -> None:
    issuer = ControlledIssuer()
    metadata_doc = dict(issuer.metadata())
    del metadata_doc["end_session_endpoint"]
    issuer.metadata_override = metadata_doc
    metadata = asyncio.run(provider_for(issuer).discover())
    assert metadata.end_session_endpoint is None


@pytest.mark.parametrize(
    "endpoint",
    [123, "ftp://localhost:9000/logout", "http://user:pass@localhost:9000/logout", "/logout"],
)
def test_discovery_rejects_malformed_end_session_endpoint(endpoint) -> None:
    issuer = ControlledIssuer()
    issuer.metadata_override = {**issuer.metadata(), "end_session_endpoint": endpoint}
    with pytest.raises(OidcDiscoveryError):
        asyncio.run(provider_for(issuer).discover())


def test_end_session_url_uses_hint_and_configured_post_logout() -> None:
    issuer = ControlledIssuer()
    provider = provider_for(issuer)
    metadata = asyncio.run(provider.discover())
    url = provider.build_end_session_url(metadata, "synthetic.id.token", "http://localhost:3000/")
    parsed = urlsplit(url)
    query = parse_qs(parsed.query)
    assert f"{parsed.scheme}://{parsed.netloc}{parsed.path}" == f"{ISSUER}/logout"
    assert query["id_token_hint"] == ["synthetic.id.token"]
    assert query["post_logout_redirect_uri"] == ["http://localhost:3000/"]


@pytest.mark.parametrize(
    "target",
    ["https://evil.example/", "http://localhost:3000/admin", "http://localhost:3000", None],
)
def test_end_session_url_rejects_unconfigured_post_logout(target) -> None:
    issuer = ControlledIssuer()
    provider = provider_for(issuer)
    metadata = asyncio.run(provider.discover())
    with pytest.raises(OidcError):
        provider.build_end_session_url(metadata, "synthetic.id.token", target)


def test_end_session_url_requires_advertised_endpoint_and_hint() -> None:
    issuer = ControlledIssuer()
    provider = provider_for(issuer)
    metadata = asyncio.run(provider.discover())
    from dataclasses import replace as dc_replace

    without_endpoint = dc_replace(metadata, end_session_endpoint=None)
    with pytest.raises(OidcError):
        provider.build_end_session_url(
            without_endpoint, "synthetic.id.token", "http://localhost:3000/"
        )
    with pytest.raises(OidcError):
        provider.build_end_session_url(metadata, "", "http://localhost:3000/")


def test_post_logout_url_defaults_from_callback_and_can_be_overridden() -> None:
    assert make_settings().resolved_oidc_post_logout_url == "http://localhost:3000/"
    explicit = make_settings(oidc_post_logout_url="http://localhost:3000/signed-out")
    assert explicit.resolved_oidc_post_logout_url == ("http://localhost:3000/signed-out")
    with pytest.raises(ValidationError):
        make_settings(oidc_post_logout_url="https://evil.example/?x=1")


def test_id_token_encryption_roundtrip_and_tamper_rejection() -> None:
    from opspilot_api.security import (
        decrypt_id_token,
        encrypt_code_verifier,
        encrypt_id_token,
    )

    secret = "state-secret-at-least-32-bytes-long"
    stored = encrypt_id_token(secret, "aaa.bbb.ccc")
    assert b"aaa.bbb.ccc" not in stored
    assert decrypt_id_token(secret, stored) == "aaa.bbb.ccc"
    with pytest.raises(ValueError):
        decrypt_id_token("wrong-secret-at-least-32-bytes-long", stored)
    with pytest.raises(ValueError):
        decrypt_id_token(secret, stored + b"x")
    # PKCE-domain ciphertext must not decrypt as an ID-token hint.
    with pytest.raises(ValueError):
        decrypt_id_token(secret, encrypt_code_verifier(secret, "verifier-value"))


def test_valid_id_token_resolves_verified_issuer_and_subject() -> None:
    issuer = ControlledIssuer()
    provider = provider_for(issuer)
    metadata = asyncio.run(provider.discover())
    issuer.id_token = issuer.sign(claims())

    identity = asyncio.run(provider.validate_id_token(metadata, issuer.id_token, "synthetic-nonce"))

    assert identity.issuer == ISSUER
    assert identity.subject == "synthetic-subject-1"


def test_audience_list_with_matching_authorized_party_is_accepted() -> None:
    issuer = ControlledIssuer()
    provider = provider_for(issuer)
    metadata = asyncio.run(provider.discover())
    token = issuer.sign(claims(aud=[CLIENT_ID, "another-client"], azp=CLIENT_ID))

    identity = asyncio.run(provider.validate_id_token(metadata, token, "synthetic-nonce"))

    assert identity.subject == "synthetic-subject-1"


def test_audience_list_without_matching_authorized_party_is_rejected() -> None:
    issuer = ControlledIssuer()
    provider = provider_for(issuer)
    metadata = asyncio.run(provider.discover())
    token = issuer.sign(claims(aud=[CLIENT_ID, "another-client"]))

    with pytest.raises(OidcValidationError):
        asyncio.run(provider.validate_id_token(metadata, token, "synthetic-nonce"))


@pytest.mark.parametrize(
    "overrides",
    [
        {"iss": "http://localhost:9999"},
        {"aud": "another-client"},
        {"exp": int(time.time()) - 120},
        {"nbf": int(time.time()) + 120},
        {"nonce": "wrong-nonce"},
        # Non-ASCII nonce: hmac.compare_digest would raise TypeError on the
        # raw claim string; validation must fail closed instead (SEC-OC-01).
        {"nonce": "synthetic-nönce"},
        {"sub": ""},
        {"aud": [CLIENT_ID, "another-client"], "azp": "another-client"},
    ],
)
def test_invalid_claims_are_rejected(overrides: dict) -> None:
    issuer = ControlledIssuer()
    provider = provider_for(issuer)
    metadata = asyncio.run(provider.discover())
    token = issuer.sign(claims(**overrides))

    with pytest.raises(OidcValidationError):
        asyncio.run(provider.validate_id_token(metadata, token, "synthetic-nonce"))


def test_signature_from_an_untrusted_key_is_rejected() -> None:
    issuer = ControlledIssuer()
    provider = provider_for(issuer)
    metadata = asyncio.run(provider.discover())
    attacker = RSAKey.generate_key(2048, {"kid": "primary"}, private=True)
    token = issuer.sign(claims(), key=attacker)

    with pytest.raises(OidcValidationError):
        asyncio.run(provider.validate_id_token(metadata, token, "synthetic-nonce"))


def test_hmac_algorithm_is_rejected_even_with_matching_secret() -> None:
    issuer = ControlledIssuer()
    provider = provider_for(issuer)
    metadata = asyncio.run(provider.discover())
    token = issuer.sign(claims(), algorithm="HS256")

    with pytest.raises(OidcValidationError):
        asyncio.run(provider.validate_id_token(metadata, token, "synthetic-nonce"))


def test_rotated_signing_key_is_accepted_after_jwks_refresh() -> None:
    issuer = ControlledIssuer()
    provider = provider_for(issuer)
    metadata = asyncio.run(provider.discover())
    rotated = RSAKey.generate_key(2048, {"kid": "rotated"}, private=True)
    token = issuer.sign(claims(), key=rotated, kid="rotated")
    issuer.keys.append(rotated)

    identity = asyncio.run(provider.validate_id_token(metadata, token, "synthetic-nonce"))

    assert identity.subject == "synthetic-subject-1"


def test_authorization_code_exchange_sends_pkce_verifier_and_secret() -> None:
    issuer = ControlledIssuer()
    issuer.id_token = issuer.sign(claims())
    provider = provider_for(issuer)
    metadata = asyncio.run(provider.discover())

    token = asyncio.run(provider.exchange_code(metadata, "authorization-code", "pkce-verifier"))

    assert token == issuer.id_token
    assert len(issuer.token_requests) == 1
    form = issuer.token_requests[0]
    assert form["grant_type"] == ["authorization_code"]
    assert form["code"] == ["authorization-code"]
    assert form["redirect_uri"] == [CALLBACK]
    assert form["client_id"] == [CLIENT_ID]
    assert form["code_verifier"] == ["pkce-verifier"]


def test_token_endpoint_rejection_is_generic() -> None:
    issuer = ControlledIssuer()
    issuer.token_status = 400
    provider = provider_for(issuer)
    metadata = asyncio.run(provider.discover())

    with pytest.raises(OidcTokenError):
        asyncio.run(provider.exchange_code(metadata, "code", "verifier"))


def test_pkce_challenge_matches_rfc7636_vector() -> None:
    verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
    expected = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
    assert compute_pkce_challenge(verifier) == expected


def test_generated_transactions_are_high_entropy_and_unique() -> None:
    first = generate_oidc_transaction()
    second = generate_oidc_transaction()

    assert first.state != second.state
    assert first.nonce != second.nonce
    assert first.code_verifier != second.code_verifier
    assert len(first.state) >= 43
    assert len(first.nonce) >= 43
    assert len(first.code_verifier) >= 43
    assert first.code_challenge == compute_pkce_challenge(first.code_verifier)


@pytest.mark.parametrize(
    "candidate",
    [
        "https://evil.example/path",
        "//evil.example/path",
        "/\\evil.example",
        "/ok\r\nSet-Cookie: injected=1",
        "javascript:alert(1)",
    ],
)
def test_open_redirect_candidates_fall_back_to_default(candidate: str) -> None:
    assert safe_return_path(candidate, "/") == "/"


def test_safe_return_path_keeps_local_absolute_path() -> None:
    assert safe_return_path("/organisations?tab=members", "/") == ("/organisations?tab=members")


def test_csrf_token_is_session_bound_and_verified_in_constant_time() -> None:
    secret = "csrf-secret-at-least-32-bytes-long"
    first = derive_csrf_token(secret, b"a" * 32)
    second = derive_csrf_token(secret, b"b" * 32)

    assert first != second
    assert verify_csrf_token(secret, b"a" * 32, first) is True
    assert verify_csrf_token(secret, b"b" * 32, first) is False
    assert verify_csrf_token(secret, b"a" * 32, None) is False
    assert verify_csrf_token(secret, b"a" * 32, "") is False
    # A non-ASCII or oversized header must be rejected, not raise TypeError.
    assert verify_csrf_token(secret, b"a" * 32, "caf\u00e9") is False
    assert verify_csrf_token(secret, b"a" * 32, "A" * 4096) is False


def test_oidc_transaction_values_must_be_bounded_ascii() -> None:
    assert is_well_formed_oidc_value("synthetic-state") is True
    assert is_well_formed_oidc_value("a" * 256) is True
    assert is_well_formed_oidc_value("a" * 257) is False
    assert is_well_formed_oidc_value("caf\u00e9") is False
    assert is_well_formed_oidc_value("line\nbreak") is False
    assert is_well_formed_oidc_value("") is False
    assert is_well_formed_oidc_value(None) is False


def test_session_cookie_max_age_is_bounded_by_absolute_expiry() -> None:
    now = datetime.now(UTC)
    assert session_cookie_max_age(now + timedelta(days=3), now=now) == 12 * 60 * 60
    assert session_cookie_max_age(now - timedelta(seconds=1), now=now) == 0


def test_state_digest_is_sha256_of_state() -> None:
    from opspilot_api.security import state_digest

    state = "synthetic-state"
    assert state_digest(state) == hashlib.sha256(state.encode("ascii")).digest()
    assert len(state_digest(state)) == 32
    assert base64.urlsafe_b64encode(state_digest(state)).rstrip(b"=")


def test_production_configuration_fails_closed_for_insecure_settings() -> None:
    production = {
        "app_env": "production",
        "oidc_issuer": "https://issuer.example.test",
        "oidc_callback_url": "https://app.example.test/api/v1/auth/oidc/callback",
        "public_web_origin": "https://app.example.test",
        "_env_file": None,
    }

    with pytest.raises(ValidationError):
        Settings(
            **{
                **production,
                "oidc_issuer": "http://issuer.example.test",
            }
        )

    with pytest.raises(ValidationError):
        Settings(
            **{
                **production,
                "session_cookie_secure": False,
            }
        )

    with pytest.raises(ValidationError):
        Settings(
            **{
                **production,
                "session_cookie_name": "opspilot_session",
            }
        )


def test_partial_oidc_configuration_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(
            oidc_issuer=ISSUER,
            oidc_client_id=CLIENT_ID,
            oidc_client_secret=None,
            oidc_callback_url=CALLBACK,
            _env_file=None,
        )


def test_oidc_login_stays_disabled_without_configuration() -> None:
    settings = Settings(_env_file=None)
    assert settings.oidc_enabled is False
