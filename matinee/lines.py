"""Keeps a line the story needs when its scene goes: the line is heard, and a picture from elsewhere in the same film is seen.

The place where the line is spoken stays in the film's time, so its sound, its subtitle and everything after it stay in
step by themselves; only its own pictures are never shown. Nothing is made up. Matinee offers pictures without a face in
them, from places where nobody speaks, and the person decides after looking at the preview.
"""
import numpy as np

from . import media, models, render, story

LONGEST = 15.0     # seconds of a line
NEAR = 180         # seconds around the cut in which pictures are looked for
SLOWEST = 0.55     # a picture that is too short for the line may run this slowly, but no slower
PLAIN = 0.012      # how much more a picture must look like a place than like people
PLACES = ["a wide landscape", "a building seen from outside", "an empty room", "the back of a person's head", "a tiny figure far away in a landscape", "the sky", "an object on a table", "a close-up of hands"]
PEOPLE = ["a close-up of a person's face", "a person talking", "two people talking", "people's faces", "a person looking at the camera", "a group of people standing", "an animal's face", "a cartoon character's face",
          "a person's mouth", "text on a plain background", "movie credits", "a black screen"]


# --- in the plan ---

def room(seams, a, b):
    """The frames a line needs: a little air on both sides, but nothing of what is said before or after."""
    w = seams.words
    before, after = w[w[:, 1] <= a + 0.03][:, 1] if len(w) else [], w[w[:, 0] >= b - 0.03][:, 0] if len(w) else []
    lo, hi = max(a - 0.15, (max(before) + a) / 2 if len(before) else 0, 0), min(b + 0.2, (min(after) + b) / 2 if len(after) else 1e9)
    return max(0, int(np.floor(min(lo, a) * seams.f))), min(seams.n, int(np.ceil(max(hi, b) * seams.f)))


def clean(x, found, goes, mine):
    """Is nothing in this line that the person doesn't want to hear?"""
    return not any(w["kind"] == "word" and goes(w) and w["start"] < x["b"] + 0.1 and w["end"] > x["a"] - 0.1 for w in found) \
        and not any(m["way"] == "mute" and m["a"] < x["b"] and m["b"] > x["a"] for m in mine)


def hidden(plan):
    """Everything in the film that isn't shown just as it is, apart from the cuts."""
    return plan["veils"] + [{**x, "rise": 0, "fall": 0} for x in plan.get("evened", [])]


def free(cuts, veils, a, b):
    """Are all these pictures in the film anyway, just as they are?"""
    return 0 <= a < b and not any(c["a"] < b and c["b"] > a for c in cuts) and not any(v["a"] - v["rise"] < b and v["b"] + v["fall"] > a for v in veils)


def keep(seams, cuts, veils, settings, found, goes, name):
    """Splits cuts around the lines to keep. Returns (cuts, covers); a line that can't be kept any more is left out, and with it its picture."""
    covers, f = [], seams.f
    for x in sorted(settings.get("lines", []), key=lambda x: x["a"]):
        a, b = room(seams, x["a"], x["b"])
        k = next((k for k, c in enumerate(cuts) if c["a"] < a and b < c["b"]), None)
        if k is None or not clean(x, found, goes, settings.get("mine", [])):
            continue
        c, end, long = cuts[k], cuts[k]["b"], b - a
        if x["from"] < 0:    # the next scene begins while the line is still heard, and goes on from there
            p, m = end, long
            if end + long + int(f) > seams.n or seams.talking(end / f, (end + long) / f + 0.1) > 0.05 or not free(cuts, veils, p, p + m + int(f)):
                continue
            end += long
        else:
            p, m = x["from"], min(x["n"], long)
            if p + m > seams.n or m < SLOWEST * long - 1 or not free(cuts, veils, p, p + m):
                continue
        plain = {"shift": 0.0, "clean": True, "blend": 0, "ring": 0.0, "line": x["id"]}
        gap = lambda t, side: 0.16 if seams.talking(*((t - 0.1, t) if side < 0 else (t, t + 0.1))) < 0.01 else 0.04
        one = {**c, **plain, "b": a, "dim_in": 0, "fade": gap(a / f, -1)}
        two = {**c, **plain, "a": b, "b": end, "dim_out": 0, "fade": gap(b / f, 1)}
        if x["from"] < 0:
            two["dim_in"] = 0
        for y in (one, two):
            y["id"] = name("cut", y["a"], y["b"])
            y["grade"] = min(y["grade"], 70)   # no measure tells how well a picture goes with a line: the person should look
        cuts = cuts[:k] + [one, two] + cuts[k + 1:]
        covers.append({"a": a, "b": b, "from": int(p), "n": int(m), "id": x["id"], "text": x["text"]})
    return cuts, covers


def source(c, i):
    """Which picture is seen at frame i of the line, as a place between two of them."""
    return c["from"] + (i - c["a"]) * (c["n"] - 1) / max(1, c["b"] - c["a"] - 1)


class Stand:
    """Hands out the pictures that are shown while the line is heard."""
    def __init__(self, info, cover, w, h, pix, shift=0):
        """`shift`: the cover counts from this frame of the film; its pictures always count from the film's first."""
        self.c, self.kind = cover, np.dtype("<u2") if "10" in pix else np.uint8
        self.at, self.pics = cover["from"] - 1, [None, None]
        first = int(source(cover, max(0, cover["a"])))     # a preview may begin in the middle of it
        self.at = first - 1
        self.p, self.size = render.frames(info, w, h, pix, first, cover["from"] + cover["n"])

    def _more(self):
        got, have = bytearray(self.size), 0
        view = memoryview(got)
        while have < self.size:
            k = self.p.stdout.readinto(view[have:])
            if not k:
                if self.pics[1] is None:    # never the picture that was to go, whatever happens
                    raise RuntimeError(render.UNREADABLE)
                got = self.pics[1]
                break
            have += k
        self.pics, self.at = [self.pics[1], got], self.at + 1

    def __call__(self, i):
        x = source(self.c, i)
        lo, part = int(x + 1e-6), x - int(x + 1e-6)
        want = lo + (part > 0.02)
        while self.at < want:
            self._more()
        a, b = self.pics
        if want == lo or a is None:
            return b
        y = np.frombuffer(a, self.kind).astype(np.float32) * (1 - part) + np.frombuffer(b, self.kind) * np.float32(part)
        return (y + 0.5).astype(self.kind).tobytes()

    def close(self):
        self.p.kill()
        self.p.stdout.close()
        self.p.wait()


# --- what can be offered ---

def _faces(folder):
    """For every still: how much more it looks like a place than like people."""
    unit = lambda m: m / np.linalg.norm(m, axis=1, keepdims=True)
    say = lambda l: unit(np.array([models.read([t, f"a photo of {t}", f"a movie scene showing {t}"]).mean(0) for t in l]))
    with np.load(folder / "scores.npz") as z:
        v = z["vecs"].astype(np.float32)
    return (v @ say(PLACES).T).max(1) - (v @ say(PEOPLE).T).max(1)


def said(data, a, b):
    """The lines spoken in [a, b] seconds: [(start, end, text)], with the times of the words heard."""
    out = []
    for x, y, text in story.lines(data):
        heard = [w for w in data["words"] if x - 0.15 < (w[0] + w[1]) / 2 < y + 0.15]
        x, y = (heard[0][0], heard[-1][1]) if heard else (x, y)
        if x >= a + 0.1 and y <= b - 0.1 and y - x > 0.3:
            out.append((round(x, 2), round(y, 2), text))
    return out


def offer(folder, info, data, plan, seams, found, settings, goes, at):
    """For the cut that holds frame `at` (in a plan without kept lines): what is said in it, and why a line can't be kept."""
    f = seams.f
    c = next((c for c in plan["cuts"] if c["a"] <= at < c["b"]), None)
    if not c:
        raise RuntimeError("This cut changed meanwhile. Close this box and try again.")
    fine, out = story.removed(settings), []
    for a, b, text in said(data, c["a"] / f, c["b"] / f):
        x, (p, q) = {"a": a, "b": b}, room(seams, a, b)
        if p <= c["a"] or q >= c["b"]:
            continue
        why = "A word in it is removed" if not fine(text) or not clean(x, found, goes, settings.get("mine", [])) else "It is too long" if b - a > LONGEST \
            else "A loud bang is heard with it" if any(p < b and q > a for p, q, _ in data["bangs"]) else ""
        out.append({**x, "text": text if fine(text) else "", "why": why})
    return {"a": c["a"], "b": c["b"], "said": out}


def pictures(folder, info, data, plan, seams, line, own=None):
    """Pictures to go with a line, the best first: {"from", "start", "n", "still", "what"}; "from" -1 is the scene after the cut.
    `own`: a moment (frame) the person chose, tried first."""
    f, n = seams.f, seams.n
    a, b = room(seams, line["a"], line["b"])
    long = b - a
    c = next((c for c in plan["cuts"] if c["a"] < a and b < c["b"]), None)
    if not c:
        raise RuntimeError("This line isn't in a cut any more.")
    faces, out = _faces(folder), []

    def plainly(p, m):
        """The worst still of these pictures decides."""
        s = faces[max(0, int(p / data["every"])):int(np.ceil((p + m) / data["every"])) + 1]
        return float(s.min()) if len(s) else -1.0

    def quiet(p, m):
        return seams.talking(p / f - 0.2, (p + m) / f + 0.2) < 0.05

    def best(lo, hi, must=None):
        """The best piece of one shot, as long as the line if the shot is."""
        m = min(long, hi - lo)
        if m < SLOWEST * long:
            return None
        spots = [max(lo, min(hi - m, must - m // 2))] if must is not None else sorted({lo, (lo + hi - m) // 2, hi - m})
        ok = [(plainly(p, m), p) for p in spots if free(plan["cuts"], hidden(plan), p, p + m) and quiet(p, m)]
        return (*max(ok), m) if ok else None
    if c["b"] + long + int(f) <= n and free(plan["cuts"], hidden(plan), c["b"], c["b"] + long + int(f)) and quiet(c["b"] + int(0.3 * f), long) and plainly(c["b"], long) >= PLAIN:
        out.append((9.0, {"from": -1, "start": c["b"], "n": long, "still": c["b"] + long // 3, "what": "The next scene begins while the line is heard"}))
    edge = int(0.15 * f)
    for lo, hi in data["shots"]:
        lo, hi = lo + edge, hi - edge    # clear of dissolves and of a cut that was found a little late
        if own is not None and lo - edge <= own < hi + edge:
            got = best(lo, hi, own)
            if not got:
                raise RuntimeError("That shot can't be used: it is too short, somebody speaks in it, or a part of it is cut, blurred or made calmer.")
            return [{"from": int(got[1]), "start": int(got[1]), "n": int(got[2]), "still": int(got[1] + got[2] // 2), "what": "" if got[0] >= PLAIN else "People may be seen here"}]
        if hi < c["a"] - NEAR * f or lo > c["b"] + NEAR * f:
            continue
        got = best(lo, hi)
        if got and got[0] >= PLAIN:
            s, p, m = got
            moves = float(np.abs(np.diff(seams.keep[p:p + m:6].astype(np.float32), axis=0)).mean()) if m > 12 else 0
            far = min(abs(p - c["a"]), abs(p - c["b"])) / (NEAR * f)
            out.append((s * 40 - far - moves / 30 - 2 * (1 - m / long), {"from": int(p), "start": int(p), "n": int(m), "still": int(p + m // 2), "what": "" if m >= long else "Runs a little slower"}))
    return [x for _, x in sorted(out, key=lambda x: -x[0])[:8]]
