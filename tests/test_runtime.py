from __future__ import annotations

from unittest import TestCase

from app.domain import ConversationState, ToolResult
from app.llm import AssistantResponse
from app.orchestration import ExecutionResult, Intent, ValidationStatus
from app.runtime import AgentRuntime


class AgentRuntimeTests(TestCase):
    def test_creates_session_and_updates_history(self) -> None:
        planner = _FakePlanner(_execution_result())
        runtime = AgentRuntime(planner=planner, response_generator=_FakeResponseGenerator("Done."))  # type: ignore[arg-type]

        response = runtime.handle_message(session_id="s1", user_message="Where is TR-4530?")
        state = runtime.load_session("s1")

        self.assertEqual(response.message, "Done.")
        self.assertEqual(len(state.history), 2)
        self.assertEqual(state.history[0]["role"], "user")
        self.assertEqual(state.history[1]["role"], "assistant")
        self.assertEqual(state.last_order_id, "TR-4530")
        self.assertEqual(state.last_customer_id, "C-100")
        self.assertEqual(state.last_intent, "ORDER_LOOKUP")

    def test_passes_last_order_id_to_planner_context(self) -> None:
        memory = {
            "s1": ConversationState(
                session_id="s1",
                history=[],
                last_order_id="TR-4530",
                last_customer_id="C-100",
                last_intent="ORDER_LOOKUP",
            )
        }
        planner = _FakePlanner(_execution_result())
        runtime = AgentRuntime(
            planner=planner,  # type: ignore[arg-type]
            response_generator=_FakeResponseGenerator("Done."),  # type: ignore[arg-type]
            memory_store=memory,
        )

        runtime.handle_message(session_id="s1", user_message="I want to return it")

        self.assertEqual(planner.calls[0][1], {"order_id": "TR-4530"})

    def test_clear_session_resets_memory(self) -> None:
        runtime = AgentRuntime(
            planner=_FakePlanner(_execution_result()),  # type: ignore[arg-type]
            response_generator=_FakeResponseGenerator("Done."),  # type: ignore[arg-type]
        )
        runtime.handle_message(session_id="s1", user_message="Where is TR-4530?")

        state = runtime.clear_session("s1")

        self.assertEqual(state.history, [])
        self.assertIsNone(state.last_order_id)

    def test_runtime_preserves_structured_escalation_response(self) -> None:
        result = _execution_result(escalation_required=True)
        runtime = AgentRuntime(
            planner=_FakePlanner(result),  # type: ignore[arg-type]
            response_generator=_FakeResponseGenerator("Human needed.", escalation_required=True),  # type: ignore[arg-type]
        )

        response = runtime.handle_message(session_id="s1", user_message="human please")

        self.assertTrue(response.escalation_required)

    def test_passes_current_user_message_to_response_generator(self) -> None:
        response_generator = _FakeResponseGenerator("Done.")
        runtime = AgentRuntime(
            planner=_FakePlanner(_execution_result()),  # type: ignore[arg-type]
            response_generator=response_generator,  # type: ignore[arg-type]
        )

        runtime.handle_message(session_id="s1", user_message="Who is the courier for TR-4521?")

        self.assertEqual(response_generator.states[0].history[-1]["content"], "Who is the courier for TR-4521?")


class _FakePlanner:
    def __init__(self, result: ExecutionResult) -> None:
        self.result = result
        self.calls: list[tuple[str, dict[str, object]]] = []

    def execute(self, user_query: str, context: dict[str, object] | None = None) -> ExecutionResult:
        self.calls.append((user_query, context or {}))
        return self.result


class _FakeResponseGenerator:
    def __init__(self, message: str, escalation_required: bool = False) -> None:
        self.message = message
        self.escalation_required = escalation_required
        self.states: list[ConversationState] = []

    def generate(self, *, execution_result: ExecutionResult, conversation_state: ConversationState) -> AssistantResponse:
        self.states.append(conversation_state)
        return AssistantResponse(message=self.message, escalation_required=self.escalation_required)


def _execution_result(escalation_required: bool = False) -> ExecutionResult:
    return ExecutionResult(
        detected_intent=Intent.ORDER_LOOKUP,
        executed_tools=("lookup_order",),
        tool_results=(
            ToolResult(
                tool_name="lookup_order",
                success=True,
                data={"order": {"order_id": "TR-4530", "customer_id": "C-100"}},
            ),
        ),
        validation_status=ValidationStatus.PASSED,
        escalation_required=escalation_required,
    )
