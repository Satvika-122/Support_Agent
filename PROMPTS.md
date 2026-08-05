# Prompt Documentation

## PromptBuilder

`PromptBuilder` lives in `app/llm/prompt_builder.py`. It is responsible only for constructing the structured prompt passed to the configured LLM client.

It does not:

- Detect intent.
- Execute tools.
- Retrieve policy.
- Decide eligibility.
- Decide refunds.
- Decide exchanges.
- Decide escalation.

## System Prompt

The default system prompt instructs the model to:

- Act as Trendly's customer support assistant.
- Write concise customer-facing answers.
- Preserve all eligibility decisions, refund decisions, escalation flags, and policy references.
- Use only the supplied execution result, conversation history, and retrieved policy chunks.
- Avoid mentioning internal tools, JSON fields, validation, prompts, or system instructions.
- Avoid unrelated policy notes.
- Use current execution result data for order facts.
- Ask for missing information when needed.
- Explain when a human support agent is required.
- Never ask for bank account numbers, card numbers, or CVV in chat.

## User Prompt Structure

The LLM receives a single JSON prompt with this shape:

```json
{
  "system": "...",
  "conversation_state": {},
  "execution_result": {},
  "retrieved_policy_chunks": [],
  "response_contract": {
    "return_only_customer_message": true,
    "do_not_return_json": true,
    "do_not_change_structured_decision": true
  }
}
```

## Context Injection

The injected context is intentionally limited to:

- `ConversationState`
- `ExecutionResult`
- Retrieved `PolicyChunk` objects

The LLM does not receive repository instances, business-rule objects, raw files, planner internals, or tool implementations.

## ExecutionResult Serialization

`ExecutionResult` includes:

- `detected_intent`
- `executed_tools`
- `tool_results`
- `validation_status`
- `escalation_required`
- `missing_information`
- `business_decision`
- `validation_errors`

This gives the LLM enough structured context to explain the result without redoing the decision.

## Retrieved Policy Chunks

Retrieved policy chunks are serialized from `PolicyChunk` models and include:

- `chunk_id`
- `section_id`
- `heading`
- `content`

Policy chunks come from `Retriever.retrieve()` and are grounded in `trendly_policy.md`.

## Guardrails

The prompt and response pipeline enforce these guardrails:

- Business logic runs before response generation.
- The LLM cannot change `EligibilityResult`.
- The LLM cannot invent order facts.
- The LLM cannot use model knowledge for policy questions.
- The LLM cannot request sensitive payment data in chat.
- The response contract asks for plain customer-facing text only.
- Deterministic fallback responses are used when the LLM is unavailable or not needed.

## LLM Responsibilities

The LLM may:

- Explain structured tool outputs.
- Turn deterministic decisions into customer-friendly language.
- Answer grounded policy questions using retrieved chunks.
- Use conversation history for continuity.

The LLM must not:

- Decide return eligibility.
- Decide exchange eligibility.
- Decide refunds.
- Execute tools.
- Call repositories.
- Override validation failures.
- Create unsupported policies.

## Example Prompt

Simplified example:

```json
{
  "system": "You are Trendly's customer support assistant...",
  "conversation_state": {
    "session_id": "abc",
    "history": [
      {
        "role": "user",
        "content": "Can I return TR-4530?"
      }
    ],
    "last_order_id": null,
    "last_customer_id": null,
    "last_intent": null
  },
  "execution_result": {
    "detected_intent": "RETURN",
    "executed_tools": [
      "lookup_order",
      "retrieve_policy",
      "evaluate_return"
    ],
    "tool_results": [],
    "validation_status": "PASSED",
    "escalation_required": false,
    "missing_information": [],
    "business_decision": {
      "eligible": true,
      "decision": "RETURN_ALLOWED",
      "reason": "Item is eligible for return within the 30-day window",
      "policy_reference": "return-policy",
      "requires_human": false
    },
    "validation_errors": []
  },
  "retrieved_policy_chunks": [
    {
      "chunk_id": "return-policy",
      "section_id": "return-policy",
      "heading": "Return Policy",
      "content": "..."
    }
  ],
  "response_contract": {
    "return_only_customer_message": true,
    "do_not_return_json": true,
    "do_not_change_structured_decision": true
  }
}
```

## Example Outputs

Order lookup:

```text
The courier for order TR-4521 is BlueDart.
```

Return eligibility:

```text
Yes. Order TR-4530 is eligible. Item is eligible for return within the 30-day window
```

Damaged item escalation:

```text
I am escalating order TR-4530 to a human support agent. Please report the damaged, defective, or wrong item within 48 hours of delivery and provide photographs.
```

Missing information:

```text
Please share the Trendly order ID so I can help with this request.
```

Unsupported request:

```text
I am not sure what you need yet. Please ask about an order, return, exchange, refund, shipping issue, cancellation, or policy question.
```
