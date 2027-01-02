"""The on-device models. Each loads when first needed; nothing here uses the network."""
import csv
import ctypes
import gc
import os
import sys
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

import numpy as np

from . import chip, media

_live, _lock, _turn = {}, threading.Lock(), threading.Lock()
CORES, ROOMY = media.cores(), media.memory() > 14
THREADS = max(2, min(12, CORES * 2 // 3))   # for one big job at a time
CREW = max(2, min(12 if ROOMY else 4, CORES))                # for small jobs side by side, on one thread each: more gets done that way
CUTTERS = max(1, min(4 if ROOMY else 2, CORES // 2))         # the same for shot finding, which needs 250 MB for each
# Speech: [pieces side by side, threads for each]. A piece needs about 500 MB while it is taken in.
EARS = [min(4, max(1, CORES // 4)), 3 if CORES >= 12 else 2 if CORES >= 4 else 1] if ROOMY else [1, min(6, CORES)]


# A small input per model that may use the graphics card, to compare its answers with the processor's
PROBE = {"transnetv2.onnx": ("input", (1, 100, 27, 48, 3), 255), "siglip2/vision.onnx": ("pixel_values", (4, 3, 224, 224), 1)}


def _plain(ort, threads):
    o = ort.SessionOptions()
    o.log_severity_level, o.intra_op_num_threads = 3, threads or THREADS
    o.enable_cpu_mem_arena = False   # the arena keeps gigabytes after one use
    o.add_session_config_entry("session.intra_op.allow_spinning", "0")   # threads that wait by running in circles slow the others down
    return o


def _agree(cpu, fast, probe, crew):
    """The graphics card is used only if it gives the same answers, sooner. Drivers differ too much to assume it."""
    name, shape, scale = probe
    x, times, out = np.random.default_rng(0).random(shape, np.float32) * scale, [], []
    for s in (fast, cpu):
        s.run(None, {name: x})   # the first run also prepares the model
        t = time.perf_counter()
        out.append(s.run(None, {name: x})[-1])
        times.append(time.perf_counter() - t)
    a, b = out[0].ravel().astype(np.float64), out[1].ravel().astype(np.float64)
    same = np.isfinite(a).all() and np.linalg.norm(a - b) <= 0.05 * np.linalg.norm(b) + 1e-6
    # The processor does several of the small jobs at once, the graphics card one after the other
    return bool(same and times[0] < times[1] / (max(1, CREW * 0.4) if crew else 1))


def _ort():
    """onnxruntime, always loaded through here. It reads the environment set in __init__.py; this asks it once more."""
    import onnxruntime as ort
    if hasattr(ort, "disable_telemetry_events"):
        ort.disable_telemetry_events()
    return ort


def session(name, threads=None, gpu=True):
    ort = _ort()
    with _lock:
        if name not in _live:
            o = ort.SessionOptions()
            o.log_severity_level = 3
            o.intra_op_num_threads = threads or THREADS
            path, have = str(media.models() / name), ort.get_available_providers()
            want = [p for p in ("CUDAExecutionProvider", "CoreMLExecutionProvider", "DmlExecutionProvider") if gpu and p in have]
            if "DmlExecutionProvider" in want:
                o.enable_mem_pattern, o.execution_mode = False, ort.ExecutionMode.ORT_SEQUENTIAL
            cpu = ort.InferenceSession(path, _plain(ort, threads), providers=["CPUExecutionProvider"])
            _live[name] = cpu
            if want and name in PROBE:
                try:
                    fast = ort.InferenceSession(path, o, providers=want + ["CPUExecutionProvider"])
                    if _agree(cpu, fast, PROBE[name], threads == 1):
                        _live[name] = fast
                except Exception as e:
                    print(f"{name}: the graphics card can't run this ({type(e).__name__}); using the processor", file=sys.stderr)
        return _live[name]


def run(name, outputs, inputs, gpu=True):
    """One small job on one thread. Many may run at once, except on a graphics card, where they take turns."""
    s = session(name, 1, gpu)
    if s.get_providers()[0] == "CPUExecutionProvider":
        return s.run(outputs, inputs)
    with _turn:
        return s.run(outputs, inputs)


def unload(*names):
    with _lock:
        for n in names or list(_live):
            _live.pop(n, None)


def rest():
    """Gives all the memory back; the models load again in a second or two when needed."""
    global _whisper, _chip
    unload()
    with _lock:
        _whisper = None
        if _chip:
            _chip.close()
        _chip = None
    gc.collect()
    if sys.platform == "linux":
        try:
            ctypes.CDLL("libc.so.6").malloc_trim(0)
        except (OSError, AttributeError):
            pass


# --- where one shot ends and the next begins (TransNetV2) ---

class Cuts:
    """The chance that a new shot starts after each frame, worked out while the film is still being read.

    `small(a, b)` gives frames as 27x48 RGB; `more(keep)` is told of new frames at 9x16. `send` starts a job.
    A plain hard cut in a calm stretch is obvious from the frame difference; the network looks at everything else.
    """
    STEP, EDGE, AHEAD = 70, 15, 34

    def __init__(self, small, send, known=None):
        self.small, self.send, self.jobs, self.known = small, send, {}, {} if known is None else known
        self.d, self.tail, self.n, self.at = np.zeros(0, np.float32), None, 0, 0   # tail: the newest frames, from self.at on

    def more(self, keep, end=False):
        if len(keep):
            k = keep if self.tail is None else np.concatenate([self.tail[-1:], keep])
            self.d = np.concatenate([self.d, np.abs(np.diff(k.astype(np.int16), axis=0)).mean(axis=(1, 2, 3))])
            self.tail, self.n = keep if self.tail is None else np.concatenate([self.tail, keep]), self.n + len(keep)
        while self.at < self.n and (end or self.at + self.STEP + self.AHEAD < self.n):
            self._block(self.at, min(self.STEP, self.n - self.at))
            self.at += self.STEP
            self.tail = self.tail[min(self.STEP, len(self.tail) - 1):]

    def _block(self, a, m):
        if str(a) in self.known:
            return
        lo = max(0, a - 30)
        d = self.d[lo:a + m + self.AHEAD]
        if not len(d):   # a film of one picture
            self.known[str(a)] = [0.0] * m
            return
        around = np.lib.stride_tricks.sliding_window_view(np.pad(d, 8, "edge"), 17)
        usual = np.median(around[:, [0, 1, 2, 3, 4, 5, 6, 10, 11, 12, 13, 14, 15, 16]], axis=1)
        hard = np.flatnonzero((d > 9) & (d > 5 * usual + 4)) + lo
        lone = np.array([h for k, h in enumerate(hard) if (k == 0 or h - hard[k - 1] > 12) and (k == len(hard) - 1 or hard[k + 1] - h > 12)], int)
        calm = d < 4
        for h in lone:
            calm[max(0, h - 1 - lo):h + 2 - lo] = True
        here = lone[(lone >= a) & (lone < a + m)]
        drift = np.abs(self.tail[0].astype(np.int16) - self.tail[m - 1]).mean()
        if calm[a - lo:a + m - lo].all() and (len(here) or drift < 10):
            y = np.zeros(m)
            y[here - a] = 1
            self.known[str(a)] = y.tolist()
        else:
            self.jobs[a] = self.send(self._look, a, m, self.n)

    def _look(self, a, m, n):
        lo, hi = max(0, a - self.EDGE), min(n, a - self.EDGE + 100)
        x = self.small(lo, hi)
        idx = np.clip(np.arange(a - self.EDGE, a - self.EDGE + 100), 0, n - 1) - lo
        y = run("transnetv2.onnx", None, {"input": x[idx].astype(np.float32)[None]})[0][0, :, 0]
        if y.min() < 0 or y.max() > 1:
            y = 1 / (1 + np.exp(-y))
        self.known[str(a)] = np.round(y[self.EDGE:self.EDGE + m].astype(float), 5).tolist()

    def chances(self):
        return np.concatenate([np.array(self.known[str(a)], np.float32) for a in range(0, self.n, self.STEP)])


# --- what a picture shows (SigLIP 2) ---

def see(batch):
    """uint8 RGB pictures [n, 224, 224, 3] to unit vectors."""
    x = (batch.astype(np.float32) / 127.5 - 1).transpose(0, 3, 1, 2)
    v = run("siglip2/vision.onnx", ["pooler_output"], {"pixel_values": x})[0]
    return v / np.linalg.norm(v, axis=1, keepdims=True)


_said = None


def read(texts):
    """Unit vectors for texts. Matinee's own descriptions come ready-made with the app; new ones are worked out once and kept."""
    global _said
    mine = media.ROOT / "prompts.npz"
    if _said is None:
        _said = {}
        for p in (media.models() / "prompts.npz", mine):
            if p.exists():
                z = np.load(p)
                _said.update(zip(z["texts"].tolist(), z["vecs"]))
    new = [t for t in dict.fromkeys(texts) if t not in _said]
    if new:
        from tokenizers import Tokenizer
        tok = Tokenizer.from_file(str(media.models() / "siglip2/tokenizer.json"))
        s = session("siglip2/text.onnx", gpu=False)
        for a in range(0, len(new), 8):
            ids = [tok.encode(t.lower()).ids[:64] for t in new[a:a + 8]]
            v = s.run(["pooler_output"], {"input_ids": np.array([i + [0] * (64 - len(i)) for i in ids], np.int64)})[0]
            _said.update(zip(new[a:a + 8], (v / np.linalg.norm(v, axis=1, keepdims=True)).astype(np.float32)))
        np.savez(mine, texts=np.array(list(_said)), vecs=np.array(list(_said.values())))
    return np.array([_said[t] for t in texts])


# --- what a sound is (CED, 527 AudioSet labels) ---

def _mel():
    hz = lambda m: 700 * (10 ** (m / 2595) - 1)
    pts = hz(np.linspace(0, 2595 * np.log10(1 + 8000 / 700), 66))
    f = np.linspace(0, 8000, 257)[:, None]
    up, down = (f - pts[:-2]) / (pts[1:-1] - pts[:-2]), (pts[2:] - f) / (pts[2:] - pts[1:-1])
    return np.maximum(0, np.minimum(up, down)).astype(np.float32)


def labels():
    with open(media.models() / "ced.csv", encoding="utf8") as f:
        return [r["display_name"] for r in csv.DictReader(f)]


def hear(clips):
    """16 kHz mono clips [n, samples] to label chances [n, 527]."""
    w, bank = np.hanning(513)[:-1].astype(np.float32), _mel()
    p = np.pad(clips, ((0, 0), (256, 256)), "reflect")
    fr = np.lib.stride_tricks.sliding_window_view(p, 512, axis=1)[:, ::160] * w
    m = (np.abs(np.fft.rfft(fr, axis=-1)) ** 2).astype(np.float32) @ bank
    db = 10 * np.log10(np.maximum(m, 1e-10))
    db = np.maximum(db, db.max(axis=(1, 2), keepdims=True) - 120)
    return run("ced.onnx", None, {"feats": db.transpose(0, 2, 1).astype(np.float32)}, gpu=False)[0]


# --- speech to words (Whisper) ---

_whisper, _chip, _mine = None, None, threading.local()


SPOT = 20   # one in so many of the chip's answers is compared with the processor's, all through the film


def _faster(take_in):
    """Takes in sound on the graphics chip where that is sooner, else with `take_in`, the processor's way. The first piece goes
    both ways: only a chip that gives the same answer is used. Each later piece goes where it will be done first."""
    global _chip
    if not ROOMY or not chip.place():   # the chip holds the model a second time, mostly in the computer's own memory
        return take_in
    try:
        _chip = mine = chip.Chip()
    except OSError:
        return take_in
    state, slow, count, test = {"ok": None}, [0.0], [0], threading.Lock()

    def plain(x):
        t = time.perf_counter()
        y = take_in(x)
        t = time.perf_counter() - t
        slow[0] = slow[0] * 0.7 + t * 0.3 if slow[0] else t
        return y

    def either(x):
        if state["ok"] is False or x.shape != chip.SOUND:
            return take_in(x)
        if state["ok"] is None:
            if not test.acquire(blocking=False):
                return plain(x)   # the others go on meanwhile
            try:
                if state["ok"] is None:
                    y, z = plain(x), mine(x)
                    z = mine(x) if z is not None else z   # the first time it also prepares itself
                    mine.each = mine.last
                    state["ok"] = z is not None and chip.same(z, np.asarray(y)) and mine.each < slow[0]
                    if not state["ok"]:
                        mine.close()
                    return y
            finally:
                test.release()
        if state["ok"] and mine.due() <= slow[0]:
            y = mine(x)
            count[0] += 1
            if y is not None and np.isfinite(y).all() and (count[0] % SPOT or chip.same(y, np.asarray(plain(x)))):
                slow[0] *= 0.97   # with the pictures done the processor gets quicker; so it is tried again now and then
                import ctranslate2
                return ctranslate2.StorageView.from_array(y)
            state["ok"] = False   # no answer, or one that can't be trusted
        return plain(x)
    return either


def whisper():
    global _whisper
    with _lock:
        if _whisper is None:
            _ort()
            from faster_whisper import WhisperModel
            _whisper = WhisperModel(str(media.models() / "whisper"), device="cpu", compute_type="int8", cpu_threads=EARS[1], num_workers=EARS[0])
            # Whisper sometimes writes swear words as "f***". Forbidding the star makes it write what was said.
            v = _whisper.hf_tokenizer.get_vocab()
            _whisper.stars = [-1] + sorted(i for t, i in v.items() if "*" in t)
            # Taking in half a minute of sound is by far the slowest step. What the language check
            # took in is used again. (Leaving out the empty rest after a short piece is quicker, but loses words.)
            take_in, had = _faster(_whisper.encode), {}

            def once(x):
                k = hash(np.ascontiguousarray(x).tobytes())
                if k in had:
                    return had.pop(k)
                y = take_in(x)
                if x.ndim == 2 and len(had) < 5 and getattr(_mine, "keep", False):
                    had[k] = y
                return y
            _whisper.encode = once
    return _whisper


def several(job, items, tick=lambda f: None):
    """job(item) for every item, as many at once as speech allows. An error or a stop (raised by `tick`) ends the rest."""
    items, out = list(items), {}
    with ThreadPoolExecutor(EARS[0]) as ex:
        try:
            jobs = {ex.submit(job, x): i for i, x in enumerate(items)}
            left = set(jobs)
            while left:
                done, left = wait(left, 0.5, FIRST_COMPLETED)
                for j in done:
                    out[jobs[j]] = j.result()
                tick(len(out) / len(items))
        except BaseException:
            ex.shutdown(wait=False, cancel_futures=True)
            raise
    return [out[i] for i in range(len(items))]


def _timed(segs, keep):
    return [[x.start, x.end, x.word.strip(), round(x.probability, 3)] for s in segs if keep(s) for x in s.words or []]


def words(audio, language, hint=None, offset=0.0):
    """[[start, end, word, chance]] heard in a short piece of 16 kHz mono sound."""
    w = whisper()
    segs, _ = w.transcribe(audio, language=language, word_timestamps=True, condition_on_previous_text=False, suppress_tokens=w.stars, initial_prompt=hint, beam_size=1, no_speech_threshold=0.7)
    # Text that repeats itself, or comes from near silence, is made up
    return [[round(a + offset, 3), round(max(b, a + 0.02) + offset, 3), t, p] for a, b, t, p in _timed(segs, lambda s: s.compression_ratio <= 2.6 and not (s.no_speech_prob > 0.85 and s.avg_logprob < -1))]


def _pieces(spots, least=80, most=110):
    """Splits the talking into pieces of about a minute and a half, at the longest pause around there."""
    out, now, long = [], [], 0.0
    for z in spots:
        now.append(z)
        long += (z["end"] - z["start"]) / 16000
        if long >= most:
            run, best = 0.0, None
            for i in range(1, len(now)):
                run += (now[i - 1]["end"] - now[i - 1]["start"]) / 16000
                gap = now[i]["start"] - now[i - 1]["end"]
                if run >= least and (best is None or gap > best[0]):
                    best = (gap, i)
            i = best[1] if best else len(now)
            out.append(now[:i])
            now = now[i:]
            long = sum(z["end"] - z["start"] for z in now) / 16000
    return out + [now] if now else out


NAMES = {"eng": "en", "spa": "es", "fre": "fr", "fra": "fr", "ger": "de", "deu": "de", "ita": "it", "jpn": "ja", "chi": "zh", "zho": "zh", "kor": "ko", "por": "pt", "rus": "ru", "hin": "hi", "ara": "ar", "dut": "nl", "nld": "nl",
         "swe": "sv", "nor": "no", "nob": "no", "dan": "da", "fin": "fi", "pol": "pl", "tur": "tr", "cze": "cs", "ces": "cs", "hun": "hu", "gre": "el", "ell": "el", "heb": "he", "tha": "th", "ukr": "uk", "vie": "vi", "ind": "id"}


def _votes(audio, piece):
    """How likely each language is at the start of a piece."""
    w = whisper()
    x = w.feature_extractor(np.concatenate([audio[z["start"]:z["end"]] for z in piece]))[:, :-1]
    _mine.keep = True
    try:
        return dict(w.detect_language(features=x)[2])
    finally:
        _mine.keep = False


def tongue(audio, pieces, tag=""):
    """The film's language, by a vote of pieces from all over it. The opening alone can mislead (a song, a scene abroad).
    What the file says about itself counts as one vote."""
    sums = {tag: 1.0} if tag else {}
    for i in dict.fromkeys(int(len(pieces) * k) for k in (0.5, 0.25, 0.75, 0.1, 0.9)) if pieces else ():
        for k, p in _votes(audio, pieces[i]).items():
            sums[k] = sums.get(k, 0) + p
        best = sorted(sums.values(), reverse=True) + [0]
        if best[0] - best[1] > 1.4:
            break
    return max(sums, key=sums.get) if sums else "en"


def listen(audio, tag="", tick=lambda f: None, known=None):
    """Every word of the film: ([[start, end, word, chance]], language). Pieces already in `known` are not heard again."""
    _ort()
    from faster_whisper.transcribe import restore_speech_timestamps
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    known = {} if known is None else known
    spots, part = get_speech_timestamps(audio, VadOptions(min_silence_duration_ms=700, speech_pad_ms=350, threshold=0.35)), known.get("part")
    tick(0.02)
    w = whisper()
    tag = NAMES.get(tag, tag)
    tag = tag if tag in w.supported_languages else ""
    # What a try of ten minutes has heard stays; talk that runs over its ends is listened to again, whole
    open_ = [z for z in spots if z["start"] / 16000 < part["from"] or z["end"] / 16000 > part["to"]] if part else spots
    had = [x for x in part["words"] if not any(z["start"] / 16000 < x[1] and z["end"] / 16000 > x[0] for z in open_)] if part else []
    pieces = _pieces(open_)
    # What the file says about its language is believed at first, and checked with a piece from the middle on the way
    middle, sure, within = pieces[len(pieces) // 2] if pieces else None, [], {}   # within: how far the pieces at work are
    language = known.get("language") or tag or tongue(audio, pieces or _pieces(spots))
    if part and language != part["language"]:
        pieces, part, had = _pieces(spots), None, []
    if language != tag or not pieces:
        known["language"] = language

    def along(segs, k, long):
        for s in segs:
            within[k] = min(1, s.end / long)
            yield s

    def hear(piece):
        k = f"{language} {piece[0]['start']}-{piece[-1]['end']}"
        if piece is middle and "language" not in known:
            sure.append(_votes(audio, piece).get(tag, 0))
        if k not in known:
            segs, _ = w.transcribe(np.concatenate([audio[z["start"]:z["end"]] for z in piece]), language=language, word_timestamps=True, condition_on_previous_text=False, suppress_tokens=w.stars, beam_size=3, no_speech_threshold=0.7)
            segs = (s for s in along(segs, k, sum(z["end"] - z["start"] for z in piece) / 16000) if s.compression_ratio <= 2.6 and not (s.no_speech_prob > 0.85 and s.avg_logprob < -1))   # made-up text over music or noise
            known[k] = [[round(a, 3), round(max(b, a + 0.02), 3), t, p] for a, b, t, p in _timed(restore_speech_timestamps(segs, piece, 16000), lambda s: True)]
        within[k] = 1
        return known[k]
    while True:
        within.clear()
        heard = sum(several(hear, pieces, lambda f: tick(0.02 + sum(list(within.values())) / len(pieces) * 0.84)), [])
        if "language" not in known:
            known["language"] = language if sure and sure[0] > 0.5 else tongue(audio, pieces, tag)
            if known["language"] != language:
                language = known["language"]
                if part:
                    pieces, part, had = _pieces(spots), None, []
                continue
        break
    heard = sorted(heard + had)
    return sorted(heard + _missed(audio, heard, language, lambda f: tick(0.86 + f * 0.14), known, part)), language


def _missed(audio, heard, language, tick, known, part=None):
    """Words the first listen skipped. After loud music the voice detector can stay deaf for a while, so it is restarted
    every few seconds wherever nothing was heard, and what it finds is listened to again."""
    _ort()
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    opts, spots, last, looks = VadOptions(threshold=0.35, min_silence_duration_ms=400, speech_pad_ms=200, min_speech_duration_ms=200), [], 0.0, []
    for w in [*heard, [len(audio) / 16000] * 2]:
        at = last
        while w[0] - last > 0.8 and at < w[0]:
            if not (part and part["from"] <= at and min(w[0], at + 5) <= part["to"]):   # there it was done already
                looks.append((at, min(w[0], at + 5)))
            at += 4
        last = max(last, w[1])
    found = several(lambda q: get_speech_timestamps(np.array(audio[int(q[0] * 16000):int(q[1] * 16000)]), opts), looks, lambda f: tick(f * 0.1))
    for (at, _), zs in zip(looks, found):
        for z in zs:
            a, b = at + z["start"] / 16000, at + z["end"] / 16000
            if spots and a - spots[-1][1] < 0.5:
                spots[-1][1] = max(b, spots[-1][1])
            else:
                spots.append([a, b])
    groups, full, parts = [[]], 0.0, []
    for a, b in spots:   # no more than 24 seconds in one go; a word at a seam is whole in one of the two pieces
        a, b = max(0, a - 0.4), min(len(audio) / 16000, b + 0.4)
        while b - a > 24:
            parts.append((a, a + 24))
            a += 23
        parts.append((a, b))
    for a, b in parts:
        if groups[-1] and full + b - a > 27:
            groups.append([])
            full = 0.0
        groups[-1].append((a, b))
        full += b - a + 0.8

    def hear(group):
        k = "again " + " ".join(f"{a:.2f}" for a, _ in group)
        if k in known:
            return known[k]
        quiet, parts, starts, at, out = np.zeros(12800, np.float32), [], [], 0, []
        for a, b in group:   # several short pieces in one go, with a pause between
            x = audio[int(a * 16000):int(b * 16000)]
            starts.append((at / 16000, a, len(x) / 16000))
            parts += [x, quiet]
            at += len(x) + len(quiet)
        w = whisper()
        segs, _ = w.transcribe(np.concatenate(parts), language=language, word_timestamps=True, condition_on_previous_text=False, suppress_tokens=w.stars, beam_size=3, temperature=AGAIN)
        for x0, x1, text, sure in _timed(segs, lambda s: s.avg_logprob >= -0.8 and s.compression_ratio <= 2.6):   # the rest is a guess
            t0, a, n = next((q for q in reversed(starts) if q[0] <= (x0 + x1) / 2), starts[0])
            p, q = a + max(0, x0 - t0), a + min(n, x1 - t0)
            if q - p > 0.02 and not any(h[0] < q and h[1] > p for h in heard):
                out.append([round(p, 3), round(q, 3), text, sure])
        known[k] = out
        return out
    out = []
    for h in sorted(sum(several(hear, [g for g in groups if g], lambda f: tick(0.1 + f * 0.9)), [])):
        if not any(h[2] == o[2] and h[0] < o[1] and h[1] > o[0] for o in out[-4:]):   # heard in both pieces at a seam
            out.append(h)
    return out


AGAIN = [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]
