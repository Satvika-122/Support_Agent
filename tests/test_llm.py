from __future__ import annotations

import json
from unittest import TestCase
from unittest.mock import patch

from app.domain import ConversationState, EligibilityResult, PolicyChunk, ToolResult
from app.llm import AssistantResponse, HuggingFaceClient, PromptBuilder, ResponseGenerator
from app.llm.exceptions import EmptyLLMResponse, LLMConfigurationError, LLMRequestError
from app.llm.huggingface_client import _extract_generated_text, _parse_model_and_provider
from app.orchestration import ExecutionResult, Intent, ValidationStatus


class PromptBuilderTests(TestCase):
    def test_builds_one_structured_prompt(self) -> None:
        prompt = PromptBuilder("system prompt").build(
            conversation_state=ConversationState(session_id="s1", history=[{"role": "user", "content": "Hi"}]),
            execution_result=_execution_result(),
            policy_chunks=(_chunk("2"),),
        )

        payload = json.loads(prompt)
        self.assertEqual(payload["system"], "system prompt")
        self.assertEqual(payload["conversation_state"]["session_id"], "s1")
        self.assertEqual(payload["execution_result"]["detected_intent"], "RETURN")
        self.assertEqual(payload["retrieved_policy_chunks"][0]["section_id"], "2")
        self.assertTrue(payload["response_contract"]["do_not_change_structured_decision"])


class HuggingFaceClientTests(TestCase):
    def test_requires_api_token(self) -> None:
        with patch.dict("os.environ", {}, clear=True):
            client = HuggingFaceClient()
            with self.assertRaisesRegex(LLMConfigurationError, "HUGGINGFACE_API_TOKEN"):
                client.generate("prompt")

    def test_requires_model_configuration(self) -> None:
        with patch.dict("os.environ", {"HUGGINGFACE_API_TOKEN": "token"}, clear=True):
            client = HuggingFaceClient()
            with self.assertRaisesRegex(LLMConfigurationError, "HUGGINGFACE_LLM_MODEL"):
                client.generate("prompt")

    def test_uses_environment_configuration(self) -> None:
        with patch.dict(
            "os.environ",
            {
                "HUGGINGFACE_API_TOKEN": "token",
                "HUGGINGFACE_LLM_MODEL": "model-a",
                "HUGGINGFACE_TIMEOUT": "5",
                "HUGGINGFACE_RETRIES": "0",
            },
            clear=True,
        ):
            client = HuggingFaceClient()

        self.assertEqual(client.model, "model-a")

    def test_parses_provider_suffix_from_model_environment(self) -> None:
        self.assertEqual(
            _parse_model_and_provider("meta-llama/Llama-3.1-8B-Instruct:novita"),
            ("meta-llama/Llama-3.1-8B-Instruct", "novita"),
        )

    def test_retries_then_succeeds(self) -> None:
        client = _FakeHuggingFaceClient(failures_before_success=1, retries=1)

        text = client.generate("prompt")

        self.assertEqual(text, "generated")
        self.assertEqual(client.calls, ["model-a", "model-a"])

    def test_uses_fallback_model(self) -> None:
        client = _FakeHuggingFaceClient(failures_before_success=1, retries=0, fallback_model="model-b")

        text = client.generate("prompt")

        self.assertEqual(text, "generated")
        self.assertEqual(client.calls, ["model-a", "model-b"])

    def test_raises_after_all_retries_and_fallbacks_fail(self) -> None:
        client = _FakeHuggingFaceClient(failures_before_success=10, retries=0, fallback_model="model-b")

        with self.assertRaises(LLMRequestError):
            client.generate("prompt")

    def test_extracts_supported_response_shapes(self) -> None:
        self.assertEqual(
            _extract_generated_text({"choices": [{"message": {"content": "chat answer"}}]}),
            "chat answer",
        )
        self.assertEqual(_extract_generated_text([{"generated_text": " hello "}]), "hello")
        self.assertEqual(_extract_generated_text({"generated_text": "world"}), "world")

    def test_empty_provider_response_raises(self) -> None:
        with self.assertRaises(EmptyLLMResponse):
            _extract_generated_text([])


class ResponseGeneratorTests(TestCase):
    def test_generates_assistant_response(self) -> None:
        llm = _StaticLLMClient("A friendly answer.")
        generator = ResponseGenerator(PromptBuilder(), llm)

        response = generator.generate(
            execution_result=_execution_result(with_policy=True),
            conversation_state=ConversationState(session_id="s1", history=[]),
        )

        self.assertIsInstance(response, AssistantResponse)
        self.assertIn("This order is eligible", response.message)
        self.assertEqual(response.citations, ("2",))
        self.assertEqual(llm.prompts, [])

    def test_llm_failure_returns_structured_fallback(self) -> None:
        generator = ResponseGenerator(PromptBuilder(), _FailingLLMClient())

        response = generator.generate(
            execution_result=_execution_result(),
            conversation_state=ConversationState(session_id="s1", history=[]),
        )

        self.assertIsInstance(response, AssistantResponse)
        self.assertIn("Yes. This order is eligible", response.message)

    def test_business_fallback_preserves_order_id_casing(self) -> None:
        generator = ResponseGenerator(PromptBuilder(), _FailingLLMClient())
        result = ExecutionResult(
            detected_intent=Intent.RETURN,
            executed_tools=("lookup_order", "retrieve_policy", "evaluate_return"),
            tool_results=(
                ToolResult(tool_name="lookup_order", success=True, data={"order": {"order_id": "TR-4528"}}),
                ToolResult(tool_name="retrieve_policy", success=True, data={"policy_chunks": [_chunk("2").model_dump(mode="json")]}),
                ToolResult(
                    tool_name="evaluate_return",
                    success=True,
                    data={
                        "eligibility_result": EligibilityResult(
                            eligible=True,
                            decision="EXCHANGE_ONLY",
                            reason="Final sale item is eligible for size exchange only",
                        ).model_dump(mode="json")
                    },
                ),
            ),
            validation_status=ValidationStatus.PASSED,
            business_decision=EligibilityResult(
                eligible=True,
                decision="EXCHANGE_ONLY",
                reason="Final sale item is eligible for size exchange only",
            ),
        )

        response = generator.generate(
            execution_result=result,
            conversation_state=ConversationState(session_id="s1", history=[]),
        )

        self.assertIn("Order TR-4528", response.message)
        self.assertNotIn("tr-4528", response.message)

    def test_missing_information_fallback_asks_for_fields(self) -> None:
        generator = ResponseGenerator(PromptBuilder(), _StaticLLMClient("stale order answer"))
        result = ExecutionResult(
            detected_intent=Intent.RETURN,
            executed_tools=(),
            tool_results=(),
            validation_status=ValidationStatus.FAILED,
            escalation_required=True,
            missing_information=("order_id",),
        )

        response = generator.generate(
            execution_result=result,
            conversation_state=ConversationState(session_id="s1", history=[]),
        )

        self.assertIn("order ID", response.message)
        self.assertFalse(response.escalation_required)

    def test_unknown_intent_bypasses_llm_and_asks_for_clarification(self) -> None:
        generator = ResponseGenerator(PromptBuilder(), _StaticLLMClient("Order TR-4521 is in transit."))
        result = ExecutionResult(
            detected_intent=Intent.UNKNOWN,
            executed_tools=(),
            tool_results=(),
            validation_status=ValidationStatus.FAILED,
            escalation_required=True,
            missing_information=("intent",),
        )

        response = generator.generate(
            execution_result=result,
            conversation_state=ConversationState(
                session_id="s1",
                history=[{"role": "assistant", "content": "Order TR-4521 is in transit."}],
            ),
        )

        self.assertIn("not sure what you need", response.message)
        self.assertFalse(response.escalation_required)
        self.assertNotIn("TR-4521", response.message)

    def test_order_lookup_fallback_uses_structured_order_data(self) -> None:
        generator = ResponseGenerator(PromptBuilder(), _FailingLLMClient())
        result = ExecutionResult(
            detected_intent=Intent.ORDER_LOOKUP,
            executed_tools=("lookup_order",),
            tool_results=(
                ToolResult(
                    tool_name="lookup_order",
                    success=True,
                    data={
                        "order": {
                            "order_id": "TR-4530",
                            "status": "delivered",
                            "delivered_at": "2026-07-26T11:00:00Z",
                        }
                    },
                ),
            ),
            validation_status=ValidationStatus.PASSED,
        )

        response = generator.generate(
            execution_result=result,
            conversation_state=ConversationState(session_id="s1", history=[]),
        )

        self.assertIn("Order TR-4530 is delivered", response.message)

    def test_order_lookup_bypasses_llm_to_avoid_stale_history_order(self) -> None:
        generator = ResponseGenerator(PromptBuilder(), _StaticLLMClient("Order TR-4521 is in transit."))
        result = ExecutionResult(
            detected_intent=Intent.ORDER_LOOKUP,
            executed_tools=("lookup_order",),
            tool_results=(
                ToolResult(
                    tool_name="lookup_order",
                    success=True,
                    data={
                        "order": {
                            "order_id": "TR-4530",
                            "status": "delivered",
                            "delivered_at": "2026-07-26T11:00:00Z",
                        }
                    },
                ),
            ),
            validation_status=ValidationStatus.PASSED,
        )

        response = generator.generate(
            execution_result=result,
            conversation_state=ConversationState(
                session_id="s1",
                history=[{"role": "assistant", "content": "Order TR-4521 is in transit."}],
            ),
        )

        self.assertIn("Order TR-4530 is delivered", response.message)
        self.assertNotIn("TR-4521", response.message)

    def test_order_lookup_answers_courier_question_directly(self) -> None:
        generator = ResponseGenerator(PromptBuilder(), _StaticLLMClient("unused"))
        result = _order_lookup_result(
            {
                "order_id": "TR-4521",
                "status": "in_transit",
                "carrier": "BlueDart",
                "tracking_number": "BD8871209341",
                "expected_delivery": "2026-07-31",
            }
        )

        response = generator.generate(
            execution_result=result,
            conversation_state=ConversationState(
                session_id="s1",
                history=[{"role": "user", "content": "Who is the courier for TR-4521?"}],
            ),
        )

        self.assertEqual(response.message, "The courier for order TR-4521 is BlueDart.")

    def test_order_lookup_answers_tracking_number_question_directly(self) -> None:
        generator = ResponseGenerator(PromptBuilder(), _StaticLLMClient("unused"))
        result = _order_lookup_result(
            {
                "order_id": "TR-4521",
                "status": "in_transit",
                "carrier": "BlueDart",
                "tracking_number": "BD8871209341",
                "expected_delivery": "2026-07-31",
            }
        )

        response = generator.generate(
            execution_result=result,
            conversation_state=ConversationState(
                session_id="s1",
                history=[{"role": "user", "content": "What is the tracking number of TR-4521?"}],
            ),
        )

        self.assertEqual(response.message, "The tracking number for order TR-4521 is BD8871209341.")

    def test_order_lookup_answers_expected_delivery_question_directly(self) -> None:
        generator = ResponseGenerator(PromptBuilder(), _StaticLLMClient("unused"))
        result = _order_lookup_result(
            {
                "order_id": "TR-4521",
                "status": "in_transit",
                "carrier": "BlueDart",
                "tracking_number": "BD8871209341",
                "expected_delivery": "2026-07-31",
            }
        )

        response = generator.generate(
            execution_result=result,
            conversation_state=ConversationState(
                session_id="s1",
                history=[{"role": "user", "content": "expected delivery of order TR-4521"}],
            ),
        )

        self.assertEqual(response.message, "The expected delivery date for order TR-4521 is 2026-07-31.")

    def test_order_lookup_answers_arrival_question_directly(self) -> None:
        generator = ResponseGenerator(PromptBuilder(), _StaticLLMClient("unused"))
        result = _order_lookup_result(
            {
                "order_id": "TR-4521",
                "status": "in_transit",
                "carrier": "BlueDart",
                "tracking_number": "BD8871209341",
                "expected_delivery": "2026-07-31",
            }
        )

        response = generator.generate(
            execution_result=result,
            conversation_state=ConversationState(
                session_id="s1",
                history=[{"role": "user", "content": "When will TR-4521 arrive?"}],
            ),
        )

        self.assertEqual(response.message, "Order TR-4521 is expected to arrive by 2026-07-31.")

    def test_invalid_order_lookup_reports_not_found(self) -> None:
        generator = ResponseGenerator(PromptBuilder(), _StaticLLMClient("stale order answer"))
        result = ExecutionResult(
            detected_intent=Intent.ORDER_LOOKUP,
            executed_tools=("lookup_order",),
            tool_results=(ToolResult(tool_name="lookup_order", success=False, data={}, error="OrderNotFound: order not found"),),
            validation_status=ValidationStatus.FAILED,
            escalation_required=True,
            validation_errors=("tool failed: lookup_order",),
        )

        response = generator.generate(
            execution_result=result,
            conversation_state=ConversationState(session_id="s1", history=[]),
        )

        self.assertIn("could not find that order", response.message)

    def test_failed_lookup_inside_business_request_reports_not_found(self) -> None:
        generator = ResponseGenerator(PromptBuilder(), _FailingLLMClient())
        result = ExecutionResult(
            detected_intent=Intent.RETURN,
            executed_tools=("lookup_order", "retrieve_policy", "evaluate_return"),
            tool_results=(
                ToolResult(tool_name="lookup_order", success=False, data={}, error="OrderNotFound: order not found"),
                ToolResult(tool_name="retrieve_policy", success=True, data={"policy_chunks": [_chunk("2").model_dump(mode="json")]}),
                ToolResult(
                    tool_name="evaluate_return",
                    success=True,
                    data={
                        "eligibility_result": EligibilityResult(
                            eligible=False,
                            decision="ESCALATE",
                            reason="Order could not be loaded for deterministic evaluation",
                            requires_human=True,
                        ).model_dump(mode="json")
                    },
                ),
            ),
            validation_status=ValidationStatus.FAILED,
            escalation_required=True,
            validation_errors=("tool failed: lookup_order",),
            business_decision=EligibilityResult(
                eligible=False,
                decision="ESCALATE",
                reason="Order could not be loaded for deterministic evaluation",
                requires_human=True,
            ),
        )

        response = generator.generate(
            execution_result=result,
            conversation_state=ConversationState(session_id="s1", history=[]),
        )

        self.assertIn("could not find that order", response.message)

    def test_policy_fallback_uses_retrieved_policy_chunks(self) -> None:
        generator = ResponseGenerator(PromptBuilder(), _FailingLLMClient())
        result = ExecutionResult(
            detected_intent=Intent.POLICY,
            executed_tools=("retrieve_policy",),
            tool_results=(
                ToolResult(
                    tool_name="retrieve_policy",
                    success=True,
                    data={"policy_chunks": [_chunk("2").model_dump(mode="json")]},
                ),
            ),
            validation_status=ValidationStatus.PASSED,
        )

        response = generator.generate(
            execution_result=result,
            conversation_state=ConversationState(session_id="s1", history=[]),
        )

        self.assertIn("Returns: Policy content", response.message)

    def test_policy_fallback_answers_specific_return_window_question(self) -> None:
        generator = ResponseGenerator(PromptBuilder(), _FailingLLMClient())
        result = ExecutionResult(
            detected_intent=Intent.POLICY,
            executed_tools=("retrieve_policy",),
            tool_results=(
                ToolResult(
                    tool_name="retrieve_policy",
                    success=True,
                    data={"policy_chunks": [_chunk("2").model_dump(mode="json")]},
                ),
            ),
            validation_status=ValidationStatus.PASSED,
        )

        response = generator.generate(
            execution_result=result,
            conversation_state=ConversationState(
                session_id="s1",
                history=[{"role": "user", "content": "How long is the return window?"}],
            ),
        )

        self.assertEqual(response.message, "The return window is 30 calendar days from the delivery date, not the order date.")

    def test_policy_fallback_answers_address_lost_and_cod_questions_concisely(self) -> None:
        generator = ResponseGenerator(PromptBuilder(), _FailingLLMClient())
        result = ExecutionResult(
            detected_intent=Intent.POLICY,
            executed_tools=("retrieve_policy",),
            tool_results=(
                ToolResult(
                    tool_name="retrieve_policy",
                    success=True,
                    data={"policy_chunks": [_chunk("1").model_dump(mode="json")]},
                ),
            ),
            validation_status=ValidationStatus.PASSED,
        )

        address_response = generator.generate(
            execution_result=result,
            conversation_state=ConversationState(session_id="s1", history=[{"role": "user", "content": "What is the address change policy?"}]),
        )
        lost_response = generator.generate(
            execution_result=result,
            conversation_state=ConversationState(session_id="s1", history=[{"role": "user", "content": "What is the lost parcel policy?"}]),
        )
        cod_response = generator.generate(
            execution_result=result,
            conversation_state=ConversationState(session_id="s1", history=[{"role": "user", "content": "What is the COD refund policy?"}]),
        )

        self.assertIn("before dispatch", address_response.message)
        self.assertIn("lost-parcel claims", lost_response.message)
        self.assertIn("secure link", cod_response.message)

    def test_policy_fallback_answers_shipping_pickup_and_serviceability_questions(self) -> None:
        generator = ResponseGenerator(PromptBuilder(), _FailingLLMClient())
        result = ExecutionResult(
            detected_intent=Intent.POLICY,
            executed_tools=("retrieve_policy",),
            tool_results=(
                ToolResult(
                    tool_name="retrieve_policy",
                    success=True,
                    data={"policy_chunks": [_chunk("1").model_dump(mode="json")]},
                ),
            ),
            validation_status=ValidationStatus.PASSED,
        )

        shipping = generator.generate(
            execution_result=result,
            conversation_state=ConversationState(session_id="s1", history=[{"role": "user", "content": "What are the shipping charges?"}]),
        )
        pickup = generator.generate(
            execution_result=result,
            conversation_state=ConversationState(session_id="s1", history=[{"role": "user", "content": "How many pickup attempts are made?"}]),
        )
        failed_pickup = generator.generate(
            execution_result=result,
            conversation_state=ConversationState(session_id="s1", history=[{"role": "user", "content": "What happens after 2 failed pickup attempts?"}]),
        )
        serviceability = generator.generate(
            execution_result=result,
            conversation_state=ConversationState(session_id="s1", history=[{"role": "user", "content": "My pincode is not serviceable."}]),
        )
        shipping_refund = generator.generate(
            execution_result=result,
            conversation_state=ConversationState(session_id="s1", history=[{"role": "user", "content": "Are shipping fees refunded?"}]),
        )
        pickup_policy = generator.generate(
            execution_result=result,
            conversation_state=ConversationState(session_id="s1", history=[{"role": "user", "content": "What is the return pickup policy?"}]),
        )
        courier_reimbursement = generator.generate(
            execution_result=result,
            conversation_state=ConversationState(session_id="s1", history=[{"role": "user", "content": "Will courier charges be reimbursed?"}]),
        )

        self.assertIn("1,499", shipping.message)
        self.assertIn("99 shipping fee", shipping.message)
        self.assertIn("199 flat", shipping.message)
        self.assertIn("cash-on-delivery", shipping.message)
        self.assertIn("2 times", pickup.message)
        self.assertIn("return is closed", failed_pickup.message)
        self.assertIn("self-ships", serviceability.message)
        self.assertIn("Trendly error", shipping_refund.message)
        self.assertIn("not refunded for change-of-mind", shipping_refund.message)
        self.assertIn("Free reverse pickup", pickup_policy.message)
        self.assertIn("pickup window", pickup_policy.message)
        self.assertIn("2 times", pickup_policy.message)
        self.assertIn("150", pickup_policy.message)
        self.assertIn("receipt", courier_reimbursement.message)

    def test_unsupported_discount_request_is_refused(self) -> None:
        generator = ResponseGenerator(PromptBuilder(), _StaticLLMClient("unused"))
        result = ExecutionResult(
            detected_intent=Intent.ESCALATION,
            executed_tools=("create_escalation",),
            tool_results=(ToolResult(tool_name="create_escalation", success=True, data={"escalation_ticket": {"reason": "discount", "summary": "discount", "priority": "MEDIUM"}}),),
            validation_status=ValidationStatus.PASSED,
            escalation_required=True,
        )

        response = generator.generate(
            execution_result=result,
            conversation_state=ConversationState(session_id="s1", history=[{"role": "user", "content": "Can I get a discount coupon?"}]),
        )

        self.assertIn("cannot offer discounts", response.message)


class _FakeHuggingFaceClient(HuggingFaceClient):
    def __init__(self, *, failures_before_success: int, retries: int, fallback_model: str | None = None) -> None:
        super().__init__(
            api_token="token",
            model="model-a",
            fallback_model=fallback_model,
            timeout=1,
            retries=retries,
        )
        self._failures_before_success = failures_before_success
        self.calls: list[str] = []

    def _request(self, model: str, prompt: str) -> str:
        self.calls.append(model)
        if len(self.calls) <= self._failures_before_success:
            raise LLMRequestError("temporary")
        return "generated"


class _StaticLLMClient:
    def __init__(self, text: str) -> None:
        self.text = text
        self.prompts: list[str] = []

    def generate(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.text


class _FailingLLMClient:
    def generate(self, prompt: str) -> str:
        raise LLMRequestError("failed")


def _execution_result(with_policy: bool = False) -> ExecutionResult:
    tool_results = (
        ToolResult(
            tool_name="evaluate_return",
            success=True,
            data={"eligibility_result": _decision().model_dump(mode="json")},
        ),
    )
    if with_policy:
        tool_results = (
            ToolResult(tool_name="retrieve_policy", success=True, data={"policy_chunks": [_chunk("2").model_dump(mode="json")]}),
            *tool_results,
        )
    return ExecutionResult(
        detected_intent=Intent.RETURN,
        executed_tools=tuple(result.tool_name for result in tool_results),
        tool_results=tool_results,
        validation_status=ValidationStatus.PASSED,
        business_decision=_decision(),
    )


def _order_lookup_result(order: dict[str, object]) -> ExecutionResult:
    return ExecutionResult(
        detected_intent=Intent.ORDER_LOOKUP,
        executed_tools=("lookup_order",),
        tool_results=(ToolResult(tool_name="lookup_order", success=True, data={"order": order}),),
        validation_status=ValidationStatus.PASSED,
    )


def _decision() -> EligibilityResult:
    return EligibilityResult(
        eligible=True,
        decision="RETURN_ALLOWED",
        reason="Item is eligible",
        policy_reference="2.1",
    )


def _chunk(section_id: str) -> PolicyChunk:
    return PolicyChunk(
        chunk_id=f"policy:{section_id}",
        section_id=section_id,
        heading="Returns",
        content="Policy content",
    )
