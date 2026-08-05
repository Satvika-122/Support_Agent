"""Deterministic refund policy rules."""

from __future__ import annotations

from app.domain import EligibilityResult, Order, OrderStatus, PaymentMethod, PolicyChunk

from app.business_rules.base import allow, deny, escalate, require_policy

_REFUND_DETAILS = {
    PaymentMethod.PREPAID_CARD: "Refund goes to the original card in 5-7 business days after inspection",
    PaymentMethod.CREDIT_CARD: "Refund goes to the original card in 5-7 business days after inspection",
    PaymentMethod.UPI: "Refund goes to the original UPI ID in 3-5 business days after inspection",
    PaymentMethod.CASH_ON_DELIVERY: "Cash-on-delivery refund requires bank transfer or store credit setup by a human agent",
    PaymentMethod.STORE_CREDIT: "Refund goes to store credit immediately after inspection",
}


def evaluate_refund(
    order: Order,
    policy_chunks: tuple[PolicyChunk, ...],
    *,
    due_to_trendly_error: bool = False,
    store_credit_requested: bool = False,
) -> EligibilityResult:
    policy_missing = require_policy(policy_chunks, "3")
    if policy_missing is not None:
        return policy_missing

    if any(item.final_sale for item in order.items):
        return deny("Final sale items are not eligible for refunds or store credit; size exchange only is allowed", policy_chunks, "2.4")

    if order.status == OrderStatus.LOST_IN_TRANSIT:
        return escalate("Lost parcels are handled by a human support agent and resolved by replacement or full refund at the customer's choice", policy_chunks, "1.6")

    if order.status == OrderStatus.CANCELLED and order.refund_status:
        return allow(f"Cancellation refund status is {order.refund_status}", policy_chunks, "3")

    if store_credit_requested and order.status == OrderStatus.DELAYED:
        return allow("Delayed order qualifies for 250 store credit on request", policy_chunks, "1.5")

    if order.payment_method == PaymentMethod.CASH_ON_DELIVERY:
        return escalate(_REFUND_DETAILS[order.payment_method], policy_chunks, "3.3")

    shipping_fee_detail = (
        "Original shipping fee is refundable because the return is due to Trendly error"
        if due_to_trendly_error
        else "Original shipping fee is not refunded for change-of-mind returns"
    )
    return allow(f"{_REFUND_DETAILS[order.payment_method]}; {shipping_fee_detail}", policy_chunks, "3.1")
