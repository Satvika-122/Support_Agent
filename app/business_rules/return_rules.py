"""Deterministic return eligibility rules."""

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
from app.business_rules.models import ReturnIssue


def evaluate_return(
    order: Order,
    policy_chunks: tuple[PolicyChunk, ...],
    *,
    item_sku: str | None = None,
    item_hint: str | None = None,
    request_date: date | None = None,
    issue: ReturnIssue = "change_of_mind",
    reported_at: date | None = None,
    photos_provided: bool | None = None,
    original_shoe_box: bool | None = True,
) -> EligibilityResult:
    policy_missing = require_policy(policy_chunks, "2, 6")
    if policy_missing is not None:
        return policy_missing

    if issue not in ("change_of_mind", "damaged_item", "wrong_item", "defective_item", "missing_item"):
        return escalate("Unsupported return issue")

    if order.status == OrderStatus.LOST_IN_TRANSIT:
        return escalate("Lost parcels are handled by a human support agent", policy_chunks, "1.6")

    if order.status == OrderStatus.CANCELLED:
        return deny("Cancelled orders cannot have returns raised against them", policy_chunks, "2.6")

    delivery_date = delivered_date(order)
    if delivery_date is None:
        return deny("Return window starts only after delivery", policy_chunks, "2.1")

    item_or_error = select_item(order, item_sku, item_hint)
    if isinstance(item_or_error, EligibilityResult):
        return item_or_error
    item = item_or_error

    effective_request_date = request_date_or_today(request_date)

    if issue in ("damaged_item", "wrong_item", "defective_item"):
        if reported_at is None:
            return escalate("Missing report date for damaged, defective, or wrong item", policy_chunks, "6.1")
        if photos_provided is not True:
            return escalate("Photographs are required for damaged, defective, or wrong item claims", policy_chunks, "6.1")
        if calendar_days_after(delivery_date, reported_at) > 2:
            return deny("Damaged, defective, or wrong item was reported after 48 hours", policy_chunks, "6.1")
        return allow(
            "Trendly error claim qualifies for replacement or full refund including shipping",
            policy_chunks,
            "6.2",
        )

    if issue == "missing_item":
        return escalate("Missing-item claims are not covered by the policy", policy_chunks, "7")

    if calendar_days_after(delivery_date, effective_request_date) > 30:
        return deny("Return request is outside the 30-day window", policy_chunks, "2.1")

    if is_non_returnable(item):
        return deny("Item category is non-returnable and non-exchangeable", policy_chunks, "2.3")

    if item.final_sale:
        return exchange_only("Final sale item is eligible for size exchange only", policy_chunks, "2.4")

    if item.category.lower() == "footwear" and original_shoe_box is False:
        return allow("Footwear return is allowed with a 300 deduction for missing shoe box", policy_chunks, "2.5")

    return allow("Item is eligible for return within the 30-day window", policy_chunks, "2.1")
