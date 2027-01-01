"""A scene that stays but is easier to bear: a little darker and paler, its sudden loud sounds turned down.

Nothing is cut and nothing is added. The plan holds every such stretch as frames with a soft start and end, and the finished
film, the previews and "Watch edited" all follow the same numbers.
"""
import numpy as np

DARK, PALE = 0.8, 0.55    # what is left of the brightness and of the colours
EASE = 0.8                # seconds it takes to get there, where no camera cut hides the change
STEP = 0.05               # one value for the loudness each so many seconds
MOST = 12.0               # dB a sudden sound is turned down at most


# --- what goes into the plan ---

def spans(list_, gap):
    """[(a, b, ids)] with neighbours put together."""
    out = []
    for a, b, ids in sorted(list_, key=lambda x: x[:2]):
        if out and a - out[-1][1] <= gap:
            out[-1][1], out[-1][2] = max(out[-1][1], b), out[-1][2] + ids
        else:
            out.append([a, b, list(ids)])
    return out


def calm(seams, found, softs):
    """The stretches to make calmer, for plan.make(). `found`: [(first frame, after-last frame, ids)]."""
    f, out = seams.f, []
    for a, b, ids in spans(found, EASE * f):
        a, b = max(0, int(a)), min(seams.n, int(b))
        if b <= a:
            continue
        ease = lambda x: 0 if x in seams.bounds else int(round(EASE * f))   # a new shot may simply look different
        out.append({"way": "calm", "a": a, "b": b, "ids": sorted(set(ids)), "rise": ease(a), "fall": ease(b), "levels": quieter(seams.env, a / f, b / f, softs)})
    return out


def quieter(env, a, b, softs=()):
    """How far to turn the sound down, as [[second, dB]], with straight lines between: only what stands out above the film
    around it, already a moment before it comes, so that nothing jumps. `env`: loudness in dB every 10 ms."""
    i, j = int(a * 100), min(len(env), int(b * 100) + 1)
    if j - i < 10:
        return []
    e = env[i:j].astype(np.float32)
    for s in softs:   # a bang that is softened anyway isn't turned down twice
        e[max(0, int(s["a"] * 100) - i):max(0, int(s["b"] * 100) - i)] -= 9
    near = env[max(0, i - 6000):j + 6000]
    usual = min(np.percentile(near, 70), np.percentile(env, 75)) + 4
    down = np.clip((e - usual) * 0.7, 0, MOST)
    k = int(STEP * 100)
    down = np.pad(down, (0, -len(down) % k)).reshape(-1, k).max(1)
    wide = np.pad(down, 4).astype(np.float32)
    down = np.max([wide[x:len(wide) - 8 + x] for x in range(1, 8)], 0)   # 0.15 s early and late ...
    down = np.convolve(np.pad(down, 2, "edge"), np.array([1, 2, 3, 2, 1]) / 9, "valid")      # ... and round at the corners
    down[[0, -1]] = 0
    pts = [[round(i / 100 + n * STEP, 2), -round(float(d), 1)] for n, d in enumerate(down)]
    return [p for n, p in enumerate(pts) if n in (0, len(pts) - 1) or not pts[n - 1][1] == p[1] == pts[n + 1][1]]


def level(audio, points, rate, offset=0):
    """Turns `audio` (which starts at sample `offset` of the film) up and down along the points, in place."""
    if not points:
        return
    p, q = max(offset, int(points[0][0] * rate)), min(offset + len(audio), int(points[-1][0] * rate) + 1)
    if q > p:
        t, db = zip(*points)
        k = np.arange(p // 240, q // 240 + 2)   # a value every 5 ms, straight lines between
        g = np.interp(np.arange(p, q), k * 240, 10 ** (np.interp(k * 240 / rate, t, db) / 20)).astype(np.float32)
        audio[p - offset:q - offset] *= g[:, None]


def strength(v, i):
    """How much of its effect a stretch has on frame i: 0 to 1, soft at both ends."""
    if v["a"] <= i < v["b"]:
        return 1.0
    x = (i - v["a"] + v["rise"] + 1) / (v["rise"] + 1) if i < v["a"] else (v["b"] + v["fall"] - i) / (v["fall"] + 1)
    return float(0.5 - 0.5 * np.cos(np.pi * x)) if 0 < x < 1 else 0.0


def moved(veils, by):
    """The same stretches for a piece of the film that starts at frame `by`."""
    return [{**v, "a": v["a"] - by, "b": v["b"] - by} for v in veils]


# --- the picture ---

# Light and number for the two kinds of HDR, 0 to 1 each. In the others, darker is a plain multiplication.
def _pq(n):
    x = np.maximum(n, 0) ** (1 / 78.84375)
    return (np.maximum(x - 0.8359375, 0) / (18.8515625 - 18.6875 * x)) ** (1 / 0.1593017578125)


def _pq_back(y):
    x = np.maximum(y, 0) ** 0.1593017578125
    return ((0.8359375 + 18.8515625 * x) / (1 + 18.6875 * x)) ** 78.84375


def _hlg(n):
    return np.where(n <= 0.5, n * n / 3, (np.exp((n - 0.55991073) / 0.17883277) + 0.28466892) / 12)


def _hlg_back(y):
    return np.where(y <= 1 / 12, np.sqrt(3 * np.maximum(y, 0)), 0.17883277 * np.log(np.maximum(12 * y - 0.28466892, 1e-6)) + 0.55991073)


class Painter:
    """Changes the raw pictures (planes of brightness and colour) on their way into the new film."""
    def __init__(self, info, veils, w, h, pix):
        self.veils, self.y = sorted(veils, key=lambda v: v["a"]), w * h
        self.deep = "10" in pix
        self.kind, self.top = (np.dtype("<u2"), 1024) if self.deep else (np.dtype(np.uint8), 256)
        wide = info["color"].get("color_range") == "pc"
        self.lo, self.hi = (0, self.top - 1) if wide else (self.top // 16, self.top * 235 // 256)
        self.curve = info["color"].get("color_transfer")
        self.tables = {}

    def __call__(self, fr, i):
        m = max((strength(v, i) for v in self.veils if v["way"] == "calm"), default=0)
        return self._calm(fr, m) if m else fr

    def _table(self, m):
        m = round(m * 64) / 64
        if m not in self.tables:
            k, pale, n = 1 - (1 - DARK) * m, 1 - (1 - PALE) * m, np.arange(self.top, dtype=np.float64)
            v = (n - self.lo) / (self.hi - self.lo)
            if self.curve == "smpte2084":     # these numbers go with the logarithm of the light: less light takes the same off every colour
                y, c = _pq_back(_pq(np.clip(v, 0, 1)) * k ** 2.4), pale
            elif self.curve == "arib-std-b67":
                y, c = _hlg_back(_hlg(np.clip(v, 0, 1)) * k ** 2), pale * (1 + k) / 2
            else:
                y, c = v * k, pale * k
            mid = self.top // 2
            self.tables[m] = tuple((np.clip(x, 0, self.top - 1) + 0.5).astype(self.kind) for x in (self.lo + y * (self.hi - self.lo), mid + (n - mid) * c))
        return self.tables[m]

    def _calm(self, fr, m):
        x = np.frombuffer(fr, self.kind)
        y, c = self._table(m)
        if self.deep:
            x = np.minimum(x, self.top - 1)
        return np.concatenate([y[x[:self.y]], c[x[self.y:]]]).tobytes()
