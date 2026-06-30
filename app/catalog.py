from __future__ import annotations

from app.models import DataSource, ModelRoute, ToolRoute


MODEL_CATALOG: list[ModelRoute] = [
    ModelRoute(
        id="deepseek-v4-flash",
        label="DeepSeek V4 Flash",
        provider="runpod-flash",
        served_model="deepseek-ai/DeepSeek-V4-Flash",
        endpoint_env="DEEPSEEK_V4_FLASH_ENDPOINT_ID",
        speed="fast",
        context_window=128_000,
        input_cost_per_million=0.18,
        output_cost_per_million=0.72,
    ),
    ModelRoute(
        id="deepseek-v4-pro",
        label="DeepSeek V4 Pro",
        provider="runpod-flash",
        served_model="deepseek-ai/DeepSeek-V4-Pro",
        endpoint_env="DEEPSEEK_V4_PRO_ENDPOINT_ID",
        speed="reasoning",
        context_window=128_000,
        input_cost_per_million=0.45,
        output_cost_per_million=1.80,
    ),
    ModelRoute(
        id="kimi-k2.7",
        label="Kimi K2.7",
        provider="runpod-flash",
        served_model="moonshotai/Kimi-K2.7-Instruct",
        endpoint_env="KIMI_K27_ENDPOINT_ID",
        speed="long-context",
        context_window=256_000,
        input_cost_per_million=0.30,
        output_cost_per_million=1.20,
    ),
    ModelRoute(
        id="qwen-3.7",
        label="Qwen 3.7",
        provider="runpod-flash",
        served_model="Qwen/Qwen3.7-Instruct",
        endpoint_env="QWEN_37_ENDPOINT_ID",
        speed="balanced",
        context_window=128_000,
        input_cost_per_million=0.22,
        output_cost_per_million=0.88,
    ),
]


DATA_SOURCES: list[DataSource] = [
    DataSource(
        id="finance-postgres",
        name="Finance Postgres",
        kind="database",
        owner_department="Finance",
        risk_level="restricted",
        description="Revenue, spend, invoices, and forecast tables.",
    ),
    DataSource(
        id="contracts-drive",
        name="Contracts Drive",
        kind="documents",
        owner_department="Legal",
        risk_level="confidential",
        description="Vendor agreements and customer contract PDFs.",
    ),
    DataSource(
        id="support-tickets",
        name="Support Tickets",
        kind="database",
        owner_department="Operations",
        risk_level="internal",
        description="Customer support issues and resolution history.",
    ),
    DataSource(
        id="engineering-vector-store",
        name="Engineering Vector Store",
        kind="skills",
        owner_department="Engineering",
        risk_level="internal",
        description="Codebase docs, architecture notes, and debugging playbooks.",
    ),
]


BRIGHT_DATA_TOOLS: list[ToolRoute] = [
    ToolRoute(
        id="brightdata-web-unlocker",
        name="Bright Data Web Unlocker",
        provider="bright-data",
        kind="web-unlocker",
        risk_level="external-web",
        description="Fetch one governed web page through Bright Data Web Unlocker.",
    ),
    ToolRoute(
        id="brightdata-serp",
        name="Bright Data SERP Search",
        provider="bright-data",
        kind="serp",
        risk_level="external-web",
        description="Search the public web through Bright Data SERP-style requests.",
    ),
    ToolRoute(
        id="brightdata-scraper-pipeline",
        name="Bright Data Scraper Pipeline",
        provider="bright-data",
        kind="pipeline",
        risk_level="external-web",
        description="Owner-governed pipeline slot for future dataset/scraper jobs.",
    ),
]


def model_by_id(model_id: str) -> ModelRoute | None:
    return next((model for model in MODEL_CATALOG if model.id == model_id), None)


def data_source_by_id(data_source_id: str) -> DataSource | None:
    return next((source for source in DATA_SOURCES if source.id == data_source_id), None)


def tool_by_id(tool_id: str) -> ToolRoute | None:
    return next((tool for tool in BRIGHT_DATA_TOOLS if tool.id == tool_id), None)
