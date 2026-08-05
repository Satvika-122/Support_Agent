"""Exceptions for the LLM layer."""


class LLMError(Exception):
    """Base exception for LLM failures."""


class LLMConfigurationError(LLMError):
    """Raised when required LLM configuration is missing or invalid."""


class LLMRequestError(LLMError):
    """Raised when the provider request fails."""


class EmptyLLMResponse(LLMError):
    """Raised when the provider returns no usable text."""
