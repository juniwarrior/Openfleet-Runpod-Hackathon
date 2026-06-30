# OpenFleet RunPod Hackathon

OpenFleet RunPod Hackathon is an enterprise AI gateway for governing access to open-source LLMs running on RunPod Flash Serverless.

It gives a company owner one dashboard to assign each employee:

- allowed RunPod-hosted models
- monthly token and dollar budgets
- approved databases, document stores, and skill/data scopes
- governed Bright Data web tools
- auditable OpenAI-compatible chat access
- fine-tuning dataset and job workflows

The system can run locally in deterministic demo mode without live secrets, then switch to real RunPod Flash Serverless endpoints by setting environment variables.

## What Is Done

- Built a FastAPI backend with an OpenAI-compatible `/v1` API.
- Built a Jinja2 dashboard for employee policies, model access, data access, tools, observability, and fine-tuning flows.
- Added SQLite persistence for demo employees, models, data sources, tool access, audit logs, usage, and fine-tuning jobs.
- Added governance checks for employee status, assigned model, assigned data sources, token limits, and budget limits.
- Added RunPod Flash Serverless GPU worker definitions for open-model inference.
- Added a RunPod Flash CPU load-balanced gateway worker.
- Added Bright Data Web Unlocker and SERP-style tool routes behind the same employee policy system.
- Added LiteLLM config generation for OpenAI-style model routing.
- Added tests for governance, API compatibility, Bright Data access, and fine-tuning flows.
- Added `HACKATHON_TECH_STACK.md` to explain the stack to judges.

## Architecture

```text
Employee / Agent / OpenAI SDK
  -> OpenAI-compatible API key
  -> FastAPI governance gateway
  -> policy checks
       - employee active
       - model assigned
       - data source assigned
       - token budget available
       - dollar budget available
  -> RunPod Flash Serverless /runsync
  -> GPU model worker
  -> OpenAI-compatible response
  -> audit log and usage update
```

## Main Tech

- Python 3.11
- FastAPI
- Uvicorn
- Jinja2
- SQLite
- Pydantic
- HTTPX
- LiteLLM config generation
- RunPod Flash Serverless
- Bright Data API integration
- Python `unittest`

## Run Locally

```bash
python3 -m pip install -r requirements.txt
python3 -m uvicorn app.main:app --reload --port 8000
```

Open:

```text
http://127.0.0.1:8000
```

Default seeded employee keys:

| User | Key |
| --- | --- |
| Finance employee | `emp_finance_key` |
| Engineering employee | `emp_eng_key` |
| Owner | `owner_demo_key` |

## Demo Chat Request

```bash
curl http://127.0.0.1:8000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer emp_finance_key" \
  -d '{
    "model": "deepseek-v4-flash",
    "messages": [{"role": "user", "content": "Summarize Q2 revenue risk."}],
    "max_tokens": 120,
    "data_sources": ["finance-postgres"]
  }'
```

If no RunPod API key or endpoint IDs are configured, this returns a deterministic mock response. That keeps the governance demo reliable without exposing secrets.

## RunPod Flash Serverless

The project uses RunPod Flash in two layers.

### GPU Model Workers

Model workers are defined in:

```text
flash/open_model_endpoints.py
runpod-open-model-workers/open_model_endpoints.py
```

Configured model routes:

| Gateway model ID | Served model | GPU target |
| --- | --- | --- |
| `deepseek-v4-flash` | `deepseek-ai/DeepSeek-V4-Flash` | NVIDIA H200 |
| `deepseek-v4-pro` | `deepseek-ai/DeepSeek-V4-Pro` | NVIDIA B200 x4 |
| `kimi-k2.7` | `moonshotai/Kimi-K2.7-Instruct` | NVIDIA B200 x2 |
| `qwen-3.7` | `Qwen/Qwen3.7-Instruct` | NVIDIA H200 |

The gateway calls deployed workers through:

```text
https://api.runpod.ai/v2/{ENDPOINT_ID}/runsync
```

### CPU Governance Gateway

The CPU load-balanced gateway worker is defined in:

```text
runpod-model-workers/gateway_worker.py
```

It exposes:

- `POST /v1/chat/completions`
- `GET /health`
- `GET /state`

## Environment Variables

Copy the example and fill in real values locally or in RunPod secrets.

```bash
cp .env.runpod.example .env.runpod
```

RunPod:

```text
RUNPOD_API_KEY
RUNPOD_ENDPOINT_STYLE=flash
DEEPSEEK_V4_FLASH_ENDPOINT_ID
DEEPSEEK_V4_PRO_ENDPOINT_ID
KIMI_K27_ENDPOINT_ID
QWEN_37_ENDPOINT_ID
```

Bright Data:

```text
BRIGHT_DATA_API_KEY
BRIGHT_DATA_WEB_UNLOCKER_ZONE
BRIGHT_DATA_SERP_ZONE
```

Optional storage paths:

```text
GATEWAY_DB_PATH
GATEWAY_UPLOAD_DIR
FINE_TUNE_UPLOAD_DIR
FINE_TUNE_DATASET_DIR
```

Do not commit filled `.env` files, SQLite databases, upload folders, Flash build bundles, or generated artifacts.

## Bright Data Tools

Employees can be assigned governed web tools:

- Bright Data Web Unlocker
- Bright Data SERP Search
- future scraper pipeline slot

Routes:

```text
POST /api/bright-data/unlock
POST /api/bright-data/search
```

Example:

```bash
curl http://127.0.0.1:8000/api/bright-data/search \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer emp_finance_key" \
  -d '{"query": "RunPod serverless AI governance", "country": "us"}'
```

## Agent Compatibility

Agents can use this gateway like an OpenAI-compatible endpoint:

```bash
export OPENAI_BASE_URL="http://127.0.0.1:8000/v1"
export OPENAI_API_KEY="emp_finance_key"
```

Model discovery:

```bash
curl http://127.0.0.1:8000/v1/models \
  -H "Authorization: Bearer emp_finance_key"
```

Capability discovery:

```bash
curl http://127.0.0.1:8000/api/agent/capabilities \
  -H "Authorization: Bearer emp_finance_key"
```

## Fine-Tuning Demo Flow

The dashboard and API support:

- uploading source files
- creating JSONL training datasets
- using approved data sources and employee conversations as examples
- creating fine-tuning jobs
- completing jobs and registering the resulting model in the catalog

Routes:

```text
POST /api/fine-tuning-data/files
POST /api/fine-tuning-data/datasets
POST /api/fine-tunes
POST /api/fine-tunes/{job_id}/complete
```

## Deploy Notes

Read the deployment plan:

```text
RUNPOD_FLASH_DEPLOYMENT.md
```

Deploy the model workers from:

```bash
cd runpod-open-model-workers
flash deploy --app runpod-open-model-workers --env production \
  --exclude torch,torchvision,torchaudio --python-version 3.11
```

Then copy the generated endpoint IDs into the gateway environment variables.

## Tests

```bash
python3 -m unittest discover -s tests
```

## Important Files

| File | Purpose |
| --- | --- |
| `app/main.py` | Main FastAPI app and API routes |
| `app/governance.py` | Chat policy enforcement |
| `app/store.py` | SQLite schema, seeding, audit, usage |
| `app/catalog.py` | Model, data source, and tool catalog |
| `app/runpod_client.py` | RunPod endpoint client |
| `app/brightdata_client.py` | Bright Data client |
| `app/litellm_bridge.py` | LiteLLM config output |
| `flash/open_model_endpoints.py` | RunPod Flash GPU workers |
| `runpod-model-workers/gateway_worker.py` | RunPod Flash CPU gateway |
| `tests/test_gateway.py` | Test coverage |
| `HACKATHON_TECH_STACK.md` | Judge-facing technical explanation |
