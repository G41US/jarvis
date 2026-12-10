"""How Jarvis's words are cut into spoken phrases (server.py _phrases): real pauses at full stops, questions and dashes."""
import os, re, unittest

SRC = open(os.path.join(os.path.dirname(__file__), "..", "..", "desktop", "app", "server.py"), encoding="utf-8").read()
ns = {"re": re}; exec(SRC[SRC.index("_ABBR = re.compile"):SRC.index("def synth_piper")], ns)


class PhraseTests(unittest.TestCase):
    def test_pauses_follow_the_punctuation(self):
        got = ns["_phrases"]("Sure. I've set it — two minutes, e.g. for tea. Ready?")
        self.assertEqual([p for p, _ in got], ["Sure.", "I've set it,", "two minutes, for example for tea.", "Ready?"])
        self.assertEqual([g for _, g in got], [0.32, 0.2, 0.32, 0.0])

    def test_nothing_lost_or_spoken_as_symbols(self):
        self.assertEqual(ns["_phrases"]("Done!"), [("Done!", 0.0)])
        self.assertEqual([p for p, _ in ns["_phrases"]("Here's the thing: it works; mostly.")], ["Here's the thing,", "it works,", "mostly."])


if __name__ == "__main__":
    unittest.main()
