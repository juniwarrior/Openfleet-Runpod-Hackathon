from __future__ import annotations

from typing import Any


def generate_litellm_config(models: list[dict[str, Any]]) -> str:
    lines = [
        "# Generated LiteLLM view for RunPod Enterprise AI Gateway",
        "# Route these model names through RunPod vLLM OpenAI-compatible endpoints.",
        "model_list:",
    ]
    for model in models:
        api_base_env = f"{model['id'].upper().replace('-', '_').replace('.', '_')}_API_BASE"
        lines.extend(
            [
                f"  - model_name: {model['id']}",
                "    litellm_params:",
                f"      model: openai/{model['served_model']}",
                f"      api_base: os.environ/{api_base_env}",
                "      api_key: os.environ/RUNPOD_API_KEY",
                "    model_info:",
                f"      label: {model['label']}",
                f"      endpoint_env: {model['endpoint_env']}",
                f"      context_window: {model['context_window']}",
            ]
        )
    lines.extend(
        [
            "",
            "litellm_settings:",
            "  drop_params: true",
            "  num_retries: 2",
            "  request_timeout: 600",
            "",
            "general_settings:",
            "  master_key: os.environ/LITELLM_MASTER_KEY",
            "  database_url: os.environ/DATABASE_URL",
        ]
    )
    return "\n".join(lines) + "\n"
