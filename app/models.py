from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, Field


@dataclass(frozen=True)
class ModelRoute:
    id: str
    label: str
    provider: str
    served_model: str
    endpoint_env: str
    speed: str
    context_window: int
    input_cost_per_million: float
    output_cost_per_million: float


@dataclass(frozen=True)
class DataSource:
    id: str
    name: str
    kind: str
    owner_department: str
    risk_level: str
    description: str


@dataclass(frozen=True)
class ToolRoute:
    id: str
    name: str
    provider: str
    kind: str
    risk_level: str
    description: str


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatCompletionRequest(BaseModel):
    model: str
    messages: list[ChatMessage]
    temperature: float = 0.2
    max_tokens: int = 256
    stream: bool = False
    data_sources: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    x_employee_key: str | None = None


class EmployeeCreate(BaseModel):
    name: str
    email: str
    department: str
    monthly_budget_usd: float = 50.0
    monthly_token_limit: int = 100_000
    model_ids: list[str] = Field(default_factory=list)
    data_source_ids: list[str] = Field(default_factory=list)
    tool_ids: list[str] = Field(default_factory=list)


class PolicyUpdate(BaseModel):
    employee_id: int
    model_ids: list[str]
    data_source_ids: list[str]
    tool_ids: list[str] = Field(default_factory=list)
    monthly_budget_usd: float
    monthly_token_limit: int
    active: bool = True


class BrightDataUnlockRequest(BaseModel):
    url: str
    zone: str | None = None
    format: str = "raw"


class BrightDataSearchRequest(BaseModel):
    query: str
    country: str = "us"
    zone: str | None = None
    format: str = "raw"


class FineTuneCreate(BaseModel):
    name: str
    owner_employee_id: int
    base_model_id: str
    dataset_ids: list[str]
    budget_usd: float
    optimization_method: str = "qlora"
    approval_note: str = ""


class FineTuneDatasetCreate(BaseModel):
    name: str
    builder_model: str = "gpt-5.5"
    file_ids: list[int] = Field(default_factory=list)
    data_source_ids: list[str] = Field(default_factory=list)
    employee_ids: list[int] = Field(default_factory=list)
    max_examples: int = 20
