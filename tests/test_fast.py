"""What is kept between two changes must not change the edit: the same plan, whether worked out afresh or from what is known."""
import json
import random
import tempfile
import unittest
from pathlib import Path

import numpy as np

from matinee import app, catalog, media, plan
from tests.test_stream import Film


class Kept(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.m = m = Film(Path(d.name), [])
        self.f, R = float(media.fps(m.info)), random.Random(5)
        t = sorted(R.uniform(0, 38) for _ in range(60))
        m.data["words"] = [[a, a + R.uniform(.1, .9), "word", 1] for a in t]
        self.found = [{"id": f"s{i}", "kind": "scene", "what": w, "name": w, "strength": R.randint(1, 4), "a": a, "b": a + R.randint(5, 60), "by": "review", "note": "", "sure": 1}
                      for i, w in enumerate(R.choices(["fighting", "blood", "kissing", "weapons"], k=14)) for a in [R.randint(0, m.data["frames"] - 70)]]
        self.R = R

    def test_many_at_once_as_one_by_one(self):
        s, R = plan.Seams(self.m.folder, self.m.info, self.m.data), self.R
        a = np.array([R.uniform(-1, 41) for _ in range(300)])
        b = a + np.array([R.uniform(-.3, 1.5) for _ in a])
        for x, p, q in zip(s.talks(a, b), a, b):
            self.assertAlmostEqual(x, s.talking(p, q), places=9)
            slow = sum(max(0, min(w[1], q) - max(w[0], p)) for w in self.m.data["words"]) if q > p else 0
            self.assertAlmostEqual(x, slow, places=9)
        for at in (0.02, 1.3, 20.0, 39.9):
            to = at + np.array([[-.9, -.31, -.004], [.0, .27, 1.3]])
            for x, t in zip(s.peaks(at, to).flat, to.flat):
                self.assertEqual(float(x), s.peak(min(at, t), max(at, t)))

    def test_same_plan(self):
        m, R, seams = self.m, self.R, plan.Seams(self.m.folder, self.m.info, self.m.data)
        for _ in range(25):
            s = app.fresh_settings()
            s["scenes"] = {c: R.randint(0, 4) for c in catalog.SCENES}
            s["picks"] = {x["id"]: R.choice(plan.WAYS) for x in R.sample(self.found, 4)}
            s["mine"] = [{"id": "m", "way": R.choice(["cut", "mute"]), "a": a, "b": a + 2} for a in [R.uniform(0, 36)]]
            args = m.folder, m.info, m.data, self.found, s
            self.assertEqual(json.dumps(plan.make(*args, seams)), json.dumps(plan.make(*args)))


if __name__ == "__main__":
    unittest.main()
