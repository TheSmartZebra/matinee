"""The parent's summary: one page to print, with what goes, what stays and may need a talk, and the biggest gaps.

Only counts, times and names of kinds from the scan. Nothing is told about the story, the scan's own descriptions are left
out because a model wrote them, and no word or line from the film is written out.
"""
import html
import re
import time
from pathlib import Path

from . import catalog, languages, media, plan, scan, story, tongues

MOST, TIMES = 12, 5   # kinds in a list, moments named for each: it has to fit on a page

STYLE = """@page{size:auto;margin:14mm}*{box-sizing:border-box}body{font:14px/1.42 "Segoe UI",system-ui,-apple-system,"Noto Sans",sans-serif;color:#16202c;background:#fff;max-width:760px;margin:0 auto;padding:22px}
h1{font-size:23px;line-height:1.2;margin:0 0 2px;overflow-wrap:anywhere}h2{font-size:15px;margin:17px 0 5px;border-bottom:1px solid #b9c2cc;padding-bottom:3px}p{margin:5px 0}.dim{color:#4c5967;font-size:12.5px}
table{border-collapse:collapse;width:100%}td,th{text-align:left;vertical-align:top;padding:3px 10px 3px 0;border-bottom:1px solid #e3e8ec;font-weight:400}th{font-weight:600}td.n{white-space:nowrap;font-variant-numeric:tabular-nums}thead th{font-size:12.5px;color:#4c5967}
tr{break-inside:avoid}h2{break-after:avoid}@media print{body{padding:0;font-size:11.5px;max-width:none}h1{font-size:19px}h2{font-size:13px;margin-top:11px}}"""


def _moments(xs, f):
    """Findings of one kind as a viewer meets them: touching ones are one."""
    out = []
    for x in sorted(xs, key=lambda x: x["a"]):
        if out and x["a"] <= out[-1][1] + f:
            out[-1][1] = max(out[-1][1], x["b"])
        else:
            out.append([x["a"], x["b"]])
    return [(a / f, b / f) for a, b in out]


def _group(xs, f):
    """[(name, strongest, moments, is it words, how many are not confirmed)], the weightiest first."""
    kinds = {}
    for x in xs:
        kinds.setdefault((x["kind"] == "word", x["name"]), []).append(x)
    rows = [(name, max(x.get("strength", 0) for x in l), [(x["a"] / f, x["b"] / f) for x in l] if word else _moments(l, f), word, sum(x["by"] == "quick look" for x in l)) for (word, name), l in kinds.items()]
    return sorted(rows, key=lambda r: (r[3], -r[1], -sum(b - a for a, b in r[2])))


def facts(m):
    """Everything on the page, before it becomes a page."""
    p, f = m.edit(), float(media.fps(m.info))
    gone = set(p["gone"])
    cut = lambda x: any(c["a"] <= x["a"] and x["b"] <= c["b"] + 0.05 * f for c in p["cuts"])   # within limits, but it lies in something that goes
    left = [x for x in m.found if x["id"] not in gone and not cut(x)]
    asked = len(m.folder.read("review.json", {}))
    ways = {x["id"]: plan.way(x, m.settings) for x in m.found}
    other = {k: sum(w.startswith(k) for w in ways.values()) + sum(x["way"].startswith(k) for x in m.settings["mine"]) for k in ("mute", "blur", "calm", "soften")}
    low = [x for x in left if x["kind"] != "word" and x.get("strength", 0) == 1]
    about = m.story or {}
    return {"name": m.info["name"], "limits": catalog.PRESETS.get(m.settings["preset"], {"name": "Your own mix of limits"})["name"], "total": p["total"], "keep": p["keep"], "cuts": len(p["cuts"]),
            "goes": _group([x for x in m.found if x["id"] in gone], f), "stays": _group([x for x in left if x not in low], f), "hints": len(low),
            "own": sum(x["way"] == "cut" for x in m.settings["mine"]), "other": other, "lines": len(p.get("covers", [])),
            "gaps": [(x["a"], x["gone"], len(x["cuts"])) for x in story.cards(m.data, p, f)],
            # The advice may quote the film; here it doesn't
            "advice": [about.get("head", "")] + [re.sub(r" \(“[^”]*”\)", "", t) for t in about.get("text", [])] if about.get("level") else [],
            "reviewed": asked, "language": m.data["language"], "subtitles": bool(scan.lines(m.data))}


def page(d, lang="en", now=None):
    e, clock, pl = lambda s: html.escape(str(s)), story.clock, story.pl

    def table(rows, head):
        if not rows:
            return "<p>Nothing was found.</p>"
        out = f"<table><thead><tr><th scope=col>What</th><th scope=col>How often</th><th scope=col>{head}</th></tr></thead><tbody>"
        for name, strong, when, word, open_ in rows[:MOST]:
            long = sum(b - a for a, b in when)
            much = pl(len(when), "word" if word else "time") + ("" if word else f", {story.spell(long)}")
            kind = f" <span class=dim>({catalog.STRENGTHS[strong]}{' at most' if len(when) > 1 and strong > 1 else ''}{', not confirmed' if open_ else ''})</span>" if strong else ""
            out += f"<tr><th scope=row>{e(name)}{kind}</th><td class=n>{e(much)}</td><td>{', '.join(clock(a) for a, _ in when[:TIMES])}{f' and {len(when) - TIMES} more' if len(when) > TIMES else ''}</td></tr>"
        return out + "</tbody></table>" + (f"<p class=dim>And {pl(len(rows) - MOST, 'more kind')}.</p>" if len(rows) > MOST else "")
    extra = (f" ({d['own']} of your own)" if d["own"] else "") + "".join(f", {pl(d['other'][k], 'scene')} {say}" for k, say in (("mute", "without voices"), ("blur", "blurred"), ("calm", "made calmer"), ("soften", "with flashing light evened out")) if d["other"][k]) + (f", {pl(d['lines'], 'line')} kept from a cut" if d["lines"] else "")
    trust = [f"A second look went over {d['reviewed']} moments." if d["reviewed"] else "Only the fast look has judged the pictures. It can miss scenes and name harmless ones.",
             "" if d["language"].startswith("en") else f"The film is in {tongues.ALL[d['language']]}. Its word list hasn’t been checked by a native speaker." if d["language"] in tongues.SPOKEN else "The film isn’t in English, so spoken words may not have been checked.", "No scan is perfect. This page only says what was found."]
    return languages.page(f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{e(d['name'])}: parent’s summary</title><style>{STYLE}</style></head><body>
<h1 data-raw>{e(d['name'])}</h1><p class=dim>Parent’s summary by Matinee, {time.strftime('%Y-%m-%d', time.localtime(now))}. Limits: {e(d['limits'])}.</p>
<p><b>{clock(d['keep'])}</b> of {clock(d['total'])} stay, with {pl(d['cuts'], 'cut')}{extra}.</p>
<h2>Is it the right film?</h2>{''.join(f'<p>{"<b>" + e(t) + "</b>" if i == 0 else e(t)}</p>' for i, t in enumerate(d['advice'])) or '<p>Matinee has no advice against it with these limits. That isn’t an approval: it can’t tell what a story is really about.</p>'}
<h2>What goes</h2>{table(d['goes'], 'Where in the original')}
<h2>What stays and may still need a talk</h2>{table(d['stays'], 'Where in the original')}{f"<p class=dim>Left out here: {pl(d['hints'], 'faint hint')}.</p>" if d['hints'] else ''}
<h2>Biggest gaps</h2>{'<ul>' + ''.join(f"<li>At {clock(a)}: about {story.spell(s)}{f', in {n} cuts close together' if n > 1 else ''}</li>" for a, s, n in d['gaps']) + '</ul>' if d['gaps'] else '<p>No big ones.</p>'}
<h2>How sure is this?</h2><p>{' '.join(f'<span>{e(t)}</span>' for t in trust if t)}</p>
</body></html>""", lang)


def save(m, replace=False, lang="en"):
    film = Path(m.info["path"])
    to = film.with_name(film.stem + " (Matinee summary).html")
    if to.exists() and not replace:
        return {"exists": to.name}
    to.write_text(page(facts(m), lang), "utf8")
    return {"file": str(to)}
