"""The window's side that needs no window: talking with Matinee.exe, one copy at a time, and who may ask the server."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from matinee import app, window

REPO = Path(__file__).resolve().parent.parent


class Jobs:
    def __init__(self):
        self.now, self.halt = None, threading.Event()

    def view(self):
        return self.now

    def busy(self):
        return bool(self.now and self.now["state"] == "running")


class HostTest(unittest.TestCase):
    """The pipes to Matinee.exe, played by this test"""
    def setUp(self):
        a, self.put = os.pipe()
        self.get, b = os.pipe()
        self.host = window.Host.__new__(window.Host)
        self.host.start(open(a, "rb", buffering=0), open(b, "wb", buffering=0))
        self.lines = open(self.get, encoding="utf8")
        self.jobs, self.done = Jobs(), threading.Event()
        self.addCleanup(setattr, window, "CHOOSE", None)
        threading.Thread(target=lambda: (self.host.run("http://127.0.0.1:1/#k", self.jobs), self.done.set()), daemon=True).start()
        self.assertEqual(self.lines.readline(), "url\thttp://127.0.0.1:1/#k\n")

    def test_progress_and_end(self):
        self.jobs.now = {"state": "running", "part": 0.257}
        self.assertEqual(self.lines.readline(), "work\t25\n")
        self.jobs.now = {"state": "done", "part": 1}
        self.assertEqual(self.lines.readline(), "work\t-1\n")
        os.close(self.put)   # the window is gone
        self.assertTrue(self.done.wait(3))
        self.assertTrue(self.jobs.halt.is_set())

    def test_choosing(self):
        got = []
        t = threading.Thread(target=lambda: got.append(window.choose(False, "C:\\Films\tx")))
        t.start()
        word, where, kinds = self.lines.readline().rstrip("\n").split("\t")
        self.assertEqual((word, where), ("open", "C:\\Films x"))   # a tab in a name can't start a new field
        self.assertIn("*.mkv;", kinds)
        with self.assertRaisesRegex(RuntimeError, "already open"):   # one at a time
            window.choose(True, "x")
        name = "picked\tC:\\Films\\Amélie – 映画.mkv\n".encode()
        os.write(self.put, name[:20])   # a pipe may break a line anywhere, even inside a letter
        time.sleep(0.05)
        os.write(self.put, name[20:])
        t.join(3)
        self.assertEqual(got, ["C:\\Films\\Amélie – 映画.mkv"])
        t = threading.Thread(target=lambda: got.append(window.choose(True, "C:\\a.mkv")))
        t.start()
        self.assertEqual(self.lines.readline(), "save\tC:\\a.mkv\n")
        os.close(self.put)   # closing the window ends the question too
        t.join(3)
        self.assertEqual(got[1:], [""])


class LockTest(unittest.TestCase):
    def test_one_copy(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = window.Lock(Path(d)), window.Lock(Path(d))
            self.assertTrue(a.take())
            self.assertFalse(b.take())
            self.assertFalse(b.take(0.5))
            server, url = app.serve(key="k")
            self.addCleanup(server.shutdown)
            a.tell(url)
            self.assertEqual(a.note.stat().st_mode & 0o77, 0) if os.name == "posix" else None
            window.SHOW.clear()
            self.assertTrue(b.other())
            self.assertTrue(window.SHOW.is_set())
            window.SHOW.clear()
            a.file.close()   # what a crash does
            self.assertTrue(b.take())
            self.assertFalse(b.note.exists())   # and its old address is gone

    def test_start_while_the_last_copy_closes(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(window.media, "ROOT", Path(d)), mock.patch.object(sys, "argv", ["matinee"]), \
                mock.patch.object(window, "stay") as stay, mock.patch.object(window, "MAC", False), mock.patch.object(window, "linux_chooser", lambda: None), mock.patch.object(sys, "stdout", sys.__stdout__):
            old = window.Lock(Path(d))
            old.take()
            threading.Timer(1.5, old.file.close).start()
            self.assertEqual(window.main(lambda: (None, "http://127.0.0.1:1/#k"), Jobs()), 0)
            stay.assert_called_once()

    @unittest.skipUnless(sys.platform == "linux", "uses a stand-in browser written in shell")
    def test_second_start_shows_the_first(self):
        """The real program, with a stand-in for the browser that keeps a page open for as long as it runs."""
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            fake = d / "chromium"
            fake.write_text(f"#!{sys.executable}\nimport sys, urllib.request\nurl = next(a[6:] for a in sys.argv if a.startswith('--app='))\nopen({str(d / 'seen')!r}, 'a').write(url + '\\n')\n"
                            "u, _, k = url.replace('matinee.localhost', '127.0.0.1').partition('#')\nr = urllib.request.urlopen(u + 'api/here?k=' + k)\n"
                            f"import os\nwhile not os.path.exists({str(d / 'close')!r}):\n    r.readline()\n")
            fake.chmod(0o755)
            env = {**os.environ, "MATINEE_HOME": str(d / "home"), "PATH": str(d), "HYPRLAND_INSTANCE_SIGNATURE": "", "XDG_SESSION_TYPE": ""}
            run = [sys.executable, "-m", "matinee"]
            first = subprocess.Popen(run, cwd=REPO, env=env)
            self.addCleanup(first.kill)
            urls = lambda: (d / "seen").read_text().split() if (d / "seen").exists() else []
            until(lambda: len(urls()) == 1)
            self.assertEqual(subprocess.run(run, cwd=REPO, env=env, timeout=30).returncode, 0)
            until(lambda: len(urls()) == 2)
            self.assertEqual(*urls())   # the same program behind both, never a second one on the same library
            (d / "close").touch()
            self.assertEqual(first.wait(40), 0)
            self.assertFalse((d / "home/running.json").exists())


def until(f):
    end = time.time() + 20
    while not f():
        if time.time() > end:
            raise AssertionError("waited too long")
        time.sleep(0.1)


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.server, url = app.serve(key="secret")
        self.addCleanup(self.server.shutdown)
        self.base = url.split("#")[0]

    def ask(self, path, body=None, **headers):
        r = urllib.request.Request(self.base + path, None if body is None else json.dumps(body).encode(), {"x-matinee": "secret", **{k.replace("_", "-"): v for k, v in headers.items()}})
        try:
            with urllib.request.urlopen(r, timeout=5) as a:
                return a.status, json.load(a)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

    def test_choosing_needs_the_key(self):
        with mock.patch.object(window, "CHOOSE", lambda save, where: f"{save} {where}"):
            self.assertEqual(self.ask("api/pick", {"save": True, "where": "/a/b.mkv"}), (200, {"path": "True /a/b.mkv"}))
            for bad in ({"x_matinee": "wrong"}, {"host": "evil.example"}, {"origin": "https://evil.example"}):
                self.assertEqual(self.ask("api/pick", {}, **bad)[0], 403)
        with mock.patch.object(window, "CHOOSE", None):
            self.assertIn("Type the place", self.ask("api/pick", {})[1]["error"])

    def test_choosing_blocks_nothing(self):
        go = threading.Event()
        with mock.patch.object(window, "CHOOSE", lambda *_: go.wait(5) and "/x"):
            t = threading.Thread(target=self.ask, args=("api/pick", {}))
            t.start()
            time.sleep(0.2)
            self.assertEqual(self.ask("api/job")[0], 200)
            self.assertIn("already open", self.ask("api/pick", {})[1]["error"])
            go.set()
            t.join()

    @unittest.skipUnless(sys.platform == "linux", "Linux only")
    def test_other_people_on_this_computer(self):
        self.assertEqual(self.ask("api/job")[0], 200)
        with mock.patch.object(app.os, "getuid", lambda: 12345):
            self.assertEqual(self.ask("api/job")[0], 403)
        self.assertFalse(app.mine_alone(("127.0.0.1", 1)))

    def test_page_counts_as_open(self):
        n = window.PAGES["open"]
        r = urllib.request.urlopen(self.base + "api/here?k=secret", timeout=5)
        self.assertTrue(r.readline())
        self.assertEqual(window.PAGES["open"], n + 1)
        r.close()
        until(lambda: window.PAGES["open"] == n)


class ExampleBrowsers(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "linux", "Linux only")
    def test_never_starts_one_that_fails(self):
        with tempfile.TemporaryDirectory() as d:
            for name, body in (("chromium", "exit 1"), ("google-chrome", "sleep 3")):
                p = Path(d, name)
                p.write_text("#!/bin/sh\n" + ("PATH=/usr/bin:/bin\n") + body + "\n")
                p.chmod(0o755)
            with mock.patch.dict(os.environ, {"PATH": d}):
                w = window.app_window("http://127.0.0.1:1/")
            self.assertTrue(w.args[0].endswith("google-chrome"))
            w.kill()
            w.wait()


class SlowAnswerTest(unittest.TestCase):
    """A file window may stay open for longer than a web view waits for an answer"""
    def ask(self, answer):
        from urllib.request import Request, urlopen
        from matinee import app
        with mock.patch.object(app, "QUIET", 0.1), mock.patch.object(app, "post", answer):
            s, url = app.serve()
            try:
                u, _, k = url.partition("#")
                with urlopen(Request(u + "api/pick", b"{}", {"x-matinee": k}), timeout=5) as r:
                    return r.read()
            finally:
                s.shutdown()
                s.server_close()

    def test_blanks_then_answer(self):
        def slow(path, b):
            time.sleep(0.5)
            return {"path": "/x.mkv"}
        raw = self.ask(slow)
        self.assertTrue(raw.startswith(b"  "))
        self.assertEqual(json.loads(raw), {"path": "/x.mkv"})

    def test_late_failure(self):
        def slow(path, b):
            time.sleep(0.3)
            raise RuntimeError("No.")
        self.assertEqual(json.loads(self.ask(slow)), {"error": "No.", "failed": True})


if __name__ == "__main__":
    unittest.main()
