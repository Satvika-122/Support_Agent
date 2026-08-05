from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from unittest import TestCase

from fastapi.testclient import TestClient

from app.api.app import create_app
from app.business_rules import BusinessRulesEngine
from app.data.orders_loader import OrdersLoader
from app.data.policy_loader import PolicyLoader
from app.llm import PromptBuilder, ResponseGenerator
from app.llm.exceptions import LLMRequestError
from app.orchestration import Planner, ToolResultValidator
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


class EndToEndApiIntegrationTests(TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.runtime = _build_runtime()
        cls.client = TestClient(create_app(runtime=cls.runtime))

    def test_frontend_is_served_by_fastapi(self) -> None:
        response = self.client.get("/frontend/")

        self.assertEqual(response.status_code, 200)
        self.assertIn("Trendly Support Agent", response.text)

    def test_required_acceptance_flows_through_api(self) -> None:
        scenarios = (
            ("order lookup", "Where is order TR-4530?", _contains("TR-4530", "delivered")),
            ("tracking", "What is the tracking number of TR-4521?", _contains("BD8871209341")),
            ("shipping", "Shipment delayed for TR-4525.", _contains("250 store credit")),
            ("return", "Can I return TR-4530?", _contains("Yes", "eligible", "TR-4530")),
            ("exchange", "Can I exchange TR-4530?", _contains("exchange only", "TR-4530")),
            ("refund", "When will I receive my refund for TR-4530?", _contains("5-7 business days")),
            ("cancellation", "Can I cancel order TR-4521?", _contains("human support")),
            ("policy", "What is the return policy?", _contains("30 calendar days", "unworn")),
            ("damaged item", "My TR-4530 arrived damaged.", _contains("human support", "48 hours", "photographs")),
            ("wrong item", "I received the wrong item for TR-4530.", _contains("human support", "48 hours", "photographs")),
            ("address change", "Can I change the address of order TR-4521?", _contains("No", "after dispatch")),
            ("shipping charges", "What are the shipping charges?", _contains("1,499", "99 shipping fee", "199 flat")),
            ("pickup policy", "What is the return pickup policy?", _contains("Free reverse pickup", "2 times", "150")),
            ("invalid order", "TR-999999", _contains("could not find")),
            ("missing order ID", "Can I return my order?", _contains("order ID")),
            ("unsupported", "Who won FIFA?", _contains("not sure")),
        )

        for index, (name, question, check) in enumerate(scenarios):
            with self.subTest(name=name):
                response = self.client.post("/chat", json={"session_id": f"integration-{index}", "message": question})

                self.assertEqual(response.status_code, 200)
                body = response.json()
                self.assertEqual(body["session_id"], f"integration-{index}")
                self.assertTrue(check(body["response"]), body["response"])

    def test_conversation_memory_flows_through_api(self) -> None:
        session_id = "integration-memory"

        first = self.client.post("/chat", json={"session_id": session_id, "message": "Can I return TR-4530?"})
        second = self.client.post("/chat", json={"session_id": session_id, "message": "Can I exchange it instead?"})

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertTrue(_contains("TR-4530", "eligible")(first.json()["response"]))
        self.assertTrue(_contains("TR-4530", "exchange")(second.json()["response"]))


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
            _score(normalized, ("shipping", "delivery", "parcel", "address", "shipment", "dispatch", "pickup")),
            _score(normalized, ("return", "final sale", "footwear", "beauty", "window")),
            _score(normalized, ("refund", "cod", "payment", "shipping fee", "store credit")),
            _score(normalized, ("exchange", "size", "availability", "second")),
            _score(normalized, ("damaged", "wrong", "defective", "incorrect")),
        )


class _FailingLLM:
    def generate(self, prompt: str) -> str:
        raise LLMRequestError("integration tests use deterministic fallback")


def _build_runtime() -> AgentRuntime:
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


def _contains(*needles: str) -> Callable[[str], bool]:
    def check(text: str) -> bool:
        lowered = text.lower()
        return all(needle.lower() in lowered for needle in needles)

    return check


def _score(text: str, keywords: tuple[str, ...]) -> float:
    score = sum(1.0 for keyword in keywords if keyword in text)
    return score if score else 0.1
