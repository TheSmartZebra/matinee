"""One find for one scene: pieces of the same kind in the same place, with other shots or a short gap between them, are joined.

Whether two moments show the same place is told from the picture vectors a scan keeps anyway. Films differ a lot in how alike
all their pictures are, so each film sets its own bar: nearer to each other than 95 in 100 pairs from far apart in it.
"""
import hashlib

import numpy as np

SINCE = 3       # scans judged with these wordings or later; older ones keep their pieces apart, as they were shown
REACH = 15      # never across more than this many seconds, where it is about bodies
SHORT = 5       # the same for everything else, where much harmless film would go along
FREE = 3        # a gap this short needs no such length of finds around it
BODY = {"nudity", "sex", "passion", "revealing", "kissing", "affection"}   # here pieces of differing strength belong together too


class Places:
    """Tells whether two moments of a film are in the same place."""
    def __init__(self, vecs):
        v = np.asarray(vecs, np.float32)
        v = v - v.mean(0) if len(v) else v
        self.v = v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-6) if len(v) else v
        self.bar = 1.0
        n = len(self.v)
        if n > 600:   # shorter than five minutes there are no far pairs to measure against
            r = np.random.default_rng(1)
            a, b = r.integers(6, n - 6, (2, 2000))
            far = np.abs(a - b) > min(360, n // 3)
            self.bar = float(np.clip(np.percentile([self.near(x, y) for x, y in zip(a[far], b[far])], 95), 0.35, 0.8))
        elif n:
            self.bar = 0.6

    def near(self, a, b):
        """How alike the best pair is: pictures of the 3 seconds before still a, and of the 3 from still b on."""
        return float((self.v[max(0, a - 6):max(a, 1)] @ self.v[b:b + 6].T).max(initial=-1))

    def same(self, a, b):
        return self.near(a, b) >= self.bar


def join(found, folder, every, f, name, cleared):
    """`found` sorted by kind and time. Joined finds keep their pieces in "parts"; `name` makes the ids of both.
    `cleared` is the note of what the second look saw nothing in: that stays by itself."""
    out, places = [], None
    bodies = [(x["a"], x["b"]) for x in found if x["kind"] == "scene" and x["what"] in BODY and x["note"] != cleared]

    def filled(a, b):
        """Most of the gap is marked too, as another kind about bodies: the scene went on."""
        inside = sorted((max(a, p), min(b, q)) for p, q in bodies if p < b and q > a)
        done = have = a
        for p, q in inside:
            done += max(0, q - max(p, have))
            have = max(have, q)
        return done - a >= 0.8 * (b - a)

    for x in found:
        m = out[-1] if out else None
        gap = (x["a"] - m["b"]) / f if m else 0
        if (m and m["kind"] == x["kind"] == "scene" and m["what"] == x["what"] and m["by"] == x["by"] != "measured" and not x["what"].startswith("fear:")
                and (m["strength"] == x["strength"] or x["what"] in BODY) and gap <= (REACH if x["what"] in BODY else SHORT) and (m["note"] == cleared) == (x["note"] == cleared)
                and gap <= max(FREE, sum(p["b"] - p["a"] for p in m.get("parts", [m]) + [x]) / f)):
            goes_on = x["what"] in BODY and filled(m["b"], x["a"])
            if places is None and not goes_on:
                try:
                    places = Places(np.load(folder / "scores.npz")["vecs"])
                except (OSError, KeyError, ValueError):   # nothing to compare: every piece stays by itself
                    return out + found[found.index(x):]
            if goes_on or places.same(-(-m["b"] // every), x["a"] // every):
                parts = m.get("parts") or [{**m, "id": name(m)}]
                best = max(m, x, key=lambda y: (y["strength"], y["sure"]))
                notes = [y["note"] for y in (m, x) if y["note"]]
                out[-1] = {**m, "b": max(m["b"], x["b"]), "strength": best["strength"], "sure": max(m["sure"], x["sure"]), "unsure": m.get("unsure", False) and x.get("unsure", False), "parts": parts + [{**x, "id": name(x)}],
                           "note": "".join(notes[:1]) if len(notes) < 2 or notes[1] in notes[0] or len(notes[0]) > 160 else notes[0].rstrip(".") + "; " + notes[1]}
                continue
        out.append(x)
    return out


def scenes(found, cleared):
    """Finds of several kinds about bodies that lie over each other are one scene to whoever reads the list: each gets the id of
    the most telling one in "scene". What is taken out is still decided kind by kind."""
    group, end = [], -1
    for x in found:
        x.pop("scene", None)
    for x in sorted((x for x in found if x["kind"] == "scene" and x["what"] in BODY and x["note"] != cleared), key=lambda x: x["a"]) + [None]:
        if x is None or x["a"] >= end:
            if len(group) > 1:
                top = max(group, key=lambda y: (y["strength"], y["sure"], y["what"] in ("nudity", "sex"), y["b"] - y["a"]))
                for y in group:
                    y["scene"] = top["id"]
            group = []
        if x:
            group.append(x)
            end = max(end, x["b"])
    return found


def apart(found, picks, marks):
    """A choice made about one piece of a joined find keeps to that piece: the find comes apart again. Where every piece
    got the same choice, the whole find gets it. Returns (findings, picks)."""
    if not any(x.get("parts") for x in found):
        return found, picks
    here, out, picks = {x["id"] for x in found}, [], dict(picks)
    for x in found:
        parts = x.get("parts")
        if not parts or x["id"] in picks:
            out.append(x)
            continue
        ways, used = {}, set()
        for id, way in picks.items():
            m = marks.get(id)
            if id in here:
                continue
            for p in parts:
                if p["id"] == id or m and m["kind"] == p["kind"] and m["what"] == p["what"] and min(p["b"], m["b"]) - max(p["a"], m["a"]) >= 0.5 * (p["b"] - p["a"]):
                    ways[p["id"]] = way
                    used.add(id)
        if not ways:
            out.append(x)
        elif len(ways) == len(parts) and len(set(ways.values())) == 1:
            out.append(x)
            picks = {k: w for k, w in picks.items() if k not in used or k in marks and (marks[k]["a"] < x["a"] - 12 or marks[k]["b"] > x["b"] + 12)}   # one that reaches further counts there too
            picks[x["id"]] = next(iter(ways.values()))
        else:
            out += [{**p, "name": x["name"]} for p in parts]   # "unsure" goes on telling which of them is
    return sorted(out, key=lambda x: x["a"]), picks


def carve(found, picks, marks, f):
    """A new judgement may find a much longer scene around something the person kept or made milder. That stretch then stays
    what they made it, under the id they chose it by, and only the rest of the scene is decided anew."""
    here = {x["id"] for x in found}
    count = len(found)
    for id, way in picks.items():
        m = marks.get(id)
        if id in here or way == "remove" or not m or m["kind"] != "scene":
            continue
        for x in found:
            shared = min(x["b"], m["b"]) - max(x["a"], m["a"])
            if x["kind"] == "scene" and x["what"] == m["what"] and x["id"] not in picks and 0.5 * (m["b"] - m["a"]) <= shared < 0.5 * (x["b"] - x["a"]):
                a, b = max(x["a"], m["a"]), min(x["b"], m["b"])
                a, b = x["a"] if a - x["a"] < f else a, x["b"] if x["b"] - b < f else b   # less than a second isn't a scene of its own
                whole = {k: v for k, v in x.items() if k != "parts"}
                at = lambda p, q: {"a": p, "b": q, **({"start": p / f, "end": q / f} if "start" in x else {})}
                rest = [{**whole, **at(p, q), "id": hashlib.sha1(f"rest {x['what']} {p} {q}".encode()).hexdigest()[:10]} for p, q in ((x["a"], a), (b, x["b"])) if q > p]
                found = [y for y in found if y is not x] + [{**whole, **at(a, b), "id": id}] + rest
                here.add(id)
                break
    return sorted(found, key=lambda x: x["a"]) if len(found) != count else found


def uncovered(a, b, spans):
    """How many frames of a to b lie in none of the spans."""
    bare = 0
    for p, q in sorted(spans):
        bare += max(0, min(p, b) - a)
        a = max(a, min(q, b))
    return bare + max(0, b - a)


def stretch(found, a, b):
    """These finds, in order, made long enough to fill a to b without a gap."""
    order = sorted(found, key=lambda x: x["a"])
    out = {}
    for k, x in enumerate(order):
        p = min(x["a"], a) if k == 0 else x["a"]
        q = max(x["b"], order[k + 1]["a"] if k + 1 < len(order) else b)
        out[id(x)] = {**x, "a": p, "b": q}
    return [out[id(x)] for x in found]
