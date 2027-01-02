"""Makes the finished film. Picture frames flow through one single encode, so the file has no joins of its own."""
import json
import os
import queue
import re
import secrets
import shutil
import subprocess
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

import numpy as np

from . import flash, halves, joins as finer, lines, media, models, plan as planner, scan, tongues, veil, voice
from .media import RATE


Stopped = media.Stopped


# --- sound ---

def _layout(info):
    ch = next(s for s in info["audio"] if s["index"] == info["aindex"])["channels"]
    ch = 1 if ch == 1 else 2 if ch < 5 else 6 if ch < 8 else 8
    return ch, {1: "mono", 2: "stereo", 6: "5.1", 8: "7.1"}[ch]


class Reel:
    """The film's sound at 48 kHz, decoded as it is asked for and forgotten soon after, so hours of surround sound need
    neither memory nor disk space. It only runs forwards: reel[a:b] may go back a few seconds at most.
    `fixes` gives stretches that replace the film's own sound: (first sample, a function that returns the samples)."""
    BACK = 20 * RATE

    def __init__(self, info, softs=(), fixes=(), start=0.0, length=None):
        self.ch, self.layout = _layout(info)
        self.softs, self.fixes = softs, list(fixes)
        self.zero = int(round(start * RATE))
        seek = ["-ss", f"{start:.3f}"] if start else []
        self.p = media.popen([media.tool("ffmpeg"), "-nostdin", "-v", "error", *seek, *(["-t", f"{length:.3f}"] if length else []), "-i", info["path"], "-map", f"0:{info['aindex']}",
                              "-af", f"aresample={RATE}:async=1:first_pts=0,aformat=channel_layouts={self.layout}", "-f", "f32le", "-"], stdout=-1, stderr=subprocess.DEVNULL)
        self.parts, self.at, self.end, self.over = [], self.zero, self.zero, False   # parts hold samples at..end

    def _more(self):
        b = self.p.stdout.read(RATE * 4 * self.ch * 4)
        n = len(b) // (4 * self.ch)
        if not n:
            self.over = True
            return
        x = np.frombuffer(b, np.float32, n * self.ch).reshape(n, self.ch).copy()
        for s in self.softs:
            veil.level(x, s["levels"], RATE, self.end) if "levels" in s else voice.soften(x, s["a"], s["b"], offset=self.end)
        while self.fixes and self.fixes[0][0] < self.end + n:
            a, get = self.fixes[0]
            y = get()
            i, j = max(a, self.end), min(a + len(y), self.end + n)
            if j > i:
                x[i - self.end:j - self.end] = y[i - a:j - a]
            if a + len(y) > self.end + n:   # it goes on in the next part
                self.fixes[0] = (a, lambda y=y: y)
                break
            self.fixes.pop(0)
        self.parts.append(x)
        self.end += n

    def __getitem__(self, s):
        a, b = s.start, s.stop
        while self.end < b and not self.over:
            self._more()
            while self.parts and self.at + len(self.parts[0]) < a - self.BACK:
                self.at += len(self.parts.pop(0))
        if a < self.at:
            raise RuntimeError("The sound was asked for out of order.")
        out, at = [], self.at
        for x in self.parts:
            if at < b and at + len(x) > a:
                out.append(x[max(0, a - at):b - at])
            at += len(x)
        return np.concatenate(out) if out else np.zeros((0, self.ch), np.float32)

    def close(self):
        self.p.kill()
        self.p.stdout.close()
        self.p.wait()


def mono16(x):
    """For listening back: 16 kHz mono, leaning on the centre channel."""
    m = x[:, 0] if x.shape[1] == 1 else x.mean(1) if x.shape[1] == 2 else 0.7 * x[:, 2] + 0.25 * x[:, 0] + 0.25 * x[:, 1]
    return media.resample(m, 1, 3)


def _line(x, cues):
    """The subtitle line a guessed word belongs to, or just the word's own moment."""
    if x.get("sure", 1) >= 0.5:
        return x["a"], x["b"]
    near = [c for c in cues if c[0] < x["b"] and c[1] > x["a"]]
    return min([x["a"], *(c[0] for c in near)]), max([x["b"], *(c[1] for c in near)])


LISTEN = threading.BoundedSemaphore(models.EARS[0])   # listening needs half a gigabyte each time, lifting a word out far less


def clean_words(audio, lifts, words, settings, cues=(), language="en", stop=lambda: False, offset=0.0):
    """Lifts each word out, listens back, and tries harder if the word can still be heard. Returns a report per word.
    `audio` starts at second `offset` of the film."""
    report, own, long = [], settings.get("own_words", []), len(audio) / RATE
    shifted = [[w[0] - offset, w[1] - offset, *w[2:]] for w in words if offset - 5 < w[1] and w[0] < offset + long + 5]

    def check():
        if stop():
            raise Stopped()
    for x in lifts:
        a, b = x["a"] - offset, x["b"] - offset
        check()
        if b <= 0 or a >= long:
            continue
        tiers = {h["what"] for way in {"en", language} for h in scan.match([[0, 0, w, 1] for w in x["text"].split()], own, language=way)} if x["text"] else None

        plain = lambda w: "".join(c for c in w.lower() if c.isalnum())

        def heard(p, q):
            """Where the word is heard between two moments. Listening to the stretch alone, with nothing hinted, is the fairest test."""
            p, q = max(0, p), min(long, q)
            with LISTEN:
                check()
                got = models.words(mono16(np.array(audio[int(p * RATE):int(q * RATE)])), language, offset=p)
            if tiers is None:   # a stretch the person marked: any word in it counts, but not its neighbours
                return [(w[0], w[1], plain(w[2]), w[3]) for w in got if a < (w[0] + w[1]) / 2 < b and plain(w[2])]
            return [(got[h["first"]][0], got[h["last"]][1]) for h in scan.match(got, own, language=language) if h["what"] in tiers]
        guess, line = x.get("sure", 1) < 0.5 and tiers, _line(x, cues)
        line = (line[0] - offset - 1, line[1] - offset + 1)
        if guess:   # only the subtitles say so: look for the right moment first
            at = min(heard(*line), key=lambda h: abs(h[0] + h[1] - a - b), default=None)
            if at:
                (a, b), guess = at, False
        i, j = int(max(0, a - 2.5) * RATE), int(min(long, b + 2.5) * RATE)
        before, state = np.array(audio[i:j]), "removed"
        # The listening model makes up words in silence and music, so a marked stretch is asked about before as well
        said = None
        if tiers is None:
            near = [(a < (w[0] + w[1]) / 2 < b, plain(w[2])) for w in shifted if w[1] > a - 2 and w[0] < b + 2]
            beside = {w for here, w in near if not here} - {w for here, w in near if here}   # it likes to stretch a neighbour into the gap
            said = {h[2] for h in heard(a - 0.9, b + 0.9) if h[3] >= 0.2} - beside
        check()
        used = voice.lift(audio, [(a, b)], shifted)[0]

        def still_there():
            if tiers is None:
                x = audio[int(max(0, a) * RATE):int(min(long, b) * RATE)]
                if not len(x) or np.sqrt((x.astype(np.float64) ** 2).mean()) < 1e-3:   # as good as silent (-60 dB)
                    return False
            return said != set() and any(h[0] < used[1] + 0.1 and h[1] > used[0] - 0.1 and (said is None or h[2] in said) for h in heard(used[0] - 0.9, used[1] + 0.9))
        if still_there():
            audio[i:j] = before
            check()
            used = voice.lift(audio, [(max(0, a - 0.05), b + 0.08)], shifted, strength=2)[0]
            state = "check this one" if still_there() else "removed on the second try"
        if guess and state.startswith("removed"):
            state = "not sure"
        state = halves.finish(audio, before, i, x, used, state, shifted, heard, offset)
        report.append({"text": x["text"], "at": round(a + offset, 2), "state": state, "ids": x["ids"]})
    return report


def softer(plan):
    """Everything that only gets quieter: bangs, and the sudden sounds of calmer scenes."""
    return [*plan["softs"], *(v for v in plan.get("veils", []) if v["levels"])]


class Lifts:
    """Cleans every stretch with a word in it, several side by side, while the sound around them is already being saved."""
    SIDE = 5.0

    def __init__(self, info, plan, data, settings, tick, stop):
        self.report, self.stop, self.halt, self.spans = [], stop, threading.Event(), []
        f = float(media.fps(info))
        kept = [{"a": c["a"] / f, "b": c["b"] / f, "voice": True, "text": ""} for c in plan.get("covers", [])]   # lines whose scene is gone
        for x in sorted([*plan["lifts"], *kept], key=lambda x: x["a"]):
            a, b = _line(x, scan.lines(data))
            a, b = int(max(0, a - self.SIDE)), b + self.SIDE
            if self.spans and a <= self.spans[-1][1]:
                self.spans[-1][1] = max(b, self.spans[-1][1])
                self.spans[-1][2].append(x)
            else:
                self.spans.append([a, b, [x]])
        self.ready, self.done, self.tick = queue.Queue(6), 0, tick
        self.args = data["words"], settings, scan.lines(data), data["language"]
        self.info, self.softs, self.count = info, softer(plan), max(1, len(plan["lifts"]) + len(kept))
        self.crew = ThreadPoolExecutor(min(4, models.CORES))
        self.t = threading.Thread(target=media.along(self._read), daemon=True)
        if self.spans:
            self.t.start()

    def fixes(self):
        return [(a * RATE, self._next) for a, _, _ in self.spans]

    def _next(self):
        job = None
        while True:
            try:
                job = job or self.ready.get(timeout=0.5)
                return job.result(0.5)
            except (queue.Empty, TimeoutError):
                if job and job.done():
                    return job.result()
                if self.stop():
                    raise Stopped() from None

    def _put(self, job):
        while not self.halt.is_set():
            try:
                return self.ready.put(job, timeout=0.5)
            except queue.Full:
                pass

    def _read(self):
        reel = Reel(self.info, self.softs)
        try:
            for a, b, lifts in self.spans:
                if self.halt.is_set():
                    return
                self._put(self.crew.submit(self._clean, reel[a * RATE:int(b * RATE)], a, lifts))
        except BaseException as e:   # the reader of the results must hear of it
            bad = Future()
            bad.set_exception(e)
            self._put(bad)
        finally:
            reel.close()

    def _clean(self, x, a, lifts):
        words, settings, cues, language = self.args
        self.report += clean_words(x, [l for l in lifts if "voice" not in l], words, settings, cues, language, lambda: self.stop() or self.halt.is_set(), a)
        for l in lifts:
            if "voice" in l and not self.stop():
                voice.alone(x, l["a"] - a, l["b"] - a, [[w[0] - a, w[1] - a] for w in words])
        self.done += len(lifts)
        self.tick(self.done / self.count)
        return x

    def close(self):
        self.halt.set()
        # Under a heavy load one look by a model can take a minute. Nobody needs its answer after a stop, and it only writes to
        # its own copy of the sound, so it may end by itself.
        self.crew.shutdown(wait=not self.stop(), cancel_futures=True)
        if self.t.is_alive():
            self.t.join()


def layout_of(plan, n):
    """Kept parts with their place in the new film: [(first, after-last, new start)], in frames. A blend overlaps two parts."""
    parts, out, at = planner.kept(plan, n), [], 0
    blend = {c["b"]: c["blend"] for c in plan["cuts"]}
    for k, (a, b) in enumerate(parts):
        if k:
            at -= min(blend.get(a, 0), b - a - 1, parts[k - 1][1] - parts[k - 1][0] - 1)
        out.append((a, b, at))
        at += b - a
    return out, at


def sound_out(audio, plan, n, f, block=RATE * 10):
    """The edited sound in blocks. Each join fades between the two sides, at its own best moment and length."""
    parts, total = layout_of(plan, n)
    cut = {c["b"]: c for c in plan["cuts"]}
    off = [int(round((a - s) / f * RATE)) for a, _, s in parts]      # source sample = new sample + off
    joins, prev, rings = [], 0, []
    hang = []   # music still ringing from the last joins: (where it starts in the new film, samples)
    for k in range(1, len(parts)):
        c, a, s = cut[parts[k][0]], parts[k][0], parts[k][2]
        mid = (s + (parts[k - 1][2] + parts[k - 1][1] - parts[k - 1][0])) / 2 / f + c["shift"]
        nxt = (parts[k][2] + parts[k][1] - parts[k][0]) / f
        half = min(c["fade"] / 2, max(0.005, mid - prev / RATE - 0.01), max(0.005, nxt - mid - 0.01))
        i, j = max(prev, int((mid - half) * RATE)), int((mid + half) * RATE)
        joins.append((i, max(j, i + 2)))
        rings.append(c.get("ring", 0))
        prev = joins[-1][1]
    end = int(round(total / f * RATE))

    def src(o, i, j):
        a, b = i + o, j + o
        got = audio[max(0, a):max(0, b)]
        x = np.zeros((j - i, got.shape[1]), np.float32)
        p = max(0, a) - a
        x[p:p + len(got)] = got
        return x

    def plus(x, at):
        """Adds what still rings."""
        hang[:] = [h for h in hang if h[0] + len(h[1]) > at]
        for h0, h in hang:
            p, q = max(at, h0), min(at + len(x), h0 + len(h))
            if p < q:
                x = x.copy()
                x[p - at:q - at] += h[p - h0:q - h0]
        return x

    at = 0
    for k, o in enumerate(off):
        stop = joins[k][0] if k < len(joins) else end
        while at < stop:
            e = min(stop, at + block)
            yield plus(src(o, at, e), at)
            at = e
        if k < len(joins):
            i, j = joins[k]
            if rings[k]:   # before anything from after the cut: the sound is read forwards, and only a little is kept
                t0 = max(0, joins[k - 1][1] if k else 0, i - int(1.2 * RATE))
                last, dry = src(o, t0, j), np.sqrt((src(o, max(t0, i - RATE // 2), max(i, t0 + 1)) ** 2).mean()) + 1e-9
            A, B = src(o, i, j), src(off[k + 1], i, j)
            t = np.linspace(0, 1, j - i, dtype=np.float32)[:, None]
            # Two copies of the same sound add up differently from two strangers; this keeps the level even for both
            r = float((A * B).sum() / (np.sqrt((A * A).sum() * (B * B).sum()) + 1e-9))
            g, h = np.cos(t * np.pi / 2), np.sin(t * np.pi / 2)
            if rings[k]:
                last[i - t0:] *= g            # only what is heard anyway may ring
                wet = finer.ring(last, rings[k], RATE)[i - t0:]
                wet *= 0.6 * dry / (np.sqrt((wet[:RATE // 4] ** 2).mean()) + 1e-9)
                wet *= np.minimum(1, np.arange(len(wet)) / max(1, min(j - i, RATE // 8)))[:, None].astype(np.float32)
                hang.append((i, wet))
            yield plus((A * g + B * h) / np.sqrt(1 + 2 * max(0, r) * g * h), i)
            at = j


# --- picture ---

def _fast_args(kind, q):
    q = str(q)
    return {"nvenc": ["-preset", "p6", "-rc", "vbr", "-cq", q, "-b:v", "0"], "qsv": ["-preset", "slow", "-global_quality", q],
            "amf": ["-quality", "quality", "-rc", "cqp", "-qp_i", q, "-qp_p", q], "videotoolbox": ["-q:v", "65"]}[kind]


UNREADABLE = "The film couldn't be read to its end. Is the disk or the network it is on still connected, and was the file copied completely? Nothing was kept."
SLOW = {"h264": "libx264", "hevc": "libx265"}


def encoders():
    """Which encoders work here, tried for real. The graphics card's are fast; x264 and x265 look best."""
    names = media.run([media.tool("ffmpeg"), "-hide_banner", "-encoders"]).decode("utf8", "replace")

    def works(*args):
        try:
            return media.run([media.tool("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "color=s=1280x720:d=0.2", *args, "-f", "null", "-"]) is not None
        except RuntimeError:
            return False
    out = dict(SLOW)
    for codec in ("h264", "hevc"):
        for kind in ("nvenc", "qsv", "amf", "videotoolbox"):
            e = f"{codec}_{kind}"
            if e in names and works("-vf", "format=" + ("yuv420p10le" if codec == "hevc" else "yuv420p"), "-c:v", e, *_fast_args(kind, 20)):
                out[codec + "_fast"] = e
                break
    return out


def _hdr10(info):
    m = next((s for s in info["side"] if "Mastering" in s.get("side_data_type", "")), None)
    c = next((s for s in info["side"] if "Content light" in s.get("side_data_type", "")), None)
    q = lambda v, k: round(int(v.split("/")[0]) / int(v.split("/")[1]) * k)
    p = []
    if m and "red_x" in m and "max_luminance" in m:
        p.append("master-display=G({},{})B({},{})R({},{})WP({},{})L({},{})".format(*(q(m[k], 50000) for k in ("green_x", "green_y", "blue_x", "blue_y", "red_x", "red_y", "white_point_x", "white_point_y")), q(m["max_luminance"], 10000), q(m["min_luminance"], 10000)))
    if c:
        p.append(f"max-cll={c['max_content']},{c['max_average']}")
    name = [f"{a}={info['color'][b]}" for a, b in (("colorprim", "color_primaries"), ("transfer", "color_transfer"), ("colormatrix", "color_space")) if info["color"].get(b)]
    return ":".join(["hdr-opt=1", "repeat-headers=1", *name, *p])


def deep(info):
    return "10" in info["pix"] or "12" in info["pix"] or info["hdr"]


def video_args(info, quality, height, have):
    codec = "hevc" if deep(info) or height > 1100 else "h264"
    crf = {"best": 16, "good": 19, "small": 23}[quality] if codec == "h264" else {"best": 17, "good": 20, "small": 24}[quality]
    fast = have.get(codec + "_fast") if quality != "best" else None
    if fast:
        a = _fast_args(fast.split("_")[1], crf + 2)
    else:
        a = ["-preset", {"best": "slow", "good": "medium", "small": "medium"}[quality], "-crf", str(crf)]
        a += ["-x265-params", "log-level=error" + (":" + _hdr10(info) if info["color"]["color_transfer"] == "smpte2084" else "")] if codec == "hevc" else []
    return ["-c:v", fast or ("libx265" if codec == "hevc" else "libx264"), *a, *media.colour(info), *(["-tag:v", "hvc1"] if codec == "hevc" else [])], "yuv420p10le" if deep(info) else "yuv420p"


def frames(info, w, h, pix, first=0, last=None, flags="lanczos"):
    """Raw frames on the same grid the scan used."""
    f = media.fps(info)
    # Seek a little early, then count from the grid, so frame 1234 is always the same picture
    seek, skip = [], first
    if first > 200:
        k = first - 100
        seek, skip = ["-ss", f"{float(k / f):.6f}"], 100
    vf = f"{media.grid(info)}" + (f",trim=start_frame={skip},setpts=PTS-STARTPTS" if skip else "") + f",scale={w}:{h}:flags={flags}{':out_range=tv:out_color_matrix=bt709' if media.rgb(info) else ''},format={pix}"
    p = media.popen([media.tool("ffmpeg"), "-nostdin", "-v", "error", *seek, "-i", info["path"], "-map", f"0:{info['vindex']}", "-vf", vf, *(["-frames:v", last - first] if last else []), "-f", "rawvideo", "-"], stdout=-1, stderr=subprocess.DEVNULL, bufsize=0, pipesize=1 << 20)
    size = w * h * 3 // 2 * (2 if "10" in pix else 1)
    return p, size


def picture_out(info, plan, n, w, h, pix, sink, tick, stop, first=0, last=None):
    """Sends the kept frames to `sink`, blending the few joins that need it. Counts, never guesses."""
    even = flash.Calm(info, [(x["a"] + first, x["b"] + first) for x in plan.get("evened", [])], w, h, pix, last or first + n)
    parts, total = layout_of(plan, n)
    p, size = frames(info, w, h, pix, first, last)
    kind, sent, held, src, lost = np.dtype("<u2") if "10" in pix else np.uint8, 0, [], 0, 0   # the plan counts from `first`
    q, gave_up = queue.Queue(12), threading.Event()

    def feed():
        try:
            while True:
                b = q.get()
                if b is None:
                    return
                sink.write(b)
        except OSError:   # the encoder has ended; its result says why
            gave_up.set()
            while q.get() is not None:
                pass

    t = threading.Thread(target=feed, daemon=True)
    t.start()

    def take():
        nonlocal src
        got = bytearray(size)
        view, have = memoryview(got), 0
        while have < size:
            k = p.stdout.readinto(view[have:])
            if not k:
                return None
            have += k
        src += 1
        return even(first + src - 1, got)

    def dim(fr, m):
        """Darkens one picture towards black (m = 0 is black)."""
        x, y, lo, mid = np.frombuffer(fr, kind).astype(np.float32), w * h, *((64, 512) if "10" in pix else (16, 128))
        x[:y] = lo + (x[:y] - lo) * m
        x[y:] = mid + (x[y:] - mid) * m
        return (x + 0.5).astype(kind).tobytes()

    stand, prev, edge = None, None, {c["b"]: c for c in plan["cuts"]}
    paint = veil.Painter(info, plan.get("veils", []), w, h, pix)
    try:
        for k, (a, b, at) in enumerate(parts):
            over = parts[k + 1][2] if k + 1 < len(parts) else None
            while src < a:
                if take() is None:
                    break
            tail = (at + b - a - over) if over is not None else 0   # frames shared with the next part
            head, keep = held, []
            stand = next((c for c in plan.get("covers", []) if c["a"] <= a < c["b"]), None)   # here a line is heard and another picture is seen
            stand = lines.Stand(info, stand, w, h, pix) if stand else None
            fade_in = edge.get(a, {}).get("dim_in", 0) if k else 0
            fade_out = edge.get(parts[k + 1][0], {}).get("dim_out", 0) if over is not None else 0
            for i in range(b - a):
                fr = take()
                if fr is None:      # a file that ends a frame early repeats its last picture, but only that
                    lost, fr = lost + 1, prev
                    if fr is None or lost > media.fps(info):
                        raise RuntimeError(UNREADABLE)
                prev = fr
                fr = stand(a + i) if stand else paint(fr, a + i)
                if i < len(head):
                    m = (i + 1) / (len(head) + 1)
                    x = np.frombuffer(head[i], kind).astype(np.float32) * (1 - m) + np.frombuffer(fr, kind).astype(np.float32) * m
                    fr = (x + 0.5).astype(kind).tobytes()
                if i < fade_in:
                    fr = dim(fr, (i + 1) / (fade_in + 1))
                elif b - a - i <= fade_out:
                    fr = dim(fr, (b - a - i - 1) / fade_out)
                if i >= b - a - tail:
                    keep.append(fr)
                else:
                    q.put(fr)
                    sent += 1
                    if sent % 24 == 0:
                        if gave_up.is_set():
                            return sent
                        tick(sent / total)
                        if stop():
                            raise Stopped()
            held = keep
            if stand:
                stand = stand.close()
        return sent
    finally:
        if stand:
            stand.close()
        q.put(None)
        t.join()
        p.kill()
        p.stdout.close()
        p.wait()


# --- subtitles and chapters ---

def hush(text, kinds, own=(), language="en"):
    """Blanks every listed word of these kinds in a subtitle, however it is spelled there."""
    plain = re.sub(r"<[^>]*>|\{[^}]*\}", lambda m: " " * len(m.group()), text)
    parts = list(re.finditer(r"\S+", plain))
    for h in reversed(scan.match([[0, 0, p.group(), 1] for p in parts], own, language=language)):
        if h["what"] in kinds:
            a = parts[h["first"]].start() + len(re.match(r"[^\w*]*", parts[h["first"]].group()).group())
            last = parts[h["last"]]
            b = last.start() + len(re.sub(r"[^\w*$#-]+$", "", last.group()))
            text = text[:a] + text[max(a, b):]
    return text


def subtitles(cues, plan, f, lifts=(), own=(), total=None, language="en"):
    """Re-timed subtitles without the removed words."""
    at, out = planner.mapper(plan, f), []
    for a, b, text in cues:
        line = next((c for c in plan.get("covers", []) if a < c["b"] / f and b > c["a"] / f), None)
        if line:   # only the kept line itself, never what was said around it
            p, q = max(a, line["a"] / f), min(b, line["b"] / f)
            if q - p < 0.7 * (b - a):
                continue
            a, b = p, q
        x, y = at(a + 0.05), at(b - 0.05)
        if x is None and y is None:
            continue
        x, y = at(a) if at(a) is not None else x, at(b) if at(b) is not None else y
        if x is None or y is None:
            c = next(c for c in plan["cuts"] if a < c["b"] / f and b > c["a"] / f)
            x, y = (x, at(c["a"] / f)) if x is not None else (at(c["b"] / f), y)
            if x is None or y is None or y - x < 0.6:
                continue
        if any(not l["text"] and min(b, l["b"]) - max(a, l["a"]) > 0.5 * (b - a) for l in lifts):
            continue   # said where the person wants no voices
        near = [l for l in lifts if l["a"] < b + 0.6 and l["b"] > a - 0.6 and l["text"]]
        for l in near:
            text = halves.write(text, l)
        text = hush(text, {w for l in near for w in l.get("what", [])}, own, language) if near else text
        for l in near:
            text = re.sub(r"\b" + r"\W+".join(map(re.escape, l["text"].split())) + r"\b", "", text, flags=re.I)
        text = re.sub(r"[¡¿]+\s*(?=[!?.,]|$)", "", text, flags=re.M) if near else text   # nothing left to open
        text = re.sub(r"[ \t]+([,.!?])", r"\1", re.sub(r"[ \t]{2,}", " ", text))
        text = "\n".join(q for q in (re.sub(r"^[\s,.;:!?-]+(?=\s|$)|^\s+", "", r).strip() for r in text.split("\n")) if re.search(r"\w", re.sub(r"<[^>]*>", "", q)))
        y = y if total is None else min(y, total)
        if text and y > x:
            out.append([x, y, text])
    def s(t):
        t = round(t * 1000)
        return "%02d:%02d:%02d,%03d" % (t // 3600000, t // 60000 % 60, t // 1000 % 60, t % 1000)
    return "".join(f"{i}\n{s(a)} --> {s(b)}\n{t}\n\n" for i, (a, b, t) in enumerate(out, 1))


def chapters(info, plan, f, total):
    at, marks = planner.mapper(plan, f), []
    for c in info["chapters"]:
        t = at(c["start"])
        if t is None:
            t = next((at(x["b"] / f) for x in plan["cuts"] if x["a"] / f <= c["start"] < x["b"] / f), None)
        if t is not None and t < total - 5 and (not marks or t - marks[-1][0] > 5):
            marks.append((t, c["title"]))
    lines = [";FFMETADATA1"]
    for (t, name), nxt in zip(marks, [m[0] for m in marks[1:]] + [total]):
        lines += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={int(t * 1000)}", f"END={int(nxt * 1000)}", "title=" + re.sub(r"([=;#\\\n])", r"\\\1", name)]
    return "\n".join(lines) + "\n"


# --- all together ---

def free_name(path):
    p, k = Path(path), 2
    while p.exists():
        p = Path(path).with_name(f"{Path(path).stem} {k}{Path(path).suffix}")
        k += 1
    return p


def export(folder, info, data, plan, settings, dest, progress=lambda stage, f: None, stop=lambda: False, have=None):
    with media.awake(), media.kin(stop):
        return _export(folder, info, data, plan, settings, dest, progress, stop, have)


def sweep(folder):
    """Takes away the unfinished file of an export that was killed, or that the power went out on. One still being written stays."""
    note = folder / "unfinished.txt"
    try:
        p = Path(note.read_text("utf8"))
        if re.fullmatch(r"\.matinee-[0-9a-f]{12}\.(mkv|mp4)", p.name) and p.exists():
            if time.time() - p.stat().st_mtime < 120:
                return
            p.unlink()
        note.unlink()
    except (OSError, ValueError):
        pass


def _export(folder, info, data, plan, settings, dest, progress, stop, have):
    f, n = float(media.fps(info)), data["frames"]
    if info["dolby5"]:
        raise RuntimeError("This film uses a Dolby Vision kind (profile 5) that would come out with wrong colours. Use an HDR10 or standard version.")
    if not planner.kept(plan, n):
        raise RuntimeError("With these settings nothing of the film would be left.")
    dest = free_name(dest)
    # The finished size is never known exactly; stop early rather than fill the disk
    need = info["size"] * 1.3 + 1e8
    if shutil.disk_usage(folder.dir).free < info["duration"] * 1e5 + 1e8 or shutil.disk_usage(dest.parent).free < need:
        raise RuntimeError(f"There isn't enough free space. This film needs about {f'{need / 1e9:.0f} GB' if need >= 2e9 else f'{need / 1e6:.0f} MB'} while it is being made.")
    work = [folder / x for x in ("edit.mka", "edit.srt", "edit.ffmeta")]
    # A name nobody else has, made by us alone: what is written to and cleaned up can never be someone's film
    part = dest.with_name(f".matinee-{secrets.token_hex(6)}{dest.suffix}")
    report, enc, log = [], None, None
    sweep(folder)
    open(part, "xb").close()
    (folder / "unfinished.txt").write_text(str(part), "utf8")
    try:
        if info["aindex"] is not None:
            progress("sound", 0)
            lifts = Lifts(info, plan, data, settings, lambda x: progress("sound", x * 0.95), stop)
            reel = Reel(info, softer(plan), lifts.fixes())
            ch = reel.ch
            codec = ["-c:a", "aac", "-b:a", "128k" if ch == 1 else "256k"] if ch <= 2 else ["-c:a", "eac3", "-b:a", "640k", *(["-ac", "6"] if ch > 6 else [])]
            enc = media.popen([media.tool("ffmpeg"), "-nostdin", "-v", "error", "-y", "-f", "f32le", "-ar", RATE, "-ac", ch, "-channel_layout", reel.layout, "-i", "-", *codec, work[0]], stdin=-1)
            try:
                for b in sound_out(reel, plan, n, f):
                    try:
                        enc.stdin.write(np.clip(b, -1, 1).tobytes())
                    except OSError:
                        break   # it gave up; its result says so
                    if stop():
                        raise Stopped()
                try:
                    enc.stdin.close()
                except OSError:
                    pass
                # The scan heard this much; a sound track that breaks off now would leave silence
                due = min(data.get("sound", 0), planner.kept(plan, n)[-1][1] / f)
                if reel.over and reel.end / RATE < due - 1 and enc.poll() is None:
                    raise RuntimeError(UNREADABLE)
            finally:
                reel.close()
                lifts.close()
            if enc.wait():
                raise RuntimeError("The sound couldn't be saved. The disk may be full.")
            report = sorted(lifts.report, key=lambda x: x["at"])
            models.rest()   # the picture needs the memory more
        parts, total = layout_of(plan, n)
        if not 0 < total <= n or any(not 0 <= c["a"] < c["b"] <= n for c in plan["cuts"]):
            raise RuntimeError("One of the cuts lies outside the film. Remove it and try again.")
        written = []   # the subtitles to keep, each in its own language
        for said, tongue in scan.tracks(data):
            at = work[1].with_name(f"{work[1].stem}-{tongue}.srt")
            srt = subtitles(said, plan, f, plan["lifts"] + plan.get("cut_words", []), settings.get("own_words", []), total / f, tongue)
            if srt:
                at.write_text(srt, "utf8")
                work.append(at)
                written.append((at, tongues.TAGS[tongue]))
        work[2].write_text(chapters(info, plan, f, total / f), "utf8")
        w, h = info["width"] // 2 * 2, info["height"] // 2 * 2
        r = media.fps(info)
        mp4 = dest.suffix.lower() == ".mp4"
        ins, maps, k = [], [], 1
        if info["aindex"] is not None:
            ins, maps, k = ["-i", work[0]], ["-map", "1:a"], 2
            lang = next(s["language"] for s in info["audio"] if s["index"] == info["aindex"])
            maps += ["-metadata:s:a:0", f"language={lang}"] if lang else []
        for i, (at, tag) in enumerate(written):
            ins += ["-i", at]
            maps += ["-map", f"{k}:s", "-c:s", "mov_text" if mp4 else "srt", f"-metadata:s:s:{i}", f"language={tag}"]
            k += 1
        ins += ["-i", work[2]]
        sar = info["sar"].replace(":", "/") if info["sar"] not in ("0:1", "N/A") else "1/1"
        have = have or encoders()
        for have in (have, SLOW):
            args, pix = video_args(info, settings.get("quality", "good"), h, have)
            log = open(folder / "encode.log", "wb")
            enc = media.popen([media.tool("ffmpeg"), "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", pix, "-s", f"{w}x{h}", "-r", f"{r.numerator}/{r.denominator}", *media.colour(info), "-i", "-", *ins,
                               "-map", "0:v", *maps, "-map_metadata", k, "-map_chapters", k, "-vf", f"setsar={sar}", "-c:a", "copy", *args, *(["-movflags", "+faststart"] if mp4 else []), part], stdin=-1, stderr=log, pipesize=1 << 20)
            sent = picture_out(info, plan, n, w, h, pix, enc.stdin, lambda x: progress("picture", x), stop)
            try:
                enc.stdin.close()
            except OSError:
                pass   # it had already given up; the next lines say why
            bad = enc.wait()
            log.close()
            if stop():
                raise Stopped()
            if not bad:
                break
            if args[1] in SLOW.values():   # a graphics card's encoder that refuses this film gets a second try without it
                raise RuntimeError("The film couldn't be saved. " + (folder / "encode.log").read_text("utf8", "replace")[-300:])
        progress("check", 0.2)
        report = {"words": report, **verify(part, sent, total, f, info["aindex"] is not None)}
        at, evened = planner.mapper(plan, f), []
        for x in plan.get("evened", []):
            a, b = (next((t for t in map(at, np.arange(p, q, d / f)) if t is not None), None) for p, q, d in ((x["a"] / f, x["b"] / f, 1), (x["b"] / f, x["a"] / f, -1)))
            if a is not None and b > a:
                evened.append([round(a, 2), round(b, 2)])
        if evened:   # the finished film itself is measured, not what was meant
            report["evened"] = [{"at": a, "still": bad} for (a, _), bad in zip(evened, flash.again(part, evened, f))]
        if stop():   # the last moment: what a stop cut short must not count
            raise Stopped()
        dest = free_name(dest)   # something may have taken the name meanwhile
        part.replace(dest)
        progress("check", 1)
        return {"file": str(dest), "seconds": round(total / f, 1), **report}
    finally:
        if enc and enc.poll() is None:
            enc.kill()
            enc.wait()
        if log:
            log.close()
        for x in [*work, part, folder / "unfinished.txt"]:
            try:
                Path(x).unlink(missing_ok=True)
            except OSError:
                pass


def verify(path, sent, total, f, sound):
    """Opens the finished file and makes sure picture and sound are complete and the same length."""
    d = json.loads(media.run([media.tool("ffprobe"), "-v", "error", "-count_packets", "-show_entries", "stream=codec_type,nb_read_packets,duration,start_time:stream_tags=DURATION:format=duration", "-of", "json", path]))
    v = next(s for s in d["streams"] if s["codec_type"] == "video")
    got = int(v["nb_read_packets"])
    if sent != total or abs(got - total) > 1:
        raise RuntimeError(f"The finished film has {got} pictures but should have {total}. It was not kept.")
    if sound and not any(s["codec_type"] == "audio" for s in d["streams"]):
        raise RuntimeError("The finished film has no sound. It was not kept.")
    def long(s):
        t = s.get("duration") or next(iter(s.get("tags", {}).values()), None)
        return None if not t else float(t) if ":" not in t else sum(float(x) * k for x, k in zip(t.split(":"), (3600, 60, 1)))
    heard = next((long(s) for s in d["streams"] if s["codec_type"] == "audio"), None)
    if abs((heard or float(d["format"]["duration"])) - total / f) > 0.5:
        raise RuntimeError("Picture and sound ended up with different lengths. The file was not kept.")
    return {"frames": got}


def light(folder, info):
    """The film's light copy, in the same terms as the film itself."""
    small = {**info, "path": str(folder / "proxy.mp4"), "vindex": 0, "interlaced": False, "hdr": False}
    pr = media.probe(small["path"])
    small.update(audio=[{**s, "index": s["index"]} for s in pr["audio"]], aindex=pr["aindex"], sar="1:1", color=pr["color"], pix=pr["pix"])
    return small, pr["width"], pr["height"]


def nearby(plan, first, last):
    """The same edit for the frames first..last alone, counted from `first`. Times in seconds stay those of the film."""
    return {"cuts": [{**c, "a": max(0, c["a"] - first), "b": min(last, c["b"]) - first} for c in plan["cuts"] if c["b"] > first and c["a"] < last], "lifts": plan["lifts"], "softs": softer(plan), "evened": [{**c, "a": c["a"] - first, "b": c["b"] - first} for c in plan.get("evened", []) if c["b"] > first - 99 and c["a"] < last + 99],
            "veils": veil.moved(plan.get("veils", []), first), "covers": [{**c, "a": c["a"] - first, "b": c["b"] - first} for c in plan.get("covers", []) if c["b"] > first and c["a"] < last]}


def preview(folder, info, data, plan, settings, at, dest, edited=True, side=4.0):
    """A few seconds around one edit, made by the same code as the finished film, from the light copy."""
    try:
        with media.kin():
            _preview(folder, info, data, plan, settings, at, dest, edited, side)
    except BaseException:
        Path(dest).unlink(missing_ok=True)
        raise


def _preview(folder, info, data, plan, settings, at, dest, edited, side):
    f, n = float(media.fps(info)), data["frames"]
    lo, hi = at
    first, last = max(0, int(lo - side * f)), min(n, int(hi + side * f))
    small, w, h = light(folder, info)
    near, m = nearby(plan if edited else {"cuts": [], "lifts": [], "softs": []}, first, last), last - first
    wav = folder / f"{Path(dest).stem}.wav"
    try:
        ins = []
        if small["aindex"] is not None:
            t0 = first / f
            reel = Reel(small, near["softs"], start=t0, length=m / f + 1.5)
            try:
                whole = reel[reel.zero:reel.zero + int((m / f + 1.5) * RATE)]
            finally:
                reel.close()
            clean_words(whole, [x for x in near["lifts"] if x["b"] > t0 and x["a"] < last / f], data["words"], settings, scan.lines(data), data["language"], offset=reel.zero / RATE)
            for c in near["covers"]:
                voice.alone(whole, c["a"] / f, c["b"] / f, [[w[0] - t0, w[1] - t0] for w in data["words"]])
            a = media.popen([media.tool("ffmpeg"), "-nostdin", "-v", "error", "-y", "-f", "f32le", "-ar", RATE, "-ac", whole.shape[1], "-i", "-", "-c:a", "pcm_s16le", wav], stdin=-1)
            for b in sound_out(whole, near, m, f):
                a.stdin.write(np.clip(b, -1, 1).tobytes())
            a.stdin.close()
            a.wait()
            del whole
            ins = ["-i", wav, "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "160k"]
        r = media.fps(info)
        enc = media.popen([media.tool("ffmpeg"), "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{w}x{h}", "-r", f"{r.numerator}/{r.denominator}", *media.colour(small), "-i", "-", *ins, *media.colour(small),
                           "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-movflags", "+faststart", dest], stdin=-1)
        picture_out(small, near, m, w, h, "yuv420p", enc.stdin, lambda x: None, lambda: False, first, last)
        enc.stdin.close()
        if enc.wait():
            raise RuntimeError("The preview couldn't be made.")
    finally:
        wav.unlink(missing_ok=True)


def edl(plan, f, way="mpv"):
    """The same edit as a list for Kodi, so the original can be watched filtered without making any copy."""
    # A player that can't blur has to skip what was to be blurred, and one that can't show another picture has to skip the line
    gone = veil.spans([(c["a"], c["b"], []) for c in [*plan["cuts"], *plan.get("evened", []), *plan["covers"], *(v for v in plan["veils"] if v["way"] == "blur")]], 0)
    rows = [(a / f, b / f, 0) for a, b, _ in gone] + [(x["a"] - 0.03, x["b"] + 0.05, 1) for x in plan["lifts"]]
    return "".join(f"{a:.3f}\t{b:.3f}\t{k}\n" for a, b, k in sorted(rows))
