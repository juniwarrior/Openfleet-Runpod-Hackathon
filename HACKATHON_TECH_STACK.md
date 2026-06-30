# Hackathon Technology Stack

## Project Summary

This project is a RunPod Enterprise AI Gateway: a governance layer that lets a company owner sell, assign, and monitor access to open-source LLMs running on RunPod.

The key idea is simple:

```text
Employee or agent
  -> OpenAI-compatible gateway
  -> governance checks for model, data, tools, budget, and audit
  -> RunPod Flash Serverless model worker
  -> OpenAI-style response back to the employee
```

For the hackathon, explain it as:

> We built an enterprise control plane for open-source AI. Companies can give every employee one governed API key, decide which RunPod-hosted models and data sources they can use, enforce budgets, and audit every AI or web-tool request.

## Main Technologies

### Python 3.11

The whole backend and RunPod worker layer are Python-based.

Used for:

- FastAPI web server
- governance logic
- RunPod Flash workers
- mock/live API clients
- tests

Important files:

- `app/main.py`
- `app/governance.py`
- `app/runpod_client.py`
- `flash/open_model_endpoints.py`
- `runpod-model-workers/gateway_worker.py`

### FastAPI

FastAPI powers the main local web application and API gateway.

Used for:

- dashboard routes
- employee policy APIs
- OpenAI-compatible `/v1/chat/completions`
- OpenAI-compatible `/v1/models`
- Bright Data tool routes
- fine-tuning dataset and job routes
- health and state endpoints

Important routes:

- `GET /`
- `GET /health`
- `GET /api/state`
- `GET /api/agent/capabilities`
- `GET /v1/models`
- `POST /v1/chat/completions`
- `POST /api/runpod/probe`
- `POST /api/bright-data/unlock`
- `POST /api/bright-data/search`
- `POST /api/fine-tuning-data/datasets`
- `POST /api/fine-tunes`

### Uvicorn

Uvicorn runs the FastAPI app locally.

Local command:

```bash
python3 -m uvicorn app.main:app --reload --port 8000
```

### Jinja2, HTML, CSS, and Vanilla JavaScript

The owner dashboard is server-rendered with Jinja2 templates and enhanced with plain JavaScript.

Used for:

- dashboard UI
- employee cards
- policy forms
- model catalog
- data-source views
- audit/observability dialogs
- RunPod probe button
- test chat modal
- fine-tuning dataset forms

Important files:

- `app/templates/dashboard.html`
- `app/static/styles.css`
- `app/static/app.js`

### SQLite

SQLite is the demo persistence layer.

Used for:

- employees
- model routes
- data sources
- employee model access
- employee data access
- employee tool access
- audit logs
- Bright Data runs
- uploaded data assets
- fine-tuning datasets
- fine-tuning jobs

Important file:

- `app/store.py`

Default database path:

```text
data/gateway.sqlite3
```

### Pydantic

Pydantic models validate API request bodies.

Used for:

- chat completion requests
- employee creation
- policy updates
- Bright Data requests
- fine-tuning dataset creation
- fine-tuning job creation

Important file:

- `app/models.py`

### HTTPX

HTTPX is the async HTTP client.

Used for:

- calling RunPod Serverless endpoints
- polling RunPod Flash jobs
- calling RunPod management API for probes
- calling Bright Data APIs
- testing FastAPI with ASGI transport

Important files:

- `app/runpod_client.py`
- `app/brightdata_client.py`
- `runpod-model-workers/gateway_worker.py`
- `tests/test_gateway.py`

### LiteLLM

The app generates a LiteLLM-compatible config so the model catalog can be routed through OpenAI-style clients.

Used for:

- showing how the same governed model names can plug into common agent/tooling stacks
- producing model entries for RunPod-backed routes

Important file:

- `app/litellm_bridge.py`

Important route:

- `GET /api/litellm/config`

## RunPod Flash Serverless

RunPod Flash Serverless is the most important infrastructure piece in this project.

We use it in two ways:

### 1. GPU Model Workers

The open-source LLMs are defined as RunPod Flash `@Endpoint` workers.

Important file:

- `flash/open_model_endpoints.py`

Configured model workers:

| Gateway model ID | Served model | GPU target | Worker type |
| --- | --- | --- | --- |
| `deepseek-v4-flash` | `deepseek-ai/DeepSeek-V4-Flash` | NVIDIA H200 | Flash GPU endpoint |
| `deepseek-v4-pro` | `deepseek-ai/DeepSeek-V4-Pro` | NVIDIA B200 x4 | Flash GPU endpoint |
| `kimi-k2.7` | `moonshotai/Kimi-K2.7-Instruct` | NVIDIA B200 x2 | Flash GPU endpoint |
| `qwen-3.7` | `Qwen/Qwen3.7-Instruct` | NVIDIA H200 | Flash GPU endpoint |

Each worker returns an OpenAI-compatible chat completion object, so the rest of the system can treat RunPod-hosted open models like normal chat models.

The gateway calls these workers through:

```text
https://api.runpod.ai/v2/{ENDPOINT_ID}/runsync
```

### 2. CPU Load-Balanced Governance Gateway

There is also a RunPod Flash CPU load-balanced endpoint for the governance gateway.

Important file:

- `runpod-model-workers/gateway_worker.py`

This exposes:

- `POST /v1/chat/completions`
- `GET /health`
- `GET /state`

Why this matters for the hackathon:

- GPU workers handle expensive model inference.
- CPU gateway handles policy, auth, data scopes, budget checks, and routing.
- Workers can scale down to zero for cost control.
- Workers can scale up when traffic arrives.
- The same code can run locally for demo mode or live on RunPod.

## OpenAI-Compatible API Layer

The app exposes an OpenAI-style API so existing tools can use it without custom integration.

Example:

```bash
export OPENAI_BASE_URL="http://127.0.0.1:8000/v1"
export OPENAI_API_KEY="emp_finance_key"
```

Then clients can call:

```text
POST /v1/chat/completions
GET /v1/models
```

This makes the gateway compatible with:

- OpenAI SDK-style clients
- LangGraph agents
- LiteLLM routing
- custom internal tools
- Codex-style local configuration

## Governance System

The governance layer is the main product feature.

For every request, the gateway checks:

- Is the employee API key valid?
- Is the employee active?
- Is the requested model assigned to that employee?
- Are the requested data sources assigned to that employee?
- Would the request exceed monthly token limits?
- Would the request exceed monthly dollar budget?
- Should the request be allowed or blocked?
- What should be written to the audit log?

Important files:

- `app/governance.py`
- `app/store.py`
- `app/main.py`

Seeded demo keys:

| Role | API key |
| --- | --- |
| Finance employee | `emp_finance_key` |
| Engineering employee | `emp_eng_key` |
| Owner | `owner_demo_key` |

## Model Catalog

The model catalog lives in code and is seeded into SQLite.

Important file:

- `app/catalog.py`

Models:

- DeepSeek V4 Flash
- DeepSeek V4 Pro
- Kimi K2.7
- Qwen 3.7

Each model has:

- gateway model ID
- provider
- served model name
- RunPod endpoint environment variable
- speed label
- context window
- input token cost
- output token cost

## Data Access Controls

The gateway models enterprise data boundaries.

Configured data sources:

- `finance-postgres`
- `contracts-drive`
- `support-tickets`
- `engineering-vector-store`

The employee can only request data sources assigned to them. If they request an unauthorized source, the gateway blocks the request.

## Bright Data Governed Web Tools

The project includes governed external web tools through Bright Data.

Used for:

- Web Unlocker-style page access
- SERP/search-style web access
- future scraper pipeline slots

Important files:

- `app/brightdata_client.py`
- `app/catalog.py`
- `app/main.py`

Routes:

- `POST /api/bright-data/unlock`
- `POST /api/bright-data/search`

The same employee policy system controls these tools. An employee can only use Bright Data tools if the owner assigned those tools to them.

## Fine-Tuning Workflow

The app includes a demo fine-tuning workflow.

Used for:

- uploading source files
- creating JSONL training datasets
- building datasets from data sources and employee conversations
- creating fine-tune jobs
- completing jobs and registering the resulting model back into the catalog

Important routes:

- `POST /api/fine-tuning-data/files`
- `POST /api/fine-tuning-data/datasets`
- `POST /api/fine-tunes`
- `POST /api/fine-tunes/{job_id}/complete`

Important storage paths:

- `data/fine_tuning_uploads/`
- `data/fine_tuning_datasets/`

## AI and ML Libraries

The RunPod GPU workers use these libraries for real model inference:

- `transformers`
- `torch`
- `accelerate`
- `bitsandbytes`
- `sentencepiece`

The current worker code uses `DEMO_SAFE_MODE=1` by default. In demo-safe mode, the GPU worker still runs on RunPod and returns worker/device information, but it avoids downloading huge model weights during judging.

For real model loading:

```text
DEMO_SAFE_MODE=0
MODEL_ID=<hugging-face-model-id>
HF_TOKEN=<token-if-model-is-gated>
```

## Testing

The project uses Python `unittest` with HTTPX ASGI transport.

Important file:

- `tests/test_gateway.py`

Tests cover:

- allowed model/data access
- blocked model access
- blocked data access
- budget overage
- LiteLLM config generation
- Bright Data tool assignment
- OpenAI-compatible chat mock flow
- employee key passed in body for RunPod Flash
- filtered model listing
- agent capability contract
- fine-tuning dataset/job flow

Run tests:

```bash
python3 -m unittest discover -s tests
```

## Environment Variables

### RunPod

```text
RUNPOD_API_KEY
RUNPOD_ENDPOINT_STYLE=flash
DEEPSEEK_V4_FLASH_ENDPOINT_ID
DEEPSEEK_V4_PRO_ENDPOINT_ID
KIMI_K27_ENDPOINT_ID
QWEN_37_ENDPOINT_ID
RUNPOD_REQUEST_TIMEOUT_SECONDS
RUNPOD_POLL_INTERVAL_SECONDS
```

### Bright Data

```text
BRIGHT_DATA_API_KEY
BRIGHT_DATA_WEB_UNLOCKER_ZONE
BRIGHT_DATA_SERP_ZONE
```

### App Storage

```text
GATEWAY_DB_PATH
GATEWAY_UPLOAD_DIR
FINE_TUNE_UPLOAD_DIR
FINE_TUNE_DATASET_DIR
```

### Optional AI Builder

```text
OPENAI_API_KEY
```

The app can still run in deterministic mock/demo mode when live API keys are missing.

## Deployment Files

Important deployment-related files:

- `.flash/flash_manifest.json`
- `RUNPOD_FLASH_DEPLOYMENT.md`
- `.env.runpod.example`
- `runpod-open-model-workers/README.md`
- `runpod-model-workers/README.md`

The Flash manifest shows the deployed resource plan:

- four live GPU serverless model endpoints
- one CPU load-balanced governance gateway
- RunPod Flash base images
- worker min/max counts
- idle timeouts
- GPU selections
- endpoint route mappings

## Hackathon Explanation

### One-Minute Pitch

We built a governed AI gateway for companies that want open-source models without losing enterprise control. The owner gets a dashboard to assign each employee specific RunPod-hosted models, data sources, web tools, token limits, and monthly budgets. Employees and agents use one OpenAI-compatible API key, while the gateway enforces policy, routes approved requests to RunPod Flash Serverless GPU workers, and records an audit trail.

### What Makes It Useful

- Open-source models become enterprise-manageable.
- RunPod Flash Serverless keeps model infrastructure scalable.
- Employees get normal OpenAI-compatible APIs.
- Owners get budget control, data access control, and audit logs.
- External web tools are governed the same way as models.
- The system works in mock mode for reliable demos and live mode for real RunPod endpoints.

### What To Demo

1. Open the dashboard.
2. Show employees and their assigned models/data/tools.
3. Show the model catalog backed by RunPod endpoint environment variables.
4. Send a chat request with `emp_finance_key`.
5. Show that the response includes gateway metadata.
6. Try an unauthorized model or data source and show it gets blocked.
7. Click RunPod probe to show endpoint readiness.
8. Show Bright Data tools are also governed per employee.
9. Show audit/observability for the employee.
10. Explain that the same request can run locally in mock mode or live through RunPod Flash Serverless.

## Short Architecture Diagram

```text
Owner Dashboard
  -> FastAPI + Jinja2 UI
  -> SQLite policy store

Employee / Agent
  -> OpenAI-compatible API key
  -> /v1/chat/completions
  -> Governance checks
       - employee active
       - model assigned
       - data source assigned
       - budget available
       - token limit available
  -> RunPodClient
  -> RunPod Flash Serverless /runsync
  -> GPU model worker
  -> OpenAI-compatible response
  -> audit log and usage update
```

## Files To Mention To Judges

| File | Purpose |
| --- | --- |
| `app/main.py` | Main FastAPI app, dashboard, API routes |
| `app/governance.py` | Policy enforcement for chat requests |
| `app/store.py` | SQLite schema, seeding, usage, audit logs |
| `app/catalog.py` | Model, data source, and tool catalog |
| `app/runpod_client.py` | Calls RunPod Flash Serverless endpoints |
| `app/brightdata_client.py` | Governed Bright Data web/search client |
| `app/litellm_bridge.py` | Generates LiteLLM-compatible config |
| `flash/open_model_endpoints.py` | RunPod Flash GPU model workers |
| `runpod-model-workers/gateway_worker.py` | RunPod Flash CPU gateway worker |
| `.flash/flash_manifest.json` | Generated Flash deployment manifest |
| `tests/test_gateway.py` | Governance and API tests |
