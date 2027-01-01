"""A line that stays while its scene goes: which pictures are seen with it, and that nothing of the scene comes back."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from matinee import app, lines, plan, render, scan, voice
from tests.test_edit import HAVE, ready, settings
from tests.test_veil import db, ff, sound

F = 24


class Lines(unittest.TestCase):
    """Each picture's number is its brightness. Someone speaks (900 Hz) from 9 to 11 s, in a scene with other sounds (300 Hz) that goes from 6 to 14 s."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = Path(self.tmp.name)
        self.folder = scan.Folder(self.t / "lib")
        self.src = self.t / "film.mkv"
        ff("-f", "lavfi", "-i", "color=s=320x180:r=24:d=24,format=yuv420p,geq=lum='20+mod(N\\,200)':cb=128:cr=128", "-f", "lavfi", "-i",
           "aevalsrc=0.02*sin(2*PI*90*t)+0.3*sin(2*PI*900*t)*between(t\\,9\\,11)+0.3*sin(2*PI*300*t)*(between(t\\,6.2\\,8.7)+between(t\\,11.3\\,13.8)):d=24:s=48000", "-c:v", "libx264", "-crf", "4", "-c:a", "flac", self.src)
        ff("-i", self.src, "-c:v", "libx264", "-crf", "4", "-c:a", "aac", "-b:a", "256k", self.folder / "proxy.mp4")
        self.i, self.d = ready(self.folder, self.src, [[6.5, 8.5, "Hit him!"], [9.0, 11.0, "The key is under the stone."], [8.0, 11.8, "All of it at once"], [16, 18, "Later"]])
        self.d["words"] = [[7.0, 8.4, " Hit.", 1], [9.0, 11.0, " key.", 1], [11.5, 12.5, " No", 1]]
        # The voice is the 900 Hz tone: no need for the network
        self.p = mock.patch.object(voice, "separate", lambda x, quiet, want=None: x)
        self.p.start()

    def tearDown(self):
        self.p.stop()
        self.tmp.cleanup()

    def line(self, **k):
        return {"id": "l", "a": 9.0, "b": 11.0, "text": "The key is under the stone.", "from": 432, "n": 60, **k}

    def make(self, line, **k):
        s = settings(mine=[{"id": "x", "way": "cut", "a": 6, "b": 14}, *k.pop("mine", [])], lines=[line], **k)
        return s, plan.make(self.folder, self.i, self.d, k.pop("found", []), s)

    def seen(self, path):
        y = np.frombuffer(ff("-i", path, "-pix_fmt", "yuv420p", "-f", "rawvideo", "-"), np.uint8).reshape(-1, 320 * 180 * 3 // 2)
        return y[:, :320 * 180].mean(1) - 20

    def expected(self, p):
        out = []
        for a, b, _ in render.layout_of(p, self.d["frames"])[0]:
            c = next((c for c in p["covers"] if c["a"] == a), None)
            out += [lines.source(c, i) % 200 if c else i % 200 for i in range(a, b)]
        return np.array(out)

    def test_the_finished_film(self):
        for line, what in ((self.line(), "as it is"), (self.line(n=34), "slower"), ({**self.line(), "from": -1, "n": 1}, "the next scene")):
            s, p = self.make(line)
            self.assertEqual((len(p["cuts"]), len(p["covers"])), (2, 1), what)
            c = p["covers"][0]
            self.assertTrue(8.7 * F < c["a"] <= 9 * F and 11 * F <= c["b"] < 11.5 * F)
            r = render.export(self.folder, self.i, self.d, p, s, self.t / "out.mkv", have=HAVE)
            got, want = self.seen(r["file"]), self.expected(p)
            self.assertEqual(len(got), len(want))
            self.assertLess(np.abs(got - want).max(), 2.5, what)   # every single picture is the one it should be
            for a, b in ((c0["a"], c0["b"]) for c0 in p["cuts"]):
                self.assertFalse(any(a <= q < b for q in want[:150]) and line["from"] >= 0)
            x, at = sound(r["file"])[:, 0], p["cuts"][0]["a"] / F
            tone = lambda hz, t, d: float(np.abs((x[int(t * 48000):int((t + d) * 48000)] * np.exp(-2j * np.pi * hz * np.arange(int((t + d) * 48000) - int(t * 48000)) / 48000)).mean()) * 2)
            self.assertAlmostEqual(tone(900, at + 0.5, 1.4), 0.3, 1)
            self.assertLess(max(tone(300, t, 0.2) for t in np.arange(at - 1, at + 3.5, 0.1)), 0.01, "sounds of the scene")
            if line["from"] < 0:
                self.assertEqual(p["cuts"][1]["b"] - p["covers"][0]["from"], c["b"] - c["a"], "the scene goes on where the line leaves it")
            srt = ff("-i", r["file"], "-map", "0:s", "-f", "srt", "-").decode()
            self.assertIn("under the stone", srt)
            self.assertNotIn("Hit him", srt)
            self.assertNotIn("at once", srt, "a subtitle that says more than the line")
            Path(r["file"]).unlink()

    def test_the_preview_shows_the_same(self):
        s, p = self.make(self.line(n=34))
        for lo, hi in ((6, 14), (9.5, 14)):
            render.preview(self.folder, self.i, self.d, p, s, (int(lo * F), int(hi * F)), self.t / "p.mp4", side=1)
            got = self.seen(self.t / "p.mp4")
            first, last = int((lo - 1) * F), int((hi + 1) * F)
            want = [lines.source(c, i) % 200 if (c := next((c for c in p["covers"] if c["a"] <= i < c["b"]), None)) else i % 200 for i in range(first, last) if not any(c["a"] <= i < c["b"] for c in p["cuts"])]
            self.assertEqual(len(got), len(want))
            self.assertLess(np.abs(got - np.array(want)).max(), 3)

    def test_left_out_when_it_cannot_be_right(self):
        word = {"id": "w", "kind": "word", "what": "strong", "a": 230, "b": 236, "start": 9.6, "end": 9.8, "text": "x", "strength": 3, "sure": 1, "line": "", "name": "", "note": ""}
        self.assertEqual(self.make(self.line(), found=[word], words={"strong": True})[1]["covers"], [], "a word in it goes")
        for why, line, more in (("its picture is cut", self.line(**{"from": 150}), {}), ("its picture is cut too", self.line(), {"mine": [{"id": "y", "way": "cut", "a": 18, "b": 21}]}),
                                ("its picture is blurred", self.line(), {"mine": [{"id": "y", "way": "blur", "a": 19, "b": 20}]}), ("too short a picture", self.line(n=20), {}),
                                ("outside the cut", self.line(a=3.0, b=4.0), {}), ("past the end", self.line(**{"from": 560}), {}), ("a silence in it", self.line(), {"mine": [{"id": "y", "way": "mute", "a": 10, "b": 10.5}]})):
            p = self.make(line, **more)[1]
            self.assertEqual(p["covers"], [], why)
            self.assertTrue(any(c["a"] <= 9 * F and c["b"] >= 11 * F for c in p["cuts"]), why + ": then the whole scene goes")
        self.d["words"].append([14.5, 15.5, " Hello", 1])
        self.assertEqual(self.make({**self.line(), "from": -1, "n": 1})[1]["covers"], [], "someone speaks in the next scene")

    def test_kodi_skips_the_line(self):
        p = self.make(self.line())[1]
        self.assertEqual(len(render.edl(p, F).splitlines()), 1)

    def test_what_is_offered(self):
        n = self.d["stills"] + 1
        vecs = np.zeros((n, 4), np.float32)
        vecs[:, 1] = 1                     # people everywhere ...
        vecs[36:42] = (1, 0, 0, 0)         # ... but from 18 to 21 s
        z = dict(np.load(self.folder / "scores.npz"))
        np.savez(self.folder / "scores.npz", **z, vecs=vecs)
        read = lambda texts: np.array([(0, 1, 0, 0) if any(p in t for p in lines.PEOPLE) else (1, 0, 0, 0) for t in texts], np.float32)
        s, p = self.make(self.line())
        base = plan.make(self.folder, self.i, self.d, [], {**s, "lines": []})
        seams = plan.Seams(self.folder, self.i, self.d)
        said = lines.offer(self.folder, self.i, self.d, base, seams, [], s, lambda x: False, 220)["said"]
        self.assertIn((9.0, 11.0), [(x["a"], x["b"]) for x in said])
        self.d["shots"] = [[0, 144], [144, 336], [336, 432], [432, 500], [500, 576]]
        with mock.patch.object(lines.models, "read", read):
            got = lines.pictures(self.folder, self.i, self.d, base, seams, self.line())
            self.assertEqual(len(got), 1)
            self.assertTrue(432 <= got[0]["from"] and got[0]["from"] + got[0]["n"] <= 500)
            own = lines.pictures(self.folder, self.i, self.d, base, seams, self.line(), 410)
            self.assertEqual(own[0]["what"], "People may be seen here")
            with self.assertRaises(RuntimeError):
                lines.pictures(self.folder, self.i, self.d, base, seams, self.line(), 200)

    def test_settings(self):
        s = app.check_settings({"lines": [self.line(), self.line(b=60), {**self.line(), "from": -7}]})
        self.assertEqual([x["from"] for x in s["lines"]], [432, -1])
        t = app.merged(s, {"line_add": [{**self.line(), "id": "new"}]})
        self.assertEqual([x["id"] for x in t["lines"]], ["new"])
        self.assertEqual(app.merged(t, {"line_drop": ["new"]})["lines"], [])


if __name__ == "__main__":
    unittest.main()
