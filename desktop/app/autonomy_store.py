"""Small SQLite persistence layer for JARVIS autonomy runs and audit events.

Uses a dedicated table namespace and never changes existing JARVIS tables or
PRAGMA user_version. Each write is transactional and connections are short-lived.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from contextlib import contextmanager
from typing import Any, Dict, Iterable, Optional


SCHEMA_VERSION = 1


class AutonomyStore:
    def __init__(self, db_path: str, timeout: float = 10.0):
        self.db_path = os.path.abspath(db_path)
        self.timeout = timeout
        parent = os.path.dirname(self.db_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        self.initialize()

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.db_path, timeout=self.timeout)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys = ON")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def initialize(self) -> None:
        with self._connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS autonomy_schema (
                    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                    version INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS autonomy_runs (
                    run_id TEXT PRIMARY KEY,
                    goal TEXT NOT NULL,
                    status TEXT NOT NULL,
                    profile TEXT NOT NULL,
                    plan_json TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    current_step INTEGER NOT NULL DEFAULT 0,
                    budget_steps INTEGER NOT NULL,
                    budget_seconds INTEGER NOT NULL,
                    lease_owner TEXT,
                    lease_until REAL,
                    error TEXT
                );
                CREATE TABLE IF NOT EXISTS autonomy_steps (
                    run_id TEXT NOT NULL REFERENCES autonomy_runs(run_id) ON DELETE CASCADE,
                    step_id TEXT NOT NULL,
                    ordinal INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    result_json TEXT,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    idempotency_key TEXT,
                    started_at REAL,
                    finished_at REAL,
                    PRIMARY KEY (run_id, step_id),
                    UNIQUE (run_id, ordinal)
                );
                CREATE TABLE IF NOT EXISTS autonomy_approvals (
                    approval_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL REFERENCES autonomy_runs(run_id) ON DELETE CASCADE,
                    action_digest TEXT NOT NULL,
                    approved INTEGER NOT NULL,
                    expires_at REAL NOT NULL,
                    consumed_at REAL,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS autonomy_audit (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT,
                    step_id TEXT,
                    event_type TEXT NOT NULL,
                    details_json TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_autonomy_runs_status
                    ON autonomy_runs(status, updated_at);
                CREATE INDEX IF NOT EXISTS idx_autonomy_audit_run
                    ON autonomy_audit(run_id, event_id);
            """)
            row = db.execute("SELECT version FROM autonomy_schema WHERE singleton=1").fetchone()
            if row is None:
                db.execute("INSERT INTO autonomy_schema(singleton, version) VALUES(1, ?)", (SCHEMA_VERSION,))
            elif int(row["version"]) > SCHEMA_VERSION:
                raise RuntimeError("Autonomy database schema is newer than this JARVIS build.")
            elif int(row["version"]) < SCHEMA_VERSION:
                raise RuntimeError("Autonomy database migration is required.")

    def create_run(self, goal: str, plan: dict, profile: str = "autonomous_workspace",
                   budget_steps: int = 20, budget_seconds: int = 600) -> str:
        goal = str(goal or "").strip()
        if not goal:
            raise ValueError("goal must not be empty")
        run_id, now = uuid.uuid4().hex, time.time()
        steps = plan.get("steps") or []
        with self._connect() as db:
            db.execute(
                """INSERT INTO autonomy_runs
                   (run_id, goal, status, profile, plan_json, created_at, updated_at,
                    budget_steps, budget_seconds)
                   VALUES (?, ?, 'queued', ?, ?, ?, ?, ?, ?)""",
                (run_id, goal, profile, json.dumps(plan, sort_keys=True), now, now,
                 max(1, int(budget_steps)), max(1, int(budget_seconds))),
            )
            for ordinal, step in enumerate(steps):
                db.execute(
                    """INSERT INTO autonomy_steps
                       (run_id, step_id, ordinal, status, payload_json, idempotency_key)
                       VALUES (?, ?, ?, 'pending', ?, ?)""",
                    (run_id, str(step.get("step_id") or ordinal), ordinal,
                     json.dumps(step, sort_keys=True), step.get("idempotency_key")),
                )
            self._audit(db, run_id, None, "run_created", {"goal": goal, "step_count": len(steps)}, now)
        return run_id

    @staticmethod
    def _audit(db, run_id: Optional[str], step_id: Optional[str], event_type: str,
               details: dict, now: Optional[float] = None) -> None:
        db.execute(
            "INSERT INTO autonomy_audit(run_id, step_id, event_type, details_json, created_at) VALUES(?, ?, ?, ?, ?)",
            (run_id, step_id, event_type, json.dumps(details or {}, sort_keys=True, default=str), now or time.time()),
        )

    def last_audit(self, run_id: str, event_type: str) -> dict:
        with self._connect() as db:
            row = db.execute("SELECT details_json FROM autonomy_audit WHERE run_id=? AND event_type=? ORDER BY event_id DESC LIMIT 1",
                             (run_id, event_type)).fetchone()
        return json.loads(row[0]) if row else {}

    def audit(self, event_type: str, details: Optional[dict] = None,
              run_id: Optional[str] = None, step_id: Optional[str] = None) -> None:
        with self._connect() as db:
            self._audit(db, run_id, step_id, event_type, details or {})

    def update_run(self, run_id: str, status: str, current_step: Optional[int] = None,
                   error: Optional[str] = None) -> None:
        allowed = {"queued", "running", "waiting_approval", "paused", "completed", "failed", "cancelled"}
        if status not in allowed:
            raise ValueError("invalid run status")
        with self._connect() as db:
            if current_step is None:
                db.execute("UPDATE autonomy_runs SET status=?, updated_at=?, error=? WHERE run_id=?",
                           (status, time.time(), error, run_id))
            else:
                db.execute("UPDATE autonomy_runs SET status=?, current_step=?, updated_at=?, error=? WHERE run_id=?",
                           (status, int(current_step), time.time(), error, run_id))
            if db.total_changes == 0:
                raise KeyError(run_id)
            self._audit(db, run_id, None, "run_status", {"status": status, "error": error})

    def checkpoint_step(self, run_id: str, step_id: str, status: str,
                        result: Optional[dict] = None, increment_attempt: bool = False) -> None:
        allowed = {"pending", "running", "waiting_approval", "succeeded", "failed", "skipped"}
        if status not in allowed:
            raise ValueError("invalid step status")
        now = time.time()
        with self._connect() as db:
            row = db.execute("SELECT 1 FROM autonomy_steps WHERE run_id=? AND step_id=?",
                             (run_id, step_id)).fetchone()
            if row is None:
                raise KeyError((run_id, step_id))
            db.execute(
                """UPDATE autonomy_steps SET status=?, result_json=?,
                   attempts=attempts + ?, started_at=CASE WHEN ?='running' THEN COALESCE(started_at, ?) ELSE started_at END,
                   finished_at=CASE WHEN ? IN ('succeeded','failed','skipped') THEN ? ELSE finished_at END
                   WHERE run_id=? AND step_id=?""",
                (status, json.dumps(result, sort_keys=True, default=str) if result is not None else None,
                 1 if increment_attempt else 0, status, now, status, now, run_id, step_id),
            )
            self._audit(db, run_id, step_id, "step_checkpoint", {"status": status, "result": result})

    def get_run(self, run_id: str) -> Optional[dict]:
        with self._connect() as db:
            row = db.execute("SELECT * FROM autonomy_runs WHERE run_id=?", (run_id,)).fetchone()
            if row is None:
                return None
            result = dict(row)
            result["plan"] = json.loads(result.pop("plan_json"))
            result["steps"] = []
            for step in db.execute("SELECT * FROM autonomy_steps WHERE run_id=? ORDER BY ordinal", (run_id,)):
                item = dict(step)
                item["payload"] = json.loads(item.pop("payload_json"))
                item["result"] = json.loads(item.pop("result_json")) if item.get("result_json") else None
                item.pop("result_json", None)
                result["steps"].append(item)
            return result

    def recover_interrupted_runs(self) -> int:
        """Move crash-interrupted work back to a resumable checkpoint state."""
        now = time.time()
        with self._connect() as db:
            rows = db.execute("SELECT run_id FROM autonomy_runs WHERE status='running'").fetchall()
            for row in rows:
                run_id = row["run_id"]
                # A running step may have completed a write just before process
                # death; workspace writes are atomic/idempotent and re-run safely.
                # Test execution requires a fresh approval when re-queued.
                db.execute(
                    """UPDATE autonomy_steps SET status='pending', result_json=NULL,
                       started_at=NULL, finished_at=NULL
                       WHERE run_id=? AND status='running'""", (run_id,))
                db.execute("UPDATE autonomy_runs SET status='paused', updated_at=?, error=? WHERE run_id=?",
                           (now, "Recovered after an interrupted server process.", run_id))
                self._audit(db, run_id, None, "run_recovered_after_interruption", {}, now)
            return len(rows)

    def list_runs(self, limit: int = 50) -> list:
        with self._connect() as db:
            rows = db.execute("SELECT run_id, goal, status, profile, created_at, updated_at, current_step FROM autonomy_runs ORDER BY updated_at DESC LIMIT ?",
                              (max(1, min(int(limit), 200)),)).fetchall()
            return [dict(row) for row in rows]

    def create_approval(self, run_id: str, action_digest: str, approved: bool,
                        expires_at: float) -> str:
        approval_id = uuid.uuid4().hex
        with self._connect() as db:
            db.execute(
                """INSERT INTO autonomy_approvals
                   (approval_id, run_id, action_digest, approved, expires_at, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (approval_id, run_id, action_digest, int(bool(approved)), float(expires_at), time.time()),
            )
            self._audit(db, run_id, None, "approval_recorded",
                        {"approval_id": approval_id, "approved": bool(approved), "expires_at": expires_at})
        return approval_id


    def get_approval(self, approval_id: str) -> Optional[dict]:
        with self._connect() as db:
            row = db.execute("SELECT * FROM autonomy_approvals WHERE approval_id=?", (approval_id,)).fetchone()
            return dict(row) if row else None

    def resolve_approval(self, approval_id: str, approved: bool) -> bool:
        with self._connect() as db:
            cur = db.execute(
                """UPDATE autonomy_approvals SET approved=?
                   WHERE approval_id=? AND consumed_at IS NULL AND expires_at>?""",
                (1 if approved else 2, approval_id, time.time()),
            )
            if cur.rowcount:
                row = db.execute("SELECT run_id FROM autonomy_approvals WHERE approval_id=?", (approval_id,)).fetchone()
                self._audit(db, row["run_id"] if row else None, None,
                            "approval_resolved", {"approval_id": approval_id, "approved": bool(approved)})
            return cur.rowcount == 1

    def consume_approval(self, approval_id: str, action_digest: str) -> bool:
        now = time.time()
        with self._connect() as db:
            cur = db.execute(
                """UPDATE autonomy_approvals SET consumed_at=?
                   WHERE approval_id=? AND action_digest=? AND approved=1
                   AND consumed_at IS NULL AND expires_at>?""",
                (now, approval_id, action_digest, now),
            )
            ok = cur.rowcount == 1
            row = db.execute("SELECT run_id FROM autonomy_approvals WHERE approval_id=?", (approval_id,)).fetchone()
            if row:
                self._audit(db, row["run_id"], None, "approval_consumed",
                            {"approval_id": approval_id, "accepted": ok})
            return ok
