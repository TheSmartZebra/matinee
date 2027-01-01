"""Subtitles for watching and as a file: no removed word, no line from a cut, and timed for what is seen."""
import tempfile
import unittest
from pathlib import Path

from matinee import captions, plan
from tests.test_edit import settings
from tests.test_stream import Film

CUES = [[1, 3, "Hello <i>there</i>."], [5, 7, "You damn fool."], [10, 12, "Gone with the cut."], [18, 20, "Oh damn it, run!"], [24, 26, "Not for children."], [30, 32, "The end."]]


class Captions(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.t = Path(d.name)
        m = self.m = Film(self.t, [(24, 26, "mute")])
        m.data["cues"] = CUES
        m.info["path"] = str(self.t / "a.mkv")
        m.must_be_here = lambda: None

    def edit(self, way):
        m, f = self.m, self.m.info["fps"][0] / self.m.info["fps"][1]
        words = [{"id": f"w{t}", "kind": "word", "what": "mild", "text": "damn", "line": "", "start": t, "end": t + .4, "a": int(t * f), "b": int((t + .4) * f), "sure": 1, "strength": 0} for t in (5.5, 18.5)]
        m.settings = settings(words={"mild": True}, word_way=way, mine=[{"id": "c", "way": "cut", "a": 9, "b": 13}, {"id": "m", "way": "mute", "a": 24, "b": 26}])
        m.plan = plan.make(m.folder, m.info, m.data, words, m.settings)

    def test_watching(self):
        for way in ("lift", "cut"):
            self.edit(way)
            a, b = captions.original(self.m), captions.edited(self.m)
            self.assertEqual([x[2] for x in b], ["Hello there.", "You fool.", *(["Oh it, run!"] if way == "lift" else []), "The end."], way)   # the whole shot with the second word is cut
            self.assertEqual([x[2] for x in a], [x[2] for x in b], way)
            self.assertAlmostEqual(a[-1][0], 30, delta=0.05)
            self.assertAlmostEqual(b[-1][0], 30 - self.m.plan["total"] + self.m.plan["keep"], delta=0.3)

    def test_file(self):
        self.edit("lift")
        r = captions.save(self.m)
        self.assertEqual(Path(r["file"]).name, "a (Matinee).srt")
        self.assertNotIn("damn", Path(r["file"]).read_text("utf8"))
        self.assertEqual(captions.save(self.m), {"exists": "a (Matinee).srt"})
        self.assertIn("file", captions.save(self.m, True))
        (self.t / "My film. 2.mkv").write_bytes(b"x")   # the edited film is there: beside it, under its name
        self.m.folder.write("result.json", {"file": str(self.t / "My film. 2.mkv")})
        self.assertEqual(Path(captions.save(self.m)["file"]).name, "My film. 2.srt")


if __name__ == "__main__":
    unittest.main()
