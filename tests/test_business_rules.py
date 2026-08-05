from __future__ import annotations

from datetime import date, datetime, timezone
from unittest import TestCase

from app.business_rules import BusinessRulesEngine
from app.domain import EligibilityResult, Order, OrderItem, OrderStatus, PaymentMethod, PolicyChunk


class BusinessRulesEngineTests(TestCase):
    def test_eligible_return_within_window(self) -> None:
        engine = _engine({"TR-4530": _order("TR-4530", delivered=date(2026, 7, 26))})

        result = engine.evaluate_return("TR-4530", request_date=date(2026, 8, 4))

        self.assert_result(result, eligible=True, decision="RETURN_ALLOWED", requires_human=False)
        self.assertIn("eligible for return", result.reason)

    def test_return_outside_thirty_day_window_is_denied(self) -> None:
        engine = _engine({"TR-4523": _order("TR-4523", delivered=date(2026, 6, 5))})

        result = engine.evaluate_return("TR-4523", request_date=date(2026, 8, 4))

        self.assert_result(result, eligible=False, decision="RETURN_DENIED")
        self.assertIn("outside the 30-day window", result.reason)

    def test_final_sale_return_is_exchange_only(self) -> None:
        order = _order("TR-4528", delivered=date(2026, 7, 19), item=_item(final_sale=True))
        engine = _engine({"TR-4528": order})

        result = engine.evaluate_return("TR-4528", request_date=date(2026, 8, 4))

        self.assert_result(result, eligible=True, decision="EXCHANGE_ONLY")
        self.assertIn("Final sale", result.reason)

    def test_non_returnable_category_is_denied(self) -> None:
        order = _order("TR-4527", delivered=date(2026, 7, 23), item=_item(category="jewellery"))
        engine = _engine({"TR-4527": order})

        result = engine.evaluate_return("TR-4527", request_date=date(2026, 8, 4))

        self.assert_result(result, eligible=False, decision="RETURN_DENIED")
        self.assertIn("non-returnable", result.reason)

    def test_multi_item_return_uses_item_hint_when_unique(self) -> None:
        order = _order(
            "TR-4522",
            delivered=date(2026, 7, 14),
            items=(
                _item(sku="TR-TSH-002", category="apparel"),
                _item(sku="TR-SOK-031", name="Ankle Socks 3-pack", category="innerwear"),
            ),
        )
        engine = _engine({"TR-4522": order})

        socks_result = engine.evaluate_return("TR-4522", item_hint="Can I return socks?")
        tee_result = engine.evaluate_return("TR-4522", item_hint="Can I return tee?")

        self.assert_result(socks_result, eligible=False, decision="RETURN_DENIED")
        self.assertIn("non-returnable", socks_result.reason)
        self.assert_result(tee_result, eligible=True, decision="RETURN_ALLOWED")

    def test_wrong_item_overrides_final_sale_and_non_returnable_category(self) -> None:
        item = _item(category="jewellery", final_sale=True)
        order = _order("TR-WRONG", delivered=date(2026, 8, 1), item=item)
        engine = _engine({"TR-WRONG": order})

        result = engine.evaluate_return(
            "TR-WRONG",
            issue="wrong_item",
            reported_at=date(2026, 8, 2),
            photos_provided=True,
        )

        self.assert_result(result, eligible=True, decision="RETURN_ALLOWED")
        self.assertIn("Trendly error", result.reason)

    def test_damaged_item_requires_report_date(self) -> None:
        engine = _engine({"TR-DAMAGED": _order("TR-DAMAGED", delivered=date(2026, 8, 1))})

        result = engine.evaluate_return("TR-DAMAGED", issue="damaged_item", photos_provided=True)

        self.assert_result(result, eligible=False, decision="ESCALATE", requires_human=True)
        self.assertIn("Missing report date", result.reason)

    def test_damaged_item_requires_photos(self) -> None:
        engine = _engine({"TR-DAMAGED": _order("TR-DAMAGED", delivered=date(2026, 8, 1))})

        result = engine.evaluate_return("TR-DAMAGED", issue="damaged_item", reported_at=date(2026, 8, 2))

        self.assert_result(result, eligible=False, decision="ESCALATE", requires_human=True)
        self.assertIn("Photographs", result.reason)

    def test_damaged_item_after_reporting_window_is_denied(self) -> None:
        engine = _engine({"TR-DAMAGED": _order("TR-DAMAGED", delivered=date(2026, 8, 1))})

        result = engine.evaluate_return(
            "TR-DAMAGED",
            issue="damaged_item",
            reported_at=date(2026, 8, 5),
            photos_provided=True,
        )

        self.assert_result(result, eligible=False, decision="RETURN_DENIED")
        self.assertIn("after 48 hours", result.reason)

    def test_missing_item_return_escalates_when_policy_is_silent(self) -> None:
        engine = _engine({"TR-MISSING": _order("TR-MISSING", delivered=date(2026, 8, 1))})

        result = engine.evaluate_return("TR-MISSING", issue="missing_item")

        self.assert_result(result, eligible=False, decision="ESCALATE", requires_human=True)

    def test_footwear_without_box_is_allowed_with_deduction(self) -> None:
        order = _order("TR-FOOT", delivered=date(2026, 8, 1), item=_item(category="footwear"))
        engine = _engine({"TR-FOOT": order})

        result = engine.evaluate_return("TR-FOOT", request_date=date(2026, 8, 4), original_shoe_box=False)

        self.assert_result(result, eligible=True, decision="RETURN_ALLOWED")
        self.assertIn("300 deduction", result.reason)

    def test_cancelled_order_return_is_denied(self) -> None:
        order = _order("TR-4529", status=OrderStatus.CANCELLED, delivered=None)
        engine = _engine({"TR-4529": order})

        result = engine.evaluate_return("TR-4529")

        self.assert_result(result, eligible=False, decision="RETURN_DENIED")
        self.assertIn("Cancelled orders", result.reason)

    def test_return_before_delivery_is_denied(self) -> None:
        order = _order("TR-4521", status=OrderStatus.IN_TRANSIT, delivered=None)
        engine = _engine({"TR-4521": order})

        result = engine.evaluate_return("TR-4521")

        self.assert_result(result, eligible=False, decision="RETURN_DENIED")
        self.assertIn("after delivery", result.reason)

    def test_multi_item_return_without_sku_escalates(self) -> None:
        order = _order(
            "TR-MULTI",
            delivered=date(2026, 8, 1),
            items=(_item(sku="SKU-1"), _item(sku="SKU-2")),
        )
        engine = _engine({"TR-MULTI": order})

        result = engine.evaluate_return("TR-MULTI")

        self.assert_result(result, eligible=False, decision="ESCALATE", requires_human=True)
        self.assertIn("Missing item SKU", result.reason)

    def test_size_exchange_is_allowed(self) -> None:
        engine = _engine({"TR-EX": _order("TR-EX", delivered=date(2026, 8, 1))})

        result = engine.evaluate_exchange("TR-EX", request_date=date(2026, 8, 4))

        self.assert_result(result, eligible=True, decision="EXCHANGE_ONLY")
        self.assertIn("size exchange", result.reason)

    def test_colour_exchange_is_denied(self) -> None:
        engine = _engine({"TR-EX": _order("TR-EX", delivered=date(2026, 8, 1))})

        result = engine.evaluate_exchange("TR-EX", exchange_type="colour")

        self.assert_result(result, eligible=False, decision="RETURN_DENIED")
        self.assertIn("size exchanges only", result.reason)

    def test_second_exchange_requires_human(self) -> None:
        engine = _engine({"TR-EX": _order("TR-EX", delivered=date(2026, 8, 1))})

        result = engine.evaluate_exchange("TR-EX", exchange_count=1)

        self.assert_result(result, eligible=False, decision="ESCALATE", requires_human=True)
        self.assertIn("Second exchange", result.reason)

    def test_unavailable_size_converts_exchange_to_refund(self) -> None:
        engine = _engine({"TR-EX": _order("TR-EX", delivered=date(2026, 8, 1))})

        result = engine.evaluate_exchange("TR-EX", requested_size_available=False)

        self.assert_result(result, eligible=True, decision="RETURN_ALLOWED")
        self.assertIn("converts to refund", result.reason)

    def test_delayed_shipment_qualifies_for_store_credit(self) -> None:
        order = _order("TR-4525", status=OrderStatus.DELAYED, delivered=None, expected_delivery=date(2026, 7, 15))
        engine = _engine({"TR-4525": order})

        result = engine.evaluate_shipping_issue("TR-4525", issue="delayed_shipment", request_date=date(2026, 8, 4))

        self.assert_result(result, eligible=True, decision="RETURN_ALLOWED")
        self.assertIn("250 store credit", result.reason)

    def test_not_yet_delayed_shipment_is_denied(self) -> None:
        order = _order("TR-SHIP", status=OrderStatus.IN_TRANSIT, delivered=None, expected_delivery=date(2026, 8, 3))
        engine = _engine({"TR-SHIP": order})

        result = engine.evaluate_shipping_issue("TR-SHIP", issue="delayed_shipment", request_date=date(2026, 8, 4))

        self.assert_result(result, eligible=False, decision="RETURN_DENIED")
        self.assertIn("not more than 3 business days", result.reason)

    def test_lost_parcel_escalates(self) -> None:
        order = _order("TR-4526", status=OrderStatus.LOST_IN_TRANSIT, delivered=None)
        engine = _engine({"TR-4526": order})

        result = engine.evaluate_shipping_issue("TR-4526", issue="lost_parcel")

        self.assert_result(result, eligible=False, decision="ESCALATE", requires_human=True)
        self.assertIn("human support", result.reason)

    def test_no_tracking_movement_for_ten_days_escalates(self) -> None:
        order = _order("TR-LOST", status=OrderStatus.IN_TRANSIT, delivered=None)
        engine = _engine({"TR-LOST": order})

        result = engine.evaluate_shipping_issue("TR-LOST", issue="lost_parcel", tracking_no_movement_days=10)

        self.assert_result(result, eligible=False, decision="ESCALATE", requires_human=True)
        self.assertIn("10 consecutive days", result.reason)

    def test_partial_shipment_missing_backordered_item_is_not_return_case(self) -> None:
        order = _order(
            "TR-4524",
            status=OrderStatus.PARTIALLY_SHIPPED,
            delivered=None,
            items=(
                _item(sku="TR-JNS-021", shipped=True),
                _item(sku="TR-BLT-005", shipped=False),
            ),
        )
        engine = _engine({"TR-4524": order})

        result = engine.evaluate_shipping_issue("TR-4524", issue="missing_item")

        self.assert_result(result, eligible=False, decision="RETURN_DENIED")
        self.assertIn("backordered", result.reason)

    def test_card_refund_timeline_is_allowed(self) -> None:
        engine = _engine({"TR-REF": _order("TR-REF", payment_method=PaymentMethod.CREDIT_CARD)})

        result = engine.evaluate_refund("TR-REF", due_to_trendly_error=True)

        self.assert_result(result, eligible=True, decision="RETURN_ALLOWED")
        self.assertIn("5-7 business days", result.reason)
        self.assertIn("shipping fee is refundable", result.reason)

    def test_final_sale_refund_is_denied_before_payment_routing(self) -> None:
        order = _order(
            "TR-4528",
            item=_item(final_sale=True),
            payment_method=PaymentMethod.CASH_ON_DELIVERY,
        )
        engine = _engine({"TR-4528": order})

        result = engine.evaluate_refund("TR-4528")

        self.assert_result(result, eligible=False, decision="RETURN_DENIED")
        self.assertFalse(result.requires_human)
        self.assertIn("Final sale", result.reason)
        self.assertIn("not eligible for refunds", result.reason)

    def test_cod_refund_escalates_for_secure_bank_details(self) -> None:
        engine = _engine({"TR-COD": _order("TR-COD", payment_method=PaymentMethod.CASH_ON_DELIVERY)})

        result = engine.evaluate_refund("TR-COD")

        self.assert_result(result, eligible=False, decision="ESCALATE", requires_human=True)
        self.assertIn("human agent", result.reason)

    def test_lost_parcel_refund_escalates_to_human(self) -> None:
        order = _order("TR-4526", status=OrderStatus.LOST_IN_TRANSIT, delivered=None)
        engine = _engine({"TR-4526": order})

        result = engine.evaluate_refund("TR-4526")

        self.assert_result(result, eligible=False, decision="ESCALATE", requires_human=True)
        self.assertIn("Lost parcels", result.reason)

    def test_delayed_store_credit_request_is_allowed(self) -> None:
        order = _order("TR-4525", status=OrderStatus.DELAYED, delivered=None)
        engine = _engine({"TR-4525": order})

        result = engine.evaluate_refund("TR-4525", store_credit_requested=True)

        self.assert_result(result, eligible=True, decision="RETURN_ALLOWED")
        self.assertIn("250 store credit", result.reason)

    def test_cancelled_refund_status_is_reported(self) -> None:
        order = _order("TR-4529", status=OrderStatus.CANCELLED, delivered=None, refund_status="processed")
        engine = _engine({"TR-4529": order})

        result = engine.evaluate_refund("TR-4529")

        self.assert_result(result, eligible=True, decision="RETURN_ALLOWED")
        self.assertIn("processed", result.reason)

    def test_store_credit_refund_is_immediate(self) -> None:
        engine = _engine({"TR-SC": _order("TR-SC", payment_method=PaymentMethod.STORE_CREDIT)})

        result = engine.evaluate_refund("TR-SC")

        self.assert_result(result, eligible=True, decision="RETURN_ALLOWED")
        self.assertIn("immediately", result.reason)

    def test_cancelled_order_cancellation_evaluation_denies_return_action(self) -> None:
        order = _order("TR-4529", status=OrderStatus.CANCELLED, delivered=None)
        engine = _engine({"TR-4529": order})

        result = engine.evaluate_cancellation("TR-4529")

        self.assert_result(result, eligible=False, decision="RETURN_DENIED")
        self.assertIn("already cancelled", result.reason)

    def test_active_order_cancellation_escalates_when_policy_is_silent(self) -> None:
        engine = _engine({"TR-CAN": _order("TR-CAN", status=OrderStatus.IN_TRANSIT, delivered=None)})

        result = engine.evaluate_cancellation("TR-CAN")

        self.assert_result(result, eligible=False, decision="ESCALATE", requires_human=True)
        self.assertIn("not covered", result.reason)

    def test_delivered_order_address_change_is_denied(self) -> None:
        engine = _engine({"TR-4530": _order("TR-4530", status=OrderStatus.DELIVERED)})

        result = engine.evaluate_address_change("TR-4530")

        self.assert_result(result, eligible=False, decision="RETURN_DENIED")
        self.assertIn("after dispatch", result.reason)

    def test_missing_policy_chunks_escalates(self) -> None:
        engine = _engine({"TR-4530": _order("TR-4530", delivered=date(2026, 8, 1))}, chunks=())

        result = engine.evaluate_return("TR-4530")

        self.assert_result(result, eligible=False, decision="ESCALATE", requires_human=True)
        self.assertIn("Missing policy evidence", result.reason)

    def test_missing_order_escalates(self) -> None:
        engine = _engine({})

        result = engine.evaluate_return("TR-MISSING")

        self.assert_result(result, eligible=False, decision="ESCALATE", requires_human=True)
        self.assertIn("Order could not be loaded", result.reason)

    def test_retriever_failure_escalates(self) -> None:
        engine = BusinessRulesEngine(_FakeOrdersRepository({"TR-1": _order("TR-1")}), _FailingRetriever())

        result = engine.evaluate_return("TR-1")

        self.assert_result(result, eligible=False, decision="ESCALATE", requires_human=True)
        self.assertIn("Policy evidence", result.reason)

    def test_unsupported_return_issue_escalates(self) -> None:
        engine = _engine({"TR-1": _order("TR-1")})

        result = engine.evaluate_return("TR-1", issue="unknown")  # type: ignore[arg-type]

        self.assert_result(result, eligible=False, decision="ESCALATE", requires_human=True)

    def test_unsupported_exchange_type_escalates(self) -> None:
        engine = _engine({"TR-1": _order("TR-1")})

        result = engine.evaluate_exchange("TR-1", exchange_type="unknown")  # type: ignore[arg-type]

        self.assert_result(result, eligible=False, decision="ESCALATE", requires_human=True)

    def test_engine_is_immutable(self) -> None:
        engine = _engine({"TR-1": _order("TR-1")})

        with self.assertRaisesRegex(AttributeError, "read-only"):
            engine.anything = object()  # type: ignore[attr-defined]

    def assert_result(
        self,
        result: EligibilityResult,
        *,
        eligible: bool,
        decision: str,
        requires_human: bool = False,
    ) -> None:
        self.assertIsInstance(result, EligibilityResult)
        self.assertEqual(result.eligible, eligible)
        self.assertEqual(result.decision, decision)
        self.assertEqual(result.requires_human, requires_human)


class _FakeOrdersRepository:
    def __init__(self, orders: dict[str, Order]) -> None:
        self._orders = orders

    def get_order(self, order_id: str) -> Order:
        return self._orders[order_id]


class _FakeRetriever:
    def __init__(self, chunks: tuple[PolicyChunk, ...]) -> None:
        self._chunks = chunks
        self.queries: list[tuple[str, int]] = []

    def retrieve(self, query: str, top_k: int = 3) -> list[PolicyChunk]:
        self.queries.append((query, top_k))
        return list(self._chunks)


class _FailingRetriever:
    def retrieve(self, query: str, top_k: int = 3) -> list[PolicyChunk]:
        raise RuntimeError("retrieval failed")


def _engine(orders: dict[str, Order], chunks: tuple[PolicyChunk, ...] | None = None) -> BusinessRulesEngine:
    return BusinessRulesEngine(
        _FakeOrdersRepository(orders),  # type: ignore[arg-type]
        _FakeRetriever(_policy_chunks() if chunks is None else chunks),  # type: ignore[arg-type]
    )


def _policy_chunks() -> tuple[PolicyChunk, ...]:
    return (
        PolicyChunk(
            chunk_id="policy:returns",
            section_id="2",
            heading="Returns",
            content="Return window, non-returnable categories, final sale, footwear, cancelled orders.",
        ),
        PolicyChunk(
            chunk_id="policy:refunds",
            section_id="3",
            heading="Refunds",
            content="Refund timelines, shipping fees, cash-on-delivery refunds.",
        ),
        PolicyChunk(
            chunk_id="policy:exchanges",
            section_id="4",
            heading="Exchanges",
            content="Size exchanges only, availability, one exchange per item.",
        ),
        PolicyChunk(
            chunk_id="policy:shipping",
            section_id="1",
            heading="Shipping",
            content="Delayed orders, lost parcels, partial shipments.",
        ),
        PolicyChunk(
            chunk_id="policy:damaged",
            section_id="6",
            heading="Damaged or wrong items",
            content="48 hour reporting window and replacement or full refund.",
        ),
    )


def _item(
    *,
    sku: str = "TR-ITEM-001",
    name: str = "Everyday Cotton Tee",
    category: str = "apparel",
    final_sale: bool = False,
    shipped: bool | None = None,
) -> OrderItem:
    return OrderItem(
        sku=sku,
        name=name,
        category=category,
        size="M",
        qty=1,
        price=899,
        final_sale=final_sale,
        shipped=shipped,
    )


def _order(
    order_id: str,
    *,
    status: OrderStatus = OrderStatus.DELIVERED,
    delivered: date | None = date(2026, 8, 1),
    expected_delivery: date | None = date(2026, 8, 3),
    item: OrderItem | None = None,
    items: tuple[OrderItem, ...] | None = None,
    payment_method: PaymentMethod = PaymentMethod.CREDIT_CARD,
    refund_status: str | None = None,
) -> Order:
    delivered_at = (
        datetime(delivered.year, delivered.month, delivered.day, 10, 0, tzinfo=timezone.utc)
        if delivered is not None
        else None
    )
    return Order(
        order_id=order_id,
        customer_id="C-100",
        status=status,
        placed_at=datetime(2026, 7, 20, 10, 14, tzinfo=timezone.utc),
        delivered_at=delivered_at,
        expected_delivery=expected_delivery,
        carrier="BlueDart",
        tracking_number="BD8871209341",
        payment_method=payment_method,
        shipping_city="Bengaluru",
        items=items or (item or _item(),),
        total=899,
        refund_status=refund_status,
    )
