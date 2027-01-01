"""Takes a spoken word out of a soundtrack and leaves the music, footsteps and air behind it playing."""
import sys

import numpy as np

from . import models
from .media import RATE

# Bandit v2's speech part tells voices from music and noise. If its file isn't there, Matinee does the sum itself.
NETWORK, AROUND = "speech.onnx", 0.9   # seconds it listens to on each side of a word: more takes longer and is no better
FFT, HOP = 2048, 512


def separate(x, quiet, want=None):
    """The voice in x [channels, n] at 48 kHz, up to about 8 seconds long. `quiet` marks the samples where nobody talks.
    `want` (first, last sample) is the part that matters; far away from it the answer may be silence."""
    if NETWORK and (models.media.models() / NETWORK).exists():
        try:
            return _network(x, want)
        except Exception as e:   # a damaged file must never cost someone their film
            print(f"{NETWORK}: {type(e).__name__}; words are taken out without it", file=sys.stderr)
    return _above(x, quiet)


def _network(x, want):
    n, out = x.shape[1], np.zeros_like(x)
    a, b = want or (0, n)
    more = max(AROUND * RATE, 1.25 * RATE - (b - a) / 2) if want else 0
    a, b = int(max(0, min(a - more, n - 2.5 * RATE))), int(min(n, max(b + more, 2.5 * RATE)))
    if b - a < FFT:
        return out
    k = -(-(b - a) // HOP)
    w = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(FFT) / FFT)).astype(np.float32)
    norm = np.sqrt((w ** 2).sum())
    y = np.pad(x[:, a:b], ((0, 0), (FFT // 2, FFT // 2 + k * HOP - (b - a))), mode="reflect")
    at = np.arange(0, k * HOP + 1, HOP)[:, None] + np.arange(FFT)
    s = np.fft.rfft(y[:, at] * w, axis=-1) / norm
    mid = s.mean(0, keepdims=True)   # it listens to all channels mixed together, and its answer goes for each of them
    # One thread for each word and several words side by side: three times as fast as one word on all threads
    m = models.run(NETWORK, None, {"spec": np.stack([mid.real, mid.imag], -1).astype(np.float32)}, gpu=False)[0]
    z = np.fft.irfft(s * (m[..., 0] + 1j * m[..., 1]) * norm, axis=-1) * w
    v, d = np.zeros_like(y), np.zeros(y.shape[1], np.float32)
    for i, p in enumerate(at[:, 0]):
        v[:, p:p + FFT] += z[:, i]
        d[p:p + FFT] += w * w
    v = (v / np.maximum(d, 1e-6))[:, FFT // 2:FFT // 2 + b - a]
    e = min(RATE // 10, (b - a) // 2)   # eased in and out, except at the ends of the sound itself
    if a > 0:
        v[:, :e] *= ramp(e)
    if b < n:
        v[:, -e:] *= ramp(e)[::-1]
    out[:, a:b] = v
    return out


def _above(x, quiet):
    """Without a network: the voice is what stands out above the sound just before and after the words, and what both
    speakers play alike. What was there anyway (music, wind, traffic) stays at the level it had."""
    n = x.shape[1]
    w = np.sqrt(np.hanning(FFT + 1)[:-1]).astype(np.float32)
    y = np.pad(x, ((0, 0), (FFT, 2 * FFT)))
    at = np.arange(0, y.shape[1] - FFT + 1, HOP)[:, None] + np.arange(FFT)
    s = np.fft.rfft(y[:, at] * w, axis=-1)
    size = np.abs(s) + 1e-9
    calm = np.pad(quiet.astype(np.float32), (FFT, 2 * FFT))[at].mean(1) > 0.99
    calm[(at[:, 0] < FFT) | (at[:, -1] >= FFT + n)] = False
    if calm.sum() >= 12:
        usual = np.quantile(size[:, calm], 0.7, axis=1)
    else:   # someone talks all the time: the quietest moments of each pitch have to do
        usual = np.quantile(size, 0.15, axis=1)
    centre = np.clip(2 * (s[0] * s[1].conj()).real / (size[0] ** 2 + size[1] ** 2), 0, 1) ** 2
    share = np.clip(1 - 1.2 * usual[:, None] / size, 0, 1) * centre
    f = np.fft.rfftfreq(FFT, 1 / RATE)
    share *= np.clip((f - 70) / 40, 0, 1) * np.clip((14000 - f) / 4000, 0, 1)
    even = np.ones(5) / 5
    share = np.apply_along_axis(lambda q: np.convolve(q, even, "same"), 2, share)   # neighbouring pitches move together
    v, z = np.zeros_like(y), np.fft.irfft(s * share, axis=-1) * w
    for i, a in enumerate(at[:, 0]):
        v[:, a:a + FFT] += z[:, i]
    return (v[:, FFT:FFT + n] / (FFT / HOP / 2)).astype(np.float32)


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


def _carries(part, voice, exact):
    """Is this voice in these channels too, louder than -30 dB of itself?"""
    i, j = int(max(0, exact[0]) * RATE), int(exact[1] * RATE)
    q = voice[i:j]
    return bool((np.abs(part[:, i:j] @ q) > 0.03 * (q @ q)).any())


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
        exact, talk, quiet = None, None, np.ones(n, bool)
        for p, q in [(a, b), *((c[0], c[1]) for c in words if c[1] > t0 and c[0] < t0 + n / RATE)]:
            quiet[int(max(0, p - t0 - 0.12) * RATE):int(max(0, q - t0 + 0.12) * RATE)] = False
        for chans in _front(x.shape[0]):
            part = x[list(chans)] if len(chans) == 2 else np.repeat(x[list(chans)], 2, 0)
            if np.abs(part).max() < 1e-5:
                continue
            if exact and strength == 1 and not _carries(part, first, exact):
                continue   # the voice came from the centre alone: music on the sides stays exactly as it was
            v = np.zeros_like(part)
            # The second try fills in room tone, and has to know about every voice nearby, not only this word's
            want = (int((a - t0) * RATE), int((b - t0) * RATE)) if strength == 1 else None
            step = int(5.8 * RATE)
            if n <= int(7.6 * RATE):
                v = separate(part, quiet, want)
            else:   # a long line: overlapping windows
                den = np.zeros(n, np.float32) + 1e-6
                for s in range(0, n, step):
                    e = min(n, s + int(7.6 * RATE))
                    g = np.minimum(np.arange(1, e - s + 1), np.arange(e - s, 0, -1)).astype(np.float32)
                    v[:, s:e] += separate(part[:, s:e], quiet[s:e], want and (max(0, want[0] - s), min(e, want[1]) - s)) * g
                    den[s:e] += g
                v /= den
            if exact is None:   # the first (centre or stereo) voice decides the timing for all channels
                first = v.mean(0)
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


def soften(audio, a, b, floor_db=-9.0, offset=0):
    """Turns a bang down so it no longer makes anyone jump, easing in and out. `audio` starts at sample `offset` of the film."""
    i, j = max(0, int(a * RATE)), int(b * RATE)
    p, q = max(i, offset), min(j, offset + len(audio))
    if q <= p:
        return
    g = 1 + (10 ** (floor_db / 20) - 1) * window(j - i, 0, j - i, int(0.12 * RATE))[p - i:q - i]
    audio[p - offset:q - offset] *= g[:, None]


def alone(audio, a, b, words=(), under=0.25):
    """A line for another picture: the voice as it is, and what goes on behind it turned down (12 dB). [a, b) in seconds of
    `audio` [frames, channels], changed in place, eased at both ends."""
    i, j = max(0, int((a - 0.1) * RATE)), min(len(audio), int((b + 0.1) * RATE))
    lo, hi = max(0, i - RATE), min(len(audio), j + RATE)
    if j - i < RATE // 10:
        return
    x = np.array(audio[lo:hi], np.float32).T
    n, quiet, out = x.shape[1], np.ones(x.shape[1], bool), x * under
    for p, q in words:
        if q > lo / RATE and p < hi / RATE:
            quiet[int(max(0, p - 0.12 - lo / RATE) * RATE):int(max(0, q + 0.12 - lo / RATE) * RATE)] = False
    long, step = int(7.6 * RATE), int(5.8 * RATE)
    for chans in _front(x.shape[0]):
        part = x[list(chans)] if len(chans) == 2 else np.repeat(x[list(chans)], 2, 0)
        if np.abs(part).max() < 1e-5:
            continue
        v, den = np.zeros_like(part), np.zeros(n, np.float32) + 1e-6
        for s in range(0, max(1, n - (long - step)), step):
            e = min(n, s + long)
            g = np.minimum(np.arange(1, e - s + 1), np.arange(e - s, 0, -1)).astype(np.float32)
            v[:, s:e] += separate(part[:, s:e], quiet[s:e]) * g
            den[s:e] += g
        out[list(chans)] += (v / den)[:len(chans)] * (1 - under)
    g = window(n, i - lo, j - lo, int(0.05 * RATE)) if i > 0 else np.ones(n, np.float32)
    audio[lo:hi] = (x * (1 - g) + out * g).T
