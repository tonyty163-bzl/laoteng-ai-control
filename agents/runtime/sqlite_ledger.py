"""SQLite-backed disposable sandbox ledger.

This is a local development adapter only. It is not the production SYS-001
schema and must not be pointed at shared or production data.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from .core import Task, TaskStatus


class SQLiteLedger:
    def __init__(self, database_path: str | Path) -> None:
        self.database_path = str(database_path)
        self._connection = sqlite3.connect(self.database_path)
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA foreign_keys = ON")
        self._connection.executescript("""
            CREATE TABLE IF NOT EXISTS sandbox_tasks (
                task_id TEXT PRIMARY KEY,
                run_id TEXT NOT NULL,
                payload_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sandbox_events (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id TEXT NOT NULL UNIQUE,
                event_type TEXT NOT NULL,
                payload_json TEXT NOT NULL
            );
        """)
        self._connection.commit()
        self.tasks: dict[str, Task] = {}
        self.events: list[dict[str, Any]] = []
        self._load()

    def _load(self) -> None:
        for row in self._connection.execute(
            "SELECT task_id, payload_json FROM sandbox_tasks"
        ):
            raw = json.loads(row["payload_json"])
            raw["depends_on"] = tuple(raw.get("depends_on", ()))
            raw["status"] = TaskStatus(raw["status"])
            self.tasks[row["task_id"]] = Task(**raw)
        for row in self._connection.execute(
            "SELECT payload_json FROM sandbox_events ORDER BY sequence"
        ):
            self.events.append(json.loads(row["payload_json"]))

    @staticmethod
    def _task_payload(task: Task) -> dict[str, Any]:
        return {
            "task_id": task.task_id,
            "run_id": task.run_id,
            "title": task.title,
            "objective": task.objective,
            "required_capability": task.required_capability,
            "depends_on": list(task.depends_on),
            "status": task.status.value,
            "assigned_agent_id": task.assigned_agent_id,
            "author_agent_id": task.author_agent_id,
            "input_artifacts": task.input_artifacts,
            "output_artifact": task.output_artifact,
            "last_error": task.last_error,
        }

    def save_task(self, task: Task) -> None:
        payload = json.dumps(self._task_payload(task), ensure_ascii=False, sort_keys=True)
        with self._connection:
            self._connection.execute(
                """INSERT INTO sandbox_tasks(task_id, run_id, payload_json)
                   VALUES (?, ?, ?)
                   ON CONFLICT(task_id) DO UPDATE SET
                     run_id=excluded.run_id, payload_json=excluded.payload_json""",
                (task.task_id, task.run_id, payload),
            )
        self.tasks[task.task_id] = task

    def record(self, event_type: str, **payload: Any) -> None:
        from datetime import datetime, timezone
        from uuid import uuid4

        event = {
            "event_id": str(uuid4()),
            "event_type": event_type,
            "occurred_at": datetime.now(timezone.utc).isoformat(),
            **payload,
        }
        encoded = json.dumps(event, ensure_ascii=False, sort_keys=True)
        with self._connection:
            self._connection.execute(
                "INSERT INTO sandbox_events(event_id, event_type, payload_json) VALUES (?, ?, ?)",
                (event["event_id"], event_type, encoded),
            )
        self.events.append(event)

    def close(self) -> None:
        self._connection.close()
