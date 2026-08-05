"""Validation layer for tool execution outputs."""

from __future__ import annotations

from app.domain import EligibilityResult, ToolResult
from app.orchestration.models import ExecutionResult, Intent, ValidationStatus


class ToolResultValidator:
    """Validate ToolResults without calling tools, repositories, retrieval, or rules."""

    def validate(
        self,
        *,
        intent: Intent,
        executed_tools: tuple[str, ...],
        tool_results: tuple[ToolResult, ...],
        missing_information: tuple[str, ...] = (),
    ) -> ExecutionResult:
        errors: list[str] = []
        business_decision = _business_decision(tool_results)

        if missing_information:
            errors.extend(f"missing required information: {field}" for field in missing_information)

        if len(executed_tools) != len(tool_results):
            errors.append("executed tool count does not match result count")

        for tool_name, result in zip(executed_tools, tool_results):
            if result.tool_name != tool_name:
                errors.append(f"tool result mismatch: expected {tool_name}, got {result.tool_name}")
            if not result.success:
                errors.append(f"tool failed: {result.tool_name}")

        _validate_required_data(intent, tool_results, errors)

        escalation_required = _escalation_required(intent, tool_results, business_decision, bool(missing_information))
        validation_status = ValidationStatus.FAILED if errors else ValidationStatus.PASSED

        return ExecutionResult(
            detected_intent=intent,
            executed_tools=executed_tools,
            tool_results=tool_results,
            validation_status=validation_status,
            escalation_required=escalation_required,
            missing_information=missing_information,
            business_decision=business_decision,
            validation_errors=tuple(errors),
        )


def _validate_required_data(intent: Intent, tool_results: tuple[ToolResult, ...], errors: list[str]) -> None:
    results_by_name = {result.tool_name: result for result in tool_results}

    if intent == Intent.UNKNOWN:
        return

    if intent == Intent.POLICY:
        _require_success_data(results_by_name, "retrieve_policy", "policy_chunks", errors)
        return

    if intent == Intent.ESCALATION:
        _require_success_data(results_by_name, "create_escalation", "escalation_ticket", errors)
        return

    if intent == Intent.ORDER_LOOKUP:
        _require_success_data(results_by_name, "lookup_order", "order", errors)
        return

    if intent in (Intent.RETURN, Intent.EXCHANGE, Intent.REFUND, Intent.SHIPPING, Intent.CANCELLATION, Intent.ADDRESS_CHANGE):
        _require_success_data(results_by_name, "lookup_order", "order", errors)
        decision_tool = {
            Intent.RETURN: "evaluate_return",
            Intent.EXCHANGE: "evaluate_exchange",
            Intent.REFUND: "evaluate_refund",
            Intent.SHIPPING: "evaluate_shipping",
            Intent.CANCELLATION: "evaluate_cancellation",
            Intent.ADDRESS_CHANGE: "evaluate_address_change",
        }[intent]
        _require_success_data(results_by_name, decision_tool, "eligibility_result", errors)
        if intent in (Intent.RETURN, Intent.ADDRESS_CHANGE):
            _require_success_data(results_by_name, "retrieve_policy", "policy_chunks", errors)


def _require_success_data(
    results_by_name: dict[str, ToolResult],
    tool_name: str,
    data_key: str,
    errors: list[str],
) -> None:
    result = results_by_name.get(tool_name)
    if result is None:
        errors.append(f"required tool not executed: {tool_name}")
        return
    if not result.success:
        return
    value = result.data.get(data_key)
    if value in (None, "", [], {}, ()):
        errors.append(f"required data missing from {tool_name}: {data_key}")


def _business_decision(tool_results: tuple[ToolResult, ...]) -> EligibilityResult | None:
    for result in reversed(tool_results):
        raw_decision = result.data.get("eligibility_result")
        if isinstance(raw_decision, EligibilityResult):
            return raw_decision
        if isinstance(raw_decision, dict):
            try:
                return EligibilityResult.model_validate(raw_decision)
            except Exception:
                return None
    return None


def _escalation_required(
    intent: Intent,
    tool_results: tuple[ToolResult, ...],
    business_decision: EligibilityResult | None,
    has_missing_information: bool,
) -> bool:
    if intent in (Intent.UNKNOWN, Intent.ESCALATION):
        return True
    if has_missing_information:
        return True
    if any(not result.success for result in tool_results):
        return True
    if business_decision is not None:
        return business_decision.requires_human or business_decision.decision == "ESCALATE"
    return False
