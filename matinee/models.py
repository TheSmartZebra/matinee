"""The on-device models. Each loads when first needed; nothing here uses the network."""
import csv
import ctypes
import gc
import os
import sys
import threading
import time

import numpy as np

from . import media

_live, _lock = {}, threading.Lock()
THREADS = max(2, min(12, (os.cpu_count() or 4) * 2 // 3))


# A small input per model that may use the graphics card, to compare its answers with the processor's
PROBE = {"demucs.onnx": ("mix", (1, 2, 343980), 0.1), "transnetv2.onnx": ("input", (1, 100, 27, 48, 3), 255), "siglip2/vision.onnx": ("pixel_values", (4, 3, 224, 224), 1)}


def _plain(ort, threads):
    o = ort.SessionOptions()
    o.log_severity_level, o.intra_op_num_threads = 3, threads or THREADS
    o.enable_cpu_mem_arena = False   # the arena keeps gigabytes after one use
    return o


def _agree(cpu, fast, probe):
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
    return bool(same and times[0] < times[1])


def session(name, threads=None, gpu=True):
    import onnxruntime as ort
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
                    if _agree(cpu, fast, PROBE[name]):
                        _live[name] = fast
                except Exception as e:
                    print(f"{name}: the graphics card can't run this ({type(e).__name__}); using the processor", file=sys.stderr)
        return _live[name]


def unload(*names):
    with _lock:
        for n in names or list(_live):
            _live.pop(n, None)


def rest():
    """Gives all the memory back; the models load again in a second or two when needed."""
    global _whisper
    unload()
    with _lock:
        _whisper = None
    gc.collect()
    if sys.platform == "linux":
        try:
            ctypes.CDLL("libc.so.6").malloc_trim(0)
        except (OSError, AttributeError):
            pass


# --- where one shot ends and the next begins (TransNetV2) ---

def cuts(small, keep, tick=lambda f: None):
    """`small`: every frame as 27x48 RGB, `keep`: the same at 9x16. Returns the chance that a new shot starts after each frame.

    A plain hard cut in a calm stretch is obvious from the frame difference; the network looks at everything else.
    """
    n = len(small)
    out, step, edge = np.zeros(n, np.float32), 70, 15
    if n < 2:
        return out
    d = np.concatenate([np.abs(np.diff(np.array(keep[a:a + 4097], np.int16), axis=0)).mean(axis=(1, 2, 3)) for a in range(0, n - 1, 4096)])
    around = np.lib.stride_tricks.sliding_window_view(np.pad(d, 8, "edge"), 17)
    usual = np.median(around[:, [0, 1, 2, 3, 4, 5, 6, 10, 11, 12, 13, 14, 15, 16]], axis=1)
    hard = np.flatnonzero((d > 9) & (d > 5 * usual + 4))
    lone = np.array([h for k, h in enumerate(hard) if (k == 0 or h - hard[k - 1] > 12) and (k == len(hard) - 1 or hard[k + 1] - h > 12)], int)
    calm = d < 4
    for h in lone:
        calm[max(0, h - 1):h + 2] = True
    s = session("transnetv2.onnx")
    for a in range(0, n, step):
        m = min(step, n - a)
        here = lone[(lone >= a) & (lone < a + m)]
        drift = np.abs(np.array(keep[a], np.int16) - np.array(keep[a + m - 1], np.int16)).mean()
        if calm[a:a + m].all() and (len(here) or drift < 10):
            out[here] = 1
        else:
            idx = np.clip(np.arange(a - edge, a - edge + 100), 0, n - 1)
            y = s.run(None, {"input": small[idx].astype(np.float32)[None]})[0][0, :, 0]
            if y.min() < 0 or y.max() > 1:
                y = 1 / (1 + np.exp(-y))
            out[a:a + m] = y[edge:edge + m]
        tick(min(1, (a + m) / n))
    return out


# --- what a picture shows (SigLIP 2) ---

def see(batch):
    """uint8 RGB pictures [n, 224, 224, 3] to unit vectors."""
    s = session("siglip2/vision.onnx")
    x = (batch.astype(np.float32) / 127.5 - 1).transpose(0, 3, 1, 2)
    v = s.run(["pooler_output"], {"pixel_values": x})[0]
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
    return session("ced.onnx", gpu=False).run(None, {"feats": db.transpose(0, 2, 1).astype(np.float32)})[0]


# --- speech to words (Whisper) ---

_whisper = None


def whisper():
    global _whisper
    with _lock:
        if _whisper is None:
            from faster_whisper import WhisperModel
            path, kw = str(media.models() / "whisper"), dict(cpu_threads=THREADS, num_workers=1)
            _whisper = WhisperModel(path, device="cpu", compute_type="int8", **kw)
            # Whisper sometimes writes swear words as "f***". Forbidding the star makes it write what was said.
            v = _whisper.hf_tokenizer.get_vocab()
            _whisper.stars = [-1] + sorted(i for t, i in v.items() if "*" in t)
    return _whisper


def words(audio, language=None, hint=None, tick=lambda f: None, offset=0.0, quick=False):
    """[[start, end, word, chance]] for 16 kHz mono float audio."""
    w = whisper()
    segs, info = w.transcribe(audio, language=language, word_timestamps=True, condition_on_previous_text=False, suppress_tokens=w.stars,
                              initial_prompt=hint, beam_size=1 if quick else 3, vad_filter=not quick, no_speech_threshold=0.7,
                              vad_parameters=None if quick else {"min_silence_duration_ms": 700, "speech_pad_ms": 350, "threshold": 0.35})
    out, total = [], max(len(audio) / 16000, 0.1)
    for s in segs:
        if s.compression_ratio > 2.6 or (s.no_speech_prob > 0.85 and s.avg_logprob < -1):
            continue   # made-up text over music or noise
        out += [[round(x.start + offset, 3), round(max(x.end, x.start + 0.02) + offset, 3), x.word.strip(), round(x.probability, 3)] for x in s.words or []]
        tick(min(1, s.end / total))
    return out, info.language


def missed(audio, heard, language):
    """Words the first listen skipped. After loud music the voice detector can stay deaf for a while, so it is restarted
    every few seconds wherever nothing was heard, and what it finds is listened to again."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    opts, spots, last = VadOptions(threshold=0.35, min_silence_duration_ms=400, speech_pad_ms=200, min_speech_duration_ms=200), [], 0.0
    for w in [*heard, [len(audio) / 16000] * 2]:
        at = last
        while w[0] - last > 0.8 and at < w[0]:
            for z in get_speech_timestamps(audio[int(at * 16000):int(min(w[0], at + 5) * 16000)], opts):
                a, b = at + z["start"] / 16000, at + z["end"] / 16000
                if spots and a - spots[-1][1] < 0.5:
                    spots[-1][1] = max(b, spots[-1][1])
                else:
                    spots.append([a, b])
            at += 4
        last = max(last, w[1])
    out, group, full = [], [], 0.0

    def listen():
        quiet, parts, starts, at = np.zeros(12800, np.float32), [], [], 0
        for a, b in group:   # several short pieces in one go, with a pause between
            x = audio[int(a * 16000):int(b * 16000)]
            starts.append((at / 16000, a, len(x) / 16000))
            parts += [x, quiet]
            at += len(x) + len(quiet)
        w = whisper()
        for s in w.transcribe(np.concatenate(parts), language=language, word_timestamps=True, condition_on_previous_text=False, suppress_tokens=w.stars, beam_size=3)[0]:
            if s.avg_logprob < -0.8 or s.compression_ratio > 2.6:
                continue   # a guess
            for x in s.words or []:
                t0, a, n = next((q for q in reversed(starts) if q[0] <= (x.start + x.end) / 2), starts[0])
                p, q = a + max(0, x.start - t0), a + min(n, x.end - t0)
                if q - p > 0.02 and not any(h[0] < q and h[1] > p for h in heard):
                    out.append([round(p, 3), round(q, 3), x.word.strip(), round(x.probability, 3)])

    for a, b in spots:
        a, b = max(0, a - 0.4), min(len(audio) / 16000, b + 0.4, a + 24)
        if group and full + b - a > 27:
            listen()
            group, full = [], 0.0
        group.append((a, b))
        full += b - a + 0.8
    if group:
        listen()
    return out
