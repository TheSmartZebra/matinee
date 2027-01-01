"""Ten minutes first: the same pictures and sound as in the whole film, and choices that come along to the right place."""
import subprocess
import tempfile
import types
import threading
import unittest
from pathlib import Path

import numpy as np

from matinee import app, media, scan, tryout


class Try(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.lib = Path(d.name)
        self.info = {"path": str(self.lib / "a.mkv"), "name": "A", "duration": 5400.0, "fps": [24000, 1001], "aindex": 1, "vindex": 0, "chapters": [1], "interlaced": False}
        self.m = types.SimpleNamespace(id="ab", info=self.info, data=None, plan=1, lock=threading.RLock(), settings={**app.fresh_settings(), "picks": {"z": "keep"}}, folder=scan.Folder(self.lib / "ab"))

    def test_stretch(self):
        for at in (0, 7, 1800, 5399):
            s = tryout.stretch(self.info, at)
            f = float(media.fps(s))
            self.assertEqual((s["first"] % round(f / 2), s["first"] % scan.models.Cuts.STEP), (0, 0))
            self.assertLessEqual(s["first"] / f, at)
            self.assertAlmostEqual(s["duration"], 600, delta=0.01)
        with self.assertRaises(RuntimeError):
            tryout.begin(types.SimpleNamespace(id="x", info={**self.info, "duration": 800}), 0, self.lib)

    def test_same_pictures_and_sound(self):
        film = self.lib / "a.mkv"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=96x64:r=24000/1001:d=40", "-f", "lavfi", "-i", "anoisesrc=d=40:r=16000:seed=3", "-c:v", "libx264", "-g", "70", "-bf", "3", "-c:a", "flac", str(film)], check=True, stdin=subprocess.DEVNULL)
        part = {**self.info, "first": 480, "duration": 10.0}
        seek, pics, heard = scan._part(part)
        f = media.grid(self.info)

        def read(seek, v, a):
            out = [subprocess.run(["ffmpeg", "-v", "error", *seek, "-i", str(film), *x, "-"], check=True, capture_output=True, stdin=subprocess.DEVNULL).stdout
                   for x in (["-vf", f + v, "-an", "-f", "rawvideo", "-pix_fmt", "gray"], ["-vn", "-af", "aresample=async=1:first_pts=0" + a, "-f", "s16le"])]
            return np.frombuffer(out[0], "u1").reshape(-1, 64 * 96), np.frombuffer(out[1], "<i2").astype(float)
        V, A = read([], "", "")
        v, a = read(seek, pics, heard)
        self.assertEqual(len(v), 240)
        self.assertTrue((v == V[480:720]).all())
        at = round(480 * 1001 / 24000 * 16000)
        best = max(range(-400, 401), key=lambda k: float(np.dot(a[1000:9000], A[at + 1000 + k:at + 9000 + k])))
        self.assertLess(abs(best), 160)   # a hundredth of a second

    def test_choices_come_along_once(self):
        id = tryout.begin(self.m, 1800, self.lib)
        self.assertEqual(tryout.begin(self.m, 1800, self.lib), id)
        d = scan.Folder(self.lib / id)
        first = d.read("info.json")["first"]
        d.write("scan.json", {})
        d.write("marks.json", {"q": {"a": 24, "b": 48, "start": 1.0, "end": 2.0, "name": "x"}})
        d.write("settings.json", {**app.fresh_settings(), "word_way": "cut", "picks": {"q": "remove", "lost": "keep"}, "mine": [{"id": "m", "way": "cut", "a": 3, "b": 5}]})
        tryout.bring(self.m, self.lib)
        s, late = self.m.settings, first / float(media.fps(self.info))
        self.assertEqual((s["picks"], s["word_way"], self.m.plan), ({"z": "keep", "ten-q": "remove"}, "cut", None))
        self.assertAlmostEqual(s["mine"][0]["a"], 3 + late)
        x = self.m.folder.read("marks.json")["ten-q"]
        self.assertEqual((x["a"], x["name"]), (24 + first, "x"))
        self.assertAlmostEqual(x["end"], 2 + late)
        tryout.bring(self.m, self.lib)
        self.assertEqual(len(self.m.settings["mine"]), 1)
        tryout.drop("ab", self.lib)
        self.assertFalse((self.lib / id).exists())


if __name__ == "__main__":
    unittest.main()
