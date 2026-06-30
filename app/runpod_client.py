from __future__ import annotations

import asyncio
import os
import time
from typing import Any

import httpx


class RunPodClient:
    def __init__(self, api_key: str | None = None, timeout: float = 60.0, transport: httpx.AsyncBaseTransport | None = None):
        self.api_key = api_key or os.getenv("RUNPOD_API_KEY", "")
        self.timeout = float(os.getenv("RUNPOD_REQUEST_TIMEOUT_SECONDS", timeout))
        self.transport = transport

    def has_key(self) -> bool:
        return bool(self.api_key)

    async def list_endpoints(self) -> dict[str, Any]:
        if not self.api_key:
            return {"status": "skipped", "detail": "RUNPOD_API_KEY is not set."}

        try:
            async with httpx.AsyncClient(timeout=20.0, transport=self.transport) as client:
                response = await client.get(
                    "https://rest.runpod.io/v1/endpoints",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    params={"includeWorkers": "true"},
                )
                return {"status": response.status_code, "body": response.json() if response.content else None}
        except httpx.HTTPError as exc:
            return {"status": "network-error", "detail": str(exc)}

    async def chat_completion(self, model: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
        endpoint_id = os.getenv(str(model["endpoint_env"]), "")
        if not self.api_key or not endpoint_id:
            return self.mock_chat_completion(model, payload)

        endpoint_style = os.getenv("RUNPOD_ENDPOINT_STYLE", "flash").lower()
        if endpoint_style == "openai":
            return await self.openai_chat_completion(endpoint_id, model, payload)
        return await self.flash_chat_completion(endpoint_id, model, payload)

    async def flash_chat_completion(self, endpoint_id: str, model: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
        body = {
            "input": {
                "model": model["served_model"],
                "messages": payload["messages"],
                "temperature": payload.get("temperature", 0.2),
                "max_tokens": payload.get("max_tokens", 256),
            }
        }
        url = f"https://api.runpod.ai/v2/{endpoint_id}/runsync"
        async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport) as client:
            response = await client.post(
                url,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json=body,
            )
            response.raise_for_status()
            result = response.json()

        if result.get("id") and result.get("status") not in {"COMPLETED", "FAILED", "CANCELLED"}:
            result = await self.poll_flash_job(endpoint_id, str(result["id"]))

        if isinstance(result.get("output"), dict):
            return result["output"]
        if isinstance(result.get("output"), str):
            return self.text_chat_completion(model, payload, result["output"])
        if result.get("error"):
            raise httpx.HTTPStatusError(str(result["error"]), request=response.request, response=response)
        return result

    async def poll_flash_job(self, endpoint_id: str, job_id: str) -> dict[str, Any]:
        deadline = time.time() + self.timeout
        interval = float(os.getenv("RUNPOD_POLL_INTERVAL_SECONDS", "3"))
        url = f"https://api.runpod.ai/v2/{endpoint_id}/status/{job_id}"
        async with httpx.AsyncClient(timeout=30.0, transport=self.transport) as client:
            while time.time() < deadline:
                response = await client.get(
                    url,
                    headers={"Authorization": f"Bearer {self.api_key}"},
                )
                response.raise_for_status()
                result = response.json()
                status = result.get("status")
                if status in {"COMPLETED", "FAILED", "CANCELLED"} or result.get("output") or result.get("error"):
                    return result
                await asyncio.sleep(interval)
        return {"id": job_id, "status": "TIMED_OUT", "error": f"RunPod Flash job did not complete within {self.timeout} seconds."}

    async def openai_chat_completion(self, endpoint_id: str, model: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
        served_model = str(model["served_model"])
        body = {
            "model": served_model,
            "messages": payload["messages"],
            "temperature": payload.get("temperature", 0.2),
            "max_tokens": payload.get("max_tokens", 256),
            "stream": False,
        }
        url = f"https://api.runpod.ai/v2/{endpoint_id}/openai/v1/chat/completions"
        async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport) as client:
            response = await client.post(
                url,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json=body,
            )
            response.raise_for_status()
            return response.json()

    def text_chat_completion(self, model: dict[str, Any], payload: dict[str, Any], text: str) -> dict[str, Any]:
        user_text = " ".join(message.get("content", "") for message in payload["messages"] if message.get("role") == "user")
        input_tokens = max(1, len(user_text) // 4)
        output_tokens = max(1, min(int(payload.get("max_tokens", 128)), max(1, len(text) // 4)))
        return {
            "id": f"flash-{int(time.time())}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": model["id"],
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": text},
                    "finish_reason": "stop",
                }
            ],
            "usage": {
                "prompt_tokens": input_tokens,
                "completion_tokens": output_tokens,
                "total_tokens": input_tokens + output_tokens,
            },
        }

    def mock_chat_completion(self, model: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
        user_text = " ".join(message.get("content", "") for message in payload["messages"] if message.get("role") == "user")
        input_tokens = max(1, len(user_text) // 4)
        output_tokens = min(int(payload.get("max_tokens", 128)), 96)
        return {
            "id": f"mock-{int(time.time())}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": model["id"],
            "choices": [
                {
                    "index": 0,
                    "message": {
                        "role": "assistant",
                        "content": (
                            f"[Demo mode: {model['label']}] Governance approved this request. "
                            "Attach real RUNPOD_API_KEY and Flash endpoint IDs to route the same call to RunPod Flash GPU workers."
                        ),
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

    async def probe_configured_models(self, models: list[dict[str, Any]]) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        endpoint_listing = await self.list_endpoints()
        for model in models:
            endpoint_id = os.getenv(str(model["endpoint_env"]), "")
            results.append(
                {
                    "model": model["id"],
                    "endpoint_env": model["endpoint_env"],
                    "endpoint_configured": bool(endpoint_id),
                    "management_api": endpoint_listing["status"],
                    "endpoint_style": os.getenv("RUNPOD_ENDPOINT_STYLE", "flash"),
                    "mode": "live" if self.api_key and endpoint_id else "mock",
                }
            )
        return results
