"""Facade for deterministic Trendly business-rule evaluation."""

from __future__ import annotations

from datetime import date
from typing import Callable

from app.business_rules.base import escalate
from app.business_rules.address_rules import evaluate_address_change
from app.business_rules.cancellation_rules import evaluate_cancellation
from app.business_rules.exchange_rules import evaluate_exchange
from app.business_rules.models import ExchangeType, ReturnIssue, ShippingIssue
from app.business_rules.refund_rules import evaluate_refund
from app.business_rules.return_rules import evaluate_return
from app.business_rules.shipping_rules import evaluate_shipping_issue
from app.domain import EligibilityResult, Order, PolicyChunk
from app.rag import Retriever
from app.repositories import OrdersRepository


class BusinessRulesEngine:
    """Deterministic policy decision engine over orders and retrieved policy evidence."""

    __slots__ = ("_orders_repository", "_retriever", "_initialized")

    def __init__(self, orders_repository: OrdersRepository, retriever: Retriever) -> None:
        object.__setattr__(self, "_orders_repository", orders_repository)
        object.__setattr__(self, "_retriever", retriever)
        object.__setattr__(self, "_initialized", True)

    def __setattr__(self, name: str, value: object) -> None:
        if getattr(self, "_initialized", False):
            raise AttributeError("BusinessRulesEngine is read-only")
        object.__setattr__(self, name, value)

    def evaluate_return(
        self,
        order_id: str,
        *,
        item_sku: str | None = None,
        item_hint: str | None = None,
        request_date: date | None = None,
        issue: ReturnIssue = "change_of_mind",
        reported_at: date | None = None,
        photos_provided: bool | None = None,
        original_shoe_box: bool | None = True,
    ) -> EligibilityResult:
        return self._with_order_and_policy(
            order_id,
            "return exchange damaged wrong defective final sale non-returnable window",
            lambda order, chunks: evaluate_return(
                order,
                chunks,
                item_sku=item_sku,
                item_hint=item_hint,
                request_date=request_date,
                issue=issue,
                reported_at=reported_at,
                photos_provided=photos_provided,
                original_shoe_box=original_shoe_box,
            ),
        )

    def evaluate_exchange(
        self,
        order_id: str,
        *,
        item_sku: str | None = None,
        item_hint: str | None = None,
        request_date: date | None = None,
        exchange_type: ExchangeType = "size",
        exchange_count: int = 0,
        requested_size_available: bool | None = True,
    ) -> EligibilityResult:
        return self._with_order_and_policy(
            order_id,
            "exchange size final sale non-returnable availability limit",
            lambda order, chunks: evaluate_exchange(
                order,
                chunks,
                item_sku=item_sku,
                item_hint=item_hint,
                request_date=request_date,
                exchange_type=exchange_type,
                exchange_count=exchange_count,
                requested_size_available=requested_size_available,
            ),
        )

    def evaluate_shipping_issue(
        self,
        order_id: str,
        *,
        issue: ShippingIssue,
        request_date: date | None = None,
        tracking_no_movement_days: int | None = None,
    ) -> EligibilityResult:
        return self._with_order_and_policy(
            order_id,
            "shipping delayed lost parcel partial shipment missing item",
            lambda order, chunks: evaluate_shipping_issue(
                order,
                chunks,
                issue=issue,
                request_date=request_date,
                tracking_no_movement_days=tracking_no_movement_days,
            ),
        )

    def evaluate_refund(
        self,
        order_id: str,
        *,
        due_to_trendly_error: bool = False,
        store_credit_requested: bool = False,
    ) -> EligibilityResult:
        return self._with_order_and_policy(
            order_id,
            "refund timeline payment method shipping fee cash on delivery",
            lambda order, chunks: evaluate_refund(
                order,
                chunks,
                due_to_trendly_error=due_to_trendly_error,
                store_credit_requested=store_credit_requested,
            ),
        )

    def evaluate_cancellation(self, order_id: str) -> EligibilityResult:
        return self._with_order_and_policy(
            order_id,
            "cancelled orders cancellation refunds dispatch",
            evaluate_cancellation,
        )

    def evaluate_address_change(self, order_id: str) -> EligibilityResult:
        return self._with_order_and_policy(
            order_id,
            "address changes before dispatch refuse delivery reorder",
            evaluate_address_change,
        )

    def _with_order_and_policy(
        self,
        order_id: str,
        policy_query: str,
        evaluator: Callable[[Order, tuple[PolicyChunk, ...]], EligibilityResult],
    ) -> EligibilityResult:
        try:
            order = self._orders_repository.get_order(order_id)
        except Exception:
            return escalate("Order could not be loaded for deterministic evaluation")

        try:
            chunks = tuple(self._retriever.retrieve(policy_query, top_k=5))
        except Exception:
            return escalate("Policy evidence could not be retrieved for deterministic evaluation")

        return evaluator(order, chunks)
