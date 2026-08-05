"""HTTP routes for the Trendly support agent."""

from __future__ import annotations

import logging
import os
import time
from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.dependencies import get_runtime
from app.api.schemas import ChatRequest, ChatResponse, HealthResponse, RootResponse
from app.runtime import AgentRuntime

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/", response_model=RootResponse)
def root() -> RootResponse:
    return RootResponse(application="Trendly Support Agent", status="running")


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="healthy")


@router.post("/chat", response_model=ChatResponse)
def chat(payload: ChatRequest, runtime: Annotated[AgentRuntime, Depends(get_runtime)]) -> ChatResponse:
    started_at = time.monotonic()
    logger.info("[API] Chat request session_id=%s message_chars=%s", payload.session_id, len(payload.message))
    if _debug_enabled():
        logger.debug("[API DEBUG] Chat request JSON=%s", payload.model_dump(mode="json"))
    assistant_response = runtime.handle_message(session_id=payload.session_id, user_message=payload.message)
    response = ChatResponse(session_id=payload.session_id, response=assistant_response.message)
    latency_ms = int((time.monotonic() - started_at) * 1000)
    logger.info(
        "[API] Chat response session_id=%s response_chars=%s escalation_required=%s latency_ms=%s",
        payload.session_id,
        len(response.response),
        assistant_response.escalation_required,
        latency_ms,
    )
    if _debug_enabled():
        logger.debug("[API DEBUG] API Response=%s", response.model_dump(mode="json"))
    return response


def _debug_enabled() -> bool:
    return os.getenv("TRENDLY_DEBUG", "").strip().lower() in ("1", "true", "yes")
