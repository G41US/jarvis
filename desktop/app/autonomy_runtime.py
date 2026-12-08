"""HTTP control plane for the staged autonomy runtime.

This first integration exposes durable run intake and operator controls only.
It deliberately does not execute queued plans yet; execution is added after the
existing tool registry has per-tool adapters and verification contracts.
"""
from __future__ import annotations

import os
import threading
import time
from typing import Any

from autonomy_models import ActionClass, ExecutionPlan, PlanStep
from autonomy_governor import AutonomyGovernor
from autonomy_store import AutonomyStore


class AutonomyRequestError(ValueError):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


READ_ONLY_TOOLS = frozenset({
    "search_web", "news_headlines", "wikipedia", "fetch_page",
})


class AutonomyRuntime:
    def __init__(self, namespace: dict[str, Any]):
        self.ns = namespace
        self.enabled = os.environ.get("JARVIS_AUTONOMY_ENABLED", "0").strip().lower() in {"1", "true", "yes"}
        self.paused = False
        self.lock = threading.RLock()
        self.store = AutonomyStore(namespace["DB_PATH"])
        workspace = os.environ.get("JARVIS_AUTONOMY_WORKSPACE", "").strip()
        self.governor = AutonomyGovernor(
            approved_workspaces=[workspace] if workspace else [],
            enabled=self.enabled,
            paused=self.paused,
            max_steps=int(os.environ.get("JARVIS_AUTONOMY_MAX_STEPS", "20")),
            max_runtime_seconds=int(os.environ.get("JARVIS_AUTONOMY_MAX_SECONDS", "600")),
        )

    def status(self) -> dict:
        with self.lock:
            return {
                "enabled": self.enabled,
                "paused": self.paused,
                "execution_available": False,
                "queue_mode": "durable_intake_only",
                "allowed_tools": sorted(READ_ONLY_TOOLS.intersection(self.ns.get("_TOOL_REGISTRY", {}))),
            }

    def create_run(self, payload: dict) -> dict:
        if not self.enabled:
            raise AutonomyRequestError(409, "Autonomy is disabled. Set JARVIS_AUTONOMY_ENABLED=1 and restart JARVIS.")
        if self.paused:
            raise HTTPException(status_code=409, detail="Autonomy is paused.")
        goal = str(payload.get("goal") or "").strip()
        raw_steps = payload.get("steps")
        if not goal or not isinstance(raw_steps, list) or not raw_steps:
            raise AutonomyRequestError(422, "Provide a goal and at least one proposed read-only step.")
        if len(raw_steps) > self.governor.max_steps:
            raise HTTPException(status_code=422, detail="Plan exceeds the configured step budget.")

        available = READ_ONLY_TOOLS.intersection(self.ns.get("_TOOL_REGISTRY", {}))
        steps = []
        for index, raw in enumerate(raw_steps):
            if not isinstance(raw, dict):
                raise HTTPException(status_code=422, detail=f"Step {index + 1} must be an object.")
            tool_name = str(raw.get("tool_name") or "").strip()
            arguments = raw.get("arguments") or {}
            if tool_name not in available:
                raise HTTPException(status_code=422, detail=f"Tool is not enabled for autonomous intake: {tool_name or '(empty)'}")
            if not isinstance(arguments, dict):
                raise HTTPException(status_code=422, detail=f"Arguments for step {index + 1} must be an object.")
            steps.append(PlanStep(
                step_id=str(raw.get("step_id") or f"step-{index + 1}"),
                tool_name=tool_name,
                arguments=arguments,
                action_class=ActionClass.READ,
                expected_outcome=str(raw.get("expected_outcome") or ""),
                timeout_seconds=min(120, max(1, int(raw.get("timeout_seconds", 30)))),
                idempotency_key=str(raw.get("idempotency_key") or ""),
            ))

        plan = ExecutionPlan(
            goal=goal,
            steps=steps,
            success_criteria=[str(x) for x in (payload.get("success_criteria") or []) if str(x).strip()],
            max_steps=min(self.governor.max_steps, len(steps)),
            max_runtime_seconds=self.governor.max_runtime_seconds,
        )
        run_id = self.store.create_run(
            goal, plan.to_dict(),
            profile="read_only_research",
            budget_steps=plan.max_steps,
            budget_seconds=plan.max_runtime_seconds,
        )
        self.store.audit("run_queued", {"step_count": len(steps), "mode": "durable_intake_only"}, run_id=run_id)
        return {"run_id": run_id, "status": "queued", "execution_started": False}

    def set_paused(self, paused: bool) -> dict:
        with self.lock:
            self.paused = bool(paused)
            self.governor.paused = self.paused
            self.store.audit("autonomy_paused" if self.paused else "autonomy_resumed", {})
            return self.status()


def install(namespace: dict[str, Any]) -> None:
    app = namespace["app"]
    runtime = AutonomyRuntime(namespace)
    namespace["_AUTONOMY_RUNTIME"] = runtime

    @app.get("/autonomy/status")
    async def autonomy_status():
        return runtime.status()

    @app.get("/autonomy/runs")
    async def autonomy_runs(limit: int = 30):
        return {"runs": runtime.store.list_runs(limit=max(1, min(limit, 100)))}

    @app.get("/autonomy/runs/{run_id}")
    async def autonomy_run(run_id: str):
        run = runtime.store.get_run(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Autonomy run not found.")
        return run

    from fastapi import HTTPException

    @app.post("/autonomy/runs")
    async def autonomy_create_run(payload: dict):
        try:
            return runtime.create_run(payload)
        except AutonomyRequestError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    @app.post("/autonomy/pause")
    async def autonomy_pause(payload: dict):
        if "paused" not in payload or not isinstance(payload["paused"], bool):
            raise HTTPException(status_code=422, detail="paused must be a boolean.")
        return runtime.set_paused(payload["paused"])

    print("[AUTONOMY] control plane loaded; execution remains disabled until the executor integration is complete.")
