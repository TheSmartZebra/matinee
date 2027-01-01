"""Gaps in the story and the advice about age: plain arithmetic, no film needed."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from matinee import plan, story

F = 10


def cut(i, a, b, ids=()):
    return {"id": i, "a": a * F, "b": b * F, "ids": list(ids)}


def film(cuts, secs=6000):
    return {"cuts": cuts, "total": secs, "keep": secs - sum(c["b"] - c["a"] for c in cuts) / F}


class Gaps(unittest.TestCase):
    def test_scraps_between_cuts_join_them(self):
        g = story.gaps(film([cut("a", 100, 130), cut("b", 135, 165), cut("c", 300, 310)]), F)
        self.assertEqual([(x[0], x[1], x[2], len(x[3])) for x in g], [(100, 165, 60, 2), (300, 310, 10, 1)])

    def test_only_long_gaps_longest_first(self):
        data = {"words": [[110, 110.5, "gone"]], "frames": 6000 * F, "cues": []}
        c = story.cards(data, film([cut("a", 100, 150), cut("b", 300, 310), cut("c", 500, 600)]), F)
        self.assertEqual([x["cuts"] for x in c], [["c"], ["a"]])


class Advice(unittest.TestCase):
    def measure(self, **k):
        return {"stays": 0.4, "strong": 0.0, "parts": 0, "grim": 0, "grim_hour": 0, "grim_parts": 0, "cuts": 20, "pieces": 21, "examples": [], "line": "", **k}

    def test_much_mild_is_not_too_mature(self):
        self.assertEqual(story.advice(self.measure(), "Age 3", {"words": {}})[0], 1)

    def test_strong_all_through(self):
        self.assertEqual(story.advice(self.measure(strong=0.1, parts=7), "Age 3", {"words": {}})[0], 2)

    def test_one_strong_scene_is_not_enough(self):
        self.assertEqual(story.advice(self.measure(strong=0.1, parts=2), "Age 3", {"words": {}})[0], 1)

    def test_quiet_when_most_stays(self):
        self.assertEqual(story.advice(self.measure(stays=0.9, strong=0.1, parts=9), "Age 13", {"words": {}})[0], 0)

    def test_never_an_approval_and_never_a_barrier(self):
        for m in (self.measure(), self.measure(strong=0.1, parts=7, examples=[("Blood", 61.0)]), self.measure(grim=40, grim_hour=40, grim_parts=9)):
            for name in ("Age 6", ""):
                _, head, text = story.advice(m, name, {"words": {"threat": True}})
                self.assertNotIn("for  ", head + " ")
                self.assertTrue(any("go ahead" in t for t in text) and any("read about it" in t for t in text), text)

    def test_lost_lines_hide_removed_words(self):
        said = [[110 + i * 0.3, 110.2 + i * 0.3, w] for i, w in enumerate("Show the damn treasure map to Captain Hook.".split())] + [[120 + i * 0.3, 120.2 + i * 0.3, w] for i, w in enumerate("Nobody finds the silver bridge.".split())]
        data, p = {"words": said, "cues": [], "frames": 6000 * F}, film([cut("a", 100, 150)])
        line = lambda s: story.say(story.cards(data, p, F, story.removed(s))[0])
        self.assertIn("damn", line({"words": {"mild": False}}))
        for s in ({"words": {"mild": True}}, {"words": {}, "own_words": ["treasure map"]}):
            self.assertNotIn("treasure", line(s)); self.assertIn("silver bridge", line(s))


if __name__ == "__main__":
    unittest.main()
