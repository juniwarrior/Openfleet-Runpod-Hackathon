import os
import tempfile
import unittest
import uuid

from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient

os.environ.setdefault("GATEWAY_DB_PATH", "/tmp/runpod-hackathon-test-main.sqlite3")

from app.governance import authorize_chat
from app.litellm_bridge import generate_litellm_config
from app.main import app, store as app_store
from app.models import ChatCompletionRequest, ChatMessage
from app.runpod_client import RunPodClient
from app.store import Store


class GovernanceTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.store = Store(f"{self.tempdir.name}/test.sqlite3")

    def tearDown(self):
        self.store.close()
        self.tempdir.cleanup()

    def request(self, model="deepseek-v4-flash", data_sources=None, max_tokens=32):
        return ChatCompletionRequest(
            model=model,
            messages=[ChatMessage(role="user", content="What changed in finance?")],
            max_tokens=max_tokens,
            data_sources=data_sources or [],
        )

    def test_allows_assigned_model_and_data_source(self):
        decision = authorize_chat(self.store, "emp_finance_key", self.request(data_sources=["finance-postgres"]))
        self.assertEqual(decision.employee["department"], "Finance")
        self.assertEqual(decision.model["id"], "deepseek-v4-flash")

    def test_blocks_unassigned_model(self):
        with self.assertRaises(HTTPException) as ctx:
            authorize_chat(self.store, "emp_finance_key", self.request(model="qwen-3.7"))
        self.assertEqual(ctx.exception.status_code, 403)

    def test_blocks_unassigned_data_source(self):
        with self.assertRaises(HTTPException) as ctx:
            authorize_chat(self.store, "emp_finance_key", self.request(data_sources=["engineering-vector-store"]))
        self.assertEqual(ctx.exception.status_code, 403)

    def test_blocks_budget_overage(self):
        employee = self.store.employee_by_key("emp_finance_key")
        self.store.update_policy(employee["id"], budget=0.000001, token_limit=300_000, active=True)
        with self.assertRaises(HTTPException) as ctx:
            authorize_chat(self.store, "emp_finance_key", self.request(data_sources=["finance-postgres"], max_tokens=1000))
        self.assertEqual(ctx.exception.status_code, 402)

    def test_litellm_config_contains_runpod_route(self):
        config = generate_litellm_config(self.store.dashboard_state()["models"])
        self.assertIn("model_name: deepseek-v4-flash", config)
        self.assertIn("api_key: os.environ/RUNPOD_API_KEY", config)

    def test_seeded_finance_employee_has_bright_data_tools(self):
        employee = self.store.employee_by_key("emp_finance_key")
        self.assertIn("brightdata-web-unlocker", self.store.employee_tools(employee["id"]))
        self.assertIn("brightdata-serp", self.store.employee_tools(employee["id"]))


class AppTests(unittest.IsolatedAsyncioTestCase):
    async def test_chat_completion_mock_flow(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/v1/chat/completions",
                headers={"Authorization": "Bearer emp_finance_key"},
                json={
                    "model": "deepseek-v4-flash",
                    "messages": [{"role": "user", "content": "Summarize cash flow."}],
                    "max_tokens": 50,
                    "data_sources": ["finance-postgres"],
                },
            )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["gateway"]["mode"], "mock")
        self.assertEqual(body["gateway"]["employee"], "Mia Finance")

    async def test_chat_completion_accepts_employee_key_in_body_for_runpod_flash(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/v1/chat/completions",
                json={
                    "model": "deepseek-v4-flash",
                    "messages": [{"role": "user", "content": "Say OK."}],
                    "max_tokens": 12,
                    "data_sources": ["finance-postgres"],
                    "x_employee_key": "emp_finance_key",
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["gateway"]["employee"], "Mia Finance")

    async def test_openai_models_are_filtered_by_employee_key(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get(
                "/v1/models",
                headers={"Authorization": "Bearer emp_finance_key"},
            )

        self.assertEqual(response.status_code, 200)
        model_ids = {model["id"] for model in response.json()["data"]}
        self.assertIn("deepseek-v4-flash", model_ids)
        self.assertIn("kimi-k2.7", model_ids)
        self.assertNotIn("qwen-3.7", model_ids)

    async def test_agent_capabilities_describes_employee_contract(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get(
                "/api/agent/capabilities",
                headers={"X-Employee-Key": "emp_finance_key"},
            )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["employee"]["name"], "Mia Finance")
        self.assertEqual(body["openai"]["base_url"], "http://test/v1")
        self.assertEqual(body["routes"]["chat"], "/v1/chat/completions")
        self.assertIn("finance-postgres", {source["id"] for source in body["data_sources"]})
        self.assertIn("brightdata-web-unlocker", {tool["id"] for tool in body["tools"]})
        self.assertTrue(all("input_schema" in tool for tool in body["tools"]))

    async def test_runpod_probe_without_key_is_safe(self):
        old = os.environ.pop("RUNPOD_API_KEY", None)
        try:
            client = RunPodClient(api_key="")
            result = await client.list_endpoints()
        finally:
            if old:
                os.environ["RUNPOD_API_KEY"] = old
        self.assertEqual(result["status"], "skipped")

    async def test_bright_data_unlock_mock_flow(self):
        old = os.environ.pop("BRIGHT_DATA_API_KEY", None)
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                response = await client.post(
                    "/api/bright-data/unlock",
                    headers={"Authorization": "Bearer emp_finance_key"},
                    json={"url": "https://example.com", "format": "raw"},
                )
        finally:
            if old:
                os.environ["BRIGHT_DATA_API_KEY"] = old

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["result"]["mode"], "mock")
        self.assertEqual(body["result"]["status"], "ok")
        finance = next(employee for employee in body["state"]["employees"] if employee["api_key"] == "emp_finance_key")
        self.assertGreaterEqual(len(finance["bright_data_runs"]), 1)

    async def test_bright_data_search_requires_tool_assignment(self):
        employee_id = app_store.add_employee(
            name="Blocked Search",
            email=f"blocked.search.{uuid.uuid4().hex}@acme.test",
            department="Operations",
            monthly_budget_usd=25,
            monthly_token_limit=50_000,
        )
        employee = app_store.row("SELECT * FROM employees WHERE id = ?", (employee_id,))
        app_store.set_access(employee_id, ["deepseek-v4-flash"], [], [])
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/api/bright-data/search",
                headers={"Authorization": f"Bearer {employee['api_key']}"},
                json={"query": "RunPod governance", "country": "us"},
            )
        self.assertEqual(response.status_code, 403)

    async def test_completed_fine_tune_registers_assignable_model(self):
        name = f"Audit LoRA {uuid.uuid4().hex[:6]}"
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            create = await client.post(
                "/api/fine-tunes",
                json={
                    "name": name,
                    "owner_employee_id": 1,
                    "base_model_id": "deepseek-v4-flash",
                    "dataset_ids": ["finance-postgres"],
                    "budget_usd": 20,
                },
            )
            job_id = create.json()["id"]
            complete = await client.post(f"/api/fine-tunes/{job_id}/complete")

        self.assertEqual(create.status_code, 200)
        self.assertEqual(complete.status_code, 200)
        body = complete.json()
        model_id = body["model"]["id"]
        self.assertEqual(body["job"]["status"], "completed")
        self.assertTrue(any(model["id"] == model_id for model in body["state"]["models"]))
        owner = next(employee for employee in body["state"]["employees"] if employee["id"] == 1)
        self.assertIn(model_id, owner["models"])

    async def test_fine_tuning_data_builds_jsonl_dataset_for_training(self):
        dataset_name = f"Finance Data {uuid.uuid4().hex[:6]}"
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            upload = await client.post(
                "/api/fine-tuning-data/files",
                data={"asset_type": "excel"},
                files={"file": ("finance.xlsx", b"quarter,revenue\nQ1,100", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            )
            file_id = upload.json()["id"]
            dataset = await client.post(
                "/api/fine-tuning-data/datasets",
                json={
                    "name": dataset_name,
                    "builder_model": "gpt-5.5",
                    "file_ids": [file_id],
                    "data_source_ids": ["finance-postgres"],
                    "employee_ids": [],
                    "max_examples": 5,
                },
            )
            dataset_id = dataset.json()["id"]
            fine_tune = await client.post(
                "/api/fine-tunes",
                json={
                    "name": f"{dataset_name} LoRA",
                    "owner_employee_id": 1,
                    "base_model_id": "deepseek-v4-flash",
                    "dataset_ids": [dataset_id],
                    "budget_usd": 12,
                    "optimization_method": "qlora",
                },
            )

        self.assertEqual(upload.status_code, 200)
        self.assertEqual(dataset.status_code, 200)
        self.assertEqual(fine_tune.status_code, 200)
        self.assertTrue(dataset_id.startswith("ftdata-"))
        self.assertIn("\"messages\"", dataset.json()["preview"])
        self.assertEqual(fine_tune.json()["state"]["fine_tunes"][0]["optimization_method"], "qlora")


if __name__ == "__main__":
    unittest.main()
