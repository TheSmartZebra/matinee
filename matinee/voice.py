"""Takes a spoken word out of a soundtrack and leaves the music, footsteps and air behind it playing."""
import numpy as np
from scipy.signal import resample_poly

from . import models
from .media import RATE

LEN = 343980   # the separator's fixed window: 7.8 seconds at 44.1 kHz


def separate(x):
    """The voice in x [2, n] at 48 kHz, up to about 7 seconds long."""
    n = x.shape[1]
    y = resample_poly(x, 147, 160, axis=1).astype(np.float32)[:, :LEN]
    pad = LEN - y.shape[1]
    y = np.pad(y, ((0, 0), (pad // 2, pad - pad // 2)))
    v = models.session("demucs.onnx").run(None, {"mix": y[None]})[0][0, 3]
    v = resample_poly(v[:, pad // 2:LEN - (pad - pad // 2)], 160, 147, axis=1)[:, :n]
    return np.pad(v, ((0, 0), (0, n - v.shape[1]))).astype(np.float32)


def ramp(n):
    return (0.5 - 0.5 * np.cos(np.linspace(0, np.pi, n, dtype=np.float32)))


def window(n, a, b, fade):
    """0 outside [a, b), 1 inside, smooth at both ends (fades sit inside the span)."""
    g = np.zeros(n, np.float32)
    a, b = max(0, a), min(n, b)
    if b <= a:
        return g
    f = min(fade, (b - a) // 2)
    g[a:b] = 1
    if f:
        g[a:a + f] = ramp(f)
        g[b - f:b] = ramp(f)[::-1]
    return g


def edges(voice, a, b, lo, hi):
    """Moves a word's rough start and end to the quietest nearby moment of the voice, without entering its neighbours."""
    hop = RATE // 200
    e = np.sqrt(np.convolve((voice ** 2).mean(0), np.ones(hop * 3) / (hop * 3), "same"))[::hop]
    def best(c, before, after):
        i0, i1 = max(int((c - before) * 200), int(lo * 200), 0), min(int((c + after) * 200), int(hi * 200), len(e) - 1)
        if i1 <= i0:
            return c
        t = np.arange(i0, i1 + 1)
        return float(t[np.argmin(e[t] + 0.15 * e.max() * np.abs(t / 200 - c))] / 200)
    s, f = best(a, 0.20, 0.07), best(b, 0.07, 0.25)
    return (s, f) if f - s > 0.04 else (a, b)


def _front(ch):
    """Which channels carry talking: ([pairs or single channels])."""
    return {1: [(0,)], 2: [(0, 1)]}.get(ch, [(2,), (0, 1)])


def room(bed, talk, a, b):
    """Air for [a, b): nearby sound with nobody talking, looped with soft joins and matched in level."""
    n, need = bed.shape[1], b - a
    size, best = min(max(RATE // 4, need // 2), RATE), None
    for s in range(0, n - size, RATE // 20):
        if s + size > a - 480 and s < b + 480:
            continue
        near = abs((s + size / 2) - (a + b) / 2) / n
        cost = float(talk[s:s + size].mean()) * 50 + near + float(bed[:, s:s + size].std())
        if best is None or cost < best[0]:
            best = (cost, s)
    if best is None:
        return np.zeros((bed.shape[0], need), np.float32)
    p, f = bed[:, best[1]:best[1] + size], size // 4
    out, at = np.zeros((bed.shape[0], need + size), np.float32), 0
    g = np.ones(size, np.float32)
    g[:f], g[-f:] = np.sin(np.linspace(0, np.pi / 2, f)), np.cos(np.linspace(0, np.pi / 2, f))
    out[:, :size] += p * np.concatenate([np.ones(f, np.float32), g[f:]])
    at, flip = size - f, True
    while at < need:
        q = p[:, ::-1] if flip else p
        out[:, at:at + size] += (q * g)[:, :out.shape[1] - at]
        at, flip = at + size - f, not flip
    return out[:, :need]


def lift(audio, spans, words, strength=1):
    """Removes the voice inside `spans` [(start, end)] of `audio` (float [frames, channels] at 48 kHz, changed in place).

    Strength 1 subtracts the voice. Strength 2 also swaps what is left near the voice for room tone; it is used when a
    check still hears the word. Returns the exact spans used.
    """
    total, used = len(audio), []
    for a, b in spans:
        mid, half = (a + b) / 2, max(3.3, (b - a) / 2 + 1.2)
        w0, w1 = int(max(0, mid - half) * RATE), int(min(total / RATE, mid + half) * RATE)
        x = np.array(audio[w0:w1], np.float32).T
        t0, n = w0 / RATE, w1 - w0
        lo = max([w[1] for w in words if w[1] <= a + 0.06] + [0]) - 0.03
        hi = min([w[0] for w in words if w[0] >= b - 0.06] + [1e9]) + 0.03
        exact, talk = None, None
        for chans in _front(x.shape[0]):
            part = x[list(chans)] if len(chans) == 2 else np.repeat(x[list(chans)], 2, 0)
            if np.abs(part).max() < 1e-5:
                continue
            v = np.zeros_like(part)
            step = int(5.8 * RATE)
            if n <= int(7.6 * RATE):
                v = separate(part)
            else:   # a long line: overlapping windows
                den = np.zeros(n, np.float32) + 1e-6
                for s in range(0, n, step):
                    e = min(n, s + int(7.6 * RATE))
                    g = np.minimum(np.arange(1, e - s + 1), np.arange(e - s, 0, -1)).astype(np.float32)
                    v[:, s:e] += separate(part[:, s:e]) * g
                    den[s:e] += g
                v /= den
            if exact is None:   # the first (centre or stereo) voice decides the timing for all channels
                exact = edges(v, a - t0, b - t0, lo - t0, hi - t0)
                m = np.sqrt((v ** 2).mean(0))
                talk = (m > 0.06 * m.max() + 1e-6).astype(np.float32)
            g = window(n, int(exact[0] * RATE) - 480, int(exact[1] * RATE) + 720, 720)
            bed = part - v
            new = part - v * g
            if strength > 1:
                i, j = max(0, int(exact[0] * RATE) - 480), min(n, int(exact[1] * RATE) + 720)
                new[:, i:j] = new[:, i:j] * (1 - g[i:j]) + room(bed, talk, i, j) * g[i:j]
            x[list(chans)] = new[:len(chans)]
        audio[w0:w1] = x.T
        used.append((exact[0] + t0, exact[1] + t0) if exact else (a, b))
    return used


def soften(audio, a, b, floor_db=-9.0):
    """Turns a bang down so it no longer makes anyone jump, easing in and out."""
    i, j = max(0, int(a * RATE)), min(len(audio), int(b * RATE))
    if j <= i:
        return
    g = 1 + (10 ** (floor_db / 20) - 1) * window(j - i, 0, j - i, int(0.12 * RATE))
    audio[i:j] = audio[i:j] * g[:, None]
