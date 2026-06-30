from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.runpod_client import RunPodClient
from app.store import Store


async def main() -> None:
    store = Store(os.getenv("GATEWAY_DB_PATH", "data/gateway.sqlite3"))
    try:
        client = RunPodClient()
        models = store.dashboard_state()["models"]
        result = {
            "runpod_key_present": client.has_key(),
            "models": await client.probe_configured_models(models),
        }
        print(json.dumps(result, indent=2))
    finally:
        store.close()


if __name__ == "__main__":
    asyncio.run(main())
