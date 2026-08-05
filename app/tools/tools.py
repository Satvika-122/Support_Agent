"""Thin orchestration tools over repositories, retrieval, and business rules."""

from __future__ import annotations

from datetime import date
from typing import Any

from app.business_rules import BusinessRulesEngine
from app.domain import EscalationTicket, ToolResult
from app.rag import Retriever
from app.repositories import OrdersRepository


class LookupOrderTool:
    name = "lookup_order"

    def __init__(self, orders_repository: OrdersRepository) -> None:
        self._orders_repository = orders_repository

    def execute(self, payload: dict[str, Any]) -> ToolResult:
        try:
            order_id = _required_string(payload, "order_id")
            order = self._orders_repository.get_order(order_id)
            return _success(self.name, {"order": order.model_dump(mode="json")})
        except Exception as exc:
            return _failure(self.name, exc)


class RetrievePolicyTool:
    name = "retrieve_policy"

    def __init__(self, retriever: Retriever) -> None:
        self._retriever = retriever

    def execute(self, payload: dict[str, Any]) -> ToolResult:
        try:
            query = _required_string(payload, "query")
            top_k = payload.get("top_k", 3)
            chunks = self._retriever.retrieve(query, top_k=top_k)
            return _success(self.name, {"policy_chunks": [chunk.model_dump(mode="json") for chunk in chunks]})
        except Exception as exc:
            return _failure(self.name, exc)


class EvaluateReturnTool:
    name = "evaluate_return"

    def __init__(self, business_rules: BusinessRulesEngine) -> None:
        self._business_rules = business_rules

    def execute(self, payload: dict[str, Any]) -> ToolResult:
        try:
            order_id = _required_string(payload, "order_id")
            result = self._business_rules.evaluate_return(
                order_id,
                item_sku=payload.get("item_sku"),
                item_hint=payload.get("item_hint"),
                request_date=_optional_date(payload.get("request_date")),
                issue=payload.get("issue", "change_of_mind"),
                reported_at=_optional_date(payload.get("reported_at")),
                photos_provided=payload.get("photos_provided"),
                original_shoe_box=payload.get("original_shoe_box", True),
            )
            return _success(self.name, {"eligibility_result": result.model_dump(mode="json")})
        except Exception as exc:
            return _failure(self.name, exc)


class EvaluateExchangeTool:
    name = "evaluate_exchange"

    def __init__(self, business_rules: BusinessRulesEngine) -> None:
        self._business_rules = business_rules

    def execute(self, payload: dict[str, Any]) -> ToolResult:
        try:
            order_id = _required_string(payload, "order_id")
            result = self._business_rules.evaluate_exchange(
                order_id,
                item_sku=payload.get("item_sku"),
                item_hint=payload.get("item_hint"),
                request_date=_optional_date(payload.get("request_date")),
                exchange_type=payload.get("exchange_type", "size"),
                exchange_count=payload.get("exchange_count", 0),
                requested_size_available=payload.get("requested_size_available", True),
            )
            return _success(self.name, {"eligibility_result": result.model_dump(mode="json")})
        except Exception as exc:
            return _failure(self.name, exc)


class EvaluateRefundTool:
    name = "evaluate_refund"

    def __init__(self, business_rules: BusinessRulesEngine) -> None:
        self._business_rules = business_rules

    def execute(self, payload: dict[str, Any]) -> ToolResult:
        try:
            order_id = _required_string(payload, "order_id")
            result = self._business_rules.evaluate_refund(
                order_id,
                due_to_trendly_error=payload.get("due_to_trendly_error", False),
                store_credit_requested=payload.get("store_credit_requested", False),
            )
            return _success(self.name, {"eligibility_result": result.model_dump(mode="json")})
        except Exception as exc:
            return _failure(self.name, exc)


class EvaluateShippingTool:
    name = "evaluate_shipping"

    def __init__(self, business_rules: BusinessRulesEngine) -> None:
        self._business_rules = business_rules

    def execute(self, payload: dict[str, Any]) -> ToolResult:
        try:
            order_id = _required_string(payload, "order_id")
            result = self._business_rules.evaluate_shipping_issue(
                order_id,
                issue=payload.get("issue", "delayed_shipment"),
                request_date=_optional_date(payload.get("request_date")),
                tracking_no_movement_days=payload.get("tracking_no_movement_days"),
            )
            return _success(self.name, {"eligibility_result": result.model_dump(mode="json")})
        except Exception as exc:
            return _failure(self.name, exc)


class EvaluateCancellationTool:
    name = "evaluate_cancellation"

    def __init__(self, business_rules: BusinessRulesEngine) -> None:
        self._business_rules = business_rules

    def execute(self, payload: dict[str, Any]) -> ToolResult:
        try:
            order_id = _required_string(payload, "order_id")
            result = self._business_rules.evaluate_cancellation(order_id)
            return _success(self.name, {"eligibility_result": result.model_dump(mode="json")})
        except Exception as exc:
            return _failure(self.name, exc)


class EvaluateAddressChangeTool:
    name = "evaluate_address_change"

    def __init__(self, business_rules: BusinessRulesEngine) -> None:
        self._business_rules = business_rules

    def execute(self, payload: dict[str, Any]) -> ToolResult:
        try:
            order_id = _required_string(payload, "order_id")
            result = self._business_rules.evaluate_address_change(order_id)
            return _success(self.name, {"eligibility_result": result.model_dump(mode="json")})
        except Exception as exc:
            return _failure(self.name, exc)


class CreateEscalationTool:
    name = "create_escalation"

    def execute(self, payload: dict[str, Any]) -> ToolResult:
        try:
            ticket = EscalationTicket(
                reason=_required_string(payload, "reason"),
                summary=_required_string(payload, "summary"),
                priority=payload.get("priority", "MEDIUM"),
            )
            return _success(self.name, {"escalation_ticket": ticket.model_dump(mode="json")})
        except Exception as exc:
            return _failure(self.name, exc)


class ConversationSummaryTool:
    name = "conversation_summary"

    def execute(self, payload: dict[str, Any]) -> ToolResult:
        history = payload.get("history", [])
        if not isinstance(history, list):
            return _failure(self.name, ValueError("history must be a list"))
        return _success(
            self.name,
            {
                "summary": {
                    "turn_count": len(history),
                    "last_user_message": _last_user_message(history),
                }
            },
        )


def _success(tool_name: str, data: dict[str, Any]) -> ToolResult:
    return ToolResult(tool_name=tool_name, success=True, data=data)


def _failure(tool_name: str, exc: Exception) -> ToolResult:
    return ToolResult(tool_name=tool_name, success=False, data={}, error=f"{type(exc).__name__}: {exc}")


def _required_string(payload: dict[str, Any], field_name: str) -> str:
    value = payload.get(field_name)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} is required")
    return value.strip()


def _optional_date(value: Any) -> date | None:
    if value is None or isinstance(value, date):
        return value
    if isinstance(value, str):
        return date.fromisoformat(value)
    raise ValueError("date value must be an ISO date string")


def _last_user_message(history: list[Any]) -> str | None:
    for message in reversed(history):
        if isinstance(message, dict) and message.get("role") == "user":
            content = message.get("content")
            if isinstance(content, str):
                return content
    return None
