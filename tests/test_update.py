"""Nothing a person did in an older version is lost or changed by a newer one, and what is only on trial stays off."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from matinee import app, catalog, learn, plan, wrong
from tests.test_edit import film, ready

OLD_WORDS = {w: w != "gentle" for w in catalog.WORDS}
SCENES = {c: catalog.PRESETS["little"]["scenes"][c] for c in catalog.SCENES}
V0_1_1 = {"preset": "custom", "scenes": {**SCENES, "fighting": 1}, "words": OLD_WORDS, "own_words": ["clown"], "own_scenes": [], "picks": {}, "mine": [{"id": "m1", "way": "cut", "a": 5.0, "b": 8.5}], "word_way": "lift", "quality": "good"}
V1_0 = {**V0_1_1, "fears": ["animal"], "boxes": [], "lines": [], "phrase_way": "half", "flash_way": "soften"}


class Update(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.t = t = Path(d.name)
        for p in (mock.patch.object(app, "LIB", t / "library"), mock.patch.object(app.media, "ROOT", t), mock.patch.dict(app.APP, {"extras": {}, "usual": None, "learn": False}), mock.patch.dict(app.MOVIES, clear=True)):
            p.start()
            self.addCleanup(p.stop)
        film(t / "a.mkv", "24", 20)

    def old(self, settings, scanned=True):
        """A film as an older version left it."""
        m = app.Movie.open(self.t / "a.mkv")
        d, info = m.folder.dir, m.info
        if scanned:
            _, data = ready(m.folder, self.t / "a.mkv")
            data["strobes"] = [[100, 130, 3, 6, False]]
            data["bangs"] = [[15.0, 15.4, 30]]
            m.folder.write("scan.json", data)
            old = dict(np.load(m.folder / "scores.npz"))
            np.savez(m.folder / "scores.npz", **old, vecs=np.zeros((data["stills"], 768), "f2"))
            m.folder.write("quick.json", [{"frames": [240, 300], "stills": [], "scores": {"fighting": 0.99}, "where": {"fighting": [60, 61]}}])
            m.folder.write("info.json", info)
        if settings:
            m.folder.write("settings.json", settings)
        else:
            (d / "settings.json").unlink(missing_ok=True)
        app.MOVIES.clear()
        return app.movie(m.id)

    def test_older_settings_mean_the_same(self):
        for had in (V0_1_1, V1_0):
            m = self.old(had)
            for k, v in had.items():
                self.assertEqual(m.settings[k], v, k)
            self.assertEqual(app.check_settings(m.settings)["mine"], had["mine"])
            m.edit()
            self.assertIn("flashing", {x["what"] for x in m.found})   # part of that edit already
            self.assertEqual(("fears" in m.extras()), bool(had.get("fears")))
            shutil.rmtree(m.folder.dir)

    def test_a_scan_whose_limits_were_never_touched(self):
        m = self.old(None)
        self.assertEqual(m.settings["words"], OLD_WORDS)
        self.assertEqual(m.extras(), {"", "flashing", "loud"})

    def test_a_film_that_was_only_opened_begins_anew(self):
        m = self.old(None, scanned=False)
        self.assertFalse(m.settings["words"]["body"])
        self.assertEqual(m.extras(), {""})

    def test_the_older_choices_are_copied_before_the_first_change(self):
        m = self.old(V1_0)
        m.change({**m.settings, "picks": {"x": "keep"}})
        self.assertEqual(json.loads((m.folder / "before/1.0/settings.json").read_text()), V1_0)
        m.change({**m.settings, "own_words": []})
        self.assertEqual(json.loads((m.folder / "before/1.0/settings.json").read_text()), V1_0)   # the first copy stays
        app.MOVIES.clear()
        self.assertEqual(app.movie(m.id).settings["own_words"], [])

    def test_a_write_that_fails_leaves_the_old_choices(self):
        m = self.old(V1_0)
        with mock.patch.object(Path, "replace", side_effect=OSError(28, "full")), self.assertRaises(OSError):
            m.change({**m.settings, "own_words": ["new"]})
        self.assertEqual(m.folder.read("settings.json"), V1_0)

    def test_unfinished_work_is_left_alone(self):
        m = self.old(V1_0)
        (m.folder / "new").mkdir()
        (m.folder / "new/half.json").write_text("{}")
        m.change({**m.settings, "own_words": ["new"]})
        self.assertEqual((m.folder / "new/half.json").read_text(), "{}")

    def test_extras(self):
        m = self.old(V1_0)
        m.edit()
        with mock.patch.dict(app.APP, {"extras": {"flashing": False, "loud": False, "fears": False}}):   # switched off by hand
            m.plan = None
            m.edit()
            self.assertFalse([x for x in m.found if plan.extra(x)])
            self.assertEqual(m.view()["extras"], [])
        m.plan = None
        m.edit()
        self.assertTrue([x for x in m.found if plan.extra(x)])

    def test_the_question_stays_for_those_who_answered_it(self):
        (self.t / "app.json").write_text(json.dumps({"learn": True, "text": 125}))
        self.assertFalse(app.load_app()["learn"])
        self.assertEqual(app.load_app()["text"], 125)
        (self.t / "learn.json").write_text(json.dumps({"seen": {}, "no": {"x": 8}, "always": {"scenes": {}, "words": {}}}))
        self.assertTrue(learn.Learn().answered())
        self.assertTrue(app.load_app()["learn"])

    def test_usual_settings_are_for_new_films_only(self):
        m = self.old(V1_0)
        with mock.patch.dict(app.APP, {"usual": {"preset": "custom", "base": "kid", "words": {"body": True}, "picks": {"x": "keep"}}}):
            s = app.first_settings()
            self.assertEqual((s["base"], s["words"]["body"], s["words"]["fword"], s["picks"]), ("kid", True, False, {}))
            app.MOVIES.clear()
            self.assertEqual(app.movie(m.id).settings["words"], OLD_WORDS)

    def test_one_word_counts_more_than_its_group(self):
        x = {"id": "a", "kind": "word", "what": "mild", "text": "Oh, D’arn!"}
        s = {**app.fresh_settings(), "said": {"oh d'arn": False}}
        self.assertEqual(plan.said(x["text"]), "oh d'arn")
        self.assertFalse(plan.wanted(x, s))
        self.assertTrue(plan.wanted(x, {**s, "said": {}}))
        self.assertTrue(plan.wanted(x, {**s, "picks": {"a": "remove"}}))

    def test_not_right(self):
        m = self.old(V1_0)
        m.edit()
        x = next(x for x in m.found if x["what"] == "fighting")
        wrong.note(m, [x["id"]], True, "1.1.0")
        wrong.note(m, [x["id"]], True, "1.1.0")
        self.assertEqual(len(wrong.read()), 1)
        self.assertEqual(wrong.here(m.id), [x["id"]])
        self.assertNotIn(m.info["name"] + "\n", wrong.text())
        self.assertIn("Film 1: " + m.info["name"], wrong.text(True))
        self.assertTrue(wrong.page("a & b").endswith("body=a%20%26%20b"))
        wrong.note(m, [x["id"]], False, "1.1.0")
        self.assertEqual(wrong.read(), [])

    def test_own_cuts_take_all_that_was_marked(self):
        m = self.old({**V1_0, "mine": []})
        for join in ("smooth", "exact"):
            for a in (3.1, 7.77, 11.0):
                s = app.check_settings({**app.fresh_settings(), "scenes": {}, "words": {}, "mine": [{"id": "m", "way": "cut", "a": a, "b": a + 2, "join": join}]})
                c, = plan.make(m.folder, m.info, m.data, [], s)["cuts"]
                self.assertTrue(c["a"] <= a * 24 and c["b"] >= (a + 2) * 24 - 1e-6)
                if join == "exact":
                    self.assertEqual((c["a"], c["b"]), (int(a * 24), -int(-(a + 2) * 24 // 1)))


if __name__ == "__main__":
    unittest.main()
