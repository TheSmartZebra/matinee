"""The promise that matters most: nothing that was marked to go is ever seen, in the saved film, in "Watch edited" or on a TV."""
import io
import random
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from matinee import app, lines, plan, render, scan, stream

F, W, H, LONG = 24, 32, 18, 24 * 90
INFO = {"fps": [24, 1], "path": "x", "vindex": 0, "aindex": None, "audio": [], "color": {}, "pix": "yuv420p", "duration": LONG / F}


def film(r, d):
    """A made-up film with many dissolves and fades to black, and random choices about it."""
    nr, at = np.random.default_rng(r.randrange(1 << 30)), [0]
    while at[-1] < LONG - 60:
        at.append(at[-1] + r.randint(8, 200))
    at = [x for x in at if x < LONG]
    shots, keep = list(zip(at, at[1:] + [LONG])), np.zeros((LONG, 9, 16, 3), np.uint8)
    for a, b in shots:
        keep[a:b] = nr.integers(0, 255, (9, 16, 3)) if r.random() > 0.35 else 2
    for a, _ in shots[1:]:
        if r.random() < 0.6:
            k = r.randint(4, 16)
            lo, hi = max(0, a - k), min(LONG, a + k)
            x, y = keep[lo].astype(float), keep[hi - 1].astype(float)
            for i in range(lo, hi):
                keep[i] = x + (y - x) * (i - lo) / (hi - lo)
    np.save(d / "keep.npy", keep)
    words, t = [], 0
    while t < LONG / F - 7:
        t += r.choice([0.1, 0.2, 3, 6])
        words.append([round(t, 2), round(t + 0.3, 2), "word", 1])
        t += 0.3
    np.savez(d / "scores.npz", env=nr.uniform(-60, -10, LONG * 100 // F), vecs=np.zeros((2, 2)), sounds=np.zeros((0, 0)))
    data = {"frames": LONG, "every": 12, "stills": LONG // 12, "shots": [list(s) for s in shots], "words": words, "found_words": [], "cues": [], "bangs": [], "flashes": []}
    found, s = [], app.fresh_settings()
    for i in range(r.randint(1, 7)):
        a = r.choice([0, r.randint(0, LONG - 30), r.choice(at), r.choice(at), max(0, r.choice(at) - r.randint(0, 12))])
        b = r.choice([a + r.randint(5, 300), r.choice(at) + r.randint(0, 12), LONG])
        found.append({"id": f"{i:010x}", "kind": "scene", "what": "fighting", "name": "x", "strength": 3, "a": a, "b": min(LONG, max(a + 5, b)), "note": "", "sure": 1, "by": "review"})
        s["picks"][found[-1]["id"]] = r.choice(["remove", "remove", "keep"])
    for j in range(r.randint(0, 2)):
        q = r.uniform(0, LONG / F - 2)
        s["mine"].append({"id": f"m{j}", "way": "cut", "a": q, "b": q + r.uniform(0.2, 9)})
    for j in range(r.randint(0, 3)):
        w = r.choice(words)
        s["lines"].append({"id": f"l{j}", "a": w[0], "b": w[1], "text": "x", "from": r.choice([-1, r.randint(0, LONG - 100)]), "n": r.randint(20, 60)})
    gone = np.zeros(LONG, bool)
    for x in found:
        if s["picks"][x["id"]] == "remove":
            gone[x["a"]:x["b"]] = True
    for x in s["mine"]:
        gone[int(x["a"] * F):int(np.ceil(x["b"] * F))] = True
    return data, found, s, gone


class Marked(unittest.TestCase):
    def test_no_marked_frame_is_ever_seen(self):
        gone = None

        class Frames:   # marked pictures are bright, all others dark: even a trace of one in a blend is seen
            def __init__(self, info, w, h, pix, first=0, last=None, flags=""):
                self.stdout = io.BytesIO(b"".join(bytes([235 if gone[i] else 16]) * (W * H * 3 // 2) for i in range(first, min(last or LONG, LONG))))

            def kill(self):
                pass

            def wait(self):
                pass

        class Out:
            def __init__(self):
                self.seen, self.n = 0, 0

            def write(self, b):
                self.seen, self.n = max(self.seen, max(b[:W * H])), self.n + 1

        fades = 0
        with mock.patch.object(render, "frames", lambda *a, **k: (Frames(*a, **k), W * H * 3 // 2)):
            for seed in range(160):
                r = random.Random(seed)
                with tempfile.TemporaryDirectory() as t:
                    data, found, s, gone = film(r, Path(t))
                    p = plan.make(scan.Folder(t), INFO, data, found, s)
                fades += any(c["dim_out"] or c["dim_in"] for c in p["cuts"])
                # Watch edited plays what lies outside the cuts, and the other picture where a line is kept
                seen = np.ones(LONG, bool)
                for c in p["cuts"]:
                    seen[c["a"]:c["b"]] = False
                for c in p["covers"]:
                    seen[c["a"]:c["b"]] = False
                    self.assertFalse(gone[c["from"]:c["from"] + c["n"]].any(), seed)
                self.assertEqual(np.flatnonzero(seen & gone).tolist(), [], seed)
                parts, total = render.layout_of(p, LONG)
                if total < 50:
                    continue
                out = Out()
                render.picture_out(INFO, p, LONG, W, H, "yuv420p", out, lambda x: None, lambda: False)
                self.assertEqual((out.seen, out.n), (16, total), f"saved, {seed}")
                if seed % 4 == 0:   # a TV that comes in somewhere
                    first = stream.enter(p, LONG, r.randint(0, total - 10))
                    out = Out()
                    render.picture_out(INFO, render.nearby(p, first, LONG), LONG - first, W, H, "yuv420p", out, lambda x: None, lambda: False, first)
                    self.assertLessEqual(out.seen, 16, f"TV, {seed}")
        self.assertGreater(fades, 5)   # the film's own fades are still left whole where nothing marked is in them


if __name__ == "__main__":
    unittest.main()
