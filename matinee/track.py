"""Follows what a person drew a box around, through one shot, so that only that part has to be blurred.

It is made to give up early. Many small patches inside the box are followed from picture to picture, forwards and back
again; a patch that doesn't come back to where it started is not trusted. The covered part always holds every patch that
is still trusted, with a wide margin. When too few are left, when they scatter, or when the picture changes as a whole,
it says so, and from a little before that moment to the end of the shot all of the picture is blurred.
"""
import hashlib
import io
import json

import numpy as np

from . import media, render

VERSION = 1
HIGH = 216        # lines of the small grey pictures it works on
GRID = 15         # patches along each side of the box
REACH = 4         # half a patch, in pixels
MARGIN = 0.3      # added on each side, as a share of the box
LOST = 0.4        # share of the patches that must still be trusted
LIKE = 0.55       # how alike the marked part must stay to the still it was marked on (1: the same)
LONG = 30         # seconds it follows something at most, before and after
FRESH = 0.025     # wider by so much each time lost patches are replaced
BEFORE = 0.75     # seconds taken back once it gives up


# --- small pictures ---

def pyramid(y):
    out = [y.astype(np.float32)]
    for _ in range(3):
        x = out[-1]
        x = x[:x.shape[0] // 2 * 2, :x.shape[1] // 2 * 2]
        out.append((x[::2, ::2] + x[1::2, ::2] + x[::2, 1::2] + x[1::2, 1::2]) / 4)
    return out


OFF = np.stack(np.meshgrid(np.arange(-REACH, REACH + 1), np.arange(-REACH, REACH + 1)), -1).reshape(-1, 2).astype(np.float32)


def take(img, pts):
    """The patches around these points (x, y), between the pixels: [points, pixels of a patch]."""
    h, w = img.shape
    x = np.clip(pts[:, None, 0] + OFF[:, 0], 0, w - 1.001)
    y = np.clip(pts[:, None, 1] + OFF[:, 1], 0, h - 1.001)
    i, j = y.astype(np.int32), x.astype(np.int32)
    v, u = y - i, x - j
    at, flat = i * w + j, img.ravel()
    return (flat[at] * (1 - u) + flat[at + 1] * u) * (1 - v) + (flat[at + w] * (1 - u) + flat[at + w + 1] * u) * v


def flow(A, B, pts, guess=None):
    """Where the patches of picture A at `pts` are in picture B (Lucas and Kanade's method, coarse to fine)."""
    go = (np.zeros_like(pts) if guess is None else guess - pts) / 2 ** (len(A) - 1)
    for k in range(len(A) - 1, -1, -1):
        a, b, p = A[k], B[k], pts / 2 ** k
        t = take(a, p)
        gx, gy = (take(a, p + (1, 0)) - take(a, p - (1, 0))) / 2, (take(a, p + (0, 1)) - take(a, p - (0, 1))) / 2
        xx, xy, yy = (gx * gx).sum(1) + 20, (gx * gy).sum(1), (gy * gy).sum(1) + 20
        det = xx * yy - xy * xy
        for _ in range(8 if k else 12):
            e = t - take(b, p + go)
            e -= e.mean(1, keepdims=True)
            ex, ey = (e * gx).sum(1), (e * gy).sum(1)
            step = np.stack([(yy * ex - xy * ey) / det, (xx * ey - xy * ex) / det], 1)
            go += np.clip(step, -2, 2)
            if np.abs(step).max() < 0.03:
                break
        if k:
            go *= 2
    return pts + go


def clear(img, pts):
    """Which patches have enough in them to be recognised, in both directions."""
    gx, gy = (take(img, pts + (1, 0)) - take(img, pts - (1, 0))) / 2, (take(img, pts + (0, 1)) - take(img, pts - (0, 1))) / 2
    xx, xy, yy = (gx * gx).mean(1), (gx * gy).mean(1), (gy * gy).mean(1)
    return (xx + yy) / 2 - np.sqrt(((xx - yy) / 2) ** 2 + xy ** 2) > 1.5


def same(p, q):
    """How alike two sets of patches are, whatever their brightness: -1 to 1."""
    p, q = p - p.mean(1, keepdims=True), q - q.mean(1, keepdims=True)
    return (p * q).sum(1) / np.sqrt((p * p).sum(1) * (q * q).sum(1) + 1e-3)


# --- following ---

def follow(pics, box):
    """The part to cover in each of `pics` (small grey pictures, the first is the one the box was drawn on), as
    [x0, y0, x1, y1] in pixels, or None from where it isn't sure any more."""
    h, w = pics[0].shape
    x0, y0, x1, y1 = box
    bw, bh = x1 - x0, y1 - y0
    edge = [x0 < 0.03 * w, y0 < 0.03 * h, x1 > 0.97 * w, y1 > 0.97 * h]   # it may go on outside the picture, and come in later
    wide = lambda r, more: [0 if edge[0] else r[0] - more * bw - 3, 0 if edge[1] else r[1] - more * bh - 3, w if edge[2] else r[2] + more * bw + 3, h if edge[3] else r[3] + more * bh + 3]
    out = [wide(box, MARGIN)]
    if min(bw, bh) < 14:
        return out + [None] * (len(pics) - 1)
    gx, gy = np.meshgrid(np.linspace(-0.92, 0.92, GRID), np.linspace(-0.92, 0.92, GRID))
    round_ = np.stack([gx.ravel(), gy.ravel()], 1)[(gx ** 2 + gy ** 2).ravel() < 0.9]     # the corners of a box are mostly background
    grid = (round_ * (bw / 2, bh / 2) + ((x0 + x1) / 2, (y0 + y1) / 2)).astype(np.float32)
    at = grid[(grid[:, 0] >= 0) & (grid[:, 0] < w) & (grid[:, 1] >= 0) & (grid[:, 1] < h)]
    A, fresh = pyramid(pics[0]), 0
    gx, gy = np.meshgrid(np.linspace(-0.8, 0.8, 18), np.linspace(-0.8, 0.8, 18))
    inner = np.stack([gx.ravel(), gy.ravel()], 1)[(gx ** 2 + gy ** 2).ravel() < 0.7] * (bw / 2, bh / 2) + ((x0 + x1) / 2, (y0 + y1) / 2)
    small = lambda pyr, p: take(pyr[1], (p / 2).astype(np.float32)).mean(1)[None]
    face = small(A, inner)
    good = clear(A[0], at)
    middle = lambda p: np.hypot(*((p - ((x0 + x1) / 2, (y0 + y1) / 2)) / (bw / 2, bh / 2)).T) < 0.55
    # If what can be recognised lies mostly around the middle of the box, it may be the background and not the thing itself
    if good.sum() < 0.35 * len(at) or good[middle(at)].sum() < 0.5 * middle(at).sum():
        return out + [None] * (len(pics) - 1)
    at = at[good]
    home, count, core = at.copy(), len(at), middle(at).sum()
    for y in pics[1:]:
        B = pyramid(y)
        if np.abs(B[2] - A[2]).mean() > 28 or same(A[3].ravel()[None], B[3].ravel()[None])[0] < 0.6:   # the picture as a whole is another one
            break
        new = flow(A, B, at)
        back = flow(B, A, new)
        ok = (np.hypot(*(back - at).T) < 0.8) & (same(take(A[0], at), take(B[0], new)) > 0.75)
        ok &= (new[:, 0] > -REACH) & (new[:, 0] < w + REACH) & (new[:, 1] > -REACH) & (new[:, 1] < h + REACH)
        if ok.sum() < max(12, LOST * count) or middle(home[ok]).sum() < LOST * core:
            break
        step = np.median((new - at)[ok], 0)
        jump = np.hypot(*((new - at)[ok] - step).T)
        ok[np.flatnonzero(ok)[jump > 4 + 2.5 * np.median(jump)]] = False
        at, home = new[ok], home[ok]
        # How the whole box moved and grew: from the patches' places then and now
        m0, m1 = np.median(home, 0), np.median(at, 0)
        d0, d1 = np.abs(home - m0).mean(0) + 1e-3, np.abs(at - m1).mean(0) + 1e-3
        grown = np.clip(d1 / d0, 0.3, 4)
        want = (np.array([[x0, y0], [x1, y1]]) - m0) * np.maximum(grown, 0.8) + m1
        off = np.hypot(*((at - m1 - (home - m0) * grown) / (bw, bh)).T)
        if np.quantile(off, 0.8) > 0.22 or grown.max() > 2.8 or not (0 <= m1[0] < w and 0 <= m1[1] < h):
            break
        if same(face, small(B, (inner - m0) * grown + m1))[0] < LIKE:   # what is in the box now isn't what was marked
            break
        # Everything that is still followed stays covered, and the more patches are gone, the wider the margin
        r = [min(want[0, 0], at[:, 0].min()), min(want[0, 1], at[:, 1].min()), max(want[1, 0], at[:, 0].max()), max(want[1, 1], at[:, 1].max())]
        r = wide(r, MARGIN * float(np.sqrt(max(1, grown.max()))) + 0.25 * max(0, 1 - len(at) / count) + FRESH * fresh + 0.7 * float(np.quantile(off, 0.8)) + 1.5 * float(np.hypot(*step)) / min(bw, bh))
        if (min(r[2], w) - max(r[0], 0)) * (min(r[3], h) - max(r[1], 0)) > 0.6 * w * h:
            break
        out.append(r)
        A = B
        if len(at) < 0.75 * count and np.quantile(off, 0.8) < 0.1 and fresh < 8:
            # Patches that turned away or went behind something are replaced by new ones at the same place of the box
            p = ((grid - m0) * grown + m1).astype(np.float32)
            p = p[(p[:, 0] >= 0) & (p[:, 0] < w) & (p[:, 1] >= 0) & (p[:, 1] < h)]
            p = p[np.hypot(*(p[:, None] - at[None]).transpose(2, 0, 1)).min(1) > 0.6 * min(bw * grown[0], bh * grown[1]) / GRID]
            p = p[clear(A[0], p)] if len(p) else p
            at, home, fresh = np.concatenate([at, p]), np.concatenate([home, ((p - m1) / grown + m0).astype(np.float32)]), fresh + 1
    return out + [None] * (len(pics) - len(out))


def through(pics, k, box, f):
    """The part to cover for each picture of a shot; the box was drawn on picture k. None: all of the picture."""
    there = follow(pics[k:], box)
    here = follow(pics[k::-1], box)
    out = here[:0:-1] + there
    lost = [i for i, r in enumerate(out) if r is None]
    after, before = [i for i in lost if i > k], [i for i in lost if i < k]
    back = int(BEFORE * f)
    if after:
        for i in range(max(k + 1, after[0] - back), len(out)):
            out[i] = None
    if before:
        for i in range(0, min(k, before[-1] + back + 1)):
            out[i] = None
    # What moves fast is covered where it is, where it was and where it will be
    wide = []
    for i in range(len(out)):
        near = [r for r in out[max(0, i - 2):i + 3] if r]
        wide.append(out[i] and [min(r[0] for r in near), min(r[1] for r in near), max(r[2] for r in near), max(r[3] for r in near)])
    return wide


# --- for one film ---

def name(b):
    return "track-" + hashlib.sha1(json.dumps([VERSION, b["at"], b["box"]]).encode()).hexdigest()[:12] + ".json"


def shot(data, i):
    return next(((a, b) for a, b in data["shots"] if a <= i < b), (0, 0))


def find(folder, info, data, b):
    """Follows a marked box {"at": frame, "box": [x, y, width, height] as shares of the picture} through its shot, once."""
    if (folder / name(b)).exists():
        return
    f, k = float(media.fps(info)), b["at"]
    lo, hi = shot(data, k)
    lo, hi = max(lo, k - int(LONG * f)), min(hi, k + int(LONG * f))
    if hi <= lo:
        raise RuntimeError("That moment isn't in the film.")
    pr = media.probe(folder / "proxy.mp4")
    w = media.even(HIGH * pr["width"] / pr["height"])
    small = {**info, **{x: pr[x] for x in ("path", "vindex", "color", "pix")}, "interlaced": False, "hdr": False}
    p, size = render.frames(small, w, HIGH, "yuv420p", lo, hi)
    pics, pipe = [], io.BufferedReader(p.stdout, size)
    try:
        while len(pics) < hi - lo and len(x := pipe.read(size)) == size:
            pics.append(np.frombuffer(x, np.uint8, w * HIGH).reshape(HIGH, w))
    finally:
        p.kill()
        p.stdout.close()
        p.wait()
    if len(pics) <= k - lo:
        raise RuntimeError(render.UNREADABLE)
    x, y, bw, bh = b["box"]
    way = through(pics, k - lo, (x * w, y * HIGH, (x + bw) * w, (y + bh) * HIGH), f)
    folder.write(name(b), {"from": lo, "boxes": [r and [round(min(1.0, max(0.0, float(v) / (w, HIGH)[j % 2])), 4) for j, v in enumerate(r)] for r in way]})


def areas(folder, data, marks, lo, hi):
    """For each frame of [lo, hi): the part to cover, or None for all of the picture. None where nothing was marked,
    where a box wasn't followed yet, and where it was lost."""
    out = [None] * (hi - lo)
    for b in marks:
        a, z = shot(data, b["at"])
        got = folder.read(name(b)) if a < hi and z > lo else None
        for i, r in enumerate(got["boxes"] if got else [], got["from"] if got else 0):
            if r and max(a, lo) <= i < min(z, hi):
                out[i - lo] = r
    return out
