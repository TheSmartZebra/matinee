"""What the window sends is merged and checked: two windows never undo each other, and no odd value gets in."""
import unittest

from matinee import app


class Settings(unittest.TestCase):
    def test_two_windows_keep_both_choices(self):
        s = app.fresh_settings()
        s = app.merged(s, {"picks": {"a": "keep"}})
        s = app.merged(s, {"picks": {"b": "remove"}, "settings": {"word_way": "cut"}})
        self.assertEqual((s["picks"], s["word_way"]), ({"a": "keep", "b": "remove"}, "cut"))
        self.assertEqual(app.merged(s, {"picks": {"a": None}})["picks"], {"b": "remove"})

    def test_own_cuts_are_added_and_dropped(self):
        one, two = {"id": "x1", "way": "cut", "a": 5, "b": 8}, {"id": "x2", "way": "mute", "a": 9, "b": 10}
        s = app.merged(app.merged(app.fresh_settings(), {"mine_add": [one]}), {"mine_add": [two]})
        self.assertEqual([m["id"] for m in s["mine"]], ["x1", "x2"])
        self.assertEqual([m["id"] for m in app.merged(s, {"mine_drop": ["x1"]})["mine"]], ["x2"])

    def test_odd_values_are_dropped(self):
        n = float("nan")
        bad = [{"id": "a", "a": 8, "b": 5}, {"id": "b", "a": -1, "b": 5}, {"id": "c", "a": n, "b": 5}, {"id": "d", "a": 1, "b": n}]
        s = app.check_settings({**app.fresh_settings(), "mine": bad, "picks": {"a": "explode"}, "scenes": {"blood": 99}, "preset": "?", "extra": 1, "own_words": [" Holy  Cow ", "holy cow", ""]})
        self.assertEqual((s["mine"], s["picks"], s["preset"], s["own_words"]), ([], {}, "custom", ["holy cow"]))
        self.assertLessEqual(max(s["scenes"].values()), 4)
        self.assertNotIn("extra", s)


if __name__ == "__main__":
    unittest.main()
