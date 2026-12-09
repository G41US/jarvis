import sys
import unittest
from pathlib import Path
APP_DIR = Path(__file__).resolve().parents[2] / "desktop" / "app"
sys.path.insert(0, str(APP_DIR))
from autonomy_agents import MultiAgentPlanner, _task_roles

class FakeRouter:
    def __init__(self): self.calls = []
    def complete(self, messages, task, temperature, max_tokens):
        self.calls.append(task)
        return '{"summary":"proposal","steps":[{"task":"inspect","verification":"test"}],"risks":[],"assumptions":[],"needs_approval":[]}'

class MultiAgentTests(unittest.TestCase):
    def test_roles_selected_from_goal(self):
        roles = _task_roles("Audit the security of my web application repository")
        self.assertIn("security_analyst", roles)
        self.assertIn("engineer", roles)
    def test_planner_runs_reviewer_and_never_executes(self):
        router = FakeRouter()
        result = MultiAgentPlanner(router).plan("Review the security of my project code")
        self.assertEqual(result["mode"], "proposal_only")
        self.assertEqual(result["execution"], "not_started")
        self.assertIn("reviewer", router.calls)
        self.assertLessEqual(len(router.calls), 4)
    def test_empty_goal_rejected(self):
        with self.assertRaises(ValueError): MultiAgentPlanner(FakeRouter()).plan("  ")

if __name__ == "__main__": unittest.main()
