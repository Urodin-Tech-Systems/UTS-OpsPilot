"""Request correlation identifiers and structured access logging helpers."""

from __future__ import annotations

import re
import time
import uuid
from collections.abc import Awaitable, Callable

import structlog
from fastapi import Request, Response

REQUEST_ID_HEADER = "X-Request-ID"
_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
logger = structlog.get_logger(__name__)


def resolve_request_id(value: str | None) -> str:
    """Return a bounded, log-safe request identifier.

    Nginx generates a 32-character hex request ID and overwrites any client
    value. Direct development requests may supply their own ID. Anything that
    is empty, oversized or contains characters that could break a log line is
    replaced with a fresh random value rather than being trusted.
    """

    if value is not None and _REQUEST_ID_PATTERN.fullmatch(value):
        return value
    return uuid.uuid4().hex


def current_request_id() -> str | None:
    """Return the correlation ID bound by the middleware for this request.

    Returns None outside a request (for example in scripts or tests that
    call stores directly) or if the bound value is somehow malformed.
    Audit writers use this so audit rows correlate with access logs.
    """
    value = structlog.contextvars.get_contextvars().get("request_id")
    if isinstance(value, str) and _REQUEST_ID_PATTERN.fullmatch(value):
        return value
    return None


async def request_context_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Bind a correlation ID to logs and emit one bounded access record."""

    request_id = resolve_request_id(request.headers.get(REQUEST_ID_HEADER))
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(request_id=request_id)
    started = time.perf_counter()

    try:
        response = await call_next(request)
    except Exception as exc:
        # Record only the exception type, never its message or traceback:
        # exception text from downstream libraries can embed request or
        # provider material, and every other log record in this service is
        # restricted to fixed event names and bounded reason codes.
        logger.error(
            "http_request_failed",
            method=request.method,
            path=request.url.path,
            error_type=type(exc).__name__,
            duration_ms=round((time.perf_counter() - started) * 1000, 3),
        )
        structlog.contextvars.clear_contextvars()
        raise

    duration_ms = round((time.perf_counter() - started) * 1000, 3)
    response.headers[REQUEST_ID_HEADER] = request_id
    logger.info(
        "http_request_completed",
        method=request.method,
        path=request.url.path,
        status=response.status_code,
        duration_ms=duration_ms,
    )
    structlog.contextvars.clear_contextvars()
    return response
