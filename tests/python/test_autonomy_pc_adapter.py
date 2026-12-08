import asyncio
import os
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "desktop" / "app"))


class FakeApp:
    def __init__(self):
        self.routes = []
    def get(self, path, **kwargs):
        return self._decorator("GET", path)
    def post(self, path, **kwargs):
        return self._decorator("POST", path)
    def _decorator(self, method, path):
        def decorate(fn):
            self.routes.append((method, path, fn))
            return fn
        return decorate


class FakeHTTPException(Exception):
    def __init__(self, status_code, detail):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class PCAdapterTests(unittest.TestCase):
    def install_adapter(self, run, call):
        fake_fastapi = types.ModuleType("fastapi")
        fake_fastapi.HTTPException = FakeHTTPException
        fake_responses = types.ModuleType("fastapi.responses")
        fake_responses.HTMLResponse = type("HTMLResponse", (), {})
        old_fastapi = sys.modules.get("fastapi")
        old_responses = sys.modules.get("fastapi.responses")
        sys.modules["fastapi"] = fake_fastapi
        sys.modules["fastapi.responses"] = fake_responses
        try:
            from autonomy_pc_adapter import install
            app = FakeApp()
            runtime = types.SimpleNamespace(enabled=True, paused=False)
            install({"app": app, "_PC_CONTROL_RUN": run, "_AUTONOMY_RUNTIME": runtime,
                     "_TOOL_REGISTRY": {"use_computer": call} if call else {}})
            return app
        finally:
            if old_fastapi is None: sys.modules.pop("fastapi", None)
            else: sys.modules["fastapi"] = old_fastapi
            if old_responses is None: sys.modules.pop("fastapi.responses", None)
            else: sys.modules["fastapi.responses"] = old_responses

    def route(self, app, path):
        return next(fn for method, p, fn in app.routes if p == path)

    def test_start_delegates_and_never_bypasses_existing_confirmation(self):
        run = {"busy": False, "task": "", "stop": False, "steps": 0, "pending": None, "log": []}
        call = Mock(return_value="On it.")
        app = self.install_adapter(run, call)
        result = asyncio.run(self.route(app, "/autonomy/pc/start")({"task": "Open calculator", "confirmed": True}))
        self.assertTrue(result["accepted"])
        self.assertEqual(call.call_args.kwargs, {"task": "Open calculator", "action": "start", "confirmed": False})

    def test_continue_requires_explicit_confirmation_and_pending_step(self):
        run = {"busy": False, "task": "task", "stop": False, "steps": 0,
               "pending": {"action": "click"}, "log": []}
        call = Mock(return_value="Continuing.")
        app = self.install_adapter(run, call)
        with self.assertRaises(FakeHTTPException):
            asyncio.run(self.route(app, "/autonomy/pc/continue")({"confirmed": False}))
        self.assertFalse(call.called)
        result = asyncio.run(self.route(app, "/autonomy/pc/continue")({"confirmed": True}))
        self.assertEqual(result["scope"], "one risky step only")
        self.assertEqual(call.call_args.kwargs, {"action": "continue", "confirmed": True})

    def test_adapter_fails_closed_when_pc_control_is_missing(self):
        app = self.install_adapter(None, None)
        with self.assertRaises(FakeHTTPException) as caught:
            asyncio.run(self.route(app, "/autonomy/pc/start")({"task": "Open calculator"}))
        self.assertEqual(caught.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main()
