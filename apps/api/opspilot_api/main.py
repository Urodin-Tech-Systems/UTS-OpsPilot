"""FastAPI application entry point."""

from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI

from .config import get_settings
from .health import router as health_router
from .logging_config import configure_logging


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    structlog.get_logger().info(
        "application_started",
        app_name=settings.app_name,
        environment=settings.app_env,
    )
    yield
    structlog.get_logger().info("application_stopped")


def create_app() -> FastAPI:
    """Build the application with routes and runtime metadata."""
    settings = get_settings()
    application = FastAPI(
        title=settings.app_name,
        debug=settings.app_debug,
        lifespan=lifespan,
    )
    application.include_router(health_router, prefix=settings.api_v1_prefix)
    return application


app = create_app()

