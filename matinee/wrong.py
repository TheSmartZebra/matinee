"""Finds that were not right, as the person says. They are remembered on this computer only, so that they can be looked at,
saved as a file, or written into an issue on the project's page. Nothing is sent from here, and no pictures are kept."""
import json
import platform
import threading
import time
import urllib.parse
from pathlib import Path

from . import catalog, media, scan

PAGE = "https://github.com/TheSmartZebra/matinee/issues/new"
MOST, LONGEST = 2000, 5000   # finds remembered; letters an address can carry
LOCK = threading.Lock()


def read():
    try:
        d = json.loads((media.ROOT / "wrong.json").read_text("utf8"))
        return [x for x in d if isinstance(x, dict) and {"film", "id", "what", "at"} <= x.keys()] if isinstance(d, list) else []
    except (OSError, ValueError):
        return []


def _write(l):
    media.ROOT.mkdir(parents=True, exist_ok=True)
    scan.Folder(media.ROOT).write("wrong.json", l[-MOST:])


def _same(noted, x, f):
    """Whether this find is the noted one. Its id changes when a film is judged again, so its kind, place and word count too."""
    if noted["id"] == x["id"]:
        return True
    if noted["kind"] != x["kind"] or noted["what"] != x["what"] or noted.get("text", "") != x.get("text", ""):
        return False
    a, b = x["a"] / f, x["b"] / f
    shared = min(b, noted["at"] + noted.get("long", 0)) - max(a, noted["at"])
    return shared > -0.1 if x["kind"] == "word" else shared >= 0.5 * (b - a) - 0.1 and shared > 0


def here(m):
    """The finds of this film that were said to be wrong, under the ids they have now."""
    l, f = [x for x in read() if x["film"] == m.id], float(media.fps(m.info))
    return [x["id"] for x in m.found or [] if any(_same(n, x, f) for n in l)] if l else []


def note(m, ids, on, version):
    """Remembers these finds as wrong, or takes that back."""
    m.edit()
    f, ids = float(media.fps(m.info)), set(ids)
    with LOCK:
        these = [x for x in m.found if x["id"] in ids]
        l = [n for n in read() if not (n["film"] == m.id and (n["id"] in ids or any(_same(n, x, f) for x in these)))]
        for x in m.found if on else []:
            if x["id"] in ids:
                raw = [q["scores"][x["what"]] for q in m.quick or [] if x["what"] in q["scores"] and q["frames"][0] < x["b"] and q["frames"][1] > x["a"]]
                l.append({"film": m.id, "name": m.info["name"], "id": x["id"], "kind": x["kind"], "what": x["what"], "strength": x.get("strength", 0), "by": x["by"], "sure": x["sure"],
                          **({"score": round(max(raw), 3)} if raw else {}), **({"text": x["text"]} if x.get("text") else {}), "at": round(x["a"] / f, 1), "long": round((x["b"] - x["a"]) / f, 1), "version": version, "when": int(time.time())})
        _write(l)


def drop(film=None, id=None):
    """Forgets one, or all of them."""
    with LOCK:
        _write([x for x in read() if film and not (x["film"] == film and x["id"] == id)])


def text(names=False):
    """What was noted, one line for each find. The films are numbered; their names are in it only if that was asked for."""
    l, films = read(), {}
    for x in l:
        films.setdefault(x["film"], x.get("name", ""))
    out = [f"Matinee {l[-1]['version'] if l else ''}, {platform.system()}", ""]
    for n, (film, name) in enumerate(films.items(), 1):
        out.append(f"Film {n}" + (f": {name}" if names else ""))
        for x in l:
            if x["film"] == film:
                what = (catalog.WORDS if x["kind"] == "word" else catalog.SCENES).get(x["what"], ("", x["what"]))[0 if x["kind"] == "word" else 1] or x["what"]
                at = int(x["at"])
                out.append(f"- {at // 3600}:{at // 60 % 60:02}:{at % 60:02}, {x.get('long', 0)} s: {what}" + (f" “{x['text']}”" if x.get("text") else "") + (f", strength {x['strength']}" if x.get("strength") else "") + f", {x.get('by', '')}, sure {x.get('sure', 0)}" + (f", score {x['score']}" if "score" in x else ""))
        out.append("")
    return "\n".join(out).strip() + "\n"


def save(what):
    to = Path.home() / "Downloads"
    to = to if to.is_dir() else Path.home()
    for n in range(1, 1000):
        p = to / ("Matinee, not right" + (f" ({n})" if n > 1 else "") + ".txt")
        try:
            with open(p, "x", encoding="utf8") as f:
                f.write(str(what)[:400000])
            return str(p)
        except FileExistsError:
            continue
    raise RuntimeError("There are too many of these files already.")


def page(body):
    """The address of the project's page for a new issue, with the text the person has just read."""
    body = str(body).strip()
    if len(body) > LONGEST:
        raise RuntimeError("This text is too long for the page. Shorten it, or save it as a file.")
    return PAGE + "?" + urllib.parse.urlencode({"title": "Results that were not right", "body": body}, quote_via=urllib.parse.quote)
