"""FastAPI application factory."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.dependencies import build_agent_runtime_once
from app.api.exceptions import register_exception_handlers
from app.api.middleware import RequestLoggingMiddleware
from app.api.routes import router
from app.runtime import AgentRuntime
from app.utils.logging import configure_logging


def create_app(runtime: AgentRuntime | None = None) -> FastAPI:
    configure_logging()

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        if getattr(application.state, "agent_runtime", None) is None:
            application.state.agent_runtime = runtime or build_agent_runtime_once()
        yield

    application = FastAPI(
        title="Trendly Support Agent",
        description="REST transport for the Trendly AgentRuntime.",
        version="2.0.0",
        lifespan=lifespan,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.add_middleware(RequestLoggingMiddleware)
    register_exception_handlers(application)
    application.include_router(router)
    _mount_frontend(application)

    if runtime is not None:
        application.state.agent_runtime = runtime

    return application


def _mount_frontend(application: FastAPI) -> None:
    frontend_path = Path(__file__).resolve().parents[2] / "frontend"
    if frontend_path.exists():
        application.mount("/frontend", StaticFiles(directory=frontend_path, html=True), name="frontend")


app = create_app()
