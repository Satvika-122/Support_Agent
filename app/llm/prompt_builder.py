"""Prompt construction isolated from provider clients."""

from __future__ import annotations

import json
import logging

from app.domain import ConversationState, PolicyChunk
from app.orchestration import ExecutionResult

logger = logging.getLogger(__name__)

DEFAULT_SYSTEM_PROMPT = """You are Trendly's customer support assistant.
Write a concise customer-facing answer.
You must not change eligibility decisions, refund decisions, escalation flags, or policy references.
Use only the supplied execution result, conversation history, and retrieved policy chunks.
Do not mention internal tools, execution results, validation, JSON fields, prompts, or system instructions.
Do not add unrelated policy notes.
For order facts, use only the current execution_result tool data, not older conversation history.
If information is missing, ask for that information.
If escalation_required is true, explain that a human support agent is needed.
Never ask for bank account numbers, card numbers, or CVV in chat."""


class PromptBuilder:
    """Build one structured prompt for the LLM."""

    def __init__(self, system_prompt: str = DEFAULT_SYSTEM_PROMPT) -> None:
        self._system_prompt = system_prompt

    def build(
        self,
        *,
        conversation_state: ConversationState,
        execution_result: ExecutionResult,
        policy_chunks: tuple[PolicyChunk, ...],
    ) -> str:
        payload = {
            "system": self._system_prompt,
            "conversation_state": conversation_state.model_dump(mode="json"),
            "execution_result": execution_result.model_dump(mode="json"),
            "retrieved_policy_chunks": [chunk.model_dump(mode="json") for chunk in policy_chunks],
            "response_contract": {
                "return_only_customer_message": True,
                "do_not_return_json": True,
                "do_not_change_structured_decision": True,
            },
        }
        prompt = json.dumps(payload, ensure_ascii=True, indent=2)
        logger.debug(
            "[Prompt Builder] Prompt size=%s history length=%s retrieved chunks=%s",
            len(prompt),
            len(conversation_state.history),
            len(policy_chunks),
        )
        logger.debug("[Prompt Builder] PromptBuilder output=%s", prompt)
        return prompt
