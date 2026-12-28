"""The levels at which the fast look counts, and what the edit makes of them."""
import tempfile
import unittest
from pathlib import Path

from matinee import catalog, judge, look, plan, scan


class Levels(unittest.TestCase):
    def test_table(self):
        for what, levels in look.FLOORS.items():
            self.assertIn(what, catalog.SCENES)
            self.assertEqual(len(levels), 3)
            self.assertEqual(sorted(levels), list(levels), what)
            self.assertTrue(0.35 <= levels[0] and levels[2] <= 1, what)   # the quick look marks no stills below 0.35

    def test_strength(self):
        for what in (*look.FLOORS, "custom:clowns", "something new"):
            hint, mild, strong = look.FLOORS.get(what, look.OTHER)
            self.assertEqual(look.floor(what), hint)
            self.assertEqual(look.strength(what, hint - 0.01), 0)
            self.assertGreaterEqual(look.strength(what, hint), 1)
            self.assertGreaterEqual(look.strength(what, mild), 2)
            self.assertEqual(look.strength(what, strong), 3)

    def findings(self, what, chance, review=None, **more):
        with tempfile.TemporaryDirectory() as d:
            folder = scan.Folder(Path(d))
            if review:
                folder.write("review.json", review)
            data = {"look": look.MODEL, "every": 12, "shots": [[0, 96], [96, 192]], "flashes": [], "bangs": [], "found_words": [], "frames": 192, **more}
            quick = [{"frames": [0, 192], "stills": [0, 16], "scores": {what: chance}, "where": {what: [9, 10]}, "sounds": []}]
            return plan.findings(folder, {"fps": [24, 1]}, data, quick)

    def test_plan_uses_the_table(self):
        hint, mild, strong = look.FLOORS["blood"]
        self.assertEqual(self.findings("blood", hint - 0.01), [])
        got = self.findings("blood", strong)
        self.assertEqual([(x["what"], x["strength"], x["a"], x["b"]) for x in got], [("blood", 3, 96, 192)])

    def test_an_old_scan_keeps_its_own_levels(self):
        """Its scores come from another picture model."""
        self.assertEqual(self.findings("peril", 0.7), [])
        for made in ({"look": 1}, {"look": 0}):
            self.assertEqual([x["strength"] for x in self.findings("peril", 0.7, **made)], [2])
            self.assertEqual(self.findings("blood", 0.6, **made), [])
        self.assertTrue(look.old({}))
        self.assertFalse(look.old({"look": look.MODEL}))

    def test_helper_still_decides(self):
        answer = {"0": {"about": "a red car", "found": [], "shown": [1, 5, 9, 10]}}
        self.assertEqual(self.findings("blood", 1.0, answer), [])
        answer["0"]["shown"] = [1, 5]   # it never saw the marked stills, so it can't have cleared them
        self.assertEqual(len(self.findings("blood", 1.0, answer)), 1)

    def test_helper_sees_the_marked_stills(self):
        beat = {"stills": [0, 40], "scores": {"weapons": look.floor("weapons")}, "where": {"weapons": [23]}}
        self.assertIn(23, judge.choose(beat))


if __name__ == "__main__":
    unittest.main()
