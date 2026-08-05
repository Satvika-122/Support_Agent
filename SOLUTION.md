# Solution Design

## Overall Architecture

Trendly Support Agent is built as a transport-independent agent runtime surrounded by thin delivery layers. The CLI, FastAPI API, HTML frontend, and Streamlit app all route user messages into the same `AgentRuntime`.

The core path is:

```text
User message
AgentRuntime
Planner
ToolRegistry
Tools
Repositories / Retriever / BusinessRulesEngine
ToolResult
ToolResultValidator
ExecutionResult
ResponseGenerator
PromptBuilder or deterministic fallback
HuggingFaceClient
AssistantResponse
```

The system separates data loading, repository access, retrieval, deterministic decisions, orchestration, LLM response generation, and transport layers.

## Design Decisions

### Clean architecture boundaries

The project keeps business concepts independent of infrastructure:

- `app/domain` contains shared Pydantic models.
- `app/data` loads and validates raw JSON and Markdown.
- `app/repositories` exposes read-only access to validated data.
- `app/rag` chunks and retrieves policy evidence.
- `app/business_rules` performs deterministic decisions.
- `app/tools` provides the only planner execution surface.
- `app/orchestration` plans, executes, and validates tool outputs.
- `app/llm` builds prompts and generates final responses.
- `app/runtime` owns in-memory conversation state.
- `app/api`, `frontend`, `streamlit_app.py`, and `app/cli` are transports.

### Pydantic v2 domain models

Domain and orchestration contracts use Pydantic v2 with strict, frozen models. This supports validation, JSON serialization, FastAPI responses, Redis-ready state objects, and testable contracts.

## Why Deterministic Business Rules

Eligibility, refund, exchange, shipping, cancellation, and address-change decisions are not delegated to the LLM. They execute in deterministic Python and return `EligibilityResult`.

This prevents:

- LLM hallucinated refunds.
- Inconsistent return eligibility.
- Policy decisions changing between prompts.
- Unsafe collection of sensitive payment information.

The LLM may explain the decision, but cannot change the decision.

## Planner Architecture

`Planner` performs three jobs:

1. Detect intent from the user query.
2. Build an `ExecutionPlan` with tool names and payloads.
3. Execute tools through `ToolRegistry` and validate results.

Supported intents:

- `ORDER_LOOKUP`
- `RETURN`
- `EXCHANGE`
- `REFUND`
- `SHIPPING`
- `CANCELLATION`
- `ADDRESS_CHANGE`
- `POLICY`
- `ESCALATION`
- `UNKNOWN`

The planner does not access repositories or business rules directly. It only communicates with tools.

## Tool Architecture

Tools are thin, independent wrappers around lower-level capabilities. Every tool returns a consistent `ToolResult`.

Implemented tools:

- `lookup_order`
- `retrieve_policy`
- `evaluate_return`
- `evaluate_exchange`
- `evaluate_refund`
- `evaluate_shipping`
- `evaluate_cancellation`
- `evaluate_address_change`
- `create_escalation`
- `conversation_summary`

Tools catch exceptions and return structured failures instead of leaking implementation details to the planner.

## RAG Architecture

Policy answers are grounded in `trendly_policy.md`.

The RAG path is:

```text
trendly_policy.md
PolicyLoader
PolicyData
PolicyRepository
PolicyChunker
HuggingFaceEmbeddingService
InMemoryVectorIndex
Retriever.retrieve()
PolicyChunk results
```

The retriever retrieves policy evidence. It does not answer questions or evaluate eligibility.

## Prompt Engineering

`PromptBuilder` constructs one JSON prompt containing:

- System instructions.
- Conversation state.
- Validated `ExecutionResult`.
- Retrieved policy chunks.
- Response contract.

The system prompt tells the LLM:

- Use only supplied structured context.
- Do not change eligibility or refund decisions.
- Do not expose internal tool or prompt details.
- Ask for missing information when required.
- Never ask for bank account numbers, card numbers, or CVV in chat.

## Hugging Face Integration

`HuggingFaceClient` reads:

- `HUGGINGFACE_API_TOKEN`
- `HUGGINGFACE_LLM_MODEL`
- `HUGGINGFACE_TIMEOUT`
- `HUGGINGFACE_RETRIES`

The model string may include a provider suffix such as:

```text
meta-llama/Llama-3.1-8B-Instruct:novita
```

The client uses Hugging Face Inference API chat completions and includes retry behavior plus error classification.

## Conversation Memory

`AgentRuntime` stores conversation memory in an in-memory dictionary keyed by `session_id`.

Stored state:

- Conversation history.
- Last order ID.
- Last customer ID.
- Last intent.

This keeps the runtime transport-independent. A future Redis store can replace the dictionary without changing the planner, tools, repositories, or business rules.

## FastAPI Backend

FastAPI is a transport layer only. It does not duplicate business logic.

Implemented files:

- `app/api/app.py`
- `app/api/routes.py`
- `app/api/schemas.py`
- `app/api/dependencies.py`
- `app/api/middleware.py`
- `app/api/exceptions.py`

Implemented endpoints:

- `GET /`
- `GET /health`
- `POST /chat`

The FastAPI app also serves the vanilla frontend from `/frontend/`.

## Streamlit Frontend

`streamlit_app.py` is a thin demo transport for Streamlit Cloud. It calls the existing `AgentRuntime.handle_message()` method and uses repo-local data files by default.

It does not implement planner logic, business rules, retrieval, repositories, or LLM behavior.

## HTML Frontend

The vanilla frontend in `frontend/` communicates only with `POST /chat`.

Implemented behavior:

- Chat bubbles.
- Typing indicator.
- Auto-scroll.
- Enter-to-send.
- Clear chat.
- Session persistence through `sessionStorage`.
- Stop keyword handling.

## Docker Deployment

The Docker image packages the production FastAPI application:

- Base image: `python:3.11-slim`
- Dependencies from `requirements.txt`
- App code, frontend files, and data files copied into the image
- Non-root `appuser`
- Uvicorn command uses `${PORT:-8000}`

`docker-compose.yml` adds local environment wiring and a Hugging Face cache volume.

## Testing Strategy

The test suite uses Python `unittest`.

Coverage includes:

- Domain model validation and serialization.
- Orders loading and repository behavior.
- Policy loading and repository behavior.
- RAG chunking, embeddings, vector index, and retrieval.
- Business rules.
- Tools and tool registry.
- Planner and validation layer.
- LLM prompt and fallback behavior.
- Agent runtime memory behavior.
- CLI behavior.
- FastAPI endpoints.
- Frontend static files.
- End-to-end integration scenarios.
- Acceptance scenarios.

Current verified result:

```text
Ran 227 tests
OK
```

## Edge-Case Handling

Implemented edge cases include:

- Invalid order IDs.
- Missing order IDs.
- Unknown intent.
- Delivered, in-transit, delayed, lost, cancelled, and partial-shipment orders.
- Backordered items.
- Final sale items.
- Non-returnable items.
- COD refund routing.
- Shipping fee refund limits.
- Shipping charge policy.
- Pickup attempts and self-shipping reimbursement policy.
- Damaged, defective, and wrong-item escalation within policy constraints.
- Address changes before and after dispatch.
- Cancellation eligibility by order state.

## Limitations

- Conversation memory is in-memory only.
- RAG embeddings are computed at runtime.
- No authentication or rate limiting is implemented.
- No persistent escalation ticket store exists.
- Streamlit Cloud may still be memory-constrained because SentenceTransformers loads PyTorch.
- The HTML frontend is intentionally simple and does not include user authentication.
- The LLM provider is Hugging Face only.

## Production Improvements

- Redis or database-backed memory.
- Persistent escalation database.
- Precomputed policy embeddings.
- CI/CD with test gates.
- Structured logs shipped to an observability backend.
- API authentication and abuse protection.
- Secrets manager integration.
- Human-agent dashboard for escalations.
- Cloud deployment tuned for CPU-only ML dependencies.
