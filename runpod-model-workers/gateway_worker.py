from __future__ import annotations

import os
import time
import asyncio
from typing import Any

import httpx
from fastapi import HTTPException
from runpod_flash import Endpoint


api = Endpoint(
    name="runpod-governance-gateway",
    cpu="cpu3c-1-2",
    workers=(0, 2),
    dependencies=["fastapi==0.115.6", "httpx==0.28.1"],
    env={
        "RUNPOD_API_KEY": "{{ RUNPOD_SECRET_your-runpod-secret-name }}",
        "DEEPSEEK_V4_FLASH_ENDPOINT_ID": os.getenv("DEEPSEEK_V4_FLASH_ENDPOINT_ID", ""),
        "DEEPSEEK_V4_PRO_ENDPOINT_ID": os.getenv("DEEPSEEK_V4_PRO_ENDPOINT_ID", ""),
        "KIMI_K27_ENDPOINT_ID": os.getenv("KIMI_K27_ENDPOINT_ID", ""),
        "QWEN_37_ENDPOINT_ID": os.getenv("QWEN_37_ENDPOINT_ID", ""),
    },
)


MODELS: dict[str, dict[str, Any]] = {
    "deepseek-v4-flash": {
        "label": "DeepSeek V4 Flash",
        "served_model": "deepseek-ai/DeepSeek-V4-Flash",
        "endpoint_env": "DEEPSEEK_V4_FLASH_ENDPOINT_ID",
        "input_cost_per_million": 0.18,
        "output_cost_per_million": 0.72,
    },
    "deepseek-v4-pro": {
        "label": "DeepSeek V4 Pro",
        "served_model": "deepseek-ai/DeepSeek-V4-Pro",
        "endpoint_env": "DEEPSEEK_V4_PRO_ENDPOINT_ID",
        "input_cost_per_million": 0.45,
        "output_cost_per_million": 1.80,
    },
    "kimi-k2.7": {
        "label": "Kimi K2.7",
        "served_model": "moonshotai/Kimi-K2.7-Instruct",
        "endpoint_env": "KIMI_K27_ENDPOINT_ID",
        "input_cost_per_million": 0.30,
        "output_cost_per_million": 1.20,
    },
    "qwen-3.7": {
        "label": "Qwen 3.7",
        "served_model": "Qwen/Qwen3.7-Instruct",
        "endpoint_env": "QWEN_37_ENDPOINT_ID",
        "input_cost_per_million": 0.22,
        "output_cost_per_million": 0.88,
    },
}


EMPLOYEES: dict[str, dict[str, Any]] = {
    "emp_finance_key": {
        "name": "Mia Finance",
        "department": "Finance",
        "models": {"deepseek-v4-flash", "kimi-k2.7"},
        "data_sources": {"finance-postgres", "contracts-drive"},
        "monthly_budget_usd": 75.0,
        "monthly_token_limit": 300_000,
    },
    "emp_eng_key": {
        "name": "Noah Engineer",
        "department": "Engineering",
        "models": {"deepseek-v4-flash", "deepseek-v4-pro", "qwen-3.7"},
        "data_sources": {"engineering-vector-store", "support-tickets"},
        "monthly_budget_usd": 150.0,
        "monthly_token_limit": 800_000,
    },
    "owner_demo_key": {
        "name": "Avery Owner",
        "department": "Executive",
        "models": set(MODELS),
        "data_sources": {"finance-postgres", "contracts-drive", "engineering-vector-store", "support-tickets"},
        "monthly_budget_usd": 500.0,
        "monthly_token_limit": 2_000_000,
    },
}


def token_count(messages: list[dict[str, str]]) -> int:
    return max(1, sum(len(item.get("content", "")) for item in messages) // 4)


def cost(model: dict[str, Any], input_tokens: int, output_tokens: int) -> float:
    return round(
        input_tokens / 1_000_000 * model["input_cost_per_million"]
        + output_tokens / 1_000_000 * model["output_cost_per_million"],
        6,
    )


def employee_key(x_employee_key: str | None) -> str:
    if not x_employee_key:
        raise HTTPException(status_code=401, detail="Use X-Employee-Key: <employee-key>.")
    return x_employee_key.strip()


async def poll_flash_job(endpoint_id: str, job_id: str, runpod_key: str, timeout: int = 300) -> dict[str, Any]:
    deadline = time.time() + timeout
    url = f"https://api.runpod.ai/v2/{endpoint_id}/status/{job_id}"
    async with httpx.AsyncClient(timeout=30) as client:
        while time.time() < deadline:
            response = await client.get(url, headers={"Authorization": f"Bearer {runpod_key}"})
            response.raise_for_status()
            result = response.json()
            status = result.get("status")
            if status in {"COMPLETED", "FAILED", "CANCELLED"} or result.get("output") or result.get("error"):
                return result
            await asyncio.sleep(3)
    return {"id": job_id, "status": "TIMED_OUT", "error": f"RunPod Flash job did not complete within {timeout} seconds."}


@api.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@api.get("/state")
async def state() -> dict[str, Any]:
    return {
        "models": list(MODELS),
        "employees": [
            {
                "name": employee["name"],
                "department": employee["department"],
                "models": sorted(employee["models"]),
                "data_sources": sorted(employee["data_sources"]),
            }
            for employee in EMPLOYEES.values()
        ],
        "runpod_key_present": bool(os.getenv("RUNPOD_API_KEY")),
    }


@api.post("/v1/chat/completions")
async def chat_completions(
    model: str,
    messages: list[dict[str, str]],
    x_employee_key: str,
    max_tokens: int = 256,
    data_sources: list[str] | None = None,
    temperature: float = 0.2,
) -> dict[str, Any]:
    payload = {
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
        "data_sources": data_sources or [],
        "temperature": temperature,
    }
    key = employee_key(x_employee_key)
    employee = EMPLOYEES.get(key)
    if not employee:
        raise HTTPException(status_code=401, detail="Invalid employee key.")

    model_id = payload.get("model")
    model = MODELS.get(model_id)
    if not model:
        raise HTTPException(status_code=404, detail="Unknown model.")
    if model_id not in employee["models"]:
        raise HTTPException(status_code=403, detail="Model is not assigned to this employee.")

    requested_sources = set(payload.get("data_sources", []))
    denied_sources = requested_sources - employee["data_sources"]
    if denied_sources:
        raise HTTPException(status_code=403, detail=f"Data source denied: {', '.join(sorted(denied_sources))}")

    messages = payload.get("messages", [])
    max_tokens = int(payload.get("max_tokens", 256))
    endpoint_id = os.getenv(model["endpoint_env"], "")
    runpod_key = os.getenv("RUNPOD_API_KEY", "")

    if endpoint_id and runpod_key and not runpod_key.startswith("{{"):
        url = f"https://api.runpod.ai/v2/{endpoint_id}/runsync"
        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.post(
                url,
                headers={"Authorization": f"Bearer {runpod_key}", "Content-Type": "application/json"},
                json={
                    "input": {
                        "model": model["served_model"],
                        "messages": messages,
                        "temperature": payload.get("temperature", 0.2),
                        "max_tokens": max_tokens,
                    }
                },
            )
            response.raise_for_status()
            result = response.json()
            if result.get("id") and result.get("status") not in {"COMPLETED", "FAILED", "CANCELLED"}:
                result = await poll_flash_job(endpoint_id, str(result["id"]), runpod_key)
            body = result.get("output", result)
    else:
        input_tokens = token_count(messages)
        output_tokens = min(max_tokens, 96)
        body = {
            "id": f"mock-{int(time.time())}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": model_id,
            "choices": [
                {
                    "index": 0,
                    "message": {
                        "role": "assistant",
                        "content": f"[RunPod Flash demo: {model['label']}] Governance approved this request.",
                    },
                    "finish_reason": "stop",
                }
            ],
            "usage": {
                "prompt_tokens": input_tokens,
                "completion_tokens": output_tokens,
                "total_tokens": input_tokens + output_tokens,
            },
        }

    usage = body.get("usage", {})
    input_tokens = int(usage.get("prompt_tokens", token_count(messages)))
    output_tokens = int(usage.get("completion_tokens", max_tokens))
    body["gateway"] = {
        "employee": employee["name"],
        "department": employee["department"],
        "model": model_id,
        "data_sources": sorted(requested_sources),
        "estimated_cost_usd": cost(model, input_tokens, output_tokens),
        "mode": "live" if endpoint_id and runpod_key and not runpod_key.startswith("{{") else "mock",
    }
    return body
