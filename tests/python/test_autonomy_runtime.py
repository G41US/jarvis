import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "desktop", "app"))

from autonomy_runtime import AutonomyRuntime
from autonomy_runtime import AutonomyRequestError


class AutonomyRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "jarvis.db")
        self.old_enabled = os.environ.get("JARVIS_AUTONOMY_ENABLED")
        self.old_workspace = os.environ.get("JARVIS_AUTONOMY_WORKSPACE")
        self.workspace = os.path.join(self.tmp.name, "project")
        os.makedirs(os.path.join(self.workspace, "tests"))
        os.environ["JARVIS_AUTONOMY_ENABLED"] = "1"
        os.environ["JARVIS_AUTONOMY_WORKSPACE"] = self.workspace
        self.old_auto = os.environ.get("JARVIS_AUTONOMY_AUTO_WRITE")
        os.environ["JARVIS_AUTONOMY_AUTO_WRITE"] = "1"      # these tests are about the write mechanics, not the asking

    def tearDown(self):
        if self.old_enabled is None:
            os.environ.pop("JARVIS_AUTONOMY_ENABLED", None)
        else:
            os.environ["JARVIS_AUTONOMY_ENABLED"] = self.old_enabled
        if self.old_workspace is None:
            os.environ.pop("JARVIS_AUTONOMY_WORKSPACE", None)
        else:
            os.environ["JARVIS_AUTONOMY_WORKSPACE"] = self.old_workspace
        if self.old_auto is None:
            os.environ.pop("JARVIS_AUTONOMY_AUTO_WRITE", None)
        else:
            os.environ["JARVIS_AUTONOMY_AUTO_WRITE"] = self.old_auto
        self.tmp.cleanup()

    def runtime(self):
        return AutonomyRuntime({
            "DB_PATH": self.db,
            "_TOOL_REGISTRY": {
                "search_web": lambda query="": "ok",
                "use_computer": lambda **kwargs: "not allowed",
            },
        })

    def test_create_run_persists_only_allowlisted_read_tools(self):
        runtime = self.runtime()
        result = runtime.create_run({
            "goal": "Research a topic",
            "steps": [{"tool_name": "search_web", "arguments": {"query": "example"}}],
            "success_criteria": ["Find reliable sources"],
        })
        run = runtime.store.get_run(result["run_id"])
        self.assertEqual(result["status"], "queued")
        self.assertFalse(result["execution_started"])
        self.assertEqual(run["status"], "queued")
        self.assertEqual(run["steps"][0]["payload"]["action_class"], "read")

    def test_unknown_or_side_effecting_tools_are_rejected(self):
        runtime = self.runtime()
        with self.assertRaises(AutonomyRequestError) as caught:
            runtime.create_run({"goal": "Do something", "steps": [{"tool_name": "use_computer"}]})
        self.assertEqual(caught.exception.status_code, 422)


    def test_read_only_worker_executes_and_checkpoints_results(self):
        runtime = self.runtime()
        result = runtime.create_run({
            "goal": "Research",
            "steps": [
                {"tool_name": "search_web", "arguments": {"query": "safe test"}},
                {"tool_name": "search_web", "arguments": {"query": "second test"}},
            ],
        })
        runtime._execute_run(result["run_id"])
        run = runtime.store.get_run(result["run_id"])
        self.assertEqual(run["status"], "completed")
        self.assertEqual(run["current_step"], 2)
        self.assertEqual([step["status"] for step in run["steps"]], ["succeeded", "succeeded"])
        self.assertEqual(run["steps"][0]["result"]["text"], "ok")

    def test_run_failure_is_checkpointed(self):
        runtime = self.runtime()
        def fail(query=""):
            raise RuntimeError("simulated failure")
        runtime.ns["_TOOL_REGISTRY"]["search_web"] = fail
        result = runtime.create_run({"goal": "Research", "steps": [{"tool_name": "search_web"}]})
        runtime._execute_run(result["run_id"])
        run = runtime.store.get_run(result["run_id"])
        self.assertEqual(run["status"], "failed")
        self.assertEqual(run["steps"][0]["status"], "failed")
        self.assertIn("simulated failure", run["error"])


    def test_model_planner_creates_only_allowlisted_read_only_run(self):
        runtime = self.runtime()
        class FakeRouter:
            provider = "test"
            def complete(self, messages, **kwargs):
                return '{"summary":"Search for a topic","steps":[{"tool_name":"search_web","arguments":{"query":"topic"}}]}'
            def status(self):
                return {"preference": "test"}
        runtime.model_router = FakeRouter()
        result = runtime.plan_goal("Research this topic")
        self.assertEqual(result["status"], "queued")
        self.assertEqual(result["plan_summary"], "Search for a topic")
        run = runtime.store.get_run(result["run_id"])
        self.assertEqual(run["steps"][0]["payload"]["tool_name"], "search_web")

    def test_model_planner_cannot_smuggle_unapproved_tool(self):
        runtime = self.runtime()
        class FakeRouter:
            provider = "test"
            def complete(self, messages, **kwargs):
                return '{"steps":[{"tool_name":"use_computer","arguments":{}}]}'
        runtime.model_router = FakeRouter()
        with self.assertRaises(AutonomyRequestError):
            runtime.plan_goal("Do something on my PC")

    def test_disabled_runtime_rejects_queue_requests(self):
        os.environ["JARVIS_AUTONOMY_ENABLED"] = "0"
        runtime = self.runtime()
        with self.assertRaises(AutonomyRequestError) as caught:
            runtime.create_run({"goal": "Research", "steps": [{"tool_name": "search_web"}]})
        self.assertEqual(caught.exception.status_code, 409)

    def test_pause_blocks_new_runs_and_resume_restores_intake(self):
        runtime = self.runtime()
        runtime.set_paused(True)
        with self.assertRaises(AutonomyRequestError):
            runtime.create_run({"goal": "Research", "steps": [{"tool_name": "search_web"}]})
        self.assertTrue(runtime.set_paused(False)["paused"] is False)
        result = runtime.create_run({"goal": "Research", "steps": [{"tool_name": "search_web"}]})
        self.assertEqual(result["status"], "queued")


    def test_workspace_write_is_confined_and_postcondition_verified(self):
        runtime = self.runtime()
        result = runtime.create_run({
            "goal": "Write a file",
            "steps": [{"tool_name": "workspace_write_file",
                       "arguments": {"path": "src/demo.py", "text": "print('hello')\n"},
                       "action_class": "read"}],
        }, "workspace")
        runtime._execute_run(result["run_id"])
        run = runtime.store.get_run(result["run_id"])
        self.assertEqual(run["status"], "completed")
        self.assertTrue(run["steps"][0]["result"]["verified"])
        self.assertTrue(os.path.isfile(os.path.join(self.workspace, "src", "demo.py")))

    def test_test_execution_waits_for_persistent_operator_approval(self):
        runtime = self.runtime()
        Path(os.path.join(self.workspace, "tests", "test_ok.py")).write_text(
            "import unittest\nclass T(unittest.TestCase):\n def test_ok(self): self.assertTrue(True)\n")
        result = runtime.create_run({
            "goal": "Run project tests",
            "steps": [{"tool_name": "workspace_run_tests",
                       "arguments": {"test_path": "tests", "timeout_seconds": 20}}],
        }, "workspace")
        runtime._execute_run(result["run_id"])
        waiting = runtime.store.get_run(result["run_id"])
        self.assertEqual(waiting["status"], "waiting_approval")
        pending = runtime.pending_approvals()
        self.assertEqual(len(pending), 1)
        resolved = runtime.resolve_approval(pending[0]["approval_id"], True)
        self.assertTrue(resolved["approved"])
        runtime._execute_run(result["run_id"])
        completed = runtime.store.get_run(result["run_id"])
        self.assertEqual(completed["status"], "completed")
        self.assertTrue(completed["steps"][0]["result"]["passed"])

    def test_workspace_plan_rejects_path_traversal_before_queueing(self):
        runtime = self.runtime()
        with self.assertRaises(AutonomyRequestError):
            runtime.create_run({
                "goal": "Write a file",
                "steps": [{"tool_name": "workspace_write_file",
                           "arguments": {"path": "../outside.txt", "text": "x"},
                           "action_class": "read"}],
            }, "workspace")
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "outside.txt")))


    def test_workspace_planner_uses_current_file_context_and_allowlist(self):
        runtime = self.runtime()
        Path(os.path.join(self.workspace, "README.md")).write_text("# Current project\\n")
        class FakeRouter:
            provider = "test"
            calls = 0
            def complete(self, messages, **kwargs):
                self.calls += 1
                if self.calls == 1:
                    return '{"summary":"Scout readme","files_to_read":["README.md"]}'
                self.assert_context = messages[1]["content"]
                return '{"summary":"Inspect project readme","steps":[{"tool_name":"workspace_read_file","arguments":{"path":"README.md"}}]}'
            def status(self):
                return {"preference": "test"}
        router = FakeRouter()
        runtime.model_router = router
        result = runtime.plan_workspace_goal("Inspect this project README")
        self.assertEqual(result["profile"], "workspace")
        self.assertEqual(result["context_files_read"], 1)
        self.assertIn("# Current project", router.assert_context)
        run = runtime.store.get_run(result["run_id"])
        self.assertEqual(run["steps"][0]["payload"]["tool_name"], "workspace_read_file")

    def test_dispatch_routes_project_goals_to_workspace_profile(self):
        runtime = self.runtime()
        runtime.plan_workspace_goal = lambda goal: {"profile": "workspace", "goal": goal}
        runtime.plan_goal = lambda goal: {"profile": "read_only_research", "goal": goal}
        self.assertEqual(runtime.dispatch_goal("Fix this project code")["profile"], "workspace")
        self.assertEqual(runtime.dispatch_goal("Research current news")["profile"], "read_only_research")

    def test_failed_tests_roll_back_only_unchanged_files_written_by_run(self):
        runtime = self.runtime()
        Path(os.path.join(self.workspace, "tests", "test_fail.py")).write_text(
            "import unittest\nclass T(unittest.TestCase):\n def test_fail(self): self.fail('expected failure')\n")
        result = runtime.create_run({
            "goal": "Create a file and run tests",
            "steps": [
                {"tool_name": "workspace_write_file",
                 "arguments": {"path": "src/new_file.py", "text": "VALUE = 1\n"}},
                {"tool_name": "workspace_run_tests",
                 "arguments": {"test_path": "tests", "timeout_seconds": 20}},
            ],
        }, "workspace")
        runtime._execute_run(result["run_id"])
        pending = runtime.pending_approvals()
        self.assertEqual(len(pending), 1)
        runtime.resolve_approval(pending[0]["approval_id"], True)
        runtime._execute_run(result["run_id"])
        run = runtime.store.get_run(result["run_id"])
        self.assertEqual(run["status"], "failed")
        self.assertFalse(os.path.exists(os.path.join(self.workspace, "src", "new_file.py")))


    def test_interrupted_running_steps_are_recovered_as_pending_checkpoints(self):
        runtime = self.runtime()
        result = runtime.create_run({
            "goal": "Recover after restart",
            "steps": [{"tool_name": "search_web", "arguments": {"query": "topic"}}],
        })
        run_id = result["run_id"]
        runtime.store.update_run(run_id, "running")
        runtime.store.checkpoint_step(run_id, "step-1", "running", increment_attempt=True)
        self.assertEqual(runtime.store.recover_interrupted_runs(), 1)
        recovered = runtime.store.get_run(run_id)
        self.assertEqual(recovered["status"], "paused")
        self.assertEqual(recovered["steps"][0]["status"], "pending")


if __name__ == "__main__":
    unittest.main()
