# RunPod Flash Deployment Plan

This hackathon project uses RunPod Flash end to end:

```text
Company dashboard / governance gateway -> Flash CPU load-balanced endpoint
Open model inference workers            -> Flash GPU @Endpoint workers
```

The dashboard stays OpenAI-compatible for employees, but internally it calls
RunPod Flash model workers through:

```text
https://api.runpod.ai/v2/<FLASH_ENDPOINT_ID>/runsync
```

## Deploy Model Workers

From the isolated GPU worker app:

```bash
cd runpod-open-model-workers
flash deploy --app runpod-open-model-workers --env production \
  --exclude torch,torchvision,torchaudio
```

The Flash workers live in:

```text
runpod-open-model-workers/open_model_endpoints.py
```

The workers currently deploy with `DEMO_SAFE_MODE=1`. That makes the live demo
fast and reliable: the request really runs on a Flash GPU worker and returns the
worker GPU name, without downloading a giant model during judging. To load real
weights, redeploy with `DEMO_SAFE_MODE=0`, a valid `MODEL_ID`, and `HF_TOKEN` if
the model is gated.

## GPU Plan

```text
deepseek-v4-flash  -> Flash @Endpoint, RTX 4090, 1 GPU for reliable demo-safe mode
deepseek-v4-pro    -> Flash @Endpoint, B200, 4 GPUs
kimi-k2.7          -> Flash @Endpoint, B200, 2 GPUs
qwen-3.7           -> Flash @Endpoint, RTX 4090, 1 GPU for reliable demo-safe mode
```

Keep workers at `(0, 1)` while testing. Right before the demo, redeploy or
configure min workers to `1` for the one endpoint you will show live.

## Copy Endpoint IDs

After `flash deploy`, run:

```bash
flash app get runpod-open-model-workers
```

Copy the endpoint IDs into the gateway environment:

```bash
export RUNPOD_ENDPOINT_STYLE=flash
export DEEPSEEK_V4_FLASH_ENDPOINT_ID="<flash-endpoint-id>"
export DEEPSEEK_V4_PRO_ENDPOINT_ID="<flash-endpoint-id>"
export KIMI_K27_ENDPOINT_ID="<flash-endpoint-id>"
export QWEN_37_ENDPOINT_ID="<flash-endpoint-id>"
```

## Test Gateway

```bash
curl -X POST http://127.0.0.1:8001/api/runpod/probe
```

```bash
curl http://127.0.0.1:8001/v1/chat/completions \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer emp_finance_key" \
  -d '{
    "model": "deepseek-v4-flash",
    "messages": [{"role": "user", "content": "Reply with OK only."}],
    "max_tokens": 32,
    "data_sources": ["finance-postgres"]
  }'
```

## Demo Shortcut

For the live judge demo, deploy one GPU worker first, usually `qwen-3.7` or
`deepseek-v4-flash`, verify it works, then assign that model to the employee in
the dashboard. The rest of the gateway, budgets, data access, tools, and audit
trail work the same way.
