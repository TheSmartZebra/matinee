"""The film's own subtitles without the removed words: for watching, and as a file of their own. The saved film gets
the same ones from render.subtitles()."""
import re
from pathlib import Path

from . import media, render, scan


def _text(m, plan):
    f = float(media.fps(m.info))
    _, total = render.layout_of(plan, m.data["frames"])
    said = scan.tracks(m.data)   # the first is in the language that is spoken, if there is one
    return render.subtitles(said[0][0], plan, f, plan["lifts"] + plan.get("cut_words", []), m.settings.get("own_words", []), total / f, said[0][1]) if said else ""


def _plain(srt):
    """[[from, to, text]] as a page shows it, without the marks for italics and the like."""
    lines = ([a, b, re.sub(r"<[^>]*>|\{[^}]*\}", "", t).strip()] for a, b, t in scan.parse_srt(srt))
    return [x for x in lines if x[2]]


def edited(m):
    """Timed for the edited film."""
    return _plain(_text(m, m.edit())) if scan.tracks(m.data) else []


def original(m):
    """The same, timed for the original, for a player that leaves out the cuts itself."""
    p, f = m.edit(), float(media.fps(m.info))
    gone = [(c["a"] / f, c["b"] / f) for c in p["cuts"]]
    return [x for x in _plain(_text(m, {**p, "cuts": []})) if not any(a <= x[0] + 0.05 and x[1] - 0.05 <= b for a, b in gone)] if scan.tracks(m.data) else []


def save(m, replace=False):
    """Beside the edited film under its name, so that players find it; without one, beside the original."""
    made = Path((m.folder.read("result.json") or {}).get("file", "-"))
    if not made.is_file():
        m.must_be_here()
        film = Path(m.info["path"])
        made = film.with_name(film.stem + " (Matinee)")
    to = made.with_name((made.stem if made.suffix.lower() in (".mkv", ".mp4") else made.name) + ".srt")
    if to.exists() and not replace:
        return {"exists": to.name}
    srt = _text(m, m.edit())
    if not srt:
        raise RuntimeError("No subtitles are left with these settings.")
    to.write_text(srt, "utf8")
    return {"file": str(to)}
