"""Finer points of a join: the film's own dissolves and fades, and music that rings out instead of stopping dead.

Nothing here invents pictures. Everything is measured from the film itself; only NumPy is needed.
"""
import numpy as np

# --- the film's own dissolves and fades ---

DARK = 9.0   # a thumbnail this dark (0-255) is black


def soft(keep, b, f, left=0, right=None):
    """A camera change at frame b that is a dissolve or a fade instead of a cut: (first frame that is mixed, first frame that
    is clean again). None for an ordinary cut. Cutting in the middle would leave a ghost of the removed picture."""
    n = len(keep)
    right = n if right is None else right
    w = int(1.5 * f)
    lo, hi = max(left, b - w), min(right, b + w, n)
    if b - lo < 6 or hi - b < 6:
        return None
    k = np.array(keep[lo:hi], np.float32).reshape(hi - lo, -1)
    o = b - lo
    step = np.abs(np.diff(k, axis=0)).mean(1)
    near = step[max(0, o - 3):o + 2].max()
    p, q = max(0, o - 8), min(len(k) - 1, o + 7)
    whole = np.abs(k[p] - k[q]).mean()
    if whole < 6 or near > 0.4 * whole:
        return None
    # How far each frame is on the way from the old picture to the new one
    A, B = np.median(k[:max(2, o // 4)], 0), np.median(k[-max(2, (len(k) - o) // 4):], 0)
    d = B - A
    way = (k - A) @ d / (d @ d + 1e-3)
    way = np.convolve(np.pad(way, 1, "edge"), np.ones(3) / 3, "valid")
    before = [i for i in range(o) if way[i] < 0.05]
    after = [i for i in range(o, len(k)) if way[i] > 0.95]
    i, j = (before[-1] + 1 if before else 0), (after[0] if after else len(k) - 1)
    return (lo + i, lo + j) if j - i >= 4 else None


def black(keep, i):
    return 0 <= i < len(keep) and float(np.asarray(keep[i]).mean()) < DARK and float(np.asarray(keep[i]).max()) < 40


# --- sound that rings out ---

def ring(tail, seconds, rate=48000):
    """What `tail` [samples, channels] would leave hanging in a room after it stops: no sound of the removed part is in it."""
    n = int(seconds * 1.1 * rate)
    t = np.arange(n) / rate
    rng = np.random.default_rng(5)
    size = 1 << int(np.ceil(np.log2(len(tail) + n)))
    hz = np.fft.rfftfreq(size, 1 / rate)
    out = np.zeros((len(tail) + n, tail.shape[1]), np.float32)
    for c in range(tail.shape[1]):
        ir = np.zeros(n)
        for lo, hi, share in ((0, 250, 0.9), (250, 2000, 1.0), (2000, 9000, 0.55)):   # treble dies first, as in a real room
            noise = np.fft.rfft(rng.standard_normal(n), n)
            h = np.fft.rfftfreq(n, 1 / rate)
            noise[(h < lo) | (h >= hi)] = 0
            ir += np.fft.irfft(noise, n) * 10 ** (-3 * t / (seconds * share))
        ir *= np.minimum(1, t / 0.004)
        y = np.fft.irfft(np.fft.rfft(tail[:, c], size) * np.fft.rfft(ir, size), size)[:len(out)]
        out[:, c] = y
    return out
