"""Transport-independent Agent Runtime."""

from __future__ import annotations

import logging
import time
from typing import Any

from app.domain import ConversationState
from app.llm import AssistantResponse, ResponseGenerator
from app.orchestration import ExecutionResult, Planner

logger = logging.getLogger(__name__)


class AgentRuntime:
    """Own conversation memory and coordinate planner plus response generator."""

    def __init__(
        self,
        *,
        planner: Planner,
        response_generator: ResponseGenerator,
        memory_store: dict[str, ConversationState] | None = None,
    ) -> None:
        self._planner = planner
        self._response_generator = response_generator
        self._memory_store = memory_store if memory_store is not None else {}

    def handle_message(self, *, session_id: str, user_message: str) -> AssistantResponse:
        started_at = time.monotonic()
        state = self.load_session(session_id)
        logger.info("[Runtime] Incoming query session_id=%s query=%s", session_id, user_message)
        logger.info(
            "[Runtime] Loaded session session_id=%s conversation_length=%s",
            session_id,
            len(state.history),
        )
        logger.debug(
            "[Memory] Conversation state session_id=%s last_order_id=%s last_customer_id=%s last_intent=%s",
            session_id,
            state.last_order_id,
            state.last_customer_id,
            state.last_intent,
        )

        planner_context = _planner_context(state)
        execution_result = self._planner.execute(user_message, planner_context)
        logger.info(
            "[Runtime] Planner completed intent=%s validation=%s",
            execution_result.detected_intent.value,
            execution_result.validation_status.value,
        )
        _log_execution_result(execution_result)

        response_state = _state_with_pending_user_message(state, user_message)
        response = self._response_generator.generate(
            execution_result=execution_result,
            conversation_state=response_state,
        )
        updated_state = _updated_state(state, user_message, response, execution_result)
        self._memory_store[session_id] = updated_state
        latency_ms = int((time.monotonic() - started_at) * 1000)
        logger.info("[Runtime] Conversation updated session_id=%s", session_id)
        logger.info("[Runtime] Execution latency session_id=%s latency_ms=%s", session_id, latency_ms)
        return response

    def load_session(self, session_id: str) -> ConversationState:
        if session_id not in self._memory_store:
            self._memory_store[session_id] = ConversationState(session_id=session_id, history=[])
        return self._memory_store[session_id]

    def clear_session(self, session_id: str) -> ConversationState:
        state = ConversationState(session_id=session_id, history=[])
        self._memory_store[session_id] = state
        logger.info("[Runtime] Cleared session session_id=%s", session_id)
        return state


def _planner_context(state: ConversationState) -> dict[str, Any]:
    context: dict[str, Any] = {}
    if state.last_order_id is not None:
        context["order_id"] = state.last_order_id
    return context


def _updated_state(
    state: ConversationState,
    user_message: str,
    response: AssistantResponse,
    execution_result: ExecutionResult,
) -> ConversationState:
    history = list(state.history)
    history.append({"role": "user", "content": user_message})
    history.append({"role": "assistant", "content": response.message})
    order_id, customer_id = _last_order_and_customer(execution_result)
    return state.model_copy(
        update={
            "history": history,
            "last_order_id": order_id or state.last_order_id,
            "last_customer_id": customer_id or state.last_customer_id,
            "last_intent": execution_result.detected_intent.value,
        }
    )


def _state_with_pending_user_message(state: ConversationState, user_message: str) -> ConversationState:
    history = list(state.history)
    history.append({"role": "user", "content": user_message})
    return state.model_copy(update={"history": history})


def _last_order_and_customer(execution_result: ExecutionResult) -> tuple[str | None, str | None]:
    for result in execution_result.tool_results:
        raw_order = result.data.get("order")
        if isinstance(raw_order, dict):
            order_id = raw_order.get("order_id")
            customer_id = raw_order.get("customer_id")
            return (
                order_id if isinstance(order_id, str) else None,
                customer_id if isinstance(customer_id, str) else None,
            )
    return None, None


def _log_execution_result(execution_result: ExecutionResult) -> None:
    logger.debug(
        "[Planner] Detected intent=%s selected tools=%s",
        execution_result.detected_intent.value,
        list(execution_result.executed_tools),
    )
    for result in execution_result.tool_results:
        logger.debug("[Tool] Executed %s success=%s", result.tool_name, result.success)
        if result.tool_name == "lookup_order" and result.success:
            raw_order = result.data.get("order")
            if isinstance(raw_order, dict):
                logger.debug("[Repository] Order found order_id=%s", raw_order.get("order_id"))
        if result.tool_name == "retrieve_policy" and result.success:
            raw_chunks = result.data.get("policy_chunks")
            if isinstance(raw_chunks, list):
                chunk_ids = [chunk.get("chunk_id") for chunk in raw_chunks if isinstance(chunk, dict)]
                logger.debug("[Retriever] Retrieved chunk IDs=%s", chunk_ids)
    if execution_result.business_decision is not None:
        logger.debug(
            "[Business Rules] Decision=%s reason=%s escalation=%s",
            execution_result.business_decision.decision,
            execution_result.business_decision.reason,
            execution_result.business_decision.requires_human,
        )
    if execution_result.validation_errors:
        logger.debug(
            "[Validation] Validation failed missing=%s errors=%s",
            list(execution_result.missing_information),
            list(execution_result.validation_errors),
        )
    else:
        logger.debug("[Validation] Validation passed")
