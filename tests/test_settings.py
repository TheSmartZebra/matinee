"""What the window sends is merged and checked: two windows never undo each other, and no odd value gets in."""
import hashlib
import tempfile
import threading
import unittest
from unittest import mock
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import numpy as np

from matinee import app


class Library(unittest.TestCase):
    def test_a_moved_film_keeps_its_choices(self):
        with tempfile.TemporaryDirectory() as t:
            t, old = Path(t), (app.LIB, app.media.probe)
            app.LIB, app.media.probe = t / "library", lambda p: {"path": str(p), "name": p.stem, "duration": 9}
            try:
                (t / "a.mkv").write_bytes(b"film")
                m = app.Movie.open(t / "a.mkv")
                m.folder.write("settings.json", {**app.fresh_settings(), "own_words": ["clown"]})
                self.assertEqual(app.Movie.open(t / "a.mkv").id, m.id)
                (t / "a.mkv").rename(t / "b.mkv")
                n = app.Movie.open(t / "b.mkv")
                self.assertEqual((n.settings["own_words"], n.info["name"], len(list(app.LIB.iterdir()))), (["clown"], "b", 1))
                (t / "c.mkv").write_bytes(b"film")   # a copy is another film
                self.assertEqual(app.Movie.open(t / "c.mkv").settings["own_words"], [])
            finally:
                app.LIB, app.media.probe = old


    def test_summer_time_is_not_a_new_film(self):
        with tempfile.TemporaryDirectory() as t:
            t, old = Path(t), (app.LIB, app.media.probe)
            app.LIB, app.media.probe = t / "library", lambda p: {"path": str(p), "name": p.stem, "duration": 9}
            try:
                (t / "a.mkv").write_bytes(b"film")
                m = app.Movie.open(t / "a.mkv")
                for late, says in ((3600, "here"), (60, "changed")):
                    now = (t / "a.mkv").stat().st_mtime
                    app.os.utime(t / "a.mkv", (now + late, now + late))
                    self.assertEqual(m.file(m.id, m.info["path"]), says)
                    self.assertEqual(app.Movie.open(t / "a.mkv").id == m.id, says == "here")
            finally:
                app.LIB, app.media.probe = old

    def test_another_film_under_the_same_name(self):
        with tempfile.TemporaryDirectory() as t:
            t, old = Path(t), (app.LIB, app.media.probe)
            app.LIB, app.media.probe = t / "library", lambda p: {"path": str(p), "name": p.stem, "duration": 9, "aindex": None, "audio": []}
            try:
                (t / "a.mkv").write_bytes(b"film")
                m = app.movie(app.Movie.open(t / "a.mkv").id)
                m.must_be_here()
                self.assertEqual([(x["here"], x["changed"]) for x in app.about()["movies"]], [(True, False)])
                (t / "a.mkv").write_bytes(b"another film")
                self.assertEqual([(x["here"], x["changed"]) for x in app.about()["movies"]], [(False, True)])
                for start in (lambda: app.start_export(m, "b.mkv"), lambda: app.start_scan(m)):
                    with self.assertRaisesRegex(RuntimeError, "has changed"):
                        start()
                self.assertNotEqual(app.Movie.open(t / "a.mkv").id, m.id)
                (t / "a.mkv").unlink()
                with self.assertRaisesRegex(RuntimeError, "its place"):
                    app.start_export(m, "b.mkv")
            finally:
                app.LIB, app.media.probe = old

    def test_a_saved_key_can_be_replaced(self):
        with tempfile.TemporaryDirectory() as t:
            old, app.media.ROOT = app.media.ROOT, Path(t)
            try:
                app.save_key("gemini", "one")
                app.save_key("gemini", " two ")
                self.assertEqual((app.load_key("gemini"), [p.name for p in (Path(t) / "keys").iterdir()]), ("two", ["gemini"]))
            finally:
                app.media.ROOT = old


class Rescan(unittest.TestCase):
    def test_the_old_result_stays_until_the_new_one_is_done(self):
        with tempfile.TemporaryDirectory() as t:
            t, real, on = Path(t), (app.LIB, app.media.probe, app.scan.scan, app.Movie.edit), app.APP["provider"]
            app.LIB, app.APP["provider"] = t / "library", "none"
            app.media.probe = lambda p: {"path": str(p), "name": p.stem, "duration": 9, "aindex": 1, "audio": [{"index": 1}, {"index": 2}]}
            app.Movie.edit = lambda m: None
            quick, end = [{"frames": [0, 48]}, {"frames": [48, 96]}], [app.scan.Stopped()]

            def scan(folder, info, *a):
                if end:   # a stopped scan leaves the folder as it was; test_scan covers the real one
                    raise end.pop()
                folder.write("info.json", info)
                app.shutil.rmtree(folder / "stills")
                (folder / "stills").mkdir()
                (folder / "stills/new").touch()
                folder.write("quick.json", [quick[0], {"frames": [48, 90]}])
                folder.write("scan.json", {"n": "new"})
            app.scan.scan = scan
            try:
                (t / "a.mkv").write_bytes(b"film")
                m = app.movie(app.Movie.open(t / "a.mkv").id)
                for name, d in (("scan.json", {"n": "old"}), ("quick.json", quick), ("review.json", {"0": "paid", "1": "paid too"})):
                    m.folder.write(name, d)
                (m.folder / "stills").mkdir()
                (m.folder / "stills/old").touch()
                m._load()

                def again(track):
                    app.start_scan(m, track=track)
                    while app.JOBS.busy():
                        app.time.sleep(.01)
                    n = app.Movie(m.id)
                    return n.data["n"], n.info["aindex"], m.info["aindex"], n.folder.read("review.json"), [p.name for p in (n.folder / "stills").iterdir()]
                self.assertEqual(again(2), ("old", 1, 1, {"0": "paid", "1": "paid too"}, ["old"]))
                self.assertEqual(again(None), ("new", 1, 1, {"0": "paid"}, ["new"]))   # same stretch, same sound: the answer still counts
                self.assertEqual(again(2)[1:4], (2, 2, None))
                with self.assertRaisesRegex(RuntimeError, "sound track"):
                    app.start_scan(m, track=7)
            finally:
                app.LIB, app.media.probe, app.scan.scan, app.Movie.edit = real
                app.APP["provider"] = on


class Download(unittest.TestCase):
    def test_carries_on_and_checks(self):
        data, asked = bytes(range(256)) * 9000, []

        class Site(BaseHTTPRequestHandler):
            def do_GET(self):
                asked.append(self.headers["range"])
                at = int(self.headers["range"][6:-1]) if self.headers["range"] else 0
                self.send_response(206 if at else 200)
                self.end_headers()
                self.wfile.write(data[at:at + 1500000])   # cut off after 1.5 MB

            def log_message(self, *a):
                pass
        s = HTTPServer(("127.0.0.1", 0), Site)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        url, sha = f"http://127.0.0.1:{s.server_port}/", hashlib.sha256(data).hexdigest()
        with tempfile.TemporaryDirectory() as t:
            to = Path(t) / "model"
            with self.assertRaisesRegex(RuntimeError, "cut off"):
                app.fetch(url, to, len(data), sha)
            app.fetch(url, to, len(data), sha)
            self.assertEqual((to.read_bytes() == data, asked), (True, [None, "bytes=1500000-"]))
            to.unlink()
            with self.assertRaisesRegex(RuntimeError, "cut off"):
                app.fetch(url, to, len(data), "0" * 64)
            with self.assertRaisesRegex(RuntimeError, "damaged"):
                app.fetch(url, to, len(data), "0" * 64)
            self.assertEqual(list(Path(t).iterdir()), [])


class Settings(unittest.TestCase):
    def test_two_windows_keep_both_choices(self):
        s = app.fresh_settings()
        s = app.merged(s, {"picks": {"a": "keep"}})
        s = app.merged(s, {"picks": {"b": "remove"}, "settings": {"word_way": "cut"}})
        self.assertEqual((s["picks"], s["word_way"]), ({"a": "keep", "b": "remove"}, "cut"))
        self.assertEqual(app.merged(s, {"picks": {"a": None}})["picks"], {"b": "remove"})

    def test_a_film_from_before(self):
        """Settings of 0.1.1 and 0.1.0 still open, with everything new switched off, and the notes about choices are kept."""
        old = {k: v for k, v in app.fresh_settings().items() if k not in ("fears", "boxes", "lines", "flash_way", "phrase_way")}
        new = app.check_settings({**old, "picks": {"a": "keep"}})
        self.assertEqual([new[k] for k in ("fears", "boxes", "lines", "flash_way", "phrase_way")], [[], [], [], "cut", "all"])
        self.assertEqual((new["picks"], new["scenes"], new["words"]), ({"a": "keep"}, old["scenes"], old["words"]))
        for marks in (None, {}):
            with tempfile.TemporaryDirectory() as t, mock.patch.object(app, "LIB", Path(t)), mock.patch.object(app.media, "probe", lambda p: {"path": str(p), "name": p.stem, "duration": 9, "fps": "24/1"}):
                (Path(t) / "a.mkv").write_bytes(b"film")
                m = app.Movie.open(Path(t) / "a.mkv")
                x = {"id": "a", "kind": "scene", "what": "fighting", "name": "x", "a": 24, "b": 48, "start": 1, "end": 2, "strength": 2}
                m.data, m.found, m.plan, m.settings = {"frames": 216}, None, None, new
                if marks is not None:
                    m.folder.write("marks.json", marks)
                with mock.patch.object(app.plan, "findings", lambda *a, **k: [dict(x)]), mock.patch.object(app.plan, "make", lambda *a: {"cuts": []}), mock.patch.object(app.story, "about", lambda *a: {}), mock.patch.object(app.plan, "Seams", lambda *a: None), mock.patch.object(app.media, "fps", lambda i: 24):
                    m.edit()
                self.assertEqual((m.settings["picks"], list(m.folder.read("marks.json"))), ({"a": "keep"}, ["a"]))

    def test_a_full_disk_keeps_the_flashes(self):
        with tempfile.TemporaryDirectory() as t, mock.patch.object(app, "LIB", Path(t)), mock.patch.object(app.media, "probe", lambda p: {"path": str(p), "name": p.stem, "duration": 9, "fps": [24, 1], "color": {}}):
            (Path(t) / "a.mkv").write_bytes(b"film")
            m = app.Movie.open(Path(t) / "a.mkv")
            np.save(m.folder / "keep.npy", np.zeros((24, 9, 16, 3), np.uint8))
            m.folder.write("scan.json", {"frames": 24})
            with mock.patch.object(app.flash, "measure", lambda *a: [[1, 9, 3, 5, 0]]), mock.patch.object(type(m.folder), "write", mock.Mock(side_effect=OSError(28, "No space left"))):
                m._load()
            self.assertEqual(m.data["strobes"], [[1, 9, 3, 5, 0]])
            self.assertEqual(m.folder.read("scan.json"), {"frames": 24})   # so it is measured again next time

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


class Choice(unittest.TestCase):
    def test_a_helper_needs_a_model(self):
        before = dict(app.APP)
        for k in ("openai", "gemini"):
            with self.assertRaisesRegex(RuntimeError, "model"):
                app.post("app", {"provider": k, "model": " "})
        self.assertEqual(before, app.APP)


if __name__ == "__main__":
    unittest.main()
