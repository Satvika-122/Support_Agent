from __future__ import annotations

from datetime import date, datetime, timezone
from unittest import TestCase

from app.domain import EligibilityResult, Order, OrderItem, OrderStatus, PaymentMethod, PolicyChunk, ToolResult
from app.tools import (
    ConversationSummaryTool,
    CreateEscalationTool,
    EvaluateCancellationTool,
    EvaluateExchangeTool,
    EvaluateRefundTool,
    EvaluateReturnTool,
    EvaluateShippingTool,
    LookupOrderTool,
    RetrievePolicyTool,
    ToolRegistry,
)
from app.tools.exceptions import ToolNotFound


class ToolTests(TestCase):
    def test_lookup_order_calls_repository_and_returns_tool_result(self) -> None:
        repository = _FakeOrdersRepository({"TR-4530": _order("TR-4530")})
        tool = LookupOrderTool(repository)  # type: ignore[arg-type]

        result = tool.execute({"order_id": "TR-4530"})

        self.assert_tool_result(result, "lookup_order", success=True)
        self.assertEqual(repository.calls, ["TR-4530"])
        self.assertEqual(result.data["order"]["order_id"], "TR-4530")

    def test_lookup_order_failure_is_structured(self) -> None:
        tool = LookupOrderTool(_FakeOrdersRepository({}))  # type: ignore[arg-type]

        result = tool.execute({"order_id": "TR-9999"})

        self.assert_tool_result(result, "lookup_order", success=False)
        self.assertIn("KeyError", result.error or "")

    def test_retrieve_policy_calls_retriever_and_returns_chunks(self) -> None:
        retriever = _FakeRetriever((_chunk("2"),))
        tool = RetrievePolicyTool(retriever)  # type: ignore[arg-type]

        result = tool.execute({"query": "return policy", "top_k": 1})

        self.assert_tool_result(result, "retrieve_policy", success=True)
        self.assertEqual(retriever.calls, [("return policy", 1)])
        self.assertEqual(result.data["policy_chunks"][0]["section_id"], "2")

    def test_evaluate_return_calls_business_rules_only(self) -> None:
        rules = _FakeBusinessRules()
        tool = EvaluateReturnTool(rules)  # type: ignore[arg-type]

        result = tool.execute({"order_id": "TR-4530", "request_date": "2026-08-04"})

        self.assert_tool_result(result, "evaluate_return", success=True)
        self.assertEqual(rules.calls[0][0], "evaluate_return")
        self.assertEqual(result.data["eligibility_result"]["decision"], "RETURN_ALLOWED")

    def test_evaluate_exchange_calls_business_rules(self) -> None:
        rules = _FakeBusinessRules(decision="EXCHANGE_ONLY")
        result = EvaluateExchangeTool(rules).execute({"order_id": "TR-4530"})  # type: ignore[arg-type]

        self.assert_tool_result(result, "evaluate_exchange", success=True)
        self.assertEqual(rules.calls[0][0], "evaluate_exchange")
        self.assertEqual(result.data["eligibility_result"]["decision"], "EXCHANGE_ONLY")

    def test_evaluate_refund_calls_business_rules(self) -> None:
        rules = _FakeBusinessRules()
        result = EvaluateRefundTool(rules).execute({"order_id": "TR-4530", "due_to_trendly_error": True})  # type: ignore[arg-type]

        self.assert_tool_result(result, "evaluate_refund", success=True)
        self.assertEqual(rules.calls[0][0], "evaluate_refund")

    def test_evaluate_shipping_calls_business_rules(self) -> None:
        rules = _FakeBusinessRules()
        result = EvaluateShippingTool(rules).execute({"order_id": "TR-4530", "issue": "delayed_shipment"})  # type: ignore[arg-type]

        self.assert_tool_result(result, "evaluate_shipping", success=True)
        self.assertEqual(rules.calls[0][0], "evaluate_shipping_issue")

    def test_evaluate_cancellation_calls_business_rules(self) -> None:
        rules = _FakeBusinessRules()
        result = EvaluateCancellationTool(rules).execute({"order_id": "TR-4530"})  # type: ignore[arg-type]

        self.assert_tool_result(result, "evaluate_cancellation", success=True)
        self.assertEqual(rules.calls[0][0], "evaluate_cancellation")

    def test_create_escalation_returns_ticket_data(self) -> None:
        result = CreateEscalationTool().execute({"reason": "lost parcel", "summary": "TR-4526 lost", "priority": "HIGH"})

        self.assert_tool_result(result, "create_escalation", success=True)
        self.assertEqual(result.data["escalation_ticket"]["priority"], "HIGH")

    def test_conversation_summary_returns_structured_summary(self) -> None:
        result = ConversationSummaryTool().execute(
            {"history": [{"role": "user", "content": "Where is my order?"}, {"role": "assistant", "content": "..."}]}
        )

        self.assert_tool_result(result, "conversation_summary", success=True)
        self.assertEqual(result.data["summary"]["turn_count"], 2)
        self.assertEqual(result.data["summary"]["last_user_message"], "Where is my order?")

    def test_tools_do_not_generate_natural_language_payloads(self) -> None:
        rules = _FakeBusinessRules()
        tools = (
            EvaluateReturnTool(rules),  # type: ignore[arg-type]
            EvaluateRefundTool(rules),  # type: ignore[arg-type]
            CreateEscalationTool(),
        )

        results = (
            tools[0].execute({"order_id": "TR-4530"}),
            tools[1].execute({"order_id": "TR-4530"}),
            tools[2].execute({"reason": "needs human", "summary": "customer asks for human", "priority": "LOW"}),
        )

        for result in results:
            self.assertIsInstance(result, ToolResult)
            self.assertIsInstance(result.data, dict)
            self.assertNotIn("message", result.data)
            self.assertNotIn("response", result.data)

    def test_registry_executes_registered_tool(self) -> None:
        registry = ToolRegistry((ConversationSummaryTool(),))

        result = registry.execute("conversation_summary", {"history": []})

        self.assert_tool_result(result, "conversation_summary", success=True)

    def test_registry_rejects_unknown_tool(self) -> None:
        registry = ToolRegistry(())

        with self.assertRaisesRegex(ToolNotFound, "tool not found"):
            registry.execute("missing", {})

    def test_registry_is_immutable(self) -> None:
        registry = ToolRegistry((ConversationSummaryTool(),))

        with self.assertRaisesRegex(AttributeError, "read-only"):
            registry.anything = object()  # type: ignore[attr-defined]

    def assert_tool_result(self, result: ToolResult, tool_name: str, *, success: bool) -> None:
        self.assertIsInstance(result, ToolResult)
        self.assertEqual(result.tool_name, tool_name)
        self.assertEqual(result.success, success)


class _FakeOrdersRepository:
    def __init__(self, orders: dict[str, Order]) -> None:
        self._orders = orders
        self.calls: list[str] = []

    def get_order(self, order_id: str) -> Order:
        self.calls.append(order_id)
        return self._orders[order_id]


class _FakeRetriever:
    def __init__(self, chunks: tuple[PolicyChunk, ...]) -> None:
        self._chunks = chunks
        self.calls: list[tuple[str, int]] = []

    def retrieve(self, query: str, top_k: int = 3) -> list[PolicyChunk]:
        self.calls.append((query, top_k))
        return list(self._chunks)


class _FakeBusinessRules:
    def __init__(self, decision: str = "RETURN_ALLOWED") -> None:
        self._decision = decision
        self.calls: list[tuple[str, str]] = []

    def evaluate_return(self, order_id: str, **kwargs: object) -> EligibilityResult:
        self.calls.append(("evaluate_return", order_id))
        return _eligibility(self._decision)

    def evaluate_exchange(self, order_id: str, **kwargs: object) -> EligibilityResult:
        self.calls.append(("evaluate_exchange", order_id))
        return _eligibility(self._decision)

    def evaluate_refund(self, order_id: str, **kwargs: object) -> EligibilityResult:
        self.calls.append(("evaluate_refund", order_id))
        return _eligibility(self._decision)

    def evaluate_shipping_issue(self, order_id: str, **kwargs: object) -> EligibilityResult:
        self.calls.append(("evaluate_shipping_issue", order_id))
        return _eligibility(self._decision)

    def evaluate_cancellation(self, order_id: str) -> EligibilityResult:
        self.calls.append(("evaluate_cancellation", order_id))
        return _eligibility(self._decision)


def _eligibility(decision: str) -> EligibilityResult:
    return EligibilityResult(
        eligible=decision != "RETURN_DENIED",
        decision=decision,  # type: ignore[arg-type]
        reason="structured deterministic decision",
        policy_reference="2",
        requires_human=decision == "ESCALATE",
    )


def _chunk(section_id: str) -> PolicyChunk:
    return PolicyChunk(
        chunk_id=f"policy:{section_id}",
        section_id=section_id,
        heading="Returns",
        content="Policy content",
    )


def _order(order_id: str) -> Order:
    return Order(
        order_id=order_id,
        customer_id="C-100",
        status=OrderStatus.DELIVERED,
        placed_at=datetime(2026, 7, 20, 10, 14, tzinfo=timezone.utc),
        delivered_at=datetime(2026, 7, 26, 10, 0, tzinfo=timezone.utc),
        expected_delivery=date(2026, 7, 27),
        carrier="BlueDart",
        tracking_number="BD8871990012",
        payment_method=PaymentMethod.CREDIT_CARD,
        shipping_city="Mumbai",
        items=(
            OrderItem(
                sku="TR-KRT-033",
                name="Block-Print Kurta",
                category="apparel",
                size="L",
                qty=1,
                price=2199,
                final_sale=False,
            ),
        ),
        total=2199,
    )
