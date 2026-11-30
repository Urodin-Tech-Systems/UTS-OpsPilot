"""Authentication security primitives shared by the OIDC and session boundary.

Nothing here stores secrets. Session tokens exist only in the browser cookie and
in memory for the duration of a request; PostgreSQL stores only a SHA-256
digest. The CSRF token is derived from the session token and a server secret, so
it is session-bound and never requires a second database row.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlsplit

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .config import Settings

SESSION_TOKEN_BYTES = 32
SESSION_COOKIE_PATH = "/"
_MAX_SESSION_AGE_SECONDS = 12 * 60 * 60
_CSRF_CONTEXT = b"opspilot-csrf-v1:"
_PKCE_KEY_INFO = b"opspilot-oidc-pkce-v1"
_PKCE_AAD = b"opspilot-oidc-pkce"
_AES_GCM_NONCE_BYTES = 12


@dataclass(frozen=True)
class OidcTransactionSecrets:
    """One-time OIDC login material generated before redirecting to the issuer."""

    state: str
    nonce: str
    code_verifier: str
    code_challenge: str


def generate_session_token() -> bytes:
    """Return a 256-bit opaque session token."""
    return secrets.token_bytes(SESSION_TOKEN_BYTES)


def encode_session_token(token: bytes) -> str:
    """Encode raw token bytes as an unpadded base64url cookie value."""
    return base64.urlsafe_b64encode(token).rstrip(b"=").decode("ascii")


def decode_session_token(value: str | None) -> bytes | None:
    """Decode a cookie value, rejecting malformed or non-canonical tokens."""
    if not value or len(value) > 128:
        return None
    padded = value + "=" * (-len(value) % 4)
    try:
        raw = base64.urlsafe_b64decode(padded.encode("ascii"))
    except (ValueError, UnicodeEncodeError):
        return None
    if len(raw) != SESSION_TOKEN_BYTES:
        return None
    if encode_session_token(raw) != value:
        return None
    return raw


def hash_session_token(token: bytes) -> bytes:
    """Return the 32-byte digest PostgreSQL stores instead of the raw token."""
    return hashlib.sha256(token).digest()


def derive_csrf_token(secret: str, session_token: bytes) -> str:
    """Derive a session-bound CSRF synchronizer token."""
    mac = hmac.new(
        secret.encode("utf-8"),
        _CSRF_CONTEXT + session_token,
        hashlib.sha256,
    ).digest()
    return base64.urlsafe_b64encode(mac).rstrip(b"=").decode("ascii")


def verify_csrf_token(secret: str, session_token: bytes, provided: str | None) -> bool:
    """Compare a submitted CSRF token in constant time."""
    if not provided:
        return False
    expected = derive_csrf_token(secret, session_token)
    return hmac.compare_digest(expected, provided)


def generate_oidc_transaction() -> OidcTransactionSecrets:
    """Generate state, nonce, and PKCE S256 verifier/challenge values."""
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    code_verifier = secrets.token_urlsafe(64)
    code_challenge = compute_pkce_challenge(code_verifier)
    return OidcTransactionSecrets(
        state=state,
        nonce=nonce,
        code_verifier=code_verifier,
        code_challenge=code_challenge,
    )


def compute_pkce_challenge(code_verifier: str) -> str:
    """Return the RFC 7636 S256 challenge for a verifier."""
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def state_digest(state: str) -> bytes:
    """Return the digest persisted for an OIDC state value."""
    return hashlib.sha256(state.encode("ascii")).digest()


def _pkce_key(secret: str) -> bytes:
    return HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=None,
        info=_PKCE_KEY_INFO,
    ).derive(secret.encode("utf-8"))


def encrypt_code_verifier(secret: str, code_verifier: str) -> bytes:
    """Encrypt a PKCE verifier for short-lived database storage (AES-256-GCM)."""
    nonce = secrets.token_bytes(_AES_GCM_NONCE_BYTES)
    ciphertext = AESGCM(_pkce_key(secret)).encrypt(
        nonce, code_verifier.encode("ascii"), _PKCE_AAD
    )
    return nonce + ciphertext


def decrypt_code_verifier(secret: str, stored: bytes) -> str:
    """Decrypt and authenticate a stored PKCE verifier.

    Raises ``ValueError`` for a truncated, tampered, or wrong-key value.
    """
    if len(stored) <= _AES_GCM_NONCE_BYTES:
        raise ValueError("invalid verifier ciphertext")
    nonce = stored[:_AES_GCM_NONCE_BYTES]
    ciphertext = stored[_AES_GCM_NONCE_BYTES:]
    try:
        plaintext = AESGCM(_pkce_key(secret)).decrypt(nonce, ciphertext, _PKCE_AAD)
    except InvalidTag as error:
        raise ValueError("invalid verifier ciphertext") from error
    try:
        return plaintext.decode("ascii")
    except UnicodeDecodeError as error:
        raise ValueError("invalid verifier ciphertext") from error


def safe_return_path(candidate: str | None, default: str) -> str:
    """Return a strictly local absolute path, never an open redirect.

    The post-login destination is configuration, not request data. A caller
    supplied value is accepted only if it is a local absolute path with no
    scheme, authority, backslash, control characters, or protocol-relative form.
    """
    if candidate is None:
        return default
    parsed = urlsplit(candidate)
    if (
        not candidate.startswith("/")
        or candidate.startswith("//")
        or "\\" in candidate
        or any(ord(ch) < 0x20 for ch in candidate)
        or parsed.scheme
        or parsed.netloc
        or len(candidate) > 2048
    ):
        return default
    return candidate


def is_trusted_origin(origin: str | None, trusted_origins: frozenset[str]) -> bool:
    """Return whether an Origin header exactly matches a configured origin."""
    if not origin:
        return False
    return origin.rstrip("/") in trusted_origins


def session_cookie_max_age(
    absolute_expires_at: datetime,
    *,
    now: datetime | None = None,
) -> int:
    """Return a cookie lifetime bounded by the database absolute expiry."""
    current = now or datetime.now(UTC)
    if absolute_expires_at.tzinfo is None:
        absolute_expires_at = absolute_expires_at.replace(tzinfo=UTC)
    remaining = int((absolute_expires_at - current).total_seconds())
    return max(0, min(remaining, _MAX_SESSION_AGE_SECONDS))


def set_session_cookie(
    response,
    settings: Settings,
    token_value: str,
    absolute_expires_at: datetime,
) -> None:
    """Set the host-only, HttpOnly session cookie."""
    response.set_cookie(
        key=settings.resolved_session_cookie_name,
        value=token_value,
        max_age=session_cookie_max_age(absolute_expires_at),
        path=SESSION_COOKIE_PATH,
        secure=settings.session_cookie_secure,
        httponly=True,
        samesite=settings.session_cookie_samesite,
    )


def clear_session_cookie(response, settings: Settings) -> None:
    """Expire the session cookie using the same attributes it was set with."""
    response.delete_cookie(
        key=settings.resolved_session_cookie_name,
        path=SESSION_COOKIE_PATH,
        secure=settings.session_cookie_secure,
        httponly=True,
        samesite=settings.session_cookie_samesite,
    )
