"""The scan with stand-in models: the same answers in one go or after a stop, nothing stale, and the last scan safe until the end."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from matinee import media, models, render, scan
from tests.test_edit import film


def eyes(batch):
    v = np.concatenate([batch.reshape(len(batch), -1)[:, :767], np.ones((len(batch), 1))], 1).astype(np.float32)
    return v / np.linalg.norm(v, axis=1, keepdims=True)


class Fake:
    """Models that answer at once and count how often they are asked."""
    def __init__(self):
        self.seen = self.heard = 0

    def run(self, name, outputs, inputs, gpu=True):
        x = inputs["input"]
        d = np.abs(np.diff(x[0].mean((1, 2, 3)), append=x[0, -1].mean()))
        return [(d / 255)[None, :, None]]

    def see(self, batch):
        self.seen += 1
        return eyes(batch)

    def hear(self, clips):
        return np.repeat(np.abs(clips).mean(1, keepdims=True), 527, 1).astype(np.float32)

    def listen(self, audio, tag="", tick=lambda f: None, known=None):
        if "x" not in known:
            self.heard += 1
            known["x"] = [[1.0, 1.4, tag or "hello", 0.9]]
        tick(1)
        return known["x"], "en"


class Scans(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t, self.fake = Path(self.tmp.name), Fake()
        self.on = [mock.patch.object(models, n, getattr(self.fake, n)) for n in ("run", "see", "hear", "listen")] + [mock.patch.object(scan, "quick_findings", lambda *a: [])]
        for p in self.on:
            p.start()
        film(self.t / "a.mkv", secs=20)
        self.info = media.probe(self.t / "a.mkv")

    def tearDown(self):
        for p in self.on:
            p.stop()
        self.tmp.cleanup()

    def go(self, name, info=None, **k):
        folder = scan.Folder(self.t / name)
        return folder, scan.scan(folder, info or self.info, **k)

    def stop_late(self, name, info=None):
        """Stops once most pictures have been looked at."""
        at = {}
        with self.assertRaises(scan.Stopped):
            self.go(name, info, progress=lambda s, f: at.update({s: f}), stop=lambda: at.get("look", 0) > 0.6 and at.get("hear", 0) == 1)

    def test_shots_and_files(self):
        folder, d = self.go("one")
        self.assertEqual([d["shots"][0][0], *(b for _, b in d["shots"])], [*(a for a, _ in d["shots"]), d["frames"]])
        self.assertEqual(sorted(x.name for x in folder.dir.iterdir()), ["info.json", "keep.npy", "proxy.mp4", "quick.json", "scan.json", "scores.npz", "stills"])
        self.assertEqual(len(list((folder / "stills").iterdir())), d["stills"])
        z, i = np.load(folder / "scores.npz"), media.probe(folder / "proxy.mp4")
        self.assertEqual((len(z["vecs"]), len(i["audio"])), (d["stills"], 1))

    def test_goes_on_after_a_stop(self):
        whole, a = self.go("whole")
        self.stop_late("half")
        self.fake.seen = self.fake.heard = 0
        self.assertEqual([scan.begun(self.t / x, self.info) for x in ("whole", "half", "none")], [False, True, False])
        half, b = self.go("half")
        self.assertEqual((a, self.fake.heard), (b, 0))
        self.assertLess(self.fake.seen, a["stills"] * 0.8)
        for k in ("vecs", "sounds", "env"):
            self.assertTrue(np.array_equal(np.load(whole / "scores.npz")[k], np.load(half / "scores.npz")[k]))

    def test_nothing_stale(self):
        self.stop_late("x")
        self.fake.heard = 0
        other = json.loads(json.dumps(self.info))
        other["audio"].append({**other["audio"][0], "language": "spa"})   # the same sound under another name is enough here
        other["audio"][-1]["index"] = other["aindex"]
        other["audio"].pop(0)
        other["aindex"], other["audio"][0]["index"] = 1, 1
        key = scan.Kept(scan.Folder(self.t / "x" / "new"), other)
        self.assertEqual(len(key.vecs) > 0, True)
        film(self.t / "a.mkv", secs=20, rate="25")   # another film under the same name
        again = scan.Kept(scan.Folder(self.t / "x" / "new"), {**self.info})
        self.assertEqual((again.vecs, again.words, again.cuts), ({}, {}, {}))
        third = scan.Kept(scan.Folder(self.t / "x" / "new"), {**other, "aindex": 2})
        self.assertEqual((third.vecs, third.words), ({}, {}))

    def test_last_scan_safe_until_the_end(self):
        folder, d = self.go("keep")
        folder.write("review.json", {"0": {}})
        self.stop_late("keep")
        self.assertEqual((folder.read("scan.json"), folder.read("review.json")), (json.loads(json.dumps(d)), {"0": {}}))
        self.assertEqual(len(list((folder / "stills").iterdir())), d["stills"])
        real = Path.replace

        def cut_off(a, b):   # the power goes while the files are being moved
            if a.name == "stills" and a.parent.name == "new":
                raise KeyboardInterrupt
            return real(a, b)
        with mock.patch.object(Path, "replace", cut_off), self.assertRaises(KeyboardInterrupt):
            self.go("keep")
        self.assertEqual((folder.read("scan.json"), folder.read("review.json")), (None, None))
        self.assertEqual(self.go("keep")[1], d)

    def test_stop_while_sorting(self):
        folder, d = self.go("sort")
        at = []
        with self.assertRaises(scan.Stopped):
            self.go("sort", progress=lambda s, f: at.append(1) if (s, f) == ("sort", 1) else None, stop=lambda: bool(at))
        self.assertTrue(at)
        self.assertEqual(folder.read("scan.json"), json.loads(json.dumps(d)))
        self.fake.heard = 0
        self.assertEqual((self.go("sort")[1], self.fake.heard), (d, 0))

    def test_no_room(self):
        with mock.patch.object(scan.shutil, "disk_usage", lambda p: mock.Mock(free=1000)), self.assertRaisesRegex(RuntimeError, "free space"):
            self.go("full")

    def test_silent_film(self):
        i = {**self.info, "audio": [], "aindex": None}
        self.assertEqual((self.go("mute", i)[1]["words"]), [])


class Progress(unittest.TestCase):
    def test_camera_cuts_are_remembered(self):
        """The dict handed in, though empty at first, is the one that is filled: a stopped scan reads it again."""
        known = {}
        keep = np.zeros((200, 9, 16, 3), np.uint8)
        keep[100:] = 200
        models.Cuts(None, None, known).more(keep, end=True)
        self.assertEqual(len(known), 3)

    def test_long_talk_is_heard_to_its_end(self):
        """70 seconds of talk the first listen missed: every second is listened to again, and no word is there twice."""
        from unittest import mock
        import faster_whisper.vad as vad
        from types import SimpleNamespace as N
        heard = []

        def transcribe(x, **k):
            n = (len(x) - 12800) / 16000
            first = float(x[0]) * 1000
            heard.append((first, first + n))
            at = range(int(np.ceil(first)), int(first + n))
            return [N(s=first, words=at)], None
        timed = lambda segs, ok: [(t - s.s, t - s.s + 0.4, f"w{t}", 1) for s in segs for t in s.words]
        audio = (np.arange(70 * 16000) / 16000 / 1000).astype(np.float32)
        with mock.patch.object(vad, "get_speech_timestamps", lambda a, o: [{"start": 0, "end": len(a)}]), mock.patch.object(models, "whisper", lambda: N(transcribe=transcribe, stars=[])), mock.patch.object(models, "_timed", timed):
            words = [w[2] for w in models._missed(audio, [], "en", lambda f: None, {})]
        self.assertEqual(sorted(words, key=lambda w: int(w[1:])), [f"w{t}" for t in range(70)])


class Sound(unittest.TestCase):
    def test_resample(self):
        for up, down in ((147, 160), (160, 147), (1, 3)):
            t = np.arange(48000) / 48000
            y = media.resample(np.sin(2 * np.pi * 440 * t).astype(np.float32), up, down)
            want = np.sin(2 * np.pi * 440 * np.arange(len(y)) * down / up / 48000)
            self.assertLess(np.abs(y - want)[200:-200].max(), 2e-3)

    def test_lift_with_the_network(self):
        """A stand-in network that calls everything voice: the word goes, the rest stays, and the sides stay if the voice isn't there."""
        from unittest import mock
        from matinee import voice
        asked = []
        def all_voice(name, outputs, inputs, gpu=True):
            asked.append(inputs["spec"].shape)
            m = np.zeros_like(inputs["spec"])
            m[..., 0] = 1
            return [m]
        r = np.random.default_rng(3)
        with tempfile.TemporaryDirectory() as t, mock.patch.object(voice.models.media, "models", lambda: Path(t)), mock.patch.object(voice.models, "run", all_voice):
            (Path(t) / voice.NETWORK).touch()
            for ch in (1, 2, 6):
                x = (r.normal(size=(9 * 48000, ch)) * 0.05).astype(np.float32)
                y = x.copy()
                (a, b), = voice.lift(y, [(4.0, 4.5)], [])
                i, j = int((a + 0.05) * 48000), int((b - 0.05) * 48000)
                voices = [2] if ch == 6 else range(ch)
                self.assertLess(np.abs(y[i:j, voices]).max(), 1e-3)
                np.testing.assert_array_equal(x[:3 * 48000], y[:3 * 48000])
                np.testing.assert_array_equal(x[6 * 48000:], y[6 * 48000:])
                self.assertLess(max(s[1] for s in asked), 260)   # about two and a half seconds, not the whole stretch

    def test_lift_without_a_separator(self):
        """No separator file, or a broken one, must never stop an export; the word goes, the music stays."""
        from matinee import voice
        rng, t = np.random.default_rng(1), np.arange(48000 * 8) / 48000
        bed = np.stack([0.05 * np.sin(2 * np.pi * 330 * t) + 0.004 * rng.standard_normal(len(t)) for _ in range(2)], 1)
        say = 0.2 * sum(np.sin(2 * np.pi * 150 * k * t) / k for k in range(1, 9)) * ((t > 4) & (t < 4.5))
        had = voice.NETWORK
        try:
            for net in (None, "gone.onnx", "whisper/model.bin"):
                voice.NETWORK = net
                x = (bed + say[:, None]).astype(np.float32)
                voice.lift(x, [(4.0, 4.5)], [])
                a, b = int(4.05 * 48000), int(4.45 * 48000)
                self.assertLess(np.abs(x - bed)[a:b].std(), 0.3 * say[a:b].std())
                np.testing.assert_allclose(x[:3 * 48000], bed[:3 * 48000], atol=1e-4)
        finally:
            voice.NETWORK = had

    def test_reel(self):
        """Read in pieces, with a stretch replaced, the sound is the same to the sample."""
        with tempfile.TemporaryDirectory() as t:
            film(Path(t) / "a.mkv", secs=30)
            i = media.probe(Path(t) / "a.mkv")
            whole = render.Reel(i)
            x = whole[0:48000 * 40]
            whole.close()
            self.assertEqual(x.shape, (48000 * 30, 1))
            new = np.full((48000 * 6, 1), 0.5, np.float32)
            for at in (0, 100, 48000 * 9 + 7):
                reel = render.Reel(i, [{"a": 20, "b": 21}], [(at, lambda: new)])
                y = np.concatenate([reel[a:a + 30011] for a in range(0, 48000 * 40, 30011)])
                reel.close()
                want = x.copy()
                g = np.array(want[48000 * 20:48000 * 21])
                render.voice.soften(g, 0, 1)
                want[48000 * 20:48000 * 21] = g
                want[at:at + len(new)] = new
                self.assertTrue(np.array_equal(y, want))


if __name__ == "__main__":
    unittest.main()
