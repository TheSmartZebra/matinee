"""Turns findings plus the user's limits into cuts that are hard to notice.

Picture: a cut lands on the film's own camera cuts, where the eye already expects a change.
Sound: the join may sit a little before or after the picture cut, in a gap between words, with a fade as long as the
moment allows. That is how film editors hide a join.
"""
import hashlib

import numpy as np

from . import catalog, fears, finds, flash, halves, joins, judge, lines, look, media, veil

REACH = 6.0      # how far (s) a cut may stretch to reach a camera cut
OWN_REACH = 1.0  # the same for a cut the user timed by hand
SCRAP = 1.6      # a leftover shorter than this between two cuts goes too
GRAVE = {"blood", "killing", "fighting", "weapons", "monsters", "torture", "sex", "nudity"}   # where the fast look is sure of these, a second look that saw nothing only makes them mild
MUSIC = 137      # its place in the list of sounds the sound model knows
CLEARED = "The second look saw nothing here"
UNSURE = "Needs a look: this may be something harmless"


def _id(*x):
    return hashlib.sha1("|".join(map(str, x)).encode()).hexdigest()[:10]


def findings(folder, info, data, quick, first=False, afraid=()):
    """Everything found, whatever the limits: scenes from the review (or the fast models), words, flashes, bangs.
    `first`: put together the way version 0.1.0 did, to know what the choices made there were about. `afraid`: the fears that were ticked."""
    f, every = float(media.fps(info)), data["every"]
    review, out, old = folder.read("review.json", {}), [], look.old(data)
    shots = data["shots"]
    starts = np.array([s[0] for s in shots])

    def frames_of(stills, lo, hi):
        """Whole shots that hold the marked stills; inside a very long shot, just the part around them."""
        spans = []
        for s in sorted(set(stills)):
            fr = min(max(s * every, lo), hi - 1)
            a, b = shots[int(np.searchsorted(starts, fr, "right")) - 1]
            if (b - a) / f > 14:
                a, b = max(a, int(fr - 1.2 * f)), min(b, int(fr + 1.2 * f))
            if spans and a <= spans[-1][1] + f:
                spans[-1][1] = max(b, spans[-1][1])
            else:
                spans.append([a, b])
        return spans

    for i, q in enumerate(quick):
        lo, hi = q["frames"]
        r = review.get(str(i))
        if r:
            for x in r["found"]:
                for a, b in frames_of(x["stills"], lo, hi):
                    out.append({"kind": "scene", "what": x["what"], "strength": x["strength"], "a": a, "b": b, "note": x["why"] or r["about"], "by": "review", "sure": 0.9})
        for c, s in q["scores"].items():
            own = c.startswith("custom:")
            where, doubt = q["where"].get(c), []
            if r and (not own or any(x["what"] == c for x in r["found"])):
                where, marked = [] if first else judge.unseen(q, r, c), where or []
                if not first and c in GRAVE and not any(x["what"] == c for x in r["found"]):
                    doubt = [x for x in marked if x not in where]
            level = look.strength(c, s, old)
            for stills, strength, note in (where, level, ""), (doubt, 2 if level == 3 else 0, CLEARED):
                if strength:
                    for a, b in frames_of(stills or [], lo, hi):
                        out.append({"kind": "scene", "what": c, "strength": strength, "a": a, "b": b, "note": note, "by": "quick look", "sure": look.certainty(c, s, c in q.get("unsure", ()), old), "unsure": not note and c in q.get("unsure", ())})
    strobes = data.get("strobes", [])
    for a, b, s, rate, red in strobes:
        out.append({"kind": "scene", "what": "flashing", "strength": s, "a": a, "b": b, "note": flash.SAY[s].format(f"{rate:g}") + (", with strong red" if red else ""), "by": "measured", "sure": 0.9})
    for a, b in data["flashes"]:
        if any(x[0] <= b and x[1] >= a and x[2] >= 2 for x in strobes):
            continue
        out.append({"kind": "scene", "what": "flashing", "strength": 3, "a": a, "b": b, "note": "Rapid light and dark", "by": "measured", "sure": 0.9})
    for a, b, rise in data["bangs"]:
        out.append({"kind": "sound", "what": "loud", "strength": 3 if rise > 32 else 2 if rise > 26 else 1, "a": int(a * f), "b": int(b * f), "note": f"{rise:.0f} dB louder than just before", "by": "measured", "sure": 0.9})
    out += fears.find(folder, info, data, afraid)
    # The same thing in neighbouring stretches is one scene
    out.sort(key=lambda x: (x["what"], x["a"]))
    merged = []
    for x in out:
        m = merged[-1] if merged else None
        if m and m["what"] == x["what"] and m["strength"] == x["strength"] and (first or (m["by"] == x["by"] and (m["note"] == CLEARED) == (x["note"] == CLEARED))) and x["a"] <= m["b"] + f:
            m["b"], m["sure"], m["unsure"] = max(m["b"], x["b"]), max(m["sure"], x["sure"]), m.get("unsure", False) and x.get("unsure", False)
            if x["note"] and x["note"] not in m["note"] and len(m["note"]) < 160:   # each part keeps its own reason
                m["note"] = (m["note"].rstrip(".") + "; " if m["note"] else "") + x["note"]
        else:
            merged.append(dict(x))
    if not first:
        name = lambda x: _id(x["kind"], x["what"], x["a"], x["b"], x.get("text", ""))
        merged = finds.join(merged, folder, data["every"], f, name, CLEARED)
    own = [w for w in data["found_words"] if w["what"] == "custom"]
    for w in data["found_words"]:
        if w["what"] != "custom" and any(o["start"] < w["end"] and o["end"] > w["start"] for o in own):
            continue   # already there as the user's own word
        merged.append({**w, "a": int(w["start"] * f), "b": int(np.ceil(w["end"] * f)), "note": w["line"], "by": w.get("by", "heard")})
    for x in merged:
        if x.pop("unsure", False):
            x["note"] = UNSURE
        x["id"] = _id(x["kind"], x["what"], x["a"], x["b"], x.get("text", ""))
        x["a"], x["b"] = max(0, int(x["a"])), min(data["frames"], int(x["b"]))
        x["name"] = x["what"][7:] if x["what"].startswith("custom:") else "Your words" if x["what"] == "custom" else fears.FEARS[x["what"][5:]][0] if x["what"].startswith("fear:") else (catalog.WORDS[x["what"]][0] if x["kind"] == "word" else catalog.SCENES[x["what"]][1])
    one = {}   # both looks may name the same shots: one line then, with the stronger of the two
    for x in merged:
        if x["b"] > x["a"] and (x["id"] not in one or x.get("strength", 0) > one[x["id"]].get("strength", 0)):
            one[x["id"]] = x
    out = sorted(one.values(), key=lambda x: x["a"])
    return out if first else finds.scenes(out, CLEARED)


MARK = ("id", "kind", "what", "name", "strength", "a", "b", "start", "end", "text", "line", "note", "sure")


def notes(found, picks):
    """What each choice is about, for carry()."""
    return {x["id"]: {k: x[k] for k in MARK if k in x} for x in found if x["id"] in picks}


# What a person can choose for one finding, the strictest first. mute: a scene stays, the voices in it are lifted
# out. soften: flashing light is evened out
WAYS = ("remove", "soften", "blur-off", "blur-low", "blur", "mute", "calm", "keep")
OTHER = WAYS[1:-1]   # neither cut nor left as it is


def carry(found, picks, marks, f):
    """The person's own Keep and Remove, moved to the findings of a new scan or second look.

    `marks` remembers what each choice was about. Returns (findings, picks, marks); something they removed or made calmer
    that is no longer found stays in the list, because their word counts for more than the model's.
    """
    found, picks = finds.apart(found, picks, marks)
    stricter = lambda *w: min((x for x in w if x), key=WAYS.index)
    here, new, extra = {x["id"]: x for x in found}, {}, []
    for id, way in picks.items():
        m = marks.get(id)
        if id in here:
            new[id] = way
        elif not m:
            new.setdefault(id, way)
        else:
            shared = lambda x: min(x["b"], m["b"]) - max(x["a"], m["a"])
            same = [x for x in found if x["kind"] == m["kind"] and x["what"] == m["what"]]
            if m["kind"] == "word":
                flat = lambda x: "".join(c for c in x.get("text", "").lower() if c.isalnum())
                same = sorted((x for x in same if flat(x) == flat(m) and shared(x) > -0.5 * f), key=lambda x: abs(x["a"] - m["a"]))[:1]
            else:   # a kept moment must not keep a much longer scene around it
                same = [x for x in same if shared(x) >= 0.5 * (x["b"] - x["a"] if way != "remove" else min(x["b"] - x["a"], m["b"] - m["a"]))]
            for x in same:
                new[x["id"]] = stricter(way, new.get(x["id"]))
            if not same:
                new[id] = way
                if way != "keep":
                    extra.append({**m, "by": "you"})
    found = sorted(found + extra, key=lambda x: x["a"]) if extra else found
    here = {x["id"]: x for x in found}
    return found, new, {id: {k: here[id][k] for k in MARK if k in here[id]} if id in here else marks[id] for id in new if id in here or id in marks}


def wanted(x, settings):
    """Should this finding go, by the user's limits and their own choices?"""
    pick = settings.get("picks", {}).get(x["id"])
    if pick is not None:
        return pick == "remove"
    if x["kind"] == "word":
        return x["what"] == "custom" or bool(settings["words"].get(x["what"]))
    if x["what"].startswith("custom:"):
        return x["what"][7:] in settings.get("own_scenes", [])
    if x["what"].startswith("fear:"):
        return x["what"][5:] in settings.get("fears", [])
    limit = fears.limit(x["what"], settings)
    return limit > 0 and x["strength"] > 4 - limit


def way(x, settings):
    """What happens to a finding: "cut", "blur" (also "blur-low" and "blur-off": what its sound does), "mute", "calm",
    "soften" or "keep"."""
    pick = settings.get("picks", {}).get(x["id"])
    if x["kind"] == "scene" and pick in OTHER:
        return pick if pick != "soften" or x["what"] == "flashing" else "keep"
    if x["what"] == "flashing" and pick is None and settings.get("flash_way") == "soften" and wanted(x, settings):
        return "soften"
    return "cut" if wanted(x, settings) else "keep"


# --- choosing where to cut ---

class Seams:
    def __init__(self, folder, info, data):
        self.f, self.n = float(media.fps(info)), data["frames"]
        self.keep = np.load(folder / "keep.npy", mmap_mode="r")
        self.bounds = np.array([s[0] for s in data["shots"]] + [self.n])
        self.words = np.array([[w[0], w[1]] for w in data["words"]] + [[w["start"], w["end"]] for w in data["found_words"] if w.get("by") == "subtitles"]).reshape(-1, 2)
        z = np.load(folder / "scores.npz")
        self.env = z["env"].astype(np.float32)
        ev = z["sounds"] if "sounds" in z.files else np.zeros((0, 0))
        self.tune = ev[:, MUSIC].astype(np.float32) if ev.ndim == 2 and ev.shape[1] > MUSIC else np.zeros(0)

    def loud(self, t, w=0.15):
        i = int(t * 100)
        e = self.env[max(0, i - int(w * 100)):i + int(w * 100) + 1]
        return float(e.mean()) if len(e) else -90.0

    def peak(self, a, b):
        e = self.env[max(0, int(a * 100)):int(b * 100) + 1]
        return float(e.max()) if len(e) else -90.0

    def talking(self, a, b):
        """Seconds of talking in [a, b]."""
        if not len(self.words) or b <= a:
            return 0.0
        return float(np.clip(np.minimum(self.words[:, 1], b) - np.maximum(self.words[:, 0], a), 0, None).sum())

    def alike(self, i, j):
        """0 = different pictures, 1 = same view."""
        if not (0 <= i < self.n and 0 <= j < self.n):
            return 0.0
        a, b = self.keep[i].astype(np.float32), self.keep[j].astype(np.float32)
        x, y = a - a.mean(), b - b.mean()
        c = float((x * y).sum() / (np.sqrt((x * x).sum() * (y * y).sum()) + 1e-3))
        return max(0.0, c) * max(0.0, 1 - abs(float(a.mean() - b.mean())) / 60)

    def still(self, i, j):
        """Nearly the same frame: a join here can't be seen at all."""
        return 0 <= i < self.n and 0 <= j < self.n and np.abs(self.keep[i].astype(np.int16) - self.keep[j].astype(np.int16)).mean() < 1.6

    def join(self, a, b):
        """How well frame a-1 can be followed by frame b. Returns (cost, on camera cuts?, jump 0-1)."""
        if a <= 0 or b >= self.n:
            return 0.0, True, 0.0
        clean = (a in self.bounds) + (b in self.bounds)
        jump = 0.0 if self.still(a - 1, b) else max(0.0, (self.alike(a - 1, b) - 0.75) / 0.25)
        return (2 - clean) * 2.0 + jump * 3.0, clean == 2, jump

    def music(self, t):
        """How sure it is that music plays in the seconds before t: 5-second pieces, one every 2.5 seconds."""
        v = [x for i, x in enumerate(self.tune) if i * 2.5 < t - 1.5 and i * 2.5 + 5 > t - 2]
        return float(max(v)) if v else 0.0

    def own_edges(self, a, b, must=None):
        """The film's own dissolve or fade is never cut in half. Returns (a, b, picture blend, fade out, fade in), in frames.
        Where a fade to or from black has frames of `must` (first, end) in it, all of it goes, and the picture dims by itself."""
        f, K, shots = self.f, self.keep, self.bounds
        out = blend = dim_out = dim_in = 0

        def soft(x):
            i = int(np.searchsorted(shots, x))
            if not 0 < x < self.n or shots[i] != x:
                return None, 0
            return joins.soft(K, x, f, int(shots[i - 1]), int(shots[i + 1]) if i + 1 < len(shots) else self.n), int(shots[i - 1])

        (s, left), (t, _) = soft(a), soft(b)
        if s and joins.black(K, s[1]):
            a, out = min(b - 1, s[1] + 3), 1          # let it finish its fade to black
            while not joins.black(K, a) and a > s[1]:
                a -= 1
            if must and a > must[0]:
                a, dim_out = min(must[0], max(left + int(f / 2), s[0] - 2)), int(f / 2)
        elif s:
            a, blend = min(a, max(left + int(f / 2), s[0] - 2)), s[1] - s[0]
        if t and joins.black(K, t[0] - 1):
            b = max(a + 1, t[0] - 3)
            while not joins.black(K, b) and b < t[0]:
                b += 1
            dim_out, blend = dim_out if out else int(f / 2), 0
            if must and b < must[1]:
                b, dim_in = max(must[1], t[1] + 2), int(f / 3)
        elif t:
            b, blend = t[1] + 2, 0 if out else max(blend, t[1] - t[0])
        if out:
            blend, dim_in = 0, 0 if joins.black(K, b) else int(f / 3)
        return a, b, int(min(blend, f)), dim_out, dim_in

    def finer(self, a, b, lo, hi, must):
        """own_edges(), but only where nothing is lost by it. The cut stays between `lo` and `hi`, holds all of `must`
        (everything that was marked), and talking is neither chopped nor let back in."""
        plain = a, b, 0, 0, 0
        x, y, *how = self.own_edges(a, b, must)
        if not any(how) or x < lo or y > hi or y <= x or must and (x > must[0] or y < must[1]):
            return plain
        f, half = self.f, how[0] // 2
        if self.talking(min(a, x) / f, max(a, x) / f) + self.talking(min(b, y) / f, max(b, y) / f) > 0.08:
            return plain
        if how[0] and self.talking((x - how[0]) / f, x / f) + self.talking(y / f, (y + how[0]) / f) > 0.08:
            return plain
        # Nor may a scream from the removed part come back with the last of a fade
        if x > a and self.peak(a / f, x / f) > self.peak(a / f - 1, a / f - 0.05) + 3 or y < b and self.peak(y / f, b / f) > self.peak(b / f + 0.05, b / f + 1) + 3:
            return plain
        return (x, y, *how) if self.sound(x - half, y + half)[2] < self.sound(a, b)[2] + 8 else plain

    def sound(self, a, b):
        """The best moment and fade for the sound join: (offset from the picture cut, fade length, cost)."""
        ta, tb = a / self.f, b / self.f
        if a <= 0 or b >= self.n:
            return 0.0, 0.03, 0.0
        best = (0.0, 0.03, 99.0)
        calm = max(self.peak(ta - 0.5, ta - 0.05), self.peak(tb + 0.05, tb + 0.5)) + 3
        for d in np.arange(-0.7, 0.701, 0.05):
            # Sound taken from the removed part must hold no talking; talking that stays must not be lost
            lost = (self.talking(ta, ta + d) + self.talking(tb, tb + d)) if d > 0 else (self.talking(ta + d, ta) + self.talking(tb + d, tb)) if d < 0 else 0
            base = lost * 40 + abs(d) * 0.8
            la, lb = self.loud(ta + d), self.loud(tb + d)
            if d > 0:
                base += max(0, self.loud(ta + d / 2, d / 2) - self.loud(ta - 0.3, 0.3) - 5) * 0.4
            elif d < 0:
                base += max(0, self.loud(tb + d / 2, -d / 2) - self.loud(tb + 0.3, 0.3) - 5) * 0.4
            for fade in (0.03, 0.08, 0.2, 0.45, 0.9, 1.4):
                h = fade / 2
                cut = self.talking(ta + d - h, ta + d + h) + self.talking(tb + d - h, tb + d + h)
                step = abs(la - lb) / (1 + 5 * fade)
                # A scream from the removed part must not leak into a long fade
                leak = max(0, (self.peak(ta, ta + d + h) if d + h > 0 else -90) - calm) + max(0, (self.peak(tb + d - h, tb) if d - h < 0 else -90) - calm)
                cost = base + cut * 30 + step * 0.12 + (0.9 - min(fade, 0.9)) * 0.5 + leak * (0.02 + 0.2 * min(1, h + abs(d)))
                if cost < best[2]:
                    best = (round(float(d), 3), fade, cost)
        return best


def edges(seams, a, b, reach=REACH):
    """The least noticeable way to remove at least frames [a, b)."""
    f, reach = seams.f, int(reach * seams.f)
    near = seams.bounds if reach == REACH else seams.bounds[(seams.bounds > 0) & (seams.bounds < seams.n)]   # a short cut by hand never swallows the start
    ins = sorted({a, max(0, a - int(0.25 * f)), *near[(near <= a) & (near >= a - reach)].tolist()})
    outs = sorted({b, min(seams.n, b + int(0.25 * f)), *near[(near >= b) & (near <= b + reach)].tolist()})
    best = None
    for i in ins:
        for o in outs:
            cost, clean, jump = seams.join(i, o)
            t0, t1 = i / f, o / f
            # Leave whole sentences: starting or stopping mid-word is the easiest edit to notice
            tail = seams.talking(t0 - 0.02, t0 + 0.02) + seams.talking(t1 - 0.02, t1 + 0.02)
            cost += tail * 60 + ((a - i) + (o - b)) / f * 0.35 + abs(seams.loud(t0 - 0.2) - seams.loud(t1 + 0.2)) * 0.04
            if best is None or cost < best[0]:
                best = (cost, i, o, clean, jump)
    return best[1:]


def make(folder, info, data, found, settings):
    """The edit: cuts (picture and sound), silenced words, softened bangs, and how good each join is."""
    f, n = float(media.fps(info)), data["frames"]
    seams = Seams(folder, info, data)
    gone = [x for x in found if way(x, settings) == "cut"]
    how = settings.get("word_way", "lift")
    spans = []
    evened = [{"a": x["a"], "b": x["b"], "ids": [x["id"]]} for x in found if way(x, settings) == "soften"]
    for x in gone:
        if x["kind"] == "scene":
            spans.append([x["a"], x["b"], [x["id"]]])
        elif x["kind"] == "word" and how == "cut":
            spans.append([max(0, x["a"] - 1), x["b"] + 1, [x["id"]]])
    for m in settings.get("mine", []):
        if m["way"] == "cut" and m["a"] * f < n:
            spans.append([int(m["a"] * f), int(np.ceil(m["b"] * f)), [m["id"]]])
    spans.sort()

    def merge(s, gap):
        out = []
        for a, b, ids in sorted(s):
            if out and a - out[-1][1] <= gap:
                out[-1] = [out[-1][0], max(out[-1][1], b), out[-1][2] + ids]
            else:
                out.append([a, b, list(ids)])
        return out

    mine = {m["id"] for m in settings.get("mine", [])}
    by_hand = lambda ids: set(ids) <= mine
    spans = merge(spans, SCRAP * f)
    for _ in range(3):   # widening one cut can run into the next, so go round until it settles
        wide = [[*edges(seams, max(0, a), min(n, b), OWN_REACH if by_hand(ids) else REACH)[:2], ids] for a, b, ids in spans]
        again = merge(wide, SCRAP * f)
        if len(again) == len(spans):
            spans = again
            break
        spans = again
    marked = {x["id"]: (x["a"], min(n, x["b"])) for x in gone}
    marked.update({m["id"]: (int(m["a"] * f), min(n, int(np.ceil(m["b"] * f)))) for m in settings.get("mine", []) if m["way"] == "cut"})
    cuts, scrap = [], int(np.ceil(SCRAP * f))
    for k, (a, b, ids) in enumerate(spans):
        if not by_hand(ids):
            a = 0 if a < SCRAP * f else a
            b = n if n - b < SCRAP * f else b
        cost, clean, jump = seams.join(a, b)
        own = soft_out = soft_in = 0
        if a > 0 and b < n:
            must = [marked[i] for i in ids if i in marked]
            a, b, own, soft_out, soft_in = seams.finer(a, b, (cuts[-1]["b"] if cuts else 0) + scrap, (spans[k + 1][0] if k + 1 < len(spans) else n) - scrap,
                                                       must and (min(x[0] for x in must), max(x[1] for x in must)))
        d, fade, sc = seams.sound(a - own // 2, b + own // 2)
        # A cut inside one continuous view would jump; a very short blend hides it
        blend = 0 if clean and jump < 0.6 or a == 0 or b == n or seams.still(a - 1, b) else max(4, round(f * (0.25 if jump > 0.3 else 0.17)))
        blend = 0 if blend and (seams.talking(a / f - blend / f, a / f) + seams.talking(b / f, (b + blend) / f)) > 0.08 else blend
        blend = 0 if soft_out or soft_in else own or blend
        # Loud music that would stop dead rings out instead, shorter where someone speaks next
        ring, ta, tb = 0.0, a / f + d, b / f + d
        if a > 0 and b < n and seams.loud(ta - 0.4, 0.4) - seams.loud(tb + 0.5, 0.4) > 6 and seams.music(ta) > 0.3 and seams.talking(ta - 1.0, ta) < 0.05:
            ring = 1.2 if seams.talking(tb, tb + 1.2) > 0.1 else 2.4
        ends = a == 0 or b == n
        grade = 100 if ends else int(max(5, min(100, 100 - (0 if clean else 18) - jump * (22 if blend else 45) - min(35, sc * 4))))
        cuts.append({"id": _id("cut", a, b), "a": int(a), "b": int(b), "ids": sorted(set(ids)), "shift": d, "fade": fade, "blend": int(blend), "clean": bool(clean), "grade": grade,
                     "dim_out": soft_out, "dim_in": soft_in, "ring": ring, "said": round(seams.talking(a / f, b / f), 1)})
    hand = lambda w: [(int(m["a"] * f), int(np.ceil(m["b"] * f)), [m["id"]]) for m in settings.get("mine", []) if m["way"] == w and m["a"] * f < n]
    bangs = [{"a": x["a"] / f, "b": x["b"] / f, "ids": [x["id"]]} for x in gone if x["kind"] == "sound"]
    veils = veil.calm(seams, [(x["a"], x["b"], [x["id"]]) for x in found if way(x, settings) == "calm"] + hand("calm"), bangs)
    hide = [(x["a"], x["b"], [x["id"]], way(x, settings)[5:]) for x in found if way(x, settings).startswith("blur")]
    veils += veil.blur(seams, hide + [(*x, w[5:]) for w in ("blur", "blur-low", "blur-off") for x in hand(w)], folder, data, settings.get("boxes", []))
    cuts, covers = lines.keep(seams, cuts, lines.hidden({"veils": veils, "evened": evened}), settings, found, lambda x: wanted(x, settings), _id)
    inside = lambda t0, t1: any(c["a"] / f <= t0 and t1 <= c["b"] / f + 0.05 for c in cuts)
    lifts = [{"a": x["start"], "b": x["end"], "ids": [x["id"]], "text": x["text"], "what": [x["what"]], "sure": x["sure"]} for x in gone if x["kind"] == "word" and how != "cut" and not inside(x["start"], x["end"])]
    lifts += [{"a": m["a"], "b": m["b"], "ids": [m["id"]], "text": "", "what": [], "sure": 1} for m in settings.get("mine", []) if m["way"] == "mute" and m["a"] * f < n]
    lifts += [{"a": x["a"] / f, "b": x["b"] / f, "ids": [x["id"]], "text": "", "what": [], "sure": 1} for x in found if x["kind"] == "scene" and way(x, settings) == "mute" and not inside(x["a"] / f, x["b"] / f)]
    lifts = halves.narrow(lifts, data["words"], settings)
    lifts.sort(key=lambda x: x["a"])
    joined = []
    for x in lifts:   # "damn, damn it": one lift, not two with a chirp between them
        # A stretch the person marked stays apart, so that all of it is listened to again and not only the listed word
        if joined and not x.get("half") and not joined[-1].get("half") and bool(x["text"]) == bool(joined[-1]["text"]) and x["a"] - joined[-1]["b"] < 0.12 and x["b"] - joined[-1]["a"] < 5:
            joined[-1].update(b=max(joined[-1]["b"], x["b"]), text=(joined[-1]["text"] + " " + x["text"]).strip(), ids=joined[-1]["ids"] + x["ids"], what=joined[-1]["what"] + x["what"], sure=min(joined[-1]["sure"], x["sure"]))
        else:
            joined.append(dict(x))
    softs = [x for x in bangs if not inside(x["a"], x["b"])]
    removed = sum(c["b"] - c["a"] for c in cuts)
    cut_words = [{"a": x["start"], "b": x["end"], "text": x["text"], "what": [x["what"]]} for x in gone if x["kind"] == "word" and (how == "cut" or inside(x["start"], x["end"]))]   # a subtitle may still stand there
    return {"cuts": cuts, "lifts": joined, "cut_words": cut_words, "softs": softs, "evened": [c for c in evened if not inside(c["a"] / f, c["b"] / f)], "veils": veils, "covers": covers, "keep": round((n - removed) / f, 2), "total": round(n / f, 2), "gone": [x["id"] for x in gone]}


def kept(plan, n):
    """The parts that stay: [(first frame, after-last frame)]."""
    out, at = [], 0
    for c in plan["cuts"]:
        if c["a"] > at:
            out.append((at, c["a"]))
        at = c["b"]
    if at < n:
        out.append((at, n))
    return out


def mapper(plan, f):
    """Old time to new time, for subtitles and chapters. None = that moment is gone."""
    def at(t):
        gone = 0.0
        for c in plan["cuts"]:
            a, b = c["a"] / f, c["b"] / f
            if t >= b:
                gone += b - a + (c["blend"] / f if a > 0 else 0)
            elif t > a:
                return None
        return t - gone
    return at
