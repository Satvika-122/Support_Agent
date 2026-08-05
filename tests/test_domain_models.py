from datetime import date, datetime, timezone
from unittest import TestCase

from pydantic import ValidationError

from app.domain import (
    ConversationState,
    Customer,
    EligibilityResult,
    EscalationTicket,
    Order,
    OrderItem,
    OrderStatus,
    PaymentMethod,
    PolicyChunk,
    ToolResult,
)


class CustomerTests(TestCase):
    def test_customer_requires_valid_email_shape(self) -> None:
        with self.assertRaises(ValidationError):
            Customer(
                customer_id="C-100",
                name="Ananya Rao",
                email="ananya.example.com",
                phone="+91-98765-10001",
            )

    def test_customer_requires_non_empty_values_after_stripping(self) -> None:
        with self.assertRaises(ValidationError):
            Customer(
                customer_id=" ",
                name="Ananya Rao",
                email="ananya.rao@example.com",
                phone="+91-98765-10001",
            )

    def test_customer_is_json_serializable(self) -> None:
        customer = Customer(
            customer_id="C-100",
            name="Ananya Rao",
            email="ananya.rao@example.com",
            phone="+91-98765-10001",
        )

        self.assertEqual(customer.model_dump()["customer_id"], "C-100")
        self.assertIn('"customer_id":"C-100"', customer.model_dump_json())

    def test_domain_models_forbid_extra_fields(self) -> None:
        with self.assertRaises(ValidationError):
            Customer(
                customer_id="C-100",
                name="Ananya Rao",
                email="ananya.rao@example.com",
                phone="+91-98765-10001",
                loyalty_tier="gold",
            )


class OrderItemTests(TestCase):
    def test_order_item_requires_positive_quantity(self) -> None:
        with self.assertRaises(ValidationError):
            OrderItem(
                sku="TR-DRS-014",
                name="Linen Wrap Dress",
                category="apparel",
                size="M",
                qty=0,
                price=3499,
                final_sale=False,
            )

    def test_order_item_allows_backorder_metadata_from_json_shape(self) -> None:
        item = OrderItem(
            sku="TR-BLT-005",
            name="Woven Leather Belt",
            category="accessories",
            size="M",
            qty=1,
            price=1299,
            final_sale=False,
            shipped=False,
            backorder_eta="2026-08-09",
        )

        self.assertFalse(item.shipped)
        self.assertEqual(item.backorder_eta, date(2026, 8, 9))

    def test_order_item_rejects_string_quantity_in_strict_mode(self) -> None:
        with self.assertRaises(ValidationError):
            OrderItem(
                sku="TR-DRS-014",
                name="Linen Wrap Dress",
                category="apparel",
                size="M",
                qty="1",
                price=3499,
                final_sale=False,
            )


class OrderTests(TestCase):
    def test_order_normalizes_items_to_immutable_tuple(self) -> None:
        item = _item(qty=2)
        order = _order(items=[item])

        self.assertEqual(order.items, (item,))

    def test_order_parses_known_json_enum_and_datetime_values(self) -> None:
        order = _order(status="delivered", payment_method="credit_card")

        self.assertEqual(order.status, OrderStatus.DELIVERED)
        self.assertEqual(order.payment_method, PaymentMethod.CREDIT_CARD)
        self.assertEqual(order.placed_at, datetime(2026, 7, 20, 10, 14, tzinfo=timezone.utc))

    def test_order_parses_from_json_string(self) -> None:
        order = Order.model_validate_json(
            """
            {
                "order_id": "TR-4521",
                "customer_id": "C-100",
                "status": "in_transit",
                "placed_at": "2026-07-20T10:14:00Z",
                "delivered_at": null,
                "expected_delivery": "2026-07-31",
                "carrier": "BlueDart",
                "tracking_number": "BD8871209341",
                "payment_method": "prepaid_card",
                "shipping_city": "Bengaluru",
                "items": [
                    {
                        "sku": "TR-DRS-014",
                        "name": "Linen Wrap Dress",
                        "category": "apparel",
                        "size": "M",
                        "qty": 1,
                        "price": 3499,
                        "final_sale": false
                    }
                ],
                "total": 3499
            }
            """
        )

        self.assertEqual(order.status, OrderStatus.IN_TRANSIT)
        self.assertEqual(order.expected_delivery, date(2026, 7, 31))
        self.assertIsInstance(order.items[0], OrderItem)

    def test_order_rejects_unknown_status_value(self) -> None:
        with self.assertRaises(ValidationError):
            _order(status="returned")

    def test_order_requires_at_least_one_item(self) -> None:
        with self.assertRaises(ValidationError):
            _order(items=[])

    def test_order_is_frozen(self) -> None:
        order = _order()

        with self.assertRaises(ValidationError):
            order.total = 1  # type: ignore[misc]


class EligibilityResultTests(TestCase):
    def test_eligibility_result_serializes_decision_contract(self) -> None:
        result = EligibilityResult(
            eligible=False,
            decision="ESCALATE",
            reason="Lost parcels require human support.",
            policy_reference="1.6",
            requires_human=True,
        )

        self.assertEqual(result.model_dump()["decision"], "ESCALATE")
        self.assertIn('"requires_human":true', result.model_dump_json())

    def test_eligibility_result_rejects_invalid_decision(self) -> None:
        with self.assertRaises(ValidationError):
            EligibilityResult(
                eligible=True,
                decision="REFUND_ALLOWED",
                reason="Unsupported decision.",
            )

    def test_eligibility_result_is_frozen(self) -> None:
        result = EligibilityResult(
            eligible=True,
            decision="RETURN_ALLOWED",
            reason="Within the return window.",
        )

        with self.assertRaises(ValidationError):
            result.eligible = False  # type: ignore[misc]


class ToolResultTests(TestCase):
    def test_tool_result_accepts_consistent_tool_envelope(self) -> None:
        result = ToolResult(
            tool_name="lookup_order",
            success=True,
            data={"order_id": "TR-4521"},
        )

        self.assertEqual(result.error, None)
        self.assertEqual(result.model_dump()["data"]["order_id"], "TR-4521")

    def test_tool_result_requires_data_to_be_dict(self) -> None:
        with self.assertRaises(ValidationError):
            ToolResult(
                tool_name="lookup_order",
                success=True,
                data=[],
            )


class PolicyChunkTests(TestCase):
    def test_policy_chunk_represents_retrieved_policy_text(self) -> None:
        chunk = PolicyChunk(
            chunk_id="policy-1.6",
            section_id="1.returns.1.6-lost-parcels",
            heading="1.6 Lost parcels",
            parent_headings=("2. Returns",),
            content="Lost parcels are handled by a human support agent.",
        )

        self.assertIn('"chunk_id":"policy-1.6"', chunk.model_dump_json())
        self.assertEqual(chunk.parent_headings, ("2. Returns",))

    def test_policy_chunk_rejects_empty_content(self) -> None:
        with self.assertRaises(ValidationError):
            PolicyChunk(
                chunk_id="policy-1.6",
                section_id="1.returns.1.6-lost-parcels",
                heading="1.6 Lost parcels",
                content="",
            )


class EscalationTicketTests(TestCase):
    def test_escalation_ticket_serializes_priority_contract(self) -> None:
        ticket = EscalationTicket(
            reason="Lost parcel",
            summary="Carrier marked TR-4526 as lost in transit.",
            priority="HIGH",
        )

        self.assertEqual(ticket.priority, "HIGH")
        self.assertIn('"priority":"HIGH"', ticket.model_dump_json())

    def test_escalation_ticket_rejects_invalid_priority(self) -> None:
        with self.assertRaises(ValidationError):
            EscalationTicket(
                reason="Lost parcel",
                summary="Carrier marked TR-4526 as lost in transit.",
                priority="URGENT",
            )


class ConversationStateTests(TestCase):
    def test_conversation_state_holds_memory_contract(self) -> None:
        state = ConversationState(
            session_id="session-1",
            history=[{"role": "user", "content": "Where is my order?"}],
            last_order_id="TR-4521",
            last_customer_id="C-100",
            last_intent="order_status",
        )

        self.assertEqual(state.history[0]["role"], "user")
        self.assertIn('"last_order_id":"TR-4521"', state.model_dump_json())

    def test_conversation_state_parses_from_json_string(self) -> None:
        state = ConversationState.model_validate_json(
            """
            {
                "session_id": "session-1",
                "history": [{"role": "user", "content": "Return TR-4530"}],
                "last_order_id": null,
                "last_customer_id": null,
                "last_intent": null
            }
            """
        )

        self.assertEqual(state.session_id, "session-1")
        self.assertEqual(state.history[0]["content"], "Return TR-4530")

    def test_conversation_state_is_frozen(self) -> None:
        state = ConversationState(session_id="session-1", history=[])

        with self.assertRaises(ValidationError):
            state.last_intent = "order_status"  # type: ignore[misc]


def _item(qty: int = 1) -> OrderItem:
    return OrderItem(
        sku="TR-DRS-014",
        name="Linen Wrap Dress",
        category="apparel",
        size="M",
        qty=qty,
        price=3499,
        final_sale=False,
    )


def _order(
    *,
    status: OrderStatus | str = OrderStatus.IN_TRANSIT,
    payment_method: PaymentMethod | str = PaymentMethod.PREPAID_CARD,
    items: list[OrderItem] | None = None,
) -> Order:
    return Order(
        order_id="TR-4521",
        customer_id="C-100",
        status=status,
        placed_at="2026-07-20T10:14:00Z",
        delivered_at=None,
        expected_delivery="2026-07-31",
        carrier="BlueDart",
        tracking_number="BD8871209341",
        payment_method=payment_method,
        shipping_city="Bengaluru",
        items=[_item()] if items is None else items,
        total=3499,
    )
