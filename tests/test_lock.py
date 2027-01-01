"""The parent lock holds in the server, whatever a page asks for."""
import json
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from matinee import app, lock, stream
from tests.test_stream import Film


class Clock:
    t = 1e9

    def __call__(self):
        return self.t


class Pin(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        for p in (mock.patch.object(app.media, "ROOT", Path(d.name)), mock.patch.dict(lock.COST, n=1 << 10)):
            p.start()
            self.addCleanup(p.stop)
        self.now = Clock()
        self.lock = lock.Lock(self.now)

    def test_open_and_shut(self):
        L = self.lock
        self.assertFalse(L.on or L.shut)
        for bad in ("123", "12a4", "", "1" * 13, "１２３４"):
            with self.assertRaises(RuntimeError):
                L.set(bad)
        L.set("2580")
        self.assertFalse(L.shut)
        self.assertNotIn("2580", L.file.read_text())
        self.assertTrue(lock.Lock(self.now).shut)   # after a new start
        L.close("ab")
        self.assertEqual((L.shut, L.film), (True, "ab"))
        with self.assertRaises(lock.Shut):
            L.open("0000")
        L.touch()   # asking for things doesn't open it
        self.assertTrue(L.shut)
        L.open("2580")
        for _ in range(3):
            self.now.t += lock.STAY - 1
            self.assertFalse(L.shut)
            L.touch()
        self.now.t += lock.STAY + 1
        self.assertTrue(L.shut)
        with self.assertRaises(lock.Shut):
            L.set("1111", "9999")
        with self.assertRaises(lock.Shut):
            L.drop("")
        L.set("1111", "2580")
        L.drop("1111")
        self.assertFalse(L.on or L.shut)

    def test_guessing_is_slow(self):
        L = self.lock
        L.set("2580")
        L.close()
        for _ in range(lock.FREE):
            with self.assertRaisesRegex(lock.Shut, "isn’t the PIN"):
                L.open("1")
        with self.assertRaisesRegex(lock.Shut, "Wait 30"):   # even the right one
            L.open("2580")
        with self.assertRaisesRegex(lock.Shut, "Wait 30"):   # a new start doesn't help
            lock.Lock(self.now).open("2580")
        tries, began = lock.FREE, self.now.t
        while self.now.t < began + 86400:
            self.now.t += max(1, L.wait())
            with self.assertRaises(lock.Shut):
                L.open("1")
            tries += 1
        self.assertLess(tries, 110)   # in a whole day
        self.now.t += 901
        L.open("2580")
        self.assertEqual(L.wait(), 0)

    def test_a_damaged_file_stays_locked(self):
        self.lock.set("2580")
        self.lock.close()
        for text in ("", "{}", "[]", "nonsense"):
            self.lock.file.write_text(text)
            self.assertTrue(self.lock.shut)
            with self.assertRaisesRegex(lock.Shut, "damaged"):
                self.lock.open("2580")


class Server(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        t = Path(d.name)
        m = Film(t, [(4, 8, "cut")], secs=12)
        m.info.update(name="secret film", path=str(t / "a.mkv"))
        for p in (mock.patch.object(app.media, "ROOT", t), mock.patch.dict(lock.COST, n=1 << 10), mock.patch.object(app, "LOCK", lock.Lock()), mock.patch.object(app, "HALL", stream.Hall()),
                  mock.patch.object(app, "movie", lambda id: m if id == "ab" else (_ for _ in ()).throw(KeyError("no such film")))):
            p.start()
            self.addCleanup(p.stop)
        s, self.url = app.serve()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        self.addCleanup(app.HALL.leave)
        self.at, self.key = self.url.split("/#")

    def ask(self, path, body=None):
        q = urllib.request.Request(self.at + path, headers={"x-matinee": self.key}, data=None if body is None else json.dumps(body).encode())
        try:
            with urllib.request.urlopen(q, timeout=40) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_only_the_edited_film(self):
        self.assertEqual(self.ask("/api/pin", {"do": "set", "pin": "2580"})[0], 200)
        self.assertEqual(self.ask("/api/pin", {"do": "close", "film": "ab"})[0], 200)
        for path in ("/api/browse?dir=/", "/api/movie?id=ab", "/media/ab/proxy.mp4", "/media/ab/stills/000001.jpg", "/watch/cd/about.json", "/api/summary?id=ab", "/api/captions?id=ab", "/api/nothing"):
            self.assertEqual(self.ask(path)[0], 423, path)
        for path in ("open", "settings", "export", "clip", "scan", "forget", "edl", "app", "test", "download", "stop", "show", "pick", "try", "summary", "subtitles", "learned", "unlearn", "switch", "text", "website", "anything"):
            self.assertEqual(self.ask("/api/" + path, {"id": "ab", "path": "/etc/passwd"})[0], 423, path)
        for do in ("set", "drop", "open"):
            self.assertEqual(self.ask("/api/pin", {"do": do, "pin": "1111"})[0], 400, do)
        d = json.loads(self.ask("/api/about")[1])
        self.assertEqual(set(d.pop("app")), {"text"})   # the text size and no other setting
        self.assertEqual((set(d), d["film"]), ({"version", "window", "locked", "wait", "film"}, {"id": "ab", "name": "secret film"}))
        self.assertEqual(json.loads(self.ask("/api/job")[1]), {"locked": True})
        code, b = self.ask("/watch/ab/about.json")
        self.assertEqual(code, 200)
        self.assertEqual(self.ask(f"/watch/ab/{json.loads(b)['key']}/v0.m4s")[0], 200)
        self.assertEqual(self.ask("/api/pin", {"do": "open", "pin": "2580"})[0], 200)
        self.assertEqual(self.ask("/media/ab/proxy.mp4")[0], 200)
        self.assertEqual(self.ask("/api/browse?dir=/")[0], 200)


if __name__ == "__main__":
    unittest.main()
