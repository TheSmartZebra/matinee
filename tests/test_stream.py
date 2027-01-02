"""The edited film made while someone watches: in sync, the same from wherever it is started, and without a trace of what was taken out."""
import tempfile
import threading
import time
import types
import unittest
from fractions import Fraction
from pathlib import Path
from unittest import mock

import numpy as np

from matinee import plan, render, scan, stream
from tests.test_edit import beats, film, ready, settings


class Film:
    """As much of a Movie as a stream needs."""
    def used(self):
        return self.settings

    def __init__(self, t, mine, rate="24000/1001", secs=40):
        film(t / "a.mkv", rate, secs)
        self.id, self.folder = "ab", scan.Folder(t / "x")
        self.info, self.data = ready(self.folder, t / "a.mkv")
        film(t / "x/proxy.mp4", rate, secs, ["-c:a", "aac"])
        self.found = []
        self.mine(mine)

    def mine(self, spans, **more):
        s = settings(**more, mine=[{"id": f"m{k}", "way": w, "a": a, "b": b} for k, (a, b, w) in enumerate(spans)])
        self.plan = plan.make(self.folder, self.info, self.data, self.found, s)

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

    def test_hidden_here_too(self):
        """Blurred, calmer and kept stretches look and sound as in the finished film, wherever the stream is entered."""
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            m = Film(t, [], "24")
            m.data["words"] = [[7.0, 8.4, "hello", 1]]
            m.found = [{"id": "f", "kind": "scene", "what": "flashing", "strength": 3, "a": 33 * 24, "b": 36 * 24, "start": 33, "end": 36}]
            m.mine([(4, 12, "cut"), (15, 19, "blur-off"), (24, 27, "calm")], lines=[{"id": "l1", "a": 7.0, "b": 8.4, "text": "hello", "from": 30 * 24, "n": 60}], picks={"f": "soften"})
            self.assertEqual((len(m.plan["covers"]), len(m.plan["veils"]), len(m.plan["evened"])), (1, 2, 1))
            small, w, h = render.light(m.folder, m.info)
            want = bytearray()
            total = render.picture_out(small, m.plan, m.data["frames"], w, h, "yuv420p", types.SimpleNamespace(write=want.extend), lambda x: None, lambda: False)
            want, size = np.frombuffer(want, np.uint8).reshape(total, -1), w * h * 3 // 2

            def voice(x, a, b, words):
                x[:] = 0.25   # so that it can be told from the film's own sound
            with mock.patch.object(stream.voice, "alone", voice):
                for first in (0, 1, 2, 3, 4, 5, 6):
                    s = stream.Show(m)
                    try:
                        v, a = s.tracks["v"], s.tracks["a"]
                        f = t / f"v{first}.mp4"
                        f.write_bytes(v.piece(-1) + v.piece(first))
                        got = np.frombuffer(render.media.run(["ffmpeg", "-v", "error", "-i", f, "-f", "rawvideo", "-pix_fmt", "yuv420p", "-"]), np.uint8).reshape(-1, size)
                        have = want[first * v.frames:][:len(got)]
                        self.assertLess(np.abs(got.astype(int) - have).mean(1).max(), 6, first)
                        if first in (1, 2):   # the line lies at about 4 to 5.6 s, the blur without sound at about 8.6 to 12.6 s
                            a.piece(first)
                            f.write_bytes(a.piece(-1) + a.piece(first))
                            x = np.frombuffer(render.media.run(["ffmpeg", "-v", "error", "-i", f, "-ac", "1", "-f", "f32le", "-"]), np.float32)
                            at = lambda p, q: x[int((p - first * a.long) * 48000):int((q - first * a.long) * 48000)]
                            part = at(4.5, 5.3) if first == 1 else at(9.2, 11.8)
                            self.assertGreater(len(part), 20000)
                            self.assertLess(np.abs(np.abs(part) - (0.25 if first == 1 else 0)).max(), 0.05)
                    finally:
                        s.rest()

    def test_what_still_flashes_is_told(self):
        with tempfile.TemporaryDirectory() as t:
            m = Film(Path(t), [], "24")
            m.found = [{"id": i, "kind": "scene", "what": w, "strength": s, "a": a * 24, "b": b * 24, "start": a, "end": b} for i, w, s, a, b in
                       (("f", "flashing", 3, 33, 36), ("g", "flashing", 1, 20, 22), ("h", "flashing", 2, 5, 7), ("i", "blood", 3, 25, 26))]
            at = lambda: stream.flashes(m, m.plan, m.data["frames"], 24.0)
            m.mine([(4, 12, "cut")], picks={"f": "keep", "g": "keep", "h": "keep"})
            self.assertEqual(len(at()), 1)
            self.assertAlmostEqual(at()[0], 25, delta=1)   # eight seconds are gone before it
            m.mine([], picks={"f": "soften", "h": "keep"})
            self.assertEqual(at(), [5])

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
