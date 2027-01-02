"""The quicker ways of reading and listening: used only when they work and agree, and never the end of a scan when they fail."""
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from matinee import chip, media, models, reader, scan
from tests.test_films import make

X = np.zeros(chip.SOUND, np.float32)


class FakeChip:
    """A chip whose answers are `off` from the right ones and take `each` seconds."""
    def __init__(self, off=0.0, each=0.0, fails=99):
        self.off, self.each, self.last, self.fails, self.calls, self.closed = off, each, each, fails, 0, False

    def due(self):
        return self.each

    def __call__(self, x):
        self.calls += 1
        if self.calls > self.fails:
            return None
        return right() + self.off * np.random.default_rng(1).standard_normal(chip.TAKEN).astype(np.float32)

    def close(self):
        self.closed = True


def right():
    return np.random.default_rng(0).standard_normal(chip.TAKEN).astype(np.float32)


class Ears(unittest.TestCase):
    def listen(self, c, times=4, roomy=True):
        slow = []

        def plain(x):
            slow.append(1)
            threading.Event().wait(0.02)
            return right()
        with mock.patch.object(chip, "Chip", lambda: c), mock.patch.object(chip, "place", lambda: ("", "")), mock.patch.object(models, "ROOMY", roomy), mock.patch.object(models, "_chip", None):
            f = models._faster(plain)
            for _ in range(times):
                self.assertGreater(float((np.asarray(f(X)) * right()).sum()), 0)
        return len(slow)

    def test_used_when_it_agrees(self):
        c = FakeChip(0.01)
        self.assertEqual(self.listen(c), 1)
        self.assertEqual(c.calls, 5)

    def test_not_used_when_it_differs(self):
        c = FakeChip(3.0)
        self.assertEqual(self.listen(c), 4)
        self.assertTrue(c.closed)

    def test_not_used_when_slower(self):
        self.assertEqual(self.listen(FakeChip(0.0, 9.0)), 4)

    def test_processor_takes_over(self):
        self.assertEqual(self.listen(FakeChip(0.0, 0.0, fails=3)), 3)

    def test_later_answers_are_watched(self):
        for wrong in (float("nan"), 3.0):
            class Turns(FakeChip):
                def __call__(self, x):
                    self.off = wrong if self.calls >= 3 else 0.0   # good at first
                    return super().__call__(x)
            with mock.patch.object(models, "SPOT", 2):   # the pieces after that come from the processor
                self.assertGreaterEqual(self.listen(Turns(0.0), 8), 6)

    def test_little_memory(self):
        c = FakeChip()
        self.assertEqual(self.listen(c, roomy=False), 4)
        self.assertEqual(c.calls, 0)

    def test_helper_that_ends(self):
        with mock.patch.object(chip.sys, "executable", "/bin/false" if not media.WIN else "where"):
            c = chip.Chip()
            self.assertIsNone(c(X))
            c.close()

    def test_blocks(self):
        q = np.arange(-64, 64, dtype=np.int8).reshape(2, 64)
        b = chip.packed(q, np.array([2.0, 4.0], np.float32))
        self.assertEqual((b.itemsize, b.shape), (34, (2, 2)))
        self.assertEqual((float(b["step"][1, 0]), b["q"][1, 1, -1]), (0.25, 63))


class Reading(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.t = Path(t.name)
        make(self.t / "a.mkv", size="1280x720", secs=10)
        self.info = {**media.probe(self.t / "a.mkv"), "duration": 200}

    def test_only_what_works(self):
        with mock.patch.object(reader, "WAYS", {reader.sys.platform: (("nonsense", "nonsense", "scale_nonsense=w={w}:h={h}", None),)}), mock.patch.object(reader, "TRY", 2):
            self.assertIsNone(reader.best({**self.info, "first": -79}))

    def test_a_way_is_compared(self):
        good = reader._look({**self.info, "duration": 10}, None)[0]
        self.assertTrue(reader._alike(good, good))
        self.assertFalse(reader._alike([255 - x for x in good], good))
        self.assertFalse(reader._alike([good[0][1:], *good[1:]], good))
        self.assertFalse(reader._alike(None, good))

    def test_sizes(self):
        way = ("x", "x", "small={w}x{h}", ("fast",))
        self.assertIn("small=854x480", reader.graph(self.info, way, "", 12, (27, 48))[1])
        self.assertIn("small=640x480", reader.graph({**self.info, "sar": "3:4"}, way, "", 12, (27, 48))[1])
        self.assertEqual(reader.graph({**self.info, "hdr": True}, way, "", 12, (27, 48))[2], reader.PLAIN)
        self.assertEqual(reader.graph(self.info, way, "", 12, (27, 48))[2], ("fast",))

    def test_small_films_stay(self):
        with mock.patch.object(reader, "_look", side_effect=AssertionError):
            self.assertIsNone(reader.best({**self.info, "width": 720, "height": 576}))
            self.assertIsNone(reader.best({**self.info, "interlaced": True}))

    def test_failure_half_way_is_read_again(self):
        ways, real = [], scan._pictures

        def pictures(*a):
            ways.append(a[-1])
            n = real(*a[:-1])
            if a[-1]:
                raise reader.Failed("")
            return n
        info = {**self.info, "duration": 10.0, "aindex": None, "audio": []}
        with mock.patch.object(reader, "best", lambda i: ("x", "y", "z", None)), mock.patch.object(scan, "_pictures", pictures), mock.patch.object(scan, "look", lambda p: np.zeros(768, np.float32)), \
                mock.patch.object(models, "run", lambda n, o, i: [np.zeros((1, 100, 1), np.float32)] * 2), mock.patch.object(scan, "quick_findings", lambda *a: []):
            d = scan.scan(scan.Folder(self.t / "lib"), info)
        self.assertEqual((ways, d["frames"]), ([("x", "y", "z", None), None], 240))


if __name__ == "__main__":
    unittest.main()
