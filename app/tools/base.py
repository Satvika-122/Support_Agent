"""Shared interfaces for tools."""

from __future__ import annotations

from typing import Any, Protocol

from app.domain import ToolResult


class Tool(Protocol):
    """Thin executable wrapper around one subsystem."""

    name: str

    def execute(self, payload: dict[str, Any]) -> ToolResult:
        """Execute the tool with structured input."""
