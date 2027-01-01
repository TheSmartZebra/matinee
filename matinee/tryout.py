"""Ten minutes of a film first, to see whether the limits fit, before the whole film takes its hour.

The stretch is a small film of its own in the library, so everything works on it as on any other. It lies on the same grid of
pictures as the whole film. What was seen there is lent to the whole scan, the words are listened to again, and the choices made there come along.
"""
import hashlib
import math
import shutil

from . import media, models, scan

LONG, WORTH = 600, 900   # seconds of a try; films shorter than this are scanned whole


def id_of(id):
    return hashlib.sha1(f"{id} ten minutes".encode()).hexdigest()[:16]


def stretch(info, at):
    """The film's description, cut down to ten minutes from about second `at`."""
    f = media.fps(info)
    every = max(1, round(float(f) / 2))
    step = math.lcm(every, models.Cuts.STEP)   # so that stills and blocks of pictures are the same ones as in the whole scan
    first = int(min(max(0, at), max(0, info["duration"] - LONG)) * f / step) * step
    clock = lambda t: f"{int(t) // 3600}:{int(t) // 60 % 60:02d}:{int(t) % 60:02d}"
    t, long = float(first / f), min(LONG, info["duration"] - float(first / f))
    return {**info, "first": first, "duration": long, "name": f"{info['name']}, {clock(t)} to {clock(t + long)}", "chapters": []}


def begin(m, at, lib):
    """Makes the stretch, or finds it if it is the same one as last time. Returns its id."""
    if m.info["duration"] < WORTH or m.info.get("of"):
        raise RuntimeError("This film is short. Go through the whole of it.")
    id, info = id_of(m.id), {**stretch(m.info, at), "of": m.id}
    folder = lib / id
    if (scan.Folder(folder).read("info.json") or {}).get("first") != info["first"]:
        bring(m, lib)   # another stretch: what was chosen on the last one isn't lost
        shutil.rmtree(folder, ignore_errors=True)
    d = scan.Folder(folder)
    if not (folder / "info.json").exists():
        start = {**m.settings, "picks": {}, "mine": [], "boxes": [], "lines": []}
        d.write("settings.json", start)
        d.write("brought.json", start)   # so that only what is changed there comes along
        d.write("info.json", info)
    return id


def drop(id, lib):
    shutil.rmtree(lib / id_of(id), ignore_errors=True)


LISTS = {"mine": "id", "lines": "id", "boxes": "at"}   # what tells the entries of each list apart


def _after(was, now, mine):
    """Brings what changed between `was` and `now` into `mine`, and leaves everything else there as it is."""
    if isinstance(now, dict) and isinstance(mine, dict):
        was = was if isinstance(was, dict) else {}
        return {k: _after(was.get(k), now.get(k), mine.get(k)) if k in now else mine[k] for k in [*mine, *(k for k in now if k not in mine)] if k in now or k not in was}
    if isinstance(now, list) and isinstance(mine, list):
        was = was if isinstance(was, list) else []
        return [x for x in mine if x in now or x not in was] + [x for x in now if x not in was and x not in mine]
    return now if now != was else mine


def bring(m, lib):
    """What was changed on the stretch since the last time, for the whole film. What is changed later in the whole film stays."""
    d = lib / id_of(m.id)
    if not (d / "scan.json").exists():
        return
    d = scan.Folder(d)
    info, s, marks = d.read("info.json"), d.read("settings.json"), d.read("marks.json", {})
    if not info or not s:
        return
    was = d.read("brought.json", {})
    if s == was:
        return
    f, first = float(media.fps(info)), info["first"]
    t = first / f
    late = lambda x, id: {**x, "id": id, **{k: x[k] + (first if k in "ab" else t) for k in ("a", "b", "start", "end") if k in x}}
    move = {"mine": lambda x: {**x, "a": x["a"] + t, "b": x["b"] + t}, "boxes": lambda x: {**x, "at": x["at"] + first},
            "lines": lambda x: {**x, "a": x["a"] + t, "b": x["b"] + t, "from": x["from"] + first if x["from"] >= 0 else -1}}
    old = was.get("picks", {})
    other = [i for i in {**old, **s["picks"]} if old.get(i) != s["picks"].get(i) and i in marks]
    far = {i: late(marks[i], f"ten-{i}") for i in other}   # an id counts within one film only; plan.carry() finds the moment by its mark
    with m.lock:
        new, noted = dict(m.settings), dict(m.folder.read("marks.json", {}))
        picks = dict(new["picks"])
        for i, x in far.items():   # an earlier choice about the same moment gives way; keeping a short part says nothing about a much longer scene around it
            part = (lambda y: min(y["b"] - y["a"], x["b"] - x["a"])) if s["picks"].get(i) == "remove" else (lambda y: y["b"] - y["a"])
            same = lambda y: y.get("kind") == x.get("kind") and y.get("what") == x.get("what") and min(y["b"], x["b"]) - max(y["a"], x["a"]) >= 0.5 * part(y)
            for id in [id for id in picks if id == x["id"] or id in noted and same(noted[id])]:
                del picks[id]
        new["picks"] = {**picks, **{x["id"]: s["picks"][i] for i, x in far.items() if i in s["picks"]}}
        for k, key in LISTS.items():
            had, now = ({x[key]: x for x in y.get(k, [])} for y in (was, s))
            fresh = {i: move[k](now[i]) for i in now if now[i] != had.get(i)}
            gone = {move[k](x)[key] for i, x in had.items() if i not in now} | {x[key] for x in fresh.values()}
            new[k] = [x for x in new.get(k, []) if x[key] not in gone] + list(fresh.values())
        for k in s:
            if k != "picks" and k not in LISTS:
                new[k] = _after(was.get(k), s[k], new.get(k))
        m.folder.write("marks.json", {**noted, **{x["id"]: x for i, x in far.items() if i in s["picks"]}})
        if m.data:   # own words and scenes are looked for at once
            m.change(new)
        else:
            m.folder.write("settings.json", new)
            m.settings, m.plan = new, None
    d.write("brought.json", s)


def lend(m, info, lib):
    """What a scan of the whole film can take over from the stretch: a function for scan.scan(), or None."""
    d = scan.Folder(lib / id_of(m.id)) if (lib / id_of(m.id) / "scan.json").exists() else None
    if not d:
        return None
    part, data = d.read("info.json") or {}, d.read("scan.json")
    if not data or part.get("aindex") != info["aindex"] or part.get("vindex") != info["vindex"]:
        return None

    def give(done):
        had = scan.Kept(d, part)   # empty if the film's file has changed since
        if not had.vecs:
            return
        first, n, step = part["first"], data["frames"], models.Cuts.STEP
        for i, v in had.vecs.items():
            done.vecs.setdefault(first // data["every"] + i, v)
        for a, x in had.cuts.items():
            a = int(a)
            if (a or not first) and a + step + models.Cuts.AHEAD + 100 < n:   # near its ends the stretch couldn't see what comes before or after
                done.cuts.setdefault(str(first + a), x)
    return give
