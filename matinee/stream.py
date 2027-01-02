"""The edited film as a stream that is made while someone watches, so that what was taken out is never sent.

Nothing is written to disk: a few seconds of picture and sound wait in memory and are forgotten again. The film is cut up
into pieces of about four seconds on a fixed grid of the edited film. Picture and sound come from two encoders, and a jump to
another place starts them anew there. Browsers join the pieces themselves (Media Source), Apple's play them as HLS.

Made by the same code as the finished film, from the light copy, with one difference: removed words are silenced, not lifted
out, because lifting takes too long to do while watching.
"""
import copy
import hashlib
import json
import struct
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction

import numpy as np

from . import VERSION, captions, media, render, voice
from .media import RATE

PACKET, PIECE = 1024, 188     # AAC samples in a packet, packets in a piece: 4.01 seconds
SETTLE = 3                    # seconds worked out before the first wanted picture, so a blend or fade around it is right
AHEAD, KEEP, IDLE = 5, 12, 40  # pieces made ahead of the last one asked for, pieces kept behind it, seconds until the encoders end


CHANGES = ("cuts", "lifts", "softs", "veils", "covers", "evened")   # all in a plan that is seen or heard


class Gone(Exception):
    """Asked for something of an edit that has changed, or past the end."""


class Quiet(render.Reel):
    """The film's sound with the removed words silenced, and kept lines without what their scene sounded like."""
    def __init__(self, info, plan, start, kept=()):
        self.lifts = plan["lifts"]
        super().__init__(info, render.softer(plan), kept, start=start)

    def _more(self):
        had = self.end
        super()._more()
        if self.end == had:
            return
        x, ease = self.parts[-1], int(0.01 * RATE)
        for l in self.lifts:
            a, b = int((l["a"] - 0.1) * RATE) - had, int((l["b"] + 0.06) * RATE) - had
            if b + ease > 0 and a - ease < len(x):
                i, j = max(0, a - ease), min(len(x), b + ease)
                at = np.arange(i, j)
                x[i:j] *= np.clip(np.maximum(a - at, at - b) / ease, 0, 1)[:, None].astype(np.float32)


VOICES, VOICE_TURN, AT_WORK = {}, threading.Lock(), ThreadPoolExecutor(1)   # kept lines that were made lately, and who makes them


def kept_lines(small, plan, data, f):
    """For each line whose scene is gone: (first sample, a function that gives its voice alone), as in the finished film. Made
    beforehand, because it takes longer than a moment; while it isn't ready the line is silent, never the sound of its scene."""
    def make(a, b):
        i, j, lo = int((a - 0.1) * RATE), int((b + 0.1) * RATE), max(0.0, a - 1.5)
        reel = render.Reel(small, render.softer(plan), start=lo, length=b + 1.5 - lo)
        try:
            x = reel[reel.zero:int((b + 1.5) * RATE)]
        finally:
            reel.close()
        voice.alone(x, a - lo, b - lo, [[w[0] - lo, w[1] - lo] for w in data["words"]])
        return x[max(0, i) - reel.zero:j - reel.zero]

    def line(c):
        a, b = c["a"] / f, c["b"] / f
        key = (small["path"], small["aindex"], c["a"], c["b"], json.dumps(render.softer(plan)))
        with VOICE_TURN:
            if key not in VOICES:
                while len(VOICES) > 20:
                    VOICES.pop(next(iter(VOICES)))
                VOICES[key] = AT_WORK.submit(make, a, b)
            job = VOICES[key]
        first = max(0, int((a - 0.1) * RATE))

        def get():
            try:
                return job.result(20)
            except Exception:
                return np.zeros((int((b + 0.1) * RATE) - first, render._layout(small)[0]), np.float32)
        return first, get
    return [line(c) for c in plan.get("covers", [])] if small["aindex"] is not None else []


class _From:
    """A reel counted from where it starts, as sound_out() wants it."""
    def __init__(self, reel):
        self.reel = reel

    def __getitem__(self, s):
        return self.reel[s.start + self.reel.zero:s.stop + self.reel.zero]


def enter(plan, n, k):
    """Where to start reading to make the edited film from its picture k on: (frame of the film, edited pictures to leave out).
    It starts a little early and inside a kept part, so that every join from there on comes out as in the whole film."""
    parts, _ = render.layout_of(plan, n)
    a, _, at = next(p for p in reversed(parts) if p[2] <= k)
    return a + k - at


def boxes(b):
    """(type, whole box) for each complete MP4 box at the start of b, and how many bytes they take."""
    out, at = [], 0
    while at + 8 <= len(b):
        size = int.from_bytes(b[at:at + 4], "big")
        if size < 8 or at + size > len(b):
            break
        out.append((bytes(b[at + 4:at + 8]), bytes(b[at:at + size])))
        at += size
    return out, at


def moved(moof, by):
    """The same piece, later by so many ticks: the encoder always believes it starts at zero."""
    i = moof.index(b"tfdt") + 4
    fmt, size = (">Q", 8) if moof[i] == 1 else (">I", 4)
    return moof[:i + 4] + struct.pack(fmt, struct.unpack(fmt, moof[i + 4:i + 4 + size])[0] + by) + moof[i + 4 + size:]


class Run:
    """One encoder at work, from one piece on."""
    def __init__(self, track, first):
        self.track, self.at, self.over, self.halt = track, first, False, threading.Event()
        self.p = media.popen(track.command(), stdin=-1, stdout=-1, bufsize=0)
        self.threads = [threading.Thread(target=f, args=(first,), daemon=True) for f in (self._feed, self._read)]
        for t in self.threads:
            t.start()

    def _feed(self, first):
        try:
            with media.kin():
                self.track.make(first, self)
        except (OSError, ValueError, RuntimeError, render.Stopped):
            pass   # stopped, or the film can't be read any further; what is there stays
        finally:
            try:
                self.p.stdin.close()
            except OSError:
                pass

    def _read(self, n):
        t, buf, head, moof, late = self.track, bytearray(), b"", b"", n * self.track.ticks
        while b := self.p.stdout.read(1 << 16):
            buf += b
            got, used = boxes(buf)
            del buf[:used]
            for kind, box in got:
                if kind in (b"ftyp", b"moov"):
                    head += box
                    if kind == b"moov":
                        with t.more:
                            t.head = t.head or head
                            t.more.notify_all()
                elif kind == b"moof":
                    moof = moved(box, late)
                elif kind == b"mdat":
                    with t.more:
                        while not self.halt.is_set() and n > t.asked + AHEAD:
                            t.more.wait(1)
                        if self.halt.is_set():
                            return
                        t.pieces[n] = moof + box
                        n += 1
                        self.at = n
                        for k in [k for k in t.pieces if k < t.asked - KEEP or k > t.asked + 4 * AHEAD]:
                            del t.pieces[k]
                        t.more.notify_all()
        with t.more:
            self.over = True
            t.more.notify_all()

    def stop(self):
        self.halt.set()
        with self.track.more:
            self.track.more.notify_all()
        self.p.kill()
        for t in self.threads:
            t.join(5)
        self.p.stdout.close()
        self.p.wait()


class Track:
    """Picture or sound, in pieces."""
    def __init__(self, show):
        self.show, self.pieces, self.head, self.asked, self.run = show, {}, b"", 0, None
        self.more, self.turn, self.used = threading.Condition(), threading.Lock(), time.time()

    def piece(self, n):
        """Bytes of piece n; n = -1 gives the head that every player needs first."""
        if n >= self.count:
            raise Gone()
        self.used = time.time()
        with self.turn:   # one place at a time; a second asker waits for the first
            with self.more:
                if n < 0 and self.head:
                    return self.head
                if n in self.pieces:
                    self.asked = max(n, self.asked) if n >= self.asked - 2 else n
                    self.more.notify_all()
                    return self.pieces[n]
                if n >= 0:
                    self.asked = n
                    self.more.notify_all()
                near = self.run and not self.run.over and (n < 0 or self.run.at <= n <= self.run.at + 2)
            if not near:
                self.rest()
                self.run = Run(self, max(0, n))
            end = time.time() + 30
            with self.more:
                while not (self.head if n < 0 else n in self.pieces):
                    if self.run.over and n == self.count - 1:
                        return b""   # rounding: there was nothing left for a last piece
                    if self.run.over or time.time() > end:
                        raise RuntimeError("The film can't be shown from there.")
                    self.more.wait(1)
                return self.head if n < 0 else self.pieces[n]

    def rest(self):
        if self.run:
            self.run.stop()
            self.run = None


class Picture(Track):
    def __init__(self, show):
        super().__init__(show)
        f = show.fps
        self.frames = max(1, round(4 * f))
        self.ticks, self.scale = self.frames * f.denominator, f.numerator
        self.count, self.long = -(-show.total // self.frames), float(self.frames / f)

    def command(self):
        s, f = self.show, self.show.fps
        return [media.tool("ffmpeg"), "-nostdin", "-v", "quiet", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{s.w}x{s.h}", "-r", f"{f.numerator}/{f.denominator}", *media.colour(s.small), "-i", "-", *media.colour(s.small),
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-maxrate", "4M", "-bufsize", "8M", "-profile:v", "main", "-bf", "0", "-threads", "4", "-g", self.frames, "-keyint_min", self.frames, "-sc_threshold", "0",
                "-video_track_timescale", self.scale, "-movflags", "+frag_keyframe+empty_moov+default_base_moof", "-flush_packets", "1", "-f", "mp4", "-"]

    def make(self, piece, run):
        s, k = self.show, piece * self.frames
        early = round(SETTLE * s.fps)   # only where a join is near: pictures take the most time
        k0 = max(0, k - early) if any(k - early < at <= k for _, _, at in render.layout_of(s.plan, s.n)[0][1:]) else k
        first, skip = enter(s.plan, s.n, k0), k - k0

        class Sink:
            left = skip

            def write(self, b):
                if self.left:
                    self.left -= 1
                    return
                b = memoryview(b)
                while len(b):   # a raw pipe may take a part only
                    b = b[run.p.stdin.write(b):]
        render.picture_out(s.small, render.nearby(s.plan, first, s.n), s.n - first, s.w, s.h, "yuv420p", Sink(), lambda x: None, run.halt.is_set, first)


class Sound(Track):
    def __init__(self, show):
        super().__init__(show)
        self.ticks = PIECE * PACKET
        self.end = int(round(show.total / show.fps * RATE))
        self.count, self.long = -(-self.end // self.ticks), self.ticks / RATE

    def command(self):
        return [media.tool("ffmpeg"), "-nostdin", "-v", "quiet", "-f", "f32le", "-ar", RATE, "-ac", self.show.ch, "-i", "-", "-c:a", "aac", "-b:a", "160k", "-ac", "2",
                "-movflags", "+empty_moov+default_base_moof", "-frag_duration", int((PIECE - 0.3) * PACKET / RATE * 1e6), "-flush_packets", "1", "-f", "mp4", "-"]

    def make(self, piece, run):
        s, t = self.show, piece * self.ticks
        k0 = max(0, int(t / RATE * s.fps) - round(SETTLE * s.fps))
        first = enter(s.plan, s.n, k0)
        # An AAC encoder puts one packet of silence in front of its sound; leaving as much out keeps sound and picture together
        skip = t - int(round(k0 / s.fps * RATE)) + PACKET
        reel = Quiet(s.small, s.plan, float(first / s.fps), s.lines)
        try:
            for b in render.sound_out(_From(reel), render.nearby(s.plan, first, s.n), s.n - first, float(s.fps), RATE):
                if run.halt.is_set():
                    return
                b, skip = b[skip:], max(0, skip - len(b))
                b = memoryview(np.clip(b, -1, 1).astype(np.float32).tobytes())
                while len(b):
                    b = b[run.p.stdin.write(b):]
        finally:
            reel.close()


def flashes(m, plan, n, f):
    """Where the edited film still flashes in a way that can trigger seizures, in its own seconds. Asked about before it plays."""
    soft, out = {i for c in plan.get("evened", []) for i in c["ids"]}, []
    parts, _ = render.layout_of(plan, n)
    for x in m.found or []:
        if x["what"] == "flashing" and x.get("strength", 0) >= 2 and x["id"] not in soft:
            at = next((s + max(0, x["a"] - a) for a, b, s in parts if a < x["b"] and b > x["a"]), None)
            if at is not None:
                out.append(round(at / f, 2))
    return sorted(out)


class Show:
    """One film in one state of its edit, for one viewer."""
    def __init__(self, m):
        plan = m.edit()
        if plan is None or not (m.folder / "proxy.mp4").exists():
            raise RuntimeError("Go through the film first.")
        self.key, self.film = key_of(m), m.id
        self.plan, self.n = copy.deepcopy(plan), m.data["frames"]
        self.fps = media.fps(m.info)
        self.small, self.w, self.h = render.light(m.folder, m.info)
        _, self.total = render.layout_of(self.plan, self.n)
        if self.total < 1:
            raise RuntimeError("With these settings nothing of the film would be left.")
        self.flashes = flashes(m, self.plan, self.n, float(self.fps))
        self.cues = captions.edited(m)
        self.lines = kept_lines(self.small, self.plan, m.data, float(self.fps))
        self.tracks = {"v": Picture(self)}
        if self.small["aindex"] is not None:
            self.ch = render._layout(self.small)[0]
            self.tracks["a"] = Sound(self)

    def about(self):
        """What a player has to know. The head of the picture says how it was encoded."""
        head = self.tracks["v"].piece(-1)
        i = head.index(b"avcC") + 5
        kind = {"v": f'video/mp4; codecs="avc1.{head[i:i + 3].hex()}"', "a": 'audio/mp4; codecs="mp4a.40.2"'}
        return {"key": self.key, "long": round(float(self.total / self.fps), 3), "altered": any(self.plan.get(k) for k in CHANGES), "width": self.w, "height": self.h, "cues": self.cues, "flashes": self.flashes,
                "tracks": {k: {"type": kind[k], "count": t.count, "long": t.long} for k, t in self.tracks.items()}}

    def playlist(self, name, query=""):
        """The same for players that want HLS."""
        q = "?" + query if query else ""
        if name == "film":
            a = self.about()
            kinds = ",".join(t["type"].split('"')[1] for t in a["tracks"].values())
            sound = f'#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="a",NAME="Sound",DEFAULT=YES,AUTOSELECT=YES,URI="a.m3u8{q}"\n' if "a" in self.tracks else ""
            return f'#EXTM3U\n#EXT-X-VERSION:7\n#EXT-X-INDEPENDENT-SEGMENTS\n{sound}#EXT-X-STREAM-INF:BANDWIDTH=4200000,RESOLUTION={self.w}x{self.h},CODECS="{kinds}"{",AUDIO=" + chr(34) + "a" + chr(34) if sound else ""}\nv.m3u8{q}\n'
        t = self.tracks[name]
        whole = float(self.total / self.fps)
        rows = "".join(f"#EXTINF:{min(t.long, max(0.02, whole - i * t.long)):.5f},\n{name}{i}.m4s{q}\n" for i in range(t.count))
        return f'#EXTM3U\n#EXT-X-VERSION:7\n#EXT-X-TARGETDURATION:{int(t.long) + 1}\n#EXT-X-PLAYLIST-TYPE:VOD\n#EXT-X-MEDIA-SEQUENCE:0\n#EXT-X-MAP:URI="{name}.mp4{q}"\n{rows}#EXT-X-ENDLIST\n'

    def rest(self, idle=0):
        for t in self.tracks.values():
            if time.time() - t.used >= idle:
                with t.turn:
                    t.rest()


def key_of(m):
    p = m.edit()
    return hashlib.sha1(json.dumps([VERSION, m.id, m.info["aindex"], m.data["frames"], [p.get(k) for k in CHANGES], p.get("cut_words")]).encode()).hexdigest()[:12] if p else ""


class Hall:
    """Who is watching what. Each viewer has one film at a time, and only a few can watch at once."""
    def __init__(self, seats=3):
        self.shows, self.lock, self.seats, self.broom = {}, threading.Lock(), seats, None

    def show(self, viewer, m):
        """The film as it is edited now."""
        with self.lock:
            s = self.shows.get(viewer)
            if not s or s.key != key_of(m):
                if not s and len([x for x in self.shows.values() if time.time() - x.tracks["v"].used < IDLE]) >= self.seats:
                    raise RuntimeError("Too many screens are watching already.")
                new = Show(m)
                if s:
                    s.rest()
                s = self.shows[viewer] = new
            if not self.broom:
                self.broom = threading.Thread(target=self._sweep, daemon=True)
                self.broom.start()
            return s

    def ask(self, viewer, m, name, query=""):
        """(bytes, type) for one address under /watch/: about.json, film.m3u8, or <key>/v3.m4s and the like"""
        if name == "about.json":
            return json.dumps(self.show(viewer, m).about()).encode(), "application/json"
        if name == "film.m3u8":
            s = self.show(viewer, m)
            return s.playlist("film", query).replace('URI="', f'URI="{s.key}/').replace("\nv.m3u8", f"\n{s.key}/v.m3u8").encode(), "application/vnd.apple.mpegurl"
        key, _, name = name.partition("/")
        s = self.shows.get(viewer)
        if not s or s.key != key or key != key_of(m):
            raise Gone()
        kind, _, end = name.partition(".")
        t = s.tracks.get(kind[:1])
        if not t or not (kind[1:] == "" or kind[1:].isdecimal() and len(kind) < 8):
            raise Gone()
        if end == "m3u8" and kind[1:] == "":
            return s.playlist(kind, query).encode(), "application/vnd.apple.mpegurl"
        if end == "mp4" and kind[1:] == "":
            return t.piece(-1), "video/mp4"
        if end == "m4s" and kind[1:]:
            return t.piece(int(kind[1:])), "video/mp4"
        raise Gone()

    def leave(self, *viewers):
        with self.lock:
            gone = [self.shows.pop(v) for v in (viewers or list(self.shows)) if v in self.shows]
        for s in gone:
            s.rest()

    def _sweep(self):
        while True:
            time.sleep(5)
            with self.lock:
                all_ = list(self.shows.items())
            for v, s in all_:
                s.rest(IDLE)
                if all(time.time() - t.used > 3600 for t in s.tracks.values()):
                    self.leave(v)
