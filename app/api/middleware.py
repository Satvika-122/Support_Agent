"""HTTP middleware for API logging."""

from __future__ import annotations

import logging
import os
import time
import uuid
from collections.abc import Callable, Awaitable

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

logger = logging.getLogger(__name__)


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Log request and response metadata around each HTTP call."""

    async def dispatch(self, request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        request_id = str(uuid.uuid4())
        started_at = time.monotonic()
        logger.info("[API] Incoming request request_id=%s method=%s path=%s", request_id, request.method, request.url.path)
        if _debug_enabled():
            body = await request.body()
            logger.debug("[API DEBUG] Incoming request JSON request_id=%s body=%s", request_id, body.decode("utf-8", errors="replace"))
        try:
            response = await call_next(request)
        except Exception:
            latency_ms = int((time.monotonic() - started_at) * 1000)
            logger.exception("[API] Request failed request_id=%s latency_ms=%s", request_id, latency_ms)
            raise
        latency_ms = int((time.monotonic() - started_at) * 1000)
        response.headers["X-Request-ID"] = request_id
        logger.info(
            "[API] Outgoing response request_id=%s status_code=%s latency_ms=%s",
            request_id,
            response.status_code,
            latency_ms,
        )
        return response


def _debug_enabled() -> bool:
    return os.getenv("TRENDLY_DEBUG", "").strip().lower() in ("1", "true", "yes")
