"""“My child is scared of…”: one short list of fears, each leading to what can be looked for.

Some fears are kinds that Matinee has always had (catalog.py); ticking them makes that kind strict, whatever its slider
says. The others are looked for here, from what a scan already keeps, so old scans need nothing new. Nothing here runs,
and nothing in a film changes, until a fear is ticked.

Ghosts, drowning, thunderstorms and the sight of a hurt animal were tried and left out of this list: the picture model sees
them in any dark or blurred shot, and the sound model takes the rumble of a train for thunder. A fear marked `rough` misses a good part or brings up harmless scenes, and
the window says so.
"""
import re

import numpy as np

from . import flash, media, models, scan

# id: name, what it covers, kinds of catalog.py it stands for and how strict to be with each, rough help?
FEARS = {
    "spiders": ("Spiders", "Spiders and big webs", {}, False),
    "snakes": ("Snakes", "Snakes of every kind", {}, False),
    "insects": ("Insects", "Beetles, swarms, cockroaches", {}, True),
    "clowns": ("Clowns", "Clowns, creepy or not", {}, False),
    "monsters": ("Monsters", "Monsters, zombies, dangerous beasts", {"monsters": 2}, True),
    "bones": ("Skeletons and skulls", "Skeletons, skulls, graves", {"skulls": 2}, True),
    "fire": ("Fire", "Flames, burning houses, lava", {}, True),
    "dark": ("The dark", "Ten seconds or more of near darkness", {}, True),
    "loud": ("Sudden loud noises", "Bangs and stings. These are softened, not cut", {"loud": 3}, False),
    "needles": ("Needles and operations", "Injections, operations", {"medical": 3}, True),
    "blood": ("Blood", "Blood and wounds", {"blood": 2}, True),
    "loss": ("A parent or loved one dying", "Only what is said: “your mother is dead”", {}, True),
    "animal": ("An animal dying", "Only what is said: “the dog died”", {}, True),
    "lost": ("Being lost or left alone", "Only what is said: “where is my mommy”", {}, True),
}

# What to look for, what it is easily taken for, and from what chance on it counts
PICTURES = {
    "spiders": (["a spider", "a spider close up", "a big hairy tarantula", "a spider in its web", "a huge spider web"],
                ["an insect", "a crab", "a snake", "a furry animal curled up", "tree branches", "stars in the night sky", "roots and branches", "an eye close up", "fog", "blurred lights"], 0.6),
    "snakes": (["a snake", "a cobra rearing up", "a coiled snake", "a snake with its tongue out"],
               ["a rope", "a lizard", "a worm", "a spider", "a dragon", "a tree root", "a log on the grass", "a monkey", "a peacock", "a person lying on the ground"], 0.6),
    "insects": (["an insect close up", "a swarm of insects", "a cockroach"],
                ["a spider", "a snake", "a bird", "a flower", "cartoon monsters", "bamboo leaves", "stars in the night sky"], 0.7),
    "clowns": (["a clown", "a creepy clown", "a clown with a red nose"],
               ["a person wearing makeup", "a cartoon character", "a person with a hat", "a face in the dark", "a circus tent", "a party"], 0.7),
    "fire": (["flames", "a big fire with flames", "a burning building", "a person on fire"],
             ["a sunset", "a light bulb", "a candle on a table", "fireworks", "a red light", "smoke", "steam from a train", "fog", "stars in the night sky", "blurred lights", "a cloudy sky", "an orange wall"], 0.7),
}

_KIN = r"(?:mother|mommy|mummy|mom|mum|mama|father|daddy|dad|papa|parents|brother|sister|grandma|grandpa|grandmother|grandfather|wife|husband|son|daughter|baby|family)"
_GONE = r"(?:dead(?! (?:tired|set|serious|right|wrong|sure|against))|dying(?! (?:to|for))|died|killed|murdered|passed away|drowned|no longer with us|no more)"
_PET = r"(?:dog|puppy|cat|kitten|horse|pony|rabbit|bunny|bird|hamster|calf|lamb|fawn|deer|elephant|dragon|wolf|fox|bear|pig|cow|fish)"
SAID = {
    "animal": [rf"\b(?:my|your|his|her|our|their|the|that|this|poor) {_PET}(?:'s| is| was| has| had| just| been)* {_GONE}\b",
               rf"\b(?:shot|killed|kill|shoot|drowned|put down) (?:my|your|his|her|our|their|the|that|this) {_PET}\b"],
    "loss": [rf"\b(?:my|your|his|her|our|their) {_KIN}(?:'s| is| was| were| are| has| have| had| just| both| all| been)* {_GONE}\b",
             rf"\b(?:my|your|his|her|our|their) {_KIN}'s (?:death|funeral|grave)\b",
             rf"\b(?:killed|murdered|buried) (?:my|your|his|her|our|their) {_KIN}\b",
             rf"\blost (?:both )?(?:my|your|his|her|our|their|both) (?:own )?{_KIN}\b(?!')",
             rf"\b(?:when|since|after|before) (?:my|your|his|her|our|their) {_KIN} (?:died|was killed|passed)\b",
             rf"\b{_KIN},? (?:please )?(?:don't|do not) (?:die|leave me)\b", r"\b(?:don't|do not) (?:you )?die\b", r"\bplease (?:don't|do not) (?:leave me|go)\b"],
    "lost": [rf"\bwhere(?:'s| is| are) (?:my|your|his|her|our) (?:mother|mommy|mummy|mom|mum|mama|father|daddy|dad|papa|parents|family|little (?:boy|girl))\b",
             r"\bi want (?:my )?(?:mother|mommy|mummy|mom|mum|mama|daddy|dad|papa)\b", r"\bi want to go home\b",
             r"\b(?:i'm|i am|we're|we are|he's|she's|they're) (?:all )?lost\b(?! (?:in thought|for words|without))", r"\b(?:don't|do not) leave me\b", r"\b(?:left|leave|leaving) me (?:here )?(?:all )?alone\b",
             r"\b(?:can't|cannot|couldn't) find (?:my|your|his|her|our|their) (?:mother|mommy|mummy|mom|mum|mama|father|daddy|dad|papa|parents|son|daughter|child|baby)\b",
             r"\b(?:missing|lost) (?:child|boy|girl|children)\b", r"\bwe got separated\b", r"\bi'm all alone\b"],
}
SAFE = re.compile(r"\bleave me alone\b(?! (?:here|in|with))|\bwhere(?:'s| is| are) your (?:mother|father|parents) from\b", re.I)
_HEARD = {k: re.compile("|".join(v), re.I) for k, v in SAID.items()}

NIGHT, GLOW = 2.0, 0.06   # a picture is near darkness below this brightness (cd/m2), with less than this part of it lit
LONG = 10                 # seconds


def limit(what, settings):
    """How strict to be with a kind of catalog.py: its slider, or a ticked fear if that is stricter."""
    return max([settings["scenes"].get(what, 0)] + [FEARS[x][2].get(what, 0) for x in settings.get("fears", []) if x in FEARS])


def _toward(texts):
    v = np.array([models.read([t, f"a photo of {t}", f"a movie scene showing {t}"]).mean(0) for t in texts])
    return v / np.linalg.norm(v, axis=1, keepdims=True)


def chances(vecs, fear):
    yes, no, _ = PICTURES[fear]
    rest = np.maximum((vecs @ _toward(scan.NEUTRAL).T).max(1), (vecs @ _toward(no).T).max(1))
    return 1 / (1 + np.exp(-110 * ((vecs @ _toward(yes).T).max(1) - rest) + 0.4))


def _stretch(shots, every, f, stills, frames):
    """The shots around the marked pictures; inside a long shot just the part around them."""
    starts, out = np.array([s[0] for s in shots]), []
    for s in stills:
        at = min(int(s) * every, frames - 1)
        a, b = shots[max(0, int(np.searchsorted(starts, at, "right")) - 1)]
        if (b - a) / f > 8:
            a, b = max(a, int(at - 1.2 * f)), min(b, int(at + 1.2 * f))
        if out and a <= out[-1][1] + f:
            out[-1][1] = max(b, out[-1][1])
        else:
            out.append([int(a), int(b)])
    return out


def darkness(keep, every, vecs, transfer):
    """Long stretches of near darkness, in stills [first, after the last]. Black bars don't count, and neither do titles."""
    keep = keep[::every]
    lit = flash.light(transfer)[keep] @ np.array([.2126, .7152, .0722], np.float32)
    used = np.percentile(lit, 99, axis=0) > 1
    if not used.any():
        return []
    lit = lit[:, used]
    n = min(len(lit), len(vecs))
    titles = (vecs[:n] @ _toward(["text on a black background", "film credits", "a black screen", "a title card"]).T).max(1) > (vecs[:n] @ _toward(["a dark room", "a person in the dark", "a forest at night", "a dark cave", "a dark street at night", "a night sky"]).T).max(1)
    dark = (lit[:n].mean(1) < NIGHT) & ((lit[:n] > 12).mean(1) < GLOW) & ~titles
    dark = np.convolve(dark, np.ones(9) / 9, "same") > 0.6   # one lighter picture doesn't end it
    edge = np.flatnonzero(np.diff(np.concatenate([[0], dark.astype(np.int8), [0]])))
    return [(int(a), int(b)) for a, b in zip(edge[::2], edge[1::2])]


def said(words, cues, fear):
    """Places where it is talked about: [[start, end, the words]], heard or from the subtitles."""
    runs, out = [], []
    for w in words:
        if runs and w[0] - runs[-1][-1][1] < 1.2:
            runs[-1].append(w)
        else:
            runs.append([w])
    for c0, c1, raw in cues:
        t = re.sub(r"<[^>]+>|\{[^}]+\}|\([^)]*\)|\[[^\]]*\]|♪", " ", raw).split()
        runs.append([[c0, c1, x] for x in t])
    for run in runs:
        text, at = "", []
        for w in run:
            at.append(len(text))
            t = re.sub(r"[^\w' ]", "", re.sub(r"[-–—]", " ", w[2].replace("’", "'"))).strip()
            text += t + " " if t else ""
        safe = [m.span() for m in SAFE.finditer(text)]
        for m in _HEARD[fear].finditer(text):
            if any(a <= m.start() and m.end() <= b for a, b in safe):
                continue
            i, j = (int(np.searchsorted(at, k, "right")) - 1 for k in (m.start(), m.end() - 1))
            out.append([run[i][0], run[j][1], m.group()])
    out.sort()
    once = []
    for x in out:   # heard and written is one place
        if once and x[0] <= once[-1][1] + 1.5:
            once[-1][1] = max(x[1], once[-1][1])
        else:
            once.append(list(x))
    return once


def find(folder, info, data, on):
    """Findings for the ticked fears that are looked for here, in the form plan.findings() makes."""
    on = [x for x in on if x in FEARS and not FEARS[x][2]]
    if not on:
        return []
    f, every, out = float(media.fps(info)), data["every"], []
    vecs = np.load(folder / "scores.npz")["vecs"].astype(np.float32)

    def add(fear, a, b, note, by, sure):
        out.append({"kind": "scene", "what": "fear:" + fear, "strength": 3, "a": int(a), "b": int(b), "note": note, "by": by, "sure": round(float(sure), 2)})
    for fear in on:
        if fear in PICTURES:
            p, least = chances(vecs, fear), PICTURES[fear][2]
            over = p > least
            if fear != "insects":   # one odd picture isn't enough, unless the model is very sure of it
                over &= (np.convolve(over, np.ones(5), "same") >= 2) | (p >= 0.9)
            for a, b in _stretch(data["shots"], every, f, np.flatnonzero(over), data["frames"]):
                add(fear, a, b, "", "quick look", p[a // every:b // every + 1].max())
        if fear == "dark":
            for a, b in darkness(np.load(folder / "keep.npy", mmap_mode="r"), every, vecs, flash.transfer(info)):
                if (b - a) * every / f >= LONG:
                    add(fear, a * every, b * every, f"Nearly dark for {(b - a) * every / f:.0f} seconds", "measured", 0.9)
        if fear in SAID:
            for a, b, text in said(data["words"], data["cues"], fear):
                add(fear, (a - 0.3) * f, (b + 0.3) * f, f"“{text}”", "heard", 0.6)
    return out


def listed():
    """For the window."""
    return {k: {"name": n, "hint": h, "rough": rough, "kinds": list(c)} for k, (n, h, c, rough) in FEARS.items()}
