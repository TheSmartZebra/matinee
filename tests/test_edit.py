"""Builds a small film with a flash and a beep on every second, edits it, and measures the finished file."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent.parent))
from matinee import app, catalog, media, models, plan, render, scan

HAVE = {"h264": "libx264", "hevc": "libx265"}


def film(path, rate="24000/1001", secs=40, extra=()):
    """Every 2-second shot has its own grey; each second starts with 2 white frames and a short beep."""
    vf = f"color=s=320x180:r={rate}:d={secs},format=gray,geq=lum='if(lt(mod(T\\,1)\\,0.08)\\,235\\,30+mod(floor(T/2)*37\\,120)+X/16)',format=yuv420p"
    af = f"aevalsrc='if(lt(mod(t\\,1)\\,0.08)\\,0.8*sin(2*PI*1000*t)\\,0.002*sin(2*PI*90*t))':d={secs}:s=48000"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", vf, "-f", "lavfi", "-i", af, "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "flac", *extra, str(path)], check=True)


def beats(path):
    """Times of flashes and beeps in a file."""
    i = media.probe(path)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", "scale=16:9,format=gray", "-f", "rawvideo", "-"], capture_output=True).stdout
    y = np.frombuffer(raw, np.uint8).reshape(-1, 144).mean(1)
    x = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", "8000", "-f", "f32le", "-"], capture_output=True).stdout, np.float32)
    e = np.sqrt(np.convolve(x ** 2, np.ones(40) / 40, "same")) > 0.2
    up = lambda b: np.flatnonzero(b[1:] & ~b[:-1]) + 1
    return up(y > 190) / float(media.fps(i)), up(e) / 8000, len(y)


def ready(folder, path, cues=()):
    """A scan's result without running the big models."""
    i = media.probe(path)
    f, n = float(media.fps(i)), 0
    p, size = render.frames(i, 16, 10, "yuv420p")
    grey = []
    while len(b := p.stdout.read(size)) == size:
        grey.append(np.frombuffer(b, np.uint8)[:160].reshape(10, 16)[:9])
    p.stdout.close()
    p.wait()
    keep = np.repeat(np.array(grey)[..., None], 3, 3)
    np.save(folder / "keep.npy", keep)
    n = len(keep)
    edge = sorted({min(n, int(np.ceil(t * f - 1e-6))) for t in range(0, int(n / f) + 1, 2)})
    np.savez(folder / "scores.npz", env=np.full(int(n / f * 100), -50.0))
    d = {"frames": n, "every": 12, "stills": n // 12, "shots": [[a, b] for a, b in zip(edge, edge[1:] + [n]) if b > a], "words": [], "cues": list(cues), "language": "en", "found_words": [], "flashes": [], "bangs": []}
    return i, d


def settings(**k):
    return app.check_settings({"scenes": {}, "words": {}, **k})


class Sync(unittest.TestCase):
    def cut(self, spans, name="film.mkv", out="out.mkv", rate="24000/1001", extra=(), tweak=None, info=None):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            film(t / name, rate, extra=extra)
            folder = scan.Folder(t / "lib")
            i, d = ready(folder, t / name, [[1.0, 3.0, "Hello there"], [30.0, 32.0, "Damn it, run"]])
            i.update(info or {})
            s = settings(mine=[{"id": str(a), "way": "cut", "a": a, "b": b} for a, b in spans])
            p = plan.make(folder, i, d, [], s)
            if tweak:
                tweak(p)
            self.source = beats(t / name)[:2]
            r = render.export(folder, i, d, p, s, t / out, have=HAVE)
            v, a, n = beats(r["file"])
            return p, d, v, a, n, media.probe(r["file"])

    def check(self, p, d, v, a, n):
        self.assertEqual(n, render.layout_of(p, d["frames"])[1])
        # A flash can only start on a frame, so the film itself has a small lag; the edit must not add to it
        lag = lambda v, a: np.array([(t - a)[np.argmin(np.abs(t - a))] for t in v])
        usual, now = np.median(lag(*self.source)), lag(v, a)
        self.assertLess(abs(np.median(now) - usual), 0.012, "sound moved")
        self.assertLess(np.percentile(np.abs(now - usual), 90), 0.045)
        self.assertLess(abs(now[-1] - usual), 0.045, "sound drifted by the end")

    def test_no_cuts(self):
        p, d, v, a, n, _ = self.cut([])
        self.assertEqual(len(p["cuts"]), 0)
        self.check(p, d, v, a, n)

    def test_many_cuts_stay_in_sync(self):
        p, d, v, a, n, i = self.cut([(4.2, 5.5), (12.1, 13.3), (20.3, 23.9), (30.3, 33.8)])
        self.assertEqual(len(p["cuts"]), 4)
        self.assertTrue(all(c["clean"] for c in p["cuts"]))
        self.check(p, d, v, a, n)
        self.assertEqual(i["fps"], [24000, 1001])

    def test_cut_at_start_and_end(self):
        p, d, v, a, n, _ = self.cut([(0, 3), (36.5, 40)])
        self.assertEqual((p["cuts"][0]["a"], p["cuts"][-1]["b"]), (0, d["frames"]))
        self.check(p, d, v, a, n)

    def test_blend_keeps_sync(self):
        def tweak(p):
            for c in p["cuts"]:
                c["blend"] = 6
        p, d, v, a, n, _ = self.cut([(8.5, 9.5), (24.5, 25.5)], tweak=tweak)
        self.check(p, d, v, a, n)

    def test_mp4_25fps(self):
        p, d, v, a, n, i = self.cut([(6.1, 9.0)], "film.mp4", "out.mp4", "25", ("-c:a", "aac"))
        self.check(p, d, v, a, n)

    def test_surround_and_ten_bit(self):
        p, d, v, a, n, i = self.cut([(6.1, 9.0)], extra=("-pix_fmt", "yuv420p10le", "-af", "pan=5.1|FL=c0|FR=c0|FC=c0|LFE=0*c0|BL=0*c0|BR=0*c0", "-c:v", "libx264"))
        self.check(p, d, v, a, n)
        self.assertEqual((i["audio"][0]["channels"], i["vcodec"], i["pix"]), (6, "hevc", "yuv420p10le"))

    def test_uneven_frame_times(self):
        p, d, v, a, n, _ = self.cut([(10.1, 13.0)], extra=("-vf", "select='not(eq(mod(n,17),5))'", "-fps_mode", "vfr"), rate="30")
        self.assertEqual(n, render.layout_of(p, d["frames"])[1])
        self.assertLess(min(abs(a - v[-1])), 0.08)

    def test_nothing_left_is_refused(self):
        with self.assertRaisesRegex(RuntimeError, "nothing"):
            self.cut([(0, 40)])

    def test_dolby_vision_5_is_refused(self):
        with self.assertRaisesRegex(RuntimeError, "Dolby"):
            self.cut([(4, 6)], info={"dolby5": True})


class Plans(unittest.TestCase):
    def test_sound_join_level(self):
        """A join between two stretches of equal hiss keeps the level: no dip, no bump."""
        rng, f, n = np.random.default_rng(1), 24.0, 24 * 20
        x = rng.normal(0, 0.1, (48000 * 20, 2)).astype(np.float32)
        p = {"cuts": [{"a": 120, "b": 240, "shift": 0.1, "fade": 0.9, "blend": 0}]}
        y = np.concatenate(list(render.sound_out(x, p, n, f)))
        self.assertEqual(len(y), 48000 * 15)
        lev = 20 * np.log10(np.sqrt((y[: len(y) // 2400 * 2400].reshape(-1, 4800) ** 2).mean(1)))
        self.assertLess(lev.max() - lev.min(), 0.8)

    def test_subtitles(self):
        p = {"cuts": [{"a": 240, "b": 480, "blend": 0}]}
        lifts = [{"a": 31.0, "b": 31.3, "text": "damn"}]
        s = render.subtitles([[1, 2, "Hi"], [11, 15, "Gone"], [9, 12, "Half gone"], [30, 32, "Well, damn, look"], [40, 41, "Damn!"]], p, 24.0, lifts)
        self.assertNotIn("Gone\n", s)
        self.assertIn("00:00:20,000 --> 00:00:22,000", s)
        self.assertNotIn("damn,", s)

    def test_subtitle_spellings(self):
        def left(cue, said, what, **k):
            return render.subtitles([[1, 3, cue]], {"cuts": []}, 24.0, [{"a": 1.5, "b": 1.8, "text": said, "what": [what]}], **k).split("\n")[2:3]
        for cue, said, what, stays in (("You fucking idiot", "fuckin", "fword", "You idiot"), ("God damn it", "goddamn", "deity", "it"), ("Goddamn it", "God damn", "deity", "it"), ("Sh*t! Run", "shit", "strong", "Run"),
                                       ("f--- you", "fuck", "fword", "you"), ("<i>Damn</i>, look", "damn", "mild", "<i></i>, look"), ("My God! Look", "oh my god", "deity", "Look")):
            got = left(cue, said, what)[0]
            self.assertEqual(got.lstrip("!, "), stays.lstrip("!, "), cue)

    def test_subtitle_times(self):
        s = render.subtitles([[1.9997, 3, "a"], [18, 22, "end"], [21, 22, "late"]], {"cuts": []}, 24.0, total=20)
        self.assertIn("00:00:02,000 -->", s)
        self.assertIn("--> 00:00:20,000", s)
        self.assertNotIn("late", s)

    def test_own_choices_outlive_a_new_scan(self):
        scene = lambda id, a, b, what="blood": {"id": id, "kind": "scene", "what": what, "name": what, "strength": 3, "a": a, "b": b, "note": "", "sure": .9}
        word = lambda id, a, text="damn": {"id": id, "kind": "word", "what": "mild", "name": "", "a": a, "b": a + 8, "start": a / 24, "end": a / 24 + .3, "text": text, "note": "", "sure": .9}
        old = [scene("s", 100, 200), scene("k", 500, 560), word("w", 1000), word("v", 1040)]
        _, picks, marks = plan.carry(old, {"s": "remove", "k": "keep", "w": "keep"}, {}, 24)
        new = [scene("s2", 90, 180), scene("k2", 505, 555), word("v2", 1041), word("w2", 1001)]
        found, picks2, marks2 = plan.carry(new, picks, marks, 24)
        self.assertEqual(picks2, {"s2": "remove", "k2": "keep", "w2": "keep"})
        new[0] = {**new[0], "b": 200}   # all of what they removed stays removed
        self.assertEqual((found, set(marks2)), (new, set(picks2)))
        self.assertEqual(plan.carry([scene("big", 0, 2000)], {"k": "keep"}, marks, 24)[1], {"k": "keep"})   # one kept moment doesn't keep the whole scene
        found, picks3, marks3 = plan.carry([], picks, marks, 24)   # no longer found: what they removed still goes
        self.assertEqual([(x["id"], x["by"]) for x in found], [("s", "you")])
        self.assertEqual(plan.carry([], picks3, marks3, 24)[0], found)

    def test_a_marked_stretch_is_not_joined_to_a_word(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            film(t / "a.mkv", secs=8)
            folder = scan.Folder(t / "lib")
            i, d = ready(folder, t / "a.mkv")
            mine = [{"id": str(a), "way": "mute", "a": a, "b": b} for a, b in ((1.0, 3.0), (3.05, 4.0))]
            word = {"kind": "word", "what": "strong", "id": "w", "a": 48, "b": 60, "start": 2.0, "end": 2.5, "text": "jerk", "sure": 1, "strength": 2}
            p = plan.make(folder, i, d, [word], settings(mine=mine, words={"strong": True}))
            self.assertEqual(sorted((x["text"], x["a"]) for x in p["lifts"])[-1], ("jerk", 2.0))
            self.assertTrue(all(x["text"] in ("", "jerk") for x in p["lifts"]))

    def test_limits(self):
        x = {"id": "a", "kind": "scene", "what": "blood", "strength": 2, "sure": .9, "by": "review"}
        for limit, gone in ((0, False), (1, False), (2, False), (3, True), (4, True)):
            s = settings(scenes={"blood": limit})
            self.assertEqual(plan.wanted(x, s), gone, limit)
        self.assertFalse(plan.wanted(x, settings(scenes={"blood": 4}, picks={"a": "keep"})))
        self.assertTrue(plan.wanted(x, settings(picks={"a": "remove"})))


class Words(unittest.TestCase):
    def hits(self, text, custom=()):
        return [(h["what"], h["text"].lower()) for h in scan.match([[i * .3, i * .3 + .25, w, 1] for i, w in enumerate(text.split())], custom)]

    def test_found(self):
        for text, what in {"Oh my goodness, look": "gentle", "Oh my God!": "deity", "What the hell?": "mild", "You f***ing idiot": "fword", "Move your asses!": "strong", "Bullshit.": "strong",
                           "Goddammit": "deity", "gosh": "gentle", "Shut up!": "insult", "I'll kill you": "threat", "Jesus Christ": "deity", "oh, heavens": "gentle", "darn it": "gentle", "Mother fucker": "fword", "a piece of crap": "mild", "He's a son of a bitch": "strong"}.items():
            self.assertIn(what, [h[0] for h in self.hits(text)], text)

    def test_left_alone(self):
        for text in ("Hello there", "Pass the class", "A glass of water", "Shell collecting", "I assume so", "Scunthorpe", "butter and buttons", "He'll come", "a cocktail in the cockpit", "analysis", "Moby Dick", "God bless you", "fuchsia dress", "peacock", "grape juice", "therapist", "Dickens"):
            self.assertEqual(self.hits(text), [], text)

    def test_spellings(self):
        for text, what in {"'shit' he said": "strong", "'Hell' is here": "mild", "*shit*": "strong", "_damn_ it": "mild", "batshit": "strong", "half-assed": "strong", "you a-hole": "strong", "sonofabitch": "strong",
                           "unfuckingbelievable": "fword", "f-ing thing": "fword", "f'ing": "fword", "effin' thing": "fword", "eff off": "fword", "effing": "fword", "ohmygod": "deity", "omigod": "deity", "God! Look": "deity",
                           "sh!t": "strong", "b!tch": "strong", "a$$": "strong", "f@#k you": "fword", "f--- you": "fword", "h*ll": "mild", "g*ddamn it": "deity", "c***": "strong", "Shut - up": "insult", "Shut … up": "insult",
                           "Jesus, is that you?": "deity", "dickwad": "sexual", "sexy": "sexual", "damnation": "mild", "Shiiit!": "strong"}.items():
            self.assertIn(what, [h[0] for h in self.hits(text)], text)

    def test_more_that_is_said(self):
        for text, what in {"God, this is awful": "deity", "God, you're annoying": "deity", "God, make it stop": "deity", "God, are you stupid?": "deity", "for the love of God": "deity", "a god-awful mess": "deity", "Lord have mercy": "deity", "screw off": "mild", "you're screwed": "mild", "he's screwing her": "mild",
                           "kicked in the balls": "sexual", "you hoes": "sexual", "hey mofo": "fword", "homo": "slurs", "a negro": "slurs", "you towelhead": "slurs", "sod it": "strong", "you suck up": "mild", "go hang yourself": "threat"}.items():
            self.assertIn(what, [h[0] for h in self.hits(text)], text)
        for text in ("tit for tat", "rape seed oil", "Dyke Road", "a coon hound", "gypsy moth", "a cock-eyed plan", "the breast stroke", "breaststroke", "Homo sapiens", "tennis balls", "she screwed on the lid", "the garden hoes", "it sucks up the dust",
                     "Thank God, this is over", "Lord have mercy upon us", "God, hear our prayer", "Thank you God, for everything", "God, make me brave", "God, are you listening?", "God, keep us safe", "God, I'm so thankful", "rakes and hoes", "your balls are over there",
                     "he lost his balls in the pond", "he screwed the lid on", "O God, hear our prayer", "the negro league", "throw the balls to me", "he screwed it in", "hang yourself a coat"):
            self.assertEqual(self.hits(text), [], text)

    def test_everyday_talk(self):
        for text, what in {"you redskin": "slurs", "he slept with him": "sexual", "a stripper": "sexual", "they molest people": "sexual", "what a pervert": "sexual", "that's bullcrap": "strong", "you nitwit": "insult",
                           "some LSD": "substance", "a glass of bourbon": "substance", "he was hanged": "threat", "I'll poison him": "threat"}.items():
            self.assertIn(what, [h[0] for h in self.hits(text)], text)
        for text in ("a chink in the armor", "Doctor Fuchs", "the Virgin Islands", "breast cancer", "dead tired", "the battery died", "dying to meet you", "fat free", "jerk chicken", "three little pigs", "my friend Dick",
                     "I slept with the light on", "a shrimp cocktail", "a stab at it", "a fool's errand"):
            self.assertEqual(self.hits(text), [], text)

    def test_names_and_faith_stay(self):
        for text in ("Dick Van Dyke", "Uncle Dick", "In Jesus' name", "Jesus loves you", "Christ is risen", "dear Lord, bless this food", "my God is good", "my dear Lord Grantham", "God, please help", "cock-a-doodle-doo", "the cock crowed", "cock the gun",
                     "a blue tit", "the dam broke", "a sextet", "lustre", "the naked eye", "a bloody nose", "fire retardant", "niggardly", "spic and span", "an ass and a colt", "the craps table", "Peppa Pig", "the Ugly Duckling",
                     "killer whale", "the Dead Sea", "root beer", "blast furnace", "thank goodness", "f-stop", "shiitake", "God bless us", "the baby Jesus", "price a$ 5"):
            self.assertEqual(self.hits(text), [], text)

    def test_said_with_a_pause(self):
        at = lambda *w: [h["what"] for h in scan.match([[t, t + .3, x, 1] for t, x in w])]
        self.assertEqual(at((0, "Oh…"), (2, "my"), (2.4, "God!")), ["deity"])
        self.assertEqual(at((0, "Jesus."), (2, "Christ!")), ["deity", "deity"])
        self.assertEqual(at((0, "Holy…"), (2, "shit!")), ["strong"])
        self.assertIn("mild", at((0, "What…"), (2, "the"), (2.4, "hell")))

    def test_subtitles_find_what_was_not_heard(self):
        w = [[2.8, 3.0, "Damn", 1], [3.0, 3.2, "you", 1]]
        got = scan.find_words(w, [[1, 2, "Go to hell"], [2.7, 4, "Damn you"]])
        self.assertEqual([x.get("by") for x in got], ["subtitles", None])
        self.assertEqual(len(scan.find_words(w, [[2.7, 5, "Damn you. Damn you!"]])), 2)
        self.assertEqual(scan.find_words([], [[1, 3, "DICK: Hello"]]), [])

    def test_whole_phrase_is_one(self):
        self.assertEqual(len(self.hits("oh my goodness")), 1)

    def test_own_words(self):
        self.assertEqual(self.hits("Look a clown and clowns", ["clown*"]), [("custom", "clown"), ("custom", "clowns")])
        self.assertEqual(self.hits("Don't look", ["don’t"]), [("custom", "don't")])

    @unittest.skipUnless((media.models() / "ced.csv").exists(), "needs the sound model's list of sounds (python pack/build.py fetches it)")
    def test_every_setting_exists(self):
        for p in catalog.PRESETS.values():
            self.assertEqual(set(p["scenes"]), set(catalog.SCENES))
            self.assertEqual(set(p["words"]), set(catalog.WORDS))
        names = set(models.labels())
        for k, v in catalog.SCENES.items():
            for s in v[4]:
                self.assertTrue(s in names, f'{k}: {s}')


if __name__ == "__main__":
    unittest.main()
