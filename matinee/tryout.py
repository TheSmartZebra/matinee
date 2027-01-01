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
        shutil.rmtree(folder, ignore_errors=True)
    d = scan.Folder(folder)
    if not (folder / "info.json").exists():
        d.write("settings.json", {**m.settings, "picks": {}, "mine": [], "boxes": [], "lines": []})
        d.write("info.json", info)
    return id


def drop(id, lib):
    shutil.rmtree(lib / id_of(id), ignore_errors=True)


def bring(m, lib):
    """The limits and choices made on the stretch, for the whole film. Once only: what is changed later in the whole film counts."""
    d = lib / id_of(m.id)
    if not (d / "scan.json").exists() or (d / "brought").exists():
        return
    d = scan.Folder(d)
    info, s, marks = d.read("info.json"), d.read("settings.json"), d.read("marks.json", {})
    if not info or not s:
        return
    f = float(media.fps(info))
    t = info["first"] / f
    late = lambda x, id: {**x, "id": id, **{k: x[k] + (info["first"] if k in "ab" else t) for k in ("a", "b", "start", "end") if k in x}}
    far = {i: f"ten-{i}" for i in s["picks"] if i in marks}   # an id counts within one film only; plan.carry() finds the moment by its mark
    with m.lock:
        new = {**m.settings, "picks": {**m.settings["picks"], **{far[i]: s["picks"][i] for i in far}},
               "mine": m.settings["mine"] + [{**x, "a": x["a"] + t, "b": x["b"] + t} for x in s["mine"]],
               "boxes": m.settings.get("boxes", []) + [{**x, "at": x["at"] + info["first"]} for x in s.get("boxes", [])],
               "lines": m.settings.get("lines", []) + [{**x, "a": x["a"] + t, "b": x["b"] + t, "from": x["from"] + info["first"] if x["from"] >= 0 else -1} for x in s.get("lines", [])]}
        if not m.data:   # nothing was chosen for the whole film yet
            new.update({k: s[k] for k in s if k not in ("picks", "mine", "boxes", "lines")})
        m.folder.write("marks.json", {**m.folder.read("marks.json", {}), **{far[i]: late(marks[i], far[i]) for i in far}})
        m.folder.write("settings.json", new)
        m.settings, m.plan = new, None
    (d / "brought").touch()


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
