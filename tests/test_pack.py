"""The installers' own packing: what goes in comes out, and damage is noticed."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PACK = Path(__file__).resolve().parent.parent / "pack"
sys.path.insert(0, str(PACK))
import pack  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
