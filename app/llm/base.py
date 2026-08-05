"""LLM layer data contracts and interfaces."""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AssistantResponse(BaseModel):
    """Structured assistant response returned by the LLM layer."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, str_strip_whitespace=True)

    message: str = Field(min_length=1)
    citations: tuple[str, ...] = ()
    escalation_required: bool = False

    @field_validator("citations", mode="before")
    @classmethod
    def parse_citations(cls, value: object) -> object:
        if isinstance(value, list):
            return tuple(value)
        return value


class LLMClient(Protocol):
    """Provider-independent text generation interface."""

    def generate(self, prompt: str) -> str:
        """Generate text from one structured prompt."""
