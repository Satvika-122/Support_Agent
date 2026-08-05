# Trendly Support Agent

A production-style agentic customer support system for the Yellow.ai FDE assignment. The project is not a generic chatbot. It is a layered customer support agent that loads Trendly order and policy data, plans tool usage, applies deterministic business rules, retrieves grounded policy evidence, and generates customer-facing responses.

## Project Overview

Trendly Support Agent handles order lookup, returns, exchanges, refunds, shipping issues, cancellations, address changes, policy questions, and escalation cases. The system is designed around clean architecture: transports call the `AgentRuntime`, the runtime calls the planner, the planner calls tools, and tools call repositories, the retriever, and business rules.

The LLM is intentionally restricted. It explains structured results and answers grounded policy questions, but it does not decide eligibility, refunds, exchanges, or escalations.

## Assignment Objective

The assignment goal is to build an agentic customer support system that:

- Uses `orders.json` as the source of truth for order facts.
- Uses `trendly_policy.md` as the source of truth for policy.
- Performs deterministic business-rule evaluation in Python.
- Uses tools as the planner's only execution surface.
- Uses RAG for policy grounding.
- Keeps memory transport-independent.
- Exposes the same core agent through CLI, FastAPI, HTML frontend, Streamlit, and Docker.

## Features

- Order status, courier, tracking number, delivery, and backorder lookup.
- Return eligibility with 30-day window, final sale, non-returnable categories, footwear box rules, and damaged/wrong/defective escalation handling.
- Exchange eligibility with size-only exchange rules, exchange limits, final sale exchange-only behavior, and unavailable-size handling.
- Refund guidance for original payment method, COD refunds, store credit, shipping fee refund rules, delayed shipment compensation, and timelines.
- Shipping handling for delayed shipments, lost parcels, partial shipments, missing items, shipping charges, pickup attempts, non-serviceable pincodes, and self-shipping reimbursement.
- Cancellation and address-change policy evaluation.
- Policy-only RAG answers grounded in `trendly_policy.md`.
- In-memory conversation state with session history, last order, last customer, and last intent.
- FastAPI REST API with validation, CORS, middleware, exception handling, and OpenAPI docs.
- Vanilla HTML/CSS/JavaScript frontend served by FastAPI.
- Streamlit Cloud entrypoint for a hosted demo.
- Docker and Docker Compose packaging.
- Comprehensive unit, API, frontend, integration, and acceptance tests.

## System Architecture

```mermaid
flowchart TD
    User["User"] --> Transport["CLI / FastAPI / Streamlit / HTML Frontend"]
    Transport --> Runtime["AgentRuntime"]
    Runtime --> Planner["Planner"]
    Planner --> Registry["ToolRegistry"]
    Registry --> Tools["Tools"]
    Tools --> OrdersRepo["OrdersRepository"]
    Tools --> PolicyRetriever["Retriever"]
    Tools --> Rules["BusinessRulesEngine"]
    OrdersRepo --> OrdersData["Validated OrdersData"]
    PolicyRetriever --> PolicyRepo["PolicyRepository"]
    PolicyRepo --> PolicyData["Validated PolicyData"]
    Rules --> Result["EligibilityResult"]
    Planner --> Execution["ExecutionResult"]
    Execution --> ResponseGen["ResponseGenerator"]
    ResponseGen --> PromptBuilder["PromptBuilder"]
    PromptBuilder --> HF["Hugging Face LLM"]
    ResponseGen --> AssistantResponse["AssistantResponse"]
```
```mermaid
flowchart TD
    User["User"] --> Transport["CLI / FastAPI / Streamlit / HTML Frontend"]
    Transport --> Runtime["AgentRuntime"]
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

See [ARCHITECTURE.md](ARCHITECTURE.md) for detailed diagrams.

## Tech Stack

- Python 3.11
- Pydantic v2
- FastAPI
- Uvicorn
- Streamlit
- Vanilla HTML/CSS/JavaScript
- SentenceTransformers with `BAAI/bge-small-en-v1.5`
- Hugging Face Inference API
- Docker and Docker Compose
- `unittest`

## Folder Structure

```text
app/
  api/              FastAPI transport layer
  business_rules/   Deterministic eligibility and policy decisions
  cli/              Terminal transport
  data/             JSON and Markdown loading layers
  domain/           Shared Pydantic business entities
  llm/              Prompt building, Hugging Face client, response generation
  orchestration/    Planner, execution models, validation
  rag/              Chunking, embeddings, vector index, retrieval
  repositories/     Read-only access to validated data
  runtime/          Transport-independent agent runtime and memory
  tools/            Planner-callable tool implementations
  utils/            Logging setup
data/
  orders.json
  trendly_policy.md
frontend/
  index.html
  style.css
  script.js
tests/
  unit, API, frontend, integration, and acceptance tests
streamlit_app.py
Dockerfile
docker-compose.yml
requirements.txt
```

## Installation

```powershell
cd D:\proj-1
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

## Environment Variables

Required for LLM-backed responses:

```text
HUGGINGFACE_API_TOKEN
HUGGINGFACE_LLM_MODEL
```

Required when running outside repo-local defaults:

```text
TRENDLY_ORDERS_PATH
TRENDLY_POLICY_PATH
```

Common local Windows values:

```text
TRENDLY_ORDERS_PATH=C:\Users\User\Downloads\orders.json
TRENDLY_POLICY_PATH=C:\Users\User\Downloads\trendly_policy.md
```

Docker and cloud values:

```text
TRENDLY_ORDERS_PATH=/app/data/orders.json
TRENDLY_POLICY_PATH=/app/data/trendly_policy.md
```

Optional:

```text
TRENDLY_LOG_LEVEL=INFO
TRENDLY_DEBUG=true
HUGGINGFACE_TIMEOUT=30
HUGGINGFACE_RETRIES=2
HF_HOME=/tmp/hf-cache
HUGGINGFACE_HUB_CACHE=/tmp/hf-cache/hub
HUGGINGFACE_EMBEDDING_OFFLINE=false
```

Do not commit `.env` files or secrets.

## Local Setup

For CLI or FastAPI using local downloaded files:

```powershell
$env:HUGGINGFACE_API_TOKEN="your_token"
$env:HUGGINGFACE_LLM_MODEL="meta-llama/Llama-3.1-8B-Instruct:novita"
$env:TRENDLY_ORDERS_PATH="C:\Users\User\Downloads\orders.json"
$env:TRENDLY_POLICY_PATH="C:\Users\User\Downloads\trendly_policy.md"
$env:TRENDLY_LOG_LEVEL="INFO"
```

The Streamlit entrypoint defaults to repo-local `data/orders.json` and `data/trendly_policy.md` when path variables are not set.

## Running FastAPI

```powershell
cd D:\proj-1
.\.venv\Scripts\activate
python -m uvicorn app.api.app:app --host 127.0.0.1 --port 8000
```

Open:

```text
http://127.0.0.1:8000
http://127.0.0.1:8000/health
http://127.0.0.1:8000/docs
http://127.0.0.1:8000/frontend/
```

## Running Streamlit

```powershell
cd D:\proj-1
.\.venv\Scripts\activate
streamlit run streamlit_app.py
```

Open:

```text
http://localhost:8501
```

## Running Docker

```powershell
cd D:\proj-1
docker build -t trendly-support-agent:local .
docker run --rm -p 8000:8000 `
  -e HUGGINGFACE_API_TOKEN="your_token" `
  -e HUGGINGFACE_LLM_MODEL="meta-llama/Llama-3.1-8B-Instruct:novita" `
  trendly-support-agent:local
```

Open:

```text
http://127.0.0.1:8000/frontend/
```

## Running Docker Compose

Create a local `.env` file or export variables in the shell, then run:

```powershell
docker compose up --build
```

Compose exposes the app at:

```text
http://127.0.0.1:8000
```

## Running Tests

```powershell
cd D:\proj-1
.\.venv\Scripts\activate
python -m unittest discover -s tests
```

Expected current result:

```text
Ran 227 tests
OK
```

## API Endpoints

### GET /

Returns service metadata.

```json
{
  "application": "Trendly Support Agent",
  "status": "running"
}
```

### GET /health

Returns health status.

```json
{
  "status": "healthy"
}
```

### POST /chat

Request:

```json
{
  "session_id": "abc",
  "message": "Can I return TR-4530?"
}
```

Response:

```json
{
  "session_id": "abc",
  "response": "..."
}
```

## Frontend Usage

The HTML frontend is served at `/frontend/` by the FastAPI app. It uses only `POST /chat` and stores the browser session and conversation messages in `sessionStorage`.

Implemented frontend behavior:

- Welcome message.
- Chat bubbles.
- Typing indicator.
- Auto-scroll.
- Enter-to-send.
- Clear chat.
- Session persistence.
- `stop` keyword disables the input until the chat is cleared.

## Streamlit Deployment

Deploy on Streamlit Community Cloud with:

```text
Repository: Satvika-122/Support_Agent
Branch: main
Main file path: streamlit_app.py
```

Add secrets:

```toml
HUGGINGFACE_API_TOKEN = "your_token"
HUGGINGFACE_LLM_MODEL = "meta-llama/Llama-3.1-8B-Instruct:novita"
TRENDLY_LOG_LEVEL = "INFO"
```

The Streamlit app uses repo-local data files by default.

## Docker Deployment

The Docker image:

- Uses `python:3.11-slim`.
- Installs dependencies from `requirements.txt`.
- Copies `app/`, `frontend/`, and `data/`.
- Exposes port `8000`.
- Runs Uvicorn with `--host 0.0.0.0`.
- Reads `${PORT:-8000}` for cloud compatibility.

Cloud Docker deployments should set:

```text
TRENDLY_ORDERS_PATH=/app/data/orders.json
TRENDLY_POLICY_PATH=/app/data/trendly_policy.md
```

## Example Questions

- What is the delivery status of TR-4530?
- Who is the courier for TR-4521?
- What is the tracking number of TR-4521?
- Can I return TR-4530?
- Can I exchange TR-4530?
- When will I receive my refund for TR-4530?
- My parcel TR-4526 is lost.
- My TR-4530 arrived damaged.
- Can I change the address of order TR-4521?
- What are the shipping charges?
- What is the return pickup policy?
- What is the final sale policy?
- Are beauty products returnable?

## Screenshots

Placeholder for assignment screenshots:

- FastAPI OpenAPI docs.
- HTML frontend.
- Streamlit Cloud app.
- Example order lookup response.
- Example return or escalation response.

## Future Improvements

- Replace in-memory conversation state with Redis.
- Add persistent audit logging.
- Precompute policy embeddings to reduce cloud memory usage.
- Add observability dashboards and tracing.
- Add authenticated admin tools for escalations.
- Add CI/CD workflow for tests and deployment.
- Add API authentication and rate limiting.
- Add production-grade secrets management.
