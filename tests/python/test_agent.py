import json, os, sys, threading, time, unittest
from types import SimpleNamespace as NS
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "desktop", "app"))
import agent


class FakeApp:
    def __init__(self): self.routes = {}
    def get(self, path): return lambda f: self.routes.setdefault(("GET", path), f)
    def post(self, path): return lambda f: self.routes.setdefault(("POST", path), f)


def call(name, args, cid):
    return NS(id=cid, function=NS(name=name, arguments=json.dumps(args)))


def make_ns(script):
    """script: the model's replies in order, each a list of (tool, args) calls or a final string."""
    sent, ran, reg, schemas = [], [], {}, []
    replies = list(script)
    def groq(**kw):
        nxt = replies.pop(0)
        if isinstance(nxt, str): msg = NS(content=nxt, tool_calls=None)
        else: msg = NS(content="", tool_calls=[call(n, a, f"c{i}") for i, (n, a) in enumerate(nxt)])
        return NS(choices=[NS(message=msg)])
    def tool(name, desc="", props=None, req=None):
        def deco(fn): reg[name] = fn; schemas.append({"function": {"name": name}}); return fn
        return deco
    def exec_tool(name, raw):
        ran.append((name, json.loads(raw))); return f"result of {name}"
    ns = {"_broadcast_ws": sent.append, "_after_tool": lambda *a: None, "_pick_tools": lambda m, extra=(): [{"function": {"name": n}} for n in extra],
          "_exec_tool": exec_tool, "_groq_create": groq, "GROQ_MODEL": "m", "_QUIET": threading.local(), "_MIND": {"prompt": lambda: ""},
          "tool": tool, "app": FakeApp(), "_TOOL_CORE": ("get_time",)}
    agent.install(ns)
    return ns, sent, ran, reg


def wait_for(pred, secs=5):
    end = time.time() + secs
    while time.time() < end:
        if pred(): return True
        time.sleep(0.02)
    return False


class AgentTests(unittest.TestCase):
    def test_safe_steps_run_and_the_answer_is_said(self):
        ns, sent, ran, reg = make_ns([[("search_web", {"query": "x"})], "Found it."])
        reg["do_task"](goal="look something up")
        t = next(iter(ns["_AGENT"]["tasks"].values()))
        self.assertTrue(wait_for(lambda: t["status"] == "done"))
        self.assertEqual(ran, [("search_web", {"query": "x"})])
        self.assertIn("proactive:Found it.", sent)
        self.assertTrue(any(m.startswith("fx:") and '"kind": "done"' in m for m in sent))

    def test_a_change_waits_for_yes(self):
        ns, sent, ran, reg = make_ns([[("open_app", {"app": "Notepad"})], "Opened."])
        reg["do_task"](goal="open notepad")
        t = next(iter(ns["_AGENT"]["tasks"].values()))
        self.assertTrue(wait_for(lambda: t.get("pending")))
        self.assertEqual(ran, [])                                         # nothing done before the yes
        self.assertTrue(any("May I open app: Notepad" in m for m in sent))
        self.assertEqual(ns["_CHAT_HOOKS"][0]("yes please"), "Going ahead.")
        self.assertTrue(wait_for(lambda: t["status"] == "done"))
        self.assertEqual(ran, [("open_app", {"app": "Notepad"})])

    def test_no_means_no_and_never_tools_never_run(self):
        ns, sent, ran, reg = make_ns([[("open_app", {"app": "Paint"})], [("do_task", {"goal": "x"})], "Couldn't do it."])
        reg["do_task"](goal="open paint")
        t = next(iter(ns["_AGENT"]["tasks"].values()))
        self.assertTrue(wait_for(lambda: t.get("pending")))
        self.assertEqual(ns["_CHAT_HOOKS"][0]("no"), "Understood. I won't.")
        self.assertTrue(wait_for(lambda: t["status"] in ("done", "failed")))
        self.assertEqual(ran, [])

    def test_no_asking_when_he_turned_it_off(self):
        ns, sent, ran, reg = make_ns([[("open_app", {"app": "Notepad"})], "Opened."])
        ns["CONFIG"] = {"agent_ask_first": False}
        reg["do_task"](goal="open notepad")
        t = next(iter(ns["_AGENT"]["tasks"].values()))
        self.assertTrue(wait_for(lambda: t["status"] == "done"))
        self.assertEqual(ran, [("open_app", {"app": "Notepad"})])
        self.assertFalse(any("May I" in m for m in sent))

    def test_screen_work_is_handed_over_not_claimed_done(self):
        ns, sent, ran, reg = make_ns([[("use_computer", {"task": "type philosophy in Notepad"})], "I typed it."])
        ns["CONFIG"] = {"agent_ask_first": False}
        ns["_exec_tool"] = lambda n, a: ran.append(n) or "On it. I'm driving the screen now: say stop if you need it back."
        reg["do_task"](goal="open notepad and type philosophy")
        t = next(iter(ns["_AGENT"]["tasks"].values()))
        self.assertTrue(wait_for(lambda: t["status"] == "done"))
        self.assertEqual(ran, ["use_computer"])
        self.assertFalse(any("I typed it" in m for m in sent))        # the screen run reports for itself

    def test_cancel_stops_every_job(self):
        ns, sent, ran, reg = make_ns([])
        self.assertEqual(ns["_CHAT_HOOKS"][0]("Cancel all the running projects."), "Nothing's running right now.")
        self.assertIsNone(ns["_CHAT_HOOKS"][0]("stop the music"))

    def test_hook_ignores_ordinary_chat(self):
        ns, *_ = make_ns([])
        self.assertIsNone(ns["_CHAT_HOOKS"][0]("yes, what's the weather"))   # nothing waiting: chat as normal

    def test_failures_are_kept_and_flash(self):
        ns, sent, *_ = make_ns([])
        ns["_after_tool"]("search_web", {"query": "q"}, "Couldn't execute search_web.")
        self.assertEqual(ns["_FAILURES"][0]["tool"], "search_web")
        self.assertTrue(any('"kind": "error"' in m for m in sent))

    def test_do_task_is_always_offered(self):
        ns, *_ = make_ns([])
        self.assertIn("do_task", ns["_TOOL_CORE"])


if __name__ == "__main__":
    unittest.main()
