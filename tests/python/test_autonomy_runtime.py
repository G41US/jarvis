import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "desktop", "app"))

from autonomy_runtime import AutonomyRuntime
from autonomy_runtime import AutonomyRequestError


class AutonomyRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "jarvis.db")
        self.old_enabled = os.environ.get("JARVIS_AUTONOMY_ENABLED")
        os.environ["JARVIS_AUTONOMY_ENABLED"] = "1"

    def tearDown(self):
        if self.old_enabled is None:
            os.environ.pop("JARVIS_AUTONOMY_ENABLED", None)
        else:
            os.environ["JARVIS_AUTONOMY_ENABLED"] = self.old_enabled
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


if __name__ == "__main__":
    unittest.main()
