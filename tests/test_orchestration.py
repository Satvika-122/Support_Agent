from __future__ import annotations

from unittest import TestCase

from app.domain import EligibilityResult, ToolResult
from app.orchestration import Intent, Planner, ToolResultValidator, ValidationStatus
from app.orchestration.planner import detect_intent
from app.tools import ToolRegistry


class IntentDetectionTests(TestCase):
    def test_detects_supported_intents(self) -> None:
        examples = {
            "Where is order TR-4530?": Intent.ORDER_LOOKUP,
            "what is the delivery status of TR-4530": Intent.ORDER_LOOKUP,
            "track my order TR-4530": Intent.ORDER_LOOKUP,
            "When will TR-4521 arrive?": Intent.ORDER_LOOKUP,
            "expected delivery of order TR-4521": Intent.ORDER_LOOKUP,
            "Who is the courier for TR-4521?": Intent.ORDER_LOOKUP,
            "What are the shipping charges?": Intent.POLICY,
            "Is standard shipping free?": Intent.POLICY,
            "Do I pay delivery charges below 1499?": Intent.POLICY,
            "Do you offer express delivery?": Intent.POLICY,
            "Is express shipping available for COD?": Intent.POLICY,
            "How many pickup attempts are made?": Intent.POLICY,
            "What happens if pickup fails?": Intent.POLICY,
            "What happens if pickup failed twice?": Intent.POLICY,
            "What is the return pickup policy?": Intent.POLICY,
            "Is reverse pickup available?": Intent.POLICY,
            "Can I self ship?": Intent.POLICY,
            "Will courier charges be reimbursed?": Intent.POLICY,
            "My pincode is not serviceable.": Intent.POLICY,
            "Has order TR-4530 been delivered?": Intent.ORDER_LOOKUP,
            "TR-999999": Intent.ORDER_LOOKUP,
            "What is the tracking number?": Intent.ORDER_LOOKUP,
            "I want to return TR-4530": Intent.RETURN,
            "What if it's damaged?": Intent.RETURN,
            "My TR-4530 arrived damaged.": Intent.RETURN,
            "I received the wrong item for TR-4530.": Intent.RETURN,
            "Can I exchange or return TR-4530 because it is damaged?": Intent.RETURN,
            "Can I exchange TR-4530 for a new size?": Intent.EXCHANGE,
            "My requested size is unavailable for TR-4530.": Intent.EXCHANGE,
            "I need a different size.": Intent.EXCHANGE,
            "When will refund for TR-4530 arrive?": Intent.REFUND,
            "My payment was COD.": Intent.REFUND,
            "Can I get store credit?": Intent.REFUND,
            "Can I get a discount coupon?": Intent.ESCALATION,
            "My parcel TR-4526 is lost": Intent.SHIPPING,
            "TR-4525 delivery is delayed": Intent.SHIPPING,
            "Can I get store credit for TR-4525?": Intent.REFUND,
            "Where is my shipment?": Intent.SHIPPING,
            "One item is missing.": Intent.SHIPPING,
            "One item is missing in TR-4524": Intent.SHIPPING,
            "Half my order arrived.": Intent.SHIPPING,
            "Cancel order TR-4529": Intent.CANCELLATION,
            "Update address for TR-4521.": Intent.ADDRESS_CHANGE,
            "Change shipping address.": Intent.ADDRESS_CHANGE,
            "What is the final sale policy?": Intent.POLICY,
            "Are beauty products returnable?": Intent.POLICY,
            "What is the footwear policy?": Intent.POLICY,
            "Connect me to a human": Intent.ESCALATION,
            "hello there": Intent.UNKNOWN,
        }

        for query, expected_intent in examples.items():
            self.assertEqual(detect_intent(query), expected_intent)


class PlannerTests(TestCase):
    def test_policy_question_runs_single_retrieve_policy_tool(self) -> None:
        registry = ToolRegistry((_StaticTool("retrieve_policy", {"policy_chunks": [{"section_id": "2"}]}),))
        planner = Planner(registry, ToolResultValidator())

        result = planner.execute("What is the return window policy?")

        self.assertEqual(result.detected_intent, Intent.POLICY)
        self.assertEqual(result.executed_tools, ("retrieve_policy",))
        self.assertEqual(result.validation_status, ValidationStatus.PASSED)

    def test_return_request_runs_lookup_policy_and_evaluate_tools(self) -> None:
        tools = (
            _StaticTool("lookup_order", {"order": {"order_id": "TR-4530"}}),
            _StaticTool("retrieve_policy", {"policy_chunks": [{"section_id": "2"}]}),
            _StaticTool("evaluate_return", {"eligibility_result": _decision().model_dump(mode="json")}),
        )
        registry = ToolRegistry(tools)
        planner = Planner(registry, ToolResultValidator())

        result = planner.execute("I want to return order TR-4530")

        self.assertEqual(result.executed_tools, ("lookup_order", "retrieve_policy", "evaluate_return"))
        self.assertEqual(result.validation_status, ValidationStatus.PASSED)
        self.assertEqual(result.business_decision, _decision())

    def test_shipping_request_runs_lookup_and_shipping_tools(self) -> None:
        registry = ToolRegistry(
            (
                _StaticTool("lookup_order", {"order": {"order_id": "TR-4526"}}),
                _StaticTool("evaluate_shipping", {"eligibility_result": _decision("ESCALATE", requires_human=True).model_dump(mode="json")}),
            )
        )
        planner = Planner(registry, ToolResultValidator())

        result = planner.execute("My parcel TR-4526 is lost")

        self.assertEqual(result.executed_tools, ("lookup_order", "evaluate_shipping"))
        self.assertTrue(result.escalation_required)

    def test_address_change_runs_lookup_policy_and_address_rule_tools(self) -> None:
        registry = ToolRegistry(
            (
                _StaticTool("lookup_order", {"order": {"order_id": "TR-4521"}}),
                _StaticTool("retrieve_policy", {"policy_chunks": [{"section_id": "1.7"}]}),
                _StaticTool("evaluate_address_change", {"eligibility_result": _decision("RETURN_DENIED").model_dump(mode="json")}),
            )
        )
        planner = Planner(registry, ToolResultValidator())

        result = planner.execute("Update address for TR-4521")

        self.assertEqual(result.detected_intent, Intent.ADDRESS_CHANGE)
        self.assertEqual(result.executed_tools, ("lookup_order", "retrieve_policy", "evaluate_address_change"))
        self.assertEqual(result.validation_status, ValidationStatus.PASSED)

    def test_exchange_refund_and_cancellation_are_multi_tool(self) -> None:
        cases = (
            ("exchange TR-4530 for a different size", ("lookup_order", "evaluate_exchange")),
            ("refund status for TR-4530", ("lookup_order", "evaluate_refund")),
            ("cancel TR-4530", ("lookup_order", "evaluate_cancellation")),
        )

        for query, expected_tools in cases:
            registry = ToolRegistry(
                (
                    _StaticTool("lookup_order", {"order": {"order_id": "TR-4530"}}),
                    _StaticTool(expected_tools[1], {"eligibility_result": _decision().model_dump(mode="json")}),
                )
            )
            planner = Planner(registry, ToolResultValidator())

            result = planner.execute(query)

            self.assertEqual(result.executed_tools, expected_tools)
            self.assertEqual(result.validation_status, ValidationStatus.PASSED)

    def test_unknown_intent_returns_structured_clarification_need(self) -> None:
        planner = Planner(ToolRegistry(()), ToolResultValidator())

        result = planner.execute("hello")

        self.assertEqual(result.detected_intent, Intent.UNKNOWN)
        self.assertEqual(result.executed_tools, ())
        self.assertEqual(result.missing_information, ("intent",))
        self.assertEqual(result.validation_status, ValidationStatus.FAILED)
        self.assertTrue(result.escalation_required)

    def test_missing_order_id_does_not_execute_tools(self) -> None:
        planner = Planner(ToolRegistry((_StaticTool("lookup_order", {"order": {}}),)), ToolResultValidator())

        result = planner.execute("I want to return this")

        self.assertEqual(result.executed_tools, ())
        self.assertEqual(result.missing_information, ("order_id",))
        self.assertEqual(result.validation_status, ValidationStatus.FAILED)

    def test_context_order_id_can_supply_missing_order_id(self) -> None:
        registry = ToolRegistry(
            (
                _StaticTool("lookup_order", {"order": {"order_id": "TR-4530"}}),
                _StaticTool("retrieve_policy", {"policy_chunks": [{"section_id": "2"}]}),
                _StaticTool("evaluate_return", {"eligibility_result": _decision().model_dump(mode="json")}),
            )
        )
        planner = Planner(registry, ToolResultValidator())

        result = planner.execute("I want to return this", {"order_id": "TR-4530"})

        self.assertEqual(result.executed_tools, ("lookup_order", "retrieve_policy", "evaluate_return"))
        self.assertEqual(result.validation_status, ValidationStatus.PASSED)

    def test_tool_failure_is_validation_failure(self) -> None:
        registry = ToolRegistry((_FailingTool("lookup_order"),))
        planner = Planner(registry, ToolResultValidator())

        result = planner.execute("Where is order TR-4530?")

        self.assertEqual(result.validation_status, ValidationStatus.FAILED)
        self.assertTrue(result.escalation_required)
        self.assertIn("tool failed: lookup_order", result.validation_errors)

    def test_unregistered_planned_tool_is_structured_failure(self) -> None:
        planner = Planner(ToolRegistry(()), ToolResultValidator())

        result = planner.execute("Where is order TR-4530?")

        self.assertEqual(result.validation_status, ValidationStatus.FAILED)
        self.assertEqual(result.tool_results[0].tool_name, "lookup_order")
        self.assertFalse(result.tool_results[0].success)
        self.assertIn("ToolNotFound", result.tool_results[0].error or "")

    def test_planner_never_calls_repositories_directly(self) -> None:
        registry = ToolRegistry((_StaticTool("lookup_order", {"order": {"order_id": "TR-4530"}}),))
        planner = Planner(registry, ToolResultValidator())

        planner.execute("Where is order TR-4530?")

        self.assertEqual(registry.execute("lookup_order", {"order_id": "TR-4530"}).tool_name, "lookup_order")
        self.assertFalse(hasattr(planner, "_orders_repository"))
        self.assertFalse(hasattr(planner, "_retriever"))
        self.assertFalse(hasattr(planner, "_business_rules"))

    def test_planner_is_immutable(self) -> None:
        planner = Planner(ToolRegistry(()), ToolResultValidator())

        with self.assertRaisesRegex(AttributeError, "read-only"):
            planner.anything = object()  # type: ignore[attr-defined]


class ValidationTests(TestCase):
    def test_validation_success_extracts_business_decision(self) -> None:
        validator = ToolResultValidator()

        result = validator.validate(
            intent=Intent.RETURN,
            executed_tools=("lookup_order", "retrieve_policy", "evaluate_return"),
            tool_results=(
                ToolResult(tool_name="lookup_order", success=True, data={"order": {"order_id": "TR-1"}}),
                ToolResult(tool_name="retrieve_policy", success=True, data={"policy_chunks": [{"section_id": "2"}]}),
                ToolResult(tool_name="evaluate_return", success=True, data={"eligibility_result": _decision().model_dump(mode="json")}),
            ),
        )

        self.assertEqual(result.validation_status, ValidationStatus.PASSED)
        self.assertEqual(result.business_decision, _decision())

    def test_validation_detects_missing_policy_evidence(self) -> None:
        validator = ToolResultValidator()

        result = validator.validate(
            intent=Intent.RETURN,
            executed_tools=("lookup_order", "retrieve_policy", "evaluate_return"),
            tool_results=(
                ToolResult(tool_name="lookup_order", success=True, data={"order": {"order_id": "TR-1"}}),
                ToolResult(tool_name="retrieve_policy", success=True, data={"policy_chunks": []}),
                ToolResult(tool_name="evaluate_return", success=True, data={"eligibility_result": _decision().model_dump(mode="json")}),
            ),
        )

        self.assertEqual(result.validation_status, ValidationStatus.FAILED)
        self.assertIn("required data missing from retrieve_policy: policy_chunks", result.validation_errors)

    def test_validation_detects_missing_order(self) -> None:
        result = ToolResultValidator().validate(
            intent=Intent.ORDER_LOOKUP,
            executed_tools=("lookup_order",),
            tool_results=(ToolResult(tool_name="lookup_order", success=True, data={}),),
        )

        self.assertEqual(result.validation_status, ValidationStatus.FAILED)
        self.assertIn("required data missing from lookup_order: order", result.validation_errors)

    def test_validation_detects_result_mismatch(self) -> None:
        result = ToolResultValidator().validate(
            intent=Intent.ORDER_LOOKUP,
            executed_tools=("lookup_order",),
            tool_results=(ToolResult(tool_name="retrieve_policy", success=True, data={"policy_chunks": [{"section_id": "2"}]}),),
        )

        self.assertEqual(result.validation_status, ValidationStatus.FAILED)
        self.assertIn("tool result mismatch: expected lookup_order, got retrieve_policy", result.validation_errors)

    def test_validation_never_performs_business_logic(self) -> None:
        decision = _decision("ESCALATE", requires_human=True)

        result = ToolResultValidator().validate(
            intent=Intent.RETURN,
            executed_tools=("lookup_order", "retrieve_policy", "evaluate_return"),
            tool_results=(
                ToolResult(tool_name="lookup_order", success=True, data={"order": {"order_id": "TR-1"}}),
                ToolResult(tool_name="retrieve_policy", success=True, data={"policy_chunks": [{"section_id": "2"}]}),
                ToolResult(tool_name="evaluate_return", success=True, data={"eligibility_result": decision.model_dump(mode="json")}),
            ),
        )

        self.assertEqual(result.business_decision, decision)
        self.assertTrue(result.escalation_required)


class _StaticTool:
    def __init__(self, name: str, data: dict[str, object]) -> None:
        self.name = name
        self.calls: list[dict[str, object]] = []
        self._data = data

    def execute(self, payload: dict[str, object]) -> ToolResult:
        self.calls.append(payload)
        return ToolResult(tool_name=self.name, success=True, data=self._data)


class _FailingTool:
    def __init__(self, name: str) -> None:
        self.name = name

    def execute(self, payload: dict[str, object]) -> ToolResult:
        return ToolResult(tool_name=self.name, success=False, data={}, error="failed")


def _decision(decision: str = "RETURN_ALLOWED", requires_human: bool = False) -> EligibilityResult:
    return EligibilityResult(
        eligible=decision != "RETURN_DENIED",
        decision=decision,  # type: ignore[arg-type]
        reason="deterministic decision",
        policy_reference="2",
        requires_human=requires_human,
    )
