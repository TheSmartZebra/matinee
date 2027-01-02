"""Pieces of one scene become one find, and a person's choices stay with what they were made about."""
import tempfile
import unittest
from pathlib import Path

import numpy as np

from matinee import finds, plan, scan

F, EVERY = 24, 12


def name(x):
    return f"{x['what']}{x['a']}-{x['b']}"


def piece(a, b, what="nudity", strength=2, **k):
    """From second a to second b."""
    return {"kind": "scene", "what": what, "strength": strength, "a": a * F, "b": b * F, "note": "", "by": "quick look", "sure": .7, **k}


class Join(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.at = scan.Folder(Path(self.tmp.name))
        r = np.random.default_rng(3)
        rooms = r.normal(size=(40, 32))   # a new place every 40 seconds
        vecs = rooms[np.arange(3200) // 80 % 40] + r.normal(size=(3200, 32)) * .4
        np.savez(self.at / "scores.npz", vecs=vecs.astype(np.float16))

    def tearDown(self):
        self.tmp.cleanup()

    def join(self, *found):
        return finds.join(list(found), self.at, EVERY, F, name, plan.CLEARED)

    def spans(self, *found):
        return [(x["a"] // F, x["b"] // F) for x in self.join(*found)]

    def test_one_scene(self):
        six = [piece(a, a + 3, strength=1 + a % 3) for a in range(41, 77, 6)]
        got = self.join(*six)
        self.assertEqual([(x["a"] // F, x["b"] // F, x["strength"], len(x["parts"])) for x in got], [(41, 74, 3, 6)])

    def test_another_place_another_find(self):
        self.assertEqual(self.spans(piece(74, 79), piece(81, 86)), [(74, 79), (81, 86)])

    def test_long_gaps_and_little_finds_stay_apart(self):
        self.assertEqual(len(self.spans(piece(41, 50), piece(66, 75))), 2)    # 16 seconds
        self.assertEqual(len(self.spans(piece(41, 42), piece(50, 51))), 2)    # eight harmless seconds for two
        self.assertEqual(len(self.spans(piece(41, 47), piece(55, 60))), 1)

    def test_what_stays_apart(self):
        self.assertEqual(len(self.join(piece(41, 50, "fighting", 2), piece(52, 60, "fighting", 3))), 2)
        self.assertEqual(len(self.join(piece(41, 50, "fighting", 2), piece(52, 60, "fighting", 2))), 1)
        self.assertEqual(len(self.join(piece(41, 50), piece(52, 60, note=plan.CLEARED))), 2)
        self.assertEqual(len(self.join(piece(41, 50, by="measured"), piece(52, 60, by="measured"))), 2)
        self.assertEqual(len(self.join(piece(41, 50), piece(52, 60, "sex"))), 2)

    def carried(self, ways, marks=None):
        parts = [piece(a, a + 5) for a in (41, 48, 55)]
        found = [{**x, "id": name(x), "name": "Nudity"} for x in self.join(*parts)]
        picks = {name(parts[i]): w for i, w in ways.items()}
        marks = {name(parts[i]): {**parts[i], "id": name(parts[i]), "name": "Nudity"} for i in ways} if marks is None else marks
        return plan.carry(found, picks, marks, F)

    def test_choices_stay_attached(self):
        found, picks, _ = self.carried({1: "keep"})
        self.assertEqual([(x["a"] // F, picks.get(x["id"])) for x in found], [(41, None), (48, "keep"), (55, None)])
        found, picks, marks = self.carried({0: "keep", 1: "keep", 2: "keep"})
        self.assertEqual([picks.get(x["id"]) for x in found], ["keep"])
        again = plan.carry(found, picks, marks, F)   # the next time it is opened
        self.assertEqual(again[1], picks)
        found, picks, _ = self.carried({0: "remove", 2: "keep"})
        self.assertEqual([picks.get(x["id"]) for x in found], ["remove", None, "keep"])
        found, picks, _ = self.carried({})
        self.assertEqual((len(found), picks), (1, {}))

    def test_a_choice_about_the_whole(self):
        found = [{**x, "id": name(x), "name": "Nudity"} for x in self.join(piece(41, 46), piece(48, 53))]
        got, picks, _ = plan.carry(found, {found[0]["id"]: "keep"}, {}, F)
        self.assertEqual((len(got), picks), (1, {found[0]["id"]: "keep"}))


class Mistaken(unittest.TestCase):
    def test_lists(self):
        for c in scan.MISTAKEN:
            self.assertIn(c, finds.BODY)
        self.assertEqual(set(scan.MISTAKEN), finds.BODY)


if __name__ == "__main__":
    unittest.main()
