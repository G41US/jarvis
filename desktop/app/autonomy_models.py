"""Dependency-light data contracts for JARVIS's governed autonomy runtime.

These models intentionally contain no model/provider or desktop-control dependencies.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional
import time


class RunStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class StepStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"


class ActionClass(str, Enum):
    READ = "read"
    DRAFT = "draft"
    WORKSPACE_WRITE = "workspace_write"
    DIAGNOSTIC = "diagnostic"
    EXTERNAL_SEND = "external_send"
    FINANCIAL = "financial"
    DESTRUCTIVE = "destructive"
    SYSTEM_CHANGE = "system_change"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class PlanStep:
    step_id: str
    tool_name: str
    arguments: Dict[str, Any] = field(default_factory=dict)
    action_class: ActionClass = ActionClass.UNKNOWN
    expected_outcome: str = ""
    timeout_seconds: int = 30
    idempotency_key: str = ""

    def to_dict(self) -> Dict[str, Any]:
        value = asdict(self)
        value["action_class"] = self.action_class.value
        return value


@dataclass(frozen=True)
class ExecutionPlan:
    goal: str
    steps: List[PlanStep]
    success_criteria: List[str]
    workspace: Optional[str] = None
    max_steps: int = 20
    max_runtime_seconds: int = 600

    def to_dict(self) -> Dict[str, Any]:
        return {
            "goal": self.goal,
            "steps": [step.to_dict() for step in self.steps],
            "success_criteria": list(self.success_criteria),
            "workspace": self.workspace,
            "max_steps": self.max_steps,
            "max_runtime_seconds": self.max_runtime_seconds,
        }


@dataclass
class ApprovalGrant:
    """Single-use approval bound to one exact action digest."""
    action_digest: str
    expires_at: float
    approved: bool = True
    consumed: bool = False
    grant_id: str = ""


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    requires_approval: bool
    reason: str
    action_digest: str


@dataclass
class RunSnapshot:
    run_id: str
    goal: str
    status: RunStatus = RunStatus.QUEUED
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    current_step: int = 0
    budget_steps: int = 20
    budget_seconds: int = 600
    profile: str = "autonomous_workspace"
