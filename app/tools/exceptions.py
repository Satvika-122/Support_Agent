"""Exceptions raised by the tool layer."""


class ToolLayerError(Exception):
    """Base exception for tool-layer failures."""


class ToolNotFound(ToolLayerError):
    """Raised when a requested tool is not registered."""


class InvalidToolInput(ToolLayerError):
    """Raised when a tool receives invalid structured input."""
