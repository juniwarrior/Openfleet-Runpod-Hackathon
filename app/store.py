from __future__ import annotations

from datetime import datetime, timedelta
import re
import secrets
import sqlite3
from pathlib import Path
from typing import Any

from app.catalog import BRIGHT_DATA_TOOLS, DATA_SOURCES, MODEL_CATALOG

DEFAULT_DB_PATH = Path("data/gateway.sqlite3")


class Store:
    def __init__(self, db_path: str | Path = DEFAULT_DB_PATH):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False, timeout=30)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA busy_timeout = 30000")
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.migrate()
        self.seed()

    def close(self) -> None:
        self.conn.close()

    def migrate(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS employees (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                department TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'employee',
                api_key TEXT NOT NULL UNIQUE,
                monthly_budget_usd REAL NOT NULL,
                monthly_token_limit INTEGER NOT NULL,
                used_usd REAL NOT NULL DEFAULT 0,
                used_tokens INTEGER NOT NULL DEFAULT 0,
                active INTEGER NOT NULL DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS model_routes (
                id TEXT PRIMARY KEY,
                label TEXT NOT NULL,
                provider TEXT NOT NULL,
                served_model TEXT NOT NULL,
                endpoint_env TEXT NOT NULL,
                speed TEXT NOT NULL,
                context_window INTEGER NOT NULL,
                input_cost_per_million REAL NOT NULL,
                output_cost_per_million REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS data_sources (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                kind TEXT NOT NULL,
                owner_department TEXT NOT NULL,
                risk_level TEXT NOT NULL,
                description TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS employee_model_access (
                employee_id INTEGER NOT NULL,
                model_id TEXT NOT NULL,
                PRIMARY KEY (employee_id, model_id)
            );

            CREATE TABLE IF NOT EXISTS employee_data_access (
                employee_id INTEGER NOT NULL,
                data_source_id TEXT NOT NULL,
                PRIMARY KEY (employee_id, data_source_id)
            );

            CREATE TABLE IF NOT EXISTS tools (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                provider TEXT NOT NULL,
                kind TEXT NOT NULL,
                risk_level TEXT NOT NULL,
                description TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS employee_tool_access (
                employee_id INTEGER NOT NULL,
                tool_id TEXT NOT NULL,
                PRIMARY KEY (employee_id, tool_id)
            );

            CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                employee_id INTEGER,
                action TEXT NOT NULL,
                model_id TEXT,
                input_tokens INTEGER NOT NULL DEFAULT 0,
                output_tokens INTEGER NOT NULL DEFAULT 0,
                cost_usd REAL NOT NULL DEFAULT 0,
                decision TEXT NOT NULL,
                detail TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS data_assets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                data_source_id TEXT NOT NULL,
                name TEXT NOT NULL,
                asset_type TEXT NOT NULL,
                file_name TEXT NOT NULL,
                file_path TEXT NOT NULL,
                file_size INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS fine_tune_jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                name TEXT NOT NULL,
                owner_employee_id INTEGER NOT NULL,
                base_model_id TEXT NOT NULL,
                dataset_ids TEXT NOT NULL,
                budget_usd REAL NOT NULL,
                status TEXT NOT NULL,
                approval_note TEXT NOT NULL,
                optimization_method TEXT NOT NULL DEFAULT 'qlora'
            );

            CREATE TABLE IF NOT EXISTS bright_data_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                employee_id INTEGER NOT NULL,
                tool_id TEXT NOT NULL,
                target TEXT NOT NULL,
                query TEXT NOT NULL DEFAULT '',
                zone TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL,
                mode TEXT NOT NULL,
                response_preview TEXT NOT NULL DEFAULT '',
                error TEXT NOT NULL DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS fine_tune_data_files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                name TEXT NOT NULL,
                asset_type TEXT NOT NULL,
                file_name TEXT NOT NULL,
                file_path TEXT NOT NULL,
                file_size INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS fine_tune_datasets (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                name TEXT NOT NULL,
                builder_model TEXT NOT NULL,
                source_file_ids TEXT NOT NULL,
                data_source_ids TEXT NOT NULL DEFAULT '',
                employee_ids TEXT NOT NULL,
                example_count INTEGER NOT NULL DEFAULT 0,
                file_path TEXT NOT NULL,
                preview TEXT NOT NULL
            );
            """
        )
        self.ensure_column("audit_logs", "prompt_text", "TEXT NOT NULL DEFAULT ''")
        self.ensure_column("audit_logs", "response_text", "TEXT NOT NULL DEFAULT ''")
        self.ensure_column("fine_tune_jobs", "result_model_id", "TEXT NOT NULL DEFAULT ''")
        self.ensure_column("fine_tune_jobs", "completed_at", "TEXT NOT NULL DEFAULT ''")
        self.ensure_column("fine_tune_jobs", "optimization_method", "TEXT NOT NULL DEFAULT 'qlora'")
        self.ensure_column("fine_tune_datasets", "data_source_ids", "TEXT NOT NULL DEFAULT ''")
        self.conn.commit()

    def ensure_column(self, table: str, column: str, definition: str) -> None:
        columns = {row["name"] for row in self.conn.execute(f"PRAGMA table_info({table})").fetchall()}
        if column not in columns:
            self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    def seed(self) -> None:
        for model in MODEL_CATALOG:
            self.conn.execute(
                """
                INSERT INTO model_routes (
                    id, label, provider, served_model, endpoint_env, speed,
                    context_window, input_cost_per_million, output_cost_per_million
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    label=excluded.label,
                    provider=excluded.provider,
                    served_model=excluded.served_model,
                    endpoint_env=excluded.endpoint_env,
                    speed=excluded.speed,
                    context_window=excluded.context_window,
                    input_cost_per_million=excluded.input_cost_per_million,
                    output_cost_per_million=excluded.output_cost_per_million
                """,
                (
                    model.id,
                    model.label,
                    model.provider,
                    model.served_model,
                    model.endpoint_env,
                    model.speed,
                    model.context_window,
                    model.input_cost_per_million,
                    model.output_cost_per_million,
                ),
            )

        for source in DATA_SOURCES:
            self.conn.execute(
                """
                INSERT INTO data_sources (
                    id, name, kind, owner_department, risk_level, description
                )
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name=excluded.name,
                    kind=excluded.kind,
                    owner_department=excluded.owner_department,
                    risk_level=excluded.risk_level,
                    description=excluded.description
                """,
                (
                    source.id,
                    source.name,
                    source.kind,
                    source.owner_department,
                    source.risk_level,
                    source.description,
                ),
            )

        for tool in BRIGHT_DATA_TOOLS:
            self.conn.execute(
                """
                INSERT INTO tools (
                    id, name, provider, kind, risk_level, description
                )
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name=excluded.name,
                    provider=excluded.provider,
                    kind=excluded.kind,
                    risk_level=excluded.risk_level,
                    description=excluded.description
                """,
                (
                    tool.id,
                    tool.name,
                    tool.provider,
                    tool.kind,
                    tool.risk_level,
                    tool.description,
                ),
            )

        if self.scalar("SELECT COUNT(*) FROM data_assets") == 0:
            self.seed_data_assets()

        all_tool_ids = [tool.id for tool in BRIGHT_DATA_TOOLS]
        if self.scalar("SELECT COUNT(*) FROM employees") == 0:
            owner_id = self.add_employee(
                name="Avery Owner",
                email="owner@acme.test",
                department="Executive",
                monthly_budget_usd=500,
                monthly_token_limit=2_000_000,
                role="owner",
                api_key="owner_demo_key",
            )
            finance_id = self.add_employee(
                name="Mia Finance",
                email="mia.finance@acme.test",
                department="Finance",
                monthly_budget_usd=75,
                monthly_token_limit=300_000,
                api_key="emp_finance_key",
            )
            eng_id = self.add_employee(
                name="Noah Engineer",
                email="noah.engineering@acme.test",
                department="Engineering",
                monthly_budget_usd=150,
                monthly_token_limit=800_000,
                api_key="emp_eng_key",
            )
            all_models = [model.id for model in MODEL_CATALOG]
            all_sources = [source.id for source in DATA_SOURCES]
            self.set_access(owner_id, all_models, all_sources, all_tool_ids)
            self.set_access(
                finance_id,
                ["deepseek-v4-flash", "kimi-k2.7"],
                ["finance-postgres", "contracts-drive"],
                ["brightdata-web-unlocker", "brightdata-serp"],
            )
            self.set_access(
                eng_id,
                ["deepseek-v4-flash", "deepseek-v4-pro", "qwen-3.7"],
                ["engineering-vector-store", "support-tickets"],
                ["brightdata-web-unlocker"],
            )
        elif self.scalar("SELECT COUNT(*) FROM employee_tool_access") == 0:
            self.seed_default_tool_access(all_tool_ids)
        self.conn.commit()

    def seed_default_tool_access(self, all_tool_ids: list[str]) -> None:
        for employee in self.rows("SELECT id, role, department FROM employees"):
            if employee["role"] == "owner":
                tool_ids = all_tool_ids
            elif employee["department"].lower() == "finance":
                tool_ids = ["brightdata-web-unlocker", "brightdata-serp"]
            else:
                tool_ids = ["brightdata-web-unlocker"]
            self.conn.executemany(
                "INSERT OR IGNORE INTO employee_tool_access (employee_id, tool_id) VALUES (?, ?)",
                [(employee["id"], tool_id) for tool_id in tool_ids],
            )

    def seed_data_assets(self) -> None:
        sample_assets = [
            ("finance-postgres", "revenue_forecast.sql", "sql", "revenue_forecast.sql", "", 18_432),
            ("finance-postgres", "Q2 board forecast.xlsx", "excel", "q2-board-forecast.xlsx", "", 244_200),
            ("contracts-drive", "Master services agreement.pdf", "pdf", "msa-template.pdf", "", 482_110),
            ("contracts-drive", "Vendor renewal notes.docx", "document", "vendor-renewal-notes.docx", "", 91_004),
            ("support-tickets", "tickets warehouse", "database", "support_tickets", "", 1_820_000),
            ("support-tickets", "Escalation export.csv", "csv", "escalations.csv", "", 332_900),
            ("engineering-vector-store", "Architecture embeddings", "vector", "architecture-index", "", 5_200_000),
            ("engineering-vector-store", "Runbooks collection.pdf", "pdf", "runbooks.pdf", "", 612_300),
        ]
        self.conn.executemany(
            """
            INSERT INTO data_assets (
                data_source_id, name, asset_type, file_name, file_path, file_size
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            sample_assets,
        )

    def scalar(self, query: str, params: tuple[Any, ...] = ()) -> Any:
        return self.conn.execute(query, params).fetchone()[0]

    def rows(self, query: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        return [dict(row) for row in self.conn.execute(query, params).fetchall()]

    def row(self, query: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        result = self.conn.execute(query, params).fetchone()
        return dict(result) if result else None

    def add_employee(
        self,
        name: str,
        email: str,
        department: str,
        monthly_budget_usd: float,
        monthly_token_limit: int,
        role: str = "employee",
        api_key: str | None = None,
    ) -> int:
        key = api_key or f"emp_{secrets.token_urlsafe(18)}"
        cursor = self.conn.execute(
            """
            INSERT INTO employees (
                name, email, department, role, api_key, monthly_budget_usd,
                monthly_token_limit
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (name, email, department, role, key, monthly_budget_usd, monthly_token_limit),
        )
        self.conn.commit()
        return int(cursor.lastrowid)

    def set_access(
        self,
        employee_id: int,
        model_ids: list[str],
        data_source_ids: list[str],
        tool_ids: list[str] | None = None,
    ) -> None:
        self.conn.execute("DELETE FROM employee_model_access WHERE employee_id = ?", (employee_id,))
        self.conn.execute("DELETE FROM employee_data_access WHERE employee_id = ?", (employee_id,))
        self.conn.executemany(
            "INSERT OR IGNORE INTO employee_model_access (employee_id, model_id) VALUES (?, ?)",
            [(employee_id, model_id) for model_id in model_ids],
        )
        self.conn.executemany(
            "INSERT OR IGNORE INTO employee_data_access (employee_id, data_source_id) VALUES (?, ?)",
            [(employee_id, source_id) for source_id in data_source_ids],
        )
        if tool_ids is not None:
            self.conn.execute("DELETE FROM employee_tool_access WHERE employee_id = ?", (employee_id,))
            self.conn.executemany(
                "INSERT OR IGNORE INTO employee_tool_access (employee_id, tool_id) VALUES (?, ?)",
                [(employee_id, tool_id) for tool_id in tool_ids],
            )
        self.conn.commit()

    def update_policy(self, employee_id: int, budget: float, token_limit: int, active: bool) -> None:
        self.conn.execute(
            """
            UPDATE employees
            SET monthly_budget_usd = ?, monthly_token_limit = ?, active = ?
            WHERE id = ?
            """,
            (budget, token_limit, 1 if active else 0, employee_id),
        )
        self.conn.commit()

    def employee_by_key(self, api_key: str) -> dict[str, Any] | None:
        return self.row("SELECT * FROM employees WHERE api_key = ?", (api_key,))

    def employee_models(self, employee_id: int) -> list[str]:
        return [row["model_id"] for row in self.rows("SELECT model_id FROM employee_model_access WHERE employee_id = ?", (employee_id,))]

    def employee_data_sources(self, employee_id: int) -> list[str]:
        return [
            row["data_source_id"]
            for row in self.rows("SELECT data_source_id FROM employee_data_access WHERE employee_id = ?", (employee_id,))
        ]

    def employee_tools(self, employee_id: int) -> list[str]:
        return [
            row["tool_id"]
            for row in self.rows("SELECT tool_id FROM employee_tool_access WHERE employee_id = ?", (employee_id,))
        ]

    def model(self, model_id: str) -> dict[str, Any] | None:
        return self.row("SELECT * FROM model_routes WHERE id = ?", (model_id,))

    def add_model_route(
        self,
        model_id: str,
        label: str,
        provider: str,
        served_model: str,
        endpoint_env: str,
        speed: str,
        context_window: int,
        input_cost_per_million: float,
        output_cost_per_million: float,
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO model_routes (
                id, label, provider, served_model, endpoint_env, speed,
                context_window, input_cost_per_million, output_cost_per_million
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                label=excluded.label,
                provider=excluded.provider,
                served_model=excluded.served_model,
                endpoint_env=excluded.endpoint_env,
                speed=excluded.speed,
                context_window=excluded.context_window,
                input_cost_per_million=excluded.input_cost_per_million,
                output_cost_per_million=excluded.output_cost_per_million
            """,
            (
                model_id,
                label,
                provider,
                served_model,
                endpoint_env,
                speed,
                context_window,
                input_cost_per_million,
                output_cost_per_million,
            ),
        )
        self.conn.commit()

    def tool(self, tool_id: str) -> dict[str, Any] | None:
        return self.row("SELECT * FROM tools WHERE id = ?", (tool_id,))

    def record_usage(self, employee_id: int, input_tokens: int, output_tokens: int, cost_usd: float) -> None:
        self.conn.execute(
            """
            UPDATE employees
            SET used_tokens = used_tokens + ?, used_usd = used_usd + ?
            WHERE id = ?
            """,
            (input_tokens + output_tokens, cost_usd, employee_id),
        )
        self.conn.commit()

    def audit(
        self,
        employee_id: int | None,
        action: str,
        model_id: str | None,
        decision: str,
        detail: str,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cost_usd: float = 0,
        prompt_text: str = "",
        response_text: str = "",
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO audit_logs (
                employee_id, action, model_id, input_tokens, output_tokens,
                cost_usd, decision, detail, prompt_text, response_text
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                employee_id,
                action,
                model_id,
                input_tokens,
                output_tokens,
                cost_usd,
                decision,
                detail,
                prompt_text,
                response_text,
            ),
        )
        self.conn.commit()

    def dashboard_state(self) -> dict[str, Any]:
        employees = self.rows("SELECT * FROM employees ORDER BY department, name")
        models = self.rows("SELECT * FROM model_routes ORDER BY id")
        sources = self.rows("SELECT * FROM data_sources ORDER BY owner_department, name")
        tools = self.rows("SELECT * FROM tools ORDER BY provider, name")
        audits = self.rows("SELECT * FROM audit_logs ORDER BY id DESC LIMIT 40")
        all_audits = self.rows("SELECT * FROM audit_logs ORDER BY id DESC LIMIT 500")
        fine_tunes = self.rows("SELECT * FROM fine_tune_jobs ORDER BY id DESC LIMIT 20")
        fine_tune_data_files = self.rows("SELECT * FROM fine_tune_data_files ORDER BY id DESC LIMIT 40")
        fine_tune_datasets = self.rows("SELECT * FROM fine_tune_datasets ORDER BY created_at DESC LIMIT 40")

        for employee in employees:
            employee["models"] = self.employee_models(employee["id"])
            employee["data_sources"] = self.employee_data_sources(employee["id"])
            employee["tools"] = self.employee_tools(employee["id"])
            employee["bright_data_runs"] = self.bright_data_runs(employee["id"], limit=8)
            employee_logs = [log for log in all_audits if log["employee_id"] == employee["id"]]
            employee["recent_activity"] = employee_logs[:12]
            employee["observability"] = {
                "allowed_count": sum(1 for log in employee_logs if log["decision"] == "allowed"),
                "blocked_count": sum(1 for log in employee_logs if log["decision"] == "blocked"),
                "activity_hours": self.hourly_usage(employee_logs),
            }

        for source in sources:
            source["assets"] = self.data_assets(source["id"])

        total_budget = sum(float(emp["monthly_budget_usd"]) for emp in employees)
        total_spend = sum(float(emp["used_usd"]) for emp in employees)
        total_tokens = sum(int(emp["used_tokens"]) for emp in employees)

        return {
            "employees": employees,
            "models": models,
            "data_sources": sources,
            "tools": tools,
            "audit_logs": audits,
            "fine_tunes": fine_tunes,
            "fine_tune_data_files": fine_tune_data_files,
            "fine_tune_datasets": fine_tune_datasets,
            "metrics": {
                "employee_count": len(employees),
                "model_count": len(models),
                "tool_count": len(tools),
                "monthly_budget_usd": total_budget,
                "used_usd": total_spend,
                "used_tokens": total_tokens,
            },
        }

    def data_assets(self, data_source_id: str) -> list[dict[str, Any]]:
        return self.rows(
            """
            SELECT *
            FROM data_assets
            WHERE data_source_id = ?
            ORDER BY id DESC
            """,
            (data_source_id,),
        )

    def add_data_asset(
        self,
        data_source_id: str,
        name: str,
        asset_type: str,
        file_name: str,
        file_path: str,
        file_size: int,
    ) -> int:
        cursor = self.conn.execute(
            """
            INSERT INTO data_assets (
                data_source_id, name, asset_type, file_name, file_path, file_size
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (data_source_id, name, asset_type, file_name, file_path, file_size),
        )
        self.conn.commit()
        return int(cursor.lastrowid)

    def add_bright_data_run(
        self,
        employee_id: int,
        tool_id: str,
        target: str,
        query: str,
        zone: str,
        status: str,
        mode: str,
        response_preview: str,
        error: str = "",
    ) -> int:
        cursor = self.conn.execute(
            """
            INSERT INTO bright_data_runs (
                employee_id, tool_id, target, query, zone, status, mode,
                response_preview, error
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (employee_id, tool_id, target, query, zone, status, mode, response_preview, error),
        )
        self.conn.commit()
        return int(cursor.lastrowid)

    def bright_data_runs(self, employee_id: int, limit: int = 20) -> list[dict[str, Any]]:
        return self.rows(
            """
            SELECT *
            FROM bright_data_runs
            WHERE employee_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (employee_id, limit),
        )

    def add_fine_tune_data_file(
        self,
        name: str,
        asset_type: str,
        file_name: str,
        file_path: str,
        file_size: int,
    ) -> int:
        cursor = self.conn.execute(
            """
            INSERT INTO fine_tune_data_files (
                name, asset_type, file_name, file_path, file_size
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (name, asset_type, file_name, file_path, file_size),
        )
        self.conn.commit()
        return int(cursor.lastrowid)

    def fine_tune_data_files(self, file_ids: list[int]) -> list[dict[str, Any]]:
        if not file_ids:
            return []
        placeholders = ",".join("?" for _ in file_ids)
        return self.rows(
            f"""
            SELECT *
            FROM fine_tune_data_files
            WHERE id IN ({placeholders})
            ORDER BY id DESC
            """,
            tuple(file_ids),
        )

    def conversation_examples(self, employee_ids: list[int], limit: int) -> list[dict[str, Any]]:
        if not employee_ids:
            return []
        placeholders = ",".join("?" for _ in employee_ids)
        return self.rows(
            f"""
            SELECT audit_logs.*, employees.name AS employee_name, employees.department AS employee_department
            FROM audit_logs
            JOIN employees ON employees.id = audit_logs.employee_id
            WHERE audit_logs.employee_id IN ({placeholders})
              AND audit_logs.action = 'chat'
              AND audit_logs.decision = 'allowed'
              AND audit_logs.prompt_text != ''
              AND audit_logs.response_text != ''
            ORDER BY audit_logs.id DESC
            LIMIT ?
            """,
            (*employee_ids, limit),
        )

    def add_fine_tune_dataset(
        self,
        dataset_id: str,
        name: str,
        builder_model: str,
        source_file_ids: list[int],
        data_source_ids: list[str],
        employee_ids: list[int],
        example_count: int,
        file_path: str,
        preview: str,
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO fine_tune_datasets (
                id, name, builder_model, source_file_ids, data_source_ids, employee_ids,
                example_count, file_path, preview
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name=excluded.name,
                builder_model=excluded.builder_model,
                source_file_ids=excluded.source_file_ids,
                data_source_ids=excluded.data_source_ids,
                employee_ids=excluded.employee_ids,
                example_count=excluded.example_count,
                file_path=excluded.file_path,
                preview=excluded.preview
            """,
            (
                dataset_id,
                name,
                builder_model,
                ",".join(str(item) for item in source_file_ids),
                ",".join(data_source_ids),
                ",".join(str(item) for item in employee_ids),
                example_count,
                file_path,
                preview,
            ),
        )
        self.conn.commit()

    def fine_tune_dataset(self, dataset_id: str) -> dict[str, Any] | None:
        return self.row("SELECT * FROM fine_tune_datasets WHERE id = ?", (dataset_id,))

    def hourly_usage(self, logs: list[dict[str, Any]], hours: int = 12) -> list[dict[str, Any]]:
        now = datetime.utcnow().replace(minute=0, second=0, microsecond=0)
        buckets = []
        for offset in range(hours - 1, -1, -1):
            bucket_start = now - timedelta(hours=offset)
            buckets.append(
                {
                    "hour": bucket_start.strftime("%H:00"),
                    "key": bucket_start.strftime("%Y-%m-%d %H"),
                    "tokens": 0,
                    "cost_usd": 0.0,
                    "requests": 0,
                    "blocked": 0,
                }
            )
        by_key = {bucket["key"]: bucket for bucket in buckets}
        for log in logs:
            try:
                created_at = datetime.strptime(log["created_at"], "%Y-%m-%d %H:%M:%S")
            except ValueError:
                continue
            key = created_at.strftime("%Y-%m-%d %H")
            if key not in by_key:
                continue
            bucket = by_key[key]
            bucket["tokens"] += int(log["input_tokens"]) + int(log["output_tokens"])
            bucket["cost_usd"] = round(float(bucket["cost_usd"]) + float(log["cost_usd"]), 6)
            bucket["requests"] += 1
            if log["decision"] == "blocked":
                bucket["blocked"] += 1
        return buckets

    def add_fine_tune_job(
        self,
        name: str,
        owner_employee_id: int,
        base_model_id: str,
        dataset_ids: list[str],
        budget_usd: float,
        optimization_method: str,
        approval_note: str,
    ) -> int:
        cursor = self.conn.execute(
            """
            INSERT INTO fine_tune_jobs (
                name, owner_employee_id, base_model_id, dataset_ids,
                budget_usd, status, approval_note, optimization_method
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (name, owner_employee_id, base_model_id, ",".join(dataset_ids), budget_usd, "training", approval_note, optimization_method),
        )
        self.conn.commit()
        return int(cursor.lastrowid)

    def fine_tune_job(self, job_id: int) -> dict[str, Any] | None:
        return self.row("SELECT * FROM fine_tune_jobs WHERE id = ?", (job_id,))

    def complete_fine_tune_job(self, job_id: int) -> dict[str, Any]:
        job = self.fine_tune_job(job_id)
        if not job:
            raise ValueError("Unknown fine-tune job.")
        if job["result_model_id"]:
            model = self.model(job["result_model_id"])
            return {"job": job, "model": model}

        base_model = self.model(job["base_model_id"])
        if not base_model:
            raise ValueError("Base model route no longer exists.")

        slug = re.sub(r"[^a-z0-9]+", "-", str(job["name"]).lower()).strip("-") or "custom"
        model_id = f"ft-{slug}-{job_id}"
        label = f"{job['name']} Fine-tune"
        served_model = f"{base_model['served_model']}::{model_id}"
        endpoint_env = f"FINE_TUNE_{job_id}_ENDPOINT_ID"
        input_cost = round(float(base_model["input_cost_per_million"]) * 1.15, 4)
        output_cost = round(float(base_model["output_cost_per_million"]) * 1.15, 4)

        self.add_model_route(
            model_id=model_id,
            label=label,
            provider="runpod-finetune",
            served_model=served_model,
            endpoint_env=endpoint_env,
            speed="custom",
            context_window=int(base_model["context_window"]),
            input_cost_per_million=input_cost,
            output_cost_per_million=output_cost,
        )
        self.conn.execute(
            """
            UPDATE fine_tune_jobs
            SET status = ?, result_model_id = ?, completed_at = ?
            WHERE id = ?
            """,
            ("completed", model_id, datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"), job_id),
        )
        self.conn.execute(
            "INSERT OR IGNORE INTO employee_model_access (employee_id, model_id) VALUES (?, ?)",
            (job["owner_employee_id"], model_id),
        )
        self.conn.commit()
        return {"job": self.fine_tune_job(job_id), "model": self.model(model_id)}
