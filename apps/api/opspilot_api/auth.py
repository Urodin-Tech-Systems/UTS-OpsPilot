"""OIDC login, session, and logout endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import uuid4

import structlog
from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

from .auth_store import AuthStore
from .config import Settings
from .dependencies import (
    AuthStoreDep,
    OidcProviderDep,
    OptionalPrincipalDep,
    RequiredPrincipalDep,
    SettingsDep,
    require_csrf,
    validate_origin,
)
from .oidc import OidcError
from .security import (
    binding_digest,
    clear_oidc_binding_cookie,
    clear_session_cookie,
    decrypt_code_verifier,
    decrypt_id_token,
    derive_csrf_token,
    encode_session_token,
    encrypt_code_verifier,
    encrypt_id_token,
    generate_oidc_transaction,
    generate_session_token,
    hash_session_token,
    is_well_formed_oidc_value,
    safe_return_path,
    set_oidc_binding_cookie,
    set_session_cookie,
    state_digest,
)

router = APIRouter(prefix="/auth", tags=["auth"])
logger = structlog.get_logger(__name__)


class SessionResponse(BaseModel):
    authenticated: bool
    account_id: str | None = None
    csrf_token: str | None = None
    expires_at: datetime | None = None
    idle_expires_at: datetime | None = None


class LogoutResponse(BaseModel):
    status: Literal["signed_out"]
    # Identity-provider end-session URL (RP-initiated logout) built only
    # from validated discovery metadata and server configuration. ``None``
    # when the provider advertises no end-session endpoint, no hint was
    # stored for this session, or OIDC is not configured: the OpsPilot
    # session is still revoked and the browser returns to the public page.
    logout_url: str | None = None


def _failure_redirect(settings: Settings) -> RedirectResponse:
    path = safe_return_path(settings.oidc_post_login_path, "/")
    parts = urlsplit(path)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query["auth_error"] = "1"
    location = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))
    return RedirectResponse(
        location,
        status_code=status.HTTP_303_SEE_OTHER,
        headers={"Cache-Control": "no-store"},
    )


def _record_failure(store: AuthStore, request_id, reason_code: str) -> None:
    try:
        store.record_login_failure(request_id=request_id, reason_code=reason_code)
    except SQLAlchemyError:
        logger.warning("login_failure_audit_failed", reason_code=reason_code)


@router.get("/oidc/start")
async def oidc_start(
    settings: SettingsDep,
    provider: OidcProviderDep,
    store: AuthStoreDep,
) -> RedirectResponse:
    """Create a one-time login transaction and redirect to the trusted issuer."""
    try:
        metadata = await provider.discover()
    except OidcError:
        logger.warning("oidc_discovery_failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "AUTH_UNAVAILABLE"},
        ) from None

    transaction = generate_oidc_transaction()
    return_path = safe_return_path(None, settings.oidc_post_login_path)
    request_id = uuid4()

    try:
        authorization_url = provider.build_authorization_url(metadata, transaction)
    except OidcError:
        logger.warning("oidc_authorization_url_failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "AUTH_UNAVAILABLE"},
        ) from None

    try:
        created = store.create_oidc_transaction(
            state_digest=state_digest(transaction.state),
            binding_digest=binding_digest(transaction.binding),
            nonce=transaction.nonce,
            code_verifier_ciphertext=encrypt_code_verifier(
                settings.oidc_state_secret, transaction.code_verifier
            ),
            return_path=return_path,
            request_id=request_id,
        )
    except SQLAlchemyError:
        logger.warning("oidc_transaction_store_failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "AUTH_UNAVAILABLE"},
        ) from None

    if created is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "AUTH_UNAVAILABLE"},
        )

    response = RedirectResponse(
        authorization_url,
        status_code=status.HTTP_302_FOUND,
        headers={"Cache-Control": "no-store"},
    )
    set_oidc_binding_cookie(
        response,
        settings,
        transaction.binding,
        created.expires_at,
    )
    return response


def _consumed_failure(settings: Settings) -> RedirectResponse:
    """Build a failure response and expire the now-consumed binding cookie."""
    response = _failure_redirect(settings)
    clear_oidc_binding_cookie(response, settings)
    return response


@router.get("/oidc/callback")
async def oidc_callback(
    request: Request,
    settings: SettingsDep,
    provider: OidcProviderDep,
    store: AuthStoreDep,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    """Consume the login transaction, validate the response, and start a session.

    The transaction is consumed only when the callback carries both the issued
    ``state`` and the browser-binding cookie created in the same browser. A
    callback replayed into a different browser has no matching cookie, so it is
    rejected without consuming the legitimate transaction.
    """
    if error is not None or not code or not state:
        logger.info("oidc_callback_rejected", reason="missing_or_error")
        return _failure_redirect(settings)

    binding = request.cookies.get(settings.resolved_oidc_binding_cookie_name)
    if not is_well_formed_oidc_value(state) or not is_well_formed_oidc_value(binding):
        # Never hash request text that is not a bounded ASCII transaction value.
        logger.info("oidc_callback_rejected", reason="malformed_transaction_value")
        return _failure_redirect(settings)

    try:
        record = store.consume_oidc_transaction(
            state_digest(state),
            binding_digest(binding),
        )
    except SQLAlchemyError:
        logger.warning("oidc_transaction_consume_failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "AUTH_UNAVAILABLE"},
        ) from None

    if record is None:
        logger.info(
            "oidc_callback_rejected",
            reason="invalid_replayed_expired_or_mismatched_state",
        )
        return _failure_redirect(settings)

    try:
        code_verifier = decrypt_code_verifier(
            settings.oidc_state_secret, record.code_verifier_ciphertext
        )
    except ValueError:
        _record_failure(store, record.request_id, "oidc_transaction_invalid")
        return _consumed_failure(settings)

    try:
        metadata = await provider.discover()
        id_token = await provider.exchange_code(metadata, code, code_verifier)
        identity = await provider.validate_id_token(metadata, id_token, record.nonce)
    except OidcError:
        logger.info("oidc_callback_rejected", reason="token_validation_failed")
        _record_failure(store, record.request_id, "oidc_validation_failed")
        return _consumed_failure(settings)

    try:
        resolved = store.resolve_identity(identity.issuer, identity.subject)
    except SQLAlchemyError:
        logger.warning("identity_resolution_failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "AUTH_UNAVAILABLE"},
        ) from None

    if resolved is None:
        logger.info("oidc_callback_rejected", reason="identity_not_provisioned")
        _record_failure(store, record.request_id, "identity_not_provisioned")
        return _consumed_failure(settings)

    session_token = generate_session_token()
    # Retain only an encrypted copy of the validated ID token, bound to
    # this server-side session, so logout can present it as id_token_hint.
    # Oversized tokens are not stored (logout then falls back safely).
    id_token_ciphertext: bytes | None = None
    if len(id_token.encode("utf-8")) <= 8192:
        id_token_ciphertext = encrypt_id_token(settings.oidc_state_secret, id_token)
    try:
        session = store.create_session(
            issuer=identity.issuer,
            subject=identity.subject,
            session_digest=hash_session_token(session_token),
            request_id=record.request_id,
            id_token_ciphertext=id_token_ciphertext,
        )
    except SQLAlchemyError:
        logger.warning("session_creation_failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "AUTH_UNAVAILABLE"},
        ) from None

    if session is None:
        logger.info("oidc_callback_rejected", reason="session_not_created")
        return _consumed_failure(settings)

    response = RedirectResponse(
        safe_return_path(record.return_path, settings.oidc_post_login_path),
        status_code=status.HTTP_303_SEE_OTHER,
        headers={"Cache-Control": "no-store"},
    )
    set_session_cookie(
        response,
        settings,
        encode_session_token(session_token),
        session.absolute_expires_at,
    )
    clear_oidc_binding_cookie(response, settings)
    return response


@router.get("/session", response_model=SessionResponse)
def current_session(principal: OptionalPrincipalDep, response: Response) -> SessionResponse:
    """Report session state and return the CSRF token for unsafe requests."""
    response.headers["Cache-Control"] = "no-store"
    if principal is None:
        return SessionResponse(authenticated=False)
    return SessionResponse(
        authenticated=True,
        account_id=str(principal.account_id),
        csrf_token=principal.csrf_token,
        expires_at=principal.absolute_expires_at,
        idle_expires_at=principal.idle_expires_at,
    )


@router.post("/renew", response_model=SessionResponse)
def renew_session(
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: AuthStoreDep,
) -> SessionResponse:
    """Rotate the current opaque session and issue a fresh session-bound CSRF token.

    The database rotates the digest under a row lock, revokes the old digest and
    preserves the original absolute expiry. A concurrent or replayed renewal
    returns 401 without deleting a cookie, so a losing concurrent response cannot
    overwrite a winner's fresh cookie.
    """
    require_csrf(request, principal, settings)
    secret = settings.session_csrf_secret
    if secret is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "AUTH_UNAVAILABLE"},
        )

    new_token = generate_session_token()
    try:
        session = store.rotate_session(
            old_digest=hash_session_token(principal.session_token),
            new_digest=hash_session_token(new_token),
            request_id=uuid4(),
        )
    except SQLAlchemyError:
        logger.warning("session_rotation_failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "AUTH_UNAVAILABLE"},
        ) from None

    if session is None:
        logger.info("session_rotation_rejected", reason="invalid_or_concurrent")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "SESSION_INVALID"},
        )

    response.headers["Cache-Control"] = "no-store"
    set_session_cookie(
        response,
        settings,
        encode_session_token(new_token),
        session.absolute_expires_at,
    )
    return SessionResponse(
        authenticated=True,
        account_id=str(session.account_id),
        csrf_token=derive_csrf_token(secret, new_token),
        expires_at=session.absolute_expires_at,
        idle_expires_at=session.idle_expires_at,
    )


@router.post("/logout", response_model=LogoutResponse)
async def logout(
    request: Request,
    settings: SettingsDep,
    principal: OptionalPrincipalDep,
    store: AuthStoreDep,
) -> JSONResponse:
    """Revoke the current session, clear the cookie, and build IdP logout.

    Order matters: the encrypted ID-token hint is read and the local
    session revoked (which clears the stored hint) before discovery is
    consulted. Any identity-provider failure degrades to ``logout_url``
    being ``None`` with the local sign-out still complete; the browser
    then returns to the public page instead of following a bad redirect.
    Repeated and unauthenticated calls are safe and idempotent.
    """
    validate_origin(request, settings)

    logout_url: str | None = None
    if principal is not None:
        require_csrf(request, principal, settings)
        digest = hash_session_token(principal.session_token)

        id_token_hint: str | None = None
        if settings.oidc_enabled and settings.oidc_state_secret is not None:
            try:
                ciphertext = store.get_session_id_token_ciphertext(digest)
            except SQLAlchemyError:
                logger.warning("logout_hint_lookup_failed")
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail={"code": "AUTH_UNAVAILABLE"},
                ) from None
            if ciphertext is not None:
                try:
                    id_token_hint = decrypt_id_token(settings.oidc_state_secret, ciphertext)
                except ValueError:
                    logger.warning("logout_hint_unavailable", reason="decrypt_failed")
                    id_token_hint = None

        try:
            store.revoke_session(
                session_digest=digest,
                request_id=uuid4(),
                reason_code="user_logout",
            )
        except SQLAlchemyError:
            logger.warning("session_revocation_failed")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail={"code": "AUTH_UNAVAILABLE"},
            ) from None

        if id_token_hint is not None:
            provider = getattr(request.app.state, "oidc_provider", None)
            if provider is not None:
                try:
                    metadata = await provider.discover()
                    logout_url = provider.build_end_session_url(
                        metadata,
                        id_token_hint,
                        settings.resolved_oidc_post_logout_url,
                    )
                except OidcError:
                    logger.warning(
                        "oidc_logout_redirect_unavailable",
                        reason="discovery_or_end_session_unavailable",
                    )
                    logout_url = None

    response = JSONResponse(
        {"status": "signed_out", "logout_url": logout_url},
        headers={"Cache-Control": "no-store"},
    )
    clear_session_cookie(response, settings)
    return response


__all__ = ["router"]
