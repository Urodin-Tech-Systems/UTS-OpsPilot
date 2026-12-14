"""FastAPI authentication, session, CSRF, and authorization contract tests.

The identity provider, auth store, and tenant store are controlled test doubles
so the HTTP boundary can be exercised without Docker or a real provider. The
real PostgreSQL functions and migration 0004 are covered separately by the
opt-in disposable-database suite in ``tests/test_identity_database.py``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from opspilot_api.auth_store import (
    OidcTransactionCreated,
    OidcTransactionRecord,
    ResolvedIdentity,
    SessionRecord,
)
from opspilot_api.config import Settings, get_settings
from opspilot_api.dependencies import get_auth_store, get_oidc_provider, get_tenant_store
from opspilot_api.main import app
from opspilot_api.oidc import (
    OidcDiscoveryError,
    OidcTokenError,
    OidcValidationError,
    ProviderMetadata,
    VerifiedIdentity,
)
from opspilot_api.security import (
    binding_digest,
    compute_pkce_challenge,
    decode_session_token,
    derive_csrf_token,
    hash_session_token,
    state_digest,
)
from opspilot_api.tenant_store import OrganisationMembership

ISSUER = "http://localhost:9000"
CLIENT_ID = "opspilot-test-client"
CLIENT_SECRET = "opspilot-test-secret"
ORIGIN = "http://localhost:3000"
CALLBACK = f"{ORIGIN}/api/v1/auth/oidc/callback"
COOKIE = "opspilot_session"
BINDING_COOKIE = "opspilot_oidc_binding"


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
        "public_web_origin": ORIGIN,
        "session_cookie_secure": False,
        "session_cookie_name": COOKIE,
        "oidc_post_login_path": "/",
        "_env_file": None,
    }
    values.update(overrides)
    return Settings(**values)


class FakeAuthStore:
    def __init__(self) -> None:
        self.transactions: dict[bytes, OidcTransactionRecord] = {}
        self.bindings: dict[bytes, bytes] = {}
        self.sessions: dict[bytes, SessionRecord] = {}
        self.id_tokens: dict[bytes, bytes] = {}
        self.revoked: set[bytes] = set()
        self.identities: dict[tuple[str, str], ResolvedIdentity] = {}
        self.failures: list[tuple[UUID, str]] = []
        self.rotate_calls: list[tuple[bytes, bytes]] = []
        self.fail_session_creation = False

    def create_oidc_transaction(
        self,
        *,
        state_digest: bytes,
        binding_digest: bytes,
        nonce: str,
        code_verifier_ciphertext: bytes,
        return_path: str,
        request_id: UUID,
    ) -> OidcTransactionCreated:
        self.transactions[state_digest] = OidcTransactionRecord(
            nonce=nonce,
            code_verifier_ciphertext=code_verifier_ciphertext,
            return_path=return_path,
            request_id=request_id,
        )
        self.bindings[state_digest] = binding_digest
        return OidcTransactionCreated(
            transaction_id=uuid4(),
            expires_at=datetime.now(UTC) + timedelta(minutes=10),
        )

    def consume_oidc_transaction(
        self,
        state_digest: bytes,
        binding_digest: bytes,
    ) -> OidcTransactionRecord | None:
        if self.bindings.get(state_digest) != binding_digest:
            return None
        self.bindings.pop(state_digest, None)
        return self.transactions.pop(state_digest, None)

    def resolve_identity(self, issuer: str, subject: str) -> ResolvedIdentity | None:
        return self.identities.get((issuer, subject))

    def create_session(
        self,
        *,
        issuer: str,
        subject: str,
        session_digest: bytes,
        request_id: UUID,
        id_token_ciphertext: bytes | None = None,
    ) -> SessionRecord | None:
        if self.fail_session_creation:
            return None
        resolved = self.resolve_identity(issuer, subject)
        if resolved is None:
            return None
        now = datetime.now(UTC)
        record = SessionRecord(
            session_id=uuid4(),
            account_id=resolved.account_id,
            idle_expires_at=now + timedelta(minutes=30),
            absolute_expires_at=now + timedelta(hours=12),
        )
        self.sessions[session_digest] = record
        if id_token_ciphertext is not None:
            self.id_tokens[session_digest] = id_token_ciphertext
        return record

    def get_session_id_token_ciphertext(self, session_digest: bytes) -> bytes | None:
        if session_digest in self.revoked:
            return None
        return self.id_tokens.get(session_digest)

    def validate_session(self, session_digest: bytes) -> SessionRecord | None:
        if session_digest in self.revoked:
            return None
        record = self.sessions.get(session_digest)
        if record is None:
            return None
        now = datetime.now(UTC)
        if record.idle_expires_at <= now or record.absolute_expires_at <= now:
            return None
        return record

    def rotate_session(self, *, old_digest, new_digest, request_id):
        self.rotate_calls.append((old_digest, new_digest))
        record = self.validate_session(old_digest)
        if record is None:
            return None
        self.revoked.add(old_digest)
        self.sessions[new_digest] = record
        if old_digest in self.id_tokens:
            self.id_tokens[new_digest] = self.id_tokens.pop(old_digest)
        return record

    def revoke_session(
        self,
        *,
        session_digest: bytes,
        request_id: UUID,
        reason_code: str,
    ) -> bool:
        if session_digest in self.sessions and session_digest not in self.revoked:
            self.revoked.add(session_digest)
            self.id_tokens.pop(session_digest, None)
            return True
        return False

    def record_login_failure(self, *, request_id: UUID, reason_code: str) -> None:
        self.failures.append((request_id, reason_code))


class FakeProvider:
    def __init__(self) -> None:
        self.identity = VerifiedIdentity(issuer=ISSUER, subject="synthetic-subject-1")
        self.fail_discovery = False
        self.fail_token = False
        self.fail_validation = False
        self.omit_end_session = False
        self.last_verifier: str | None = None
        self.last_nonce: str | None = None

    async def discover(self) -> ProviderMetadata:
        if self.fail_discovery:
            raise OidcDiscoveryError("unavailable")
        return ProviderMetadata(
            issuer=ISSUER,
            authorization_endpoint=f"{ISSUER}/authorize",
            token_endpoint=f"{ISSUER}/token",
            jwks_uri=f"{ISSUER}/jwks",
            id_token_signing_alg_values_supported=("RS256",),
            code_challenge_methods_supported=("S256",),
            end_session_endpoint=(None if self.omit_end_session else f"{ISSUER}/logout"),
        )

    def build_authorization_url(self, metadata, transaction) -> str:
        return (
            f"{metadata.authorization_endpoint}?state={transaction.state}"
            f"&nonce={transaction.nonce}"
            f"&code_challenge={transaction.code_challenge}"
            "&code_challenge_method=S256"
        )

    def build_end_session_url(self, metadata, id_token_hint, post_logout_redirect_uri):
        if not metadata.end_session_endpoint:
            raise OidcDiscoveryError("no end-session endpoint")
        if post_logout_redirect_uri != "http://localhost:3000/":
            raise OidcDiscoveryError("unconfigured post-logout URI")
        return (
            f"{metadata.end_session_endpoint}"
            f"?id_token_hint={id_token_hint}"
            f"&post_logout_redirect_uri={post_logout_redirect_uri}"
        )

    async def exchange_code(self, metadata, code, code_verifier) -> str:
        if self.fail_token:
            raise OidcTokenError("rejected")
        self.last_verifier = code_verifier
        return f"synthetic-id-token-{self.identity.subject}"

    async def validate_id_token(self, metadata, id_token, expected_nonce):
        if self.fail_validation:
            raise OidcValidationError("invalid")
        self.last_nonce = expected_nonce
        return self.identity


class FakeTenantStore:
    def __init__(self) -> None:
        self.by_account: dict[UUID, list[OrganisationMembership]] = {}
        self.requested_accounts: list[UUID] = []

    def list_active_organisations(self, account_id: UUID) -> list[OrganisationMembership]:
        self.requested_accounts.append(account_id)
        return self.by_account.get(account_id, [])


@dataclass
class AuthContext:
    client: TestClient
    settings: Settings
    store: FakeAuthStore
    provider: FakeProvider
    tenant: FakeTenantStore


def _install(settings: Settings, *, base_url: str = ORIGIN) -> AuthContext:
    store = FakeAuthStore()
    provider = FakeProvider()
    tenant = FakeTenantStore()
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_auth_store] = lambda: store
    app.dependency_overrides[get_oidc_provider] = lambda: provider
    app.dependency_overrides[get_tenant_store] = lambda: tenant
    app.state.oidc_provider = provider
    return AuthContext(
        client=TestClient(app, base_url=base_url),
        settings=settings,
        store=store,
        provider=provider,
        tenant=tenant,
    )


@pytest.fixture
def auth_context():
    context = _install(make_settings())
    try:
        yield context
    finally:
        app.dependency_overrides.clear()
        app.state.oidc_provider = None


@pytest.fixture
def production_context():
    settings = make_settings(
        app_env="production",
        oidc_issuer="https://issuer.example.test",
        oidc_callback_url="https://app.example.test/api/v1/auth/oidc/callback",
        public_web_origin="https://app.example.test",
        session_cookie_secure=True,
        session_cookie_name="__Host-opspilot_session",
        tenant_isolation_mode="per_tenant_database",
        control_database_url="postgresql+psycopg://control:test@db/opspilot",
    )
    context = _install(settings, base_url="https://app.example.test")
    try:
        yield context
    finally:
        app.dependency_overrides.clear()
        app.state.oidc_provider = None


def _start_login(
    context: AuthContext,
    *,
    client: TestClient | None = None,
) -> tuple[str, str]:
    browser = client or context.client
    response = browser.get("/api/v1/auth/oidc/start", follow_redirects=False)
    assert response.status_code == 302, response.text
    location = response.headers["location"]
    state = parse_qs(urlsplit(location).query)["state"][0]
    return state, location


def _login(context: AuthContext, account_id: UUID | None = None) -> UUID:
    account = account_id or uuid4()
    context.store.identities[(ISSUER, "synthetic-subject-1")] = ResolvedIdentity(
        account_id=account, account_status="active"
    )
    state, _ = _start_login(context)
    response = context.client.get(
        "/api/v1/auth/oidc/callback",
        params={"code": "synthetic-code", "state": state},
        follow_redirects=False,
    )
    assert response.status_code == 303, response.text
    assert response.headers["location"] == "/"
    return account


def _cookie_header(response) -> str:
    values = response.headers.get_list("set-cookie")
    assert values, "expected a Set-Cookie header"
    return values[0]


def _cookie_named(response, name: str) -> str | None:
    for value in response.headers.get_list("set-cookie"):
        if value.startswith(f"{name}="):
            return value
    return None


def _has_session_cookie(response, name: str = COOKIE) -> bool:
    return _cookie_named(response, name) is not None


def test_login_start_persists_transaction_and_redirects_to_issuer(
    auth_context: AuthContext,
) -> None:
    state, location = _start_login(auth_context)

    assert location.startswith(f"{ISSUER}/authorize?")
    query = parse_qs(urlsplit(location).query)
    assert query["state"] == [state]
    assert query["code_challenge_method"] == ["S256"]

    record = auth_context.store.transactions[state_digest(state)]
    assert record.nonce == query["nonce"][0]
    assert record.return_path == "/"
    assert record.code_verifier_ciphertext
    assert record.request_id
    assert compute_pkce_challenge("not-the-verifier") != query["code_challenge"][0]

    binding = auth_context.client.cookies.get(BINDING_COOKIE)
    assert binding
    assert auth_context.store.bindings[state_digest(state)] == binding_digest(binding)


def test_full_login_session_profile_and_logout(auth_context: AuthContext) -> None:
    account_id = uuid4()
    auth_context.store.identities[(ISSUER, "synthetic-subject-1")] = ResolvedIdentity(
        account_id=account_id, account_status="active"
    )
    state, _ = _start_login(auth_context)

    callback = auth_context.client.get(
        "/api/v1/auth/oidc/callback",
        params={"code": "synthetic-code", "state": state},
        follow_redirects=False,
    )

    assert callback.status_code == 303
    assert callback.headers["location"] == "/"
    cookie = _cookie_header(callback)
    assert "HttpOnly" in cookie
    assert "Path=/" in cookie
    assert "SameSite=lax" in cookie
    assert "Domain=" not in cookie
    assert "Secure" not in cookie
    assert "Max-Age=" in cookie

    raw_token = auth_context.client.cookies.get(COOKIE)
    assert raw_token is not None
    token_bytes = decode_session_token(raw_token)
    assert token_bytes is not None
    digest = hash_session_token(token_bytes)
    assert digest in auth_context.store.sessions
    assert auth_context.store.sessions[digest].account_id == account_id

    session = auth_context.client.get("/api/v1/auth/session")
    assert session.status_code == 200
    assert session.headers["cache-control"] == "no-store"
    payload = session.json()
    assert payload["authenticated"] is True
    assert payload["account_id"] == str(account_id)
    assert payload["csrf_token"] == derive_csrf_token(
        auth_context.settings.session_csrf_secret, token_bytes
    )
    assert raw_token not in session.text
    assert digest.hex() not in session.text

    profile = auth_context.client.get("/api/v1/me")
    assert profile.status_code == 200
    assert profile.headers["cache-control"] == "no-store"
    assert profile.json()["account_id"] == str(account_id)

    organisation_id = uuid4()
    auth_context.tenant.by_account[account_id] = [
        OrganisationMembership(
            organisation_id=organisation_id,
            membership_id=uuid4(),
            name="Synthetic Organisation",
            slug="synthetic-organisation",
            role="member",
        )
    ]
    organisations = auth_context.client.get("/api/v1/me/organisations")
    assert organisations.status_code == 200
    assert organisations.headers["cache-control"] == "no-store"
    assert organisations.json()["items"] == [
        {
            "id": str(organisation_id),
            "name": "Synthetic Organisation",
            "slug": "synthetic-organisation",
            "role": "member",
        }
    ]

    logout = auth_context.client.post(
        "/api/v1/auth/logout",
        headers={
            "Origin": ORIGIN,
            "X-CSRF-Token": payload["csrf_token"],
        },
    )
    assert logout.status_code == 200
    assert logout.headers["cache-control"] == "no-store"
    payload_out = logout.json()
    assert payload_out["status"] == "signed_out"
    # RP-initiated logout: the IdP end-session URL carries this session's
    # ID-token hint and the configured post-logout redirect, never a
    # request-supplied one.
    logout_query = parse_qs(urlsplit(payload_out["logout_url"]).query)
    assert urlsplit(payload_out["logout_url"]).path == "/logout"
    assert logout_query["id_token_hint"] == ["synthetic-id-token-synthetic-subject-1"]
    assert logout_query["post_logout_redirect_uri"] == ["http://localhost:3000/"]
    # The stored hint is cleared once the session is revoked.
    assert digest not in auth_context.store.id_tokens
    assert "Max-Age=0" in _cookie_header(logout)
    assert digest in auth_context.store.revoked

    assert auth_context.client.get("/api/v1/me").status_code == 401

    repeated = auth_context.client.post(
        "/api/v1/auth/logout",
        headers={"Origin": ORIGIN},
    )
    assert repeated.status_code == 200
    assert repeated.json() == {"status": "signed_out", "logout_url": None}


def _do_logout(context: AuthContext):
    csrf = context.client.get("/api/v1/auth/session").json()["csrf_token"]
    return context.client.post(
        "/api/v1/auth/logout",
        headers={"Origin": ORIGIN, "X-CSRF-Token": csrf},
    )


def _login_as_subject(context: AuthContext, subject: str, account_id: UUID) -> None:
    context.provider.identity = VerifiedIdentity(issuer=ISSUER, subject=subject)
    context.store.identities[(ISSUER, subject)] = ResolvedIdentity(
        account_id=account_id, account_status="active"
    )
    state, _ = _start_login(context)
    callback = context.client.get(
        "/api/v1/auth/oidc/callback",
        params={"code": "synthetic-code", "state": state},
        follow_redirects=False,
    )
    assert callback.status_code == 303, callback.text


def _hint_from(logout_response) -> str:
    query = parse_qs(urlsplit(logout_response.json()["logout_url"]).query)
    return query["id_token_hint"][0]


def test_logout_without_stored_hint_still_signs_out_locally(
    auth_context: AuthContext,
) -> None:
    _login(auth_context)
    # Legacy/pre-0012 sessions have no stored hint.
    auth_context.store.id_tokens.clear()
    response = _do_logout(auth_context)
    assert response.status_code == 200
    assert response.json() == {"status": "signed_out", "logout_url": None}
    assert "Max-Age=0" in _cookie_header(response)
    assert auth_context.client.get("/api/v1/me").status_code == 401


def test_logout_discovery_failure_falls_back_safely(auth_context: AuthContext) -> None:
    _login(auth_context)
    auth_context.provider.fail_discovery = True
    response = _do_logout(auth_context)
    assert response.status_code == 200
    assert response.json() == {"status": "signed_out", "logout_url": None}
    assert "Max-Age=0" in _cookie_header(response)
    assert auth_context.client.get("/api/v1/me").status_code == 401


def test_logout_without_end_session_endpoint_falls_back_safely(
    auth_context: AuthContext,
) -> None:
    _login(auth_context)
    auth_context.provider.omit_end_session = True
    response = _do_logout(auth_context)
    assert response.status_code == 200
    assert response.json() == {"status": "signed_out", "logout_url": None}
    assert auth_context.client.get("/api/v1/me").status_code == 401


def test_logout_with_corrupt_stored_hint_falls_back_safely(
    auth_context: AuthContext,
) -> None:
    _login(auth_context)
    for digest in list(auth_context.store.id_tokens):
        auth_context.store.id_tokens[digest] = b"corrupt-ciphertext-value"
    response = _do_logout(auth_context)
    assert response.status_code == 200
    assert response.json() == {"status": "signed_out", "logout_url": None}
    assert auth_context.client.get("/api/v1/me").status_code == 401


def test_logout_of_expired_session_is_safe_and_idempotent(
    auth_context: AuthContext,
) -> None:
    _login(auth_context)
    raw = auth_context.client.cookies.get(COOKIE)
    digest = hash_session_token(decode_session_token(raw))
    auth_context.store.sessions[digest] = replace(
        auth_context.store.sessions[digest],
        idle_expires_at=datetime.now(UTC) - timedelta(seconds=1),
    )
    response = auth_context.client.post("/api/v1/auth/logout", headers={"Origin": ORIGIN})
    assert response.status_code == 200
    assert response.json() == {"status": "signed_out", "logout_url": None}


def test_renewal_preserves_the_logout_hint(auth_context: AuthContext) -> None:
    _login(auth_context)
    csrf = auth_context.client.get("/api/v1/auth/session").json()["csrf_token"]
    renewed = auth_context.client.post(
        "/api/v1/auth/renew",
        headers={"Origin": ORIGIN, "X-CSRF-Token": csrf},
    )
    assert renewed.status_code == 200
    response = _do_logout(auth_context)
    assert _hint_from(response) == "synthetic-id-token-synthetic-subject-1"


def test_account_switching_uses_each_identity_hint(auth_context: AuthContext) -> None:
    account_a, account_b, account_c = uuid4(), uuid4(), uuid4()
    hints = []
    for subject, account in (
        ("synthetic-subject-1", account_a),
        ("synthetic-subject-2", account_b),
        ("synthetic-subject-3", account_c),
    ):
        _login_as_subject(auth_context, subject, account)
        profile = auth_context.client.get("/api/v1/me")
        assert profile.json()["account_id"] == str(account)
        response = _do_logout(auth_context)
        assert response.status_code == 200
        hints.append(_hint_from(response))
        assert auth_context.client.get("/api/v1/me").status_code == 401
    assert hints == [
        "synthetic-id-token-synthetic-subject-1",
        "synthetic-id-token-synthetic-subject-2",
        "synthetic-id-token-synthetic-subject-3",
    ]
    assert len(set(hints)) == 3


def test_session_endpoint_is_safe_when_unauthenticated(
    auth_context: AuthContext,
) -> None:
    response = auth_context.client.get("/api/v1/auth/session")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    payload = response.json()
    assert payload["authenticated"] is False
    assert payload["account_id"] is None
    assert payload["csrf_token"] is None
    assert auth_context.client.get("/api/v1/me").status_code == 401
    assert auth_context.client.get("/api/v1/me/organisations").status_code == 401


def test_invalid_or_malformed_cookie_is_not_authenticated(
    auth_context: AuthContext,
) -> None:
    auth_context.client.cookies.set(COOKIE, "not-a-valid-token")
    assert auth_context.client.get("/api/v1/auth/session").json()["authenticated"] is False

    from opspilot_api.security import encode_session_token

    auth_context.client.cookies.set(COOKIE, encode_session_token(b"x" * 32))
    assert auth_context.client.get("/api/v1/me").status_code == 401


def test_expired_and_revoked_sessions_are_rejected(auth_context: AuthContext) -> None:
    _login(auth_context)
    raw_token = auth_context.client.cookies.get(COOKIE)
    assert raw_token is not None
    digest = hash_session_token(decode_session_token(raw_token))

    auth_context.store.sessions[digest] = replace(
        auth_context.store.sessions[digest],
        idle_expires_at=datetime.now(UTC) - timedelta(seconds=1),
    )
    assert auth_context.client.get("/api/v1/auth/session").json()["authenticated"] is False

    auth_context.store.sessions[digest] = replace(
        auth_context.store.sessions[digest],
        idle_expires_at=datetime.now(UTC) + timedelta(minutes=30),
        absolute_expires_at=datetime.now(UTC) - timedelta(seconds=1),
    )
    assert auth_context.client.get("/api/v1/me").status_code == 401

    auth_context.store.sessions[digest] = replace(
        auth_context.store.sessions[digest],
        absolute_expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    auth_context.store.revoked.add(digest)
    assert auth_context.client.get("/api/v1/me").status_code == 401


def test_csrf_and_origin_are_enforced_for_unsafe_requests(
    auth_context: AuthContext,
) -> None:
    _login(auth_context)
    session = auth_context.client.get("/api/v1/auth/session").json()
    csrf = session["csrf_token"]

    missing = auth_context.client.post("/api/v1/auth/logout", headers={"Origin": ORIGIN})
    assert missing.status_code == 403
    assert missing.json()["detail"]["code"] == "CSRF_REJECTED"

    invalid = auth_context.client.post(
        "/api/v1/auth/logout",
        headers={"Origin": ORIGIN, "X-CSRF-Token": "wrong"},
    )
    assert invalid.status_code == 403

    missing_origin = auth_context.client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})
    assert missing_origin.status_code == 403

    wrong_origin = auth_context.client.post(
        "/api/v1/auth/logout",
        headers={"Origin": "https://evil.example", "X-CSRF-Token": csrf},
    )
    assert wrong_origin.status_code == 403

    still_authenticated = auth_context.client.get("/api/v1/auth/session")
    assert still_authenticated.json()["authenticated"] is True

    accepted = auth_context.client.post(
        "/api/v1/auth/logout",
        headers={"Origin": ORIGIN, "X-CSRF-Token": csrf},
    )
    assert accepted.status_code == 200


def test_session_renewal_rotates_cookie_and_rejects_old_session(
    auth_context: AuthContext,
) -> None:
    account_id = _login(auth_context)
    old_raw = auth_context.client.cookies.get(COOKIE)
    assert old_raw is not None
    old_digest = hash_session_token(decode_session_token(old_raw))
    old_csrf = auth_context.client.get("/api/v1/auth/session").json()["csrf_token"]

    renewed = auth_context.client.post(
        "/api/v1/auth/renew",
        headers={"Origin": ORIGIN, "X-CSRF-Token": old_csrf},
    )

    assert renewed.status_code == 200, renewed.text
    assert renewed.headers["cache-control"] == "no-store"
    payload = renewed.json()
    assert payload["authenticated"] is True
    assert payload["account_id"] == str(account_id)
    assert payload["csrf_token"] != old_csrf
    assert old_raw not in renewed.text
    assert old_digest.hex() not in renewed.text

    new_raw = auth_context.client.cookies.get(COOKIE)
    assert new_raw is not None
    assert new_raw != old_raw
    new_digest = hash_session_token(decode_session_token(new_raw))
    assert old_digest in auth_context.store.revoked
    assert new_digest in auth_context.store.sessions
    assert new_digest not in auth_context.store.revoked
    assert payload["csrf_token"] == derive_csrf_token(
        auth_context.settings.session_csrf_secret, decode_session_token(new_raw)
    )
    assert auth_context.client.get("/api/v1/me").status_code == 200

    auth_context.client.cookies.set(COOKIE, old_raw)
    assert auth_context.client.get("/api/v1/me").status_code == 401

    auth_context.client.cookies.set(COOKIE, new_raw)
    old_csrf_logout = auth_context.client.post(
        "/api/v1/auth/logout",
        headers={"Origin": ORIGIN, "X-CSRF-Token": old_csrf},
    )
    assert old_csrf_logout.status_code == 403
    assert auth_context.client.get("/api/v1/me").status_code == 200


def test_session_renewal_requires_origin_and_session_bound_csrf(
    auth_context: AuthContext,
) -> None:
    _login(auth_context)
    csrf = auth_context.client.get("/api/v1/auth/session").json()["csrf_token"]

    missing_csrf = auth_context.client.post(
        "/api/v1/auth/renew",
        headers={"Origin": ORIGIN},
    )
    assert missing_csrf.status_code == 403
    assert missing_csrf.json()["detail"]["code"] == "CSRF_REJECTED"

    missing_origin = auth_context.client.post(
        "/api/v1/auth/renew",
        headers={"X-CSRF-Token": csrf},
    )
    assert missing_origin.status_code == 403

    wrong_origin = auth_context.client.post(
        "/api/v1/auth/renew",
        headers={"Origin": "https://evil.example", "X-CSRF-Token": csrf},
    )
    assert wrong_origin.status_code == 403

    assert auth_context.store.rotate_calls == []
    assert auth_context.client.get("/api/v1/me").status_code == 200


def test_session_renewal_rejects_an_expired_session_without_rotation(
    auth_context: AuthContext,
) -> None:
    _login(auth_context)
    raw = auth_context.client.cookies.get(COOKIE)
    assert raw is not None
    digest = hash_session_token(decode_session_token(raw))
    csrf = auth_context.client.get("/api/v1/auth/session").json()["csrf_token"]
    auth_context.store.sessions[digest] = replace(
        auth_context.store.sessions[digest],
        idle_expires_at=datetime.now(UTC) - timedelta(seconds=1),
    )

    response = auth_context.client.post(
        "/api/v1/auth/renew",
        headers={"Origin": ORIGIN, "X-CSRF-Token": csrf},
    )

    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "UNAUTHENTICATED"
    assert auth_context.store.rotate_calls == []


def test_callback_rejects_invalid_replayed_and_expired_state(
    auth_context: AuthContext,
) -> None:
    auth_context.store.identities[(ISSUER, "synthetic-subject-1")] = ResolvedIdentity(
        account_id=uuid4(), account_status="active"
    )

    unknown = auth_context.client.get(
        "/api/v1/auth/oidc/callback",
        params={"code": "code", "state": "never-issued"},
        follow_redirects=False,
    )
    assert unknown.status_code == 303
    assert "auth_error=1" in unknown.headers["location"]
    assert not unknown.headers.get_list("set-cookie")

    state, _ = _start_login(auth_context)
    first = auth_context.client.get(
        "/api/v1/auth/oidc/callback",
        params={"code": "code", "state": state},
        follow_redirects=False,
    )
    assert first.status_code == 303
    assert first.headers["location"] == "/"

    replay = auth_context.client.get(
        "/api/v1/auth/oidc/callback",
        params={"code": "code", "state": state},
        follow_redirects=False,
    )
    assert replay.status_code == 303
    assert "auth_error=1" in replay.headers["location"]
    assert not _has_session_cookie(replay)

    state, _ = _start_login(auth_context)
    auth_context.store.transactions.pop(state_digest(state))
    expired = auth_context.client.get(
        "/api/v1/auth/oidc/callback",
        params={"code": "code", "state": state},
        follow_redirects=False,
    )
    assert "auth_error=1" in expired.headers["location"]


@pytest.mark.parametrize(
    "malformed_state",
    [
        "caf\u00e9",
        "synthetic-state\ninjected",
        "a" * 4096,
    ],
)
def test_callback_rejects_malformed_state_without_consuming_or_erroring(
    auth_context: AuthContext,
    malformed_state: str,
) -> None:
    """Malformed state must fail closed, not raise, and must not burn the transaction."""
    account_id = uuid4()
    auth_context.store.identities[(ISSUER, "synthetic-subject-1")] = ResolvedIdentity(
        account_id=account_id, account_status="active"
    )
    state, _ = _start_login(auth_context)

    response = auth_context.client.get(
        "/api/v1/auth/oidc/callback",
        params={"code": "synthetic-code", "state": malformed_state},
        follow_redirects=False,
    )

    assert response.status_code == 303, response.text
    assert "auth_error=1" in response.headers["location"]
    assert not _has_session_cookie(response)
    assert state_digest(state) in auth_context.store.transactions

    legitimate = auth_context.client.get(
        "/api/v1/auth/oidc/callback",
        params={"code": "synthetic-code", "state": state},
        follow_redirects=False,
    )
    assert legitimate.status_code == 303
    assert _has_session_cookie(legitimate)


def test_login_start_sets_browser_binding_cookie(
    auth_context: AuthContext,
) -> None:
    response = auth_context.client.get(
        "/api/v1/auth/oidc/start",
        follow_redirects=False,
    )

    cookie = _cookie_named(response, BINDING_COOKIE)
    assert cookie is not None
    assert "HttpOnly" in cookie
    assert "Path=/api/v1/auth/oidc" in cookie
    assert "SameSite=lax" in cookie
    assert "Domain=" not in cookie
    assert "Secure" not in cookie
    assert "Max-Age=" in cookie

    state = parse_qs(urlsplit(response.headers["location"]).query)["state"][0]
    binding = auth_context.client.cookies.get(BINDING_COOKIE)
    assert binding is not None
    assert auth_context.store.bindings[state_digest(state)] == binding_digest(binding)


def test_callback_from_another_browser_is_rejected_without_consuming(
    auth_context: AuthContext,
) -> None:
    account_id = uuid4()
    auth_context.store.identities[(ISSUER, "synthetic-subject-1")] = ResolvedIdentity(
        account_id=account_id, account_status="active"
    )
    state, _ = _start_login(auth_context)
    other_browser = TestClient(app, base_url=ORIGIN)

    injected = other_browser.get(
        "/api/v1/auth/oidc/callback",
        params={"code": "synthetic-code", "state": state},
        follow_redirects=False,
    )

    assert injected.status_code == 303
    assert "auth_error=1" in injected.headers["location"]
    assert not _has_session_cookie(injected)
    assert state_digest(state) in auth_context.store.transactions

    legitimate = auth_context.client.get(
        "/api/v1/auth/oidc/callback",
        params={"code": "synthetic-code", "state": state},
        follow_redirects=False,
    )
    assert legitimate.status_code == 303
    assert legitimate.headers["location"] == "/"
    assert _has_session_cookie(legitimate)


def test_callback_rejects_mismatched_binding_without_consuming(
    auth_context: AuthContext,
) -> None:
    account_id = uuid4()
    auth_context.store.identities[(ISSUER, "synthetic-subject-1")] = ResolvedIdentity(
        account_id=account_id, account_status="active"
    )
    state, _ = _start_login(auth_context)
    other_browser = TestClient(app, base_url=ORIGIN)

    mismatched = other_browser.get(
        "/api/v1/auth/oidc/callback",
        params={"code": "synthetic-code", "state": state},
        headers={"Cookie": f"{BINDING_COOKIE}=not-the-issued-binding"},
        follow_redirects=False,
    )

    assert mismatched.status_code == 303
    assert "auth_error=1" in mismatched.headers["location"]
    assert not _has_session_cookie(mismatched)
    assert state_digest(state) in auth_context.store.transactions

    legitimate = auth_context.client.get(
        "/api/v1/auth/oidc/callback",
        params={"code": "synthetic-code", "state": state},
        follow_redirects=False,
    )
    assert legitimate.status_code == 303
    assert legitimate.headers["location"] == "/"


def test_callback_replays_are_rejected_after_success(
    auth_context: AuthContext,
) -> None:
    auth_context.store.identities[(ISSUER, "synthetic-subject-1")] = ResolvedIdentity(
        account_id=uuid4(), account_status="active"
    )
    state, _ = _start_login(auth_context)
    binding = auth_context.client.cookies.get(BINDING_COOKIE)
    assert binding is not None

    first = auth_context.client.get(
        "/api/v1/auth/oidc/callback",
        params={"code": "synthetic-code", "state": state},
        follow_redirects=False,
    )
    assert first.status_code == 303
    assert first.headers["location"] == "/"
    assert _has_session_cookie(first)
    cleared = _cookie_named(first, BINDING_COOKIE)
    assert cleared is not None
    assert "Max-Age=0" in cleared
    assert auth_context.client.cookies.get(BINDING_COOKIE) is None

    replay = TestClient(app, base_url=ORIGIN).get(
        "/api/v1/auth/oidc/callback",
        params={"code": "synthetic-code", "state": state},
        headers={"Cookie": f"{BINDING_COOKIE}={binding}"},
        follow_redirects=False,
    )
    assert replay.status_code == 303
    assert "auth_error=1" in replay.headers["location"]
    assert not _has_session_cookie(replay)
    assert state_digest(state) not in auth_context.store.transactions


def test_production_binding_cookie_is_secure_and_prefixed(
    production_context: AuthContext,
) -> None:
    response = production_context.client.get(
        "/api/v1/auth/oidc/start",
        follow_redirects=False,
    )

    cookie = _cookie_named(response, "__Secure-opspilot_oidc_binding")
    assert cookie is not None
    assert "Secure" in cookie
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert "Path=/api/v1/auth/oidc" in cookie
    assert "Domain=" not in cookie


def test_callback_rejects_provider_error_and_validation_failures(
    auth_context: AuthContext,
) -> None:
    provider_error = auth_context.client.get(
        "/api/v1/auth/oidc/callback",
        params={"error": "access_denied", "state": "anything"},
        follow_redirects=False,
    )
    assert "auth_error=1" in provider_error.headers["location"]

    state, _ = _start_login(auth_context)
    auth_context.provider.fail_token = True
    token_failure = auth_context.client.get(
        "/api/v1/auth/oidc/callback",
        params={"code": "code", "state": state},
        follow_redirects=False,
    )
    assert "auth_error=1" in token_failure.headers["location"]
    assert auth_context.store.failures

    state, _ = _start_login(auth_context)
    auth_context.provider.fail_token = False
    auth_context.provider.fail_validation = True
    validation_failure = auth_context.client.get(
        "/api/v1/auth/oidc/callback",
        params={"code": "code", "state": state},
        follow_redirects=False,
    )
    assert "auth_error=1" in validation_failure.headers["location"]
    assert not _has_session_cookie(validation_failure)
    assert _cookie_named(validation_failure, BINDING_COOKIE) is not None


def test_unknown_and_inactive_identities_fail_closed(
    auth_context: AuthContext,
) -> None:
    state, _ = _start_login(auth_context)
    unknown = auth_context.client.get(
        "/api/v1/auth/oidc/callback",
        params={"code": "code", "state": state},
        follow_redirects=False,
    )
    assert "auth_error=1" in unknown.headers["location"]
    assert not _has_session_cookie(unknown)
    assert _cookie_named(unknown, BINDING_COOKIE) is not None
    assert auth_context.store.failures

    auth_context.store.identities[(ISSUER, "synthetic-subject-1")] = ResolvedIdentity(
        account_id=uuid4(), account_status="active"
    )
    state, _ = _start_login(auth_context)
    auth_context.store.fail_session_creation = True
    inactive = auth_context.client.get(
        "/api/v1/auth/oidc/callback",
        params={"code": "code", "state": state},
        follow_redirects=False,
    )
    assert "auth_error=1" in inactive.headers["location"]
    assert not _has_session_cookie(inactive)
    assert _cookie_named(inactive, BINDING_COOKIE) is not None


def test_identity_is_resolved_only_from_verified_issuer_and_subject(
    auth_context: AuthContext,
) -> None:
    account_id = uuid4()
    auth_context.store.identities[(ISSUER, "synthetic-subject-1")] = ResolvedIdentity(
        account_id=account_id, account_status="active"
    )
    state, _ = _start_login(auth_context)
    auth_context.client.get(
        "/api/v1/auth/oidc/callback",
        params={"code": "code", "state": state},
        follow_redirects=False,
    )

    assert auth_context.provider.last_nonce is not None
    assert auth_context.provider.last_verifier is not None
    assert auth_context.store.sessions
    assert {record.account_id for record in auth_context.store.sessions.values()} == {account_id}


def test_account_and_tenant_selectors_cannot_override_verified_context(
    auth_context: AuthContext,
) -> None:
    account_a = _login(auth_context)
    organisation_a = uuid4()
    organisation_b = uuid4()
    auth_context.tenant.by_account[account_a] = [
        OrganisationMembership(
            organisation_id=organisation_a,
            membership_id=uuid4(),
            name="A",
            slug="a",
            role="owner",
        )
    ]
    auth_context.tenant.by_account[uuid4()] = [
        OrganisationMembership(
            organisation_id=organisation_b,
            membership_id=uuid4(),
            name="B",
            slug="b",
            role="owner",
        )
    ]

    response = auth_context.client.get(
        "/api/v1/me/organisations?account_id=" + str(uuid4()) + "&tenant_id=" + str(uuid4()),
        headers={
            "X-Account-Id": str(uuid4()),
            "X-Tenant-Id": str(uuid4()),
        },
    )

    assert response.status_code == 200
    assert [item["id"] for item in response.json()["items"]] == [str(organisation_a)]
    assert auth_context.tenant.requested_accounts == [account_a]


def test_another_accounts_data_is_inaccessible(auth_context: AuthContext) -> None:
    account_a = _login(auth_context)
    account_b = uuid4()
    auth_context.tenant.by_account[account_a] = [
        OrganisationMembership(
            organisation_id=uuid4(),
            membership_id=uuid4(),
            name="A only",
            slug="a-only",
            role="member",
        )
    ]
    auth_context.tenant.by_account[account_b] = [
        OrganisationMembership(
            organisation_id=uuid4(),
            membership_id=uuid4(),
            name="B only",
            slug="b-only",
            role="member",
        )
    ]

    profile_a = auth_context.client.get("/api/v1/me").json()
    assert profile_a["account_id"] == str(account_a)

    client_b = TestClient(app, base_url=ORIGIN)
    original_identity = auth_context.provider.identity
    auth_context.provider.identity = VerifiedIdentity(issuer=ISSUER, subject="synthetic-subject-1")
    auth_context.store.identities[(ISSUER, "synthetic-subject-1")] = ResolvedIdentity(
        account_id=account_b, account_status="active"
    )
    state, _ = _start_login(auth_context, client=client_b)
    callback = client_b.get(
        "/api/v1/auth/oidc/callback",
        params={"code": "code", "state": state},
        follow_redirects=False,
    )
    assert callback.status_code == 303
    auth_context.provider.identity = original_identity

    organisations_b = client_b.get("/api/v1/me/organisations").json()["items"]
    assert [item["slug"] for item in organisations_b] == ["b-only"]
    assert all(item["slug"] != "a-only" for item in organisations_b)


def test_production_cookie_flags_are_secure_and_host_prefixed(
    production_context: AuthContext,
) -> None:
    account_id = uuid4()
    production_context.store.identities[(ISSUER, "synthetic-subject-1")] = ResolvedIdentity(
        account_id=account_id, account_status="active"
    )
    state, _ = _start_login(production_context)
    response = production_context.client.get(
        "/api/v1/auth/oidc/callback",
        params={"code": "code", "state": state},
        follow_redirects=False,
    )

    cookie = _cookie_header(response)
    assert "__Host-opspilot_session=" in cookie
    assert "Secure" in cookie
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert "Path=/" in cookie
    assert "Domain=" not in cookie


def test_oidc_start_fails_closed_when_discovery_is_unavailable(
    auth_context: AuthContext,
) -> None:
    auth_context.provider.fail_discovery = True
    response = auth_context.client.get("/api/v1/auth/oidc/start", follow_redirects=False)
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "AUTH_UNAVAILABLE"


def test_no_secrets_are_returned_by_auth_responses(auth_context: AuthContext) -> None:
    account_id = _login(auth_context)
    raw_token = auth_context.client.cookies.get(COOKIE)
    assert raw_token is not None
    digest = hash_session_token(decode_session_token(raw_token)).hex()

    responses = [
        auth_context.client.get("/api/v1/auth/session"),
        auth_context.client.get("/api/v1/me"),
    ]
    for response in responses:
        assert raw_token not in response.text
        assert digest not in response.text
        payload = json.loads(response.text)
        assert "session_token" not in payload
        assert "session_digest" not in payload
        assert "id_token" not in payload
        assert "code_verifier" not in payload
    assert account_id is not None
