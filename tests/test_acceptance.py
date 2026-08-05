from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from unittest import TestCase

from app.business_rules import BusinessRulesEngine
from app.data.orders_loader import OrdersLoader
from app.data.policy_loader import PolicyLoader
from app.llm import PromptBuilder, ResponseGenerator
from app.llm.exceptions import LLMRequestError
from app.orchestration import Intent, Planner, ToolResultValidator
from app.rag import Retriever
from app.rag.embeddings import InvalidEmbeddingText
from app.repositories import OrdersRepository, PolicyRepository
from app.runtime import AgentRuntime
from app.tools import (
    ConversationSummaryTool,
    CreateEscalationTool,
    EvaluateAddressChangeTool,
    EvaluateCancellationTool,
    EvaluateExchangeTool,
    EvaluateRefundTool,
    EvaluateReturnTool,
    EvaluateShippingTool,
    LookupOrderTool,
    RetrievePolicyTool,
    ToolRegistry,
)


class EndToEndAcceptanceTests(TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.runtime = _build_acceptance_runtime()

    def test_acceptance_scenarios(self) -> None:
        failures: list[str] = []
        for index, scenario in enumerate(_scenarios()):
            with self.subTest(question=scenario.question):
                session_id = f"acceptance-{index}"
                plan = self.runtime._planner.plan(scenario.question, {})  # type: ignore[attr-defined]
                response = self.runtime.handle_message(session_id=session_id, user_message=scenario.question)

                actual_tools = list(plan.tool_sequence)
                actual_policy_retrieval = "retrieve_policy" in actual_tools
                passed = (
                    plan.detected_intent == scenario.intent
                    and actual_tools == scenario.tools
                    and actual_policy_retrieval == scenario.policy_retrieval
                    and scenario.answer_check(response.message)
                )
                if not passed:
                    failures.append(
                        "\n".join(
                            (
                                f"Question: {scenario.question}",
                                f"Expected intent: {scenario.intent.value}",
                                f"Actual intent: {plan.detected_intent.value}",
                                f"Expected tools: {scenario.tools}",
                                f"Actual tools: {actual_tools}",
                                f"Expected policy retrieval: {scenario.policy_retrieval}",
                                f"Actual policy retrieval: {actual_policy_retrieval}",
                                f"Actual response: {response.message}",
                            )
                        )
                    )

        self.assertEqual(failures, [])

    def test_multi_turn_memory_acceptance(self) -> None:
        session_id = "acceptance-memory"
        context: dict[str, object] = {}
        for scenario in _memory_scenarios():
            with self.subTest(question=scenario.question):
                plan = self.runtime._planner.plan(scenario.question, context)  # type: ignore[attr-defined]
                response = self.runtime.handle_message(session_id=session_id, user_message=scenario.question)
                state = self.runtime.load_session(session_id)
                context = {"order_id": state.last_order_id} if state.last_order_id else {}

                self.assertEqual(plan.detected_intent, scenario.intent)
                self.assertEqual(list(plan.tool_sequence), scenario.tools)
                self.assertEqual("retrieve_policy" in plan.tool_sequence, scenario.policy_retrieval)
                self.assertTrue(scenario.answer_check(response.message), response.message)
                self.assertEqual(state.last_order_id, "TR-4530")

    def test_final_sale_refund_follow_up_uses_previous_order_context(self) -> None:
        session_id = "acceptance-final-sale-refund"

        return_response = self.runtime.handle_message(
            session_id=session_id,
            user_message="return available on TR-4528?",
        )
        refund_response = self.runtime.handle_message(
            session_id=session_id,
            user_message="refund possible?",
        )

        self.assertTrue(_contains("Order TR-4528", "exchange only", "final sale")(return_response.message))
        self.assertTrue(refund_response.message.startswith("No."), refund_response.message)
        self.assertTrue(_contains("Final sale", "not eligible for refunds")(refund_response.message))
        self.assertEqual(self.runtime.load_session(session_id).last_order_id, "TR-4528")

    def test_damaged_item_follow_up_does_not_say_not_eligible(self) -> None:
        session_id = "acceptance-damaged-follow-up"

        self.runtime.handle_message(session_id=session_id, user_message="Can I return TR-4530?")
        response = self.runtime.handle_message(session_id=session_id, user_message="what if the item is damaged?")

        self.assertTrue(_contains("human support", "48 hours", "photographs")(response.message))
        self.assertNotIn("not eligible", response.message.lower())


class AcceptanceScenario:
    def __init__(
        self,
        question: str,
        intent: Intent,
        tools: list[str],
        policy_retrieval: bool,
        answer_check: Callable[[str], bool],
    ) -> None:
        self.question = question
        self.intent = intent
        self.tools = tools
        self.policy_retrieval = policy_retrieval
        self.answer_check = answer_check


class _DeterministicEmbeddingService:
    def embed_batch(self, texts: Sequence[str]) -> tuple[tuple[float, ...], ...]:
        return tuple(self._embedding(text) for text in texts)

    def embed(self, text: str) -> tuple[float, ...]:
        if not isinstance(text, str) or not text.strip():
            raise InvalidEmbeddingText("embedding text must be a non-empty string")
        return self._embedding(text)

    @staticmethod
    def _embedding(text: str) -> tuple[float, ...]:
        normalized = text.lower()
        return (
            _score(normalized, ("shipping", "delivery", "parcel", "address", "shipment", "dispatch")),
            _score(normalized, ("return", "final sale", "footwear", "beauty", "window")),
            _score(normalized, ("refund", "cod", "payment", "shipping fee", "store credit")),
            _score(normalized, ("exchange", "size", "availability", "second")),
            _score(normalized, ("damaged", "wrong", "defective", "incorrect")),
        )


class _FailingLLM:
    def generate(self, prompt: str) -> str:
        raise LLMRequestError("acceptance tests use deterministic fallback")


def _build_acceptance_runtime() -> AgentRuntime:
    orders_path = Path.home() / "Downloads" / "orders.json"
    policy_path = Path.home() / "Downloads" / "trendly_policy.md"
    orders_data = OrdersLoader(orders_path).load()
    policy_data = PolicyLoader(policy_path).load()
    orders_repository = OrdersRepository(orders_data)
    policy_repository = PolicyRepository(policy_data)
    retriever = Retriever(policy_repository, _DeterministicEmbeddingService())
    business_rules = BusinessRulesEngine(orders_repository, retriever)
    tool_registry = ToolRegistry(
        (
            LookupOrderTool(orders_repository),
            RetrievePolicyTool(retriever),
            EvaluateReturnTool(business_rules),
            EvaluateExchangeTool(business_rules),
            EvaluateRefundTool(business_rules),
            EvaluateShippingTool(business_rules),
            EvaluateCancellationTool(business_rules),
            EvaluateAddressChangeTool(business_rules),
            CreateEscalationTool(),
            ConversationSummaryTool(),
        )
    )
    return AgentRuntime(
        planner=Planner(tool_registry, ToolResultValidator()),
        response_generator=ResponseGenerator(PromptBuilder(), _FailingLLM()),
    )


def _scenarios() -> tuple[AcceptanceScenario, ...]:
    no_order = _contains("order id")
    return (
        AcceptanceScenario("Where is order TR-4530?", Intent.ORDER_LOOKUP, ["lookup_order"], False, _contains("TR-4530", "delivered")),
        AcceptanceScenario("Track order TR-4521.", Intent.ORDER_LOOKUP, ["lookup_order"], False, _contains("TR-4521", "in transit", "BlueDart")),
        AcceptanceScenario("Has TR-4530 been delivered?", Intent.ORDER_LOOKUP, ["lookup_order"], False, _contains("TR-4530", "delivered")),
        AcceptanceScenario("Who is the courier for TR-4521?", Intent.ORDER_LOOKUP, ["lookup_order"], False, _contains("courier", "BlueDart")),
        AcceptanceScenario("What is the tracking number of TR-4521?", Intent.ORDER_LOOKUP, ["lookup_order"], False, _contains("BD8871209341")),
        AcceptanceScenario("What is the expected delivery for TR-4521?", Intent.ORDER_LOOKUP, ["lookup_order"], False, _contains("2026-07-31")),
        AcceptanceScenario("Can I return TR-4530?", Intent.RETURN, ["lookup_order", "retrieve_policy", "evaluate_return"], True, _contains("yes", "eligible", "TR-4530")),
        AcceptanceScenario("Am I eligible?", Intent.UNKNOWN, [], False, _contains("not sure")),
        AcceptanceScenario("What is the return window?", Intent.POLICY, ["retrieve_policy"], True, _contains("30 calendar days", "delivery date")),
        AcceptanceScenario("Can I return TR-4522?", Intent.RETURN, ["lookup_order", "retrieve_policy", "evaluate_return"], True, _contains("human support", "item SKU")),
        AcceptanceScenario("Can I return socks in TR-4522?", Intent.RETURN, ["lookup_order", "retrieve_policy", "evaluate_return"], True, _contains("no", "non-returnable")),
        AcceptanceScenario("Can I return tee in TR-4522?", Intent.RETURN, ["lookup_order", "retrieve_policy", "evaluate_return"], True, _contains("yes", "TR-4522", "eligible")),
        AcceptanceScenario("Can I return TR-4523?", Intent.RETURN, ["lookup_order", "retrieve_policy", "evaluate_return"], True, _contains("no", "outside the 30-day window")),
        AcceptanceScenario("Can I return TR-4528?", Intent.RETURN, ["lookup_order", "retrieve_policy", "evaluate_return"], True, _contains("exchange only", "final sale")),
        AcceptanceScenario("I received the wrong item.", Intent.RETURN, [], False, no_order),
        AcceptanceScenario("My item arrived damaged.", Intent.RETURN, [], False, no_order),
        AcceptanceScenario("Can I exchange or return TR-4530 because it is damaged?", Intent.RETURN, ["lookup_order", "retrieve_policy", "evaluate_return"], True, _contains("escalating", "48 hours", "photographs")),
        AcceptanceScenario("One item is missing.", Intent.SHIPPING, [], False, no_order),
        AcceptanceScenario("Can I exchange TR-4530?", Intent.EXCHANGE, ["lookup_order", "evaluate_exchange"], False, _contains("exchange only", "TR-4530")),
        AcceptanceScenario("Can I exchange TR-4530 for another size?", Intent.EXCHANGE, ["lookup_order", "evaluate_exchange"], False, _contains("one size exchange")),
        AcceptanceScenario("Can I exchange TR-4530 twice?", Intent.EXCHANGE, ["lookup_order", "evaluate_exchange"], False, _contains("human support", "second exchange")),
        AcceptanceScenario("Can I exchange for an unavailable size?", Intent.EXCHANGE, [], False, no_order),
        AcceptanceScenario("When will I receive my refund for TR-4530?", Intent.REFUND, ["lookup_order", "evaluate_refund"], False, _contains("5-7 business days")),
        AcceptanceScenario("How will I receive my refund for TR-4530?", Intent.REFUND, ["lookup_order", "evaluate_refund"], False, _contains("original card")),
        AcceptanceScenario("How does COD refund work for TR-4523?", Intent.REFUND, ["lookup_order", "evaluate_refund"], False, _contains("human support", "cash-on-delivery")),
        AcceptanceScenario("Is shipping fee refunded for TR-4530?", Intent.REFUND, ["lookup_order", "evaluate_refund"], False, _contains("not refunded")),
        AcceptanceScenario("Shipment delayed for TR-4525.", Intent.SHIPPING, ["lookup_order", "evaluate_shipping"], False, _contains("250 store credit")),
        AcceptanceScenario("Can I get store credit for TR-4525?", Intent.REFUND, ["lookup_order", "evaluate_refund"], False, _contains("250 store credit")),
        AcceptanceScenario("My parcel TR-4526 is lost.", Intent.SHIPPING, ["lookup_order", "evaluate_shipping"], False, _contains("human support", "lost")),
        AcceptanceScenario("Refund for lost TR-4526?", Intent.REFUND, ["lookup_order", "evaluate_refund"], False, _contains("human support", "lost parcels")),
        AcceptanceScenario("What about backorder on TR-4524?", Intent.ORDER_LOOKUP, ["lookup_order"], False, _contains("TR-4524", "partially shipped")),
        AcceptanceScenario("Partial shipment for TR-4524.", Intent.SHIPPING, ["lookup_order", "evaluate_shipping"], False, _contains("not more than 3 business days")),
        AcceptanceScenario("Can I cancel before dispatch?", Intent.CANCELLATION, [], False, no_order),
        AcceptanceScenario("Can I cancel after dispatch for TR-4521?", Intent.CANCELLATION, ["lookup_order", "evaluate_cancellation"], False, _contains("human support", "not covered")),
        AcceptanceScenario("Can I cancel order TR-4521?", Intent.CANCELLATION, ["lookup_order", "evaluate_cancellation"], False, _contains("human support")),
        AcceptanceScenario("Can I change my address for TR-4521?", Intent.ADDRESS_CHANGE, ["lookup_order", "retrieve_policy", "evaluate_address_change"], True, _contains("no", "after dispatch")),
        AcceptanceScenario("Update delivery address.", Intent.ADDRESS_CHANGE, [], False, no_order),
        AcceptanceScenario("What is the return policy?", Intent.POLICY, ["retrieve_policy"], True, _contains("30 calendar days", "unworn")),
        AcceptanceScenario("What is the exchange policy?", Intent.POLICY, ["retrieve_policy"], True, _contains("size exchanges only", "one exchange")),
        AcceptanceScenario("What is the final sale policy?", Intent.POLICY, ["retrieve_policy"], True, _contains("final sale", "size exchange only")),
        AcceptanceScenario("Are beauty products returnable?", Intent.POLICY, ["retrieve_policy"], True, _contains("no", "beauty", "non-returnable")),
        AcceptanceScenario("What is the footwear policy?", Intent.POLICY, ["retrieve_policy"], True, _contains("footwear", "shoe box")),
        AcceptanceScenario("What is the lost parcel policy?", Intent.POLICY, ["retrieve_policy"], True, _contains("lost")),
        AcceptanceScenario("What is the COD refund policy?", Intent.POLICY, ["retrieve_policy"], True, _contains("cash-on-delivery")),
        AcceptanceScenario("What is the address change policy?", Intent.POLICY, ["retrieve_policy"], True, _contains("address")),
        AcceptanceScenario("What are the shipping charges?", Intent.POLICY, ["retrieve_policy"], True, _contains("1,499", "99 shipping fee", "199 flat", "cash-on-delivery")),
        AcceptanceScenario("Are shipping fees refunded?", Intent.POLICY, ["retrieve_policy"], True, _contains("Trendly error", "not refunded for change-of-mind")),
        AcceptanceScenario("What is the return pickup policy?", Intent.POLICY, ["retrieve_policy"], True, _contains("Free reverse pickup", "pickup window", "2 times", "150")),
        AcceptanceScenario("What happens if pickup failed twice?", Intent.POLICY, ["retrieve_policy"], True, _contains("return is closed", "30-day return window")),
        AcceptanceScenario("Will courier charges be reimbursed?", Intent.POLICY, ["retrieve_policy"], True, _contains("150", "receipt")),
        AcceptanceScenario("Refund status for TR-4529?", Intent.REFUND, ["lookup_order", "evaluate_refund"], False, _contains("processed")),
        AcceptanceScenario("Who won FIFA?", Intent.UNKNOWN, [], False, _contains("not sure")),
        AcceptanceScenario("Tell me a joke.", Intent.UNKNOWN, [], False, _contains("not sure")),
        AcceptanceScenario("What's the weather?", Intent.UNKNOWN, [], False, _contains("not sure")),
        AcceptanceScenario("TR-999999", Intent.ORDER_LOOKUP, ["lookup_order"], False, _contains("could not find")),
        AcceptanceScenario("Can I return my order?", Intent.RETURN, [], False, no_order),
        AcceptanceScenario("Can I return my order and where is it?", Intent.RETURN, [], False, no_order),
        AcceptanceScenario("Can I exchange it and when will I get my refund?", Intent.EXCHANGE, [], False, no_order),
    )


def _memory_scenarios() -> tuple[AcceptanceScenario, ...]:
    return (
        AcceptanceScenario("Can I return TR-4530?", Intent.RETURN, ["lookup_order", "retrieve_policy", "evaluate_return"], True, _contains("yes", "TR-4530")),
        AcceptanceScenario("What if it is damaged?", Intent.RETURN, ["lookup_order", "retrieve_policy", "evaluate_return"], True, _contains("human support", "damaged")),
        AcceptanceScenario("Can I exchange it instead?", Intent.EXCHANGE, ["lookup_order", "evaluate_exchange"], False, _contains("exchange only", "TR-4530")),
        AcceptanceScenario("How long will my refund take?", Intent.REFUND, ["lookup_order", "evaluate_refund"], False, _contains("5-7 business days", "original card")),
    )


def _contains(*needles: str) -> Callable[[str], bool]:
    def check(text: str) -> bool:
        lowered = text.lower()
        return all(needle.lower() in lowered for needle in needles)

    return check


def _score(text: str, keywords: tuple[str, ...]) -> float:
    score = sum(1.0 for keyword in keywords if keyword in text)
    return score if score else 0.1
