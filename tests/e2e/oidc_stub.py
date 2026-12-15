"""Deterministic, test-only OpenID Connect provider for browser E2E tests.

This process is never a production identity provider. It generates an
ephemeral RSA key at startup, serves discovery/JWKS, and issues RS256 ID tokens
for a small set of synthetic users. The synthetic user and failure mode are
selected with cookies so tests can stay deterministic without changing the
application's authorization request.

Run locally (inside the API test container or a Linux shell):

    python tests/e2e/oidc_stub.py

Environment:
    OIDC_STUB_HOST            bind host (default 0.0.0.0)
    OIDC_STUB_PORT            bind port (default 9000)
    OIDC_STUB_ISSUER          issuer string (default http://localhost:9000)
    OIDC_STUB_CLIENT_ID       expected client ID (default opspilot-e2e)
    OIDC_STUB_CLIENT_SECRET   expected client secret
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import sys
import time
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

HOST = os.getenv("OIDC_STUB_HOST", "0.0.0.0")
PORT = int(os.getenv("OIDC_STUB_PORT", "9000"))
ISSUER = os.getenv("OIDC_STUB_ISSUER", "http://localhost:9000").rstrip("/")
CLIENT_ID = os.getenv("OIDC_STUB_CLIENT_ID", "opspilot-e2e")
CLIENT_SECRET = os.getenv("OIDC_STUB_CLIENT_SECRET", "e2e-client-secret-2026")
KID = "e2e-key-1"
CODE_TTL_SECONDS = 120

USERS = {
    "E2E-USER-ACTIVE": "e2e-user-active",
    "E2E-USER-VIEWER": "e2e-user-viewer",
    "E2E-USER-NO-MEMBERSHIP": "e2e-user-no-membership",
    "E2E-USER-DISABLED": "e2e-user-disabled",
    "E2E-USER-OWNER": "e2e-user-owner",
    "E2E-USER-ADMIN": "e2e-user-admin",
}
DEFAULT_USER = "E2E-USER-ACTIVE"

_PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_CODES: dict[str, dict] = {}


def _b64url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _int_b64url(value: int) -> str:
    length = (value.bit_length() + 7) // 8
    return _b64url(value.to_bytes(length, "big"))


def _json_response(handler: BaseHTTPRequestHandler, status: int, payload: dict) -> None:
    body = json.dumps(payload).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def _redirect(handler: BaseHTTPRequestHandler, location: str) -> None:
    handler.send_response(HTTPStatus.FOUND)
    handler.send_header("Location", location)
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()


def _logout(handler: BaseHTTPRequestHandler) -> None:
    """RP-initiated logout: terminate the stub SSO session and redirect back.

    Mirrors a real provider (Keycloak): the SSO identity cookies are
    cleared, and the browser is redirected only to a loopback root URL.
    A missing/invalid id_token_hint or an unsafe post-logout target is
    rejected without clearing anything, so tests can prove the API and
    browser really performed the end-session step.
    """
    query = parse_qs(urlparse(handler.path).query)
    hint = (query.get("id_token_hint") or [None])[0]
    target = (query.get("post_logout_redirect_uri") or [None])[0]
    if not hint or not target:
        _json_response(handler, HTTPStatus.BAD_REQUEST, {"error": "invalid_request"})
        return
    try:
        parts = hint.split(".")
        payload = json.loads(base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))
    except Exception:
        _json_response(handler, HTTPStatus.BAD_REQUEST, {"error": "invalid_request"})
        return
    if payload.get("iss") != ISSUER or payload.get("sub") not in USERS.values():
        _json_response(handler, HTTPStatus.BAD_REQUEST, {"error": "invalid_request"})
        return
    parsed = urlparse(target)
    if (
        parsed.scheme not in ("http", "https")
        or parsed.hostname not in ("localhost", "127.0.0.1", "::1")
        or parsed.path != "/"
        or parsed.username
        or parsed.password
    ):
        _json_response(handler, HTTPStatus.BAD_REQUEST, {"error": "invalid_request"})
        return

    handler.send_response(HTTPStatus.FOUND)
    handler.send_header("Location", target)
    handler.send_header("Cache-Control", "no-store")
    for name in ("e2e_user", "e2e_mode"):
        handler.send_header(
            "Set-Cookie",
            f"{name}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax",
        )
    handler.end_headers()


def _cookie(handler: BaseHTTPRequestHandler, name: str) -> str | None:
    raw = handler.headers.get("Cookie")
    if not raw:
        return None
    jar = SimpleCookie()
    try:
        jar.load(raw)
    except Exception:
        return None
    morsel = jar.get(name)
    return morsel.value if morsel is not None else None


def _public_jwk() -> dict:
    numbers = _PRIVATE_KEY.public_key().public_numbers()
    return {
        "kty": "RSA",
        "use": "sig",
        "alg": "RS256",
        "kid": KID,
        "n": _int_b64url(numbers.n),
        "e": _int_b64url(numbers.e),
    }


def _sign_id_token(*, subject: str, nonce: str, mode: str) -> str:
    now = int(time.time())
    issuer = ISSUER
    audience: str | list[str] = CLIENT_ID
    expires = now + 300
    token_nonce = nonce
    if mode == "bad_nonce":
        token_nonce = f"wrong-{nonce}"
    elif mode == "bad_issuer":
        issuer = f"{ISSUER}/unexpected"
    elif mode == "bad_audience":
        audience = "unexpected-client"
    elif mode == "expired":
        expires = now - 120
        now = now - 600

    header = {"alg": "RS256", "typ": "JWT", "kid": KID}
    claims = {
        "iss": issuer,
        "aud": audience,
        "sub": subject,
        "exp": expires,
        "iat": now,
        "nonce": token_nonce,
        "preferred_username": subject,
    }
    signing_input = (
        _b64url(json.dumps(header, separators=(",", ":")).encode("utf-8"))
        + "."
        + _b64url(json.dumps(claims, separators=(",", ":")).encode("utf-8"))
    )
    signature = _PRIVATE_KEY.sign(
        signing_input.encode("ascii"), padding.PKCS1v15(), hashes.SHA256()
    )
    return f"{signing_input}.{_b64url(signature)}"


def _pkce_matches(verifier: str, challenge: str) -> bool:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return secrets.compare_digest(_b64url(digest), challenge)


def _authorize(handler: BaseHTTPRequestHandler) -> None:
    query = parse_qs(urlparse(handler.path).query)
    redirect_uri = (query.get("redirect_uri") or [None])[0]
    state = (query.get("state") or [None])[0]
    nonce = (query.get("nonce") or [None])[0]
    challenge = (query.get("code_challenge") or [None])[0]
    client_id = (query.get("client_id") or [None])[0]
    response_type = (query.get("response_type") or [None])[0]
    method = (query.get("code_challenge_method") or [None])[0]

    if not all((redirect_uri, state, nonce, challenge, client_id)):
        _json_response(handler, HTTPStatus.BAD_REQUEST, {"error": "invalid_request"})
        return
    if response_type != "code" or method != "S256" or client_id != CLIENT_ID:
        _json_response(handler, HTTPStatus.BAD_REQUEST, {"error": "invalid_request"})
        return

    user_key = _cookie(handler, "e2e_user") or DEFAULT_USER
    mode = _cookie(handler, "e2e_mode") or "ok"
    subject = USERS.get(user_key, USERS[DEFAULT_USER])

    if mode == "deny":
        _redirect(
            handler,
            f"{redirect_uri}?{urlencode({'error': 'access_denied', 'state': state})}",
        )
        return
    if mode == "bad_state":
        _redirect(
            handler,
            f"{redirect_uri}?{urlencode({'code': 'synthetic-code', 'state': 'tampered'})}",
        )
        return

    code = secrets.token_urlsafe(24)
    _CODES[code] = {
        "subject": subject,
        "nonce": nonce,
        "challenge": challenge,
        "redirect_uri": redirect_uri,
        "expires_at": time.time() + CODE_TTL_SECONDS,
        "used": False,
        "mode": mode,
    }
    _redirect(handler, f"{redirect_uri}?{urlencode({'code': code, 'state': state})}")


def _basic_auth(handler: BaseHTTPRequestHandler) -> tuple[str | None, str | None]:
    header = handler.headers.get("Authorization", "")
    if not header.lower().startswith("basic "):
        return None, None
    try:
        decoded = base64.b64decode(header.split(" ", 1)[1]).decode("utf-8")
    except Exception:
        return None, None
    client_id, _, secret = decoded.partition(":")
    return client_id, secret


def _token(handler: BaseHTTPRequestHandler) -> None:
    length = int(handler.headers.get("Content-Length", "0"))
    body = handler.rfile.read(length).decode("utf-8") if length else ""
    form = parse_qs(body)

    client_id, client_secret = _basic_auth(handler)
    if client_id is None:
        client_id = (form.get("client_id") or [None])[0]
        client_secret = (form.get("client_secret") or [None])[0]
    if client_id != CLIENT_ID or client_secret != CLIENT_SECRET:
        _json_response(handler, HTTPStatus.UNAUTHORIZED, {"error": "invalid_client"})
        return

    if (form.get("grant_type") or [None])[0] != "authorization_code":
        _json_response(handler, HTTPStatus.BAD_REQUEST, {"error": "unsupported_grant_type"})
        return

    code = (form.get("code") or [None])[0]
    verifier = (form.get("code_verifier") or [None])[0]
    redirect_uri = (form.get("redirect_uri") or [None])[0]
    record = _CODES.get(code or "")
    if (
        record is None
        or record["used"]
        or record["expires_at"] < time.time()
        or record["redirect_uri"] != redirect_uri
        or not verifier
        or not _pkce_matches(verifier, record["challenge"])
    ):
        _json_response(handler, HTTPStatus.BAD_REQUEST, {"error": "invalid_grant"})
        return

    record["used"] = True
    mode = record["mode"]
    if mode == "token_error":
        _json_response(handler, HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "server_error"})
        return

    id_token = _sign_id_token(subject=record["subject"], nonce=record["nonce"], mode=mode)
    _json_response(
        handler,
        HTTPStatus.OK,
        {
            "access_token": secrets.token_urlsafe(24),
            "token_type": "Bearer",
            "expires_in": 300,
            "id_token": id_token,
        },
    )


class Handler(BaseHTTPRequestHandler):
    server_version = "OpsPilotE2EOIDC/1.0"

    def log_message(self, fmt: str, *args) -> None:  # noqa: A003
        sys.stderr.write("oidc-stub %s\n" % (fmt % args))

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path == "/.well-known/openid-configuration":
            _json_response(
                self,
                HTTPStatus.OK,
                {
                    "issuer": ISSUER,
                    "authorization_endpoint": f"{ISSUER}/authorize",
                    "token_endpoint": f"{ISSUER}/token",
                    "end_session_endpoint": f"{ISSUER}/logout",
                    "jwks_uri": f"{ISSUER}/jwks",
                    "response_types_supported": ["code"],
                    "subject_types_supported": ["public"],
                    "id_token_signing_alg_values_supported": ["RS256"],
                    "code_challenge_methods_supported": ["S256"],
                },
            )
            return
        if path == "/jwks":
            _json_response(self, HTTPStatus.OK, {"keys": [_public_jwk()]})
            return
        if path == "/logout":
            _logout(self)
            return
        if path == "/authorize":
            _authorize(self)
            return
        if path == "/health":
            _json_response(self, HTTPStatus.OK, {"status": "ok"})
            return
        _json_response(self, HTTPStatus.NOT_FOUND, {"error": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path == "/token":
            _token(self)
            return
        _json_response(self, HTTPStatus.NOT_FOUND, {"error": "not_found"})


def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    server.daemon_threads = True
    sys.stderr.write(
        f"oidc-stub listening on {HOST}:{PORT} issuer={ISSUER} client_id={CLIENT_ID}\n"
    )
    server.serve_forever()


if __name__ == "__main__":
    main()
