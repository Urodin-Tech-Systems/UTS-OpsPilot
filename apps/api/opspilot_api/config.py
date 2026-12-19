"""Environment-backed application configuration."""

import ipaddress
import socket
from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_LOCAL_HOSTNAMES = frozenset({"localhost", "127.0.0.1", "::1"})
_ENVIRONMENTS = frozenset({"development", "test", "staging", "production"})
_PLACEHOLDER_SECRET_MARKERS = ("replace-with", "local-only", "changeme", "change-me")


def _is_local_hostname(hostname: str | None) -> bool:
    """Return True for loopback spellings, not only exact canonical hosts.

    Exact membership in _LOCAL_HOSTNAMES is bypassable outside development
    by equivalent spellings that resolvers treat as local: a trailing dot
    (``localhost.``), short-form IPv4 (``127.1``) or decimal IPv4
    (``2130706433``). Normalise the trailing dot, then recognise any
    IP-literal form (canonical or inet_aton shorthand) whose address is
    loopback.
    """
    if hostname is None:
        return False
    host = hostname.lower().removesuffix(".")
    if host in _LOCAL_HOSTNAMES:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        pass
    try:
        packed = socket.inet_aton(host)
    except OSError:
        return False
    return ipaddress.ip_address(packed).is_loopback


class Settings(BaseSettings):
    """Validated runtime settings; secrets are supplied by the environment."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "UTS OpsPilot"
    app_env: str = "development"
    app_debug: bool = False
    api_v1_prefix: str = "/api/v1"
    database_url: str = Field(
        default="postgresql+psycopg://localhost/opspilot",
        repr=False,
    )
    auth_database_url: str | None = Field(default=None, repr=False)
    # SEC-001 / ADR-010 tenant isolation mode. "shared" is the non-production
    # demo/development layout (one database, GUC-keyed RLS). Production must
    # use "per_tenant_database": tenant data lives in per-tenant databases
    # reached only through the control-plane resolver (tenant_routing.py).
    tenant_isolation_mode: str = "shared"
    control_database_url: str | None = Field(default=None, repr=False)
    tenant_db_host: str = "localhost"
    tenant_db_port: int = 5432
    tenant_db_sslmode: str | None = None
    log_level: str = "INFO"

    oidc_issuer: str | None = None
    oidc_client_id: str | None = None
    oidc_client_secret: str | None = Field(default=None, repr=False)
    oidc_callback_url: str | None = None
    oidc_discovery_url: str | None = None
    oidc_scopes: str = "openid profile email"
    oidc_post_login_path: str = "/"
    # Absolute URL the identity provider returns to after RP-initiated
    # logout. Optional: when unset it is derived from the callback origin
    # plus oidc_post_login_path. Never accepted from a request.
    oidc_post_logout_url: str | None = None
    oidc_token_auth_method: Literal["client_secret_basic", "client_secret_post"] = (
        "client_secret_basic"
    )
    oidc_http_timeout_seconds: float = 10.0
    oidc_jwks_cache_seconds: int = 300
    oidc_state_secret: str | None = Field(default=None, repr=False)

    session_csrf_secret: str | None = Field(default=None, repr=False)
    session_cookie_name: str | None = None
    session_cookie_secure: bool = True
    session_cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    public_web_origin: str = "http://localhost:3000"
    trusted_origins: str | None = None
    # Optional outbound email (MVP 2C). In-app notifications are always
    # available; email outbox rows stay skipped_not_configured until an
    # SMTP host is supplied through the environment. No provider secret
    # is required by default and none is ever committed.
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_from: str | None = None
    smtp_username: str | None = None
    smtp_password: str | None = Field(default=None, repr=False)
    # MVP 2D: Fernet key encrypting outbound webhook signing secrets at
    # rest. Unset disables outbound integration creation/rotation (503);
    # never committed or logged.
    opspilot_integration_key: str | None = Field(default=None, repr=False)
    # Allow plain-HTTP outbound webhook destinations (development only
    # semantics; SSRF IP checks still apply). Default false.
    opspilot_allow_insecure_webhook_urls: bool = False

    # MVP 3.1 background worker. Bounded, validated at startup; the worker
    # process shares these settings and never accepts them from requests.
    worker_poll_interval_seconds: float = Field(default=5.0, ge=0.5, le=3600.0)
    worker_batch_size: int = Field(default=20, ge=1, le=200)
    worker_concurrency: int = Field(default=4, ge=1, le=32)
    worker_lease_seconds: int = Field(default=60, ge=10, le=3600)
    worker_shutdown_timeout_seconds: float = Field(default=30.0, ge=1.0, le=600.0)
    worker_health_file: str | None = None

    # MVP 3.3 centrally-managed platform email provider. Disabled unless
    # EMAIL_PLATFORM_PROVIDER and a matching sender address are supplied.
    # Secrets are environment-only and never returned by the API.
    email_platform_provider: str | None = None
    email_platform_sender_address: str | None = None
    email_platform_sender_name: str = "UTS OpsPilot"
    email_platform_reply_to_address: str | None = None
    email_platform_sendgrid_api_key: str | None = Field(default=None, repr=False)
    email_platform_brevo_api_key: str | None = Field(default=None, repr=False)
    email_platform_resend_api_key: str | None = Field(default=None, repr=False)
    email_platform_mailgun_api_key: str | None = Field(default=None, repr=False)
    email_platform_mailgun_domain: str | None = None
    email_platform_ses_access_key_id: str | None = Field(default=None, repr=False)
    email_platform_ses_secret_access_key: str | None = Field(default=None, repr=False)
    email_platform_ses_session_token: str | None = Field(default=None, repr=False)
    email_platform_ses_region: str = "us-east-1"
    email_platform_timeout_seconds: float = Field(default=30.0, ge=1.0, le=300.0)
    # Comma-separated account UUIDs allowed to read platform email config and
    # trigger verification. Empty means fail closed (no platform admins).
    platform_admin_account_ids: str | None = None

    @model_validator(mode="after")
    def validate_auth_configuration(self) -> "Settings":
        """Reject partial or unsafe OIDC/cookie configuration; allow auth to stay disabled."""
        environment = self.app_env.strip().lower()
        if environment not in _ENVIRONMENTS:
            raise ValueError("APP_ENV must be development, test, staging or production")
        self.app_env = environment

        oidc_values = (
            self.oidc_issuer,
            self.oidc_client_id,
            self.oidc_client_secret,
            self.oidc_callback_url,
        )
        if any(oidc_values) and not all(oidc_values):
            raise ValueError(
                "OIDC issuer, client ID, secret, and callback URL must be set together"
            )

        development = self.app_env == "development"

        if not development and self.app_debug:
            raise ValueError("APP_DEBUG must be false outside development")

        if self.oidc_issuer:
            self._validate_issuer(self.oidc_issuer, development)
            self._validate_callback_url(self.oidc_callback_url or "", development)

        if self.oidc_discovery_url:
            discovery = urlsplit(self.oidc_discovery_url)
            self._validate_absolute_url(
                discovery,
                "OIDC_DISCOVERY_URL",
                development,
                allow_path=True,
            )

        if self.oidc_post_logout_url:
            self._validate_absolute_url(
                urlsplit(self.oidc_post_logout_url),
                "OIDC_POST_LOGOUT_URL",
                development,
                allow_path=True,
            )

        for field_name, secret in (
            ("OIDC_STATE_SECRET", self.oidc_state_secret),
            ("SESSION_CSRF_SECRET", self.session_csrf_secret),
        ):
            if secret is not None and len(secret.encode("utf-8")) < 32:
                raise ValueError(f"{field_name} must contain at least 32 bytes")

        if not development:
            for field_name, secret in (
                ("OIDC_CLIENT_SECRET", self.oidc_client_secret),
                ("OIDC_STATE_SECRET", self.oidc_state_secret),
                ("SESSION_CSRF_SECRET", self.session_csrf_secret),
            ):
                if secret is None:
                    continue
                lowered = secret.lower()
                if any(marker in lowered for marker in _PLACEHOLDER_SECRET_MARKERS):
                    raise ValueError(
                        f"{field_name} still contains a placeholder value outside development"
                    )

        if (
            not development
            and self.oidc_state_secret is not None
            and self.oidc_state_secret == self.session_csrf_secret
        ):
            raise ValueError(
                "OIDC_STATE_SECRET and SESSION_CSRF_SECRET must be different outside development"
            )

        if self.oidc_enabled and not all(
            (self.auth_database_url, self.oidc_state_secret, self.session_csrf_secret)
        ):
            raise ValueError(
                "OIDC requires AUTH_DATABASE_URL, OIDC_STATE_SECRET, and SESSION_CSRF_SECRET"
            )

        mode = self.tenant_isolation_mode.strip().lower()
        if mode not in {"shared", "per_tenant_database"}:
            raise ValueError("TENANT_ISOLATION_MODE must be 'shared' or 'per_tenant_database'")
        self.tenant_isolation_mode = mode
        if not self.tenant_db_host.strip():
            raise ValueError("TENANT_DB_HOST must not be empty")
        if not (1 <= self.tenant_db_port <= 65535):
            raise ValueError("TENANT_DB_PORT must be between 1 and 65535")
        if mode == "per_tenant_database" and not self.control_database_url:
            raise ValueError(
                "CONTROL_DATABASE_URL is required when TENANT_ISOLATION_MODE=per_tenant_database"
            )
        if not development and mode != "per_tenant_database":
            # SEC-001: the shared GUC-keyed layout is not a production tenant
            # boundary. Fail closed rather than silently running it.
            raise ValueError(
                "Production requires TENANT_ISOLATION_MODE=per_tenant_database "
                "(SEC-001 / ADR-010); the shared layout is demo/development only"
            )

        scopes = self.oidc_scope_list
        if "openid" not in scopes:
            raise ValueError("OIDC_SCOPES must include the 'openid' scope")
        if any(not scope or any(ch.isspace() for ch in scope) for scope in scopes):
            raise ValueError("OIDC_SCOPES must be a space-separated list of scope tokens")

        self._validate_local_path(self.oidc_post_login_path, "OIDC_POST_LOGIN_PATH")

        origin = urlsplit(self.public_web_origin)
        self._validate_absolute_url(origin, "PUBLIC_WEB_ORIGIN", development, allow_path=False)
        if origin.path not in ("", "/") or origin.query or origin.fragment:
            raise ValueError("PUBLIC_WEB_ORIGIN must be an origin without path, query, or fragment")

        for trusted in self.trusted_origin_set:
            parsed = urlsplit(trusted)
            self._validate_absolute_url(
                parsed, "TRUSTED_ORIGINS entry", development, allow_path=False
            )
            if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
                raise ValueError(
                    "TRUSTED_ORIGINS entries must be origins without path, query, or fragment"
                )

        cookie_name = self.resolved_session_cookie_name
        if any(ch in cookie_name for ch in " \t\r\n;,=") or not cookie_name:
            raise ValueError("SESSION_COOKIE_NAME contains invalid characters")
        if self.session_cookie_samesite == "none" and not self.session_cookie_secure:
            raise ValueError("SESSION_COOKIE_SAMESITE=none requires SESSION_COOKIE_SECURE=true")

        if not development:
            if not self.session_cookie_secure:
                raise ValueError("SESSION_COOKIE_SECURE must be true outside development")
            if not cookie_name.startswith("__Host-"):
                raise ValueError(
                    "SESSION_COOKIE_NAME must use the __Host- prefix outside development"
                )

        return self

    @staticmethod
    def _validate_absolute_url(
        parsed,
        field_name: str,
        development: bool,
        *,
        allow_path: bool,
    ) -> None:
        local_http = development and parsed.scheme == "http" and _is_local_hostname(parsed.hostname)
        if parsed.scheme != "https" and not local_http:
            raise ValueError(f"{field_name} must use HTTPS outside local development")
        if not parsed.netloc:
            raise ValueError(f"{field_name} must be an absolute URL")
        if not development and _is_local_hostname(parsed.hostname):
            raise ValueError(f"{field_name} must not use a loopback hostname outside development")
        if parsed.query or parsed.fragment:
            raise ValueError(f"{field_name} must not contain a query or fragment")
        if not allow_path and parsed.path not in ("", "/"):
            raise ValueError(f"{field_name} must not contain a path")

    @classmethod
    def _validate_issuer(cls, issuer_url: str, development: bool) -> None:
        issuer = urlsplit(issuer_url)
        cls._validate_absolute_url(issuer, "OIDC_ISSUER", development, allow_path=True)
        if issuer.path.endswith("/"):
            raise ValueError("OIDC_ISSUER must not end with a slash")

    @classmethod
    def _validate_callback_url(cls, callback_url: str, development: bool) -> None:
        callback = urlsplit(callback_url)
        cls._validate_absolute_url(callback, "OIDC_CALLBACK_URL", development, allow_path=True)

    @staticmethod
    def _validate_local_path(value: str, field_name: str) -> None:
        if (
            not value
            or not value.startswith("/")
            or value.startswith("//")
            or "\\" in value
            or any(ord(ch) < 0x20 for ch in value)
            or urlsplit(value).scheme
            or urlsplit(value).netloc
        ):
            raise ValueError(f"{field_name} must be a local absolute path")

    @property
    def oidc_enabled(self) -> bool:
        """Whether all identity-provider settings needed for login are configured."""
        return all(
            (
                self.oidc_issuer,
                self.oidc_client_id,
                self.oidc_client_secret,
                self.oidc_callback_url,
            )
        )

    @property
    def oidc_scope_list(self) -> tuple[str, ...]:
        """Return configured OIDC scopes as an ordered, de-duplicated tuple."""
        seen: dict[str, None] = {}
        for scope in self.oidc_scopes.split():
            seen.setdefault(scope, None)
        return tuple(seen)

    @property
    def resolved_discovery_url(self) -> str | None:
        """Return the explicit discovery URL or derive it from the issuer."""
        if self.oidc_discovery_url:
            return self.oidc_discovery_url
        if self.oidc_issuer:
            return f"{self.oidc_issuer}/.well-known/openid-configuration"
        return None

    @property
    def resolved_oidc_post_logout_url(self) -> str | None:
        """Return the provider post-logout redirect fixed by configuration.

        The explicit ``OIDC_POST_LOGOUT_URL`` wins. Otherwise the redirect
        is the origin of the configured callback URL plus the configured
        post-login path (for example ``https://localhost:8443/``), which
        the identity provider client must register as an allowed
        post-logout redirect URI. A request can never influence this value.
        """
        if self.oidc_post_logout_url:
            return self.oidc_post_logout_url
        if self.oidc_callback_url:
            callback = urlsplit(self.oidc_callback_url)
            if callback.scheme and callback.netloc:
                return f"{callback.scheme}://{callback.netloc}{self.oidc_post_login_path}"
        return None

    @property
    def resolved_session_cookie_name(self) -> str:
        """Return the configured cookie name or a safe environment default."""
        if self.session_cookie_name:
            return self.session_cookie_name
        if self.app_env == "development":
            return "opspilot_session"
        return "__Host-opspilot_session"

    @property
    def resolved_oidc_binding_cookie_name(self) -> str:
        """Return the browser-binding cookie name.

        The ``__Secure-`` prefix requires the Secure attribute, which is enforced
        outside development. ``__Host-`` is not used because the binding cookie is
        deliberately scoped to the OIDC callback directory instead of ``Path=/``.
        """
        if self.app_env == "development":
            return "opspilot_oidc_binding"
        return "__Secure-opspilot_oidc_binding"

    @property
    def trusted_origin_set(self) -> frozenset[str]:
        """Return the exact browser origins allowed to submit unsafe requests."""
        configured = {
            value.strip().rstrip("/")
            for value in (self.trusted_origins or "").split(",")
            if value.strip()
        }
        configured.add(self.public_web_origin.rstrip("/"))
        return frozenset(configured)

    @property
    def platform_admin_account_set(self) -> frozenset[str]:
        """Account ids allowed to manage platform email configuration."""
        from uuid import UUID

        values: set[str] = set()
        for raw in (self.platform_admin_account_ids or "").split(","):
            candidate = raw.strip()
            if not candidate:
                continue
            try:
                values.add(str(UUID(candidate)))
            except ValueError:
                continue
        return frozenset(values)

    @field_validator("api_v1_prefix")
    @classmethod
    def validate_api_prefix(cls, value: str) -> str:
        """Require an absolute, normalized API prefix."""
        if not value.startswith("/") or value == "/" or value.endswith("/"):
            raise ValueError("api_v1_prefix must start with '/' and must not end with '/'")
        return value

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        normalized = value.upper()
        if normalized not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("log_level must be DEBUG, INFO, WARNING, ERROR, or CRITICAL")
        return normalized


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings instance."""
    return Settings()
