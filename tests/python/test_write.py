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


if __name__ == "__main__":
    unittest.main()
