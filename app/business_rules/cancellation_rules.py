"""Deterministic cancellation-related rules."""

from __future__ import annotations

from app.domain import EligibilityResult, Order, OrderStatus, PolicyChunk

from app.business_rules.base import deny, escalate, require_policy


def evaluate_cancellation(order: Order, policy_chunks: tuple[PolicyChunk, ...]) -> EligibilityResult:
    policy_missing = require_policy(policy_chunks, "2.6, 3")
    if policy_missing is not None:
        return policy_missing

    if order.status == OrderStatus.CANCELLED:
        return deny("Order is already cancelled; no return can be raised against it", policy_chunks, "2.6")

    if order.status in (OrderStatus.DELIVERED, OrderStatus.IN_TRANSIT, OrderStatus.PARTIALLY_SHIPPED, OrderStatus.DELAYED):
        return escalate("Cancellation eligibility after dispatch is not covered by the policy", policy_chunks, "7")

    return escalate("Cancellation eligibility cannot be determined from order status", policy_chunks, "7")
