"""Flashing that may trigger a seizure in someone with photosensitive epilepsy: finding it, and evening it out.

What counts follows published guidance:
- Recommendation ITU-R BT.1702-3 (11/2023), Annex 1, guideline 1, and Annex 2: a flash is a pair of opposing changes of
  20 cd/m2 or more with the darker picture below 160 cd/m2 (above that, a contrast of 1/17), on a screen whose white is
  200 cd/m2. More than three within a second, over more than a quarter of the screen, are potentially harmful, and so is,
  at any brightness, changing to or from a saturated red. Flashing for more than five seconds may be a risk even below that.
- WCAG 2.2, "general flash and red flash thresholds": the same change (a tenth of full brightness, the darker below 0.80).
  A saturated red has R/(R+G+B) of 0.8 or more and differs by more than 0.2 in the CIE 1976 diagram.
WCAG's smaller area, a quarter of any 10 degrees of view, is NOT used: on a film, ordinary movement passes it all the time
(34 places in the ten minutes of Big Buck Bunny). Striped patterns, the other known trigger, are not looked for either.
This is a help and no medical test: it can miss things.
"""
import numpy as np

from . import media

ROWS, COLS = 27, 48
AREA = 0.25
# Strengths: a quarter of the picture flashes itself; slower, but for long; the picture as a whole flashes, but that may be fast movement
OVER, LONG, MOVING = 3, 2, 1
SAY = {OVER: "Flashes {} times a second", LONG: "Slower flashes, about {} a second, but for more than five seconds", MOVING: "Light and dark change quickly, which may be fast movement"}


def light(transfer=""):
    """Brightness on the screen (cd/m2) for every 8-bit value."""
    v = np.arange(256) / 255
    if transfer == "smpte2084":
        m1, m2, c1, c2, c3 = 2610 / 16384, 2523 / 32, 3424 / 4096, 2413 / 128, 2392 / 128
        p = v ** (1 / m2)
        return (10000 * (np.maximum(p - c1, 0) / (c2 - c3 * p)) ** (1 / m1)).astype(np.float32)
    if transfer == "arib-std-b67":
        a, b, c = 0.17883277, 0.28466892, 0.55991073
        return (1000 * (np.where(v <= 0.5, v * v / 3, (np.exp((v - c) / a) + b) / 12)) ** 1.2).astype(np.float32)
    return (200 * v ** 2.4).astype(np.float32)


class Meter:
    """Measures small RGB pictures [n, rows, cols, 3] as they come, every picture of the film."""
    def __init__(self, f, transfer="", strict=1):
        self.f, self.lut, self.strict = f, light(transfer), strict
        self.weights = np.array([0.2627, 0.6780, 0.0593] if transfer in ("smpte2084", "arib-std-b67") else [0.2126, 0.7152, 0.0722], np.float32)
        self.near = max(1, round(f * 0.1))   # a change reaches every part of the picture within this many frames
        self.n, self.turns, self.last = 0, [[], []], None

    def _cells(self, x):
        rgb = self.lut[x]
        lum = rgb @ self.weights
        r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
        total = r + g + b
        red = (r >= 0.8 * total) & (r - g - b > 12.5)   # 12.5 cd/m2: a red too dark to see is none
        X, Y, Z = 0.4124 * r + 0.3576 * g + 0.1805 * b, 0.2126 * r + 0.7152 * g + 0.0722 * b, 0.0193 * r + 0.1192 * g + 0.9505 * b
        d = X + 15 * Y + 3 * Z
        dark = d < 1
        d = np.where(dark, 1, d)
        return lum, red, np.where(dark, 0.1978, 4 * X / d), np.where(dark, 0.4683, 9 * Y / d)

    def more(self, x):
        if not len(x):
            return
        lum, red, u, v = self._cells(x)
        if self.last is None:
            self.shape = x.shape[1:3]
            self.top, self.low = lum[0].copy(), lum[0].copy()     # brightest and darkest since the last change
            self.up = np.zeros(self.shape, np.int8)
            self.last = [red[0].copy(), u[0].copy(), v[0].copy()]
            self.own = np.full((2, 7, *self.shape), -1e9, np.float32)   # when each spot last changed, light and red, seven times back
            self.way, self.when, self.past = [0, 0], [-1, -1], [[], []]   # of the picture as a whole
        for k in range(len(x)):
            t, y = self.n, lum[k]
            self.n += 1
            np.maximum(self.top, y, out=self.top)
            np.minimum(self.low, y, out=self.low)
            need = lambda dark: np.where(dark < 160, 20, dark / 8) / self.strict   # 1/17 contrast: an eighth of the darker one
            rise = (self.up <= 0) & (y - self.low >= need(self.low))
            fall = (self.up >= 0) & (self.top - y >= need(y)) & ~rise
            if rise.any() or fall.any():
                moved = rise | fall
                self.top[moved] = self.low[moved] = y[moved]
                self.up[rise], self.up[fall] = 1, -1
                self._count(0, t, rise, fall, moved)
            was, wu, wv = self.last
            if was.any() or red[k].any():
                change = (red[k] != was) & ((u[k] - wu) ** 2 + (v[k] - wv) ** 2 > 0.04)
                take = change | (red[k] == was)       # the colour the next change is measured from
                self.last = [np.where(change, red[k], was), np.where(take, u[k], wu), np.where(take, v[k], wv)]
                if change.any():
                    self._count(1, t, change & red[k], change & was, change)
            else:
                self.last = [red[k], u[k], v[k]]

    def _count(self, sort, t, one, other, moved):
        """Notes a change of the whole picture once enough of it has changed the same way in a moment."""
        own = self.own[sort]
        own[:, moved] = np.concatenate([own[1:, moved], np.full((1, int(moved.sum())), t, np.float32)])
        past = self.past[sort] = [p for p in self.past[sort] if p[0] > t - self.near] + [(t, one.mean(), other.mean())]
        new = [p for p in past if p[0] > self.when[sort]]
        way = self.way[sort]
        go = 1 if way <= 0 and sum(p[1] for p in new) >= AREA / self.strict else -1 if way >= 0 and sum(p[2] for p in new) >= AREA / self.strict else 0
        if go:
            self.way[sort], self.when[sort] = go, t
            self.turns[sort].append([t, 0, 0])
        if self.turns[sort] and t - self.turns[sort][-1][0] <= self.near:   # how much of the picture has itself changed seven (four) times in a second
            last = self.turns[sort][-1]
            last[1], last[2] = max(last[1], (own[0] > t - self.f).mean()), max(last[2], (own[3] > t - self.f).mean())

    def found(self):
        """[[first frame, after-last, strength, flashes a second, red?]]"""
        f, spans = self.f, []
        for s, turns in enumerate(self.turns):
            ts = [t for t, _, _ in turns]
            for i in range(len(ts) - 6):
                if ts[i + 6] - ts[i] < f:   # seven changes: the fourth flash has begun before the second is over
                    fast = sum(1 for t in ts[i:i + 200] if t < ts[i] + f) / 2
                    spans.append([ts[i], ts[i + 6] + 1, OVER if max(x[1] for x in turns[i:i + 7]) >= AREA else MOVING, fast, bool(s)])
            i = 0
            for j in range(1, len(ts) + 1):
                if j == len(ts) or ts[j] - ts[j - 1] > f / 3 or turns[j][2] < AREA and j - i > 3:
                    if ts[j - 1] - ts[i] > 5 * f:
                        spans.append([ts[i], ts[j - 1] + 1, LONG, round((j - 1 - i) / 2 / ((ts[j - 1] - ts[i]) / f), 1), bool(s)])
                    i = j
        out = []
        for strength in (OVER, LONG, MOVING):
            mine = []
            for a, b, _, fast, red in sorted(x for x in spans if x[2] == strength):
                if mine and a <= mine[-1][1] + f:
                    m = mine[-1]
                    mine[-1] = [m[0], max(m[1], b), strength, max(m[3], fast), m[4] or red]
                else:
                    mine.append([a, b, strength, fast, red])
            for m in mine:   # a weaker stretch right beside a stronger one is part of it
                near = next((o for o in out if o[0] < m[1] + f and o[1] > m[0] - f), None)
                if near:
                    near[0], near[1] = min(near[0], m[0]), max(near[1], m[1])
                else:
                    out.append(m)
        return sorted([int(max(0, a - 1)), int(b), s, round(float(x), 1), r] for a, b, s, x, r in out)


def measure(x, f, transfer="", strict=1):
    m = Meter(f, transfer, strict)
    m.more(x)
    return m.found()


def transfer(info):
    return info["color"].get("color_transfer") or ""


# --- evening it out ---

def _small(info, first, last):
    """Frames first..last of the film as [n, 27, 48, 3] brightness and colour, in the numbers the finished film is made of."""
    from . import render
    deep = render.deep(info)
    p = render.frames(info, COLS, ROWS, "yuv444p10le" if deep else "yuv444p", first, last, "area")[0]
    try:
        x = np.frombuffer(p.stdout.read(), "<u2" if deep else np.uint8).astype(np.float32)
    finally:
        p.stdout.close()
        p.wait()
    return x[:len(x) // (ROWS * COLS * 3) * (ROWS * COLS * 3)].reshape(-1, 3, ROWS, COLS).transpose(0, 2, 3, 1)


def _rgb(x, info):
    """8-bit RGB for the meter."""
    from . import render
    y, u, v = np.moveaxis(x / 4 if render.deep(info) else x, -1, 0)
    if info["color"].get("color_range") == "pc":
        k = 1
    else:
        y, k = (y - 16) * 255 / 219, 255 / 224
    space = info["color"].get("color_space") or ""
    r, b = (0.2627, 0.0593) if "2020" in space else (0.299, 0.114) if space in ("smpte170m", "bt470bg") else (0.2126, 0.0722)
    R, B = y + 2 * (1 - r) * k * (v - 128), y + 2 * (1 - b) * k * (u - 128)
    return np.stack([R, (y - r * R - b * B) / (1 - r - b), B], -1).clip(0, 255).round().astype(np.uint8)


def _over(x, n):
    """The mean over n pictures (odd) around each."""
    k = n // 2
    s = np.cumsum(np.concatenate([x[:1] * 0, np.repeat(x[:1], k, 0), x, np.repeat(x[-1:], k, 0)], dtype=np.float64), 0)
    return ((s[n:] - s[:-n]) / n).astype(np.float32)


def _wide(x, n):
    """The same across the picture, over n by n spots."""
    for axis in (1, 2) if n > 1 else ():
        x = np.moveaxis(_over(np.moveaxis(x, axis, 0), n), 0, axis)
    return x


def even(x, info, f, a, b):
    """What to add to each of the small pictures so that a..b no longer flashes: the smallest change that is enough, with a
    fifth to spare. Brightness and colour of each area follow their own average over a moment; the detail stays sharp."""
    n = len(x)
    t = np.arange(n)
    hold = np.clip(1 - np.maximum(a - t, t - b + 1) / (0.4 * f), 0, 1)[:, None, None, None].astype(np.float32)
    best = None
    for secs in (0.17, 0.25, 0.35, 0.5, 0.75, 1.1, 1.6, 2.5):
        k = max(3, round(secs * f / 2) * 2 + 1)
        away = _over(_over(x, k), max(3, k // 2 | 1)) - x
        for spread in (9, 3, 1):
            soft = _wide(away, spread)
            for part in (0.6, 0.8, 1):
                d = soft * hold * part
                cost = float(np.abs(d[..., 0]).mean()) * (1 + secs / 2)   # a long average leaves a haze of the shot before
                if (best is None or cost < best[0]) and not measure(_rgb(x + d, info), f, transfer(info), 1.25):
                    best = cost, d
        if best:
            return best[1]
    mean = x[max(0, a):b].mean(0, keepdims=True)   # nothing was enough: one even picture with what detail there is, darker
    return (_wide(mean, 9) * np.array([0.6, 1, 1], np.float32) - x) * hold


class Calm:
    """Evens out the marked stretches [[a, b]] while the film goes by: calm(frame number, picture) gives the picture back."""
    def __init__(self, info, spans, w, h, pix, n):
        self.info, self.f, self.n = info, float(media.fps(info)), n
        self.w, self.h, self.pix, self.kind = w, h, pix, np.dtype("<u2") if "10" in pix else np.uint8
        self.side, self.spans, self.now = round(0.5 * self.f), [], None
        for a, b in sorted(spans):
            if self.spans and a - self.spans[-1][1] <= 2 * self.side:
                self.spans[-1][1] = max(b, self.spans[-1][1])
            else:
                self.spans.append([a, b])

    def __call__(self, i, fr):
        while self.spans and i >= self.spans[0][1] + self.side:
            self.spans.pop(0)
            self.now = None
        if not self.spans or i < self.spans[0][0] - self.side:
            return fr
        a, b = self.spans[0]
        if self.now is None:
            # Measured with a second more on each side, where flashes may go on
            lo, hi = max(0, a - self.side - round(self.f)), min(self.n, b + self.side + round(self.f))
            x = _small(self.info, lo, hi)
            self.now = lo, even(x, self.info, self.f, a - lo, b - lo) if len(x) else x
        lo, d = self.now
        if not 0 <= i - lo < len(d):
            return fr
        from PIL import Image
        x, y, top = np.frombuffer(fr, self.kind).astype(np.float32), self.w * self.h, 1023 if "10" in self.pix else 255
        at = 0
        for c, (w, h) in enumerate(((self.w, self.h), (self.w // 2, self.h // 2), (self.w // 2, self.h // 2))):
            x[at:at + w * h] += np.asarray(Image.fromarray(d[i - lo, :, :, c]).resize((w, h), Image.BICUBIC)).ravel()
            at += w * h
        return (x + 0.5).clip(0, top).astype(self.kind).tobytes()


def again(path, spots, f):
    """Measures a finished film at these seconds [[a, b]] and says for each whether it still flashes over the limit."""
    info, out = media.probe(path), []
    for a, b in spots:
        lo = max(0, int((a - 1.5) * f))
        x = _small(info, lo, int((b + 1.5) * f) + 1)
        out.append(any(s == OVER and p < (b + 0.5) * f - lo and q > (a - 0.5) * f - lo for p, q, s, _, _ in measure(_rgb(x, info), f, transfer(info))) if len(x) else True)
    return out
