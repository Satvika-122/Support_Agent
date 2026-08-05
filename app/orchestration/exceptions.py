"""Explicit orchestration exceptions."""


class OrchestrationError(Exception):
    """Base exception for orchestration failures."""


class UnknownIntent(OrchestrationError):
    """Raised when an unsupported intent is handled as an exception path."""


class ToolExecutionFailure(OrchestrationError):
    """Raised when a required tool execution fails."""


class ValidationFailure(OrchestrationError):
    """Raised when tool outputs fail validation."""


class MissingRequiredInformation(OrchestrationError):
    """Raised when a user request lacks required structured fields."""


class PlannerFailure(OrchestrationError):
    """Raised when the planner cannot execute a plan."""
