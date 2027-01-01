"""The edited film made while someone watches: in sync, the same from wherever it is started, and without a trace of what was taken out."""
import tempfile
import threading
import time
import types
import unittest
from fractions import Fraction
from pathlib import Path

import numpy as np

from matinee import plan, render, scan, stream
from tests.test_edit import beats, film, ready, settings


class Film:
    """As much of a Movie as a stream needs."""
    def __init__(self, t, mine, rate="24000/1001", secs=40):
        film(t / "a.mkv", rate, secs)
        self.id, self.folder = "ab", scan.Folder(t / "x")
        self.info, self.data = ready(self.folder, t / "a.mkv")
        film(t / "x/proxy.mp4", rate, secs, ["-c:a", "aac"])
        self.mine(mine)

    def mine(self, spans):
        s = settings(mine=[{"id": f"m{k}", "way": w, "a": a, "b": b} for k, (a, b, w) in enumerate(spans)])
        self.plan = plan.make(self.folder, self.info, self.data, [], s)

    def edit(self):
        return self.plan


def joined(show, t, name, first=0):
    """Picture and sound pieces as a player puts them together."""
    out = {}
    for k, x in show.tracks.items():
        out[k] = t / f"{name}-{k}.mp4"
        out[k].write_bytes(x.piece(-1) + b"".join(x.piece(n) for n in range(first, x.count)))
    both = t / f"{name}.mkv"
    render.media.run(["ffmpeg", "-v", "error", "-y", "-copyts", "-i", out["v"], "-copyts", "-i", out["a"], "-map", "0:v", "-map", "1:a", "-c", "copy", both])
    return both


class Stream(unittest.TestCase):
    def test_in_sync_and_the_same_from_anywhere(self):
        for rate in ("24000/1001", "25"):
            with tempfile.TemporaryDirectory() as t:
                t = Path(t)
                m = Film(t, [(3.2, 9.4, "cut"), (15, 15.9, "cut"), (21, 27.5, "cut")], rate)
                s = stream.Show(m)
                try:
                    see, hear, n = beats(joined(s, t, "whole"))
                    hear = hear[hear > 0.5]   # the film's very first beep has no flash to go with it
                    self.assertLessEqual(abs(n - s.total), 1)
                    self.assertEqual(len(see), len(hear))
                    self.assertLess(np.abs(see - hear).max(), 0.045)
                    self.assertGreater(len(see), 20)
                    p = s.tracks["v"]
                    self.assertEqual(p.count, -(-s.total // p.frames))
                    # Asked for from the middle, a fresh encoder gives the same place of the film at the same time
                    for first in (2, 4):
                        again = stream.Show(m)
                        try:
                            for k, x in again.tracks.items():
                                time_of = lambda b: int.from_bytes(b[b.index(b"tfdt") + 8:b.index(b"tfdt") + 16], "big")
                                x.piece(first)
                                self.assertEqual(time_of(x.piece(first)), first * x.ticks, k)
                            both = joined(again, t, f"from{first}", first)
                            i = render.media.probe(both)
                            see2, hear2, n2 = beats(both)
                            self.assertEqual(n2, s.total - first * p.frames, i["fps"])
                            late = first * p.long
                            self.assertLess(max(min(abs(see - (x + late))) for x in see2), 0.03)
                        finally:
                            again.rest()
                finally:
                    s.rest()

    def test_removed_parts_are_never_sent(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            m = Film(t, [(4, 12, "cut"), (20, 22, "mute")])
            s = stream.Show(m)
            try:
                see, hear, n = beats(joined(s, t, "whole"))
                self.assertLess(n, 33 * 24)
                gone = [x for x in see if min(abs(hear - x), default=9) > 0.1]   # flashes without their beep: the silenced stretch
                self.assertEqual(len(gone), 2)
            finally:
                s.rest()

    def test_hall(self):
        with tempfile.TemporaryDirectory() as t:
            m = Film(Path(t), [(4, 12, "cut")], secs=20)
            h = stream.Hall(seats=1)
            try:
                a = h.show("tv", m).about()
                self.assertTrue(a["altered"] and a["tracks"]["v"]["type"].startswith('video/mp4; codecs="avc1.4d'))
                self.assertIn(b"v.m3u8?k=1", h.ask("tv", m, "film.m3u8", "k=1")[0])
                self.assertIn(b"#EXTINF", h.ask("tv", m, a["key"] + "/v.m3u8")[0])
                self.assertIn(b"moof", h.ask("tv", m, a["key"] + "/v1.m4s")[0][:16])
                for bad in ("v99.m4s", "x0.m4s", "../about.json", "v-1.m4s", "v.m4s", "v1.mp4", "proxy.mp4", "v²:.m4s"):
                    with self.assertRaises(stream.Gone, msg=bad):
                        h.ask("tv", m, a["key"] + "/" + bad)
                with self.assertRaisesRegex(RuntimeError, "Too many"):
                    h.show("phone", m)
                m.mine([(5, 9, "cut")])   # the edit changed: nothing of the old one is given out any more
                with self.assertRaises(stream.Gone):
                    h.ask("tv", m, a["key"] + "/v1.m4s")
                self.assertNotEqual(h.show("tv", m).key, a["key"])
            finally:
                h.leave()
            self.assertEqual(h.shows, {})


if __name__ == "__main__":
    unittest.main()
