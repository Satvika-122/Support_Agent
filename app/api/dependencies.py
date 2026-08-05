"""FastAPI dependency providers."""

from __future__ import annotations

import logging
from functools import lru_cache

from fastapi import Request

from app.main import build_runtime
from app.runtime import AgentRuntime

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def build_agent_runtime_once() -> AgentRuntime:
    """Build the production AgentRuntime once for the API process."""

    logger.info("[API] Initializing AgentRuntime")
    return build_runtime()


def get_runtime(request: Request) -> AgentRuntime:
    runtime = getattr(request.app.state, "agent_runtime", None)
    if runtime is None:
        runtime = build_agent_runtime_once()
        request.app.state.agent_runtime = runtime
    return runtime
