"""Flashing: made-up patterns with known answers, the softening, and the finished film measured again."""
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

from matinee import app, flash, media, plan, render, scan
from tests.test_edit import HAVE, ready, settings


def pattern(f, secs, rate, lo=0, hi=255, area=1.0, start=1.0, stop=None, colour=None):
    """`rate` flashes a second between two greys (or colours) over a share of the picture's width."""
    n = int(f * secs)
    x = np.full((n, 27, 48, 3), lo, np.uint8)
    dark, bright = colour or ((lo,) * 3, (hi,) * 3)
    x[:] = dark
    w = int(round(48 * area))
    for i in range(n):
        t = i / f
        if start <= t < (stop or secs) and ((t - start) * rate + 1e-6) % 1 < 0.5:
            x[i, :, :w] = bright
    return x


def level(x, f=24, **k):
    return max([s for _, _, s, _, _ in flash.measure(x, f, **k)], default=0)


class Flashing(unittest.TestCase):
    def test_a_choice_for_one_place(self):
        x, s = {"id": "f", "kind": "scene", "what": "flashing", "strength": 3}, settings(scenes={"flashing": 3})
        self.assertEqual([plan.way(x, {**s, "flash_way": w, "picks": {"f": p} if p else {}}) for w, p in (("cut", None), ("soften", None), ("cut", "soften"), ("soften", "remove"), ("soften", "keep"))],
                         ["cut", "soften", "soften", "cut", "keep"])
        self.assertEqual(plan.way({**x, "what": "fighting"}, {**s, "picks": {"f": "soften"}}), "keep")   # only light can be evened out

    def test_speed(self):
        for f in (23.976, 25, 30, 50, 60):
            self.assertEqual(level(pattern(f, 4, 3, stop=3), f), 0, f)          # three a second is allowed
            self.assertEqual(level(pattern(f, 4, 5, stop=3), f), flash.OVER, f)
            self.assertEqual(level(pattern(f, 4, 8, stop=3), f), flash.OVER, f)
        for f in (24, 30, 60):   # light and dark in turn, every frame
            x = np.zeros((int(3 * f), 27, 48, 3), np.uint8)
            x[int(f):int(2 * f):2] = 255
            self.assertEqual(level(x, f), flash.OVER, f)

    def test_a_few_flashes(self):
        for k in (1, 2, 3):
            self.assertEqual(level(pattern(24, 4, 6, stop=1 + k / 6)), 0, k)
        self.assertEqual(level(pattern(24, 4, 6, stop=1 + 4 / 6)), flash.OVER)

    def test_area(self):
        self.assertEqual(level(pattern(24, 3, 6, area=0.2)), 0)
        self.assertEqual(level(pattern(24, 3, 6, area=0.3)), flash.OVER)

    def test_brightness(self):
        # 8-bit 98 is 20 cd/m2 on a screen of 200; 232 is 160
        self.assertEqual(level(pattern(24, 3, 6, 0, 94)), 0)
        self.assertEqual(level(pattern(24, 3, 6, 0, 102)), flash.OVER)
        self.assertEqual(level(pattern(24, 3, 6, 200, 207)), 0)
        self.assertEqual(level(pattern(24, 3, 6, 225, 236)), 0)
        self.assertEqual(level(pattern(24, 3, 6, 225, 245)), flash.OVER)

    def test_red(self):
        self.assertEqual([r for *_, r in flash.measure(pattern(24, 3, 6, colour=((0, 0, 0), (120, 0, 0))), 24)], [True])
        self.assertEqual(level(pattern(24, 3, 6, colour=((0, 0, 0), (0, 0, 120)))), 0)        # as dark, but blue
        self.assertEqual(level(pattern(24, 3, 6, colour=((60, 60, 60), (140, 0, 0)))), flash.OVER)
        self.assertEqual(level(pattern(24, 3, 2.5, colour=((0, 0, 0), (200, 0, 0)))), 0)

    def test_hdr(self):
        # The same 8-bit numbers are far brighter in an HDR10 film (Table 1 of BT.1702-3: 377 of 1023 is 20 cd/m2)
        self.assertEqual(level(pattern(24, 3, 6, 0, 94)), 0)
        self.assertEqual(level(pattern(24, 3, 6, 0, 94), transfer="smpte2084"), flash.OVER)
        v = lambda code: round((code - 64) / 876 * 255)
        for kind, rows in (("", ((400, 20.06), (863, 160.4))), ("smpte2084", ((377, 20.1), (552, 161.7), (700, 789.06))), ("arib-std-b67", ((362, 20.1), (687, 160.7)))):
            for code, want in rows:
                self.assertAlmostEqual(flash.light(kind)[v(code)] / want, 1, delta=0.06)

    def test_long(self):
        self.assertEqual(level(pattern(24, 9, 2, stop=4)), 0)
        self.assertEqual(level(pattern(24, 9, 2, stop=8)), flash.LONG)
        self.assertEqual(level(pattern(24, 9, 1, stop=8)), 0)

    def test_harmless(self):
        fade = np.repeat(np.linspace(0, 255, 72).astype(np.uint8), 27 * 48 * 3).reshape(72, 27, 48, 3)
        self.assertEqual(level(np.concatenate([fade, fade[::-1]])), 0)
        cuts = np.repeat(np.random.default_rng(1).integers(0, 255, (6, 27, 48, 3), np.uint8), 24, 0)   # a cut a second
        self.assertEqual(level(cuts), 0)
        noise = np.random.default_rng(2).normal(120, 9, (96, 27, 48, 3)).clip(0, 255).astype(np.uint8)
        self.assertEqual(level(noise), 0)

    def test_place_and_pieces(self):
        x = pattern(24, 12, 6, start=5, stop=7)
        (a, b, s, rate, red), = flash.measure(x, 24)
        self.assertTrue(115 <= a <= 121 and 164 <= b <= 170, (a, b))
        self.assertEqual((s, rate, red), (flash.OVER, 6.0, False))
        m = flash.Meter(24)
        for i in range(0, len(x), 7):   # the same answer however the film arrives
            m.more(x[i:i + 7])
        self.assertEqual(m.found(), flash.measure(x, 24))


def strobe(path, kind="white", rate=24, secs=12, *extra):
    """A moving test picture; from second 4 to 7 it flashes six times a second."""
    on = "between(t,4,7)*lt(mod(t*6,1),0.5)"
    box = {"white": "white", "red": "red@0.9", "part": "white"}[kind]
    w = "iw/2" if kind == "part" else "iw"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s=640x360:r={rate}:d={secs},eq=brightness=-0.2:saturation=0.6", "-f", "lavfi", "-i", f"sine=440:d={secs}",
                    "-vf", f"drawbox=0:0:{w}:ih:{box}:fill:enable='{on}'", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "10", "-pix_fmt", "yuv420p", "-c:a", "aac", *extra, str(path)], check=True)


def look(path, pix="rgb24", size="48:27"):
    i = media.probe(path)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"scale={size}:flags=area,format={pix}", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    w, h = map(int, size.split(":"))
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3), float(media.fps(i)), i


class Softening(unittest.TestCase):
    def make(self, kind="white", **k):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            strobe(t / "a.mkv", kind, **k)
            folder = scan.Folder(t / "lib")
            i, d = ready(folder, t / "a.mkv")
            x, f, _ = look(t / "a.mkv")
            d["strobes"] = flash.measure(x, f)
            self.assertEqual([s[2] for s in d["strobes"]], [flash.OVER])
            s = settings(scenes={"flashing": 3}, flash_way="soften", mine=[{"id": "m", "way": "cut", "a": 1, "b": 2}])
            p = plan.make(folder, i, d, plan.findings(folder, i, {**d, "found_words": []}, []), s)
            self.assertEqual((len(p["cuts"]), len(p["evened"])), (1, 1))
            r = render.export(folder, i, d, p, s, t / "out.mkv", have=HAVE)
            y, _, _ = look(r["file"])
            return x, y, f, p, r

    def test_softened(self):
        for kind, k in (("white", {}), ("red", {}), ("part", {"rate": 30}), ("white", {"rate": 60, "secs": 9})):
            x, y, f, p, r = self.make(kind, **k)
            self.assertEqual(flash.measure(y, f), [], (kind, k))
            self.assertEqual([c["still"] for c in r["evened"]], [False])
            c = p["cuts"][0]
            self.assertEqual(len(y), len(x) - (c["b"] - c["a"]) - c["blend"])
            far = int(8.5 * f)      # the rest of the film stays as it was
            self.assertLess(np.abs(x[far:].astype(int) - y[far - len(x) + len(y):]).mean(), 2)

    def test_what_is_left_is_told(self):
        with tempfile.TemporaryDirectory() as t:
            strobe(Path(t) / "a.mkv")
            self.assertEqual(flash.again(Path(t) / "a.mkv", [[4, 7], [9, 10]], 24), [True, False])

    def test_cut_is_the_rule(self):
        self.assertEqual(app.check_settings({})["flash_way"], "cut")
        self.assertEqual(app.check_settings({"flash_way": "x"})["flash_way"], "cut")

    def test_older_scans(self):
        """What version 0.1.1 found stays, and is not listed twice."""
        with tempfile.TemporaryDirectory() as t:
            strobe(Path(t) / "a.mkv")
            folder = scan.Folder(Path(t) / "lib")
            i, d = ready(folder, Path(t) / "a.mkv")
            d["flashes"] = [[100, 160], [240, 260]]
            old = [(x["a"], x["b"], x["strength"]) for x in plan.findings(folder, i, d, [])]
            self.assertEqual(old, [(100, 160, 3), (240, 260, 3)])
            d["strobes"] = [[95, 168, 3, 6.0, False]]
            self.assertEqual([(x["a"], x["b"], x["strength"]) for x in plan.findings(folder, i, d, [])], [(95, 168, 3), (240, 260, 3)])


if __name__ == "__main__":
    unittest.main()
