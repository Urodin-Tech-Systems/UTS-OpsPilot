"""Liveness and dependency readiness endpoints."""

from typing import Literal

import structlog
from fastapi import APIRouter, Response, status
from pydantic import BaseModel

from .config import get_settings
from .db import check_control_database_connection, check_database_connection

router = APIRouter(prefix="/health", tags=["health"])
logger = structlog.get_logger(__name__)


class LivenessResponse(BaseModel):
    status: Literal["ok"]


class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    database: Literal["available", "unavailable"]


@router.get("/live", response_model=LivenessResponse)
def liveness() -> LivenessResponse:
    """Report that the process can serve requests, independently of dependencies."""
    return LivenessResponse(status="ok")


@router.get("/ready", response_model=ReadinessResponse)
def readiness(response: Response) -> ReadinessResponse:
    """Report whether required startup dependencies, currently PostgreSQL, respond."""
    try:
        if get_settings().tenant_isolation_mode == "per_tenant_database":
            database_available = check_control_database_connection()
        else:
            database_available = check_database_connection()
    except Exception as error:
        logger.warning("readiness_probe_failed", error_type=type(error).__name__)
        database_available = False
    if not database_available:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(
        status="ready" if database_available else "not_ready",
        database="available" if database_available else "unavailable",
    )
