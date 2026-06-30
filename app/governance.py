from __future__ import annotations

from dataclasses import dataclass

from fastapi import HTTPException

from app.models import ChatCompletionRequest
from app.store import Store


@dataclass(frozen=True)
class Decision:
    employee: dict
    model: dict
    requested_data_sources: list[str]
    estimated_input_tokens: int
    estimated_output_tokens: int
    estimated_cost_usd: float


def estimate_message_tokens(request: ChatCompletionRequest) -> int:
    characters = sum(len(message.content) + len(message.role) for message in request.messages)
    return max(1, characters // 4)


def estimate_cost(model: dict, input_tokens: int, output_tokens: int) -> float:
    input_cost = input_tokens / 1_000_000 * float(model["input_cost_per_million"])
    output_cost = output_tokens / 1_000_000 * float(model["output_cost_per_million"])
    return round(input_cost + output_cost, 6)


def authorize_chat(store: Store, api_key: str, request: ChatCompletionRequest) -> Decision:
    employee = store.employee_by_key(api_key)
    if not employee:
        store.audit(None, "chat", request.model, "blocked", "Unknown employee API key.")
        raise HTTPException(status_code=401, detail="Invalid employee API key.")

    if not employee["active"]:
        store.audit(employee["id"], "chat", request.model, "blocked", "Employee is inactive.")
        raise HTTPException(status_code=403, detail="Employee is inactive.")

    model = store.model(request.model)
    if not model:
        store.audit(employee["id"], "chat", request.model, "blocked", "Unknown model.")
        raise HTTPException(status_code=404, detail="Unknown model.")

    allowed_models = set(store.employee_models(employee["id"]))
    if request.model not in allowed_models:
        store.audit(employee["id"], "chat", request.model, "blocked", "Model not assigned to employee.")
        raise HTTPException(status_code=403, detail="Model is not assigned to this employee.")

    metadata_sources = request.metadata.get("data_sources", [])
    requested_sources = list(dict.fromkeys([*request.data_sources, *metadata_sources]))
    allowed_sources = set(store.employee_data_sources(employee["id"]))
    denied_sources = [source for source in requested_sources if source not in allowed_sources]
    if denied_sources:
        store.audit(
            employee["id"],
            "chat",
            request.model,
            "blocked",
            f"Data source denied: {', '.join(denied_sources)}.",
        )
        raise HTTPException(status_code=403, detail=f"Data source denied: {', '.join(denied_sources)}")

    input_tokens = estimate_message_tokens(request)
    output_tokens = max(1, request.max_tokens)
    total_tokens = input_tokens + output_tokens
    estimated_cost = estimate_cost(model, input_tokens, output_tokens)

    if int(employee["used_tokens"]) + total_tokens > int(employee["monthly_token_limit"]):
        store.audit(employee["id"], "chat", request.model, "blocked", "Monthly token limit would be exceeded.")
        raise HTTPException(status_code=402, detail="Monthly token limit would be exceeded.")

    if float(employee["used_usd"]) + estimated_cost > float(employee["monthly_budget_usd"]):
        store.audit(employee["id"], "chat", request.model, "blocked", "Monthly budget would be exceeded.")
        raise HTTPException(status_code=402, detail="Monthly budget would be exceeded.")

    return Decision(
        employee=employee,
        model=model,
        requested_data_sources=requested_sources,
        estimated_input_tokens=input_tokens,
        estimated_output_tokens=output_tokens,
        estimated_cost_usd=estimated_cost,
    )
