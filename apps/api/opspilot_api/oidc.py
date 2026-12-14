"""Provider-neutral OpenID Connect Authorization Code + PKCE (S256) client.

The provider is selected only by configuration. This module performs discovery,
builds the authorization redirect, redeems the authorization code, and validates
the ID token against the issuer's JWKS. It never accepts an issuer, discovery
URL, or JWKS URL from a request.
"""

from __future__ import annotations

import hmac
import time
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx
from joserfc import jwt
from joserfc.jwk import KeySet
from joserfc.jwt import JWTClaimsRegistry

from .config import Settings
from .security import OidcTransactionSecrets

_LOCAL_HOSTNAMES = frozenset({"localhost", "127.0.0.1", "::1"})

# Only asymmetric signature algorithms are accepted. ``none`` and HMAC
# algorithms are rejected outright.
ALLOWED_SIGNING_ALGORITHMS = frozenset(
    {
        "RS256",
        "RS384",
        "RS512",
        "PS256",
        "PS384",
        "PS512",
        "ES256",
        "ES384",
        "ES512",
        "EdDSA",
    }
)

_DISCOVERY_CACHE_SECONDS = 300
_CLAIM_LEEWAY_SECONDS = 60
_REQUIRED_PKCE_METHOD = "S256"


class OidcError(Exception):
    """Base class for safe, non-detail-leaking OIDC failures."""


class OidcConfigurationError(OidcError):
    """The OIDC subsystem is not configured for login."""


class OidcDiscoveryError(OidcError):
    """Discovery metadata was unavailable or failed trust validation."""


class OidcTokenError(OidcError):
    """The authorization code could not be redeemed."""


class OidcValidationError(OidcError):
    """The ID token failed signature, claim, or nonce validation."""


@dataclass(frozen=True)
class ProviderMetadata:
    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    jwks_uri: str
    id_token_signing_alg_values_supported: tuple[str, ...]
    code_challenge_methods_supported: tuple[str, ...]
    end_session_endpoint: str | None = None


@dataclass(frozen=True)
class VerifiedIdentity:
    """The only identity values accepted from a validated ID token."""

    issuer: str
    subject: str


class OidcProvider:
    """A configured OIDC issuer client.

    ``http_client_factory`` exists so tests can supply an ``httpx.AsyncClient``
    backed by a controlled in-process issuer instead of a real provider.
    """

    def __init__(
        self,
        settings: Settings,
        http_client_factory: Callable[[], httpx.AsyncClient] | None = None,
    ) -> None:
        if not settings.oidc_enabled:
            raise OidcConfigurationError("OIDC login is not configured")
        assert settings.oidc_issuer is not None
        assert settings.oidc_client_id is not None
        assert settings.oidc_client_secret is not None
        assert settings.oidc_callback_url is not None

        self.issuer = settings.oidc_issuer.rstrip("/")
        self.client_id = settings.oidc_client_id
        self._client_secret = settings.oidc_client_secret
        self.redirect_uri = settings.oidc_callback_url
        self.post_logout_redirect_uri = settings.resolved_oidc_post_logout_url
        self.scopes = settings.oidc_scope_list
        self.discovery_url = settings.resolved_discovery_url
        self.token_auth_method = settings.oidc_token_auth_method
        self.jwks_cache_seconds = settings.oidc_jwks_cache_seconds
        self._allow_local_http = settings.app_env == "development"

        timeout = settings.oidc_http_timeout_seconds
        self._client_factory = http_client_factory or (
            lambda: httpx.AsyncClient(timeout=timeout, follow_redirects=False)
        )

        self._metadata: ProviderMetadata | None = None
        self._metadata_fetched_at = 0.0
        self._jwks: dict | None = None
        self._jwks_fetched_at = 0.0

    async def discover(self, *, force: bool = False) -> ProviderMetadata:
        """Fetch and validate issuer discovery metadata."""
        now = time.monotonic()
        if (
            not force
            and self._metadata is not None
            and now - self._metadata_fetched_at < _DISCOVERY_CACHE_SECONDS
        ):
            return self._metadata

        if not self.discovery_url:
            raise OidcDiscoveryError("OIDC discovery is not configured")
        document = await self._get_json(self.discovery_url)

        if document.get("issuer") != self.issuer:
            raise OidcDiscoveryError("discovery issuer does not match configuration")

        authorization_endpoint = document.get("authorization_endpoint")
        token_endpoint = document.get("token_endpoint")
        jwks_uri = document.get("jwks_uri")
        for name, value in (
            ("authorization_endpoint", authorization_endpoint),
            ("token_endpoint", token_endpoint),
            ("jwks_uri", jwks_uri),
        ):
            if not isinstance(value, str):
                raise OidcDiscoveryError(f"discovery metadata is missing {name}")
            self._validate_endpoint(value, name)

        supported = document.get("id_token_signing_alg_values_supported")
        if not isinstance(supported, list):
            raise OidcDiscoveryError(
                "discovery metadata is missing id_token_signing_alg_values_supported"
            )
        permitted = tuple(
            algorithm
            for algorithm in supported
            if isinstance(algorithm, str) and algorithm in ALLOWED_SIGNING_ALGORITHMS
        )
        if not permitted:
            raise OidcDiscoveryError("issuer offers no permitted signing algorithm")

        # OpsPilot always sends a PKCE S256 challenge. A provider that does not
        # advertise S256 cannot be trusted to honour it, and downgrading to
        # ``plain`` would defeat the protection, so discovery fails closed.
        advertised_methods = document.get("code_challenge_methods_supported")
        if not isinstance(advertised_methods, list) or not advertised_methods:
            raise OidcDiscoveryError("discovery metadata does not advertise PKCE S256 support")
        if not all(isinstance(method, str) for method in advertised_methods):
            raise OidcDiscoveryError("discovery metadata contains malformed PKCE methods")
        if _REQUIRED_PKCE_METHOD not in advertised_methods:
            raise OidcDiscoveryError("issuer does not advertise PKCE S256 support")

        # RP-initiated logout is optional at the provider boundary: an
        # issuer that does not advertise an end-session endpoint simply
        # yields logout_url=None and the local session still ends. When an
        # endpoint is advertised it must be a safe absolute URL; malformed
        # metadata fails discovery closed rather than being trusted.
        end_session_endpoint = document.get("end_session_endpoint")
        if end_session_endpoint is not None:
            if not isinstance(end_session_endpoint, str):
                raise OidcDiscoveryError("discovery metadata has a malformed end_session_endpoint")
            self._validate_endpoint(end_session_endpoint, "end_session_endpoint")

        metadata = ProviderMetadata(
            issuer=self.issuer,
            authorization_endpoint=authorization_endpoint,
            token_endpoint=token_endpoint,
            jwks_uri=jwks_uri,
            id_token_signing_alg_values_supported=permitted,
            code_challenge_methods_supported=tuple(advertised_methods),
            end_session_endpoint=end_session_endpoint,
        )
        self._metadata = metadata
        self._metadata_fetched_at = now
        return metadata

    def build_authorization_url(
        self,
        metadata: ProviderMetadata,
        transaction: OidcTransactionSecrets,
    ) -> str:
        """Build the redirect URL for the configured trusted issuer."""
        if _REQUIRED_PKCE_METHOD not in metadata.code_challenge_methods_supported:
            # Defence in depth: never emit an authorization request for metadata
            # that was not validated for S256 support.
            raise OidcDiscoveryError("issuer does not advertise PKCE S256 support")
        parts = urlsplit(metadata.authorization_endpoint)
        query = dict(parse_qsl(parts.query, keep_blank_values=True))
        query.update(
            {
                "response_type": "code",
                "client_id": self.client_id,
                "redirect_uri": self.redirect_uri,
                "scope": " ".join(self.scopes),
                "state": transaction.state,
                "nonce": transaction.nonce,
                "code_challenge": transaction.code_challenge,
                "code_challenge_method": "S256",
                # Sign-in is always an explicit browser action in OpsPilot.
                # Forcing a fresh authentication prevents a surviving IdP
                # SSO session from silently resuming the previous identity
                # (defence in depth; RP-initiated logout remains the primary
                # mechanism and terminates the SSO session itself).
                "prompt": "login",
            }
        )
        return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))

    def build_end_session_url(
        self,
        metadata: ProviderMetadata,
        id_token_hint: str,
        post_logout_redirect_uri: str | None,
    ) -> str:
        """Build a standards-compliant RP-initiated logout redirect URL.

        ``post_logout_redirect_uri`` must be exactly the value fixed by
        server configuration and registered with the provider client; any
        other value is rejected rather than becoming an open redirect.
        The endpoint is taken only from validated discovery metadata.
        """
        if not metadata.end_session_endpoint:
            raise OidcError("issuer does not advertise an end-session endpoint")
        if not id_token_hint or len(id_token_hint) > 16384 or not id_token_hint.isascii():
            raise OidcError("ID token hint is missing or malformed")
        if post_logout_redirect_uri != self.post_logout_redirect_uri:
            raise OidcError("post-logout redirect URI is not the configured URI")
        self._validate_endpoint(metadata.end_session_endpoint, "end_session_endpoint")
        parts = urlsplit(metadata.end_session_endpoint)
        query = dict(parse_qsl(parts.query, keep_blank_values=True))
        query.update(
            {
                "id_token_hint": id_token_hint,
                "post_logout_redirect_uri": post_logout_redirect_uri,
            }
        )
        return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))

    async def exchange_code(
        self,
        metadata: ProviderMetadata,
        code: str,
        code_verifier: str,
    ) -> str:
        """Redeem the authorization code and return the raw ID token."""
        form = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": self.redirect_uri,
            "client_id": self.client_id,
            "code_verifier": code_verifier,
        }
        auth: httpx.Auth | None = None
        if self.token_auth_method == "client_secret_basic":
            auth = httpx.BasicAuth(self.client_id, self._client_secret)
        else:
            form["client_secret"] = self._client_secret

        try:
            async with self._client_factory() as client:
                response = await client.post(
                    metadata.token_endpoint,
                    data=form,
                    headers={"Accept": "application/json"},
                    auth=auth,
                )
        except httpx.HTTPError as error:
            raise OidcTokenError("token endpoint was unavailable") from error

        if response.status_code != 200:
            raise OidcTokenError("token endpoint rejected the authorization code")

        try:
            payload = response.json()
        except ValueError as error:
            raise OidcTokenError("token endpoint returned an invalid response") from error
        if not isinstance(payload, dict):
            raise OidcTokenError("token endpoint returned an invalid response")

        token_type = payload.get("token_type")
        if token_type is not None and str(token_type).lower() != "bearer":
            raise OidcTokenError("token endpoint returned an unsupported token type")

        id_token = payload.get("id_token")
        if not isinstance(id_token, str) or not id_token:
            raise OidcTokenError("token endpoint did not return an ID token")
        return id_token

    async def validate_id_token(
        self,
        metadata: ProviderMetadata,
        id_token: str,
        expected_nonce: str,
    ) -> VerifiedIdentity:
        """Validate signature, issuer, audience, time, and nonce."""
        key_set = await self._load_key_set()
        try:
            token = jwt.decode(
                id_token,
                key_set,
                algorithms=list(metadata.id_token_signing_alg_values_supported),
            )
        except Exception:
            # A signing key may have rotated since the cached JWKS was fetched.
            key_set = await self._load_key_set(force=True)
            try:
                token = jwt.decode(
                    id_token,
                    key_set,
                    algorithms=list(metadata.id_token_signing_alg_values_supported),
                )
            except Exception as error:
                raise OidcValidationError("ID token signature validation failed") from error

        claims = token.claims
        registry = JWTClaimsRegistry(
            iss={"essential": True, "value": self.issuer},
            aud={"essential": True, "value": self.client_id},
            exp={"essential": True},
            iat={"essential": True},
            leeway=_CLAIM_LEEWAY_SECONDS,
        )
        try:
            registry.validate(claims)
        except Exception as error:
            raise OidcValidationError("ID token claim validation failed") from error

        audience = claims.get("aud")
        if isinstance(audience, list) and len(audience) > 1:
            if claims.get("azp") != self.client_id:
                raise OidcValidationError("ID token authorized party is invalid")
        elif "azp" in claims and claims["azp"] != self.client_id:
            raise OidcValidationError("ID token authorized party is invalid")

        subject = claims.get("sub")
        if not isinstance(subject, str) or not subject:
            raise OidcValidationError("ID token subject is missing")

        nonce = claims.get("nonce")
        # hmac.compare_digest raises TypeError for non-ASCII str arguments.
        # Reject a non-ASCII nonce claim before comparing, so a malformed
        # signed token fails closed as OidcValidationError instead of a 500
        # (same guard as verify_csrf_token in security.py).
        if (
            not isinstance(nonce, str)
            or not nonce.isascii()
            or not hmac.compare_digest(nonce, expected_nonce)
        ):
            raise OidcValidationError("ID token nonce is invalid")

        issuer = claims.get("iss")
        if issuer != self.issuer:
            raise OidcValidationError("ID token issuer is invalid")

        return VerifiedIdentity(issuer=issuer, subject=subject)

    async def _load_key_set(self, *, force: bool = False) -> KeySet:
        now = time.monotonic()
        if (
            not force
            and self._jwks is not None
            and now - self._jwks_fetched_at < self.jwks_cache_seconds
        ):
            document = self._jwks
        else:
            metadata = await self.discover()
            document = await self._get_json(metadata.jwks_uri)
            keys = document.get("keys")
            if not isinstance(keys, list) or not keys:
                raise OidcDiscoveryError("issuer JWKS is empty")
            self._jwks = document
            self._jwks_fetched_at = now
        try:
            return KeySet.import_key_set(document)
        except Exception as error:
            raise OidcDiscoveryError("issuer JWKS is invalid") from error

    async def _get_json(self, url: str) -> dict:
        try:
            async with self._client_factory() as client:
                response = await client.get(url, headers={"Accept": "application/json"})
        except httpx.HTTPError as error:
            raise OidcDiscoveryError("issuer metadata was unavailable") from error
        if response.status_code != 200:
            raise OidcDiscoveryError("issuer metadata request failed")
        try:
            document = response.json()
        except ValueError as error:
            raise OidcDiscoveryError("issuer metadata was not JSON") from error
        if not isinstance(document, dict):
            raise OidcDiscoveryError("issuer metadata was not an object")
        return document

    def _validate_endpoint(self, value: str, name: str) -> None:
        parsed = urlsplit(value)
        local_http = (
            self._allow_local_http
            and parsed.scheme == "http"
            and parsed.hostname in _LOCAL_HOSTNAMES
        )
        if parsed.scheme != "https" and not local_http:
            raise OidcDiscoveryError(f"{name} must use HTTPS")
        if not parsed.netloc or parsed.username or parsed.password or parsed.fragment:
            raise OidcDiscoveryError(f"{name} is not a safe absolute URL")
