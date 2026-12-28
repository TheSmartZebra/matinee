"""Matinee without a window: python -m matinee cli FILM [--age little] [--review none] [--out FILE] [--list]"""
import argparse
import json
import sys
from pathlib import Path

from . import app, catalog, judge, media, plan, render, scan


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
    m, said = app.Movie.open(o.film), {}

    def tick(stage, f, note=None):
        if int(f * 10) != said.get(stage):
            said[stage] = int(f * 10)
            print(f"{stage} {f:.0%}", file=sys.stderr)
    p = catalog.PRESETS[o.age]
    m.change({**m.settings, "preset": o.age, "scenes": p["scenes"], "words": p["words"]})
    if not m.data:
        scan.scan(m.folder, m.info, progress=tick)
        m._load()
    if o.review != "none":
        judge.review(m.folder, m.info, m.data, m.quick, judge.connect(o.review, app.load_key(o.review), app.APP["models"].get(o.review, ""), app.APP["url"]), "thorough" if o.thorough else "balanced", progress=lambda x, n="": tick("review", x))
        m.found = m.plan = None
    e = m.edit()
    r = {"film": m.info["name"], "minutes_before": round(e["total"] / 60, 1), "minutes_after": round(e["keep"] / 60, 1), "cuts": len(e["cuts"]), "words": len(e["lifts"])}
    if not o.list:
        src = Path(m.info["path"])
        r["result"] = render.export(m.folder, m.info, m.data, e, m.settings, Path(o.out) if o.out else src.with_name(src.stem + " (Matinee)" + media.ENDING), tick)
    print(json.dumps(r, indent=1) if o.json else "\n".join(f"{k}: {v}" for k, v in r.items()))
    return 0
