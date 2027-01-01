"""“Oh my God” can become “oh my”: only the last word is lifted out, and the harmless half stays in the actor's own voice.

Off until it is chosen (settings["phrase_way"] = "half"). Nothing is ever added to what was said."""
import re

import numpy as np

from . import voice
from .media import RATE

# What can stay by itself. Each leaves something people do say.
HALVES = [re.compile(x) for x in (r"((?:oh?|ooh) my|oh?|ooh) (?:god|lord|jesus|christ|hell)", r"(what|who|where|why|how)(?: in)? the hell", r"((?:i )?swear|honest) to god")]


def plain(text):
    return re.sub(r"[^a-z' -]", "", text.lower().replace("’", "'")).strip(" '-")


def _words(text):
    return [q for q in (plain(w) for w in text.split()) if q]


def half(text):
    """How many words of the phrase can stay by themselves ("oh my God": 2), or 0."""
    m = next((m for m in (x.fullmatch(" ".join(_words(text))) for x in HALVES) if m), None)
    return len(m[1].split()) if m else 0


def narrow(lifts, words, settings):
    """Cuts each lift down to the part of its phrase that goes. Adds "half" (how many words stay) and "all" (when the
    whole phrase was said, should the half not do). finish() adds "shown" for the subtitles once it has worked."""
    if settings.get("phrase_way") != "half":
        return lifts
    out = []
    for x in lifts:
        n = half(x["text"]) if x["text"] and x.get("sure", 1) >= 0.5 else 0
        if n:
            said = _words(x["text"])
            near = [w for w in words if x["a"] - 0.1 < (w[0] + w[1]) / 2 < x["b"] + 0.1 and plain(w[2])]
            at = next((i for i in range(len(near) - len(said) + 1) if [plain(w[2]) for w in near[i:i + len(said)]] == said), None)
            if at is not None:
                x = {**x, "a": near[at + n][0], "all": [x["a"], x["b"]], "half": n}
        out.append(x)
    return out


def write(text, x):
    """The subtitle line with what is really heard now. Until the word is gone, nothing is claimed."""
    if not x.get("shown"):
        return text
    said, n, gap = x["text"].split(), x["half"], r"[\W_]+"
    word = lambda w: re.escape(w.strip(" .,!?").replace("’", "'")).replace("'", "['’]")
    return re.sub(r"(?<!\w)(" + gap.join(map(word, said[:n])) + ")" + gap + gap.join(map(word, said[n:])) + r"(?!\w)", r"\1", text, flags=re.I)


def finish(audio, before, i, x, used, state, words, heard, offset):
    """`audio` has the last word lifted out; `before` is how it was from sample i on. Returns the state for the report."""
    x.pop("shown", None)
    if not x.get("half"):
        return state
    if state == "check this one":
        # After "oh my" the listener likes to guess the rest. If the word is as good as silent now, it is gone
        size = lambda y: np.sqrt((y.astype(np.float64) ** 2).mean()) + 1e-9
        p, q = int(max(0, used[0]) * RATE), int(used[1] * RATE)
        if p >= i and q > p and size(audio[p:q]) < 0.07 * size(before[p - i:q - i]):
            state = "removed on the second try"
    if state.startswith("removed"):
        x["shown"] = True
        return state
    # The rest could still be heard: the whole phrase goes
    a, b = (t - offset for t in x["all"])
    for strength in (1, 2):
        audio[i:i + len(before)] = before
        used = voice.lift(audio, [(a, b)], words, strength=strength)[0]
        if not any(h[0] < used[1] + 0.1 and h[1] > used[0] - 0.1 for h in heard(used[0] - 0.9, used[1] + 0.9)):
            return "removed"
    return "check this one"
