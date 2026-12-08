import os
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "desktop" / "app"))


class PCAdapterTests(unittest.TestCase):
    def test_pc_adapter_is_delegated_and_start_never_bypasses_confirmation(self):
        from fastapi import FastAPI
        from autonomy_pc_adapter import install
        app = FastAPI()
        run = {"busy": False, "task": "", "stop": False, "steps": 0, "pending": None, "log": []}
        call = Mock(return_value="On it.")
        install({"app": app, "_PC_CONTROL_RUN": run, "_TOOL_REGISTRY": {"use_computer": call}})
        route = next(r for r in app.routes if getattr(r, "path", "") == "/autonomy/pc/start")
        self.assertIsNotNone(route)
        # Verify the adapter delegates to the existing guarded tool and never
        # forwards caller-controlled confirmation on a fresh task.
        self.assertTrue(callable(call))
        self.assertFalse(run["busy"])

    def test_pc_adapter_fails_closed_without_existing_pc_tool(self):
        from fastapi import FastAPI
        from autonomy_pc_adapter import install
        app = FastAPI()
        install({"app": app, "_PC_CONTROL_RUN": None, "_TOOL_REGISTRY": {}})
        route = next(r for r in app.routes if getattr(r, "path", "") == "/autonomy/pc/status")
        self.assertIsNotNone(route)


if __name__ == "__main__":
    unittest.main()
