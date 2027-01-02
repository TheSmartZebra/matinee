"""Does the film still make sense after the cuts, and is it the right film for this age at all?

Nothing here changes an edit. It only reads what the scan already knows (words with times, shots, findings, the plan)
and says what a parent may want to know before making the film. Every claim it makes can be checked: it quotes the film.
"""
import functools
import re

import numpy as np

from . import look

# Everyday words say nothing about a story. The film's own counts take care of the rest.
PLAIN = set("""a about above across after again against ago ah all almost alone along already alright also always am an and another any anybody anyone
anything anyway are aren't around as ask asked at away back bad be because been before began behind being believe best better between big both boy bring
but by call called came can can't cannot care case certain certainly change come comes coming could couldn't course cut day days dear did didn't different do
does doesn't doing don't done door down each either else end enough even ever every everybody everyone everything exactly excuse eyes face fact far feel feeling few find fine first
five follow for forget found four friend from front full gave get gets getting girl give given glad go goes going gone gonna good goodbye got gotta great guess had half hand hands happen happened happens hard
has hasn't have haven't having he he'd he'll he's head hear heard hello help her here here's herself hey hi him himself his hm hmm hold home hope hour hours house how however huh hundred hurry i i'd i'll i'm
i've idea if important in inside instead into is isn't it it'd it'll it's its itself just keep kind knew know known knows lady last late later least leave left less let let's lie life like little live long look looked looking looks lot love ma'am made make makes man many matter may maybe me mean means meant men might mind mine minute minutes miss moment money more morning most mother move mr mrs much must my myself name named need never new next nice night no nobody none nor not nothing now of off often oh okay ok old on once one ones only open or other others otherwise ought our out outside over own part pay people perhaps person place please point possible pretty problem put question quite rather ready real really reason remember rest right room round run said same saw say saying says second see seem seems seen sent set seven several shall she she'd she'll she's should shouldn't show side sir sit six so some somebody someone something sometimes somewhere soon sorry sort stand start started stay still stop straight such suppose sure take taken takes taking talk talking tell ten than thank thanks that that'll that's the their them themselves then there there'll there's these they they'd they'll they're they've thing things think thinking this those though thought thousand three through till time times to today together told tomorrow tonight too took top toward tried trouble true trust truth try trying turn turned two uh um under understand until up upon us use used very wait waiting walk want wanted wants was wasn't watch water way we we'd we'll we're we've well went were weren't what what'd what'll what's whatever when where where's wherever whether which while who who'd who's whole whose why will wish with without woman women won't wonder wonderful word work world worry would wouldn't wrong yeah year years yes yesterday yet you you'd you'll you're you've young your yours yourself""".split())
HARSH = {"killing", "torture", "blood", "fighting", "weapons", "monsters", "peril", "screaming", "war", "sex", "nudity", "selfharm", "drugs"}   # not "horror": a spooky mood alone is no reason to advise against a film


_said = (None, None, [])


def lines(data, pause=0.9, most=26):
    global _said   # asked again after every change, and the same until the next scan
    words, cues, out = _said
    if words is not data["words"] or cues is not data.get("cues") or (pause, most) != (0.9, 26):
        out = _lines(data, pause, most)
        if (pause, most) == (0.9, 26):
            _said = data["words"], data.get("cues"), out
    return out


def _lines(data, pause, most):
    """What is said, as [start, end, text]. Written subtitles are better than hearing, where the film has them."""
    clean = lambda t: re.sub(r"\s+", " ", re.sub(r"<[^>]+>|\{[^}]+\}|\([^)]*\)|\[[^\]]*\]|♪|^\s*-", " ", t)).strip()
    cues = [[a, b, clean(t)] for a, b, t in data.get("cues", [])]
    cues = [c for c in cues if c[2]]
    if len(cues) > 30 and sum(len(c[2].split()) for c in cues) > 0.6 * len(data["words"]):
        return cues
    out = []
    for a, b, t, *_ in data["words"]:
        if out and a - out[-1][1] < pause and out[-1][2][-1] not in ".?!" and len(out[-1][2].split()) < most:
            out[-1][1], out[-1][2] = b, out[-1][2] + " " + t
        else:
            out.append([a, b, t])
    return out


def stem(w):
    w = re.sub(r"'s?$", "", w.lower().strip("'-"))
    for end, put in (("ies", "y"), ("ing", ""), ("ed", ""), ("es", ""), ("s", "")):
        if w.endswith(end) and len(w) - len(end) >= 3 and not w.endswith("ss"):
            return w[:-len(end)] + put
    return w


def terms(text):
    """{stem: the word as said, is it a name}. A name has a capital in the middle of a sentence."""
    out = {}
    for m in re.finditer(r"[A-Za-z][A-Za-z'’-]+", text):
        w = m.group().replace("’", "'")
        if w.lower() in PLAIN or stem(w) in PLAIN or len(w) < 3:
            continue
        inside = m.start() > 0 and not re.search(r"[.?!…\"“]\s*$", text[:m.start()])
        out.setdefault(stem(w), (w, w[0].isupper() and inside and not w.isupper()))
    return out


def clock(t):
    t = int(t)
    return f"{t // 3600}:{t // 60 % 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


def holes(plan, f):
    return [(c["a"] / f, c["b"] / f, c) for c in plan["cuts"]]


def inside(x, gone):
    """Share of a line that is cut."""
    return sum(max(0, min(x[1], b) - max(x[0], a)) for a, b, *_ in gone) / max(0.05, x[1] - x[0])


def spell(s):
    return f"{round(s / 60)} minutes" if s >= 100 else "1 minute" if 55 <= s < 66 else f"{max(5, round(s / 5) * 5)} seconds"


def short(t, around=None, most=14):
    w = t.split()
    if len(w) <= most:
        return t
    at = next((i for i, x in enumerate(w) if around and x.lower().startswith(around.lower()[:4])), 0)
    a = max(0, min(at - 4, len(w) - most))
    return ("… " if a else "") + " ".join(w[a:a + most]) + (" …" if a + most < len(w) else "")


def best_line(said):
    """The line in a gap with the most telling words; of equals, the first."""
    told = [(len(terms(x[2])) / (4 + len(x[2].split()) ** 0.5), -i) for i, x in enumerate(said) if len(x[2].split()) >= 4]
    return said[-max(told)[1]] if told else None


NEAR = 12.0   # pieces shorter than this between two cuts don't carry a scene: for the viewer it is one gap


def gaps(plan, f):
    """Cuts as a viewer meets them: [from, to, seconds gone, cuts]. Cuts with only scraps between them count as one."""
    out = []
    for c in plan["cuts"]:
        a, b = c["a"] / f, c["b"] / f
        if out and a - out[-1][1] < NEAR:
            out[-1][1], out[-1][2] = b, out[-1][2] + b - a
            out[-1][3].append(c)
        else:
            out.append([a, b, b - a, [c]])
    return out


WORTH = 45.0     # seconds gone from which a gap is worth a look; less in a short film
MOST = 6         # so many at most; the longest come first


def removed(settings):
    """Is a line free of every word the person doesn't want to meet?"""
    return _free(frozenset({w for w, on in settings["words"].items() if on} | {"custom"}), tuple(settings.get("own_words", [])))


@functools.lru_cache(8)
def _free(kinds, own):
    from .render import hush
    return functools.lru_cache(20000)(lambda text: hush(text, kinds, own) == text)


def cards(data, plan, f, clean=lambda text: True, heard=()):
    """The longest gaps, longest first: when, how much goes, and a line that is lost there."""
    talk, gone = lines(data), holes(plan, f)
    out = []
    for a, b, lost, cuts in gaps(plan, f):
        if lost < min(WORTH, max(20, 0.03 * plan["total"])):
            continue
        said = [x for x in talk if x[0] < b and x[1] > a]
        near = [g for g in gone if g[1] > min(x[0] for x in said) and g[0] < max(x[1] for x in said)] if said else []
        said = [x for x in said if inside(x, near) >= 0.5]
        loud = [w for w in heard if w["start"] < max(x[1] for x in said) and w["end"] > min(x[0] for x in said)] if said else []
        out.append({"a": round(a, 1), "b": round(b, 1), "gone": round(lost, 1), "cuts": [c["id"] for c in cuts], "said": best_line([x for x in said if clean(x[2]) and not any(w["start"] < x[1] and w["end"] > x[0] for w in loud)])})
    return sorted(out, key=lambda x: -x["gone"])[:MOST]


def say(x):
    """One gap in plain words, without its time."""
    n = len(x["cuts"])
    out = f"About {spell(x['gone'])}" + (f", in {n} cuts close together." if n > 1 else ", in one piece.")
    return out + (f" You lose: “{short(x['said'][2])}”" if x["said"] else "")


# --- is it the right film for this age? ---

def measure(data, found, plan, f, wanted, settings, clean=lambda text: True):
    """The numbers behind the advice, all of them about this film and these settings."""
    n, tenth = data["frames"], data["frames"] / 10
    strong, longest = np.zeros(n, bool), {}
    for x in found:
        if x["kind"] == "scene" and x["what"] in HARSH and x["strength"] >= 3 and wanted(x, settings):
            strong[x["a"]:x["b"]] = True
            if x["name"] not in longest or x["b"] - x["a"] > longest[x["name"]]["b"] - longest[x["name"]]["a"]:
                longest[x["name"]] = x
    grim = [x for x in data["found_words"] if x["what"] == "threat"]
    stay, at = [], 0
    for c in plan["cuts"] + [{"a": n, "b": n}]:
        if c["a"] > at:
            stay.append((c["a"] - at) / f)
        at = c["b"]
    half, run = 0.0, 0.0
    for x in sorted(stay, reverse=True):   # half of what stays is in pieces at least this long
        run += x
        half = x
        if run >= sum(stay) / 2:
            break
    hours, goes = plan["total"] / 3600, set(plan.get("gone", ()))
    lost = {x.get("line") for x in found if x["id"] in goes}
    return {"stays": plan["keep"] / plan["total"], "strong": float(strong.mean()), "parts": sum(strong[int(i * tenth):int((i + 1) * tenth)].mean() > 0.02 for i in range(10)),
            "grim": len(grim), "grim_hour": len(grim) / hours, "grim_parts": len({int(x["start"] * f / tenth) for x in grim}), "cuts": len(plan["cuts"]), "cuts_hour": len(plan["cuts"]) / hours, "piece": half, "pieces": len(stay),
            "examples": [(x["name"], x["a"] / f) for x in sorted(longest.values(), key=lambda x: x["a"] - x["b"])[:3]],
            "line": next((x["line"] for x in sorted(grim, key=lambda x: abs(len(x["line"].split()) - 9)) if x["line"] not in lost and clean(x["line"])), "")}


# Set on five films (Big Buck Bunny, Sintel, Tears of Steel, Night of the Living Dead, Spring) and then tried on others.
SHORT = 0.75      # less than this stays: worth saying
STRONG = 0.05     # share of the film with strong scenes this age shouldn't see ...
SPREAD = 5        # ... in at least so many tenths of the film: then it is the film, not a scene
GRIM = (15, 6)    # lines about killing or death an hour, and in how many tenths: then it is what the film is about


UNKNOWN = "Matinee can’t tell what a story is really about. If you don’t know this film, read about it first."


def advice(m, name, settings):
    """(level, heading, sentences). 0: nothing to say, which is no approval. 1: a lot goes. 2: probably not the film for this age.
    `name` is an age, or nothing for a person's own settings."""
    if m["stays"] >= SHORT:
        return 0, "", []
    left = f"{round(m['stays'] * 100)}% of the film stays, in {pl(m['pieces'], 'piece')}"
    scenes = m["strong"] >= STRONG and m["parts"] >= SPREAD
    words = settings["words"].get("threat") and m["grim_hour"] >= GRIM[0] and m["grim_parts"] >= GRIM[1]
    if not (scenes or words):
        return 1, f"A lot is removed for {name}" if name else "A lot is removed with your settings", [f"{left}. It may be hard to follow.", UNKNOWN, "You can still go ahead."]
    out = [f"{left}."]
    if scenes:
        out.append(f"Strong scenes turn up in {m['parts']} of its 10 parts, so it isn’t just one or two moments. For example: " + ", ".join(f"{a[0].lower() + a[1:]} at {clock(t)}" for a, t in m["examples"]) + ".")
    if words:
        out.append(f"Killing or death is mentioned {m['grim']} times, also in calm scenes" + (f" (“{short(m['line'])}”)" if m["line"] else "") + ". Cuts can’t change what the story is about.")
    return 2, f"Probably not the film for {name}" if name else "This film and your settings don’t go well together", [*out, UNKNOWN, "This is a rough guide and can be wrong. You can still go ahead."]


def pl(n, what):
    return f"{n} {what}{'' if n == 1 else 's'}"


def about(data, found, plan, f, wanted, settings, name):
    """What the window shows beside the edit."""
    clean, gone = removed(settings), set(plan["gone"])
    by_hand = [x for x in found if x["kind"] == "word" and x["id"] in gone]
    m = measure(data, found, plan, f, wanted, settings, clean)
    if look.old(data):   # measured on today's scans only; an old one marks far more as strong
        m.update(strong=0.0, grim_hour=0.0)
    level, head, text = advice(m, name, settings)
    return {"level": level, "head": head, "text": text, "gaps": [{"at": x["a"], "text": say(x)} for x in cards(data, plan, f, clean, by_hand)]}
