"""FastAPI application entry point."""

from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from .audit import router as audit_router
from .audit_store import AuditValidationError
from .auth import router as auth_router
from .authz import TenantAuthorizationError
from .config import get_settings
from .email.api import router as email_router
from .email.store import (
    EmailConfigError,
    EmailConflict,
    EmailNotFound,
    EmailValidationError,
)
from .health import router as health_router
from .incidents import router as incidents_router
from .incidents_store import (
    IncidentsConflict,
    IncidentsNotFound,
    IncidentsValidationError,
)
from .integrations import router as integrations_router
from .integrations_store import (
    IntegrationsConfigError,
    IntegrationsConflict,
    IntegrationsNotFound,
    IntegrationsValidationError,
)
from .inventory import router as inventory_router
from .inventory_store import InventoryConflict, InventoryNotFound, InventoryValidationError
from .logging_config import configure_logging
from .me import router as me_router
from .members import router as members_router
from .members_store import (
    MembersConflict,
    MembersNotFound,
    MembersValidationError,
)
from .notifications import router as notifications_router
from .notifications_store import (
    NotificationsConflict,
    NotificationsNotFound,
    NotificationsValidationError,
)
from .oidc import OidcConfigurationError, OidcProvider
from .onboarding import router as onboarding_router
from .onboarding_store import OnboardingNotReady
from .organisations import router as organisations_router
from .reports import router as reports_router
from .reports_store import ReportsValidationError
from .request_context import request_context_middleware
from .scheduled_reports import router as scheduled_reports_router
from .services import router as services_router
from .services_store import (
    IngestionAuthError,
    ServicesConflict,
    ServicesNotFound,
    ServicesValidationError,
)
from .transfers import router as transfers_router


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    structlog.get_logger().info(
        "application_started",
        app_name=settings.app_name,
        environment=settings.app_env,
        oidc_login_enabled=settings.oidc_enabled,
    )
    yield
    structlog.get_logger().info("application_stopped")


def create_app() -> FastAPI:
    """Build the application with routes and runtime metadata."""
    settings = get_settings()
    # BE15-01: interactive docs and the OpenAPI schema describe the full API
    # surface and are a development convenience, not a runtime feature.
    # Outside development they are not registered at all (404), regardless
    # of whether the API port is reachable directly.
    docs_enabled = settings.app_env == "development"
    application = FastAPI(
        title=settings.app_name,
        debug=settings.app_debug,
        lifespan=lifespan,
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )

    @application.exception_handler(TenantAuthorizationError)
    async def _tenant_authorization_error(
        _request: Request, _exc: TenantAuthorizationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=403,
            content={"detail": "Forbidden"},
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(InventoryNotFound)
    async def _inventory_not_found(_request: Request, _exc: InventoryNotFound) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content={"detail": {"code": "NOT_FOUND"}},
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(InventoryConflict)
    async def _inventory_conflict(_request: Request, exc: InventoryConflict) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content={"detail": {"code": exc.code.upper()}},
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(InventoryValidationError)
    async def _inventory_validation(
        _request: Request, exc: InventoryValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"detail": {"code": exc.code.upper()}},
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(MembersNotFound)
    async def _members_not_found(_request: Request, _exc: MembersNotFound) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content={"detail": {"code": "NOT_FOUND"}},
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(MembersConflict)
    async def _members_conflict(_request: Request, exc: MembersConflict) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content={"detail": {"code": exc.code.upper()}},
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(MembersValidationError)
    async def _members_validation(_request: Request, exc: MembersValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"detail": {"code": exc.code.upper()}},
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(IntegrationsNotFound)
    async def _integrations_not_found(
        _request: Request, _exc: IntegrationsNotFound
    ) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content={"detail": {"code": "NOT_FOUND"}},
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(IntegrationsConflict)
    async def _integrations_conflict(_request: Request, exc: IntegrationsConflict) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content={"detail": {"code": exc.code.upper()}},
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(IntegrationsValidationError)
    async def _integrations_validation(
        _request: Request, exc: IntegrationsValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"detail": {"code": exc.code.upper()}},
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(IntegrationsConfigError)
    async def _integrations_config(_request: Request, exc: IntegrationsConfigError) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={"detail": {"code": exc.code.upper()}},
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(EmailNotFound)
    async def _email_not_found(_request: Request, _exc: EmailNotFound) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content={"detail": {"code": "NOT_FOUND"}},
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(EmailConflict)
    async def _email_conflict(_request: Request, exc: EmailConflict) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content={"detail": {"code": exc.code.upper()}},
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(EmailValidationError)
    async def _email_validation(_request: Request, exc: EmailValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"detail": {"code": exc.code.upper()}},
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(EmailConfigError)
    async def _email_config(_request: Request, exc: EmailConfigError) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={"detail": {"code": exc.code.upper()}},
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(ServicesNotFound)
    async def _services_not_found(_request: Request, _exc: ServicesNotFound) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content={"detail": {"code": "NOT_FOUND"}},
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(ServicesConflict)
    async def _services_conflict(_request: Request, exc: ServicesConflict) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content={"detail": {"code": exc.code.upper()}},
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(ServicesValidationError)
    async def _services_validation(_request: Request, exc: ServicesValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"detail": {"code": exc.code.upper()}},
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(IncidentsNotFound)
    async def _incidents_not_found(_request: Request, _exc: IncidentsNotFound) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content={"detail": {"code": "NOT_FOUND"}},
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(IncidentsConflict)
    async def _incidents_conflict(_request: Request, exc: IncidentsConflict) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content={"detail": {"code": exc.code.upper()}},
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(IncidentsValidationError)
    async def _incidents_validation(
        _request: Request, exc: IncidentsValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"detail": {"code": exc.code.upper()}},
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(IngestionAuthError)
    async def _ingestion_auth(_request: Request, _exc: IngestionAuthError) -> JSONResponse:
        return JSONResponse(
            status_code=401,
            content={"detail": {"code": "UNAUTHORIZED"}},
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(NotificationsNotFound)
    async def _notifications_not_found(
        _request: Request, _exc: NotificationsNotFound
    ) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content={"detail": {"code": "NOT_FOUND"}},
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(NotificationsConflict)
    async def _notifications_conflict(
        _request: Request, exc: NotificationsConflict
    ) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content={"detail": {"code": exc.code.upper()}},
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(NotificationsValidationError)
    async def _notifications_validation(
        _request: Request, exc: NotificationsValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"detail": {"code": exc.code.upper()}},
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(ReportsValidationError)
    async def _reports_validation(_request: Request, exc: ReportsValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"detail": {"code": exc.code.upper()}},
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(OnboardingNotReady)
    async def _onboarding_not_ready(
        _request: Request, _exc: OnboardingNotReady
    ) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content={"detail": {"code": "ONBOARDING_NOT_READY"}},
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(SQLAlchemyError)
    async def _database_unavailable(_request: Request, _exc: SQLAlchemyError) -> JSONResponse:
        structlog.get_logger(__name__).warning("database_operation_failed")
        return JSONResponse(
            status_code=503,
            content={"detail": {"code": "SERVICE_UNAVAILABLE"}},
            headers={"Cache-Control": "no-store"},
        )

    @application.exception_handler(AuditValidationError)
    async def _audit_validation(_request: Request, exc: AuditValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"detail": {"code": exc.code.upper()}},
            headers={"Cache-Control": "no-store"},
        )

    application.middleware("http")(request_context_middleware)

    application.include_router(health_router, prefix=settings.api_v1_prefix)
    application.include_router(auth_router, prefix=settings.api_v1_prefix)
    application.include_router(me_router, prefix=settings.api_v1_prefix)
    application.include_router(organisations_router, prefix=settings.api_v1_prefix)
    application.include_router(inventory_router, prefix=settings.api_v1_prefix)
    application.include_router(members_router, prefix=settings.api_v1_prefix)
    application.include_router(onboarding_router, prefix=settings.api_v1_prefix)
    application.include_router(transfers_router, prefix=settings.api_v1_prefix)
    application.include_router(audit_router, prefix=settings.api_v1_prefix)
    application.include_router(services_router, prefix=settings.api_v1_prefix)
    application.include_router(incidents_router, prefix=settings.api_v1_prefix)
    application.include_router(notifications_router, prefix=settings.api_v1_prefix)
    application.include_router(reports_router, prefix=settings.api_v1_prefix)
    application.include_router(integrations_router, prefix=settings.api_v1_prefix)
    application.include_router(email_router, prefix=settings.api_v1_prefix)
    application.include_router(scheduled_reports_router, prefix=settings.api_v1_prefix)

    application.state.oidc_provider = None
    if settings.oidc_enabled:
        try:
            application.state.oidc_provider = OidcProvider(settings)
        except OidcConfigurationError:
            application.state.oidc_provider = None
    return application


app = create_app()
