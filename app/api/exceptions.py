"""API exception handlers."""

from __future__ import annotations

import logging
import os
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        logger.warning("[API] Request validation failed path=%s errors=%s", request.url.path, exc.errors())
        return JSONResponse(status_code=422, content={"detail": exc.errors()})

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        logger.warning("[API] HTTP error path=%s status_code=%s detail=%s", request.url.path, exc.status_code, exc.detail)
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("[API] Unhandled error path=%s error=%s", request.url.path, exc)
        content: dict[str, Any] = {"detail": "Internal server error"}
        if _debug_enabled():
            content["error"] = f"{type(exc).__name__}: {exc}"
        return JSONResponse(status_code=500, content=content)


def _debug_enabled() -> bool:
    return os.getenv("TRENDLY_DEBUG", "").strip().lower() in ("1", "true", "yes")
