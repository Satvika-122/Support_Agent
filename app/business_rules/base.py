"""Shared primitives for deterministic rule evaluation."""

from __future__ import annotations

from datetime import date, datetime

from app.domain import EligibilityResult, Order, OrderItem, PolicyChunk

NON_RETURNABLE_CATEGORY_KEYWORDS = (
    "innerwear",
    "socks",
    "jewellery",
    "beauty",
    "fragrance",
    "face mask",
    "gift card",
)


def allow(reason: str, chunks: tuple[PolicyChunk, ...], fallback_reference: str) -> EligibilityResult:
    return EligibilityResult(
        eligible=True,
        decision="RETURN_ALLOWED",
        reason=reason,
        policy_reference=policy_reference(chunks, fallback_reference),
    )


def deny(reason: str, chunks: tuple[PolicyChunk, ...], fallback_reference: str) -> EligibilityResult:
    return EligibilityResult(
        eligible=False,
        decision="RETURN_DENIED",
        reason=reason,
        policy_reference=policy_reference(chunks, fallback_reference),
    )


def exchange_only(reason: str, chunks: tuple[PolicyChunk, ...], fallback_reference: str) -> EligibilityResult:
    return EligibilityResult(
        eligible=True,
        decision="EXCHANGE_ONLY",
        reason=reason,
        policy_reference=policy_reference(chunks, fallback_reference),
    )


def escalate(reason: str, chunks: tuple[PolicyChunk, ...] = (), fallback_reference: str | None = None) -> EligibilityResult:
    return EligibilityResult(
        eligible=False,
        decision="ESCALATE",
        reason=reason,
        policy_reference=policy_reference(chunks, fallback_reference) if fallback_reference else None,
        requires_human=True,
    )


def policy_reference(chunks: tuple[PolicyChunk, ...], fallback_reference: str) -> str:
    section_ids = tuple(dict.fromkeys(chunk.section_id for chunk in chunks if chunk.section_id))
    if section_ids:
        return ", ".join(section_ids)
    return fallback_reference


def require_policy(chunks: tuple[PolicyChunk, ...], fallback_reference: str) -> EligibilityResult | None:
    if chunks:
        return None
    return escalate("Missing policy evidence for deterministic decision", fallback_reference=fallback_reference)


def select_item(order: Order, item_sku: str | None, item_hint: str | None = None) -> OrderItem | EligibilityResult:
    if item_sku is None:
        if len(order.items) == 1:
            return order.items[0]
        if item_hint:
            matches = tuple(item for item in order.items if _item_matches_hint(item, item_hint))
            if len(matches) == 1:
                return matches[0]
            if len(matches) > 1:
                return escalate("Multiple items match the request; item SKU is required")
        return escalate("Missing item SKU for multi-item order")

    for item in order.items:
        if item.sku == item_sku:
            return item
    return escalate("Requested item is not present in the order")


def _item_matches_hint(item: OrderItem, item_hint: str) -> bool:
    normalized_hint = item_hint.lower()
    if item.sku.lower() in normalized_hint:
        return True
    searchable_values = (item.name, item.category)
    return any(value.lower() in normalized_hint for value in searchable_values) or any(
        len(token) >= 3 and token in normalized_hint
        for value in searchable_values
        for token in value.lower().replace("-", " ").split()
    )


def is_non_returnable(item: OrderItem) -> bool:
    category = item.category.lower()
    name = item.name.lower()
    return any(keyword in category or keyword in name for keyword in NON_RETURNABLE_CATEGORY_KEYWORDS)


def request_date_or_today(request_date: date | None) -> date:
    return request_date or date.today()


def delivered_date(order: Order) -> date | None:
    if order.delivered_at is None:
        return None
    if isinstance(order.delivered_at, datetime):
        return order.delivered_at.date()
    return order.delivered_at


def calendar_days_after(start: date, end: date) -> int:
    return (end - start).days


def business_days_after(start: date, end: date) -> int:
    if end <= start:
        return 0
    business_days = 0
    current = start
    while current < end:
        current = date.fromordinal(current.toordinal() + 1)
        if current.weekday() < 5:
            business_days += 1
    return business_days
