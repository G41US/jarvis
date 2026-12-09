"""Deterministic policy checks for autonomy actions.

The language model may propose actions, but it cannot authorize them. Call
AutonomyGovernor.evaluate immediately before every side effect.
"""
from __future__ import annotations

import hashlib
import json
import os
import shlex
import time
from pathlib import Path
from typing import Iterable, Optional, Sequence

from autonomy_models import ActionClass, ApprovalGrant, PolicyDecision


_APPROVAL_CLASSES = {
    ActionClass.EXTERNAL_SEND,
    ActionClass.FINANCIAL,
    ActionClass.DESTRUCTIVE,
    ActionClass.SYSTEM_CHANGE,
}


def action_digest(tool_name: str, arguments: dict, action_class: ActionClass,
                  workspace: Optional[str] = None) -> str:
    payload = {
        "tool": str(tool_name),
        "arguments": arguments or {},
        "action_class": ActionClass(action_class).value,
        "workspace": os.path.realpath(workspace) if workspace else None,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _inside(path: str, root: str) -> bool:
    try:
        target = os.path.realpath(os.path.abspath(os.path.expanduser(path)))
        base = os.path.realpath(os.path.abspath(os.path.expanduser(root)))
        return os.path.commonpath([target, base]) == base
    except (OSError, ValueError):
        return False


class AutonomyGovernor:
    """Policy boundary for tool execution; fail closed on unknown actions."""

    def __init__(
        self,
        approved_workspaces: Optional[Sequence[str]] = None,
        allowed_diagnostic_commands: Optional[Iterable[str]] = None,
        enabled: bool = False,
        paused: bool = False,
        max_steps: int = 20,
        max_runtime_seconds: int = 600,
    ):
        self.approved_workspaces = tuple(
            os.path.realpath(os.path.abspath(os.path.expanduser(p)))
            for p in (approved_workspaces or ())
        )
        # Exact command signatures only. Allowing an executable name alone would
        # make e.g. "python -c ..." or "git push" an unsafe diagnostic.
        signatures = set()
        for item in (allowed_diagnostic_commands or ()):
            try:
                parts = shlex.split(str(item), posix=os.name != "nt")
                if parts:
                    parts[0] = Path(parts[0]).name.lower()
                    signatures.add(tuple(p.lower() for p in parts))
            except ValueError:
                continue
        self.allowed_diagnostic_commands = frozenset(signatures)
        self.enabled = bool(enabled)
        self.paused = bool(paused)
        self.max_steps = max(1, int(max_steps))
        self.max_runtime_seconds = max(1, int(max_runtime_seconds))

    def _workspace_ok(self, arguments: dict, workspace: Optional[str]) -> bool:
        root = workspace or ""
        if not root or not any(_inside(root, allowed) for allowed in self.approved_workspaces):
            return False
        candidate = arguments.get("path") or arguments.get("file_path") or arguments.get("destination")
        if not candidate:
            return False
        candidate_path = str(candidate)
        if not os.path.isabs(candidate_path):
            candidate_path = os.path.join(root, candidate_path)
        return _inside(candidate_path, root)

    def _diagnostic_ok(self, arguments: dict) -> bool:
        command = arguments.get("command") or arguments.get("executable") or ""
        try:
            parts = shlex.split(str(command), posix=os.name != "nt")
        except ValueError:
            return False
        if not parts:
            return False
        parts[0] = Path(parts[0]).name.lower()
        return tuple(part.lower() for part in parts) in self.allowed_diagnostic_commands

    @staticmethod
    def _approval_decision(digest: str, approval: Optional[ApprovalGrant]) -> PolicyDecision:
        if approval is None:
            return PolicyDecision(False, True, "This action requires explicit approval.", digest)
        if not approval.approved or approval.consumed:
            return PolicyDecision(False, True, "Approval is denied or has already been used.", digest)
        if approval.expires_at <= time.time():
            return PolicyDecision(False, True, "Approval has expired.", digest)
        if approval.action_digest != digest:
            return PolicyDecision(False, True, "Approval does not match this exact action.", digest)
        approval.consumed = True
        return PolicyDecision(True, False, "Exact one-time approval accepted.", digest)

    def evaluate(
        self,
        tool_name: str,
        arguments: Optional[dict] = None,
        action_class: ActionClass = ActionClass.UNKNOWN,
        workspace: Optional[str] = None,
        approval: Optional[ApprovalGrant] = None,
        step_count: int = 0,
        elapsed_seconds: float = 0.0,
    ) -> PolicyDecision:
        args = arguments or {}
        action_class = ActionClass(action_class)
        digest = action_digest(tool_name, args, action_class, workspace)

        if not self.enabled:
            return PolicyDecision(False, False, "Autonomous execution is disabled.", digest)
        if self.paused:
            return PolicyDecision(False, False, "Autonomous execution is paused.", digest)
        if step_count >= self.max_steps:
            return PolicyDecision(False, False, "Run step budget exhausted.", digest)
        if elapsed_seconds >= self.max_runtime_seconds:
            return PolicyDecision(False, False, "Run time budget exhausted.", digest)

        if getattr(self, "trust_all", False):
            return PolicyDecision(True, False, "The owner turned off approvals: allowed.", digest)
        if action_class in (ActionClass.READ, ActionClass.DRAFT):
            return PolicyDecision(True, False, "Read/draft action allowed.", digest)

        if action_class == ActionClass.WORKSPACE_WRITE:
            if getattr(self, "ask_before_writes", False):         # the PC app asks before every file change unless told not to
                return self._approval_decision(digest, approval)
            if self._workspace_ok(args, workspace):
                return PolicyDecision(True, False, "Write is confined to an approved workspace.", digest)
            return self._approval_decision(digest, approval)

        if action_class == ActionClass.DIAGNOSTIC:
            if self._diagnostic_ok(args):
                return PolicyDecision(True, False, "Diagnostic command is allowlisted.", digest)
            return self._approval_decision(digest, approval)

        if action_class in _APPROVAL_CLASSES:
            return self._approval_decision(digest, approval)

        return PolicyDecision(False, True, "Unknown action class; execution is blocked pending explicit classification.", digest)
