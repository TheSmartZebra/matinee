"""Ten minutes first: the same pictures and sound as in the whole film, and choices that come along to the right place."""
import subprocess
import tempfile
import types
import threading
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from matinee import app, media, scan, tryout


class Try(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.changed = lambda s: self.m.__dict__.update(settings=app.check_settings(s), plan=None)
        self.lib = Path(d.name)
        self.info = {"path": str(self.lib / "a.mkv"), "name": "A", "duration": 5400.0, "fps": [24000, 1001], "aindex": 1, "vindex": 0, "chapters": [1], "interlaced": False}
        self.m = types.SimpleNamespace(id="ab", info=self.info, data=None, plan=1, lock=threading.RLock(), change=self.changed, settings={**app.fresh_settings(), "picks": {"z": "keep"}}, folder=scan.Folder(self.lib / "ab"))
        self.m.store = self.m.folder.write_all

    def test_stretch(self):
        for at in (0, 7, 1800, 5399):
            s = tryout.stretch(self.info, at)
            f = float(media.fps(s))
            self.assertEqual((s["first"] % round(f / 2), s["first"] % scan.models.Cuts.STEP), (0, 0))
            self.assertLessEqual(s["first"] / f, at)
            self.assertAlmostEqual(s["duration"], 600, delta=0.01)
        with self.assertRaises(RuntimeError):
            tryout.begin(types.SimpleNamespace(id="x", info={**self.info, "duration": 800}), 0, self.lib)

    def test_same_pictures_and_sound(self):
        film = self.lib / "a.mkv"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=96x64:r=24000/1001:d=40", "-f", "lavfi", "-i", "anoisesrc=d=40:r=16000:seed=3", "-c:v", "libx264", "-g", "70", "-bf", "3", "-c:a", "flac", str(film)], check=True, stdin=subprocess.DEVNULL)
        part = {**self.info, "first": 480, "duration": 10.0}
        seek, pics, heard = scan._part(part)
        f = media.grid(self.info)

        def read(seek, v, a):
            out = [subprocess.run(["ffmpeg", "-v", "error", *seek, "-i", str(film), *x, "-"], check=True, capture_output=True, stdin=subprocess.DEVNULL).stdout
                   for x in (["-vf", f + v, "-an", "-f", "rawvideo", "-pix_fmt", "gray"], ["-vn", "-af", "aresample=async=1:first_pts=0" + a, "-f", "s16le"])]
            return np.frombuffer(out[0], "u1").reshape(-1, 64 * 96), np.frombuffer(out[1], "<i2").astype(float)
        V, A = read([], "", "")
        v, a = read(seek, pics, heard)
        self.assertEqual(len(v), 240)
        self.assertTrue((v == V[480:720]).all())
        at = round(480 * 1001 / 24000 * 16000)
        best = max(range(-400, 401), key=lambda k: float(np.dot(a[1000:9000], A[at + 1000 + k:at + 9000 + k])))
        self.assertLess(abs(best), 160)   # a hundredth of a second

    def test_choices_come_along_once(self):
        id = tryout.begin(self.m, 1800, self.lib)
        self.assertEqual(tryout.begin(self.m, 1800, self.lib), id)
        d = scan.Folder(self.lib / id)
        first = d.read("info.json")["first"]
        d.write("scan.json", {})
        d.write("marks.json", {"q": {"a": 24, "b": 48, "start": 1.0, "end": 2.0, "name": "x"}})
        d.write("settings.json", {**app.fresh_settings(), "word_way": "cut", "picks": {"q": "remove", "lost": "keep"}, "mine": [{"id": "m", "way": "cut", "a": 3, "b": 5}]})
        tryout.bring(self.m, self.lib)
        s, late = self.m.settings, first / float(media.fps(self.info))
        self.assertEqual((s["picks"], s["word_way"], self.m.plan), ({"z": "keep", "ten-q": "remove"}, "cut", None))
        self.assertAlmostEqual(s["mine"][0]["a"], 3 + late)
        x = self.m.folder.read("marks.json")["ten-q"]
        self.assertEqual((x["a"], x["name"]), (24 + first, "x"))
        self.assertAlmostEqual(x["end"], 2 + late)
        tryout.bring(self.m, self.lib)
        self.assertEqual(len(self.m.settings["mine"]), 1)
        tryout.drop("ab", self.lib)
        self.assertFalse((self.lib / id).exists())

    def tried(self, **change):
        """A change on the stretch, as the window makes it."""
        d = scan.Folder(self.lib / tryout.id_of("ab"))
        if not (d / "scan.json").exists():
            d.write("scan.json", {})
        d.write("settings.json", {**d.read("settings.json"), **change})
        return d

    def test_back_to_the_stretch_after_a_stop(self):
        """The whole scan was started and stopped; then more is changed on the same ten minutes."""
        tryout.begin(self.m, 1800, self.lib)
        one, two = {"id": "m1", "way": "cut", "a": 3, "b": 5}, {"id": "m2", "way": "mute", "a": 9, "b": 10}
        mark = {"kind": "scene", "what": "blood", "a": 24, "b": 72, "start": 1.0, "end": 3.0, "name": "x"}
        self.tried(mine=[one], picks={"q": "remove"}).write("marks.json", {"q": mark})
        tryout.bring(self.m, self.lib)
        self.assertEqual(tryout.begin(self.m, 1800, self.lib), tryout.id_of("ab"))
        late = self.m.settings["mine"][0]["a"] - 3
        self.m.settings["word_way"] = "cut"   # changed in the whole film meanwhile: stays
        self.tried(mine=[{**one, "b": 6}, two], picks={"q": "keep"}, own_words=["clown"])
        tryout.bring(self.m, self.lib)
        s = self.m.settings
        self.assertEqual([(x["id"], round(x["b"] - late, 3)) for x in s["mine"]], [("m1", 6), ("m2", 10)])
        self.assertEqual((s["picks"], s["own_words"], s["word_way"]), ({"z": "keep", "ten-q": "keep"}, ["clown"], "cut"))
        self.tried(mine=[two], picks={})
        tryout.bring(self.m, self.lib)
        self.assertEqual(([x["id"] for x in self.m.settings["mine"]], self.m.settings["picks"]), (["m2"], {"z": "keep"}))

    def test_a_film_that_was_scanned_before(self):
        """Limits, fears and own words come along too; what was chosen for the whole film stays where the try says nothing."""
        self.m.data = {"frames": 9}
        self.m.settings.update(own_words=["old"], scenes={**self.m.settings["scenes"], "blood": 1, "war": 2})
        self.m.folder.write("marks.json", {"z": {"kind": "scene", "what": "blood", "a": 0, "b": 9}, "r": {}})
        tryout.begin(self.m, 1800, self.lib)
        self.m.settings["scenes"] = {**self.m.settings["scenes"], "war": 3}
        self.tried(scenes={**self.m.settings["scenes"], "war": 2, "blood": 4}, fears=["spiders"], own_words=["new"], preset="custom")
        tryout.bring(self.m, self.lib)
        s = self.m.settings
        self.assertEqual((s["scenes"]["blood"], s["scenes"]["war"], s["fears"], s["own_words"], s["preset"], s["picks"]), (4, 3, ["spiders"], ["new"], "custom", {"z": "keep"}))

    def test_an_earlier_choice_about_the_same_moment_gives_way(self):
        self.m.data = {"frames": 9}
        tryout.begin(self.m, 0, self.lib)
        mark = {"kind": "scene", "what": "blood", "a": 24, "b": 72}
        self.m.folder.write("marks.json", {"z": mark})
        self.tried(picks={"q": "remove"}).write("marks.json", {"q": mark})
        tryout.bring(self.m, self.lib)
        self.assertEqual(self.m.settings["picks"], {"ten-q": "remove"})

    def test_another_stretch_keeps_what_the_last_one_said(self):
        tryout.begin(self.m, 0, self.lib)
        self.tried(fears=["spiders"])
        tryout.begin(self.m, 3000, self.lib)
        self.assertEqual(self.m.settings["fears"], ["spiders"])
        self.assertEqual(scan.Folder(self.lib / tryout.id_of("ab")).read("settings.json")["fears"], ["spiders"])

    def test_keeping_a_part_leaves_the_long_scene_alone(self):
        for way, long in (("keep", True), ("blur", True), ("remove", False)):
            self.m.settings, self.m.data = {**app.fresh_settings(), "picks": {"z": "remove"}}, {"frames": 9}
            tryout.begin(self.m, 0, self.lib)
            self.m.folder.write("marks.json", {"z": {"kind": "scene", "what": "blood", "a": 0, "b": 2000}})
            self.tried(picks={"q": way}).write("marks.json", {"q": {"kind": "scene", "what": "blood", "a": 24, "b": 72}})
            tryout.bring(self.m, self.lib)
            self.assertEqual(self.m.settings["picks"], {**({"z": "remove"} if long else {}), "ten-q": way})
            tryout.drop("ab", self.lib)

    def film(self):
        """A real film of the library that was scanned before, with a try that was changed since."""
        (self.lib / "a.mkv").write_bytes(b"film")
        with mock.patch.object(app.media, "probe", lambda p: {**self.info, "path": str(p), "color": {}, "audio": []}):
            m = app.Movie.open(self.lib / "a.mkv")
        app.MOVIES[m.id] = m
        self.addCleanup(app.MOVIES.clear)
        m.edit = lambda: None
        m._work = lambda s, data, quick, *a, **k: ({"settings": s, "data": data, "quick": quick}, {})
        m.data, m.quick = {"frames": 9, "words": [], "found_words": [], "strobes": [], "language": "en", "cues": []}, []
        m.folder.write("scan.json", m.data)
        tryout.begin(m, 0, self.lib)
        t = scan.Folder(self.lib / tryout.id_of(m.id))
        t.write("scan.json", {})
        return m, t

    def test_a_new_scan_is_not_written_over(self):
        """Own words were added in the try while the whole film was being gone through again."""
        with mock.patch.object(app, "LIB", self.lib):
            m, t = self.film()
            heard = [[1.0, 1.4, "clown", 1]]

            def again(folder, info, *a):
                folder.write("scan.json", {"frames": 9, "words": heard, "found_words": [], "strobes": [], "language": "en", "cues": [], "new": True})
                folder.write("quick.json", [])
                t.write("settings.json", {**t.read("settings.json"), "own_words": ["clown"]})
            with mock.patch.object(scan, "scan", again):
                app.go_through(m, 1, None, None)
            d = m.folder.read("scan.json")
            self.assertTrue(d["new"])
            self.assertEqual((m.settings["own_words"], [w["text"] for w in d["found_words"]]), (["clown"], ["clown"]))
            self.assertFalse(t.dir.exists())

    def test_opening_the_film_catches_up(self):
        with mock.patch.object(app, "LIB", self.lib), mock.patch.object(app, "JOBS", types.SimpleNamespace(now=None, busy=lambda: True)) as jobs:
            m, t = self.film()
            t.write("settings.json", {**t.read("settings.json"), "fears": ["spiders"]})
            jobs.now = {"movie": m.id}
            app.catch_up(m)
            self.assertEqual(m.settings["fears"], [])
            jobs.now = {"movie": "another"}   # work on another film is no reason to wait
            app.catch_up(m)
            self.assertEqual(m.settings["fears"], ["spiders"])


if __name__ == "__main__":
    unittest.main()
