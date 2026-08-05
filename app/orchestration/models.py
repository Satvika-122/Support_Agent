"""Structured orchestration models."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domain import EligibilityResult, ToolResult


class OrchestrationModel(BaseModel):
    """Base config for orchestration data contracts."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, str_strip_whitespace=True)


class Intent(str, Enum):
    ORDER_LOOKUP = "ORDER_LOOKUP"
    RETURN = "RETURN"
    EXCHANGE = "EXCHANGE"
    REFUND = "REFUND"
    SHIPPING = "SHIPPING"
    CANCELLATION = "CANCELLATION"
    ADDRESS_CHANGE = "ADDRESS_CHANGE"
    POLICY = "POLICY"
    ESCALATION = "ESCALATION"
    UNKNOWN = "UNKNOWN"


class ValidationStatus(str, Enum):
    PASSED = "PASSED"
    FAILED = "FAILED"


class ExecutionPlan(OrchestrationModel):
    detected_intent: Intent
    tool_sequence: tuple[str, ...]
    tool_payloads: tuple[dict[str, Any], ...]
    missing_information: tuple[str, ...] = ()

    @field_validator("tool_sequence", "tool_payloads", "missing_information", mode="before")
    @classmethod
    def parse_tuples(cls, value: Any) -> Any:
        if isinstance(value, list):
            return tuple(value)
        return value


class ExecutionResult(OrchestrationModel):
    detected_intent: Intent
    executed_tools: tuple[str, ...]
    tool_results: tuple[ToolResult, ...]
    validation_status: ValidationStatus
    escalation_required: bool = False
    missing_information: tuple[str, ...] = ()
    business_decision: EligibilityResult | None = None
    validation_errors: tuple[str, ...] = ()

    @field_validator("executed_tools", "tool_results", "missing_information", "validation_errors", mode="before")
    @classmethod
    def parse_tuples(cls, value: Any) -> Any:
        if isinstance(value, list):
            return tuple(value)
        return value
