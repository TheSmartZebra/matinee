"""Awkward films: colours, phone video, odd sizes, late subtitles, chapters, and the promise that no original is ever touched."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

from matinee import app, media, plan, render, scan
from tests.test_edit import HAVE, ready, settings


def ff(*a):
    return subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, a)], check=True, capture_output=True).stdout


def make(path, *extra, size="320x180", secs=12, rate=24, codec=("-c:v", "libx264", "-preset", "ultrafast", "-crf", "8"), inputs=()):
    ff("-f", "lavfi", "-i", f"testsrc2=s={size}:r={rate}:d={secs}", "-f", "lavfi", "-i", f"sine=440:d={secs}:r=48000", *inputs, "-map", "0:v", "-map", "1:a", *codec, "-c:a", "aac", *extra, path)


def planes(path, pix="yuv420p", vf="null"):
    i = media.probe(path)
    raw = np.frombuffer(ff("-i", path, "-vf", vf, "-pix_fmt", pix, "-f", "rawvideo", "-"), np.uint16 if "10" in pix else np.uint8)
    return raw.reshape(-1, i["width"] * i["height"] * 3 // 2).astype(np.float32)


class Films(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = Path(self.tmp.name)
        self.folder = scan.Folder(self.t / "lib")

    def tearDown(self):
        self.tmp.cleanup()

    def out(self, src, dest="out.mkv", cuts=(), cues=(), **k):
        i, d = ready(self.folder, src, cues)
        s = settings(mine=[{"id": str(a), "way": "cut", "a": a, "b": b} for a, b in cuts])
        p = plan.make(self.folder, i, d, [], s)
        return render.export(self.folder, i, d, p, s, self.t / dest, have=HAVE, **k), p, d, i

    def test_original_survives_any_name(self):
        src = self.t / "holiday.making.mkv"
        make(src)
        before = src.read_bytes()
        r, *_ = self.out(src, "holiday.mkv")
        self.assertEqual(src.read_bytes(), before)
        self.assertEqual(sorted(x.name for x in self.t.iterdir() if x.is_file()), ["holiday.making.mkv", "holiday.mkv"])
        self.assertEqual(Path(r["file"]).name, "holiday.mkv")

    def test_file_made_meanwhile_is_kept(self):
        src, late = self.t / "a.mkv", self.t / "out.mkv"
        make(src)
        r, *_ = self.out(src, progress=lambda stage, f: late.write_text("mine") if stage == "check" and not late.exists() else None)
        self.assertEqual((late.read_text(), Path(r["file"]).name), ("mine", "out 2.mkv"))

    def test_colours_stay(self):
        cases = {"bt709": ("yuv420p", "tv", "bt709", "bt709", "bt709"), "full": ("yuvj420p", "pc", "bt709", "bt709", "bt709"), "old": ("yuv420p", "tv", "smpte170m", "smpte170m", "smpte170m"), "hdr": ("yuv420p10le", "tv", "bt2020nc", "smpte2084", "bt2020"), "hlg": ("yuv420p10le", "tv", "bt2020nc", "arib-std-b67", "bt2020")}
        for name, (pix, rng, space, trc, prim) in cases.items():
            with self.subTest(name):
                src = self.t / f"{name}.mkv"
                make(src, "-vf", f"scale=out_range={rng}:out_color_matrix={space},format={pix},setparams=range={rng}:colorspace={space}:color_trc={trc}:color_primaries={prim}", secs=3,
                     codec=("-c:v", "libx265", "-preset", "ultrafast", "-crf", "8", "-x265-params", "log-level=error") if "10" in pix else ("-c:v", "libx264", "-preset", "ultrafast", "-crf", "8"))
                r, *_ = self.out(src, f"{name}-out.mkv")
                deep = "yuv420p10le" if "10" in pix else pix
                a, b = planes(src, deep), planes(r["file"], deep)
                self.assertLess(np.abs(a - b).mean() / (4 if "10" in pix else 1), 1.6, "colours moved")
                self.assertLess(abs(float((a - b).mean())) / (4 if "10" in pix else 1), 0.3, "brightness moved")
                self.assertEqual({k: v for k, v in media.probe(r["file"])["color"].items() if k != "color_range" or v}, {"color_range": rng, "color_space": space, "color_transfer": trc, "color_primaries": prim})

    def test_phone_video_stands_upright(self):
        make(self.t / "flat.mp4", secs=3)
        ff("-display_rotation", "90", "-i", self.t / "flat.mp4", "-c", "copy", self.t / "phone.mp4")
        r, _, _, i = self.out(self.t / "phone.mp4")
        o = media.probe(r["file"])
        self.assertEqual((i["width"], i["height"], o["width"], o["height"]), (180, 320, 180, 320))

    def test_odd_size_and_rgb(self):
        make(self.t / "odd.mkv", "-vf", "scale=321:181", "-pix_fmt", "yuv444p", secs=3)
        i = media.probe(self.t / "odd.mkv")
        self.folder.write("info.json", i)
        n, _ = scan._pictures(self.folder, i, lambda x: None, lambda: False)
        self.assertEqual(n, 72)
        make(self.t / "rgb.mkv", "-pix_fmt", "gbrp", secs=2, codec=("-c:v", "ffv1"))
        r, *_ = self.out(self.t / "rgb.mkv", "rgb-out.mkv")
        see = lambda p: np.frombuffer(ff("-i", p, "-vf", "scale=in_color_matrix=auto,format=rgb24", "-f", "rawvideo", "-"), np.uint8).astype(np.float32)
        self.assertLess(np.abs(see(self.t / "rgb.mkv") - see(r["file"])).mean(), 8)

    def test_late_subtitle_and_chapters(self):
        (self.t / "m").write_text(";FFMETADATA1\ntitle=Secret\n[CHAPTER]\nTIMEBASE=1/1\nSTART=0\nEND=10\ntitle=One\n[CHAPTER]\nTIMEBASE=1/1\nSTART=10\nEND=20\ntitle=Two; more\n")
        src = self.t / "a.mkv"
        make(src, "-map_metadata", "2", "-map_chapters", "2", secs=20, inputs=("-i", self.t / "m"))
        r, *_ = self.out(src, cues=[[1, 2, "Hi"], [18, 22, "Bye"]])
        self.assertEqual([c["title"] for c in media.probe(r["file"])["chapters"]], ["One", "Two; more"])
        self.assertNotIn(b"Secret", ff("-i", r["file"], "-f", "ffmetadata", "-"))

    def test_subtitles_in_two_languages(self):
        src = self.t / "a.mkv"
        make(src, secs=6)
        for dest in ("two.mkv", "two.mp4"):
            i, d = ready(self.folder, src, [[1, 2, "Good evening"]])
            d.update(language="fr", cues_in="en", own_cues=[[1, 2, "Bonsoir"]])
            s = settings()
            r = render.export(self.folder, i, d, plan.make(self.folder, i, d, [], s), s, self.t / dest, have=HAVE)
            self.assertEqual([x["language"] for x in media.probe(r["file"])["subs"]], ["fre", "eng"])
            self.assertIn(b"Bonsoir", ff("-i", r["file"], "-map", "0:s:0", "-f", "srt", "-"))
            self.assertIn(b"Good evening", ff("-i", r["file"], "-map", "0:s:1", "-f", "srt", "-"))

    def test_preview_shows_the_edit(self):
        """Each frame's number is written in its brightness, so a removed frame can't hide."""
        src = self.t / "a.mkv"
        ff("-f", "lavfi", "-i", "color=s=320x180:r=24:d=16,format=yuv420p,geq=lum='20+mod(N\\,200)':cb=128:cr=128", "-f", "lavfi", "-i", "sine=440:d=16:r=48000", "-c:v", "libx264", "-crf", "4", src)
        i, d = ready(self.folder, src)
        (self.folder / "proxy.mp4").write_bytes(b"")
        ff("-i", src, "-c:v", "libx264", "-crf", "4", "-c:a", "aac", self.folder / "proxy.mp4")
        s = settings(mine=[{"id": "x", "way": "cut", "a": 6, "b": 8}])
        p = plan.make(self.folder, i, d, [], s)
        c = p["cuts"][0]
        render.preview(self.folder, i, d, p, s, (c["a"], c["b"]), self.t / "p.mp4")
        got = planes(self.t / "p.mp4")[:, :320 * 180].mean(1)
        want = np.array([20 + k % 200 for k in [*range(c["a"] - 96, c["a"]), *range(c["b"], c["b"] + 96)]])
        self.assertEqual(len(got), len(want) - c["blend"])
        if not c["blend"]:
            self.assertLess(np.abs(got - want).max(), 3)

    def test_own_cut_is_what_was_asked(self):
        src = self.t / "a.mkv"
        make(src, secs=2)
        r, p, d, _ = self.out(src, cuts=[(0.9, 1.1)])
        self.assertLess(p["cuts"][0]["b"] - p["cuts"][0]["a"], 24)
        self.assertGreater(r["seconds"], 0.9)

    @unittest.skipIf(os.name == "nt", "Windows names are always readable")
    def test_unreadable_file_name(self):
        make(self.t / "a.mkv", secs=2)
        os.rename(self.t / "a.mkv", os.fsencode(self.t) + b"/caf\xe9.mkv")
        lib, app.LIB = app.LIB, self.t / "library"
        try:
            m = app.Movie.open(os.fsdecode(os.fsencode(self.t) + b"/caf\xe9.mkv"))
            json.dumps(m.view(), ensure_ascii=False).encode("utf8", "surrogatepass")
            again = app.Movie(m.id)
            self.assertTrue(Path(again.info["path"]).exists())
        finally:
            app.LIB = lib


class Broken(unittest.TestCase):
    """A film that can't be read to its end must never pass as finished."""
    setUp, tearDown = Films.setUp, Films.tearDown

    def export(self, i, d):
        s = settings()
        return render.export(self.folder, i, d, plan.make(self.folder, i, d, [], s), s, self.t / "out.mkv", have=HAVE)

    def test_a_broken_off_film_is_not_finished(self):
        for what in ("both", "v", "a"):
            with self.subTest(what):
                whole = self.t / "whole.mkv"
                make(whole)
                i, d = ready(self.folder, whole)
                d["sound"] = 12.0
                if what == "v":
                    ff("-t", 5, "-i", whole, "-i", whole, "-map", "0:v", "-map", "1:a", "-c", "copy", self.t / "short.mkv")
                elif what == "a":
                    ff("-i", whole, "-t", 5, "-i", whole, "-map", "0:v", "-map", "1:a", "-c", "copy", self.t / "short.mkv")
                else:
                    b = whole.read_bytes()
                    (self.t / "short.mkv").write_bytes(b[:len(b) // 2])
                with self.assertRaisesRegex(RuntimeError, "read to its end"):
                    self.export({**i, "path": str(self.t / "short.mkv")}, d)
                self.assertEqual([x.name for x in self.t.iterdir() if x.name.startswith((".matinee", "out"))], [])

    def test_a_missing_last_picture_is_repeated(self):
        make(self.t / "whole.mkv")
        i, d = ready(self.folder, self.t / "whole.mkv")
        d["frames"] += 3
        d["shots"][-1][1] += 3
        self.assertEqual(self.export(i, d)["frames"], 12 * 24 + 3)

    def test_an_error_while_lifting_is_told(self):
        """It used to be taken for the encoder giving up, and then nothing ever ended."""
        make(self.t / "whole.mkv")
        i, d = ready(self.folder, self.t / "whole.mkv")
        s, real = settings(), render.clean_words
        p = plan.make(self.folder, i, d, [], s)
        p["lifts"] = [{"a": 5.0, "b": 5.5, "text": "x", "sure": 1, "ids": []}]

        def full(*a, **k):
            raise OSError(28, "No space left on device")
        render.clean_words = full
        try:
            with self.assertRaises(OSError):
                render.export(self.folder, i, d, p, s, self.t / "out.mkv", have=HAVE)
        finally:
            render.clean_words = real

    def test_scan_notices_a_film_that_breaks_off(self):
        make(self.t / "whole.mkv")
        i = media.probe(self.t / "whole.mkv")
        real = os.stat
        seen = []

        def grew(p, *a, **k):   # a download that is still going on
            s = real(p, *a, **k)
            if str(p) == i["path"]:
                seen.append(1)
                if len(seen) > 1:
                    return os.stat_result([*s[:6], s.st_size + 1, *s[7:10]])
            return s
        scan.os.stat = grew
        try:
            with self.assertRaisesRegex(RuntimeError, "went away or changed"):
                scan._pictures(self.folder, i, lambda x: None, lambda: False, lambda x, last: None)
        finally:
            scan.os.stat = real


class Silences(unittest.TestCase):
    def test_a_stretch_the_person_marked_counts_every_word_in_it(self):
        real, said = (render.models.words, render.voice.lift), []
        render.models.words = lambda x, language, offset=0: [[4.0, 4.3, "before", 1], *said, [6.5, 6.9, "after", 1]]
        render.voice.lift = lambda audio, spans, words, strength=1: [spans[0]]
        x = [{"a": 5.0, "b": 6.0, "text": "", "sure": 1, "ids": ["m"]}]
        try:
            state = lambda: render.clean_words(np.full((12 * 48000, 2), 0.05, np.float32), x, [], settings())[0]["state"]
            self.assertEqual(state(), "removed")
            said.append([5.2, 5.6, " Anything.", 1])
            self.assertEqual(state(), "check this one")
            lifted, tries = [], []   # nobody spoke there, and the model makes something up afterwards
            render.models.words = lambda x, language, offset=0: [[5.1, 5.9, "you.", 1]] if lifted else []
            render.voice.lift = lambda audio, spans, words, strength=1: (lifted.append(1), tries.append(strength), spans[0])[2:]
            self.assertEqual((state(), tries), ("removed", [1]))
        finally:
            render.models.words, render.voice.lift = real


if __name__ == "__main__":
    unittest.main()
