"""Deterministic planner for tool orchestration."""

from __future__ import annotations

import re
from typing import Any

from app.domain import ToolResult
from app.orchestration.models import ExecutionPlan, ExecutionResult, Intent
from app.orchestration.validation import ToolResultValidator
from app.tools import ToolRegistry

_ORDER_ID_PATTERN = re.compile(r"\bTR-\d{4,}\b", re.IGNORECASE)


class Planner:
    """Classify a user request, execute tools, and validate structured outputs."""

    __slots__ = ("_tool_registry", "_validator", "_initialized")

    def __init__(self, tool_registry: ToolRegistry, validator: ToolResultValidator) -> None:
        object.__setattr__(self, "_tool_registry", tool_registry)
        object.__setattr__(self, "_validator", validator)
        object.__setattr__(self, "_initialized", True)

    def __setattr__(self, name: str, value: object) -> None:
        if getattr(self, "_initialized", False):
            raise AttributeError("Planner is read-only")
        object.__setattr__(self, name, value)

    def plan(self, user_query: str, context: dict[str, Any] | None = None) -> ExecutionPlan:
        context = context or {}
        intent = detect_intent(user_query)
        order_id = _extract_order_id(user_query) or _optional_string(context.get("order_id"))
        missing_information: tuple[str, ...] = ()

        if intent == Intent.UNKNOWN:
            return ExecutionPlan(detected_intent=intent, tool_sequence=(), tool_payloads=(), missing_information=("intent",))

        if intent == Intent.POLICY:
            return ExecutionPlan(
                detected_intent=intent,
                tool_sequence=("retrieve_policy",),
                tool_payloads=({"query": user_query, "top_k": 3},),
            )

        if intent == Intent.ESCALATION:
            return ExecutionPlan(
                detected_intent=intent,
                tool_sequence=("create_escalation",),
                tool_payloads=(
                    {
                        "reason": "user requested human support",
                        "summary": user_query,
                        "priority": "MEDIUM",
                    },
                ),
            )

        if order_id is None:
            missing_information = ("order_id",)
            return ExecutionPlan(detected_intent=intent, tool_sequence=(), tool_payloads=(), missing_information=missing_information)

        if intent == Intent.ORDER_LOOKUP:
            return ExecutionPlan(
                detected_intent=intent,
                tool_sequence=("lookup_order",),
                tool_payloads=({"order_id": order_id},),
            )

        tool_payload = _decision_payload(intent, order_id, user_query, context)
        sequence = {
            Intent.RETURN: ("lookup_order", "retrieve_policy", "evaluate_return"),
            Intent.EXCHANGE: ("lookup_order", "evaluate_exchange"),
            Intent.REFUND: ("lookup_order", "evaluate_refund"),
            Intent.SHIPPING: ("lookup_order", "evaluate_shipping"),
            Intent.CANCELLATION: ("lookup_order", "evaluate_cancellation"),
            Intent.ADDRESS_CHANGE: ("lookup_order", "retrieve_policy", "evaluate_address_change"),
        }[intent]
        payloads = tuple(_payload_for_tool(tool_name, order_id, user_query, tool_payload) for tool_name in sequence)
        return ExecutionPlan(detected_intent=intent, tool_sequence=sequence, tool_payloads=payloads)

    def execute(self, user_query: str, context: dict[str, Any] | None = None) -> ExecutionResult:
        plan = self.plan(user_query, context)
        tool_results: list[ToolResult] = []
        for tool_name, payload in zip(plan.tool_sequence, plan.tool_payloads):
            try:
                tool_results.append(self._tool_registry.execute(tool_name, payload))
            except Exception as exc:
                tool_results.append(ToolResult(tool_name=tool_name, success=False, data={}, error=f"{type(exc).__name__}: {exc}"))
        return self._validator.validate(
            intent=plan.detected_intent,
            executed_tools=plan.tool_sequence,
            tool_results=tuple(tool_results),
            missing_information=plan.missing_information,
        )


def detect_intent(user_query: str) -> Intent:
    text = user_query.lower()
    has_order_id = _extract_order_id(user_query) is not None
    if _contains_any(text, ("discount", "coupon", "goodwill", "price reduction", "manual price")):
        return Intent.ESCALATION
    if not has_order_id and _is_policy_only_question(text):
        return Intent.POLICY
    if _contains_any(text, ("missing", "half my order")):
        return Intent.SHIPPING
    if has_order_id and not _contains_any(text, ("order", "return", "exchange", "refund", "shipping", "delivery", "delayed", "late", "lost", "tracking", "track", "parcel", "shipment", "cancel", "address", "status", "arrive", "courier", "delivered", "store credit", "cod", "cash on delivery", "money back", "credited", "damaged", "broken", "wrong item", "wrong product", "defective", "incorrect", "size", "unavailable", "not available", "out of stock")):
        return Intent.ORDER_LOOKUP
    if _contains_any(text, ("human", "agent", "representative", "escalate")):
        return Intent.ESCALATION
    if _contains_any(text, ("policy", "window", "final sale", "non-returnable", "non returnable", "returnable", "beauty", "footwear")):
        return Intent.POLICY
    if _contains_any(text, ("address", "delivery address", "shipping address")):
        return Intent.ADDRESS_CHANGE
    if _contains_any(text, ("cancel", "cancelled", "cancellation")):
        return Intent.CANCELLATION
    if _contains_any(text, ("damaged", "broken", "defective", "incorrect", "wrong item", "wrong product")):
        return Intent.RETURN
    if _contains_any(text, ("exchange", "size change", "different size", "requested size", "size is unavailable", "size unavailable")):
        return Intent.EXCHANGE
    if _contains_any(text, ("refund", "money back", "credited", "cod", "cash on delivery", "cash-on-delivery", "store credit")):
        return Intent.REFUND
    if _contains_any(text, ("return", "send back", "damaged", "broken", "wrong item", "wrong product", "defective", "incorrect")):
        return Intent.RETURN
    if _contains_any(text, ("missing", "half my order")):
        return Intent.SHIPPING
    if _contains_any(text, ("shipment", "in transit")):
        return Intent.SHIPPING
    if _is_order_status_question(text):
        return Intent.ORDER_LOOKUP
    if _contains_any(text, ("shipping", "delivery", "delayed", "late", "lost", "parcel", "shipment", "missing", "half my order", "in transit")):
        return Intent.SHIPPING
    if _contains_any(text, ("order", "status", "where is", "track")):
        return Intent.ORDER_LOOKUP
    return Intent.UNKNOWN


def _decision_payload(intent: Intent, order_id: str, user_query: str, context: dict[str, Any]) -> dict[str, Any]:
    payload = {"order_id": order_id}
    payload.update({key: value for key, value in context.items() if key != "order_id"})
    text = user_query.lower()

    if intent == Intent.RETURN:
        payload.setdefault("item_hint", user_query)
        if _contains_any(text, ("wrong", "incorrect")):
            payload.setdefault("issue", "wrong_item")
        elif _contains_any(text, ("damaged", "broken")):
            payload.setdefault("issue", "damaged_item")
        elif "defective" in text:
            payload.setdefault("issue", "defective_item")
        elif "missing" in text:
            payload.setdefault("issue", "missing_item")
        else:
            payload.setdefault("issue", "change_of_mind")

    if intent == Intent.EXCHANGE:
        payload.setdefault("item_hint", user_query)
        if "colour" in text or "color" in text:
            payload.setdefault("exchange_type", "colour")
        elif "style" in text:
            payload.setdefault("exchange_type", "style")
        else:
            payload.setdefault("exchange_type", "size")
        if _contains_any(text, ("twice", "second exchange", "again")):
            payload.setdefault("exchange_count", 1)
        if _contains_any(text, ("unavailable", "not available", "out of stock")):
            payload.setdefault("requested_size_available", False)

    if intent == Intent.SHIPPING:
        if "lost" in text:
            payload.setdefault("issue", "lost_parcel")
        elif _contains_any(text, ("missing", "half my order")):
            payload.setdefault("issue", "missing_item")
        else:
            payload.setdefault("issue", "delayed_shipment")

    if intent == Intent.REFUND:
        if "store credit" in text:
            payload.setdefault("store_credit_requested", True)

    return payload


def _payload_for_tool(tool_name: str, order_id: str, user_query: str, decision_payload: dict[str, Any]) -> dict[str, Any]:
    if tool_name == "lookup_order":
        return {"order_id": order_id}
    if tool_name == "retrieve_policy":
        return {"query": user_query, "top_k": 3}
    return decision_payload


def _extract_order_id(user_query: str) -> str | None:
    match = _ORDER_ID_PATTERN.search(user_query)
    if match is None:
        return None
    return match.group(0).upper()


def _optional_string(value: Any) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _contains_any(text: str, needles: tuple[str, ...]) -> bool:
    return any(needle in text for needle in needles)


def _is_order_status_question(text: str) -> bool:
    return _contains_any(
        text,
        (
            "arrive",
            "arrival",
            "been delivered",
            "courier",
            "delivery status",
            "expected delivery",
            "order status",
            "status",
            "track",
            "tracking",
            "where is",
        ),
    )


def _is_policy_only_question(text: str) -> bool:
    policy_terms = (
        "shipping charge",
        "shipping fee",
        "shipping cost",
        "shipping charges",
        "shipping fees",
        "delivery charge",
        "delivery fee",
        "standard shipping",
        "free shipping",
        "express delivery",
        "express shipping",
        "cod express",
        "cash on delivery express",
        "pickup attempt",
        "pickup attempts",
        "pickup fails",
        "pickup failed",
        "failed pickup",
        "return pickup",
        "reverse pickup",
        "pickup policy",
        "pickup window",
        "self ship",
        "self-ship",
        "self shipping",
        "courier charge",
        "courier charges",
        "courier reimbursement",
        "courier reimbursed",
        "courier cost",
        "courier costs",
        "pincode",
        "pin code",
        "non-serviceable",
        "non serviceable",
        "pickup unavailable",
    )
    return _contains_any(text, policy_terms)
