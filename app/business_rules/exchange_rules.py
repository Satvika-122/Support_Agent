"""Deterministic exchange eligibility rules."""

from __future__ import annotations

from datetime import date

from app.domain import EligibilityResult, Order, OrderStatus, PolicyChunk

from app.business_rules.base import (
    allow,
    calendar_days_after,
    delivered_date,
    deny,
    escalate,
    exchange_only,
    is_non_returnable,
    require_policy,
    request_date_or_today,
    select_item,
)
from app.business_rules.models import ExchangeType


def evaluate_exchange(
    order: Order,
    policy_chunks: tuple[PolicyChunk, ...],
    *,
    item_sku: str | None = None,
    item_hint: str | None = None,
    request_date: date | None = None,
    exchange_type: ExchangeType = "size",
    exchange_count: int = 0,
    requested_size_available: bool | None = True,
) -> EligibilityResult:
    policy_missing = require_policy(policy_chunks, "4")
    if policy_missing is not None:
        return policy_missing

    if exchange_type not in ("size", "colour", "style"):
        return escalate("Unsupported exchange type", policy_chunks, "4.1")

    if exchange_count < 0:
        return escalate("Invalid exchange count", policy_chunks, "4.4")

    if order.status == OrderStatus.LOST_IN_TRANSIT:
        return escalate("Lost parcels are handled by a human support agent", policy_chunks, "1.6")

    if order.status == OrderStatus.CANCELLED:
        return deny("Cancelled orders cannot have exchanges raised against them", policy_chunks, "2.6")

    delivery_date = delivered_date(order)
    if delivery_date is None:
        return deny("Exchange window starts only after delivery", policy_chunks, "4.2")

    item_or_error = select_item(order, item_sku, item_hint)
    if isinstance(item_or_error, EligibilityResult):
        return item_or_error
    item = item_or_error

    if exchange_type != "size":
        return deny("Trendly offers size exchanges only", policy_chunks, "4.1")

    if calendar_days_after(delivery_date, request_date_or_today(request_date)) > 30:
        return deny("Exchange request is outside the 30-day window", policy_chunks, "4.2")

    if is_non_returnable(item):
        return deny("Item category is non-returnable and non-exchangeable", policy_chunks, "2.3")

    if exchange_count >= 1:
        return escalate("Second exchange request requires human approval", policy_chunks, "4.4")

    if requested_size_available is None:
        return escalate("Requested size availability is missing", policy_chunks, "4.3")

    if requested_size_available is False:
        return allow("Requested size is unavailable, so exchange converts to refund", policy_chunks, "4.3")

    if item.final_sale:
        return exchange_only("Final sale item is eligible for size exchange only", policy_chunks, "2.4")

    return exchange_only("Item is eligible for one size exchange within the 30-day window", policy_chunks, "4.1")
