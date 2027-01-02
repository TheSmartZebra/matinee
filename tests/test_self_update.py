"""Matinee puts a newer version in its own place only when asked, and only with exactly the file GitHub lists."""
import hashlib
import io
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from matinee import app, media, update, window


class Update(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.t = Path(t.name)
        self.app, self.place = self.t / "my apps" / "matinee", self.t / "data/update"
        self.app.mkdir(parents=True)
        (self.app / "matinee.sh").write_text("#!/bin/sh\necho old > \"$(dirname \"$0\")/../opened\"\n")
        (self.app / "matinee.sh").chmod(0o755)
        self.jobs = app.Jobs()
        window.QUIT.clear()
        self.addCleanup(window.QUIT.clear)
        for p in (mock.patch.object(update, "PLACE", self.place), mock.patch.object(media, "BUNDLE", self.app), mock.patch.object(update.news, "newer", lambda: "9.9.9"), mock.patch.object(update, "NEEDS", 1), mock.patch.object(update, "FAILED", "")):
            p.start()
            self.addCleanup(p.stop)

    def answers(self, body, sha=None):
        """What GitHub would say: the list first, then the file."""
        listed = json.dumps({"assets": [{"name": "Matinee-linux.run", "size": len(body), "digest": "sha256:" + (sha or hashlib.sha256(body).hexdigest())}]}).encode()
        asked = []

        def urlopen(q, **k):
            asked.append(q.full_url)
            r = io.BytesIO(listed if "api.github.com" in q.full_url else body)
            r.status = 200
            return r
        p = mock.patch.object(update.urllib.request, "urlopen", urlopen)
        p.start()
        self.addCleanup(p.stop)
        return asked

    def finish(self):
        end = time.time() + 20
        while self.jobs.busy() and time.time() < end:
            time.sleep(0.05)
        return self.jobs.now

    @unittest.skipUnless(sys.platform == "linux", "the Linux way")
    def test_from_the_button_to_the_new_version(self):
        new = b'#!/bin/sh\nprintf \'#!/bin/sh\\necho new > "$(dirname "$0")/../opened"\\n\' > "$MATINEE_APP/matinee.sh"\n'
        asked = self.answers(new)
        old = subprocess.Popen(["sleep", "2"])   # stands for the Matinee that is closing
        with mock.patch.object(update.os, "getpid", lambda: old.pid):
            update.start(self.jobs, app.fetch)
            self.assertEqual(self.finish()["state"], "done", self.jobs.now)
            self.assertTrue(window.QUIT.wait(10))
        self.assertFalse((self.app.parent / "opened").exists())   # not before the old one is gone
        old.wait()
        end = time.time() + 20
        while not (self.app.parent / "opened").exists() and time.time() < end:
            time.sleep(0.1)
        time.sleep(0.2)
        self.assertEqual((self.app.parent / "opened").read_text(), "new\n")
        self.assertEqual(asked, ["https://api.github.com/repos/TheSmartZebra/matinee/releases/tags/v9.9.9", "https://github.com/TheSmartZebra/matinee/releases/download/v9.9.9/Matinee-linux.run"])

    @unittest.skipUnless(sys.platform == "linux", "the Linux way")
    def test_a_wrong_file_is_never_started(self):
        self.answers(b"something else", "0" * 64)
        with mock.patch.object(update, "launch") as launch:
            update.start(self.jobs, app.fetch)
            self.assertEqual(self.finish()["state"], "failed")
            time.sleep(0.5)
        launch.assert_not_called()
        self.assertFalse(window.QUIT.is_set())
        self.assertEqual(list(self.place.iterdir()), [])

    def test_after_the_start(self):
        self.place.mkdir(parents=True)
        (self.place / "wanted.json").write_text('"9.9.9"')
        update.tidy()
        self.assertEqual(update.FAILED, "9.9.9")   # still the old version: say so, and keep the download
        self.assertTrue(self.place.exists())
        (self.place / "wanted.json").write_text(json.dumps(app.VERSION))
        with mock.patch.object(update.news, "newer", lambda: None):
            update.tidy()
        self.assertEqual(update.FAILED, "")
        self.assertFalse(self.place.exists())

    def test_only_where_it_is_installed(self):
        (self.app / "matinee.sh").unlink()
        self.assertIsNone(update.here())
        with self.assertRaises(RuntimeError):
            update.start(self.jobs, app.fetch)
        with mock.patch.object(update.sys, "platform", "darwin"), mock.patch.object(media, "WIN", False):
            for place, ok in (("Applications/Matinee.app", True), ("private/AppTranslocation/x/Matinee.app", False)):
                inside = self.t / place / "Contents/Resources"
                inside.mkdir(parents=True)
                with mock.patch.object(media, "BUNDLE", inside):
                    self.assertEqual(bool(update.here()), ok)


if __name__ == "__main__":
    unittest.main()
