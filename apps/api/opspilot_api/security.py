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
_MAX_CSRF_TOKEN_LENGTH = 128
_MAX_OIDC_TRANSACTION_VALUE_LENGTH = 256
_CSRF_CONTEXT = b"opspilot-csrf-v1:"
_PKCE_KEY_INFO = b"opspilot-oidc-pkce-v1"
_PKCE_AAD = b"opspilot-oidc-pkce"
_ID_TOKEN_KEY_INFO = b"opspilot-oidc-id-token-v1"
_ID_TOKEN_AAD = b"opspilot-oidc-id-token"
_AES_GCM_NONCE_BYTES = 12
_OIDC_BINDING_MAX_AGE_SECONDS = 10 * 60


@dataclass(frozen=True)
class OidcTransactionSecrets:
    """One-time OIDC login material generated before redirecting to the issuer.

    ``binding`` is never sent to the identity provider. It is returned to the
    initiating browser as a short-lived cookie and only its digest is stored with
    the transaction, so a callback URL replayed into another browser cannot
    consume the transaction.
    """

    state: str
    nonce: str
    code_verifier: str
    code_challenge: str
    binding: str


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
    """Compare a submitted CSRF token in constant time.

    A browser or proxy can supply an obsolete, oversized or non-ASCII header.
    Reject it before ``hmac.compare_digest``, which raises ``TypeError`` for
    non-ASCII text, so malformed input fails closed as a 403 instead of a 500.
    """
    if not provided or len(provided) > _MAX_CSRF_TOKEN_LENGTH or not provided.isascii():
        return False
    expected = derive_csrf_token(secret, session_token)
    return hmac.compare_digest(expected, provided)


def generate_oidc_transaction() -> OidcTransactionSecrets:
    """Generate state, nonce, PKCE S256 values, and a browser-binding value."""
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    code_verifier = secrets.token_urlsafe(64)
    code_challenge = compute_pkce_challenge(code_verifier)
    binding = secrets.token_urlsafe(32)
    return OidcTransactionSecrets(
        state=state,
        nonce=nonce,
        code_verifier=code_verifier,
        code_challenge=code_challenge,
        binding=binding,
    )


def compute_pkce_challenge(code_verifier: str) -> str:
    """Return the RFC 7636 S256 challenge for a verifier."""
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def state_digest(state: str) -> bytes:
    """Return the digest persisted for an OIDC state value."""
    return hashlib.sha256(state.encode("ascii")).digest()


def binding_digest(binding: str) -> bytes:
    """Return the digest persisted for a browser-binding cookie value."""
    return hashlib.sha256(binding.encode("ascii")).digest()


def is_well_formed_oidc_value(value: str | None) -> bool:
    """Return whether a callback ``state`` or binding value is safe to digest.

    Both values are generated by this service as URL-safe ASCII and are only
    ever compared by digest. Reject empty, oversized, non-printable or non-ASCII
    input before hashing so a malformed callback fails closed instead of raising
    ``UnicodeEncodeError``.
    """
    if not value or len(value) > _MAX_OIDC_TRANSACTION_VALUE_LENGTH:
        return False
    return value.isascii() and value.isprintable()


def oidc_binding_cookie_path(settings: Settings) -> str:
    """Return the narrowest cookie path that still reaches the configured callback.

    The binding cookie only has to accompany the start/callback requests. Deriving
    the path from ``OIDC_CALLBACK_URL`` keeps it correct whether the callback is
    reached directly at the API or through the Next.js proxy.
    """
    callback_path = urlsplit(settings.oidc_callback_url or "").path or "/"
    directory = callback_path.rsplit("/", 1)[0] or "/"
    return directory if directory.startswith("/") else f"/{directory}"


def _aes_key(secret: str, info: bytes) -> bytes:
    return HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=None,
        info=info,
    ).derive(secret.encode("utf-8"))


def _pkce_key(secret: str) -> bytes:
    return _aes_key(secret, _PKCE_KEY_INFO)


def encrypt_code_verifier(secret: str, code_verifier: str) -> bytes:
    """Encrypt a PKCE verifier for short-lived database storage (AES-256-GCM)."""
    nonce = secrets.token_bytes(_AES_GCM_NONCE_BYTES)
    ciphertext = AESGCM(_pkce_key(secret)).encrypt(nonce, code_verifier.encode("ascii"), _PKCE_AAD)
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


def encrypt_id_token(secret: str, id_token: str) -> bytes:
    """Encrypt a validated ID token for server-side RP-logout hint storage.

    The raw ID token is a logout hint only: it is never sent to the browser,
    never returned by an API response, and is cleared when the session is
    revoked. A distinct HKDF info/AAD pair keeps this ciphertext domain
    separate from PKCE verifier ciphertext encrypted under the same secret.
    """
    nonce = secrets.token_bytes(_AES_GCM_NONCE_BYTES)
    return nonce + AESGCM(_aes_key(secret, _ID_TOKEN_KEY_INFO)).encrypt(
        nonce, id_token.encode("utf-8"), _ID_TOKEN_AAD
    )


def decrypt_id_token(secret: str, stored: bytes) -> str:
    """Decrypt a stored ID-token hint. Raises ``ValueError`` if invalid."""
    if len(stored) <= _AES_GCM_NONCE_BYTES:
        raise ValueError("invalid id token ciphertext")
    nonce = stored[:_AES_GCM_NONCE_BYTES]
    ciphertext = stored[_AES_GCM_NONCE_BYTES:]
    try:
        plaintext = AESGCM(_aes_key(secret, _ID_TOKEN_KEY_INFO)).decrypt(
            nonce, ciphertext, _ID_TOKEN_AAD
        )
    except InvalidTag as error:
        raise ValueError("invalid id token ciphertext") from error
    try:
        return plaintext.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ValueError("invalid id token ciphertext") from error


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


def oidc_binding_cookie_max_age(
    expires_at: datetime,
    *,
    now: datetime | None = None,
) -> int:
    """Return a cookie lifetime bounded by the database transaction expiry."""
    current = now or datetime.now(UTC)
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    remaining = int((expires_at - current).total_seconds())
    return max(0, min(remaining, _OIDC_BINDING_MAX_AGE_SECONDS))


def set_oidc_binding_cookie(
    response,
    settings: Settings,
    binding: str,
    expires_at: datetime,
) -> None:
    """Set the short-lived browser-binding cookie for an OIDC transaction.

    ``SameSite=Lax`` is required because the identity provider returns to the
    callback with a cross-site top-level GET. The cookie is host-only, HttpOnly,
    scoped to the callback directory, and ``Secure`` whenever the session cookie
    is secure. A ``__Secure-`` name is used outside development.
    """
    response.set_cookie(
        key=settings.resolved_oidc_binding_cookie_name,
        value=binding,
        max_age=oidc_binding_cookie_max_age(expires_at),
        path=oidc_binding_cookie_path(settings),
        secure=settings.session_cookie_secure,
        httponly=True,
        samesite="lax",
    )


def clear_oidc_binding_cookie(response, settings: Settings) -> None:
    """Expire the browser-binding cookie after a transaction is consumed."""
    response.delete_cookie(
        key=settings.resolved_oidc_binding_cookie_name,
        path=oidc_binding_cookie_path(settings),
        secure=settings.session_cookie_secure,
        httponly=True,
        samesite="lax",
    )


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
