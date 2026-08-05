"""Deterministic address-change policy rules."""

from __future__ import annotations

from app.domain import EligibilityResult, Order, OrderStatus, PolicyChunk

from app.business_rules.base import allow, deny, require_policy


def evaluate_address_change(order: Order, policy_chunks: tuple[PolicyChunk, ...]) -> EligibilityResult:
    policy_missing = require_policy(policy_chunks, "1.7")
    if policy_missing is not None:
        return policy_missing

    if order.status in (
        OrderStatus.IN_TRANSIT,
        OrderStatus.PARTIALLY_SHIPPED,
        OrderStatus.DELAYED,
        OrderStatus.LOST_IN_TRANSIT,
        OrderStatus.DELIVERED,
    ):
        return deny(
            "Delivery address cannot be changed after dispatch; the customer must refuse delivery and reorder",
            policy_chunks,
            "1.7",
        )

    if order.status == OrderStatus.CANCELLED:
        return deny("Cancelled orders cannot have delivery address changes", policy_chunks, "1.7")

    return allow("Delivery address can be changed before dispatch", policy_chunks, "1.7")
