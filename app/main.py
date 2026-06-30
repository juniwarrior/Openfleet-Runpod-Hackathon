from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.brightdata_client import BrightDataClient
from app.governance import authorize_chat, estimate_cost
from app.litellm_bridge import generate_litellm_config
from app.models import BrightDataSearchRequest, BrightDataUnlockRequest, ChatCompletionRequest, EmployeeCreate, FineTuneCreate, FineTuneDatasetCreate, PolicyUpdate
from app.runpod_client import RunPodClient
from app.store import Store

BASE_DIR = Path(__file__).resolve().parent
app = FastAPI(title="RunPod Enterprise AI Gateway", version="0.1.0")
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")
store = Store(os.getenv("GATEWAY_DB_PATH", "data/gateway.sqlite3"))
UPLOAD_DIR = Path(os.getenv("GATEWAY_UPLOAD_DIR", "data/uploads"))
FINE_TUNE_UPLOAD_DIR = Path(os.getenv("FINE_TUNE_UPLOAD_DIR", "data/fine_tuning_uploads"))
FINE_TUNE_DATASET_DIR = Path(os.getenv("FINE_TUNE_DATASET_DIR", "data/fine_tuning_datasets"))


def bearer_key(authorization: Annotated[str | None, Header()] = None, x_employee_key: Annotated[str | None, Header()] = None) -> str:
    if x_employee_key:
        return x_employee_key
    if authorization and authorization.lower().startswith("bearer "):
        return authorization.split(" ", 1)[1].strip()
    raise HTTPException(status_code=401, detail="Use Authorization: Bearer <employee-key>.")


def optional_bearer_key(authorization: Annotated[str | None, Header()] = None, x_employee_key: Annotated[str | None, Header()] = None) -> str | None:
    if x_employee_key:
        return x_employee_key
    if authorization and authorization.lower().startswith("bearer "):
        return authorization.split(" ", 1)[1].strip()
    return None


def public_model(model: dict) -> dict:
    return {
        "id": model["id"],
        "object": "model",
        "created": 0,
        "owned_by": model["provider"],
        "label": model["label"],
        "served_model": model["served_model"],
        "context_window": model["context_window"],
        "speed": model["speed"],
        "pricing": {
            "input_cost_per_million": model["input_cost_per_million"],
            "output_cost_per_million": model["output_cost_per_million"],
        },
    }


def assigned_rows(rows: list[dict], allowed_ids: list[str], id_field: str = "id") -> list[dict]:
    allowed = set(allowed_ids)
    return [row for row in rows if row[id_field] in allowed]


def tool_contract(tool: dict) -> dict:
    endpoint_by_kind = {
        "web-unlocker": "/api/bright-data/unlock",
        "serp": "/api/bright-data/search",
        "pipeline": "/api/bright-data/pipelines",
    }
    schema_by_kind = {
        "web-unlocker": {
            "type": "object",
            "required": ["url"],
            "properties": {
                "url": {"type": "string", "description": "The page URL to fetch through Bright Data Web Unlocker."},
                "zone": {"type": "string", "description": "Optional Bright Data Web Unlocker zone override."},
                "format": {"type": "string", "default": "raw"},
            },
        },
        "serp": {
            "type": "object",
            "required": ["query"],
            "properties": {
                "query": {"type": "string", "description": "Search query to send through Bright Data."},
                "country": {"type": "string", "default": "us"},
                "zone": {"type": "string", "description": "Optional Bright Data SERP zone override."},
                "format": {"type": "string", "default": "raw"},
            },
        },
        "pipeline": {
            "type": "object",
            "required": ["target"],
            "properties": {
                "target": {"type": "string", "description": "Future governed scraper or dataset pipeline target."},
            },
        },
    }
    return {
        **tool,
        "method": "POST",
        "endpoint": endpoint_by_kind.get(tool["kind"], ""),
        "input_schema": schema_by_kind.get(tool["kind"], {"type": "object", "properties": {}}),
        "auth": "Use the same employee key as Authorization: Bearer <employee-key> or X-Employee-Key.",
    }


@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request) -> HTMLResponse:
    state = store.dashboard_state()
    return templates.TemplateResponse(
        request,
        "dashboard.html",
        {
            "state": state,
            "litellm_config": generate_litellm_config(state["models"]),
            "runpod_key_present": bool(os.getenv("RUNPOD_API_KEY")),
            "bright_data_key_present": bool(os.getenv("BRIGHT_DATA_API_KEY")),
        },
    )


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/state")
async def api_state() -> dict:
    state = store.dashboard_state()
    state["litellm_config"] = generate_litellm_config(state["models"])
    return state


@app.get("/v1/models")
async def list_openai_models(api_key: str | None = Depends(optional_bearer_key)) -> dict:
    state = store.dashboard_state()
    models = state["models"]
    if api_key:
        employee = store.employee_by_key(api_key)
        if not employee:
            raise HTTPException(status_code=401, detail="Invalid employee API key.")
        if not employee["active"]:
            raise HTTPException(status_code=403, detail="Employee is inactive.")
        models = assigned_rows(models, store.employee_models(employee["id"]))
    return {"object": "list", "data": [public_model(model) for model in models]}


@app.get("/api/agent/capabilities")
async def agent_capabilities(request: Request, api_key: str = Depends(bearer_key)) -> dict:
    employee = store.employee_by_key(api_key)
    if not employee:
        raise HTTPException(status_code=401, detail="Invalid employee API key.")
    if not employee["active"]:
        raise HTTPException(status_code=403, detail="Employee is inactive.")

    state = store.dashboard_state()
    model_ids = store.employee_models(employee["id"])
    data_source_ids = store.employee_data_sources(employee["id"])
    tool_ids = store.employee_tools(employee["id"])
    models = assigned_rows(state["models"], model_ids)
    data_sources = assigned_rows(state["data_sources"], data_source_ids)
    tools = assigned_rows(state["tools"], tool_ids)
    base_url = str(request.base_url).rstrip("/")
    remaining_budget = round(float(employee["monthly_budget_usd"]) - float(employee["used_usd"]), 6)
    remaining_tokens = int(employee["monthly_token_limit"]) - int(employee["used_tokens"])

    return {
        "employee": {
            "id": employee["id"],
            "name": employee["name"],
            "email": employee["email"],
            "department": employee["department"],
            "role": employee["role"],
            "active": bool(employee["active"]),
        },
        "openai": {
            "base_url": f"{base_url}/v1",
            "chat_completions": f"{base_url}/v1/chat/completions",
            "models": f"{base_url}/v1/models",
            "auth": "Set OPENAI_API_KEY to this employee key.",
        },
        "budgets": {
            "monthly_budget_usd": employee["monthly_budget_usd"],
            "used_usd": employee["used_usd"],
            "remaining_budget_usd": max(0, remaining_budget),
            "monthly_token_limit": employee["monthly_token_limit"],
            "used_tokens": employee["used_tokens"],
            "remaining_tokens": max(0, remaining_tokens),
        },
        "models": [public_model(model) for model in models],
        "data_sources": data_sources,
        "tools": [tool_contract(tool) for tool in tools],
        "routes": {
            "chat": "/v1/chat/completions",
            "models": "/v1/models",
            "bright_data_unlock": "/api/bright-data/unlock",
            "bright_data_search": "/api/bright-data/search",
            "fine_tune_data": "/api/fine-tuning-data/datasets",
            "fine_tunes": "/api/fine-tunes",
        },
    }


@app.post("/api/employees")
async def create_employee(payload: EmployeeCreate) -> dict:
    employee_id = store.add_employee(
        name=payload.name,
        email=payload.email,
        department=payload.department,
        monthly_budget_usd=payload.monthly_budget_usd,
        monthly_token_limit=payload.monthly_token_limit,
    )
    store.set_access(employee_id, payload.model_ids, payload.data_source_ids, payload.tool_ids)
    store.audit(employee_id, "employee.create", None, "allowed", "Owner created employee policy shell.")
    return {"id": employee_id, "state": store.dashboard_state()}


def safe_filename(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", name.strip()).strip(".-")
    return cleaned or "upload.bin"


def assistant_text(response: dict) -> str:
    try:
        choice = response.get("choices", [{}])[0]
        message = choice.get("message", {})
        return str(message.get("content") or choice.get("text") or "")
    except (IndexError, AttributeError):
        return ""


def prompt_text(payload: ChatCompletionRequest) -> str:
    return "\n\n".join(f"{message.role}: {message.content}" for message in payload.messages)


def strip_role_prefix(text: str) -> str:
    return re.sub(r"^(user|assistant|system):\s*", "", text.strip(), flags=re.IGNORECASE)


def dataset_id_from_name(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "training-data"
    return f"ftdata-{slug}"


def jsonl_record(system: str, user: str, assistant: str) -> dict:
    return {
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
            {"role": "assistant", "content": assistant},
        ]
    }


def source_context_record(source: dict) -> dict:
    system = "You are a governed enterprise assistant. Answer using only approved company context."
    return jsonl_record(
        system,
        f"Use the approved {source['kind']} source named {source['name']} for a department-safe answer.",
        (
            f"{source['name']} is an approved {source['kind']} data source owned by {source['owner_department']}. "
            f"Risk level: {source['risk_level']}. Context: {source['description']}"
        ),
    )


@app.post("/api/data-sources/{data_source_id}/assets")
async def upload_data_asset(
    data_source_id: str,
    file: UploadFile = File(...),
    asset_type: str = Form("document"),
) -> dict:
    source = store.row("SELECT id FROM data_sources WHERE id = ?", (data_source_id,))
    if not source:
        raise HTTPException(status_code=404, detail="Unknown data source.")

    filename = safe_filename(file.filename or "upload.bin")
    source_dir = UPLOAD_DIR / safe_filename(data_source_id)
    source_dir.mkdir(parents=True, exist_ok=True)
    target = source_dir / filename
    content = await file.read()
    target.write_bytes(content)
    asset_id = store.add_data_asset(
        data_source_id=data_source_id,
        name=Path(filename).stem,
        asset_type=asset_type,
        file_name=filename,
        file_path=str(target),
        file_size=len(content),
    )
    store.audit(None, "data_asset.upload", None, "allowed", f"Uploaded {filename} to {data_source_id}.")
    return {"id": asset_id, "state": store.dashboard_state()}


@app.post("/api/fine-tuning-data/files")
async def upload_fine_tune_data_file(
    file: UploadFile = File(...),
    asset_type: str = Form("pdf"),
) -> dict:
    filename = safe_filename(file.filename or "training-source.bin")
    FINE_TUNE_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    target = FINE_TUNE_UPLOAD_DIR / filename
    content = await file.read()
    target.write_bytes(content)
    file_id = store.add_fine_tune_data_file(
        name=Path(filename).stem,
        asset_type=asset_type,
        file_name=filename,
        file_path=str(target),
        file_size=len(content),
    )
    store.audit(None, "fine_tune_data.upload", None, "allowed", f"Uploaded fine-tuning source {filename}.")
    return {"id": file_id, "state": store.dashboard_state()}


@app.post("/api/fine-tuning-data/datasets")
async def create_fine_tune_dataset(payload: FineTuneDatasetCreate) -> dict:
    builder_models = {"gpt-5.5", "gpt-5.4-pro"}
    if payload.builder_model not in builder_models:
        raise HTTPException(status_code=400, detail="Choose gpt-5.5 or gpt-5.4-pro.")

    files = store.fine_tune_data_files(payload.file_ids)
    data_sources = [store.row("SELECT * FROM data_sources WHERE id = ?", (source_id,)) for source_id in payload.data_source_ids]
    data_sources = [source for source in data_sources if source]
    conversations = store.conversation_examples(payload.employee_ids, payload.max_examples)
    if not files and not data_sources and not conversations:
        raise HTTPException(status_code=400, detail="Select at least one file or employee conversation source.")

    system = "You are a governed enterprise assistant. Answer using only approved company context."
    records = []
    for file_row in files:
        records.append(
            jsonl_record(
                system,
                f"Create a concise answer using approved source file {file_row['file_name']} ({file_row['asset_type']}).",
                (
                    f"Approved training source {file_row['file_name']} was included by the owner for fine-tuning. "
                    "Use its extracted business context, respect department boundaries, and avoid unsupported claims."
                ),
            )
        )

    for source in data_sources:
        records.append(source_context_record(source))

    for log in conversations[: max(0, payload.max_examples - len(records))]:
        records.append(
            jsonl_record(
                system,
                strip_role_prefix(log["prompt_text"]),
                strip_role_prefix(log["response_text"]),
            )
        )

    if not records:
        raise HTTPException(status_code=400, detail="No usable examples were found.")

    dataset_id = dataset_id_from_name(payload.name)
    FINE_TUNE_DATASET_DIR.mkdir(parents=True, exist_ok=True)
    target = FINE_TUNE_DATASET_DIR / f"{dataset_id}.jsonl"
    target.write_text("\n".join(json.dumps(record) for record in records) + "\n")
    preview = "\n".join(json.dumps(record) for record in records[:3])
    store.add_fine_tune_dataset(
        dataset_id=dataset_id,
        name=payload.name,
        builder_model=payload.builder_model,
        source_file_ids=payload.file_ids,
        data_source_ids=payload.data_source_ids,
        employee_ids=payload.employee_ids,
        example_count=len(records),
        file_path=str(target),
        preview=preview,
    )
    store.audit(None, "fine_tune_data.jsonl", None, "allowed", f"{payload.builder_model} built dataset {dataset_id} with {len(records)} JSONL examples.")
    return {"id": dataset_id, "file_path": str(target), "preview": preview, "state": store.dashboard_state()}


@app.post("/api/policies")
async def update_policy(payload: PolicyUpdate) -> dict:
    store.update_policy(
        employee_id=payload.employee_id,
        budget=payload.monthly_budget_usd,
        token_limit=payload.monthly_token_limit,
        active=payload.active,
    )
    store.set_access(payload.employee_id, payload.model_ids, payload.data_source_ids, payload.tool_ids)
    store.audit(payload.employee_id, "policy.update", None, "allowed", "Owner updated model, data, and tool entitlements.")
    return {"state": store.dashboard_state()}


def authorize_tool(api_key: str, tool_id: str, target: str) -> tuple[dict, dict]:
    employee = store.employee_by_key(api_key)
    if not employee:
        store.audit(None, "tool", tool_id, "blocked", "Unknown employee API key.", prompt_text=target)
        raise HTTPException(status_code=401, detail="Invalid employee API key.")

    if not employee["active"]:
        store.audit(employee["id"], "tool", tool_id, "blocked", "Employee is inactive.", prompt_text=target)
        raise HTTPException(status_code=403, detail="Employee is inactive.")

    tool = store.tool(tool_id)
    if not tool:
        store.audit(employee["id"], "tool", tool_id, "blocked", "Unknown tool.", prompt_text=target)
        raise HTTPException(status_code=404, detail="Unknown tool.")

    if tool_id not in set(store.employee_tools(employee["id"])):
        store.audit(employee["id"], "tool", tool_id, "blocked", "Tool not assigned to employee.", prompt_text=target)
        raise HTTPException(status_code=403, detail="Tool is not assigned to this employee.")

    return employee, tool


@app.post("/api/bright-data/unlock")
async def bright_data_unlock(payload: BrightDataUnlockRequest, api_key: str = Depends(bearer_key)) -> dict:
    tool_id = "brightdata-web-unlocker"
    employee, _tool = authorize_tool(api_key, tool_id, payload.url)
    client = BrightDataClient()
    try:
        result = await client.unlock_url(payload.url, zone=payload.zone, response_format=payload.format)
    except ValueError as exc:
        store.audit(employee["id"], "bright_data.unlock", tool_id, "blocked", str(exc), prompt_text=payload.url)
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    preview = str(result.get("preview", ""))
    store.add_bright_data_run(
        employee_id=employee["id"],
        tool_id=tool_id,
        target=payload.url,
        query="",
        zone=str(result.get("zone", payload.zone or "")),
        status=str(result.get("status", "unknown")),
        mode=str(result.get("mode", "mock")),
        response_preview=preview,
        error=str(result.get("error", "")),
    )
    store.audit(
        employee["id"],
        "bright_data.unlock",
        tool_id,
        "allowed",
        f"Fetched {payload.url} through Bright Data {result.get('mode', 'mock')} mode.",
        prompt_text=payload.url,
        response_text=preview,
    )
    return {"result": result, "state": store.dashboard_state()}


@app.post("/api/bright-data/search")
async def bright_data_search(payload: BrightDataSearchRequest, api_key: str = Depends(bearer_key)) -> dict:
    tool_id = "brightdata-serp"
    employee, _tool = authorize_tool(api_key, tool_id, payload.query)
    client = BrightDataClient()
    try:
        result = await client.search(payload.query, country=payload.country, zone=payload.zone, response_format=payload.format)
    except ValueError as exc:
        store.audit(employee["id"], "bright_data.search", tool_id, "blocked", str(exc), prompt_text=payload.query)
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    preview = str(result.get("preview", ""))
    store.add_bright_data_run(
        employee_id=employee["id"],
        tool_id=tool_id,
        target=str(result.get("url", "")),
        query=payload.query,
        zone=str(result.get("zone", payload.zone or "")),
        status=str(result.get("status", "unknown")),
        mode=str(result.get("mode", "mock")),
        response_preview=preview,
        error=str(result.get("error", "")),
    )
    store.audit(
        employee["id"],
        "bright_data.search",
        tool_id,
        "allowed",
        f"Searched '{payload.query}' through Bright Data {result.get('mode', 'mock')} mode.",
        prompt_text=payload.query,
        response_text=preview,
    )
    return {"result": result, "state": store.dashboard_state()}


@app.get("/api/litellm/config", response_class=PlainTextResponse)
async def litellm_config() -> str:
    return generate_litellm_config(store.dashboard_state()["models"])


@app.post("/api/fine-tunes")
async def create_fine_tune(payload: FineTuneCreate) -> dict:
    if not store.model(payload.base_model_id):
        raise HTTPException(status_code=404, detail="Unknown base model.")
    if not store.row("SELECT id FROM employees WHERE id = ?", (payload.owner_employee_id,)):
        raise HTTPException(status_code=404, detail="Unknown owner employee.")
    missing_sources = [
        source
        for source in payload.dataset_ids
        if not store.row("SELECT id FROM data_sources WHERE id = ?", (source,)) and not store.fine_tune_dataset(source)
    ]
    if missing_sources:
        raise HTTPException(status_code=404, detail=f"Unknown dataset/data source: {', '.join(missing_sources)}")
    job_id = store.add_fine_tune_job(
        name=payload.name,
        owner_employee_id=payload.owner_employee_id,
        base_model_id=payload.base_model_id,
        dataset_ids=payload.dataset_ids,
        budget_usd=payload.budget_usd,
        optimization_method=payload.optimization_method,
        approval_note=payload.approval_note,
    )
    store.audit(payload.owner_employee_id, "fine_tune.request", payload.base_model_id, "allowed", f"Fine-tune job {job_id} started in {payload.optimization_method} mode.")
    return {"id": job_id, "state": store.dashboard_state()}


@app.post("/api/fine-tunes/{job_id}/complete")
async def complete_fine_tune(job_id: int) -> dict:
    try:
        result = store.complete_fine_tune_job(job_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    job = result["job"]
    model = result["model"]
    store.audit(
        job["owner_employee_id"],
        "fine_tune.complete",
        model["id"],
        "allowed",
        f"Fine-tune job {job_id} completed and registered model {model['id']} in the catalog.",
    )
    return {"job": job, "model": model, "state": store.dashboard_state()}


@app.post("/api/runpod/probe")
async def runpod_probe() -> dict:
    client = RunPodClient()
    models = store.dashboard_state()["models"]
    return {
        "runpod_key_present": client.has_key(),
        "models": await client.probe_configured_models(models),
    }


@app.post("/v1/chat/completions")
async def chat_completions(payload: ChatCompletionRequest, api_key: str | None = Depends(optional_bearer_key)) -> dict:
    employee_api_key = payload.x_employee_key or api_key
    if not employee_api_key:
        raise HTTPException(status_code=401, detail="Use Authorization: Bearer <employee-key>, X-Employee-Key, or x_employee_key in the request body.")
    decision = authorize_chat(store, employee_api_key, payload)
    client = RunPodClient()
    response = await client.chat_completion(
        decision.model,
        {
            "messages": [message.model_dump() for message in payload.messages],
            "temperature": payload.temperature,
            "max_tokens": payload.max_tokens,
        },
    )
    usage = response.get("usage", {})
    input_tokens = int(usage.get("prompt_tokens", decision.estimated_input_tokens))
    output_tokens = int(usage.get("completion_tokens", decision.estimated_output_tokens))
    cost_usd = estimate_cost(decision.model, input_tokens, output_tokens)
    store.record_usage(decision.employee["id"], input_tokens, output_tokens, cost_usd)
    store.audit(
        decision.employee["id"],
        "chat",
        payload.model,
        "allowed",
        f"Data scopes: {', '.join(decision.requested_data_sources) or 'none'}.",
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cost_usd=cost_usd,
        prompt_text=prompt_text(payload),
        response_text=assistant_text(response),
    )
    response.setdefault("gateway", {})
    response["gateway"] = {
        "employee_id": decision.employee["id"],
        "employee": decision.employee["name"],
        "model": payload.model,
        "data_sources": decision.requested_data_sources,
        "cost_usd": cost_usd,
        "mode": "live" if client.has_key() and os.getenv(str(decision.model["endpoint_env"])) else "mock",
    }
    return response
