"""The installers' own packing: what goes in comes out, and damage is noticed."""
import hashlib
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PACK = Path(__file__).resolve().parent.parent / "pack"
sys.path.insert(0, str(PACK))
import pack  # noqa: E402

from matinee import media  # noqa: E402


def unpack(*args):
    return subprocess.run([sys.executable, "-I", str(PACK / "unpack.py"), *map(str, args)], capture_output=True, text=True)


class Packing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        t = cls.t = Path(cls.tmp.name)
        cls.was, cls.limits = {"models/numbers.onnx": os.urandom(5 << 20), "lib/code.so.1": b"\x7fELF" + bytes(300_000), "lib/empty.py": b"", "tool": b"#!/bin/sh\n", "été/ünï.txt": "é".encode() * 999}, (pack.WHOLE, pack.TOGETHER)
        for n, b in {**cls.was, "python/left out": b"x"}.items():
            (t / "in" / n).parent.mkdir(parents=True, exist_ok=True)
            (t / "in" / n).write_bytes(b)
        (t / "in/tool").chmod(0o755)
        if os.name != "nt":
            (t / "in/lib/code.so").symlink_to("code.so.1")
        pack.WHOLE = 2 << 20   # so that one file spans several blocks
        with open(t / "setup", "wb") as o:
            o.write(b"the front part")
            pack.pack(t / "in", o, t / "kept", skip=("python",))

    @classmethod
    def tearDownClass(cls):
        pack.WHOLE, pack.TOGETHER = cls.limits
        cls.tmp.cleanup()

    def test_round_trip(self):
        self.assertEqual(unpack("check", self.t / "setup").returncode, 0)
        r = unpack(self.t / "setup", self.t / "out")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("100%", r.stdout)
        for n, b in self.was.items():
            self.assertEqual((self.t / "out" / n).read_bytes(), b, n)
        self.assertFalse((self.t / "out/python").exists())
        if os.name != "nt":
            self.assertEqual((self.t / "out/tool").stat().st_mode & 0o777, 0o755)
            self.assertEqual(os.readlink(self.t / "out/lib/code.so"), "code.so.1")

    def test_damage(self):
        good = (self.t / "setup").read_bytes()
        for name, bad in {"cut short": good[:-5], "half": good[:len(good) // 2], "one byte": good[:1000] + bytes([good[1000] ^ 1]) + good[1001:], "empty": b""}.items():
            (self.t / "bad").write_bytes(bad)
            for args in (("check", self.t / "bad"), (self.t / "bad", self.t / "bad-out")):
                r = unpack(*args)
                self.assertEqual(r.returncode, 1, name)
                self.assertIn("Download it again", r.stderr, name)


@unittest.skipIf(os.name == "nt", "a Linux installer")
class Options(unittest.TestCase):
    def test_only_what_was_asked_for(self):
        """Help and unknown options change nothing: no folder is made, none is emptied."""
        with tempfile.TemporaryDirectory() as t:
            home, run = Path(t) / "home", Path(t) / "Matinee-linux.run"
            (home / ".local/opt/matinee.new").mkdir(parents=True)
            (home / ".local/opt/matinee").mkdir()
            (home / ".local/opt/matinee/matinee.sh").write_text("mine")
            run.write_bytes((PACK / "install-linux.sh").read_bytes().replace(b"@VERSION@", b"1.2.3").replace(b"@PYTHON@", b"1"))
            look = lambda: sorted((str(p), p.stat().st_mtime_ns) for p in home.rglob("*"))
            was, go = look(), lambda *a: subprocess.run(["sh", str(run), *a], env={"HOME": str(home), "PATH": os.environ["PATH"]}, capture_output=True, text=True)
            for args, code in ((["--help"], 0), (["-h"], 0), (["--version"], 2), (["--unistall"], 2), (["help"], 2), ([""], 2), (["--uninstall", "x"], 2), (["--help", "--uninstall"], 2)):
                r = go(*args)
                self.assertEqual((r.returncode, look()), (code, was), args)
                self.assertIn("--uninstall  remove", r.stderr if code else r.stdout)
            self.assertEqual(go("--uninstall").returncode, 0)
            self.assertFalse((home / ".local/opt/matinee").exists())

    def test_the_program_itself(self):
        with tempfile.TemporaryDirectory() as t:
            go = lambda *a: subprocess.run([sys.executable, "-B", "-m", "matinee", *a], cwd=PACK.parent, env={**os.environ, "MATINEE_HOME": t + "/x"}, capture_output=True, text=True, timeout=60)
            for args, code in ((["--help"], 0), (["--version"], 0), (["--nonsense"], 2), (["film.mkv", "--nonsense"], 2)):
                r = go(*args)
                self.assertEqual((r.returncode, bool(r.stderr)), (code, code == 2), (args, r.stderr))
            self.assertFalse(Path(t, "x").exists())


class SameModels(unittest.TestCase):
    def test_what_is_tested_is_what_ships(self):
        """The thresholds only fit the models in the installers: other copies give other answers."""
        for name, what in (("siglip2/vision.onnx", "SEES"), ("transnetv2.onnx", "CUTS")):
            sha = re.search(rf'^{what} = "(\w+)"', (PACK / "build.py").read_text("utf8"), re.M)[1]
            p = media.models() / name
            if p.exists():
                self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(), sha, f"{name} isn't the one that ships. Copy it from pack/stage-linux/models.")


if __name__ == "__main__":
    unittest.main()
