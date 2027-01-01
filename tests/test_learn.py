"""Learning from choices: it asks only when it is sure, never acts by itself, and forgets when told."""
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from matinee import learn, media
from tests.test_edit import settings


def film(id, *found):
    xs = [{"id": f"{id}{i}", "kind": k, "what": w, "strength": s, "by": "review"} for i, (k, w, s) in enumerate(found)]
    return types.SimpleNamespace(id=id, found=xs, edit=lambda: None)


FIGHT, HARD, DAMN = ("scene", "fighting", 2), ("scene", "fighting", 3), ("word", "mild", 0)


class Learning(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        p = mock.patch.object(media, "ROOT", Path(d.name))
        p.start()
        self.addCleanup(p.stop)
        self.on = True
        self.learn = learn.Learn(lambda: self.on)
        self.now = settings(scenes={"fighting": 3}, words={"mild": True})

    def choose(self, id, thing, n, way):
        m = film(id, *[thing] * n)
        self.learn.note(m, {x["id"]: way for x in m.found})

    def test_asks_when_sure(self):
        self.choose("a", FIGHT, 7, "keep")
        self.assertIsNone(self.learn.suggest(self.now))
        self.choose("b", FIGHT, 2, "keep")
        s = self.learn.suggest(self.now)
        self.assertEqual((s["what"], s["way"], s["times"], s["films"], s["change"]), ("fighting", "keep", 9, 2, {"scenes": {"fighting": 2}}))
        self.assertEqual(self.learn.start(self.now), self.now)   # nothing changes without a yes
        new = self.learn.answer(self.now, True)
        self.assertEqual((new["scenes"]["fighting"], new["preset"]), (2, "custom"))
        self.assertEqual(self.learn.start(self.now)["scenes"]["fighting"], 2)
        self.assertIsNone(self.learn.suggest(new))

    def test_one_film_or_mixed_choices_are_not_enough(self):
        self.choose("a", FIGHT, 30, "keep")
        self.assertIsNone(self.learn.suggest(self.now))
        self.choose("b", FIGHT, 6, "remove")
        self.assertIsNone(self.learn.suggest(self.now))

    def test_another_way_is_neither_keep_nor_remove(self):
        self.choose("a", FIGHT, 9, "keep")
        self.choose("b", FIGHT, 9, "blur")
        self.assertIsNone(self.learn.suggest(self.now))

    def test_no_is_an_answer(self):
        self.choose("a", DAMN, 5, "keep")
        self.choose("b", DAMN, 5, "keep")
        self.assertEqual(self.learn.suggest(self.now)["change"], {"words": {"mild": False}})
        self.assertIsNone(self.learn.answer(self.now, False))
        self.choose("c", DAMN, 7, "keep")
        self.assertIsNone(self.learn.suggest(self.now))
        self.choose("d", DAMN, 1, "keep")
        self.assertIsNotNone(self.learn.suggest(self.now))

    def test_stricter_and_what_speaks_against_it(self):
        for id in "ab":
            self.choose(id, FIGHT, 5, "remove")
        self.assertIsNone(self.learn.suggest(self.now))   # that is the rule already
        loose = settings(scenes={"fighting": 1})
        self.assertEqual(self.learn.suggest(loose)["change"], {"scenes": {"fighting": 3}})
        self.choose("c", HARD, 4, "keep")
        self.assertIsNone(self.learn.suggest(loose))

    def test_taking_back_forgetting_and_off(self):
        self.choose("a", FIGHT, 8, "keep")
        self.choose("b", FIGHT, 8, "keep")
        self.choose("b", FIGHT, 8, None)
        self.assertEqual(self.learn.count(), 8)
        self.choose("b", ("scene", "custom:clowns", 3), 1, "keep")
        self.assertEqual(self.learn.count(), 8)
        self.learn.drop("a")
        self.assertEqual(self.learn.count(), 0)
        self.on = False
        self.choose("a", FIGHT, 20, "keep")
        self.assertEqual(self.learn.count(), 0)
        self.learn.forget()
        (media.ROOT / "learn.json").write_text("[]")
        self.assertEqual(self.learn.start(self.now), self.now)


if __name__ == "__main__":
    unittest.main()
