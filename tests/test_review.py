"""Going through what was found: each choice ends up in the edit."""
import tempfile
import unittest
from pathlib import Path

from matinee import plan, scan
from tests.test_edit import film, ready, settings


class Choices(unittest.TestCase):
    def test_a_scene_can_stay_without_its_voices(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            film(t / "a.mkv", secs=12)
            folder = scan.Folder(t / "x")
            i, d = ready(folder, t / "a.mkv")
            f = i["fps"][0] / i["fps"][1]
            x = {"id": "s", "kind": "scene", "what": "arguing", "name": "", "strength": 3, "a": int(4 * f), "b": int(6 * f), "sure": 1}
            make = lambda way: plan.make(folder, i, d, [x], settings(scenes={"arguing": 4}, picks={"s": way}))
            p = make("mute")
            self.assertEqual((p["cuts"], p["gone"], [(round(l["a"]), round(l["b"]), l["ids"]) for l in p["lifts"]]), ([], [], [(4, 6, ["s"])]))
            self.assertEqual([(len(make(w)["cuts"]), len(make(w)["lifts"])) for w in ("remove", "keep")], [(1, 0), (0, 0)])
            self.assertEqual(settings(picks={"s": "explode", "t": "mute"})["picks"], {"t": "mute"})


if __name__ == "__main__":
    unittest.main()
