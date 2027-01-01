"""A scene that stays but is easier to bear: calmer (a little darker and paler, its sudden loud sounds turned down), or
hidden behind a blur, all of the picture or the part the person marked.

Nothing is cut and nothing is added. The plan holds every such stretch as frames with a soft start and end, and the finished
film, the previews and "Watch edited" all follow the same numbers.
"""
import numpy as np

from . import joins, track

DARK, PALE = 0.8, 0.55    # what is left of the brightness and of the colours
EASE = 0.8                # seconds it takes to get there, where no camera cut hides the change
STEP = 0.05               # one value for the loudness each so many seconds
MOST = 12.0               # dB a sudden sound is turned down at most
BLUR = 1 / 10             # the blur's radius, as a share of the picture's height: large shapes and light are all that is left
SOFT = 0.35               # seconds in which the blur comes and goes, before and after the marked part
GROW = 8                  # frames in which a covered part grows to all of the picture
EDGE = 0.05               # the soft edge around a covered part, as a share of the height; it lies outside
SURE = 2                  # frames more on each side, should a camera cut have been found a little late
LOW, OFF = -14.0, -100.0  # dB: the sound under a blur, by choice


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


def blur(seams, found, folder=None, data=None, marks=()):
    """The stretches to blur, for plan.make(). `found`: [(first frame, after-last frame, ids, sound)], sound "", "low" or
    "off". All of each stretch is behind the full blur; it comes and goes outside. `marks`: the boxes a person drew."""
    f, n, shots, out = seams.f, seams.n, seams.bounds, []

    def own(x):
        """A dissolve shows the next scene before it begins."""
        k = int(np.searchsorted(shots, x))
        if not 0 < x < n or shots[k] != x:
            return x, x
        return joins.soft(seams.keep, x, f, int(shots[k - 1]), int(shots[k + 1]) if k + 1 < len(shots) else n) or (x, x)

    for how in ("", "low", "off"):
        for a, b, ids in spans([x[:3] for x in found if x[3] == how], 3 * SOFT * f):
            if min(n, b) <= a:
                continue
            a0, b0 = max(0, int(a)), min(n, int(b))
            a, b, soft = max(0, int(own(a0)[0]) - SURE), min(n, int(own(b0)[1]) + SURE), int(round(SOFT * f))
            t0, t1, db = round(a / f, 2), round(b / f, 2), {"": 0, "low": LOW, "off": OFF}[how]
            out.append({"way": "blur", "a": a, "b": b, "ids": sorted(set(ids)), "rise": min(soft, a), "fall": min(soft, n - b), "sound": how,
                        "levels": [[round(t0 - 0.2, 2), 0], [t0, db], [t1, db], [round(t1 + 0.2, 2), 0]] if db else [],
                        "shots": [int(x) for x in shots if a0 < x < b0]})
            if marks:
                part(out[-1], a0, b0, shots, folder, data, marks)
    return out


def part(v, a, b, shots, folder, data, marks):
    """Blurs only what the person marked, wherever that could be followed. [a, b) is what was found; the veil is a little longer."""
    lo, hi = v["a"] - v["rise"], v["b"] + v["fall"]
    got = track.areas(folder, data, marks, lo, hi)
    if not any(got[a - lo:b - lo]):
        return
    if a in shots and got[a - lo] and a - v["a"] <= SURE:   # a shot that begins here: nothing to ease into in the one before
        got[:a - lo], v["rise"] = [got[a - lo]] * (a - lo), 0
    if b in shots and got[b - 1 - lo] and v["b"] - b <= SURE:
        got[b - lo:], v["fall"] = [got[b - 1 - lo]] * (hi - b), 0
    # Before all of the picture goes behind the blur, the covered part grows until it is all of it, and the other way round
    far = [0 if r is None else 99 for r in got]
    for order in (range(1, len(got)), range(len(got) - 2, -1, -1)):
        for i in order:
            j = i - 1 if order.step > 0 else i + 1
            if not any(min(i, j) < x - lo <= max(i, j) for x in shots):   # a new shot needs no easing
                far[i] = min(far[i], far[j] + 1)
    for i, r in enumerate(got):
        if r and far[i] < GROW:
            m = 1 - far[i] / GROW
            got[i] = [round(x * (1 - m) + y * m, 4) for x, y in zip(r, (0, 0, 1, 1))]
    v["area"] = {"from": lo, "boxes": got}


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
    return [{**v, "a": v["a"] - by, "b": v["b"] - by, **({"area": {**v["area"], "from": v["area"]["from"] - by}} if v.get("area") else {})} for v in veils]


def area(v, i):
    """The part of frame i this stretch covers; None: all of it."""
    r, k = v.get("area"), 0
    return r["boxes"][k] if r and 0 <= (k := i - r["from"]) < len(r["boxes"]) else None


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
        self.veils, self.w, self.h, self.y = sorted(veils, key=lambda v: v["a"]), w, h, w * h
        self.deep = "10" in pix
        self.kind, self.top = (np.dtype("<u2"), 1024) if self.deep else (np.dtype(np.uint8), 256)
        wide = info["color"].get("color_range") == "pc"
        self.lo, self.hi = (0, self.top - 1) if wide else (self.top // 16, self.top * 235 // 256)
        self.curve = info["color"].get("color_transfer")
        self.tables, self.grids = {}, {}
        # A trace of grain, less than one step of brightness, so that wide soft areas don't show bands
        self.grain = np.random.default_rng(3).random((h, w), np.float32) if any(v["way"] == "blur" for v in veils) else None

    def __call__(self, fr, i):
        on = [(v, m) for v in self.veils if (m := strength(v, i))]
        calm = max((m for v, m in on if v["way"] == "calm"), default=0)
        fr = self._calm(fr, calm) if calm else fr
        for v, m in on:
            if v["way"] == "blur":
                fr = self._blur(fr, m, area(v, i))
        return fr

    def _ways(self, n, k, s):
        """How much of each cell of k pixels goes into each of n pixels, for a blur of radius s."""
        if (n, k, s) not in self.grids:
            if len(self.grids) > 60:   # a 4K film's would fill the memory
                self.grids.clear()
            at, mid = np.arange(n, dtype=np.float32)[:, None], np.array([(c + min(c + k, n) - 1) / 2 for c in range(0, n, k)], np.float32)
            g = np.exp(-0.5 * ((at - mid) / s) ** 2) * np.diff([*range(0, n, k), n])
            self.grids[n, k, s] = (g / g.sum(1, keepdims=True)).astype(np.float32)
        return self.grids[n, k, s]

    def _cells(self, n, k):
        """Averages n pixels in cells of k."""
        if (n, k) not in self.grids:
            at = np.arange(n) // k
            self.grids[n, k] = (at[:, None] == np.arange(at[-1] + 1)).astype(np.float32) / np.bincount(at).astype(np.float32)
        return self.grids[n, k]

    def _soften(self, x, s, rows=slice(None), cols=slice(None)):
        """A plane, or a part of it, behind a blur of radius s pixels: first averaged to small cells, then spread out smoothly."""
        (h, w), k = x.shape, max(1, int(s / 2.5))
        if k > 4:
            small = self._cells(h, k).T @ (x.astype(np.float32) @ self._cells(w, k))
        else:
            p = np.pad(x, ((0, -h % k), (0, -w % k)), "edge") if h % k or w % k else x
            small = sum(p[i::k, j::k].astype(np.float32) for i in range(k) for j in range(k)) / (k * k)
        return self._ways(h, k, s)[rows] @ small @ self._ways(w, k, s)[cols].T

    def _planes(self, x):
        h, w, y = self.h, self.w, self.y
        return [(x[:y].reshape(h, w), 1), *((x[y + c * (y // 4):y + (c + 1) * (y // 4)].reshape(h // 2, w // 2), 2) for c in (0, 1))]

    def _edge(self, n, a, b, soft):
        """Which pixels of a row or column a covered part touches, and how much: 1 inside, falling off outside."""
        at = np.arange(n) + 0.5
        g = np.clip(1 - np.maximum(a * n - at, at - b * n) / soft, 0, 1)
        on = np.flatnonzero(g)
        s = slice(on[0], on[-1] + 1) if len(on) else slice(0, 0)
        return s, (g[s] * g[s] * (3 - 2 * g[s])).astype(np.float32)

    def _blur(self, fr, m, box=None):
        """m = 1 is the full blur. On the way there it grows, and its very first steps are mixed in. `box`: only this part."""
        x, out = np.frombuffer(fr, self.kind), []
        m = round(m * 32) / 32
        full = self.h * BLUR * 0.1 ** (1 - m)
        for p, part in self._planes(x):
            (h, w), rows, cols = p.shape, slice(None), slice(None)
            if box:
                (rows, gy), (cols, gx) = (self._edge(n, a, b, EDGE * h) for n, a, b in ((h, box[1], box[3]), (w, box[0], box[2])))
            old = p[rows, cols]
            q = self._soften(p, full / part, rows, cols)
            if m < 0.3 or box:
                q = old + (q - old) * (min(1, m / 0.3) * (gy[:, None] * gx if box else 1))
            q = (q + self.grain[:q.shape[0], :q.shape[1]]).astype(self.kind)
            if box:
                new = p.copy()
                new[rows, cols] = q
                q = new
            out.append(q.ravel())
        return np.concatenate(out).tobytes()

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
        return np.concatenate([y.take(x[:self.y], mode="clip"), c.take(x[self.y:], mode="clip")]).tobytes()
