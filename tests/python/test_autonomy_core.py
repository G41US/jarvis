"""Unit tests for the first, dependency-free JARVIS autonomy slice."""
import os
import tempfile
import time
import unittest
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[2] / "desktop" / "app"
sys.path.insert(0, str(APP_DIR))

from autonomy_governor import AutonomyGovernor, action_digest
from autonomy_models import ActionClass, ApprovalGrant
from autonomy_store import AutonomyStore


class GovernorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.workspace = os.path.join(self.temp.name, "workspace")
        os.makedirs(self.workspace)
        self.gov = AutonomyGovernor(
            approved_workspaces=[self.workspace],
            allowed_diagnostic_commands=["python --version", "git status", "git diff --check"],
            enabled=True,
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_read_is_allowed(self):
        decision = self.gov.evaluate("search_web", {}, ActionClass.READ)
        self.assertTrue(decision.allowed)
        self.assertFalse(decision.requires_approval)

    def test_write_inside_workspace_is_allowed(self):
        target = os.path.join(self.workspace, "notes.txt")
        decision = self.gov.evaluate("write_file", {"path": target}, ActionClass.WORKSPACE_WRITE, self.workspace)
        self.assertTrue(decision.allowed)

    def test_write_outside_workspace_requires_approval(self):
        outside = os.path.join(self.temp.name, "outside.txt")
        decision = self.gov.evaluate("write_file", {"path": outside}, ActionClass.WORKSPACE_WRITE, self.workspace)
        self.assertFalse(decision.allowed)
        self.assertTrue(decision.requires_approval)

    def test_path_traversal_is_rejected(self):
        target = os.path.join(self.workspace, "..", "escape.txt")
        decision = self.gov.evaluate("write_file", {"path": target}, ActionClass.WORKSPACE_WRITE, self.workspace)
        self.assertFalse(decision.allowed)

    def test_unknown_action_fails_closed(self):
        decision = self.gov.evaluate("mystery", {}, ActionClass.UNKNOWN)
        self.assertFalse(decision.allowed)
        self.assertTrue(decision.requires_approval)

    def test_exact_approval_is_single_use(self):
        args = {"recipient": "test@example.invalid", "body": "hello"}
        digest = action_digest("send_message", args, ActionClass.EXTERNAL_SEND)
        grant = ApprovalGrant(digest, time.time() + 60)
        first = self.gov.evaluate("send_message", args, ActionClass.EXTERNAL_SEND, approval=grant)
        second = self.gov.evaluate("send_message", args, ActionClass.EXTERNAL_SEND, approval=grant)
        self.assertTrue(first.allowed)
        self.assertFalse(second.allowed)

    def test_changed_arguments_invalidate_approval(self):
        args = {"amount": 5}
        digest = action_digest("transfer", args, ActionClass.FINANCIAL)
        grant = ApprovalGrant(digest, time.time() + 60)
        changed = self.gov.evaluate("transfer", {"amount": 500}, ActionClass.FINANCIAL, approval=grant)
        self.assertFalse(changed.allowed)

    def test_expired_approval_is_rejected(self):
        digest = action_digest("delete", {"path": "x"}, ActionClass.DESTRUCTIVE)
        grant = ApprovalGrant(digest, time.time() - 1)
        self.assertFalse(self.gov.evaluate("delete", {"path": "x"}, ActionClass.DESTRUCTIVE, approval=grant).allowed)

    def test_pause_and_budget_are_enforced(self):
        paused = AutonomyGovernor(enabled=True, paused=True)
        self.assertFalse(paused.evaluate("search", {}, ActionClass.READ).allowed)
        exhausted = self.gov.evaluate("search", {}, ActionClass.READ, step_count=20)
        self.assertFalse(exhausted.allowed)

    def test_diagnostic_allowlist(self):
        ok = self.gov.evaluate("run_command", {"command": "python --version"}, ActionClass.DIAGNOSTIC)
        bad = self.gov.evaluate("run_command", {"command": "rm -rf /"}, ActionClass.DIAGNOSTIC)
        arbitrary_python = self.gov.evaluate("run_command", {"command": "python -c 'import os; os.remove(\"important\")'"}, ActionClass.DIAGNOSTIC)
        external_git = self.gov.evaluate("run_command", {"command": "git push"}, ActionClass.DIAGNOSTIC)
        self.assertTrue(ok.allowed)
        self.assertFalse(bad.allowed)
        self.assertFalse(arbitrary_python.allowed)
        self.assertFalse(external_git.allowed)


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp.name, "jarvis.db")
        self.store = AutonomyStore(self.db_path)

    def tearDown(self):
        self.temp.cleanup()

    def test_create_and_resume_run(self):
        plan = {"steps": [{"step_id": "s1", "tool_name": "search", "arguments": {}}]}
        run_id = self.store.create_run("Research a topic", plan)
        self.store.update_run(run_id, "running", current_step=0)
        self.store.checkpoint_step(run_id, "s1", "running", increment_attempt=True)
        self.store.checkpoint_step(run_id, "s1", "succeeded", {"verified": True})
        recovered = AutonomyStore(self.db_path).get_run(run_id)
        self.assertEqual(recovered["status"], "running")
        self.assertEqual(recovered["steps"][0]["status"], "succeeded")
        self.assertEqual(recovered["steps"][0]["attempts"], 1)

    def test_approval_is_digest_bound_and_one_time(self):
        run_id = self.store.create_run("Do a thing", {"steps": []})
        approval = self.store.create_approval(run_id, "abc", True, time.time() + 60)
        self.assertTrue(self.store.consume_approval(approval, "abc"))
        self.assertFalse(self.store.consume_approval(approval, "abc"))
        other = self.store.create_approval(run_id, "xyz", True, time.time() + 60)
        self.assertFalse(self.store.consume_approval(other, "different"))

    def test_expired_approval_cannot_be_consumed(self):
        run_id = self.store.create_run("Do a thing", {"steps": []})
        approval = self.store.create_approval(run_id, "abc", True, time.time() - 1)
        self.assertFalse(self.store.consume_approval(approval, "abc"))

    def test_audit_events_are_persisted(self):
        run_id = self.store.create_run("Audit me", {"steps": []})
        self.store.audit("policy_denied", {"reason": "test"}, run_id=run_id)
        self.assertGreaterEqual(len(self.store.list_runs()), 1)


if __name__ == "__main__":
    unittest.main()
