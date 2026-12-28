"""Watches and listens to a movie once and writes down everything it finds, so changing a setting later is instant."""
import json
import re
import threading
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

from . import catalog, media, models

TINY = (27, 48)
KEEP = (9, 16)   # a thumbnail of every frame is kept, to choose cut points nobody can see


class Stopped(Exception):
    pass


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


# --- reading the file ---

def _pictures(folder, info, tick, stop):
    """One pass over the film: tiny frames for shot finding, two stills a second, and a light copy to play in the window."""
    f = media.fps(info)
    every = max(1, round(float(f) / 2))
    (folder / "stills").mkdir(exist_ok=True)
    square = "scale=trunc(iw*sar/2)*2:ih,setsar=1"
    graph = (f"[0:{info['vindex']}]{media.grid(info)},split[a][b];[a]scale={TINY[1]}:{TINY[0]}:flags=area,format=rgb24[tiny];"
             f"[b]{square},scale=-2:'trunc(min(480,ih)/2)*2':flags=fast_bilinear,{media.tonemap(info)}format=yuv420p,split[p][q];[q]select='not(mod(n,{every}))',scale=-2:270[still]")
    err = open(folder / "decode.log", "wb")
    p = media.popen([media.tool("ffmpeg"), "-nostdin", "-v", "error", "-y", "-i", info["path"], "-filter_complex", graph,
                     "-map", "[tiny]", "-f", "rawvideo", "-", "-map", "[still]", "-fps_mode", "passthrough", "-q:v", "4", "-start_number", "0", folder / "stills/%06d.jpg",
                     "-map", "[p]", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "25", "-g", str(int(float(f) * 2)), "-an", "-movflags", "+faststart", folder / "proxy-video.mp4"],
                    stdout=-1, stderr=err)
    size, n, guess = TINY[0] * TINY[1] * 3, 0, max(1, info["duration"] * float(f))
    with open(folder / "tiny.raw", "wb") as out:
        while True:
            b = p.stdout.read(size * 64)
            if not b:
                break
            out.write(b)
            n += len(b) // size
            tick(min(1, n / guess))
            if stop():
                p.kill()
                raise Stopped()
    err.close()
    if p.wait() or not n:
        raise RuntimeError("The film couldn't be read. " + (folder / "decode.log").read_text("utf8", "replace")[-300:])
    return n, every


def _sound(folder, info):
    a = next(s for s in info["audio"] if s["index"] == info["aindex"])
    # Talking sits in the centre channel of surround sound; leaning on it makes words clearer.
    mono = "pan=mono|c0=0.7*FC+0.25*FL+0.25*FR" if a["channels"] >= 5 else "aformat=channel_layouts=mono"
    even = "aresample=async=1:first_pts=0"
    media.run([media.tool("ffmpeg"), "-nostdin", "-v", "error", "-y", "-i", info["path"],
               "-map", f"0:{info['aindex']}", "-af", f"{even},{mono}", "-ar", "16000", "-f", "f32le", folder / "voice.raw",
               "-map", f"0:{info['aindex']}", "-af", f"{even},aformat=channel_layouts=mono", "-ar", "16000", "-f", "f32le", folder / "mono.raw",
               "-map", f"0:{info['aindex']}", "-af", even, "-ac", "2", "-c:a", "aac", "-b:a", "160k", folder / "proxy-audio.m4a"])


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


def subtitles(folder, info):
    """The best text subtitles: English inside the film, else a file beside it."""
    text = [s for s in info["subs"] if s["codec"] in ("subrip", "ass", "ssa", "mov_text", "webvtt", "text")]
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

def match(words, custom=(), listed=True):
    """Finds listed words and phrases in a run of timed words. Returns [{what, first, last, text}]."""
    out, a = [], 0
    for i in range(1, len(words) + 1):   # a phrase must be said in one breath
        if i == len(words) or words[i][0] - words[i - 1][1] > 1.2:
            out += [{**h, "first": h["first"] + a, "last": h["last"] + a} for h in _match(words[a:i], custom, listed)]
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


def _match(words, custom, listed):
    text, spans, ended = "", [], True
    for w in words:
        t = _plain(w[2], ended)
        ended = bool(re.search(r"[.!?…]\W*$", w[2])) or (ended and not t)
        if text and t:
            text += " "
        spans.append((len(text), len(text) + len(t)))
        text += t
    safe = [m.span() for m in catalog.INNOCENT_RE.finditer(text)]
    taken, out = [], []
    for what, rx in catalog.compiled(custom, listed):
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


def find_words(words, cues, custom=(), voice=None, language="en", listed=True):
    """Listed words from what was heard, double-checked against the subtitles. With `listed` off, only the user's own."""
    out = [{"kind": "word", "what": h["what"], "text": h["text"], "start": words[h["first"]][0], "end": words[h["last"]][1],
            "line": line_of(words, h["first"], h["last"]), "sure": min(w[3] for w in words[h["first"]:h["last"] + 1])} for h in match(words, custom, listed)]
    written = []
    for c0, c1, raw in cues:
        raw = re.sub(r"<[^>]+>|\{[^}]+\}|\([^)]*\)|\[[^\]]*\]|♪", " ", raw)
        said = re.sub(r"(?m)^\s*-?\s*[A-Z][A-Z .'\d]+:", " ", raw).split()   # DICK: is who speaks, not what is said
        total = sum(len(s) + 1 for s in said)
        for h in match([[0, 0, s, 1] for s in said], custom, listed):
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
    for i, w in enumerate(written):
        if i in done:
            continue
        f, (c0, c1) = None, w["cue"]
        if voice is not None:   # listen again, knowing what the line should be
            a, b = max(0, c0 - 0.6), c1 + 0.8
            again, _ = models.words(np.array(voice[int(a * 16000):int(b * 16000)]), language, " ".join(w["said"]), offset=a, quick=True)
            for g in match(again, custom, listed):
                x, y = again[g["first"]][0], again[g["last"]][1]
                if g["what"] == w["what"] and not any(o["what"] == g["what"] and o["start"] < y and o["end"] > x for o in out):
                    f = (x, y, 0.7)
                    break
        f = f or (w["a"] - 0.15, w["b"] + 0.15, 0.35)
        out.append({"kind": "word", "what": w["what"], "text": w["text"], "start": round(max(0, f[0]), 3), "end": round(f[1], 3), "line": " ".join(w["said"]), "sure": f[2], "by": "subtitles"})
    return sorted(out, key=lambda o: o["start"])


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
NOT_QUITE = {"kissing": ["two people standing close together talking"], "nudity": ["a person wearing clothes", "a bald man", "a person's hand"], "sex": ["people sitting on a couch"], "passion": ["a person sleeping alone in bed"],
             "blood": ["a red object", "a person with a dirty face"], "smoking": ["fog", "a person eating"], "alcohol": ["a glass of water", "a restaurant table with food"], "weapons": ["a person holding a tool", "a person holding a phone"],
             "monsters": ["an ordinary animal", "a statue"], "medical": ["a person holding a pen"]}


def look(folder, count, tick, stop):
    from PIL import Image
    vecs, files = [], [folder / f"stills/{i:06d}.jpg" for i in range(count)]
    for a in range(0, count, 16):
        vecs.append(models.see(np.stack([np.asarray(Image.open(p).convert("RGB").resize((224, 224), Image.BILINEAR)) for p in files[a:a + 16]])))
        tick((a + 16) / count)
        if stop():
            raise Stopped()
    return np.concatenate(vecs).astype(np.float32)


def picture_scores(vecs, custom=()):
    """Chance per still and category. `custom` are the user's own descriptions, such as "clowns"."""
    ids = [c for c in catalog.SCENES if catalog.SCENES[c][3]]
    # Averaging the wording of each idea makes the match steadier
    ways = lambda t: [t, f"a photo of {t}", f"a movie scene showing {t}"]
    models.read([w for t in NEUTRAL + sum(NOT_QUITE.values(), []) + sum((catalog.SCENES[c][3] for c in ids), []) + list(custom) for w in ways(t)])
    say = lambda t: models.read(ways(t)).mean(0)
    unit = lambda m: m / np.linalg.norm(m, axis=1, keepdims=True)
    base = vecs @ unit(np.array([say(t) for t in NEUTRAL])).T
    out = {}
    for c in ids:
        mine = (vecs @ unit(np.array([say(t) for t in catalog.SCENES[c][3]])).T).max(1)
        rest = base.max(1)
        if c in NOT_QUITE:
            rest = np.maximum(rest, (vecs @ unit(np.array([say(t) for t in NOT_QUITE[c]])).T).max(1))
        out[c] = 1 / (1 + np.exp(-110 * (mine - rest) + 0.4))
    for t in custom:
        out["custom:" + t] = 1 / (1 + np.exp(-110 * ((vecs @ unit(np.array([say(t)])).T)[:, 0] - base.max(1)) + 0.4))
    return out


def sound_events(mono, tick, stop):
    """Chance of each AudioSet label for every 2.5-second step (5-second windows)."""
    n, hop, size = len(mono), 40000, 80000
    starts, out = list(range(0, max(1, n - hop), hop)), []
    for a in range(0, len(starts), 16):
        clip = np.stack([np.pad(np.array(mono[s:s + size]), (0, max(0, size - (n - s)))) for s in starts[a:a + 16]])
        out.append(models.hear(clip))
        tick((a + 16) / len(starts))
        if stop():
            raise Stopped()
    return np.concatenate(out)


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
        before = np.median(fast[i - 120:i - 10])
        if fast[i] > usual + 3 and fast[i] - before > 20:
            if out and i / 100 - out[-1][1] < 0.6:
                out[-1][1] = i / 100
            else:
                out.append([i / 100, i / 100, float(fast[i] - before)])
    return [[a - 0.05, b + 0.5, r] for a, b, r in out]


# --- the whole scan ---

STAGES = [("read", "Reading the film", 0.24), ("hear", "Listening to every word", 0.32), ("cuts", "Finding every camera cut", 0.18), ("look", "Looking at the pictures", 0.18), ("sounds", "Listening for scary sounds", 0.05), ("sort", "Sorting what was found", 0.03)]


def scan(folder, info, custom=(), progress=lambda stage, f: None, stop=lambda: False):
    """Fills the folder: info.json, scan.json, scores.npz, keep.npy, stills/, proxy.mp4."""
    f = float(media.fps(info))
    folder.write("info.json", info)
    words, language, cues, fault, over = [], "en", [], [], threading.Event()
    if info["aindex"] is not None:
        _sound(folder, info)
        cues = subtitles(folder, info)
        voice, mono = (np.memmap(folder / x, np.float32, "r") for x in ("voice.raw", "mono.raw"))

    def talk():
        nonlocal words, language
        try:
            def tick(x):
                progress("hear", x)
                if stop() or over.is_set():
                    raise Stopped()
            whole = np.array(voice)
            words, language = models.words(whole, tick=lambda x: tick(x * 0.93))
            words = sorted(words + models.missed(whole, words, language))
            progress("hear", 1)
        except BaseException as e:
            fault.append(e)

    t = threading.Thread(target=talk, daemon=True)
    if info["aindex"] is not None and len(voice):
        t.start()
    else:
        progress("hear", 1)
    try:
        return _rest_of_scan(folder, info, custom, progress, stop, f, cues, t, fault, lambda: (words, language))
    finally:
        over.set()   # stopped or failed: the listener must not run on into the next scan
        if t.is_alive():
            t.join()


def _rest_of_scan(folder, info, custom, progress, stop, f, cues, t, fault, heard):
    voice, mono = (np.memmap(folder / x, np.float32, "r") for x in ("voice.raw", "mono.raw")) if info["aindex"] is not None else (None, None)
    n, every = _pictures(folder, info, lambda x: progress("read", x), stop)
    tiny = np.memmap(folder / "tiny.raw", np.uint8, "r", shape=(n, *TINY, 3))
    keep = np.lib.format.open_memmap(folder / "keep.npy", "w+", np.uint8, (n, *KEEP, 3))
    luma = np.empty(n, np.float32)
    for a in range(0, n, 4096):
        x = np.array(tiny[a:a + 4096], np.float32)
        keep[a:a + 4096] = x.reshape(len(x), KEEP[0], 3, KEEP[1], 3, 3).mean(axis=(2, 4)).round()
        luma[a:a + 4096] = (x @ np.array([0.299, 0.587, 0.114], np.float32)).mean(axis=(1, 2))
    keep.flush()

    def tick(x):
        progress("cuts", x)
        if stop():
            raise Stopped()
    shots = refine(shots_from(models.cuts(tiny, keep, tick), n), keep)
    del tiny
    count = len(list((folder / "stills").glob("*.jpg")))
    vecs = look(folder, count, lambda x: progress("look", min(1, x)), stop)
    if t.is_alive():
        t.join()
    if fault:
        raise fault[0]
    words, language = heard()
    env, ev = np.zeros(1), np.zeros((1, 527), np.float32)
    if info["aindex"] is not None:
        ev = sound_events(mono, lambda x: progress("sounds", min(1, x)), stop)
        m = len(mono) // 160
        env = 10 * np.log10((np.array(mono[:m * 160]).reshape(m, 160) ** 2).mean(1) + 1e-9)
    progress("sort", 0.1)
    if info["aindex"] is not None:
        found = find_words(words, cues, (), voice, language)
        found += find_words(words, cues, custom, voice, language, listed=False) if custom else []
        found.sort(key=lambda w: w["start"])
        media.run([media.tool("ffmpeg"), "-nostdin", "-v", "error", "-y", "-i", folder / "proxy-video.mp4", "-i", folder / "proxy-audio.m4a", "-map", "0:v", "-map", "1:a", "-c", "copy", "-movflags", "+faststart", folder / "proxy.mp4"])
        (folder / "proxy-audio.m4a").unlink()
        (folder / "proxy-video.mp4").unlink()
    else:
        found = []
        (folder / "proxy-video.mp4").replace(folder / "proxy.mp4")
    np.savez(folder / "scores.npz", vecs=vecs.astype(np.float16), sounds=ev.astype(np.float16), env=env.astype(np.float16))
    data = {"frames": n, "every": every, "stills": count, "shots": shots, "words": words, "cues": cues, "language": language, "found_words": found,
            "flashes": flashes(luma, f), "bangs": bangs(env) if len(env) > 300 else []}
    folder.write("scan.json", data)
    folder.write("quick.json", quick_findings(folder, info, data))
    for x in ("tiny.raw", "mono.raw", "decode.log"):
        try:
            (folder / x).unlink(missing_ok=True)
        except OSError:
            pass   # Windows keeps mapped files open; they are overwritten by the next scan
    models.unload("transnetv2.onnx", "siglip2/vision.onnx", "siglip2/text.onnx", "ced.onnx")
    progress("sort", 1)
    return data


def quick_findings(folder, info, data, custom=()):
    """What the fast models think, per beat: {beat, frames, scores {what: chance}, stills {what: [n]}, sounds [names]}."""
    f, z = float(media.fps(info)), np.load(folder / "scores.npz")
    pic, ev = picture_scores(z["vecs"].astype(np.float32), custom), z["sounds"].astype(np.float32)
    names, out, every = models.labels(), [], data["every"]
    # Each label is judged against how often it fires in this film, so a film with constant wind isn't all "scary"
    ear = {c: [names.index(s) for s in v[4] if s in names] for c, v in catalog.SCENES.items()}
    for a, b in beats(data["shots"], f):
        i0, i1 = -(-a // every), max(-(-a // every) + 1, -(-b // every))
        i1 = min(i1, data["stills"])
        i0 = min(i0, i1 - 1)
        s0, s1 = int(a / f / 2.5), min(len(ev), int(b / f / 2.5) + 1)
        near = ev[min(s0, len(ev) - 1):max(s1, s0 + 1)]
        scores, where = {}, {}
        for c, p in pic.items():
            x = p[i0:i1]
            top = np.sort(x)[-2:].mean() if len(x) > 1 else float(x[0])   # one odd still isn't enough
            scores[c], where[c] = float(top), [int(i0 + j) for j in np.flatnonzero(x > max(0.35, 0.6 * top))]
        for c, idx in ear.items():
            if idx and len(near):
                s = float(near[:, idx].max())
                if s > 0.2:
                    scores[c] = max(scores.get(c, 0), min(0.95, 0.35 + s * 0.8))
                    where[c] = where.get(c) or list(range(i0, i1))
        heard = [names[j] for j in np.argsort(-near.max(0))[:5] if near[:, j].max() > 0.15] if len(near) else []
        out.append({"frames": [a, b], "stills": [i0, i1], "scores": {c: round(s, 3) for c, s in scores.items() if s > 0.2}, "where": {c: w for c, w in where.items() if scores[c] > 0.2 and w}, "sounds": heard})
    return out
