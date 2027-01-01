"""Matinee without a window: python -m matinee cli FILM [--age little] [--review none] [--out FILE] [--list]"""
import argparse
import getpass
import json
import sys
from pathlib import Path

from . import app, catalog, judge, media, plan, render, scan, window


def main(argv):
    a = argparse.ArgumentParser(prog="matinee cli")
    a.add_argument("film")
    a.add_argument("--age", choices=catalog.PRESETS, default="little")
    a.add_argument("--review", choices=["none", *judge.PROVIDERS], default="none")
    a.add_argument("--thorough", action="store_true")
    a.add_argument("--out")
    a.add_argument("--list", action="store_true", help="show what would go, make nothing")
    a.add_argument("--json", action="store_true")
    o = a.parse_args(argv)
    media.ROOT.mkdir(parents=True, exist_ok=True)
    lock = window.Lock(media.ROOT)   # held until this program ends
    if not lock.take(1):
        print("Matinee is open. Close it first, so that both don't work on the same films.", file=sys.stderr)
        return 1
    try:
        if app.LOCK.shut:
            app.LOCK.open(getpass.getpass("PIN: "))
        return work(o)
    except (RuntimeError, judge.Refused) as e:
        print(e, file=sys.stderr)
        return 1


def work(o):
    m, said = app.Movie.open(o.film), {}

    def tick(stage, f, note=None):
        if int(f * 10) != said.get(stage):
            said[stage] = int(f * 10)
            print(f"{stage} {f:.0%}", file=sys.stderr)
    p = catalog.PRESETS[o.age]
    if not m.data:
        scan.scan(m.folder, m.info, progress=tick)
        m._load()
    if o.review != "none":
        judge.review(m.folder, m.info, m.data, m.quick, judge.connect(o.review, app.load_key(o.review), app.APP["models"].get(o.review, ""), app.APP["url"]), "thorough" if o.thorough else "balanced", progress=lambda x, n="": tick("review", x))
        m.found = m.plan = None
    m.edit()
    s = {**m.settings, "preset": o.age, "scenes": p["scenes"], "words": p["words"]}   # for this run only: the choices made in the window stay
    e = plan.make(m.folder, m.info, m.data, m.found, s)
    r = {"film": m.info["name"], "minutes_before": round(e["total"] / 60, 1), "minutes_after": round(e["keep"] / 60, 1), "cuts": len(e["cuts"]), "words": len(e["lifts"])}
    if not o.list:
        src = Path(m.info["path"])
        r["result"] = render.export(m.folder, m.info, m.data, e, s, Path(o.out) if o.out else src.with_name(src.stem + " (Matinee)" + media.ENDING), tick)
    print(json.dumps(r, indent=1) if o.json else "\n".join(f"{k}: {v}" for k, v in r.items()))
    return 0
