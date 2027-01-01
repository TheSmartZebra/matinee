"""“My child is scared of…”: off it changes nothing, on it finds its own kinds. Made-up scans with known answers."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from matinee import app, catalog, fears, plan, scan

INFO = {"fps": "24/1", "color": {}}


def spoken(text, at=5.0):
    return [[at + i * .3, at + i * .3 + .25, w, .9] for i, w in enumerate(text.split())]


class Said(unittest.TestCase):
    def places(self, fear, text):
        return [x[2] for x in fears.said(spoken(text), [], fear)]

    def test_loss(self):
        for t in ("No, my brother is dead.", "Your mother has just died", "He killed my father!", "I lost both my parents", "Mommy, please don't leave me", "Don't die!", "after her husband died", "my father’s grave"):
            with self.subTest(t):
                self.assertTrue(self.places("loss", t))
        for t in ("My mother is dead tired", "I lost my mother's keys", "His father is a doctor", "The battery died", "My dad is home", "Don't go in there"):
            with self.subTest(t):
                self.assertFalse(self.places("loss", t))

    def test_lost(self):
        for t in ("Where is my mommy?", "I want my mom", "I think we're lost!", "I can't find my son", "They left me all alone", "a missing child", "Please don't leave me"):
            with self.subTest(t):
                self.assertTrue(self.places("lost", t))
        for t in ("Leave me alone!", "I'm lost in thought", "I'm lost for words", "Where is my hat?", "We lost the game"):
            with self.subTest(t):
                self.assertFalse(self.places("lost", t))

    def test_animal(self):
        for t in ("The dog is dead", "They shot my horse", "Your poor cat has died"):
            with self.subTest(t):
                self.assertTrue(self.places("animal", t))
        for t in ("The dog is asleep", "I shot the sheriff", "It's raining cats and dogs", "My cat is dead tired"):
            with self.subTest(t):
                self.assertFalse(self.places("animal", t))

    def test_a_pause_ends_a_phrase_and_subtitles_count_once(self):
        self.assertFalse(fears.said(spoken("my brother") + spoken("is dead", 9), [], "loss"))
        self.assertEqual(len(fears.said(spoken("my brother is dead"), [[4.5, 7, "My <i>brother</i> is dead."]], "loss")), 1)
        self.assertEqual(len(fears.said([], [[4.5, 7, "My brother\nis dead."]], "loss")), 1)


class Found(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.at = scan.Folder(Path(self.tmp.name))
        n = 24 * 60
        keep = np.full((n, 9, 16, 3), 120, np.uint8)
        keep[24 * 20:24 * 35] = 8       # fifteen dark seconds
        keep[24 * 45:24 * 50] = 8       # five: too short
        keep[:, :1] = keep[:, -1:] = 0  # black bars
        np.save(self.at / "keep.npy", keep)
        np.savez(self.at / "scores.npz", vecs=np.zeros((120, 4), np.float16), sounds=np.zeros((24, 527), np.float16), env=np.full(6000, -30, np.float16))
        self.data = {"every": 12, "frames": n, "stills": 120, "shots": [[i * 120, i * 120 + 120] for i in range(12)], "words": spoken("my brother is dead", 40), "cues": [], "found_words": [], "strobes": [], "flashes": [], "bangs": []}

    def tearDown(self):
        self.tmp.cleanup()

    def find(self, on, p=None):
        vec = lambda texts: np.ones((len(texts), 4), np.float32) if "a dark room" in texts else np.zeros((len(texts), 4), np.float32)
        with mock.patch.object(fears, "_toward", vec), mock.patch.object(fears, "chances", lambda v, k: p if p is not None else np.zeros(120)), mock.patch.object(fears.media, "fps", lambda i: 24):
            return fears.find(self.at, INFO, self.data, on)

    def test_dark(self):
        r = self.find(["dark"])
        self.assertEqual(len(r), 1)
        self.assertAlmostEqual(r[0]["a"] / 24, 20, delta=1.5)
        self.assertAlmostEqual(r[0]["b"] / 24, 35, delta=1.5)

    def test_pictures(self):
        p = np.zeros(120)
        p[30:32] = .8    # two in a row
        p[70] = .8       # one odd picture
        p[100] = .95     # one, but very sure
        r = self.find(["spiders"], p)
        self.assertEqual([(x["a"], x["b"]) for x in r], [(360, 480), (1200, 1320)])
        self.assertEqual({x["what"] for x in r}, {"fear:spiders"})

    def test_nothing_without_a_tick(self):
        with mock.patch.object(np, "load", side_effect=AssertionError("nothing may be read")):
            self.assertEqual(fears.find(self.at, INFO, self.data, []), [])
            self.assertEqual(fears.find(self.at, INFO, self.data, ["loud", "blood", "unknown"]), [])

    def test_wanted(self):
        s = app.fresh_settings()
        s["scenes"] = {c: 0 for c in catalog.SCENES}
        x = {"id": "1", "kind": "scene", "what": "blood", "strength": 3}
        self.assertFalse(plan.wanted(x, s))
        self.assertTrue(plan.wanted(x, {**s, "fears": ["blood"]}))
        self.assertFalse(plan.wanted({**x, "strength": 2}, {**s, "fears": ["blood"]}))
        self.assertTrue(plan.wanted({**x, "strength": 1}, {**s, "scenes": {**s["scenes"], "blood": 4}, "fears": ["blood"]}))   # never less strict than the slider
        own = {**x, "what": "fear:spiders"}
        self.assertFalse(plan.wanted(own, s))
        self.assertTrue(plan.wanted(own, {**s, "fears": ["spiders"]}))
        self.assertFalse(plan.wanted(own, {**s, "fears": ["spiders"], "picks": {"1": "keep"}}))


class Settings(unittest.TestCase):
    def test_old_settings_keep_their_meaning(self):
        old = {k: v for k, v in app.fresh_settings().items() if k not in ("fears", "flash_way")}
        new = app.check_settings(old)
        self.assertEqual(new["fears"], [])
        self.assertEqual({k: new[k] for k in old}, old)
        self.assertEqual(app.check_settings({**old, "fears": ["snakes", "nonsense", "fire"]})["fears"], ["snakes", "fire"])

    def test_list(self):
        for id, (name, hint, kinds, rough) in fears.FEARS.items():
            self.assertTrue(set(kinds) <= set(catalog.SCENES))
            self.assertTrue(kinds or id in fears.PICTURES or id in fears.SAID or id == "dark", id)


if __name__ == "__main__":
    unittest.main()
