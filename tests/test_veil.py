"""Scenes that stay but are made calmer: what the finished film shows and sounds like, measured."""
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

from matinee import app, media, plan, render, scan, veil
from tests.test_edit import HAVE, ready, settings


def ff(*a):
    return subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, a)], check=True, capture_output=True).stdout


def sound(path, ch=1):
    return np.frombuffer(ff("-i", path, "-ac", ch, "-ar", 48000, "-f", "f32le", "-"), np.float32).reshape(-1, ch)


def db(x):
    return 10 * np.log10((x.astype(np.float64) ** 2).mean() + 1e-12)


class Calm(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = Path(self.tmp.name)
        self.folder = scan.Folder(self.t / "lib")

    def tearDown(self):
        self.tmp.cleanup()

    def film(self, pix="yuv420p", *extra, ch=2, size="320x180"):
        """Coloured pictures; a soft tone with a bang at 7 s."""
        src = self.t / "film.mkv"
        tone = "|".join(["sin(2*PI*300*t)*(0.03+0.7*between(t\\,7\\,7.3))"] * ch)
        ff("-f", "lavfi", "-i", f"testsrc2=s={size}:r=24:d=16,format={pix}", "-f", "lavfi", "-i", f"aevalsrc={tone}:d=16:s=48000", "-c:v", "libx265" if "10" in pix else "libx264", "-preset", "ultrafast", "-crf", "4", *extra, "-c:a", "flac", src)
        i, d = ready(self.folder, src)
        env = np.full(1600, -32.0, np.float32)
        env[700:730] = -5
        np.savez(self.folder / "scores.npz", env=env)
        return src, i, d

    def frames(self, path, i, pix):
        raw = np.frombuffer(ff("-i", path, "-pix_fmt", pix, "-f", "rawvideo", "-"), np.uint16 if "10" in pix else np.uint8)
        return raw.reshape(-1, i["width"] * i["height"] * 3 // 2).astype(np.float32)

    def test_darker_and_paler_with_soft_edges(self):
        for pix, extra in (("yuv420p", ()), ("yuv420p10le", ("-vf", "setparams=color_trc=smpte2084:color_primaries=bt2020:colorspace=bt2020nc"))):
            src, i, d = self.film(pix, *extra, ch=6)
            s = settings(mine=[{"id": "c", "way": "calm", "a": 5.1, "b": 9.1}, {"id": "x", "way": "cut", "a": 12, "b": 14}])
            p = plan.make(self.folder, i, d, [], s)
            r = render.export(self.folder, i, d, p, s, self.t / "out.mkv", have=HAVE)
            new = media.probe(r["file"])
            self.assertEqual((new["pix"], new["hdr"], new["audio"][0]["channels"]), (pix, bool(extra), 6))
            a, b, n = self.frames(src, i, pix), self.frames(r["file"], i, pix), 320 * 180
            mid, lo = 512 if extra else 128, 64 if extra else 16
            colour = np.abs(b[:200, n:] - mid).mean(1) / np.abs(a[:200, n:] - mid).mean(1)
            light = (b[:200, :n].mean(1) - lo) / (a[:200, :n].mean(1) - lo)
            self.assertLess(np.abs(light[:100] - 1).max(), 0.03)
            self.assertLess(light[126:214].max() if len(light) > 214 else light[126:].max(), 0.93)
            self.assertLess(colour[126:].max(), 0.65)
            self.assertLess(np.abs(np.diff(colour[95:130])).max(), 0.06, "the change must be smooth")
            x, y = sound(src, 6), sound(r["file"], 6)
            k = slice(int(7.05 * 48000), int(7.25 * 48000))
            self.assertLess(db(y[k]) - db(x[k]), -8)
            for t in (2, 6.5, 8):
                k = slice(int(t * 48000), int((t + 0.3) * 48000))
                self.assertLess(abs(db(y[k]) - db(x[k])), 1, t)

    def test_loud_sounds(self):
        env = np.full(6000, -30.0)
        env[3000:3050] = -3
        pts = veil.quieter(env, 20, 40)
        t, v = np.array(pts).T
        at = lambda x: np.interp(x, t, v)
        self.assertEqual((v[0], v[-1], at(25), at(35)), (0, 0, 0, 0))
        self.assertLess(max(at(x) for x in np.arange(30, 30.5, 0.01)), -10)
        self.assertGreaterEqual(v.min(), -veil.MOST)
        self.assertLess(len(pts), 30)
        self.assertEqual(max(np.array(veil.quieter(np.full(6000, -20.0), 20, 40))[:, 1]), 0)
        x = np.ones((48000, 1), np.float32)     # in pieces, as the film is read
        y = x.copy()
        veil.level(x, [[0.2, 0], [0.4, -12], [0.8, 0]], 48000)
        for q in range(0, 48000, 10000):
            veil.level(y[q:q + 10000], [[0.2, 0], [0.4, -12], [0.8, 0]], 48000, q)
        self.assertLess(np.abs(x - y).max(), 1e-4)
        self.assertAlmostEqual(float(x[19200, 0]), 10 ** -0.6, 2)

    def test_choices(self):
        x = {"id": "a", "kind": "scene", "what": "fighting", "name": "Fighting", "strength": 3, "a": 100, "b": 200, "note": "", "sure": 0.9}
        s = app.check_settings({"scenes": {"fighting": 4}, "picks": {"a": "calm", "b": "odd"}, "mine": [{"id": "m", "way": "calm", "a": 1, "b": 2}]})
        self.assertEqual((s["picks"], s["mine"][0]["way"]), ({"a": "calm"}, "calm"))
        self.assertEqual((plan.way(x, s), plan.wanted(x, s), plan.way({**x, "id": "z"}, s)), ("calm", False, "cut"))
        self.assertEqual(plan.way({**x, "kind": "word"}, s), "keep")
        marks = plan.notes([x], s["picks"])
        new = {**x, "id": "n", "a": 110, "b": 210}
        self.assertEqual(plan.carry([new], s["picks"], marks, 24)[1], {"n": "calm"})
        found, picks, _ = plan.carry([], s["picks"], marks, 24)    # not found again: it stays as the person chose it
        self.assertEqual((found[0]["by"], picks), ("you", {"a": "calm"}))
        two = plan.carry([new], {"a": "calm", "b": "remove"}, {**marks, "b": {**marks["a"], "id": "b"}}, 24)[1]
        self.assertEqual(two, {"n": "remove"})


if __name__ == "__main__":
    unittest.main()
