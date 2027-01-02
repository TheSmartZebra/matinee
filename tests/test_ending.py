"""What must hold when something goes wrong or is stopped: no program left running, no message lost, no half file."""
import http.client
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
from matinee import app, media, plan, render, scan
from tests.test_edit import HAVE, film, ready, settings


def children():
    """The ffmpeg programs this one started and that still run."""
    out = subprocess.run(["ps", "-o", "pid=,stat=,comm=", "--ppid", str(os.getpid())], capture_output=True, text=True).stdout
    return [x for x in out.splitlines() if "ffmpeg" in x and "Z" not in x.split()[1]]


class Line(unittest.TestCase):
    def test_each_answer_on_a_kept_line_has_its_own_policy(self):
        app.Handler.key = "k"
        s = app.Server(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        c = http.client.HTTPConnection("127.0.0.1", s.server_address[1])

        def ask(path, way="GET", body=None):
            c.request(way, path, body, {"x-matinee": "k"})
            r = c.getresponse()
            r.read()
            return r.getheader("content-security-policy")
        try:
            with mock.patch.object(app, "movie"), mock.patch.object(app.summary, "facts"), mock.patch.object(app.summary, "page", return_value="<p>"):
                first = ask("/")
                line = c.sock
                strict = ask("/api/summary?id=x")
                self.assertIn("default-src 'none'", strict)
                self.assertEqual(ask("/"), first)
                self.assertEqual(ask("/api/summary?id=x"), strict)
                ask("/api/nothing", "POST", "{}")
                self.assertEqual(ask("/"), first)
                self.assertIs(c.sock, line)   # or nothing was tested
            self.assertIn("default-src 'self'", first)
        finally:
            c.close()
            s.shutdown()
            s.server_close()


@unittest.skipUnless(sys.platform == "linux", "only Linux counts pipes")
class Pipes(unittest.TestCase):
    def test_many_pipes_held_open(self):
        """Another program of the same person holds so many pipes that Linux refuses a wide one."""
        hog = subprocess.Popen([sys.executable, "-c", """
import fcntl, os, resource, sys
n = resource.getrlimit(resource.RLIMIT_NOFILE)[1]
resource.setrlimit(resource.RLIMIT_NOFILE, (min(n, 9000), n))
held = []
try:
    while len(held) < 4000:
        held.append(os.pipe())
        try:
            fcntl.fcntl(held[-1][1], fcntl.F_SETPIPE_SZ, 1 << 20)
        except PermissionError:
            break
except OSError:
    pass
print("full", flush=True)
sys.stdin.read()
"""], stdin=-1, stdout=-1)
        try:
            hog.stdout.readline()
            r, w = os.pipe()
            try:
                import fcntl
                fcntl.fcntl(w, fcntl.F_SETPIPE_SZ, 1 << 20)
                self.skipTest("this account may have as many pipes as it likes")
            except PermissionError:
                pass
            finally:
                os.close(r)
                os.close(w)
            with tempfile.TemporaryDirectory() as t:
                t = Path(t)
                film(t / "film.mkv", secs=10)
                i, d = ready(t, t / "film.mkv")
                p = plan.make(t, i, d, [], settings(mine=[{"id": "a", "way": "cut", "a": 3, "b": 5}]))
                self.assertTrue(Path(render.export(scan.Folder(t), i, d, p, settings(), t / "out.mkv", have=HAVE)["file"]).exists())
        finally:
            hog.stdin.close()
            hog.wait()
            hog.stdout.close()

    def test_a_program_that_may_not_run_says_so(self):
        with tempfile.NamedTemporaryFile() as f, self.assertRaises(PermissionError):
            media.popen([f.name], stdin=-1, pipesize=1 << 20)


@unittest.skipIf(sys.platform == "win32", "counts programs with ps")
class Ends(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = tempfile.TemporaryDirectory()
        cls.dir = t = Path(cls.t.name)
        film(t / "film.mkv", secs=40)
        cls.info, cls.data = ready(t, t / "film.mkv")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(t / "film.mkv"), "-c:v", "copy", "-c:a", "aac", str(t / "proxy.mp4")], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.t.cleanup()

    def plan(self, **k):
        return plan.make(self.dir, self.info, self.data, [], settings(**k))

    def export(self, stop, **k):
        return render.export(scan.Folder(self.dir), self.info, self.data, self.plan(**k), settings(), self.dir / "out.mkv", stop=stop, have=HAVE)

    def left(self):
        return sorted(x.name for x in self.dir.iterdir() if x.name != "encode.log")

    def test_a_failed_preview_leaves_nothing(self):
        before = self.left()
        for name in ("frames", "layout_of"):
            with self.subTest(name), mock.patch.object(render, name, side_effect=PermissionError(1, "no")), self.assertRaises(PermissionError):
                render.preview(scan.Folder(self.dir), self.info, self.data, self.plan(), settings(), (200, 300), self.dir / "clip.part.mp4")
            self.assertEqual(children(), [])
            self.assertEqual(self.left(), before)

    def test_stop_does_not_wait_for_a_slow_encoder(self):
        """An encoder that takes nothing any more, as under a heavy load: Stop must not wait for it."""
        before, halt, real = self.left(), threading.Event(), media.popen

        def popen(args, **k):
            if k.get("stderr") is not None and "rawvideo" in args and k.get("stdin") == -1:
                threading.Timer(1, halt.set).start()
                return real(["sleep", "60"], **k)
            return real(args, **k)
        with mock.patch.object(media, "popen", popen):
            began = time.time()
            with self.assertRaises(media.Stopped):
                self.export(halt.is_set)
        self.assertLess(time.time() - began, 10)
        self.assertEqual(children(), [])
        self.assertEqual(self.left(), before)

    def test_stop_does_not_wait_for_a_slow_model(self):
        """Under a heavy load one look by a model takes a minute."""
        before, end, go = self.left(), time.time() + 1.5, threading.Event()
        d = {**self.data, "words": [[10.0, 10.5, "damn", 0.9]]}
        p = plan.make(self.dir, self.info, d, [], settings())
        p["lifts"] = [{"a": 10.0, "b": 10.5, "text": "damn", "ids": ["x"], "what": []}]
        with mock.patch.object(render, "clean_words", lambda *a: go.wait(30) and []):
            with self.assertRaises(media.Stopped):
                render.export(scan.Folder(self.dir), self.info, d, p, settings(), self.dir / "out.mkv", stop=lambda: time.time() > end, have=HAVE)
        took = time.time() - end
        go.set()
        self.assertLess(took, 5)
        self.assertEqual(self.left(), before)

    def test_stop_at_any_moment(self):
        before = self.left()
        for wait in (0, 0.1, 0.3, 0.6, 1):
            with self.subTest(wait):
                end = time.time() + wait
                try:
                    Path(self.export(lambda: time.time() > end)["file"]).unlink()
                except media.Stopped:
                    pass
                self.assertEqual(children(), [])
                self.assertEqual(self.left(), before)

    def test_programs_of_other_threads_belong_to_the_work(self):
        with self.assertRaises(ZeroDivisionError), media.kin():
            t = threading.Thread(target=media.along(lambda: media.popen(["sleep", "60"])))
            t.start()
            t.join()
            p = media.KIN.get().all[0]
            self.assertIsNone(p.poll())
            1 / 0
        self.assertIsNotNone(p.poll())


if __name__ == "__main__":
    unittest.main()
