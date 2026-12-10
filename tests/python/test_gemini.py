"""Gemini stand-in (server.py): its answers come back shaped like Groq's, streamed or not, and a 429 rests it for a minute."""
import json, os, sys, time, types, unittest

SRC = open(os.path.join(os.path.dirname(__file__), "..", "..", "desktop", "app", "server.py"), encoding="utf-8").read()
BLOCK = SRC[SRC.index('GEMINI_KEY = os.environ.get("GEMINI_API_KEY"'):SRC.index("def _groq_create(**kw):")]


class FakeResp:
    def __init__(self, code, body): self.status_code, self._b, self.text = code, body, json.dumps(body)
    def json(self): return self._b


REAL = sys.modules.get("requests")


def load(resp):
    sent = []
    fake = types.ModuleType("requests"); fake.post = lambda url, **kw: sent.append((url, kw)) or resp
    sys.modules["requests"] = fake
    ns = {"os": os, "time": time}
    os.environ["GEMINI_API_KEY"] = "test-key"
    exec(BLOCK, ns)
    return ns, sent


class GeminiTests(unittest.TestCase):
    def tearDown(self):
        if REAL: sys.modules["requests"] = REAL
        else: sys.modules.pop("requests", None)
        os.environ.pop("GEMINI_API_KEY", None)

    def test_tool_calls_look_like_groq(self):
        ns, sent = load(FakeResp(200, {"choices": [{"message": {"content": None, "tool_calls": [
            {"id": "a1", "type": "function", "function": {"name": "open_app", "arguments": "{\"name\": \"notepad\"}"}}]}}]}))
        r = ns["_gemini_create"](model="openai/gpt-oss-120b", messages=[{"role": "user", "content": "open notepad"}], tools=[], parallel_tool_calls=True)
        c = r.choices[0].message.tool_calls[0]
        self.assertEqual((c.id, c.function.name, json.loads(c.function.arguments)), ("a1", "open_app", {"name": "notepad"}))
        self.assertNotIn("parallel_tool_calls", sent[0][1]["json"])                    # Groq-only options aren't passed on
        chunk = next(ns["_gemini_create"](messages=[], stream=True))
        self.assertEqual(chunk.choices[0].delta.content, "")

    def test_rate_limit_rests_it(self):
        ns, _ = load(FakeResp(429, {"error": "slow down"}))
        with self.assertRaises(RuntimeError): ns["_gemini_create"](messages=[])
        self.assertFalse(ns["_gemini_ok"]())

    def test_slow_main_model_hands_over_to_lite_and_stays_there(self):
        ns, _ = load(None)
        tried = []
        class Slow(Exception): pass
        def post(url, json=None, **kw):
            tried.append(json["model"])
            if json["model"] == "gemini-flash-latest": raise Slow()
            return FakeResp(200, {"choices": [{"message": {"content": "OK"}}]})
        sys.modules["requests"].post, sys.modules["requests"].RequestException = post, Slow
        self.assertEqual(ns["_gemini_create"](messages=[]).choices[0].message.content, "OK")
        ns["_gemini_create"](messages=[])
        self.assertEqual(tried, ["gemini-flash-latest", "gemini-flash-lite-latest", "gemini-flash-lite-latest"])


if __name__ == "__main__":
    unittest.main()
