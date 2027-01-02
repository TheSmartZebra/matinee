"""Pieces of one scene become one find, and a person's choices stay with what they were made about."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from matinee import catalog, finds, look, plan, scan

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

    def test_a_scene_that_went_on(self):
        gap = piece(79, 84, "passion")   # over the change of place at second 80, but marked all the way
        self.assertEqual([(x["what"], x["a"] // F, x["b"] // F) for x in self.join(piece(70, 79), piece(84, 90), gap)], [("nudity", 70, 90), ("passion", 79, 84)])
        self.assertEqual(len(self.join(piece(70, 79), piece(84, 90))), 2)
        self.assertEqual(len(self.join(piece(70, 79), piece(84, 90), {**gap, "note": plan.CLEARED})), 3)

    def test_kinds_of_one_scene_are_tied(self):
        found = [{**x, "id": name(x)} for x in (piece(10, 30, strength=3), piece(12, 15, "sex"), piece(20, 28, "revealing"), piece(30, 35, "passion"), piece(11, 20, "fighting"))]
        self.assertEqual([x.get("scene") for x in finds.scenes(found, plan.CLEARED)], [name(found[0])] * 3 + [None, None])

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

    def test_vague_wordings(self):
        for c, texts in scan.VAGUE.items():
            self.assertTrue(set(texts) < set(catalog.SCENES[c][3]))   # never the only ones
        say = lambda texts: np.array([axis(t) for t in texts])
        every, seen = {}, np.zeros((3, 400), np.float32)
        def axis(t):
            plain = t.removeprefix("a photo of ").removeprefix("a movie scene showing ")
            return np.eye(400)[every.setdefault(plain, len(every))]
        with mock.patch.object(scan.models, "read", say):
            scan.picture_scores(seen)   # every wording gets its own direction
            seen[0, every["a person undressing"]] = 1
            seen[1, every["a person using drugs"]] = 1
            seen[2, every["a syringe"]] = 1
            doubts = {}
            got = scan.picture_scores(seen, (), doubts)
        self.assertLess(got["passion"][0], .97)           # held back: nothing else about it fits
        self.assertGreater(got["drugs"][1], .97)          # kept, as unsure
        self.assertLess(doubts["drugs"][1], look.FLOORS["drugs"][0])
        self.assertGreater(doubts["drugs"][2], .97)

    def test_certainty_is_one_scale(self):
        for c in ("nudity", "weapons", "kissing"):
            low, mild, strong = look.FLOORS[c]
            self.assertEqual([look.certainty(c, x) for x in (low, mild, strong)], [.3, .5, .8])
        self.assertLess(look.certainty("nudity", .99, unsure=True), .3)
        self.assertTrue(0 < look.certainty("nudity", .7, old=True) < 1)   # the old bars are two the same


class Renew(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.at = scan.Folder(Path(self.tmp.name))
        self.old, self.new = [{"frames": [0, 9], "scores": {"sex": .9}}], [{"frames": [0, 9], "scores": {}}]

    def tearDown(self):
        self.tmp.cleanup()

    def renew(self, new=None, **data):
        with mock.patch.object(scan, "quick_findings", lambda *a: self.new if new is None else new):
            return scan.renew(self.at, {}, {"look": scan.MODEL, **data}, self.old)

    def test_older_scans_are_judged_again_once(self):
        self.assertEqual(self.renew(), self.new)
        self.assertEqual(self.at.read("scan.json")["wording"], scan.WORDING)
        self.assertEqual(self.renew(wording=scan.WORDING), self.old)

    def test_left_as_it_is(self):
        self.assertEqual(self.renew(look=1), self.old)                                  # another picture model
        self.assertEqual(self.renew([{"frames": [0, 8], "scores": {}}]), self.old)      # review answers would no longer fit
        self.at.write("settings.json", {"picks": {"a": "keep"}})
        self.assertEqual(self.renew(), self.old)                                        # choices nobody noted down yet
        self.at.write("marks.json", {"a": {}})
        self.assertEqual(self.renew(), self.new)


if __name__ == "__main__":
    unittest.main()
