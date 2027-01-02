"""Watches and listens to a movie once and writes down everything it finds, so changing a setting later is instant."""
import json
import os
import re
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

from . import catalog, flash, media, models, reader, tongues
from .look import MODEL, SURE, chance, floor

TINY = (27, 48)
KEEP = (9, 16)   # a thumbnail of every frame is kept, to choose cut points nobody can see


Stopped = media.Stopped


class Folder:
    """What Matinee knows about one movie."""
    def __init__(self, path):
        self.dir = Path(path)
        self.dir.mkdir(parents=True, exist_ok=True)

    def __truediv__(self, name):
        return self.dir / name

    def read(self, name, default=None):
        try:
            return json.loads((self.dir / name).read_text("utf8"))
        except (OSError, ValueError):
            return default

    def write(self, name, data):
        tmp = self.dir / (name + ".part")
        tmp.write_text(json.dumps(data, ensure_ascii=True), "utf8")
        tmp.replace(self.dir / name)

    def write_all(self, files):
        """Several files, {name: content}: none is touched before all of them have found room on the disk."""
        try:
            for n, x in files.items():
                (self.dir / (n + ".part")).write_text(json.dumps(x, ensure_ascii=True), "utf8")
        except BaseException:
            for n in files:
                (self.dir / (n + ".part")).unlink(missing_ok=True)
            raise
        for n in files:
            (self.dir / (n + ".part")).replace(self.dir / n)


# --- reading the file ---

def _part(info):
    """For a try of ten minutes: how to read just those, in pictures on the whole film's grid and in sound."""
    if "first" not in info:
        return [], "", ""
    f, a = media.fps(info), info["first"]
    k, n = max(0, a - 100), round(info["duration"] * f)   # a little early, then counted, as in render.frames()
    return (["-ss", f"{float(k / f):.6f}", "-t", f"{float((a - k + n) / f) + 2:.3f}"], f",trim=start_frame={a - k}:end_frame={a - k + n},setpts=PTS-STARTPTS",
            f",atrim=start={float((a - k) / f):.6f}:duration={float(n / f):.6f},asetpts=PTS-STARTPTS")


def _pictures(folder, info, tick, stop, seen=lambda x, last: None, way=None):
    """One pass over the film: tiny frames for shot finding (each batch goes to `seen`), two stills a second, and a light
    copy to play in the window."""
    f = media.fps(info)
    was = os.stat(info["path"])
    every = max(1, round(float(f) / 2))
    shutil.rmtree(folder / "stills", ignore_errors=True)
    (folder / "stills").mkdir(exist_ok=True)
    seek, pics, heard = _part(info)
    chip, graph, encoder = reader.graph(info, way, pics, every, TINY)
    sound = ["-map", f"0:{info['aindex']}", "-af", "aresample=async=1:first_pts=0" + heard, "-ac", "2", "-c:a", "aac", "-b:a", "160k"] if info["aindex"] is not None else []
    err = open(folder / "decode.log", "wb")
    p = media.popen([media.tool("ffmpeg"), "-nostdin", "-v", "error", "-y", *chip, *seek, "-i", info["path"], "-filter_complex", graph,
                     "-map", "[tiny]", "-f", "rawvideo", "-", "-map", "[still]", "-fps_mode", "passthrough", "-q:v", "4", "-start_number", "0", folder / "stills/%06d.jpg",
                     "-map", "[p]", "-c:v", *encoder, "-bf", "0", "-g", str(int(float(f) * 2)), *sound, "-movflags", "+faststart", folder / "proxy.mp4"],
                    stdout=-1, stderr=err)
    size, n, guess = TINY[0] * TINY[1] * 3, 0, max(1, info["duration"] * float(f))
    try:
        with open(folder / "tiny.raw", "wb", buffering=0) as out:
            while True:
                b = p.stdout.read(size * 64)
                got = len(b) // size
                if not got:
                    break
                out.write(b[:got * size])
                n += got
                seen(np.frombuffer(b, np.uint8, got * size).reshape(got, *TINY, 3), False)
                tick(min(1, n / guess))
                if stop():
                    raise Stopped()
        said = p.wait(), (folder / "decode.log").read_text("utf8", "replace")
        if way and (said[0] or n < guess * 0.98):
            raise reader.Failed(said[1][-300:])
        if said[0] or not n:
            raise RuntimeError("The film couldn't be read. " + said[1][-300:])
        try:
            now = os.stat(info["path"])
        except OSError:
            now = None
        if not now or (now.st_size, now.st_mtime_ns) != (was.st_size, was.st_mtime_ns) or "Input/output error" in said[1]:
            raise RuntimeError("The film couldn't be read to its end: its file went away or changed meanwhile. Is the disk or the network it is on still connected?")
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
        p.stdout.close()
        err.close()
    seen(np.empty((0, *TINY, 3), np.uint8), True)
    return n, every


def _sound(folder, info):
    a = next(s for s in info["audio"] if s["index"] == info["aindex"])
    # Talking sits in the centre channel of surround sound; leaning on it makes words clearer.
    mono = "pan=mono|c0=0.7*FC+0.25*FL+0.25*FR" if a["channels"] >= 5 else "aformat=channel_layouts=mono"
    seek, _, heard = _part(info)
    even = "aresample=async=1:first_pts=0" + heard
    media.run([media.tool("ffmpeg"), "-nostdin", "-v", "error", "-y", *seek, "-i", info["path"],
               "-map", f"0:{info['aindex']}", "-af", f"{even},{mono}", "-ar", "16000", "-f", "f32le", folder / "voice.raw",
               "-map", f"0:{info['aindex']}", "-af", f"{even},aformat=channel_layouts=mono", "-ar", "16000", "-f", "f32le", folder / "mono.raw"])


TEXT = ("subrip", "ass", "ssa", "mov_text", "webvtt", "text")   # subtitles that are letters, not pictures


def parse_srt(text):
    out = []
    stamp = r"(\d+):(\d+):(\d+)[,.](\d+)"
    for block in re.split(r"\n\s*\n", text.replace("\r", "").replace("\ufeff", "")):
        m = re.search(stamp + r"\s*-->\s*" + stamp + r"[^\n]*\n(.*)", block, re.S)
        if m:
            t = [int(x) for x in m.groups()[:8]]
            say = lambda q: q[0] * 3600 + q[1] * 60 + q[2] + q[3] / 1000
            out.append([say(t[:4]), say(t[4:]), m.group(9).strip()])
    return out


def own_subtitles(info, language):
    """Subtitles in the film's own language, Spanish or French: inside the film, else a file beside it."""
    codes = tongues.CODES[language]
    here = lambda s: s["language"].lower().split("-")[0] in codes
    text = sorted((s for s in info["subs"] if s["codec"] in TEXT and here(s)), key=lambda s: (bool(s["forced"]), "sdh" not in s["title"].lower()))
    if text:
        try:
            return parse_srt(media.run([media.tool("ffmpeg"), "-nostdin", "-v", "error", "-i", info["path"], "-map", f"0:{text[0]['index']}", "-f", "srt", "-"]).decode("utf8", "replace"))
        except RuntimeError:
            pass
    p = Path(info["path"])
    for f in sorted(p.parent.glob("*.srt")):
        if f.stem.startswith(p.stem + ".") and re.split(r"[.\-_]", f.stem[len(p.stem) + 1:].lower())[0] in codes:
            return parse_srt(f.read_text("utf8", "replace"))
    return []


def tracks(data):
    """The subtitles to keep and to check: [(lines, language)]. The film's own language comes first, it fits what is said."""
    return [x for x in ((data.get("own_cues", []), data["language"]), (data["cues"], data.get("cues_in", "en"))) if x[0]]


def lines(data):
    return data["cues"] + data.get("own_cues", [])


def subtitles(folder, info):
    """The best text subtitles: English inside the film, else a file beside it."""
    text = [s for s in info["subs"] if s["codec"] in TEXT]
    text.sort(key=lambda s: (s["language"] not in ("eng", "en"), bool(s["forced"]), "sdh" not in s["title"].lower()))
    if text and text[0]["language"] in ("eng", "en", "", "und"):
        try:
            return parse_srt(media.run([media.tool("ffmpeg"), "-nostdin", "-v", "error", "-i", info["path"], "-map", f"0:{text[0]['index']}", "-f", "srt", "-"]).decode("utf8", "replace"))
        except RuntimeError:
            pass
    p = Path(info["path"])
    for f in sorted(p.parent.glob("*.srt")):
        if f.stem == p.stem or f.stem.startswith(p.stem + ".en"):
            return parse_srt(f.read_text("utf8", "replace"))
    return []


# --- words ---

def match(words, custom=(), listed=True, language="en"):
    """Finds listed words and phrases in a run of timed words. Returns [{what, first, last, text}]. Languages without a list of their own get the English one."""
    out, a = [], 0
    for i in range(1, len(words) + 1):   # a phrase must be said in one breath
        if i == len(words) or words[i][0] - words[i - 1][1] > 1.2:
            out += [{**h, "first": h["first"] + a, "last": h["last"] + a} for h in _match(words[a:i], custom, listed, language)]
            a = i
    return sorted(out, key=lambda h: h["first"])


def _plain(raw, alone):
    """One spoken or written word, ready for matching. Censored spellings keep their marks."""
    raw = raw.replace("’", "'").replace("‘", "'")
    t = re.sub(r"[^\w'*@#$! -]", "", raw)
    t = re.sub(r"!+(?!\w)", "", t).strip()
    t = re.sub(r"(?<=\w{3})-+$", "", t)
    m = re.fullmatch(r"([*_])(.*\w.*)\1", t)   # *damn* and _damn_ are emphasis
    t = m.group(2) if m else t
    if not re.search(r"\w|\*{2}", t):
        return ""
    name = re.fullmatch(r"\W*(god|lord|jesus|christ)([,!]).*", raw, re.I)
    if name and name[1].lower() == "god" and name[2] == "!" and alone:
        return "god!"
    return t + "," if name else t   # "Jesus, is that you" is not "Jesus is"


def _match(words, custom, listed, language):
    text, spans, ended = "", [], True
    for w in words:
        t = _plain(w[2], ended)
        ended = bool(re.search(r"[.!?…]\W*$", w[2])) or (ended and not t)
        if text and t:
            text += " "
        spans.append((len(text), len(text) + len(t)))
        text += t
    kinds, innocent = catalog.compiled(custom, listed), catalog.INNOCENT_RE
    if language in tongues.SPOKEN and listed:
        kinds, innocent = tongues.compiled(language)
        kinds = catalog.compiled(custom, False) + kinds
    safe = [m.span() for m in innocent.finditer(text)]
    taken, out = [], []
    for what, rx in kinds:
        for m in rx.finditer(text):
            a, b = m.span()
            if a == b or any(a < y and b > x for x, y in taken) or (what != "custom" and any(x <= a and b <= y for x, y in safe)):
                continue
            hit = [i for i, (x, y) in enumerate(spans) if x < b and y > a]
            if not hit:
                continue
            taken.append((a, b))
            out.append({"what": what, "first": hit[0], "last": hit[-1], "text": m.group().strip()})
    return out


def line_of(words, i, j):
    a, b = i, j
    while a > 0 and i - a < 9 and words[a][0] - words[a - 1][1] < 0.8:
        a -= 1
    while b < len(words) - 1 and b - j < 9 and words[b + 1][0] - words[b][1] < 0.8:
        b += 1
    return " ".join(w[2] for w in words[a:b + 1])


def _alike(a, b):
    a, b = (re.sub(r"[^\w*]", "", x.lower()) for x in (a, b))
    return a == b or SequenceMatcher(None, a, b).ratio() > 0.6


def find_words(words, cues, custom=(), voice=None, language="en", listed=True, tick=lambda f: None, more=()):
    """Listed words from what was heard, double-checked against the subtitles. With `listed` off, only the user's own.
    `cues` are checked as English; `more` are further subtitles with their language: [(lines, language)]."""
    out = [{"kind": "word", "what": h["what"], "text": h["text"], "start": words[h["first"]][0], "end": words[h["last"]][1],
            "line": line_of(words, h["first"], h["last"]), "sure": min(w[3] for w in words[h["first"]:h["last"] + 1])} for h in match(words, custom, listed, language)]
    sheets = [*more, *([(cues, "en")] if cues else [])]
    for k, (lines_, tongue) in enumerate(sheets):
        out = _written(out, lines_, tongue, custom, voice, language, listed, lambda f: tick((k + f) / len(sheets)))
    return sorted(out, key=lambda o: o["start"])


def _written(out, cues, tongue, custom, voice, language, listed, tick):
    """Adds what the subtitles say and the ear missed."""
    written = []
    for c0, c1, raw in cues:
        raw = re.sub(r"<[^>]+>|\{[^}]+\}|\([^)]*\)|\[[^\]]*\]|♪", " ", raw)
        said = re.sub(r"(?m)^\s*-?\s*[A-Z][A-Z .'\d]+:", " ", raw).split()   # DICK: is who speaks, not what is said
        total = sum(len(s) + 1 for s in said)
        for h in match([[0, 0, s, 1] for s in said], custom, listed, tongue):
            p, q = (sum(len(s) + 1 for s in said[:k]) / total for k in (h["first"], h["last"] + 1))
            written.append({**h, "cue": (c0, c1), "said": said, "a": c0 + p * (c1 - c0), "b": c0 + q * (c1 - c0)})
    # Each written word belongs to one heard word at most: the nearest pairs first
    pairs = sorted((abs((w["a"] + w["b"]) / 2 - (o["start"] + o["end"]) / 2) + (0 if _alike(w["text"], o["text"]) else 0.8), i, j)
                   for i, w in enumerate(written) for j, o in _near(out, w["cue"][0] - 1, w["cue"][1] + 1) if o["what"] == w["what"])
    done, used = set(), set()
    for cost, i, j in pairs:
        if i not in done and j not in used and (cost < 1.5 or _alike(written[i]["text"], out[j]["text"])):
            done.add(i)
            used.add(j)
    def again(w):   # listen again, knowing what the line should be
        a, b = max(0, w["cue"][0] - 0.6), w["cue"][1] + 0.8
        return models.words(np.array(voice[int(a * 16000):int(b * 16000)]), language, " ".join(w["said"]), offset=a)
    open_ = [w for i, w in enumerate(written) if i not in done]
    more = models.several(again, open_, tick) if voice is not None and open_ else [None] * len(open_)
    for w, second in zip(open_, more):
        f = None
        if second:
            for g in match(second, custom, listed, language):
                x, y = second[g["first"]][0], second[g["last"]][1]
                if g["what"] == w["what"] and not any(o["what"] == g["what"] and o["start"] < y and o["end"] > x for o in out):
                    f = (x, y, 0.7)
                    break
        f = f or (w["a"] - 0.15, w["b"] + 0.15, 0.35)
        out.append({"kind": "word", "what": w["what"], "text": w["text"], "start": round(max(0, f[0]), 3), "end": round(f[1], 3), "line": " ".join(w["said"]), "sure": f[2], "by": "subtitles"})
    return out


def _near(out, a, b):
    return [(j, o) for j, o in enumerate(out) if o["end"] > a and o["start"] < b]


# --- pictures and sounds ---

def shots_from(p, n):
    """Shots as [first, after-last] frames, from the cut chances."""
    peak = [i for i in range(1, n - 1) if p[i] >= 0.35 and p[i] == p[max(0, i - 5):i + 6].max()]
    marks, last = [0], 0
    for i in peak:
        if i + 1 - last >= 4:
            marks.append(i + 1)
            last = i + 1
    return [[a, b] for a, b in zip(marks, marks[1:] + [n]) if b > a]


def refine(marks, keep):
    """Slides each boundary to the frame with the biggest change, so a cut never leaves one stray frame behind."""
    out = [marks[0][0]]
    for a, _ in marks[1:]:
        lo, hi = max(out[-1] + 2, a - 3), min(len(keep) - 1, a + 3)
        if hi <= lo:
            continue
        k = np.array(keep[lo - 1:hi + 1], np.int16)
        d = np.abs(np.diff(k, axis=0)).mean(axis=(1, 2, 3))
        out.append(int(lo + np.argmax(d)) if d.max() > 2.5 * np.median(d) + 2 else a)
    out = sorted(set(out))
    return [[a, b] for a, b in zip(out, out[1:] + [len(keep)])]


def beats(shots, f, longest=8.0):
    """Groups shots into short stretches (about 8 s) that are looked at together."""
    out = []
    for a, b in shots:
        while (b - a) / f > longest * 1.5:
            out.append([a, a + int(longest * f)])
            a += int(longest * f)
        if out and (b - out[-1][0]) / f <= longest and out[-1][1] == a:
            out[-1][1] = b
        else:
            out.append([a, b])
    return out


NEUTRAL = ["two people talking", "a close-up of a person's face", "an empty room", "a landscape", "a city street", "a black screen", "text on a plain background",
           "a person walking", "people sitting at a table", "the sky", "a scene from a movie", "a group of people standing", "a cartoon character", "an object on a table"]
# What films are full of. A kind has to stand out against all of it together: with a handful of pictures to compare with, any
# face, desk or machine was nearest to something bad.
ORDINARY = [
    "a man in a suit talking", "a woman talking to someone", "a close-up of a man's face", "a close-up of a woman's face", "a person listening",
    "a person looking to the side", "a person looking down", "a worried person", "a person smiling", "people laughing", "a child playing", "an old man",
    "a family at home", "people eating dinner", "a person cooking in a kitchen", "a person reading a book", "a person writing",
    "a person typing at a keyboard", "a person watching television", "an office with people working", "a meeting around a table", "a classroom",
    "a crowd of people watching", "reporters with cameras", "a man giving a speech", "a soldier in uniform standing", "a police officer standing",
    "a doctor in a white coat", "workers in a factory", "a mechanic repairing a machine", "an instrument panel with switches",
    "a control room with consoles", "a man wearing a headset", "a computer screen with numbers", "a television screen", "a clock on a wall",
    "papers on a desk", "a hand holding a pen", "a hand pressing a button", "a close-up of hands", "a person holding a small object",
    "a person holding a cup", "a person talking on a telephone", "a person getting dressed", "a person walking down a hallway",
    "a person opening a door", "a person climbing stairs", "a person sitting in a chair", "a person sitting alone", "a person lying in bed",
    "a person sleeping", "a person driving a car", "people inside a car", "cars on a road", "a train", "a ship at sea", "an airplane in the sky",
    "a helicopter", "a rocket on a launch pad", "a rocket launch with smoke", "a spacecraft in space", "an astronaut in a spacesuit", "the moon",
    "the earth seen from space", "stars in the night sky", "clouds", "the ocean", "a river", "a forest", "a mountain", "a desert", "snow on the ground",
    "rain on a window", "a field of grass", "a garden with flowers", "a farm", "horses", "a dog", "a cat", "a bird", "fish under water",
    "a house from outside", "a large building", "a city at night", "a church", "a wedding", "a funeral", "people dancing at a party",
    "a band playing music", "a singer on a stage", "a theater audience", "a sports game", "a person running", "a person riding a horse",
    "a person swimming", "a living room", "a bedroom", "a kitchen", "a bathroom", "a dark room", "a dark hallway", "a silhouette of a person",
    "a blurry picture", "a fast moving blurry shot", "a bright light", "a fire in a fireplace", "smoke or steam", "pipes and metal machinery",
    "wires and cables", "a pile of small objects", "tools on a workbench", "food on a plate", "bottles on a shelf", "a painting on a wall",
    "a photograph of a person", "a statue", "an old black and white film still", "a title card with text", "film credits", "a map", "a flag",
    "a cartoon animal walking", "cartoon characters talking", "a toy", "a doll", "a person in a costume", "a person wearing a hat",
    "a person wearing glasses", "a man with a beard", "a sweaty face", "a dirty face", "a person with a wet face", "two men arguing",
    "two people standing close together", "a person hugging a child", "a person carrying a box", "a person looking through a window",
    "a person looking through a telescope"]
NOT_QUITE = {"kissing": ["two people standing close together talking"], "nudity": ["a person wearing clothes", "a bald man", "a person's hand"], "sex": ["people sitting on a couch"], "passion": ["a person sleeping alone in bed"],
             "blood": ["a red object", "a person with a dirty face"], "smoking": ["fog", "a person eating"], "alcohol": ["a glass of water", "a restaurant table with food"],
             "monsters": ["an ordinary animal", "a statue"], "medical": ["a person holding a pen"], "drugs": ["a blurry picture", "a person looking down"]}


# Pictures the kinds about bodies are taken for. A picture nearer to these, or to UNSURE, counts for less and is
# marked as unsure: of 63 nudes found in art none is, of 28 harmless photos 13.
_SEAT = ["a man lying back in a seat", "an astronaut in a spacesuit", "an astronaut inside a spacecraft cabin", "a pilot in a cockpit wearing a headset", "a person wearing a helmet", "a patient in a hospital bed"]
_SPORT = ["men wrestling in a sports match", "a boxer in a boxing ring", "an athlete exercising", "a dancer on a stage", "people swimming in a pool"]
_SHIRT = ["a man in a white undershirt", "a man in a sleeveless shirt", "a man in a t-shirt"]
_FACE = ["a close-up of a man's face in the dark", "a bald head", "a baby", "a statue", "a mother holding a baby", "two people talking close together"]
_ALONE = ["a person looking in a mirror", "two people dancing"]
MISTAKEN = {"nudity": _SEAT + _SPORT + _SHIRT + _FACE + ["a person in a nightgown", "a person sitting on a bed talking"], "sex": _SEAT + _SPORT + _SHIRT + _FACE,
            "passion": _SEAT[1:] + _SPORT + _SHIRT[1:2] + _FACE + _ALONE + ["a person's arm"], "kissing": _SEAT + _SPORT + _FACE + _ALONE, "affection": _SEAT + _SPORT + _FACE, "revealing": _SEAT + _FACE[:-1]}
UNSURE = _SEAT[:1] + _SHIRT + ["a person asleep under a blanket", "a sick man resting in bed", "a close-up of a sweaty face"]
# Men's bare chests are not nudity to most: nearer to these makes it unsure. None of 63 nudes found in art was.
BARE = ["a man with a bare chest", "a shirtless man", "a doctor examining a man's bare chest"]
# A sound that fits makes these sure, as a second picture does.
SIGNS = {"fighting": ["Slap, smack", "Whack, thwack", "Smash, crash", "Grunt", "Gunshot, gunfire", "Screaming"],
         "killing": ["Gunshot, gunfire", "Machine gun", "Screaming", "Groan", "Whack, thwack", "Wail, moan"]}
# Wordings so wide that they fit many dim or busy pictures. Undressing counts only as far as the picture is nearly as close to
# the other wordings of its kind; drugs seen by these alone are marked as unsure.
VAGUE = {"passion": ["a person undressing"], "drugs": ["a person using drugs", "a person snorting powder"]}
NEARLY = 0.03
# Offices, control rooms and machines: nearer to these than to the kind itself counts for less. Drinks and weapons really are there.
PLAIN = ["an instrument panel with switches", "a control room with consoles", "men in white shirts and ties", "papers on a desk", "people sitting at a table in a meeting",
         "a person talking on a telephone", "a man wearing a headset", "a television screen"]
NOT_PLAIN = {"alcohol", "weapons"}
TWICE = {"kissing", "passion"}   # a second picture of the same stretch must come close too; no marked scene was lost by it
WORDING = 4   # raise it when the descriptions change: older scans are then judged again from what they kept, without the film


def look(path):
    from PIL import Image
    return models.see(np.asarray(Image.open(path).convert("RGB").resize((224, 224), Image.BILINEAR))[None])[0].astype(np.float32)


def _soft(x, k=50):
    """Between the mean and the highest of each row: many fair matches count as much as one good one."""
    top = x.max(1, keepdims=True)
    return top[:, 0] + np.log(np.exp((x - top) * k).mean(1)) / k


def picture_scores(vecs, custom=(), doubts=None):
    """Chance per still and category. `custom` are the user's own descriptions, such as "clowns". `doubts`, a dict, gets the
    lower chance of the kinds that are easily mistaken."""
    ids = [c for c in catalog.SCENES if catalog.SCENES[c][3]]
    # Averaging the wording of each idea makes the match steadier
    ways = lambda t: [t, f"a photo of {t}", f"a movie scene showing {t}"]
    models.read([w for t in NEUTRAL + ORDINARY + sum(NOT_QUITE.values(), []) + sum(MISTAKEN.values(), []) + UNSURE + BARE + PLAIN + sum((catalog.SCENES[c][3] for c in ids), []) + list(custom) for w in ways(t)])
    unit = lambda m: m / np.linalg.norm(m, axis=1, keepdims=True)
    match = lambda texts: vecs @ unit(np.array([models.read(ways(t)).mean(0) for t in texts])).T
    base, plain = _soft(match(NEUTRAL + ORDINARY)), match(PLAIN).max(1)
    unsure = match(UNSURE).max(1)
    out = {}
    for c in ids:
        own = match(catalog.SCENES[c][3])
        vague = np.array([t in VAGUE.get(c, ()) for t in catalog.SCENES[c][3]])
        if c == "passion":
            own[:, vague] = np.minimum(own[:, vague], own[:, ~vague].max(1, keepdims=True) + NEARLY)
        top, d = own.max(1), _soft(own) - base
        near = np.full(len(vecs), -1.0)
        for texts in (NOT_QUITE.get(c), MISTAKEN.get(c)):
            if texts:
                near = np.maximum(near, match(texts).max(1))
        if c not in MISTAKEN and c not in NOT_PLAIN:
            near = np.maximum(near, plain)
        margin = d - np.maximum(0, near - top)
        out[c] = chance(c, margin)
        if doubts is not None and (c in MISTAKEN or c in SURE):
            doubtful = margin < SURE.get(c, -1)
            if c in MISTAKEN:
                doubtful |= np.maximum(near, unsure) > top
            if c == "nudity":
                doubtful |= match(BARE).max(1) > top
            doubts[c] = np.where(doubtful, 0, out[c])
        elif doubts is not None and c == "drugs":
            doubts[c] = chance(c, _soft(own[:, ~vague]) - base - np.maximum(0, near - own[:, ~vague].max(1)))
    for t in custom:
        out["custom:" + t] = chance("custom", match([t])[:, 0] - base)
    return out


def sound_starts(n):
    """Every 2.5 seconds a window of 5 seconds."""
    return list(range(0, max(1, n - 40000), 40000))


def sound_event(mono, s):
    """Chance of each AudioSet label for the 5 seconds from sample s."""
    x = np.array(mono[s:s + 80000])
    return models.hear(np.pad(x, (0, 80000 - len(x)))[None])[0]


def flashes(luma, f):
    """Stretches with more than three big light-dark swings a second."""
    s, turns, last, way = luma.astype(np.float32), [], float(luma[0]), 0
    for i in range(1, len(s)):
        d = s[i] - last
        if way >= 0 and d < -25 or way <= 0 and d > 25:
            turns.append(i)
            way, last = (1 if d > 0 else -1), float(s[i])
        elif way > 0:
            last = max(last, float(s[i]))
        elif way < 0:
            last = min(last, float(s[i]))
    out = []
    for i in range(len(turns) - 6):
        if turns[i + 6] - turns[i] <= f:   # seven swings: three and a half flashes in a second
            if out and turns[i] <= out[-1][1] + f:
                out[-1][1] = turns[i + 6]
            else:
                out.append([turns[i], turns[i + 6]])
    return out


def bangs(env):
    """Moments that jump far above the quiet before them. env: loudness in dB every 10 ms."""
    out, usual = [], np.percentile(env, 90)
    fast = np.convolve(env, np.ones(5) / 5, "same")
    for i in range(150, len(fast) - 30):
        if fast[i] <= usual + 3:
            continue
        before = np.median(fast[i - 120:i - 10])
        if fast[i] - before > 20:
            if out and i / 100 - out[-1][1] < 0.6:
                out[-1][1] = i / 100
            else:
                out.append([i / 100, i / 100, float(fast[i] - before)])
    return [[a - 0.05, b + 0.5, r] for a, b, r in out]


# --- the whole scan ---

STAGES = [("read", "Opening the film and getting its pictures ready", 0.10), ("hear", "Listening for bad language", 0.42), ("cuts", "Finding where each shot begins and ends", 0.12), ("look", "Looking for violence, nudity and frightening scenes", 0.30), ("sounds", "Listening for screams, gunshots and other frightening sounds", 0.04), ("sort", "Making the list of what was found", 0.02)]

VERSION = 3   # raise it when a model or its use changes: half-done work of an older version is not used


class Kept:
    """Work done so far, saved now and then, so a scan that was stopped or cut off goes on where it was."""
    def __init__(self, folder, info):
        try:
            s = os.stat(info["path"])
            key = [VERSION, info["path"], s.st_size, s.st_mtime_ns, info["vindex"], info["aindex"], info["fps"], *([info["first"]] if "first" in info else [])]
        except OSError:
            key = None
        d = folder.read("half.json") or {}
        d = d if key and d.get("key") == key else {}
        self.folder, self.key, self.lock, self.last = folder, key, threading.Lock(), time.time()
        self.words, self.cuts, self.sounds, self.vecs = d.get("words", {}), d.get("cuts", {}), {}, {}
        try:
            with np.load(folder / "half.npz") as z:
                if d and str(z["key"]) == json.dumps(key):
                    self.vecs = dict(zip(z["v"].tolist(), z["vecs"]))
                    self.sounds = dict(zip(z["s"].tolist(), z["sounds"]))
        except (OSError, ValueError, KeyError):
            pass

    def save(self, wait=60):
        if time.time() - self.last < wait or not self.key:
            return
        with self.lock:
            v, s = dict(self.vecs), dict(self.sounds)
            self.folder.write("half.json", {"key": self.key, "words": dict(self.words), "cuts": dict(self.cuts)})
            with open(self.folder / "half.part", "wb") as o:
                np.savez(o, key=json.dumps(self.key), v=np.array(list(v), int), vecs=np.array(list(v.values()), np.float32), s=np.array(list(s), int), sounds=np.array(list(s.values()), np.float32))
            os.replace(self.folder / "half.part", self.folder / "half.npz")
            self.last = time.time()

    def __bool__(self):
        return bool(self.cuts or self.sounds or self.vecs or len(self.words) > 1)   # the language alone is no work

    def drop(self):
        for x in ("half.json", "half.npz", "half.part"):
            (self.folder / x).unlink(missing_ok=True)


def begun(folder, info):
    """Did a stopped scan leave work the next one goes on with?"""
    return (folder / "new/half.json").exists() and bool(Kept(Folder(folder / "new"), info))


def room_for(info):
    """Bytes a scan writes: raw sound, tiny frames, stills and the light copy."""
    long = max(1, info["duration"])
    return long * (2 * 64000 + float(media.fps(info)) * 3888 + 2 * 26000 + 420000) + 2e8


def settle(new, folder):
    """Puts a finished scan in the place of the last one. Until then the last one stays usable. If this is cut short, the
    film counts as not scanned: the list goes first and comes back last, and never points at another scan's pictures.
    The second look's answers are numbered by the old stretches, so they go too."""
    for x in ("scan.json", "review.json", WAS):
        (folder / x).unlink(missing_ok=True)
    for x in sorted(new.dir.iterdir(), key=lambda x: x.name == "scan.json"):
        to = folder / x.name
        for again in range(50):
            try:
                if to.is_dir():
                    shutil.rmtree(to)
                x.replace(to)
                break
            except PermissionError:   # Windows, while the window is still showing the old one
                if again == 49:
                    raise
                time.sleep(0.2)
    new.dir.rmdir()


def scan(folder, info, custom=(), progress=lambda stage, f: None, stop=lambda: False, lend=None):
    """Fills the folder: info.json, scan.json, quick.json, scores.npz, keep.npy, stills/, proxy.mp4. Everything runs side by
    side: the film is read once, and what is read is looked at and listened to at the same time."""
    new = Folder(folder / "new")
    need = room_for(info)
    if shutil.disk_usage(new.dir).free < need:
        raise RuntimeError(f"There isn't enough free space. Looking through this film needs about {need / 1e9:.0f} GB.")
    new.write("info.json", info)
    done, over = Kept(new, info), threading.Event()
    if lend:
        lend(done)
    crew, cutters = ThreadPoolExecutor(models.CREW), ThreadPoolExecutor(models.CUTTERS)
    try:
        with media.awake(), media.kin():
            halt, way = lambda: stop() or over.is_set(), reader.best(info)
            try:
                data = _scan(new, info, custom, progress, halt, done, crew, cutters, over, way)
            except reader.Failed:   # what was seen and heard so far is kept
                over.clear()
                data = _scan(new, info, custom, progress, halt, done, crew, cutters, over)
        if stop():   # the last moment to stop: the old scan is still untouched
            raise Stopped()
        done.save(0) if "first" in info else done.drop()
    except BaseException:
        done.save(0)
        raise
    finally:
        over.set()
        crew.shutdown(cancel_futures=True)
        cutters.shutdown(cancel_futures=True)
        for x in ("tiny.raw", "mono.raw", "voice.raw", "decode.log"):
            try:
                (new / x).unlink(missing_ok=True)
            except OSError:
                pass   # Windows keeps mapped files open; they are overwritten by the next scan
    settle(new, folder)
    return data


def _scan(folder, info, custom, progress, stop, done, crew, cutters, over, way=None):
    f, fault, heard, cues = float(media.fps(info)), [], [[], "en"], []
    voice = mono = None

    def check():
        if fault:
            raise fault[0]
        if stop():
            raise Stopped()
        done.save()

    def job(part, key, work, *args):
        """Sends one small job to the crew; its answer lands in `part`."""
        def do():
            if key not in part and not over.is_set():
                part[key] = work(*args)
        return crew.submit(do)

    def finish(jobs, stage, before=0, whole=1):
        """Waits for jobs, showing how far they are."""
        for i, j in enumerate(jobs):
            while not j.done():
                check()
                time.sleep(0.05)
            j.result()
            if i % 8 == 0:
                progress(stage, before + (whole - before) * (i + 1) / len(jobs))
        check()
        progress(stage, 1)

    def talk():
        try:
            tag = next(s["language"] for s in info["audio"] if s["index"] == info["aindex"])

            def tick(x):
                progress("hear", x)
                if stop():
                    raise Stopped()
            heard[:] = models.listen(voice, tag, tick, done.words)
            progress("hear", 1)
        except BaseException as e:
            fault.append(e)

    ears = threading.Thread(target=media.along(talk), daemon=True)
    if info["aindex"] is not None:
        _sound(folder, info)
        cues = subtitles(folder, info)
        if "first" in info:
            t = info["first"] / f
            cues = [[max(0, a - t), b - t, x] for a, b, x in cues if b > t and a < t + info["duration"]]
        if (folder / "voice.raw").stat().st_size:
            voice, mono = (np.memmap(folder / x, np.float32, "r") for x in ("voice.raw", "mono.raw"))
    noises, stills, keep, luma, sent = [], [], [], [], 0
    meter = flash.Meter(f, flash.transfer(info))
    every, guess = max(1, round(f / 2)), max(1, info["duration"] * f)
    tiny_size = TINY[0] * TINY[1] * 3

    def small(a, b):
        return np.fromfile(folder / "tiny.raw", np.uint8, (b - a) * tiny_size, offset=a * tiny_size).reshape(b - a, *TINY, 3)
    cuts = models.Cuts(small, cutters.submit, done.cuts)

    def seen(x, last):
        nonlocal sent
        k = np.empty((0, *KEEP, 3), np.uint8)
        if len(x):
            meter.more(x)
            x = x.astype(np.float32)
            k = x.reshape(len(x), KEEP[0], 3, KEEP[1], 3, 3).mean(axis=(2, 4)).round().astype(np.uint8)
            keep.append(k)
            luma.append((x @ np.array([0.299, 0.587, 0.114], np.float32)).mean(axis=(1, 2)))
        cuts.more(k, last)
        # A still is whole once the next one has been started
        while (folder / f"stills/{sent + 1:06d}.jpg").exists() or (last and (folder / f"stills/{sent:06d}.jpg").exists()):
            stills.append(job(done.vecs, sent, look, folder / f"stills/{sent:06d}.jpg"))
            sent += 1
        progress("cuts", min(1, sum(j.done() for j in cuts.jobs.values()) * cuts.STEP / guess))
        progress("look", min(1, sum(j.done() for j in stills) * every / guess))
        check()

    if voice is not None:
        ears.start()
    else:
        progress("hear", 1)
    try:
        n, every = _pictures(folder, info, lambda x: progress("read", x), stop, seen, way)
        progress("read", 1)
        if voice is not None:   # after the pictures in the queue, but sent now, so nobody waits
            noises = [job(done.sounds, s, sound_event, mono, s) for s in sound_starts(len(mono))]
        finish(list(cuts.jobs.values()), "cuts")
        finish(stills, "look")
        finish(noises, "sounds")
        while ears.is_alive():
            check()
            ears.join(0.2)
        check()
    finally:
        over.set()
        if ears.is_alive():
            ears.join()
    over.clear()
    keep, luma = np.concatenate(keep), np.concatenate(luma)
    np.save(folder / "keep.npy", keep)
    shots = refine(shots_from(cuts.chances(), n), keep)
    vecs = np.array([done.vecs[i] for i in range(sent)])
    words, language = heard
    cues_in, own_cues = tongues.written_in(cues) if cues else "en", []
    cues_in = cues_in if cues_in in tongues.SPOKEN else "en"
    if language in tongues.SPOKEN and cues_in != language:
        own_cues = own_subtitles(info, language)
    # Spanish or French lines under a film in yet another language are kept and cleaned, but don't say what is spoken
    sheets = [(own_cues, language)] if own_cues else [(cues, language)] if cues and cues_in == language else []
    plain = [] if cues and cues_in == language else cues
    env, ev = np.zeros(1), np.zeros((1, 527), np.float32)
    progress("sort", 0.1)
    if voice is not None:
        ev = np.array([done.sounds[s] for s in sound_starts(len(mono))])
        m = len(mono) // 160
        env = np.concatenate([10 * np.log10((np.array(mono[a * 160:min(m, a + 60000) * 160]).reshape(-1, 160) ** 2).mean(1) + 1e-9) for a in range(0, m, 60000)] or [env])

        def tick(x):
            progress("sort", 0.1 + 0.7 * x)
            check()
        found = find_words(words, plain, (), voice, language, tick=tick, more=sheets)
        found += find_words(words, plain, custom, voice, language, listed=False, tick=tick, more=sheets) if custom else []
        found.sort(key=lambda w: w["start"])
    else:
        found = []
    long = len(voice) / 16000 if voice is not None else 0
    del voice, mono
    np.savez(folder / "scores.npz", vecs=vecs.astype(np.float16), sounds=ev.astype(np.float16), env=env.astype(np.float16))
    data = {"look": MODEL, "wording": WORDING, "frames": n, "every": every, "stills": sent, "shots": shots, "words": words, "cues": cues, "cues_in": cues_in, "own_cues": own_cues, "language": language, "found_words": found,
            "flashes": flashes(luma, f), "strobes": meter.found(), "bangs": bangs(env) if len(env) > 300 else [], "sound": round(long, 2)}
    if max(n / f, long) < info["duration"] - max(3, info["duration"] / 100):   # a download or copy that broke off, usually
        data["short"] = [round(max(n / f, long)), round(info["duration"])]
    if not info["duration"]:   # some recordings don't say how long they are
        info["duration"] = round(n / f, 3)
        folder.write("info.json", info)
    folder.write("scan.json", data)
    folder.write("quick.json", quick_findings(folder, info, data))
    models.unload("transnetv2.onnx", "siglip2/vision.onnx", "siglip2/text.onnx", "ced.onnx")
    progress("sort", 1)
    return data


WAS = "before-again.json"   # what a film was like before its scenes were judged again


def judged_anew(folder):
    return (folder / WAS).exists()


def older(data):
    """Whether the descriptions have changed since this scan, and it kept what is needed to judge it again."""
    return data.get("look", 1) == MODEL and data.get("wording", 1) < WORDING


def renewed(folder, info, data, quick, custom=()):
    """The fast look's opinions as they would be now. Review answers stay with their stretches, so these may not move."""
    try:
        new = quick_findings(folder, info, data, custom)
    except (OSError, KeyError, ValueError):
        raise RuntimeError("What this takes isn’t there any more. “Scan again” does the same, and takes longer.") from None
    models.unload("siglip2/text.onnx")
    if [q["frames"] for q in new] != [q["frames"] for q in quick]:
        raise RuntimeError("This scan is too old for that. “Scan again” does the same, and takes longer.")
    return new


def described(folder, info, data, quick, custom):
    """The same opinions with other descriptions of the person's own. Nothing else of them changes, whatever version they are from."""
    own = lambda d: {k: v for k, v in d.items() if k.startswith("custom:")}
    rest = lambda d: {k: v for k, v in d.items() if not k.startswith("custom:")}
    new = quick_findings(folder, info, data, custom, [q["frames"] for q in quick]) if custom else [{"scores": {}, "where": {}}] * len(quick)
    return [{**q, **{k: {**rest(q.get(k, {})), **own(n[k])} for k in ("scores", "where")}} for q, n in zip(quick, new)]


def quick_findings(folder, info, data, custom=(), at=None):
    """What the fast models think, per beat (or for the stretches in `at`): {beat, frames, scores {what: chance}, stills {what: [n]}, sounds [names]}."""
    f, z = float(media.fps(info)), np.load(folder / "scores.npz")
    doubts = {}
    pic, ev = picture_scores(z["vecs"].astype(np.float32), custom, doubts), z["sounds"].astype(np.float32)
    names, out, every = models.labels(), [], data["every"]
    # Each label is judged against how often it fires in this film, so a film with constant wind isn't all "scary"
    ear = {c: [names.index(s) for s in v[4] if s in names] for c, v in catalog.SCENES.items()}
    for a, b in at or beats(data["shots"], f):
        i0, i1 = -(-a // every), max(-(-a // every) + 1, -(-b // every))
        i1 = min(i1, data["stills"])
        i0 = min(i0, i1 - 1)
        s0, s1 = int(a / f / 2.5), min(len(ev), int(b / f / 2.5) + 1)
        near = ev[min(s0, len(ev) - 1):max(s1, s0 + 1)]
        scores, where, unsure = {}, {}, []
        for c, p in pic.items():
            x = p[i0:i1]
            top = np.sort(x)[-2:].mean() if len(x) > 1 else float(x[0])   # one odd still isn't enough
            if c in TWICE and len(x) > 1 and np.sort(x)[-2] < 0.85 * floor(c):
                top = min(top, 0.99 * floor(c))
            scores[c], where[c] = float(top), [int(i0 + j) for j in np.flatnonzero(x > max(0.35, 0.6 * top))]
            if c in doubts and top >= floor(c) > np.sort(doubts[c][i0:i1])[-2:].mean():
                if not (len(near) and near[:, [names.index(s) for s in SIGNS.get(c, ()) if s in names]].max(initial=0) > 0.3):
                    unsure.append(c)
        for c, idx in ear.items():
            if idx and len(near):
                s = float(near[:, idx].max())
                if s > 0.2:
                    scores[c] = max(scores.get(c, 0), min(0.95, 0.35 + s * 0.8))
                    where[c] = where.get(c) or list(range(i0, i1))
        heard = [names[j] for j in np.argsort(-near.max(0))[:5] if near[:, j].max() > 0.15] if len(near) else []
        out.append({"frames": [a, b], "stills": [i0, i1], "scores": {c: round(s, 3) for c, s in scores.items() if s > 0.2}, "where": {c: w for c, w in where.items() if scores[c] > 0.2 and w}, "sounds": heard, **({"unsure": unsure} if unsure else {})})
    return out
