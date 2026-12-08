import json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "desktop", "app"))
from autonomy_runtime import AutonomyRuntime


class FakeRouter:
    """Plans with made-up argument names and a placeholder URL (what the real model did on the PC), then writes the answer."""
    def __init__(self): self.calls = []
    def complete(self, messages, task="", temperature=0.0, max_tokens=0):
        self.calls.append((task, messages))
        if task == "planner":
            return json.dumps({"summary": "plan", "steps": [
                {"tool_name": "search_web", "arguments": {"query": "ev sales kentucky", "top_n": 3}},
                {"tool_name": "fetch_page", "arguments": {"url": "<URL of the best article>"}}]})
        return "EV sales in Kentucky rose."


class ResearchRunTests(unittest.TestCase):
    def test_bad_args_dropped_placeholders_skipped_and_answer_written(self):
        d = tempfile.mkdtemp()
        said, seen = [], {}
        def search(query): seen["query"] = query; return "Kentucky EV registrations up 30%."
        ns = {"DB_PATH": os.path.join(d, "j.db"), "CONFIG": {"autonomy_enabled": True},
              "_TOOL_REGISTRY": {"search_web": search},
              "_TOOL_SCHEMAS": [{"function": {"name": "search_web", "parameters": {"properties": {"query": {}}}}}],
              "_broadcast_ws": said.append}
        rt = AutonomyRuntime(ns); rt.model_router = FakeRouter()
        queued = rt.plan_goal("EV sales in Kentucky")
        self.assertIn("search_web(query)", rt.model_router.calls[0][1][0]["content"])
        run = rt.store.get_run(queued["run_id"])
        self.assertEqual([s["payload"]["tool_name"] for s in run["steps"]], ["search_web"])      # placeholder fetch dropped
        rt._execute_run(queued["run_id"])
        run = rt.store.get_run(queued["run_id"])
        self.assertEqual(run["status"], "completed")
        self.assertEqual(seen["query"], "ev sales kentucky")                                     # top_n dropped, not an error
        self.assertEqual(rt.store.last_audit(queued["run_id"], "run_summary")["summary"], "EV sales in Kentucky rose.")
        self.assertTrue(said and said[0].startswith("proactive:Background job done."))

    def test_failed_lookup_is_not_verified(self):
        d = tempfile.mkdtemp()
        rt = AutonomyRuntime({"DB_PATH": os.path.join(d, "j.db"), "_TOOL_REGISTRY": {"search_web": lambda query: "Couldn't execute search_web."}})
        self.assertFalse(rt._execute_tool("search_web", {"query": "x"})["verified"])


if __name__ == "__main__":
    unittest.main()
