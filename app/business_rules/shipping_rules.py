"""Deterministic shipping-issue rules."""

from __future__ import annotations

from datetime import date

from app.domain import EligibilityResult, Order, OrderStatus, PolicyChunk

from app.business_rules.base import allow, business_days_after, deny, escalate, require_policy, request_date_or_today
from app.business_rules.models import ShippingIssue


def evaluate_shipping_issue(
    order: Order,
    policy_chunks: tuple[PolicyChunk, ...],
    *,
    issue: ShippingIssue,
    request_date: date | None = None,
    tracking_no_movement_days: int | None = None,
) -> EligibilityResult:
    policy_missing = require_policy(policy_chunks, "1")
    if policy_missing is not None:
        return policy_missing

    if issue == "lost_parcel":
        if order.status == OrderStatus.LOST_IN_TRANSIT:
            return escalate("Carrier marked parcel lost; human support must resolve replacement or refund", policy_chunks, "1.6")
        if tracking_no_movement_days is None:
            return escalate("Missing tracking movement information for lost-parcel decision", policy_chunks, "1.6")
        if tracking_no_movement_days >= 10:
            return escalate("Parcel has no tracking movement for 10 consecutive days", policy_chunks, "1.6")
        return deny("Parcel does not meet lost-parcel criteria", policy_chunks, "1.6")

    if issue == "delayed_shipment":
        if order.expected_delivery is None:
            return escalate("Missing expected delivery date for delayed-order decision", policy_chunks, "1.5")
        if order.status == OrderStatus.DELAYED:
            return allow("Delayed order qualifies for 250 store credit on request", policy_chunks, "1.5")
        days_late = business_days_after(order.expected_delivery, request_date_or_today(request_date))
        if days_late > 3:
            return allow("Delayed order qualifies for 250 store credit on request", policy_chunks, "1.5")
        return deny("Order is not more than 3 business days past expected delivery", policy_chunks, "1.5")

    if issue == "missing_item":
        unshipped_items = tuple(item for item in order.items if item.shipped is False)
        if unshipped_items:
            return deny("Unshipped backordered items ship later at no extra cost", policy_chunks, "1.4")
        return escalate("Missing-item claims are not covered by the policy", policy_chunks, "7")

    return escalate("Unsupported shipping issue")
