"""The instant answers in server.py (no model call), run on their own with the tools stubbed out."""
import json, os, re, time, unittest

SRC = open(os.path.join(os.path.dirname(__file__), "..", "..", "desktop", "app", "server.py"), encoding="utf-8").read()
BLOCK = SRC[SRC.index("# ---- the everyday commands answered on the spot"):SRC.index("_CHAT_HOOKS.append(_quick_reply)")]
ALIASES = SRC[SRC.index("_APP_ALIASES = "):].split("\n", 1)[0]


def load():
    ran = []
    ns = {"re": re, "time": time, "json": json, "_exec_tool": lambda n, a: ran.append((n, json.loads(a))) or "ok"}
    exec(ALIASES, ns); exec(BLOCK, ns)
    return ns["_quick_reply"], ran


class QuickTests(unittest.TestCase):
    def test_commands_run_the_right_tool(self):
        q, ran = load()
        for said in ["Jarvis, open Notepad.", "turn the volume up", "set volume to 40", "mute", "next song", "pause",
                     "set a timer for 5 minutes", "a 10 second timer", "Hey Jarvis, set a timer for an hour please"]:
            self.assertEqual(q(said), "ok", said)
        self.assertEqual(ran, [("open_app", {"name": "notepad"}), ("set_volume", {"action": "up"}), ("set_volume", {"action": "set", "level": 40}),
                               ("set_volume", {"action": "mute"}), ("media_control", {"action": "next"}), ("media_control", {"action": "play_pause"}),
                               ("set_timer", {"seconds": 300, "label": "timer"}), ("set_timer", {"seconds": 10, "label": "timer"}),
                               ("set_timer", {"seconds": 3600, "label": "timer"})])

    def test_open_and_type_runs_both_without_the_screen(self):
        ran = []
        ns = {"re": re, "time": time, "json": json,
              "_exec_tool": lambda n, a: ran.append((n, json.loads(a))) or ("Opened Notepad." if n == "open_app" else "Done: typed it.")}
        exec(ALIASES, ns); exec(BLOCK, ns); q = ns["_quick_reply"]
        self.assertEqual(q("I want you to open notes part and type in philosophy."), "Opened Notepad and typed it.")
        self.assertEqual(q("Okay, type HTML into the notes pod"), "Typed it.")
        self.assertEqual(q("Open Notes Pad for me."), "Opened Notepad.")
        self.assertEqual(ran[:2], [("open_app", {"name": "notepad"}), ("type_text", {"text": "philosophy", "window": "Notepad"})])
        self.assertIsNone(q("type of music do you like"))
        self.assertIsNone(q("make it louder on spotify"))
        self.assertEqual(q("Please open notes pattern type philosophy."), "Opened Notepad and typed it.")   # "pad and" heard as "pattern"

    def test_writing_into_an_app_is_written_not_typed_word_for_word(self):
        import threading
        ran = []
        ns = {"re": re, "time": time, "json": json, "threading": threading, "_broadcast_ws": lambda m: None,
              "_exec_tool": lambda n, a: ran.append((n, json.loads(a))) or "Written."}
        exec(ALIASES, ns); exec(BLOCK, ns); q = ns["_quick_reply"]
        said = "I want you to open VS code and write a code there for a 3D website about education."
        self.assertEqual(q(said), "On it. I'll write that and put it in Visual Studio Code.")
        time.sleep(0.2)
        self.assertEqual(ran, [("write_into_app", {"app": "vs code", "request": said})])
        for said in ["I wanted to open Visual Studio Code and then write a code there for 3D website.",   # both heard on his PC
                     "Open VS Code and put a code for a 3D website for education there."]:
            self.assertEqual(q(said), "On it. I'll write that and put it in Visual Studio Code.", said)
        for said in ["Write me code for a 3D website about education", "build a website for my church", "make a snake game in python"]:
            self.assertEqual(q(said), "On it. I'll write that and put it in Visual Studio Code.", said)   # no app named: VS Code
        for said in ["how do I make a website", "what's the code for my wifi", "write me a poem about rain"]:
            self.assertNotEqual(q(said), "On it. I'll write that and put it in Visual Studio Code.", said)

    def test_time_and_date_need_no_tool(self):
        q, ran = load()
        self.assertRegex(q("What time is it?"), r"^It's \d{1,2}:\d\d [AP]M\.$")
        self.assertTrue(q("what's the date today").startswith("It's "))
        self.assertEqual(ran, [])

    def test_everything_else_goes_to_the_model(self):
        q, ran = load()
        for said in ["open the pod bay doors", "play some Drake", "what time is it in Tokyo", "how are you", "open my email and reply to Ada"]:
            self.assertIsNone(q(said), said)
        self.assertEqual(ran, [])


if __name__ == "__main__":
    unittest.main()
