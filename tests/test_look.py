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

    def test_choices_of_the_first_version_find_their_scene(self):
        """The helper's finding grows when stills it never saw join in, and with it its number."""
        with tempfile.TemporaryDirectory() as d:
            folder = scan.Folder(Path(d))
            folder.write("review.json", {"0": {"about": "a fight", "found": [{"what": "blood", "strength": 3, "stills": [1, 2], "why": "a wound"}], "shown": [1, 2]}})
            data = {"look": 1, "every": 12, "shots": [[0, 96], [96, 192]], "flashes": [], "bangs": [], "found_words": [], "frames": 192}
            quick = [{"frames": [0, 192], "stills": [0, 16], "scores": {"blood": 1.0}, "where": {"blood": [9, 10]}, "sounds": []}]
            args = folder, {"fps": [24, 1]}, data, quick
            was, now = plan.findings(*args, first=True), plan.findings(*args)
            self.assertEqual([(x["a"], x["b"]) for x in was], [(0, 96)])
            self.assertEqual(len(now), 2)
            picks = {was[0]["id"]: "keep"}
            found, new, _ = plan.carry(now, picks, plan.notes(was, picks), 24)
            self.assertEqual([new.get(x["id"]) for x in found if x["a"] == 0], ["keep"])
            self.assertEqual([new.get(x["id"]) for x in found if x["a"] == 96], [None])

    def test_the_same_shots_are_listed_once(self):
        answer = {"0": {"about": "a fight", "found": [{"what": "blood", "strength": 2, "stills": [1, 2], "why": "a wound"}], "shown": [1, 2]}}
        got = self.findings("blood", 1.0, answer, shots=[[0, 192]])
        self.assertEqual([(x["strength"], x["a"], x["b"]) for x in got], [(3, 0, 192)])

    def test_helper_still_decides(self):
        answer = {"0": {"about": "a red car", "found": [], "shown": [1, 5, 9, 10]}}
        self.assertEqual(self.findings("peril", 1.0, answer), [])
        self.assertEqual(self.findings("blood", look.FLOORS["blood"][2] - 0.01, answer), [])
        answer["0"]["shown"] = [1, 5]   # it never saw the marked stills, so it can't have cleared them
        self.assertEqual([(x["strength"], x["note"]) for x in self.findings("blood", 1.0, answer)], [(3, "")])

    def test_helper_cannot_clear_a_sure_grave_scene(self):
        """Second looks miss some of them, so it stays in the list, as mild and with the reason."""
        answer = {"0": {"about": "a red car", "found": [], "shown": [1, 5, 9, 10]}}
        for what in plan.GRAVE:
            self.assertEqual([(x["strength"], x["note"], x["by"], x["a"], x["b"]) for x in self.findings(what, 1.0, answer)], [(2, plan.CLEARED, "quick look", 96, 192)])
        old = {"look": 1}   # a scan of version 0.1.0: strong from 0.85 on
        self.assertEqual([x["strength"] for x in self.findings("blood", 0.86, answer, **old)], [2])
        self.assertEqual(self.findings("blood", 0.84, answer, **old), [])
        answer["0"]["found"] = [{"what": "blood", "strength": 1, "stills": [2], "why": "a scratch"}]   # it did see some, so its word counts
        self.assertEqual([(x["strength"], x["by"]) for x in self.findings("blood", 1.0, answer)], [(1, "review")])

    def test_helper_sees_the_marked_stills(self):
        beat = {"stills": [0, 40], "scores": {"weapons": look.floor("weapons")}, "where": {"weapons": [23]}}
        self.assertIn(23, judge.choose(beat))
        beat["scores"]["weapons"] = 0.6   # an old scan's levels are its own
        self.assertIn(23, judge.choose(beat))
        self.assertEqual(judge.choose(beat, old=True), judge.evenly(list(range(40))))


if __name__ == "__main__":
    unittest.main()
