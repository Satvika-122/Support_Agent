"""Read-only registry for planner-visible tools."""

from __future__ import annotations

from collections.abc import Iterable
from types import MappingProxyType
from typing import Any

from app.domain import ToolResult
from app.tools.base import Tool
from app.tools.exceptions import ToolNotFound


class ToolRegistry:
    """Execute tools by name without exposing their underlying subsystems."""

    __slots__ = ("_tools", "_initialized")

    def __init__(self, tools: Iterable[Tool]) -> None:
        registry: dict[str, Tool] = {}
        for tool in tools:
            if tool.name in registry:
                raise ValueError(f"duplicate tool registered: {tool.name}")
            registry[tool.name] = tool
        object.__setattr__(self, "_tools", MappingProxyType(registry))
        object.__setattr__(self, "_initialized", True)

    def __setattr__(self, name: str, value: object) -> None:
        if getattr(self, "_initialized", False):
            raise AttributeError("ToolRegistry is read-only")
        object.__setattr__(self, name, value)

    def execute(self, tool_name: str, payload: dict[str, Any]) -> ToolResult:
        try:
            tool = self._tools[tool_name]
        except KeyError as exc:
            raise ToolNotFound(f"tool not found: {tool_name}") from exc
        return tool.execute(payload)

    def has_tool(self, tool_name: str) -> bool:
        return tool_name in self._tools

    def list_tools(self) -> tuple[str, ...]:
        return tuple(self._tools.keys())
