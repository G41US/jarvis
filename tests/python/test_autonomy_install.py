import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "desktop", "app"))
try:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
except ImportError:
    FastAPI = None


@unittest.skipIf(FastAPI is None, "fastapi not installed")
class InstallTest(unittest.TestCase):
    def test_installs_on_current_fastapi(self):
        # the PC build loads it this way; a removed FastAPI hook once made it fail to load there
        import autonomy_runtime
        d = tempfile.mkdtemp()
        ns = {"app": FastAPI(), "DB_PATH": os.path.join(d, "jarvis.db"), "CONFIG": {}}
        autonomy_runtime.install(ns)
        r = TestClient(ns["app"]).get("/autonomy/status")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()["enabled"])

    def test_config_json_turns_it_on(self):
        import autonomy_runtime
        d = tempfile.mkdtemp()
        ns = {"app": FastAPI(), "DB_PATH": os.path.join(d, "jarvis.db"),
              "CONFIG": {"autonomy_enabled": True, "autonomy_workspace": d}}
        autonomy_runtime.install(ns)
        st = TestClient(ns["app"]).get("/autonomy/status").json()
        self.assertTrue(st["enabled"])
        self.assertTrue(st["workspace_configured"])


if __name__ == "__main__":
    unittest.main()
