# Architecture

This document describes the implemented Trendly Support Agent architecture. Every diagram reflects existing code in the repository.

## 1. Overall Architecture

```mermaid
flowchart TD
    User["User"] --> FE["Frontend: HTML/CSS/JavaScript"]
    FE --> API["FastAPI"]
    API --> Runtime["AgentRuntime"]
    Runtime --> Planner["Planner"]
    Planner --> Registry["ToolRegistry"]
    Registry --> Tools["Tools"]
    Tools --> OrdersRepo["OrdersRepository"]
    Tools --> Retriever["Retriever"]
    Tools --> Rules["BusinessRulesEngine"]
    OrdersRepo --> OrdersData["OrdersData"]
    Retriever --> PolicyRepo["PolicyRepository"]
    PolicyRepo --> PolicyData["PolicyData"]
    Rules --> Eligibility["EligibilityResult"]
    Tools --> ToolResults["ToolResult objects"]
    ToolResults --> Validator["ToolResultValidator"]
    Validator --> Execution["ExecutionResult"]
    Execution --> ResponseGen["ResponseGenerator"]
    ResponseGen --> PromptBuilder["PromptBuilder"]
    PromptBuilder --> HF["Hugging Face"]
    HF --> Assistant["AssistantResponse"]
    ResponseGen --> Assistant
    Assistant --> Runtime
    Runtime --> API
    API --> FE
```

## 2. Streamlit Architecture

```mermaid
flowchart TD
    User["User"] --> Streamlit["streamlit_app.py"]
    Streamlit --> SessionState["Streamlit session_state"]
    Streamlit --> Runtime["Cached AgentRuntime"]
    Runtime --> Planner["Planner"]
    Planner --> Registry["ToolRegistry"]
    Registry --> Tools["Tools"]
    Tools --> Core["Repositories / Retriever / BusinessRulesEngine"]
    Core --> Execution["ExecutionResult"]
    Execution --> ResponseGen["ResponseGenerator"]
    ResponseGen --> Assistant["AssistantResponse"]
    Assistant --> Streamlit
    Streamlit --> User
```

## 3. FastAPI Request Lifecycle

```mermaid
sequenceDiagram
    participant Browser
    participant API as FastAPI
    participant Middleware as RequestLoggingMiddleware
    participant Runtime as AgentRuntime
    participant Planner
    participant Response as ResponseGenerator

    Browser->>API: POST /chat
    API->>Middleware: Log incoming request
    API->>Runtime: handle_message(session_id, message)
    Runtime->>Planner: execute(message, context)
    Planner-->>Runtime: ExecutionResult
    Runtime->>Response: generate(ExecutionResult, ConversationState)
    Response-->>Runtime: AssistantResponse
    Runtime-->>API: AssistantResponse
    API-->>Browser: ChatResponse
    API->>Middleware: Log outgoing response
```

## 4. Planner Workflow

```mermaid
flowchart TD
    Query["User query"] --> Detect["detect_intent"]
    Detect --> OrderId["Extract order_id or use memory context"]
    OrderId --> Missing{"Required info missing?"}
    Missing -->|Yes| PlanMissing["ExecutionPlan with missing_information"]
    Missing -->|No| Plan["Build tool sequence and payloads"]
    Plan --> Execute["Execute tools through ToolRegistry"]
    Execute --> Validate["ToolResultValidator"]
    Validate --> Result["ExecutionResult"]
```

## 5. Tool Execution Flow

```mermaid
flowchart TD
    Planner["Planner"] --> Registry["ToolRegistry.execute"]
    Registry --> Tool{"Tool name"}
    Tool --> Lookup["LookupOrderTool"]
    Tool --> Retrieve["RetrievePolicyTool"]
    Tool --> EvalReturn["EvaluateReturnTool"]
    Tool --> EvalExchange["EvaluateExchangeTool"]
    Tool --> EvalRefund["EvaluateRefundTool"]
    Tool --> EvalShipping["EvaluateShippingTool"]
    Tool --> EvalCancel["EvaluateCancellationTool"]
    Tool --> EvalAddress["EvaluateAddressChangeTool"]
    Tool --> Escalate["CreateEscalationTool"]
    Lookup --> Result["ToolResult"]
    Retrieve --> Result
    EvalReturn --> Result
    EvalExchange --> Result
    EvalRefund --> Result
    EvalShipping --> Result
    EvalCancel --> Result
    EvalAddress --> Result
    Escalate --> Result
```

## 6. Return Workflow

```mermaid
flowchart TD
    Query["Return request"] --> Planner["Intent RETURN"]
    Planner --> Lookup["lookup_order"]
    Lookup --> Retrieve["retrieve_policy"]
    Retrieve --> Eval["evaluate_return"]
    Eval --> Rules["BusinessRulesEngine.evaluate_return"]
    Rules --> Policy["Policy evidence via Retriever.retrieve"]
    Rules --> Checks["Return checks: window, category, final sale, issue, footwear"]
    Checks --> Decision["EligibilityResult"]
    Decision --> Validation["ToolResultValidator"]
    Validation --> Response["Customer-facing response"]
```

## 7. Exchange Workflow

```mermaid
flowchart TD
    Query["Exchange request"] --> Planner["Intent EXCHANGE"]
    Planner --> Lookup["lookup_order"]
    Lookup --> Eval["evaluate_exchange"]
    Eval --> Rules["BusinessRulesEngine.evaluate_exchange"]
    Rules --> Policy["Policy evidence via Retriever.retrieve"]
    Rules --> Checks["Exchange checks: size-only, 30-day window, exchange count, size availability"]
    Checks --> Decision["EligibilityResult"]
    Decision --> Response["Customer-facing response"]
```

## 8. Refund Workflow

```mermaid
flowchart TD
    Query["Refund request"] --> Planner["Intent REFUND"]
    Planner --> Lookup["lookup_order"]
    Lookup --> Eval["evaluate_refund"]
    Eval --> Rules["BusinessRulesEngine.evaluate_refund"]
    Rules --> Policy["Policy evidence via Retriever.retrieve"]
    Rules --> Checks["Refund checks: payment method, COD, store credit, shipping fee rules"]
    Checks --> Decision["EligibilityResult"]
    Decision --> Response["Customer-facing response"]
```

## 9. Shipping Workflow

```mermaid
flowchart TD
    Query["Shipping request"] --> Planner["Intent SHIPPING"]
    Planner --> Lookup["lookup_order"]
    Lookup --> Eval["evaluate_shipping"]
    Eval --> Rules["BusinessRulesEngine.evaluate_shipping_issue"]
    Rules --> Policy["Policy evidence via Retriever.retrieve"]
    Rules --> Checks["Shipping checks: delayed shipment, lost parcel, missing item, partial shipment"]
    Checks --> Decision["EligibilityResult"]
    Decision --> Response["Customer-facing response"]
```

## 10. RAG Pipeline

```mermaid
flowchart TD
    Markdown["trendly_policy.md"] --> Loader["PolicyLoader"]
    Loader --> Data["PolicyData"]
    Data --> Repo["PolicyRepository"]
    Repo --> Chunker["PolicyChunker"]
    Chunker --> Chunks["PolicyChunk tuple"]
    Chunks --> Embed["HuggingFaceEmbeddingService"]
    Embed --> Vectors["Embedding vectors"]
    Chunks --> Index["InMemoryVectorIndex"]
    Vectors --> Index
    Query["Policy query"] --> QueryEmbed["Embed query"]
    QueryEmbed --> Search["Cosine similarity search"]
    Index --> Search
    Search --> Retrieved["Top PolicyChunk results"]
```

## 11. Conversation Memory Lifecycle

```mermaid
flowchart TD
    Start["Incoming message with session_id"] --> Load["AgentRuntime.load_session"]
    Load --> State{"ConversationState exists?"}
    State -->|No| Create["Create empty ConversationState"]
    State -->|Yes| Existing["Use existing ConversationState"]
    Create --> Context["Build planner context"]
    Existing --> Context
    Context --> Plan["Planner executes"]
    Plan --> Pending["Add pending user message for response generation"]
    Pending --> Generate["Generate AssistantResponse"]
    Generate --> Update["Append user and assistant turns"]
    Update --> Persist["Store state in in-memory dict"]
```

## 12. Docker Architecture

```mermaid
flowchart TD
    Dockerfile["Dockerfile"] --> Image["Container image"]
    Image --> Python["python:3.11-slim"]
    Image --> App["/app/app"]
    Image --> Frontend["/app/frontend"]
    Image --> Data["/app/data"]
    Image --> Uvicorn["uvicorn app.api.app:app"]
    Env["Environment variables"] --> Uvicorn
    Uvicorn --> Port["PORT or 8000"]
    Compose["docker-compose.yml"] --> Image
    Compose --> Cache["hf-cache volume"]
```

## 13. Folder Structure

```mermaid
flowchart TD
    Root["proj-1"] --> App["app"]
    Root --> Data["data"]
    Root --> Frontend["frontend"]
    Root --> Tests["tests"]
    Root --> Streamlit["streamlit_app.py"]
    Root --> Docker["Dockerfile and docker-compose.yml"]
    App --> API["api"]
    App --> Runtime["runtime"]
    App --> Orchestration["orchestration"]
    App --> Tools["tools"]
    App --> Rules["business_rules"]
    App --> Repos["repositories"]
    App --> RAG["rag"]
    App --> LLM["llm"]
    App --> Domain["domain"]
    App --> DataLayer["data"]
    App --> CLI["cli"]
```

## Module Responsibilities

### app/api

FastAPI transport layer. Defines request and response schemas, routes, dependency injection, CORS, logging middleware, global exception handling, and static frontend mounting.

Public classes and modules:

- `ApiModel`
- `RootResponse`
- `HealthResponse`
- `ChatRequest`
- `ChatResponse`
- `RequestLoggingMiddleware`
- `create_app`
- `build_agent_runtime_once`
- `get_runtime`

### app/runtime

Transport-independent runtime. Owns in-memory conversation state and coordinates planner execution plus response generation.

Public class:

- `AgentRuntime`

### app/orchestration

Planner, execution models, validation layer, and orchestration exceptions.

Public classes:

- `Planner`
- `ExecutionPlan`
- `ExecutionResult`
- `Intent`
- `ValidationStatus`
- `ToolResultValidator`

### app/tools

Independent tool layer. This is the planner's only execution surface.

Public classes:

- `ToolRegistry`
- `LookupOrderTool`
- `RetrievePolicyTool`
- `EvaluateReturnTool`
- `EvaluateExchangeTool`
- `EvaluateRefundTool`
- `EvaluateShippingTool`
- `EvaluateCancellationTool`
- `EvaluateAddressChangeTool`
- `CreateEscalationTool`
- `ConversationSummaryTool`

### app/business_rules

Deterministic business-rule engine and rule modules for returns, exchanges, refunds, shipping, cancellations, and address changes.

Public class and major functions:

- `BusinessRulesEngine`
- `evaluate_return`
- `evaluate_exchange`
- `evaluate_refund`
- `evaluate_shipping_issue`
- `evaluate_cancellation`
- `evaluate_address_change`

### app/repositories

Read-only access over validated data. Repositories do not load files and do not parse raw JSON or Markdown.

Public classes:

- `OrdersRepository`
- `PolicyRepository`
- `OrderNotFound`
- `CustomerNotFound`
- `PolicySectionNotFound`
- `InvalidSectionId`

### app/rag

Policy chunking, embedding, in-memory vector search, and public retrieval API.

Public classes:

- `PolicyChunker`
- `HuggingFaceEmbeddingService`
- `InMemoryVectorIndex`
- `Retriever`

### app/llm

LLM contracts, prompt construction, Hugging Face client, and response generation with deterministic fallbacks.

Public classes:

- `AssistantResponse`
- `LLMClient`
- `PromptBuilder`
- `HuggingFaceClient`
- `ResponseGenerator`

### app/data

File loading and validation for orders and policy documents.

Public classes:

- `OrdersLoader`
- `OrdersData`
- `PolicyLoader`
- `PolicyData`
- `PolicySection`

### app/domain

Shared immutable Pydantic models and enums.

Public classes:

- `Customer`
- `Order`
- `OrderItem`
- `OrderStatus`
- `PaymentMethod`
- `EligibilityResult`
- `ToolResult`
- `PolicyChunk`
- `EscalationTicket`
- `ConversationState`

### frontend

Vanilla HTML/CSS/JavaScript frontend served by FastAPI from `/frontend/`. It calls only `POST /chat`.

### tests

Unit, API, frontend, integration, and acceptance tests built with `unittest`.
