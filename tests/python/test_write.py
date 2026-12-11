"""write_into_app (pc_control.py) saves what it wrote under Documents/Jarvis with a fitting name, never overwriting."""
import os, re, tempfile, unittest

SRC = open(os.path.join(os.path.dirname(__file__), "..", "..", "desktop", "app", "pc_control.py"), encoding="utf-8").read()


class WriteTests(unittest.TestCase):
    def test_saved_with_a_name_and_extension_that_fit(self):
        ns = {"os": os, "re": re}
        exec(SRC[SRC.index("def _save_writing"):SRC.index("def _snapshot(elements)")], ns)
        old = os.environ.get("HOME"); os.environ["HOME"] = tempfile.mkdtemp()
        try:
            said = "I wanted to open Visual Studio Code and then write a code there for 3D website about education"
            a, b = ns["_save_writing"]("<!DOCTYPE html><html></html>", said), ns["_save_writing"]("<!doctype html>", said)
            self.assertEqual((os.path.basename(a), os.path.basename(b)), ("3d-website-about-education.html", "3d-website-about-education-2.html"))
            self.assertTrue(ns["_save_writing"]("import os\n", "write a python script").endswith("python-script.py"))
            with open(a, encoding="utf-8") as f: self.assertEqual(f.read(), "<!DOCTYPE html><html></html>")
        finally:
            if old is None: os.environ.pop("HOME")
            else: os.environ["HOME"] = old

    def test_dead_cdn_links_are_found(self):
        import sys, types
        ns = {"os": os, "re": re}
        exec(SRC[SRC.index("def _dead_links"):SRC.index("def _save_writing")], ns)
        fake = types.ModuleType("requests")
        fake.get = lambda u, **kw: types.SimpleNamespace(status_code=404 if "r152" in u or "examples/js/" in u or "planets" in u else 200)
        real = sys.modules.get("requests"); sys.modules["requests"] = fake
        try:
            page = ('<!DOCTYPE html><html><script src="https://cdnjs.cloudflare.com/ajax/libs/three.js/r152/three.min.js"></script>'
                    '<script src="https://cdn.jsdelivr.net/npm/three@0.152.0/examples/js/controls/OrbitControls.js"></script>'
                    '<script type="importmap">{"imports":{"three":"https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js"}}</script>')
            self.assertEqual(len(ns["_dead_links"](page)), 2)
            self.assertEqual(ns["_dead_links"](page + "load('https://threejs.org/examples/textures/planets/sun.jpg')")[-1],
                             "https://threejs.org/examples/textures/planets/sun.jpg")
            self.assertEqual(ns["_dead_links"]("a poem about rain"), [])
        finally:
            if real: sys.modules["requests"] = real
            else: sys.modules.pop("requests")

    def test_the_file_is_taken_out_of_a_chatty_reply(self):
        ns = {"os": os, "re": re}
        exec(SRC[SRC.index("def _just_the_file"):SRC.index("def _claude_cli")], ns)
        page = "<!DOCTYPE html>\n<html><body>hi</body></html>"
        for reply in ["Here's your site:\n```html\n" + page + "\n```\nEnjoy!", "Sure! " + page + " Hope you like it.", page]:
            self.assertEqual(ns["_just_the_file"](reply), page)

    def test_use_claude_goes_straight_to_claude(self):
        ns = {"re": re}
        exec(SRC[SRC.index("ASK_CLAUDE = re.compile"):SRC.index("def _just_the_file")], ns)
        m = lambda t: (ns["ASK_CLAUDE"].match(t) or [None, None])[1]
        self.assertEqual(m("Jarvis, use Claude to organise my Downloads folder"), "organise my Downloads folder")
        self.assertEqual(m("ask Claude why my PC is so slow"), "why my PC is so slow")
        self.assertEqual(m("have Claude plan my week"), "plan my week")
        self.assertIsNone(m("what is Claude?"))
        self.assertIsNone(m("I use Claude a lot"))
        exec(SRC[SRC.index("ANSWER = re.compile"):SRC.index("def _just_the_file")], ns)
        for t in ["Yes, please.", "yeah go ahead", "No, keep them", "just the FBX ones", "Jarvis, do it"]: self.assertTrue(ns["ANSWER"].match(t), t)
        for t in ["What's the weather?", "Open Spotify"]: self.assertFalse(ns["ANSWER"].match(t), t)

    def test_when_the_plan_limit_lifts(self):
        ns = {"re": re}
        exec(SRC[SRC.index('LAST_LIMIT = [""]'):SRC.index("def _claude_cli")], ns)
        self.assertEqual(ns["_until"]("You've hit your 5-hour limit \u00b7 resets 12:20pm (Africa/Lagos)\n"), " until 12:20pm")
        self.assertEqual(ns["_until"](""), "")
        exec(SRC[SRC.index("def _seconds_until"):SRC.index("def _claude_cli")], ns)
        self.assertTrue(0 < ns["_seconds_until"]("resets 12:20pm (Africa/Lagos)") <= 86400)
        self.assertIsNone(ns["_seconds_until"]("resets Dec 14"))

    def test_scroll_libraries_load_as_scripts(self):
        ns = {"re": re}
        exec(SRC[SRC.index("_GLOBAL_LIBS = "):SRC.index("def _seconds_until")], ns)
        page = "<html><head></head><script type=module>\nimport Lenis from 'https://cdn.jsdelivr.net/npm/lenis@1.1.13/dist/lenis.min.js';\nnew Lenis();</script></html>"
        out = ns["_fix_globals"](page)
        self.assertNotIn("import Lenis", out); self.assertIn('lenis.min.js"></script>\n</head>', out)
        self.assertEqual(ns["_fix_globals"]("<html>fine</html>"), "<html>fine</html>")


if __name__ == "__main__":
    unittest.main()
