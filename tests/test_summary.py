"""The parent's summary names kinds, counts and times, and nothing that was said."""
import tempfile
import unittest
from pathlib import Path

from matinee import plan, story, summary
from tests.test_edit import settings
from tests.test_stream import Film


class Page(unittest.TestCase):
    def test_facts_only(self):
        with tempfile.TemporaryDirectory() as t:
            m = Film(Path(t), [])
            f = m.info["fps"][0] / m.info["fps"][1]
            at = lambda id, kind, what, name, a, b, **k: {"id": id, "kind": kind, "what": what, "name": name, "strength": 0, "a": int(a * f), "b": int(b * f), "start": a, "end": b, "sure": 1, "note": "A model wrote this", "by": "review", **k}
            m.info["name"] = "A <b>film</b>"
            m.found = [at("a", "scene", "fighting", "Fighting", 4, 8, strength=3), at("b", "scene", "fighting", "Fighting", 8, 10, strength=2), at("c", "scene", "sadness", "Grief and sadness", 20, 24, strength=2, by="quick look"),
                       at("d", "scene", "war", "War and battles", 30, 31, strength=1), at("e", "word", "mild", "Mild swearing", 14, 14.4, text="dammit", line="oh dammit it"), at("f", "word", "insult", "Insults and unkind words", 26, 26.4, text="stupid", line="you stupid thing")]
            m.settings = settings(scenes={"fighting": 3}, words={"mild": True}, mine=[{"id": "x", "way": "mute", "a": 34, "b": 36}])
            m.plan = plan.make(m.folder, m.info, m.data, m.found, m.settings)
            m.story = {"level": 2, "head": "Probably not the film for Age 6", "text": ["Killing or death is mentioned 9 times, also in calm scenes (“dammit die”). Cuts can’t change that."]}
            d = summary.facts(m)
            self.assertEqual([(r[0], len(r[2])) for r in d["goes"]], [("Fighting", 1), ("Mild swearing", 1)])
            self.assertEqual([(r[0], r[4]) for r in d["stays"]], [("Grief and sadness", 1), ("Insults and unkind words", 0)])
            # What is allowed but lies wholly in a cut doesn't stay; what sticks out of it does
            c = m.plan["cuts"][0]["a"] / f, m.plan["cuts"][0]["b"] / f
            m.found += [at("g", "scene", "kissing", "Kissing", c[0], c[1], strength=2), at("h", "word", "insult", "Insults and unkind words", 5, 5.4, text="stupid", line="you stupid thing"), at("i", "scene", "crying", "Crying", 9, c[1] + 2, strength=2)]
            m.plan = plan.make(m.folder, m.info, m.data, m.found, m.settings)
            self.assertEqual([(r[0], len(r[2])) for r in summary.facts(m)["stays"]], [("Grief and sadness", 1), ("Crying", 1), ("Insults and unkind words", 1)])
            glance = {k: (was, now) for k, was, now, _ in d["glance"]}
            self.assertEqual(glance["Violence"], (3, 1))      # the fight goes, a faint hint of war stays
            self.assertEqual(glance["Romance"][1], 0)         # so does what lies inside its cut
            self.assertGreater(glance["Words"][0], glance["Words"][1])
            p = summary.page(d)
            self.assertIn("After your edit", p)
            printed = p.split("@media print")[1].split("</style>")[0]
            self.assertIn("header,.note,.for{background:none}", printed)   # nothing filled on paper
            self.assertIn("Antes de verla", summary.page(d, "es"))
            for no in ("dammit", "stupid", "A model wrote", "<b>film</b>"):
                self.assertNotIn(no, p)
            for yes in ("A &lt;b&gt;film&lt;/b&gt;", "1 scene without voices", "1 very mild scene", "Probably not the film for Age 6", "0:03", "not confirmed"):
                self.assertIn(yes, p)
            m.info["path"] = t + "/a.mkv"
            self.assertTrue(summary.save(m)["file"].endswith("a (Matinee summary).html"))
            self.assertEqual(summary.save(m), {"exists": "a (Matinee summary).html"})


if __name__ == "__main__":
    unittest.main()
