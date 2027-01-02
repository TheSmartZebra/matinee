"""Pieces of one scene become one find, and a person's choices stay with what they were made about."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from matinee import catalog, finds, look, plan, scan, wrong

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

    def quick(self, margins, sound=None):
        """What the fast look says of fighting in one stretch of four pictures that stand out this far."""
        chances = look.chance("fighting", np.array(margins))
        def scores(vecs, custom, doubts):
            doubts["fighting"] = np.where(np.array(margins) < look.SURE["fighting"], 0, chances)
            return {"fighting": chances}
        names = sorted({"Grunt", *(s for v in catalog.SCENES.values() for s in v[4])})   # the sound model's own list isn't needed for this
        with tempfile.TemporaryDirectory() as d, mock.patch.object(scan, "picture_scores", scores), mock.patch.object(scan.models, "labels", lambda: names):
            at = scan.Folder(Path(d))
            sounds = np.zeros((1, len(names)), np.float32)
            if sound:
                sounds[0, names.index(sound)] = 0.4
            np.savez(at / "scores.npz", vecs=np.zeros((4, 8)), sounds=sounds)
            q = scan.quick_findings(at, {"fps": [24, 1]}, {"every": 12, "shots": [[0, 48]], "stills": 4})[0]
        return q["scores"].get("fighting", 0) >= look.floor("fighting"), "fighting" in q.get("unsure", ())

    def test_a_second_sign(self):
        low, sure = look.MARGINS["fighting"][0], look.SURE["fighting"]
        self.assertEqual(self.quick([low + .001] * 4), (True, True))
        self.assertEqual(self.quick([0, 0, sure + .001, sure + .001]), (True, False))
        self.assertEqual(self.quick([low + .001] * 4, "Grunt"), (True, False))
        self.assertEqual(self.quick([0] * 4), (False, False))

    def test_sure_is_above_found(self):
        for c, sure in look.SURE.items():
            self.assertGreater(sure, look.MARGINS[c][0])

    def test_certainty_is_one_scale(self):
        for c in ("nudity", "weapons", "kissing"):
            low, mild, strong = look.FLOORS[c]
            self.assertEqual([look.certainty(c, x) for x in (low, mild, strong)], [.3, .5, .8])
        self.assertLess(look.certainty("nudity", .99, unsure=True), .3)
        self.assertTrue(0 < look.certainty("nudity", .7, old=True) < 1)   # the old bars are two the same


class Renew(unittest.TestCase):
    """A film from an older version keeps its finds until someone asks for more; this tells when that can be offered."""
    def test_older(self):
        self.assertTrue(scan.older({"look": scan.MODEL}))
        self.assertFalse(scan.older({"look": scan.MODEL, "wording": scan.WORDING}))
        self.assertFalse(scan.older({"look": 1}))   # another picture model: what it kept can't be read any more

    def test_stretches_that_moved(self):   # the second look's answers would no longer fit
        with mock.patch.object(scan, "quick_findings", lambda *a: [{"frames": [0, 8], "scores": {}}]), self.assertRaises(RuntimeError):
            scan.renewed(None, {}, {}, [{"frames": [0, 9], "scores": {}}])

    def test_own_descriptions_change_nothing_else(self):
        old = [{"frames": [0, 9], "scores": {"sex": .9, "custom:dog": .8}, "where": {"sex": [1], "custom:dog": [2]}}]
        with mock.patch.object(scan, "quick_findings", lambda *a: [{"frames": [0, 9], "scores": {"sex": .1, "custom:cat": .7}, "where": {"custom:cat": [3]}}]):
            self.assertEqual(scan.described(None, {}, {}, old, ["cat"]), [{"frames": [0, 9], "scores": {"sex": .9, "custom:cat": .7}, "where": {"sex": [1], "custom:cat": [3]}}])
        self.assertEqual(scan.described(None, {}, {}, old, [])[0]["scores"], {"sex": .9})


class Choices(unittest.TestCase):
    """What a person decided stays when a film is judged again."""
    def find(self, id, a, b, what="drugs", **k):
        return {"id": id, "kind": "scene", "what": what, "a": a, "b": b, "strength": 2, "note": "", "by": "quick look", "sure": 0.5, "name": what, **k}

    def after(self, found, old, way, anew=True):
        return plan.carry(found, {old["id"]: way}, {old["id"]: old}, 24, anew)

    def test_a_longer_scene_leaves_the_kept_part_alone(self):
        for way in ("keep", "blur", "mute"):
            found, picks, marks = self.after([self.find("n", 0, 1000)], self.find("o", 300, 400), way)
            self.assertEqual([(x["a"], x["b"], picks.get(x["id"])) for x in found], [(0, 300, None), (300, 400, way), (400, 1000, None)])
            again = plan.carry([self.find("n", 0, 1000)], picks, marks, 24)
            self.assertEqual(again, (found, picks, marks))

    def test_two_kept_parts_of_one_scene(self):
        old = [self.find("o1", 100, 200), self.find("o2", 600, 700)]
        found, picks, marks = plan.carry([self.find("n", 0, 1000)], {x["id"]: "keep" for x in old}, {x["id"]: x for x in old}, 24, True)
        self.assertEqual([(x["a"], x["b"]) for x in found], [(0, 100), (100, 200), (200, 600), (600, 700), (700, 1000)])
        self.assertEqual(len({x["id"] for x in found}), 5)   # a choice about one piece must not count for another
        again = plan.carry([self.find("n", 0, 1000)], picks, marks, 24)
        self.assertEqual(again, (found, picks, marks))
        for k in (0, 2, 4):
            one = {**picks, found[k]["id"]: "keep"}
            f2, p2, _ = plan.carry([self.find("n", 0, 1000)], one, {**marks, found[k]["id"]: found[k]}, 24)
            self.assertEqual([(x["a"], x["b"], p2.get(x["id"])) for x in f2], [(x["a"], x["b"], one.get(x["id"])) for x in found])

    def test_new_finds_in_a_decided_stretch(self):
        old, more = self.find("o", 0, 400), self.find("x", 100, 200, strength=1)
        self.assertEqual(self.after([old, more], old, "keep")[1], {"o": "keep", "x": "keep"})
        self.assertEqual(self.after([old, more], old, "keep", False)[1], {"o": "keep"})   # only right after judging again

    def test_a_choice_that_reaches_past_a_joined_find(self):
        parts = [self.find("p", 0, 200), self.find("q", 210, 300)]
        found = [self.find("j", 0, 300, parts=parts), self.find("k", 320, 500)]
        self.assertEqual(self.after(found, self.find("o", 0, 500), "keep")[1], {"j": "keep", "k": "keep"})

    def test_all_that_was_removed_stays_removed(self):
        for new in ([self.find("n", 100, 400)], [self.find("n", 50, 200), self.find("p", 300, 450)], [self.find("n", 40, 90)], []):
            found, picks, marks = self.after(new, self.find("o", 0, 500), "remove")
            cut = [(x["a"], x["b"]) for x in found if picks.get(x["id"]) == "remove"]
            self.assertEqual(finds.uncovered(0, 500, cut), 0)
            self.assertEqual(plan.carry([dict(x) for x in new], picks, marks, 24), (found, picks, marks))   # and the next time the film is opened

    def test_two_choices_that_overlap_both_count(self):
        old = {"c": self.find("c", 0, 500), "b": self.find("b", 200, 500)}
        for one, two in (("calm", "blur"), ("mute", "blur"), ("calm", "remove"), ("remove", "keep"), ("remove", "calm")):
            found, picks, marks = plan.carry([self.find("n", 200, 500)], {"c": one, "b": two}, old, 24, True)
            self.assertEqual(finds.uncovered(0, 500, [(x["a"], x["b"]) for x in found if picks.get(x["id"]) in (one, "remove")]), 0, (one, two))
            if two != "keep":
                self.assertEqual(finds.uncovered(200, 500, [(x["a"], x["b"]) for x in found if picks.get(x["id"]) in (two, "remove")]), 0, (one, two))

    def test_what_is_gone(self):
        self.assertEqual(self.after([], self.find("o", 0, 100), "remove")[0][0]["by"], "you")
        self.assertEqual(self.after([], self.find("o", 0, 100), "keep")[:2], ([], {"o": "keep"}))

    def test_not_right_is_known_again(self):
        noted = {"id": "o", "kind": "scene", "what": "drugs", "at": 10.0, "long": 20.0}
        same = lambda x: wrong._same(noted, x, 24)
        self.assertTrue(same(self.find("o", 0, 1)) and same(self.find("n", 300, 700)))
        self.assertFalse(same(self.find("n", 300, 700, "alcohol")) or same(self.find("n", 0, 2400)) or same(self.find("n", 800, 900)))


if __name__ == "__main__":
    unittest.main()
