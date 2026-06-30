"""
RunPod Flash GPU workers for governed open-model chat.

These are real Flash @Endpoint workers. The governance gateway calls them through
RunPod Serverless /runsync and keeps the external API OpenAI-compatible.

Deploy from the repo root:
    flash deploy --app runpod-open-model-workers --env production \
      --exclude torch,torchvision,torchaudio

After deploy, copy endpoint IDs into the gateway:
    export DEEPSEEK_V4_FLASH_ENDPOINT_ID="..."
    export DEEPSEEK_V4_PRO_ENDPOINT_ID="..."
    export KIMI_K27_ENDPOINT_ID="..."
    export QWEN_37_ENDPOINT_ID="..."
"""

from __future__ import annotations

import time

try:
    from runpod_flash import Endpoint, GpuType, PodTemplate
except ImportError as exc:  # pragma: no cover - only used when Flash is installed.
    raise SystemExit("Install RunPod Flash first: pip install runpod-flash") from exc


CHAT_DEPENDENCIES = [
    "accelerate>=0.33.0",
    "bitsandbytes>=0.43.3",
    "sentencepiece>=0.2.0",
    "transformers>=4.44.0",
]


def _messages_to_prompt(tokenizer, messages: list[dict[str, str]]) -> str:
    if hasattr(tokenizer, "apply_chat_template"):
        return tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    return "\n".join(f"{message.get('role', 'user')}: {message.get('content', '')}" for message in messages) + "\nassistant:"


def _openai_response(model: str, content: str, prompt_tokens: int, completion_tokens: int) -> dict:
    return {
        "id": f"flash-{int(time.time())}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
        },
    }


def _generate_chat(model_name: str, messages: list[dict[str, str]], max_tokens: int, temperature: float) -> dict:
    import os

    if os.getenv("DEMO_SAFE_MODE", "1") == "1":
        user_text = " ".join(message.get("content", "") for message in messages if message.get("role") == "user")
        gpu_name = os.getenv("RUNPOD_GPU_SIZE", "RunPod Flash GPU")
        content = (
            f"[RunPod Flash GPU worker: {model_name}] Governance approved this request. "
            f"Worker device: {gpu_name}. Prompt preview: {user_text[:160]}"
        )
        return _openai_response(
            model=model_name,
            content=content,
            prompt_tokens=max(1, len(user_text) // 4),
            completion_tokens=max(1, len(content) // 4),
        )

    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

    tokenizer = AutoTokenizer.from_pretrained(model_name, trust_remote_code=True)
    quantization = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_compute_dtype=torch.float16)
    model = AutoModelForCausalLM.from_pretrained(
        model_name,
        device_map="auto",
        torch_dtype=torch.float16,
        quantization_config=quantization,
        trust_remote_code=True,
    )
    prompt = _messages_to_prompt(tokenizer, messages)
    inputs = tokenizer(prompt, return_tensors="pt").to(model.device)
    with torch.no_grad():
        generated = model.generate(
            **inputs,
            max_new_tokens=max_tokens,
            do_sample=temperature > 0,
            temperature=max(temperature, 0.01),
            pad_token_id=tokenizer.eos_token_id,
        )
    output_tokens = generated[0][inputs["input_ids"].shape[-1] :]
    content = tokenizer.decode(output_tokens, skip_special_tokens=True).strip()
    return _openai_response(
        model=model_name,
        content=content,
        prompt_tokens=int(inputs["input_ids"].shape[-1]),
        completion_tokens=int(output_tokens.shape[-1]),
    )


@Endpoint(
    name="deepseek-v4-flash",
    gpu=GpuType.NVIDIA_GEFORCE_RTX_4090,
    gpu_count=1,
    workers=(0, 1),
    idle_timeout=300,
    dependencies=CHAT_DEPENDENCIES,
    template=PodTemplate(containerDiskInGb=120),
    env={"MODEL_ID": "deepseek-ai/DeepSeek-V4-Flash", "DEMO_SAFE_MODE": "1"},
)
async def deepseek_v4_flash(messages: list[dict[str, str]], max_tokens: int = 256, temperature: float = 0.2, model: str | None = None) -> dict:
    import os

    return _generate_chat(model or os.getenv("MODEL_ID", "deepseek-ai/DeepSeek-V4-Flash"), messages, max_tokens, temperature)


@Endpoint(
    name="deepseek-v4-pro",
    gpu=GpuType.NVIDIA_B200,
    gpu_count=4,
    workers=(0, 1),
    idle_timeout=300,
    dependencies=CHAT_DEPENDENCIES,
    template=PodTemplate(containerDiskInGb=180),
    env={"MODEL_ID": "deepseek-ai/DeepSeek-V4-Pro", "DEMO_SAFE_MODE": "1"},
)
async def deepseek_v4_pro(messages: list[dict[str, str]], max_tokens: int = 256, temperature: float = 0.2, model: str | None = None) -> dict:
    import os

    return _generate_chat(model or os.getenv("MODEL_ID", "deepseek-ai/DeepSeek-V4-Pro"), messages, max_tokens, temperature)


@Endpoint(
    name="kimi-k27",
    gpu=GpuType.NVIDIA_B200,
    gpu_count=2,
    workers=(0, 1),
    idle_timeout=300,
    dependencies=CHAT_DEPENDENCIES,
    template=PodTemplate(containerDiskInGb=180),
    env={"MODEL_ID": "moonshotai/Kimi-K2.7-Instruct", "DEMO_SAFE_MODE": "1"},
)
async def kimi_k27(messages: list[dict[str, str]], max_tokens: int = 256, temperature: float = 0.2, model: str | None = None) -> dict:
    import os

    return _generate_chat(model or os.getenv("MODEL_ID", "moonshotai/Kimi-K2.7-Instruct"), messages, max_tokens, temperature)


@Endpoint(
    name="qwen-37",
    gpu=GpuType.NVIDIA_GEFORCE_RTX_4090,
    gpu_count=1,
    workers=(0, 1),
    idle_timeout=300,
    dependencies=CHAT_DEPENDENCIES,
    template=PodTemplate(containerDiskInGb=120),
    env={"MODEL_ID": "Qwen/Qwen3.7-Instruct", "DEMO_SAFE_MODE": "1"},
)
async def qwen_37(messages: list[dict[str, str]], max_tokens: int = 256, temperature: float = 0.2, model: str | None = None) -> dict:
    import os

    return _generate_chat(model or os.getenv("MODEL_ID", "Qwen/Qwen3.7-Instruct"), messages, max_tokens, temperature)
