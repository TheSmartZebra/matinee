import unittest
from unittest import mock

import numpy as np

from matinee import app, halves, render

WORDS = [[0.0, 0.3, " Oh", 1], [0.3, 0.5, " my", 1], [0.5, 0.9, " God,", 1], [0.9, 1.2, " look", 1]]
CHOSEN = {"phrase_way": "half"}


def lift(text="oh my god", a=0, b=0.9, sure=1):
    return {"a": a, "b": b, "text": text, "ids": ["x"], "what": ["deity"], "sure": sure}


class Halves(unittest.TestCase):
    def test_what_can_stay(self):
        for text, n in (("Oh, my God", 2), ("oh God", 1), ("what the hell", 1), ("I swear to God", 2), ("God", 0), ("Jesus Christ", 0), ("god damn it", 0), ("hello", 0), ("", 0)):
            self.assertEqual(halves.half(text), n, text)

    def test_off_until_chosen(self):
        x = [lift()]
        self.assertIs(halves.narrow(x, WORDS, {}), x)
        self.assertEqual([app.check_settings(s)["phrase_way"] for s in ({}, CHOSEN, {"phrase_way": "x"})], ["all", "half", "all"])

    def test_only_the_last_word_goes(self):
        x, = halves.narrow([lift()], WORDS, CHOSEN)
        self.assertEqual((x["a"], x["b"], x["all"]), (0.5, 0.9, [0, 0.9]))
        for x in (lift(sure=0.3), lift(a=5, b=6), lift("damn")):   # the moment isn't known well enough, or nothing can stay
            self.assertEqual(halves.narrow([x], WORDS, CHOSEN), [x])

    def test_subtitles_say_the_same(self):
        x, = halves.narrow([lift()], WORDS, CHOSEN)
        line = lambda x: render.subtitles([[0, 2, "Oh, my God! Look."]], {"cuts": [], "gone": []}, 24, [x])
        self.assertNotIn("my", line(x))   # not done yet: the whole phrase is left out
        self.assertIn("Oh, my! Look.", line({**x, "shown": True}))

    def run_it(self, state, level, heard):
        x, = halves.narrow([lift()], WORDS, CHOSEN)
        audio, before, spans = np.full((96000, 2), level, np.float32), np.full((96000, 2), 0.1, np.float32), []
        def lifted(a, span, w, strength=1):
            spans.append(span[0])
            return span
        with mock.patch.object(halves.voice, "lift", lifted):
            got = halves.finish(audio, before, 0, x, (x["a"], x["b"]), state, WORDS, lambda p, q: heard, 0.0)
        return got, x.get("shown"), spans

    def test_afterwards(self):
        self.assertEqual(self.run_it("removed", 0, []), ("removed", True, []))
        self.assertEqual(self.run_it("check this one", 0.001, []), ("removed on the second try", True, []))   # silent: only guessed
        self.assertEqual(self.run_it("check this one", 0.1, []), ("removed", None, [(0, 0.9)]))   # still audible: all of it goes
        self.assertEqual(self.run_it("check this one", 0.1, [(0.5, 0.9)]), ("check this one", None, [(0, 0.9)] * 2))


if __name__ == "__main__":
    unittest.main()
