"""API request and response schemas."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class ApiModel(BaseModel):
    """Shared strict API schema configuration."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, str_strip_whitespace=True)


class RootResponse(ApiModel):
    application: str
    status: str


class HealthResponse(ApiModel):
    status: str


class ChatRequest(ApiModel):
    session_id: str = Field(min_length=1, max_length=128)
    message: str = Field(min_length=1, max_length=4000)


class ChatResponse(ApiModel):
    session_id: str
    response: str
