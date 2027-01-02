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

AREAS = {   # what the scan's groups are called here, their colour, and something to talk about afterwards
    "Violence": ("Violence and gore", "#b3382c", "Could anyone have solved a problem without fighting? How?"),
    "Scary": ("Frightening and intense", "#6b4aa0", "Which part felt scary, and what helped the people in the film?"),
    "Romance": ("Sex, romance and nudity", "#b5356f", "How did people in the film show that they care for each other?"),
    "Words": ("Bad language", "#1f5fa8", "Which words wouldn’t we use at home, and what could one say instead?"),
    "Substances": ("Alcohol, drugs and smoking", "#8a5a00", "What does the film leave out about drinking, smoking or drugs?"),
    "Themes": ("Mature themes", "#1d7360", "Was something sad or unfair? What would you have done?"),
}
WEIGHT = {"fword": 4, "slurs": 4, "strong": 3, "sexual": 3, "deity": 2, "mild": 2}   # other words count 1

# Colour is for the screen and for the dots. On paper nothing is filled, so a black and white print takes little ink.
STYLE = """@page{size:auto;margin:14mm}*{box-sizing:border-box}body{font:14px/1.45 "Segoe UI",system-ui,-apple-system,"Noto Sans",sans-serif;color:#16202c;background:#fff;max-width:800px;margin:0 auto;padding:22px}
header{display:flex;gap:16px;align-items:center;background:#eaf1f8;border-left:6px solid #1f5fa8;border-radius:10px;padding:14px 18px}header>div{flex:1;min-width:0}
h1{font-size:24px;line-height:1.2;margin:0 0 2px;overflow-wrap:anywhere}h2{font-size:16px;margin:20px 0 6px;color:#1b4f8c}p{margin:5px 0}.dim{color:#4c5967;font-size:12.5px}
.for{background:#1f5fa8;color:#fff;font-weight:700;font-size:17px;line-height:1.2;text-align:center;border-radius:10px;padding:12px 14px;max-width:170px}.for small{display:block;font-size:11px;font-weight:400}
table{border-collapse:collapse;width:100%}td,th{text-align:left;vertical-align:top;padding:4px 10px 4px 0;border-bottom:1px solid #dfe5ea;font-weight:400}th{font-weight:600}td.n{white-space:nowrap;font-variant-numeric:tabular-nums}thead th{color:#4c5967;font-size:12px}
.area{border-left:5px solid var(--c);padding-left:9px}.dots{white-space:nowrap;color:var(--c);letter-spacing:2px;font-size:15px}.dots small{color:#4c5967;letter-spacing:0;font-size:11.5px;margin-left:5px}.note{border-left:5px solid #d08a00;background:#fff6e2;border-radius:6px;padding:7px 12px}
ul{margin:4px 0;padding-left:20px}tr,li,.note{break-inside:avoid}h2{break-after:avoid}
@media(max-width:560px){body{padding:14px}header{flex-wrap:wrap}td,th{padding-right:6px}.dots small{display:block;margin:0}}
@media print{body{padding:0;font-size:11.5px;max-width:none;color:#000}header,.note,.for{background:none}header{border:0;border-bottom:1.5px solid #1f5fa8;border-radius:0;padding:0 0 7px}.for{color:#000;border:1.5px solid #1f5fa8;font-size:14px;padding:6px 10px}h1{font-size:19px}h2{font-size:13px;margin-top:11px;color:#000}.dim,.dots small,thead th{color:#333}.dots{font-size:12px}}"""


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


def _area(x):
    if x["kind"] == "word":
        return "Words"
    area = catalog.SCENES.get(x["what"], ("",))[0]
    return area if area in AREAS else None


def _level(xs, f):
    """0 to 5: how strong the strongest is, and one more where there is a lot of it. What Matinee isn't sure of doesn't count."""
    xs = [x for x in xs if x.get("note") != plan.UNSURE]
    if not xs:
        return 0
    words = xs[0]["kind"] == "word"
    top = max(WEIGHT.get(x["what"], 1) if words else x.get("strength", 0) for x in xs)
    much = len(xs) > 15 if words else sum(b - a for a, b in _moments(xs, f)) > 240
    return max(1, min(5, top + much))


def facts(m):
    """Everything on the page, before it becomes a page."""
    p, f = m.edit(), float(media.fps(m.info))
    gone = set(p["gone"])
    cut = lambda x: any(c["a"] <= x["a"] and x["b"] <= c["b"] + 0.05 * f for c in p["cuts"])   # within limits, but it lies in something that goes
    left = [x for x in m.found if x["id"] not in gone and not cut(x)]
    asked = len(m.folder.read("review.json", {}))
    ways = {x["id"]: plan.way(x, m.used()) for x in m.found}
    other = {k: sum(w.startswith(k) for w in ways.values()) + sum(x["way"].startswith(k) for x in m.settings["mine"]) for k in ("mute", "blur", "calm", "soften")}
    areas = {k: [x for x in m.found if _area(x) == k] for k in AREAS}
    glance = [(k, _level(xs, f), _level([x for x in xs if x in left], f), [r[0] for r in _group(xs, f)[:3]]) for k, xs in areas.items()]
    low = [x for x in left if x["kind"] != "word" and x.get("strength", 0) == 1]
    about = m.story or {}
    return {"name": m.info["name"], "limits": catalog.PRESETS.get(m.settings["preset"], {"name": "Your own mix of limits"})["name"], "total": p["total"], "keep": p["keep"], "cuts": len(p["cuts"]),
            "goes": _group([x for x in m.found if x["id"] in gone], f), "stays": _group([x for x in left if x not in low], f), "hints": len(low),
            "own": sum(x["way"] == "cut" for x in m.settings["mine"]), "other": other, "lines": len(p.get("covers", [])),
            "glance": glance,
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
    trust = [f"A second look went over {d['reviewed']} moments." if d["reviewed"] else "Only the quick scan has checked the pictures. It can miss scenes and name harmless ones.",
             "" if d["language"].startswith("en") else f"The film is in {tongues.ALL[d['language']]}. Its word list hasn’t been checked by a native speaker." if d["language"] in tongues.SPOKEN else "The film isn’t in English, so spoken words may not have been checked.", "No scan is perfect. This page only says what was found."]
    dots = lambda n: f"<td class=dots><span aria-hidden=true>{'■' * n}{'□' * (5 - n)}</span><small data-raw>{n}/5</small></td>"
    glance = "".join(f'<tr style="--c:{AREAS[k][1]}"><th scope=row class=area>{AREAS[k][0]}</th>{dots(was)}{dots(now_)}<td>{", ".join(f"<span>{e(n)}</span>" for n in names) or "Nothing was found."}</td></tr>' for k, was, now_, names in d["glance"])
    talk = [AREAS[k][2] for k, _, now_, _ in sorted(d["glance"], key=lambda r: -r[2]) if now_ > 1][:4]
    advice = "".join(f'<p>{"<b>" + e(t) + "</b>" if i == 0 else e(t)}</p>' for i, t in enumerate(d["advice"]))
    gaps = "".join(f"<li>At {clock(a)}: about {story.spell(s)}{f', in {n} cuts close together' if n > 1 else ''}</li>" for a, s, n in d["gaps"])
    return languages.page(f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{e(d['name'])}: parent’s summary</title><style>{STYLE}</style></head><body>
<header><div><h1 data-raw>{e(d['name'])}</h1><p class=dim>Parent’s summary by Matinee, {time.strftime('%Y-%m-%d', time.localtime(now))}.</p>
<p><b>{clock(d['keep'])}</b> of {clock(d['total'])} stay, with {pl(d['cuts'], 'cut')}{extra}.</p></div><div class=for><small>Your limits</small><span>{e(d['limits'])}</span></div></header>
<h2>At a glance</h2><table><thead><tr><th scope=col>Kind</th><th scope=col>In the film</th><th scope=col>After your edit</th><th scope=col>Mostly</th></tr></thead><tbody>{glance}</tbody></table>
<p class=dim>More squares mean stronger or more often. Matinee works them out from its scan; nobody has reviewed the film. What it isn’t sure of isn’t counted.</p>
<h2>Before you watch</h2>{f'<div class=note>{advice}</div>' if advice else '<p>Matinee has no advice against it with these limits. That isn’t an approval: it can’t tell what a story is really about.</p>'}
<h2>What stays and may still need a talk</h2>{table(d['stays'], 'Where in the original')}{f"<p class=dim>Left out here: {pl(d['hints'], 'very mild scene')}.</p>" if d['hints'] else ''}
{'<h2>To talk about afterwards</h2><ul>' + ''.join(f'<li>{t}</li>' for t in talk) + '</ul>' if talk else ''}
<h2>What’s removed</h2>{table(d['goes'], 'Where in the original')}
<h2>Biggest gaps</h2>{f'<ul>{gaps}</ul>' if gaps else '<p>No big ones.</p>'}
<h2>How sure is this?</h2><p>{' '.join(f'<span>{e(t)}</span>' for t in trust if t)}</p>
</body></html>""", lang)


def save(m, replace=False, lang="en"):
    film = Path(m.info["path"])
    to = film.with_name(film.stem + " (Matinee summary).html")
    if to.exists() and not replace:
        return {"exists": to.name}
    to.write_text(page(facts(m), lang), "utf8")
    return {"file": str(to)}
