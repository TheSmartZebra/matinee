"""The finer joins: own dissolves and fades stay whole, music rings out, nothing drifts."""
import subprocess, sys, tempfile, unittest
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).parent.parent))
from matinee import joins, media, plan, render, scan
from tests.test_edit import HAVE, beats, film, ready, settings


def keeps(n=400, cut=200, kind="cut", w=24):
    rng = np.random.default_rng(1)
    A, B = rng.integers(30, 220, (2, 9, 16, 3)).astype(float)
    if kind == "black":
        B = B * 0
    k = np.empty((n, 9, 16, 3), np.uint8)
    for i in range(n):
        m = float(i >= cut) if kind == "cut" else np.clip((i - cut + w / 2) / w, 0, 1)
        k[i] = A * (1 - m) + B * m
    return k


class Own(unittest.TestCase):
    def test_soft(self):
        self.assertIsNone(joins.soft(keeps(), 200, 24))
        i, j = joins.soft(keeps(kind="mix"), 200, 24)
        self.assertTrue(186 <= i <= 191 and 209 <= j <= 214, (i, j))
        i, j = joins.soft(keeps(kind="black"), 200, 24)
        self.assertTrue(joins.black(keeps(kind="black"), j + 2))

    def test_sync(self):
        """Blends, fades and ringing tails move nothing."""
        for mark in ({"blend": 20}, {"dim_out": 12, "dim_in": 8}, {"ring": 2.4}, {"blend": 11, "ring": 1.2}):
            with tempfile.TemporaryDirectory() as t:
                t = Path(t); film(t / "film.mkv"); folder = scan.Folder(t / "lib")
                i, d = ready(folder, t / "film.mkv")
                p = plan.make(folder, i, d, [], settings(mine=[{"id": "1", "way": "cut", "a": 8.5, "b": 11.5}, {"id": "2", "way": "cut", "a": 24.5, "b": 27.5}]))
                for c in p["cuts"]: c.update(mark)
                src = beats(t / "film.mkv")[:2]
                r = render.export(folder, i, d, p, settings(), t / "o.mkv", have=HAVE)
                v, a, n = beats(r["file"])
                self.assertEqual(n, render.layout_of(p, d["frames"])[1])
                lag = lambda v, a: np.array([(q - a)[np.argmin(np.abs(q - a))] for q in v])
                print(mark, "moved by %.1f ms" % (1000 * abs(np.median(lag(v, a)) - np.median(lag(*src)))))
                self.assertLess(abs(np.median(lag(v, a)) - np.median(lag(*src))), 0.012)

    def test_fades_to_black_stay_whole(self):
        """Scene, fade to black, scene that goes, fade up from black, scene."""
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            n, f = 960, 24
            rng = np.random.default_rng(3)
            S = [rng.integers(40, 220, (9, 16, 3)).astype(float) for _ in range(3)]
            m = lambda i, a, b: np.clip((i - a) / (b - a), 0, 1)
            k = np.array([S[0] * (1 - m(i, 290, 314)) if i < 330 else S[1] * (1 - m(i, 590, 600)) * (i >= 330) if i < 630 else S[2] * m(i, 640, 664) for i in range(n)], np.uint8)
            np.save(t / "keep.npy", k)
            np.savez(t / "scores.npz", env=np.full(4000, -50.0))
            d = {"frames": n, "shots": [[0, 302], [302, 330], [330, 595], [595, 652], [652, n]], "words": [], "found_words": []}
            s = plan.Seams(t, {"fps": [24, 1]}, d)
            a, b, blend, out, into = s.own_edges(302, 652)
            self.assertTrue(joins.black(k, a) and a >= 313, a)          # the first scene finishes its own fade
            self.assertTrue(joins.black(k, b) and b <= 641, b)          # the last one comes up from black
            self.assertEqual((blend, out, into), (0, 0, 0))
            a, b, blend, out, into = s.own_edges(200, 652)              # a cut in mid-scene, then a fade up
            self.assertGreater(out, 0)

    def scene(self, t, kind="mix", at=200, n=800, words=(), tune=0.0, env=None):
        """A film of grey noise shots: [0, at) [at, 500) [500, n), the first change soft."""
        k = keeps(n, at, kind)
        k[500:] = np.random.default_rng(9).integers(30, 220, (9, 16, 3))
        np.save(t / "keep.npy", k)
        ev = np.zeros((20, 527)); ev[:, plan.MUSIC] = tune
        np.savez(t / "scores.npz", env=np.full(4000, -50.0) if env is None else env, sounds=ev)
        return plan, {"fps": [24, 1]}, {"frames": n, "shots": [[0, at], [at, 500], [500, n]], "words": [list(w) for w in words], "found_words": []}

    def cut(self, t, a=200, b=500, mine=False, **k):
        p, i, d = self.scene(t, **k)
        x = [] if mine else [{"kind": "scene", "what": "blood", "strength": 3, "a": a, "b": b, "id": "x", "note": "", "by": "review", "sure": 1}]
        s = settings(scenes={"blood": 4}, mine=[{"id": "m", "way": "cut", "a": a / 24, "b": b / 24}] if mine else [])
        return p.make(t, i, d, x, s)["cuts"]

    def test_dissolve(self):
        with tempfile.TemporaryDirectory() as t:
            c, = self.cut(Path(t))
            self.assertTrue(c["a"] < 192 and c["b"] >= 500 and c["blend"] >= 15, c)     # nothing of the removed shot is left in the blend
            c, = self.cut(Path(t), words=[[7.6, 8.2, "hello", 1]])
            self.assertEqual(c["a"], 200, c)                                            # talking there counts for more

    def test_exact_times_stay_inside(self):
        """What the person timed by hand is gone whole, even where the film fades."""
        with tempfile.TemporaryDirectory() as t:
            for kind in ("mix", "black"):
                for c in self.cut(Path(t), mine=True, kind=kind):
                    self.assertTrue(c["a"] <= 200 and c["b"] >= 500, (kind, c))

    def test_ring(self):
        env = np.full(4000, -50.0); env[:830] = -20
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(self.cut(Path(t), kind="cut", tune=0.9, env=env)[0]["ring"], 2.4)
            self.assertEqual(self.cut(Path(t), kind="cut", tune=0.0, env=env)[0]["ring"], 0)      # a shout is not music
            self.assertEqual(self.cut(Path(t), kind="cut", tune=0.9)[0]["ring"], 0)               # it doesn't stop dead

    def test_ring_after_a_long_cut(self):
        """The real reader only goes forwards: a minute away, and the music still rings."""
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            subprocess.run([media.tool("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "sine=440:duration=100:sample_rate=48000", "-f", "lavfi", "-i", "color=s=64x48:r=24:d=100", "-shortest", t / "a.mkv"], check=True)
            i = media.probe(t / "a.mkv")
            p = {"cuts": [{"a": 480, "b": 1920, "blend": 0, "shift": 0.0, "fade": 0.2, "ring": 2.4}]}
            r = render.Reel(i, [], [])
            try:
                n = sum(len(b) for b in render.sound_out(r, p, 2400, 24))
            finally:
                r.close()
            self.assertEqual(n, 960 * 2000)

    def test_a_scream_stays_out(self):
        """The film fades to black while the removed scene already screams: then the cut stays where it was."""
        env = np.full(4000, -50.0)
        with tempfile.TemporaryDirectory() as t:
            self.assertGreater(self.cut(Path(t), a=216, kind="black", env=env)[0]["a"], 200)
            env = env.copy(); env[840:920] = -10
            self.assertEqual(self.cut(Path(t), a=216, kind="black", env=env)[0]["a"], 200)

    def test_a_fade_that_was_marked_goes_whole(self):
        with tempfile.TemporaryDirectory() as t:
            c, = self.cut(Path(t), kind="black")
            self.assertTrue(c["a"] < 192 and c["b"] >= 500 and c["dim_out"] and c["dim_in"], c)   # the picture dims by itself, before it

    def test_a_killed_export_is_swept_up(self):
        import os, time
        with tempfile.TemporaryDirectory() as t:
            t = Path(t); folder = scan.Folder(t / "lib")
            mine, other = t / ".matinee-0123456789ab.mkv", t / "film.mkv"
            for p, old, left in ((mine, 0, True), (mine, 999, False), (other, 999, True)):
                p.write_bytes(b"x"); os.utime(p, (time.time() - old,) * 2); (folder / "unfinished.txt").write_text(str(p))
                render.sweep(folder)
                self.assertEqual(p.exists(), left, (p, old))

    def test_rings_overlap(self):
        """A second join while the first still rings: no click, and the same whatever the block size."""
        x = (0.3 * np.sin(np.arange(48000 * 20) / 20)).astype(np.float32)[:, None].repeat(2, 1)
        x[48000 * 6:48000 * 10] = 0
        cut = lambda a, b: {"a": a, "b": b, "blend": 0, "shift": 0.0, "fade": 0.03, "ring": 2.4}
        p = {"cuts": [cut(100, 150), cut(190, 250)]}
        one, two = (np.concatenate(list(render.sound_out(x, p, 480, 24, block=b))) for b in (480000, 7000))
        self.assertEqual(len(one), (480 - 110) * 2000)
        self.assertLess(np.abs(one - two).max(), 1e-5)
        self.assertLess(np.abs(np.diff(one, axis=0)).max(), 0.05)


if __name__ == "__main__":
    unittest.main()
