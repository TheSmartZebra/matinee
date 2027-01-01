"""Scenes that stay but are made calmer: what the finished film shows and sounds like, measured."""
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

from matinee import app, media, plan, render, scan, track, veil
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


class Blur(Calm):
    test_darker_and_paler_with_soft_edges = test_loud_sounds = test_choices = None

    def test_no_sharp_picture_gets_through(self):
        """Fine stripes on every picture: whatever is left of them in the finished film was not hidden."""
        src = self.t / "film.mkv"
        ff("-f", "lavfi", "-i", "color=s=640x360:r=24:d=16,format=yuv420p,geq=lum='if(mod(floor(X/8)+floor(Y/8)+N\\,2)\\,200\\,40)':cb=128:cr=128", "-f", "lavfi", "-i", "sine=300:d=16:r=48000",
           "-c:v", "libx264", "-preset", "ultrafast", "-crf", "6", "-c:a", "flac", src)
        i, d = ready(self.folder, src)
        for how, lost in (("blur", 0), ("blur-low", 14), ("blur-off", 60)):
            s = settings(mine=[{"id": "h", "way": how, "a": 4, "b": 7.5}, {"id": "x", "way": "cut", "a": 10, "b": 12}])
            p = plan.make(self.folder, i, d, [], s)
            v = p["veils"][0]
            self.assertLessEqual(v["a"], 4 * 24 - 2)
            self.assertGreaterEqual(v["b"], 7.5 * 24 + 2)
            r = render.export(self.folder, i, d, p, s, self.t / f"{how}.mkv", have=HAVE)
            y = self.frames(r["file"], i, "yuv420p")[:, :640 * 360].reshape(-1, 360, 640)
            sharp = np.abs(np.diff(y[:, 60:300, 60:580], axis=2)).mean((1, 2))
            self.assertLess(sharp[96:180].max(), 0.02 * sharp[20])
            self.assertGreater(sharp[:84].min(), 0.95 * sharp[20], "the film around it stays sharp")
            self.assertGreater(sharp[195:230].min(), 0.95 * sharp[20])
            self.assertGreater(len({round(float(x), 1) for x in sharp[v["a"] - v["rise"]:v["a"]]}), 3, "it comes softly")
            a, b = sound(src), sound(r["file"])
            k = slice(int(4.3 * 48000), int(7.2 * 48000))
            less = db(a[k]) - db(b[k])
            self.assertTrue(abs(less - lost) < 0.5 or less > lost == 60, less)
            self.assertEqual([float(x.split("\t")[0]) for x in render.edl(p, 24).splitlines()], [round(v["a"] / 24, 3), 10], "skipped where it can't be blurred")

    def test_a_dissolve_is_hidden_from_its_start(self):
        from tests.test_joins import keeps
        np.save(self.folder / "keep.npy", keeps(kind="mix"))
        np.savez(self.folder / "scores.npz", env=np.full(1700, -40.0))
        seams = plan.Seams(self.folder, {"fps": [24, 1]}, {"frames": 400, "shots": [[0, 200], [200, 400]], "words": [], "found_words": []})
        self.assertLess(veil.blur(seams, [(200, 300, ["a"], "")])[0]["a"], 190)
        self.assertGreater(veil.blur(seams, [(100, 200, ["a"], "")])[0]["b"], 210)

    def test_every_kind_of_picture(self):
        for pix in ("yuv420p", "yuv420p10le"):
            for w, h in ((322, 182), (1920, 1080)):
                k, top = (np.uint16, 1023) if "10" in pix else (np.uint8, 255)
                flat = np.full(w * h * 3 // 2, top * 3 // 4, k).tobytes()
                p = veil.Painter({"color": {}}, [{"way": "blur", "a": 10, "b": 20, "rise": 8, "fall": 8}], w, h, pix)
                for i in (0, 1, 3, 9, 15, 24, 40):
                    got = np.frombuffer(p(flat, i), k).astype(int)
                    self.assertEqual(len(got), w * h * 3 // 2)
                    self.assertLessEqual(np.abs(got - top * 3 // 4).max(), 1)


class Part(unittest.TestCase):
    """A finely striped disc moves through a film with hard cuts. Wherever its stripes can still be seen, it leaked."""
    W, H, N = 640, 360, 192

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = Path(self.tmp.name)
        self.folder = scan.Folder(self.t / "lib")
        r, W, H = np.random.default_rng(4), self.W, self.H
        back = [media.resample(media.resample(r.integers(40, 200, (H // 12 + 2, W // 12 + 2)).astype(np.float32), 12, 1)[:, :W].T, 12, 1).T[:H, :W] for _ in range(4)]
        y, x = np.mgrid[0:H, 0:W]
        self.at = [(150 + 3.0 * (i % 48) + 40 * (i // 48), 120 + 40 * np.sin(i / 9) + 20 * (i // 48)) for i in range(self.N)]
        skin = np.clip(media.resample(media.resample(r.integers(0, 255, (16, 16)).astype(np.float32), 8, 1).T, 8, 1).T, 0, 255)
        self.disc, raw = [], []
        for i, (cx, cy) in enumerate(self.at):
            on = (x - cx) ** 2 + (y - cy) ** 2 < 34 ** 2
            f = back[i // 48][:H, :W].copy()
            u, v = (x[on] - int(cx) + 64), (y[on] - int(cy) + 64)
            f[on] = skin[v, u] * 0.6 + 50 + 40 * ((x[on] - int(cx)) % 2)
            raw.append(np.clip(f, 16, 235).astype(np.uint8).tobytes() + bytes([128]) * (W * H // 2))
            self.disc.append(on)
        src = self.t / "film.mkv"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{W}x{H}", "-r", "24", "-i", "-", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "4", src], input=b"".join(raw), check=True)
        ff("-i", src, "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", self.folder / "proxy.mp4")
        self.i, self.d = ready(self.folder, src)

    def tearDown(self):
        self.tmp.cleanup()

    def made(self, boxes, a=2, b=6):
        s = settings(mine=[{"id": "h", "way": "blur", "a": a, "b": b}], boxes=boxes)
        p = plan.make(self.folder, self.i, self.d, [], s)
        r = render.export(self.folder, self.i, self.d, p, s, self.t / "out.mkv", have=HAVE)
        y = np.frombuffer(ff("-i", r["file"], "-pix_fmt", "yuv420p", "-f", "rawvideo", "-"), np.uint8).reshape(-1, self.W * self.H * 3 // 2)[:, :self.W * self.H].reshape(-1, self.H, self.W).astype(np.float32)
        Path(r["file"]).unlink()
        stripes = [float(np.abs(f[:, 2:] - 2 * f[:, 1:-1] + f[:, :-2])[on[:, 1:-1]].max()) for f, on in zip(y, self.disc)]   # the worst spot, not the average
        return p["veils"][0], np.array(stripes), y

    def box(self, i):
        (x, y), r = self.at[i], 36
        return {"at": i, "box": [(x - r) / self.W, (y - r) / self.H, 2 * r / self.W, 2 * r / self.H]}

    def test_never_uncovered(self):
        b = app.check_settings({"boxes": [self.box(72)]})["boxes"][0]
        v, before, _ = self.made([b])
        self.assertNotIn("area", v, "a box that wasn't followed yet hides nothing by itself: all of the picture is blurred")
        self.assertGreater(before[20], 40)
        self.assertLess(before[48:144].max(), 12)
        track.find(self.folder, self.i, self.d, b)
        v, got, y = self.made([b])
        self.assertLess(got[48:144].max(), 12, np.flatnonzero(got[48:144] >= 12))
        boxes = v["area"]["boxes"]
        at = lambda i: boxes[i - v["area"]["from"]]
        self.assertGreater(sum(at(i) is not None for i in range(48, 96)), 20, "it is followed")
        self.assertTrue(all(at(i) is None for i in range(96, 144)), "the next shot has no box: all of it is blurred")
        i = min((i for i in range(48, 96) if at(i)), key=lambda i: at(i)[2] * at(i)[3])
        self.assertLess(at(i)[2], 0.8)
        self.assertGreater(np.abs(np.diff(y[i][:, 560:])).mean(), 2 * np.abs(np.diff(y[120][:, 560:])).mean(), "the rest of the picture stays")
        # Boxes in both shots
        c = app.check_settings({"boxes": [self.box(110)]})["boxes"][0]
        track.find(self.folder, self.i, self.d, c)
        v, got, _ = self.made([b, c])
        self.assertLess(got[48:144].max(), 12)
        self.assertGreater(sum(r is not None for r in v["area"]["boxes"]), 30)

    def test_a_shot_that_was_missed(self):
        """The scan took two shots for one: the box must not go on into the second."""
        self.d["shots"] = [[0, 48], [48, 144], [144, 192]]
        b = self.box(72)
        track.find(self.folder, self.i, self.d, b)
        _, got, _ = self.made([b])
        self.assertLess(got[48:144].max(), 12)

    def test_gives_up_when_nothing_can_be_followed(self):
        flat = [np.full((216, 384), 90, np.uint8)] * 20
        self.assertEqual(sum(r is not None for r in track.through(flat, 5, (100, 50, 200, 150), 24)), 1)
        r = np.random.default_rng(0)
        noise = [r.integers(0, 255, (216, 384)).astype(np.uint8) for _ in range(20)]
        self.assertLessEqual(sum(r is not None for r in track.through(noise, 5, (100, 50, 200, 150), 24)), 1)

    def test_boxes_are_checked(self):
        s = app.check_settings({"boxes": [{"at": 5, "box": [-1, 0.5, 3, 3]}, {"at": 5, "box": [0.2, 0.2, 0, 0.1]}]})
        self.assertEqual(s["boxes"], [{"at": 5, "box": [0.0, 0.5, 1.0, 0.5]}])
        whole = veil.strength({"a": 10, "b": 20, "rise": 0, "fall": 0}, 9), veil.strength({"a": 10, "b": 20, "rise": 0, "fall": 0}, 10)
        self.assertEqual(whole, (0, 1))


if __name__ == "__main__":
    unittest.main()
