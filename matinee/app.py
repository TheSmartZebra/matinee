"""The local app: a small server only this computer can reach, and a window that shows it."""
import copy
import hashlib
import http.client
import json
import mimetypes
import os
import queue
import re
import secrets
import socketserver
import shutil
import string
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

from . import captions, catalog, fears, finds, flash, judge, languages, learn, lines, look, media, models, news, plan, render, scan, share, story, stream, summary, tongues, track, tryout, update, VERSION, window, wrong

WEB = Path(__file__).parent / "web"
LIB = media.ROOT / "library"
_AT = "https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/resolve/e87f176479d0855a907a41277aca2f8ee7a09523/"
LOCAL_MODEL = [("model.gguf", _AT + "Qwen3.5-4B-Q4_K_M.gguf", 2740937888, "00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4"),
               ("eyes.gguf", _AT + "mmproj-F16.gguf", 672423616, "cd88edcf8d031894960bb0c9c5b9b7e1fea6ebee02b9f7ce925a00d12891f864")]


# --- secrets: API keys never go into the settings file as plain text on Windows, and are private to the user elsewhere ---

def _dpapi(data, lock):
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("n", wintypes.DWORD), ("p", ctypes.POINTER(ctypes.c_char))]
    buf = ctypes.create_string_buffer(data, len(data))
    i, o = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), Blob()
    fn = ctypes.windll.crypt32.CryptProtectData if lock else ctypes.windll.crypt32.CryptUnprotectData
    if not fn(ctypes.byref(i), None, None, None, None, 0, ctypes.byref(o)):
        raise OSError("Windows couldn't protect the key")
    try:
        return ctypes.string_at(o.p, o.n)
    finally:
        ctypes.windll.kernel32.LocalFree(o.p)


def save_key(kind, key):
    p = media.ROOT / "keys"
    p.mkdir(parents=True, exist_ok=True)
    f = p / kind
    if not key:
        f.unlink(missing_ok=True)
        return
    data = key.strip().encode()
    new = f.with_name(kind + ".part")   # the old key stays until the new one is safely written
    if media.WIN:
        new.write_bytes(_dpapi(data, True))
    else:
        os.close(os.open(new, os.O_CREAT | os.O_WRONLY, 0o600))
        os.chmod(new, 0o600)
        new.write_bytes(data)
    new.replace(f)


def load_key(kind):
    try:
        b = (media.ROOT / "keys" / kind).read_bytes()
        return (_dpapi(b, False) if media.WIN else b).decode()
    except OSError:
        return ""


# --- movies ---

def fresh_settings():
    p = catalog.PRESETS["little"]
    return {"preset": "little", "base": "little", "scenes": dict(p["scenes"]), "words": dict(p["words"]), "said": {}, "extras": [], "own_words": [], "own_scenes": [], "fears": [], "picks": {}, "mine": [], "boxes": [], "lines": [], "word_way": "lift", "phrase_way": "all", "flash_way": "cut", "quality": "good"}


USUAL = ("preset", "base", "scenes", "words", "said", "own_words", "own_scenes", "fears", "word_way", "phrase_way", "flash_way")


def first_settings():
    """What a new film begins with: what the person saved as their usual settings, and what they agreed to before."""
    s = fresh_settings()
    if isinstance(APP.get("usual"), dict):
        s = check_settings({**s, **{k: v for k, v in APP["usual"].items() if k in USUAL}})
    return LEARN.start(s)


def earlier_settings(folder):
    """What a film from before 1.1.0 was edited with. Its edit must not change because Matinee begins gentler now."""
    had, own = folder.read("settings.json"), None
    if had is None:
        if not any(p.name != "info.json" for p in (folder / "info.json").parent.iterdir()):
            return None   # only opened so far
        if (folder.read("scan.json") or {}).get("wording", 1) >= finds.SINCE:
            return None   # scanned by this version, and nothing changed yet
        own = LEARN.start({**fresh_settings(), "words": dict(catalog.LITTLE_1_0)})
    elif "extras" not in had:
        own = {**fresh_settings(), "base": had.get("preset") if had.get("preset") in catalog.PRESETS else "little", **had}
    else:
        return {**fresh_settings(), **had}
    return {**own, "extras": [k for k in ("flashing", "loud") if own["scenes"].get(k)] + ["fears"] * bool(own.get("fears"))}


def merged(old, b):
    """Two windows can be open: each sends only what it changed, so neither undoes the other."""
    s = {**old, **b.get("settings", {})}
    s["picks"] = {k: v for k, v in {**s["picks"], **b.get("picks", {})}.items() if v}
    s["mine"] = [m for m in s["mine"] if m["id"] not in b.get("mine_drop", [])] + b.get("mine_add", [])
    new = b.get("line_add", [])   # one picture for each line: a new choice takes the place of the last
    s["lines"] = [x for x in s.get("lines", []) if x["id"] not in b.get("line_drop", []) and not any(y["a"] < x["b"] and y["b"] > x["a"] for y in new)] + new
    return s


LISTS = {"own_words": None, "own_scenes": None, "fears": None, "extras": None, "mine": "id", "lines": "id", "boxes": "at"}   # lists, and what their entries are known by
EACH = ("scenes", "words", "said", "picks")


def spots(s):
    """Every single choice in the settings, by its place: {("scenes", "blood"): 3, ("fears", "snakes"): True, …}"""
    out = {}
    for k, v in s.items():
        if k in EACH:
            out.update({(k, i): x for i, x in v.items()})
        elif k in LISTS:
            out.update({(k, str(x[LISTS[k]]) if LISTS[k] else x): x if LISTS[k] else True for x in v})
        else:
            out[k,] = v
    return out


def steps(old, new):
    """What leads from one state of the settings to another: [{at, was, to}], None where there is nothing."""
    a, b = spots(old), spots(new)
    return [{"at": list(k), "was": a.get(k), "to": b.get(k)} for k in {**a, **b} if k[0] in old and k[0] in new and a.get(k) != b.get(k)]


def alike(k, x, y):
    """Whether two values are the same choice; times are rounded on their way."""
    if isinstance(x, dict) and isinstance(y, dict) and k in LISTS:
        near = lambda p, q: abs(p - q) < 0.05 if isinstance(p, (int, float)) and isinstance(q, (int, float)) else p == q
        return all(near(x.get(i), y.get(i)) for i in {**x, **y})
    return x == y


def stepped(old, todo):
    """The settings after these steps, one after the other, and how many were left out. A step with "was" is an undo: it is
    only taken where that is still what stands there, so what another window or phone has chosen since stays. "like" comes with
    an age group: the limits it stands for. Where they came out differently, they are no longer that age group."""
    s, left, like = copy.deepcopy(old), 0, None
    for x in todo:
        k, at, to = x["at"][0], str(x["at"][-1]), x.get("to")
        if k not in old or (len(x["at"]) == 2) != (k in EACH or k in LISTS):
            raise RuntimeError("Matinee doesn't know this setting.")
        if k in ("own_words", "own_scenes"):
            at = re.sub(r"\s+", " ", at).strip().lower()[:60]
        if "was" in x and not alike(k, spots({k: s[k]}).get((k, at) if len(x["at"]) == 2 else (k,)), x["was"]):
            left += 1
            continue
        if k in EACH:
            s[k].pop(at, None)
            if to is not None:
                s[k][at] = to
        elif k in LISTS:
            name = LISTS[k]
            # one picture for each line: a new choice takes the place of the last
            s[k] = [y for y in s[k] if (str(y[name]) if name else y) != at and not (k == "lines" and to and y["a"] < to["b"] and y["b"] > to["a"])]
            if to:
                s[k].append(to if name else at)
        else:
            s[k] = to
            like = x.get("like") if k == "preset" else like
    if like and s["preset"] != "custom" and any(s[k] != like[k] for k in ("scenes", "words", "said")):
        s["preset"] = "custom"
    return s, left


def check_box(b):
    """The part of the picture to blur in one shot: the frame it was marked on, and left, top, width and height as shares."""
    x, y, w, h = (round(min(1.0, max(0.0, float(v))), 4) for v in b["box"])
    w, h = round(min(w, 1 - x), 4), round(min(h, 1 - y), 4)
    return {"at": max(0, int(b["at"])), "box": [x, y, w, h]} if w > 0.01 and h > 0.01 else None


def check_settings(s):
    """Only known fields and sane values get in, whatever the window sends."""
    d = fresh_settings()
    num = lambda x, lo, hi: min(hi, max(lo, x))
    d["preset"] = s.get("preset") if s.get("preset") in catalog.PRESETS else "custom"
    d["scenes"] = {c: int(num(int(s.get("scenes", {}).get(c, 0)), 0, 4)) for c in catalog.SCENES}
    d["words"] = {w: bool(s.get("words", {}).get(w)) for w in catalog.WORDS}
    d["base"] = s.get("base") if s.get("base") in catalog.PRESETS else d["preset"] if d["preset"] != "custom" else "little"
    d["said"] = {str(k)[:80]: bool(v) for k, v in list((s.get("said") or {}).items())[:2000]}
    d["extras"] = [k for k in plan.EXTRAS if k in s.get("extras", [])]
    for k in ("own_words", "own_scenes"):
        d[k] = list(dict.fromkeys(re.sub(r"\s+", " ", str(x)).strip().lower()[:60] for x in s.get(k, []) if str(x).strip()))[:60]
    d["fears"] = [x for x in fears.FEARS if x in s.get("fears", [])]
    d["picks"] = {str(k): v for k, v in s.get("picks", {}).items() if v in plan.WAYS}
    d["mine"] = [{"id": str(m["id"])[:20], "way": m["way"] if m.get("way") in plan.OTHER else "cut", "a": float(m["a"]), "b": float(m["b"]), **({"join": m["join"]} if m.get("join") in ("smooth", "exact") else {})} for m in s.get("mine", []) if float(m["b"]) > float(m["a"]) >= 0]
    d["boxes"] = [b for b in map(check_box, s.get("boxes", [])) if b][:500]
    d["lines"] = [{"id": str(x["id"])[:20], "a": round(float(x["a"]), 2), "b": round(float(x["b"]), 2), "text": str(x.get("text", ""))[:400], "from": max(-1, int(x["from"])), "n": max(1, int(x["n"]))}
                  for x in s.get("lines", []) if 0 <= float(x["a"]) < float(x["b"]) <= float(x["a"]) + lines.LONGEST + 1][:200]
    d["word_way"] = "cut" if s.get("word_way") == "cut" else "lift"
    d["phrase_way"] = "half" if s.get("phrase_way") == "half" else "all"
    d["flash_way"] = "soften" if s.get("flash_way") == "soften" else "cut"
    d["quality"] = s.get("quality") if s.get("quality") in ("best", "good", "small") else "good"
    return d


def tidy(path):
    return str(path).strip().strip("\"'").strip() or str(Path.home())


def track_names(audio):
    """What a person can tell the sound tracks apart by"""
    return [{"index": s["index"], "name": ", ".join(x for x in (f"{n}. {s['language'] or 'language not given'}", s["title"], {1: "mono", 2: "stereo", 6: "5.1", 8: "7.1"}.get(s["channels"], f"{s['channels']} channels")) if x)} for n, s in enumerate(audio, 1)]


class Movie:
    def __init__(self, id):
        self.id, self.folder, self.lock = id, scan.Folder(LIB / id), threading.RLock()
        self.info = self.folder.read("info.json")
        self.settings = earlier_settings(self.folder) or first_settings()
        self.made = (self.folder.read("settings.json") or {}).get("made", "") if (self.folder / "settings.json").exists() else VERSION
        self._load()
        render.sweep(self.folder)

    def _load(self):
        self.data, self.quick = self.folder.read("scan.json"), self.folder.read("quick.json")
        if self.data and scan.judged_anew(self.folder) and scan.older(self.data):   # judging again, or taking it back, was broken off
            self._back()
        self.offer = None
        self.all = self.found = self.plan = self.story = self.seams = None
        if self.data and "strobes" not in self.data:   # a scan from before 1.0.0: measured now, on the small pictures it kept
            try:
                self.data["strobes"] = flash.measure(np.load(self.folder / "keep.npy"), float(media.fps(self.info)), flash.transfer(self.info))
            except (OSError, ValueError, EOFError):   # those pictures are gone
                self.data["strobes"] = []
            else:
                try:
                    self.folder.write("scan.json", self.data)
                except OSError:   # a full disk: known for now, and measured again next time
                    pass

    @staticmethod
    def _id(at, st, late=0):
        return hashlib.sha1(os.fsencode(at) + f"|{st.st_size}|{int(st.st_mtime) + late}".encode()).hexdigest()[:16]

    @classmethod
    def file(cls, id, path):
        """"here", "gone", or "changed": another film under the same name, for which this scan would cut the wrong places."""
        try:
            st = os.stat(path)
            if cls._id(path, st) == id:
                return "here"
            # USB sticks keep local time, so summer time moves every file by an hour
            return "here" if any(cls._id(path, st, h) == id for h in (-3600, 3600)) else "changed"
        except OSError:
            return "gone"

    def must_be_here(self):
        at = self.file(self.info.get("of") or self.id, self.info["path"])
        if at == "gone":
            raise RuntimeError("The film isn't at its place any more. Put it back, or open it from its new place.")
        if at == "changed":
            raise RuntimeError("This file has changed since Matinee went through it. Open it again, so that Matinee goes through the new one.")

    @classmethod
    def open(cls, path):
        try:
            p = Path(tidy(path)).expanduser().resolve(strict=True)
        except OSError:
            raise RuntimeError("There is no file there.") from None
        if not p.is_file():
            raise RuntimeError("That isn't a file.")
        st = p.stat()
        known = lambda at: cls._id(at, st)
        id = next((i for i in (cls._id(p, st, h) for h in (0, -3600, 3600)) if (LIB / i / "info.json").exists()), known(p))
        if not (LIB / id / "info.json").exists():
            cls._moved(p, id, known)
        new = not (LIB / id / "info.json").exists()
        info = media.probe(p) if new else None
        m = cls(id)
        if new:
            m.info = info
            m.folder.write("info.json", info)
        return m

    @staticmethod
    def _moved(p, id, known):
        """The same file under another name or in another folder keeps its scan and choices."""
        for d in LIB.glob("*/info.json"):
            old = d.parent.name
            try:
                info = json.loads(d.read_text(encoding="utf8"))
                if known(info["path"]) != old or os.path.lexists(info["path"]) or JOBS.busy() and JOBS.now["movie"] == old:
                    continue
                with MLOCK:
                    MOVIES.pop(old, None)
                    d.parent.rename(LIB / id)
                    tryout.drop(old, LIB)
                scan.Folder(LIB / id).write("info.json", {**info, "path": str(p), "name": p.stem.encode("utf8", "replace").decode("utf8")})
                return
            except (OSError, ValueError, KeyError):
                continue

    def _work(self, s, data, quick, fresh=True, anew=False):
        """Everything that follows from these settings, this scan and these opinions, without keeping any of it."""
        f = float(media.fps(self.info))
        every = plan.findings(self.folder, self.info, data, quick, afraid=s.get("fears", [])) if fresh or self.found is None else self.all
        marks = self.folder.read("marks.json")
        if marks is None:   # choices from version 0.1.0, which didn't note what they were about
            marks = plan.notes(plan.findings(self.folder, self.info, data, quick, first=True), s["picks"]) if s["picks"] else {}
        every, picks, now = plan.carry(every, s["picks"], marks, f, anew)
        finds.scenes(every, plan.CLEARED)   # a choice may have taken a find apart, or brought one back
        s, on = {**s, "picks": picks}, self.extras(s)
        found = [x for x in every if (plan.extra(x) or "") in on]
        if self.seams is None:
            for m in list(MOVIES.values()):   # some 100 MB for a long film: only for the one that is open
                m.seams = None
            self.seams = plan.Seams(self.folder, self.info, data)
        p = plan.make(self.folder, self.info, data, found, self.used(s), self.seams)
        name = catalog.PRESETS.get(s["preset"], {"name": ""})["name"]
        told = story.about(data, found, p, f, plan.wanted, self.used(s), name if name.startswith("Age") else "")
        if "of" in self.info:   # ten minutes say nothing about a whole film
            told.update(level=0, head="", text=[])
        return {"settings": s, "data": data, "quick": quick, "all": every, "found": found, "plan": p, "story": told}, now

    def edit(self):
        with self.lock:
            if self.data and self.plan is None:
                new, marks = self._work(self.settings, self.data, self.quick, fresh=False)
                try:
                    self.store({**({"settings.json": new["settings"]} if new["settings"] != self.settings else {}), **({"marks.json": marks} if marks != self.folder.read("marks.json") else {})})
                except OSError:   # a full disk: nothing was asked for, so the film still opens, and this is written down next time
                    pass
                vars(self).update(new)
            return self.plan

    def extras(self, s=None):
        """What is looked at besides the usual: switched on in Settings, or used in this film before there were switches."""
        return {"", *(k for k in plan.EXTRAS if APP["extras"].get(k, k in (s or self.settings)["extras"]))}

    def store(self, files):
        """Writes the choices, {name: content}: all of them or none. The first time a newer version does, what the older one left is copied first."""
        if files and self.made != VERSION:
            to = self.folder / "before" / (re.sub(r"[^0-9.]", "", self.made)[:20] or "1.0")
            to.mkdir(parents=True, exist_ok=True)
            for n in ("settings.json", "marks.json", "seen.json"):
                if (self.folder / n).exists() and not (to / n).exists():
                    shutil.copy2(self.folder / n, to / (n + ".part"))
                    (to / (n + ".part")).replace(to / n)
        self.folder.write_all({n: {**x, "made": VERSION} if n == "settings.json" else x for n, x in files.items()})
        if files:
            self.made = VERSION

    def used(self, s=None):
        """The settings as they count now: fears that are switched off change nothing."""
        s = s or self.settings
        return s if "fears" in self.extras(s) or not s.get("fears") else {**s, "fears": []}

    def change(self, s):
        """Works out what follows, saves it, and only then takes it over: after a failure everything is as it was."""
        with self.lock:
            s = check_settings(s)
            s["mine"] = [{**m, "b": min(m["b"], self.info["duration"])} for m in s["mine"] if m["a"] < self.info["duration"]]
            if not self.data:
                self.store({"settings.json": s})
                self.settings, self.plan = s, None
                return
            self.edit()
            words, scenes = s["own_words"] != self.settings["own_words"], s["own_scenes"] != self.settings["own_scenes"]
            data, quick, files = self.data, self.quick, {}
            if words:
                keep = [w for w in data["found_words"] if w["what"] != "custom"]
                mine = scan.find_words(data["words"], [], s["own_words"], listed=False, more=scan.tracks(data)) if s["own_words"] else []
                data = files["scan.json"] = {**data, "found_words": sorted(keep + mine, key=lambda w: w["start"])}
            if scenes:
                quick = files["quick.json"] = scan.described(self.folder, self.info, data, quick, s["own_scenes"])
            new, marks = self._work(s, data, quick, words or scenes or s["fears"] != self.settings.get("fears", []))
            self.store({**files, "marks.json": marks, "settings.json": new["settings"]})
            vars(self).update(new)

    # --- a film from an older version, judged once more ---

    def again(self):
        """What judging the scenes again would change: nothing is kept yet."""
        if not self.data or not scan.older(self.data):
            raise RuntimeError("This film has already been checked again.")
        if JOBS.busy():
            raise RuntimeError(f"Matinee is still working on {JOBS.now['name'] or 'a download'}. Wait for it, or stop it first.")
        self.edit()
        if not self.offer:
            self.offer = scan.renewed(self.folder, self.info, self.data, self.quick, self.settings["own_scenes"]), self.settings["own_scenes"]
        with self.lock:
            if self.offer[1] != self.settings["own_scenes"]:
                self.offer = scan.renewed(self.folder, self.info, self.data, self.quick, self.settings["own_scenes"]), self.settings["own_scenes"]
            new, marks = self._work(self.settings, {**self.data, "wording": scan.WORDING}, self.offer[0], anew=True)
            return new, marks, {"finds": [len(self.found), len(new["found"])], "keep": [self.plan["keep"], new["plan"]["keep"]], "cuts": [len(self.plan["cuts"]), len(new["plan"]["cuts"])]}

    def renew(self):
        """Takes the new opinions over. What was there before is kept beside them, so that all of it can come back."""
        new, marks, change = self.again()
        with self.lock:
            was = {"wording": self.data.get("wording", 1), "quick": self.quick, "settings": self.settings, "marks": self.folder.read("marks.json", {}), "after": new["settings"]["picks"], "change": change}
            try:
                self.folder.write_all({scan.WAS: was})
                self.store({"quick.json": new["quick"], "marks.json": marks, "settings.json": new["settings"], "scan.json": new["data"]})   # the scan last: with it, this counts
            except OSError:
                (self.folder / scan.WAS).unlink(missing_ok=True)
                raise
            vars(self).update(new)
            self.offer = None

    def before_that(self):
        """Takes judging again back. What was chosen since then stays chosen."""
        with self.lock:
            self.edit()
            was = self.folder.read(scan.WAS)
            if not was:
                raise RuntimeError("There is nothing to bring back.")
            marks, picks, now = self.folder.read("marks.json", {}), dict(was["settings"]["picks"]), self.settings["picks"]
            for i in {**was["after"], **now}:
                if was["after"].get(i) != now.get(i):
                    x = marks.get(i) or next((x for x in self.all if x["id"] == i), None)
                    over = lambda y: x and y["kind"] == x["kind"] and y["what"] == x["what"] and min(x["b"], y["b"]) - max(x["a"], y["a"]) >= 0.5 * min(y["b"] - y["a"], x["b"] - x["a"])
                    for k in [k for k in picks if k == i or k in was["marks"] and over(was["marks"][k])]:
                        del picks[k]
                    if i in now:
                        picks[i] = now[i]
            quick = scan.described(self.folder, self.info, self.data, was["quick"], self.settings["own_scenes"])
            self.folder.write_all({scan.WAS: {**was, "quick": quick, "settings": {**self.settings, "picks": picks}, "marks": {**was["marks"], **{i: marks[i] for i in picks if i in marks and i not in was["marks"]}}}})
            self.data = {**self.data, "wording": was["wording"]}
            self.folder.write("scan.json", self.data)   # from here on it is undone, whatever happens
            self._back()
            self.all = self.found = self.plan = None
            self.edit()

    def _back(self):
        was = self.folder.read(scan.WAS) or {}
        if was:
            self.quick, self.settings = was["quick"], {**self.settings, **was["settings"]}
            try:
                self.store({"quick.json": self.quick, "marks.json": was["marks"], "settings.json": self.settings})
            except OSError:   # a full disk: done again when the film is opened next
                return
        (self.folder / scan.WAS).unlink(missing_ok=True)

    def pick(self, picks):
        """Keep, Remove and the like for some findings; None takes a choice back."""
        with self.lock:
            self.change(merged(self.settings, {"picks": picks}))
            LEARN.note(self, picks)

    def left_behind(self):
        """Tracks of the original that the new film won't have, in one sentence."""
        i, text = self.info, ("subrip", "ass", "ssa", "mov_text", "webvtt", "text")
        a = len(i["audio"]) - 1
        d = self.data or {"cues": [], "language": "en"}
        own = bool(d.get("own_cues")) and any(x["codec"] in text and x["language"].lower().split("-")[0] in tongues.CODES[d["language"]] for x in i["subs"])
        kept = " and ".join(tongues.ALL[t] for _, t in scan.tracks(d)) or "English"
        s = len(i["subs"]) - any(x["codec"] in text and x["language"] in ("eng", "en", "", "und") for x in i["subs"]) - own
        some = " and ".join(f"{n} other {what}{'s' if n > 1 else ''}" for n, what in ((a, "sound track"), (s, "subtitle track")) if n > 0)
        return f"The new film keeps the main sound and {kept} subtitles. {some[0].upper() + some[1:]} won’t be in it." if some else ""

    def view(self):
        p = self.edit()
        at = self.file(self.info.get("of") or self.id, self.info["path"])
        d = {"id": self.id, "of": self.info.get("of"), "can_try": self.info["duration"] >= tryout.WORTH and "of" not in self.info, "name": self.info["name"], "path": self.info["path"], "here": at == "here", "changed": at == "changed", "duration": self.info["duration"], "left_behind": self.left_behind(), "width": self.info["width"], "height": self.info["height"],
             "fps": float(media.fps(self.info)), "hdr": self.info["hdr"], "settings": self.settings, "extras": sorted(self.extras() - {""}), "scanned": bool(self.data), "track": self.info["aindex"], "tracks": track_names(self.info["audio"]), "job": JOBS.view(self.id), "result": self.folder.read("result.json"),
             "begun": scan.begun(self.folder, self.info), "tried": "of" not in self.info and (LIB / tryout.id_of(self.id) / "scan.json").exists()}
        if self.data:
            if scan.older(self.data):
                d["again"] = "ask"
            elif scan.judged_anew(self.folder):
                d.update(again="done", changed_by_it=(self.folder.read(scan.WAS) or {}).get("change"))
            d["hidden"] = self.folder.read("again.json", "")
            f, on = float(media.fps(self.info)), set(p["gone"])
            rev = self.folder.read("review.json", {})
            asked = sum(str(i) in rev or judge.worth_asking(q, self.data["found_words"], f, APP["depth"]) for i, q in enumerate(self.quick))
            d.update(wrong=wrong.here(self), seen=self.folder.read("seen.json", []), plan=p, story=self.story, suggest=LEARN.suggest(self.settings), short=self.data.get("short"), old=look.old(self.data) or self.data["language"] in tongues.SPOKEN and "cues_in" not in self.data, every=self.data["every"], stills=self.data["stills"], reviewed=len(rev), beats=asked, subtitles=bool(scan.lines(self.data)), own_words_known=self.data["language"] in tongues.SPOKEN and "cues_in" in self.data, own_subtitles=any(t == self.data["language"] for _, t in scan.tracks(self.data)), language=self.data["language"],
                     found=[{**{k: x[k] for k in ("id", "kind", "what", "name", "note", "by", "sure")}, "text": x.get("text", ""), **({"key": plan.said(x["text"])} if x["kind"] == "word" else {}), **plan.tied(x), "strength": x.get("strength", 0), "start": round(x["a"] / f, 2), "end": round(x["b"] / f, 2), "on": x["id"] in on, "way": plan.way(x, self.used())} for x in self.found])
        return d


MOVIES, MLOCK = {}, threading.Lock()


def movie(id):
    if not id or any(c not in "0123456789abcdef" for c in id) or not (LIB / id / "info.json").exists():
        raise KeyError("That film isn't in the library.")
    with MLOCK:
        if id not in MOVIES:
            MOVIES[id] = Movie(id)
        return MOVIES[id]


# --- long work, one at a time ---

class Job(dict):
    """One piece of work, with its own stop button, so a new one can't restart or confuse the last."""
    def __init__(self, halt, **k):
        super().__init__(**k)
        self.halt = halt

    def tick(self, stage, f, note=None):
        for s in self["stages"]:
            if s["id"] == stage:
                s["part"] = round(max(s["part"], f), 4)
        if note is not None:
            self["note"] = note


class Jobs:
    def __init__(self):
        self.now, self.halt, self.lock = None, threading.Event(), threading.Lock()

    def start(self, id, kind, stages, work):
        with self.lock:
            if self.now and self.now["state"] == "running":
                raise RuntimeError(f"Matinee is still working on {self.now['name'] or 'a download'}. Wait for it, or stop it first.")
            self.halt = threading.Event()
            name = movie(id).info["name"] if id else ""
            self.now = Job(self.halt, movie=id, name=name, kind=kind, state="running", stages=[{"id": s, "name": n, "part": 0, "weight": w} for s, n, w in stages], began=time.time(), note="", error="")
        threading.Thread(target=self._run, args=(work, self.now), daemon=False).start()

    def _run(self, work, job):
        end = {}
        try:
            work(job)
            end = {"state": "done"}
        except (scan.Stopped, render.Stopped):
            end = {"state": "stopped"}
        except judge.Refused as e:
            end = {"state": "failed", "error": str(e)}
        except Exception as e:
            traceback.print_exc()
            end = {"state": "failed", "error": plain(e)}
        models.rest()
        job.update(end)

    def busy(self):
        return bool(self.now and self.now["state"] == "running")

    def view(self, id=None):
        j = self.now
        if not j or (id and j["movie"] != id):
            return None
        whole = sum(s["weight"] for s in j["stages"])
        done = sum(s["weight"] * s["part"] for s in j["stages"]) / whole
        spent = time.time() - j["began"]
        return {**j, "stopping": j.halt.is_set(), "part": round(done, 4), "left": round(spent / done - spent) if done > 0.04 and spent > 8 else None}


JOBS = Jobs()


def plain(e):
    """Words a parent can use, in place of an operating system's error."""
    if isinstance(e, (RuntimeError, judge.Refused)):
        return str(e)
    if isinstance(e, PermissionError):
        return "You don't have permission to do that there."
    if isinstance(e, FileNotFoundError):
        return "A file it needs isn't there any more."
    if isinstance(e, OSError) and e.errno == 28:
        return "The disk is full."
    if isinstance(e, OSError) and e.strerror:
        return str(e.strerror)
    if isinstance(e, KeyError) and " " in str(e):
        return str(e).strip("'\"")   # one of our own sentences
    return "Something went wrong inside Matinee. Try again; the details are in its log."


SWITCHES = {"captions": False, "learn": False, "updates": True, "keys": True}   # what the page may switch on and off

LEAD = {"picture": 3, "sound": 5, "after": 2}   # seconds played before and after a finding


def installed_language():
    """What was chosen in the Windows installer."""
    try:
        to = (media.BUNDLE / "language.txt").read_text("utf8").strip()
    except (OSError, ValueError):
        return ""
    return to if to in languages.NAMES else ""


def load_app():
    first = {"provider": "local" if judge.local_files() else "none", "models": {}, "url": "", "home_http": "", "depth": "balanced", "seen_note": False, "text": 100, "language": "", "extras": {}, "usual": None, "lead": dict(LEAD), "told": "", "language_asked": False, **SWITCHES}
    try:
        had = json.loads((media.ROOT / "app.json").read_text("utf8"))
        if "extras" not in had:   # from before 1.1.0, when this was on for everyone: it stays on where a question was answered
            had["learn"] = bool(had.get("learn", True)) and learn.Learn().answered()
        return {**first, **had}
    except (OSError, ValueError, TypeError):
        return {**first, "learn": learn.Learn().answered()}


APP = load_app()
LEARN = learn.Learn(lambda: APP["learn"])


def save_app():
    media.ROOT.mkdir(parents=True, exist_ok=True)
    scan.Folder(media.ROOT).write("app.json", APP)   # whole or not at all


def needs_model(k, model):
    if k in judge.PROVIDERS and k not in ("local", "custom") and not (model or judge.PROVIDERS[k]["model"]):
        raise RuntimeError("Type the name of a model first. “Try it” lists the ones your key can use.")


def client():
    k = APP["provider"]
    needs_model(k, APP["models"].get(k, ""))
    return judge.connect(k, load_key(k), APP["models"].get(k, ""), APP["url"], APP["home_http"])


def address(url, key):
    """Refuses an address nothing may be sent to. One that doesn't answer now may be right later."""
    try:
        judge.reach(url or judge.PROVIDERS["custom"]["url"], bool(key), url == APP["home_http"])
    except judge.Refused:
        raise
    except RuntimeError:
        pass


def go_through(m, track, tick, stop):
    """Scans the film. scan.scan() works beside an older result and replaces it only once it is complete, so what must
    survive a stop is untouched here too. Returns the old second look's answers per stretch, for the same sound track."""
    info = {**m.info, "aindex": track}
    old = m.folder.read("review.json", {}) if m.data and track == m.info["aindex"] else {}
    answers = {tuple(q["frames"]): old[str(i)] for i, q in enumerate(m.quick or []) if str(i) in old}
    if "of" not in info:
        tryout.bring(m, LIB)
    scan.scan(m.folder, info, m.settings["own_words"], tick, stop, tryout.lend(m, info, LIB))
    with m.lock:
        (m.folder / "review.json").unlink(missing_ok=True)   # its answers are numbered by the old stretches
        m.info = info
        m._load()
        if m.settings["own_scenes"]:   # the scan doesn't know of them
            m.quick = scan.quick_findings(m.folder, info, m.data, m.settings["own_scenes"])
            m.folder.write("quick.json", m.quick)
    if "of" not in info:   # only now: this looks for new own words in the new scan
        tryout.bring(m, LIB)   # it may have been changed meanwhile
        with MLOCK:
            MOVIES.pop(tryout.id_of(m.id), None)
        tryout.drop(m.id, LIB)
    return answers


def catch_up(m):
    """What was changed in the ten minutes comes along whenever the whole film is opened, unless just this film is being worked on."""
    if "of" not in m.info and not (JOBS.busy() and JOBS.now["movie"] in (m.id, tryout.id_of(m.id))):
        tryout.bring(m, LIB)


def start_scan(m, only_review=False, track=None):
    track = m.info["aindex"] if track is None else track
    if track is not None and track not in [s["index"] for s in m.info["audio"]]:
        raise RuntimeError("That sound track isn't in the film.")
    if not only_review:
        m.must_be_here()
    using = APP["provider"] != "none"
    stages = ([] if only_review else list(scan.STAGES)) + ([("review", "Checking each scene again, more carefully", 1.0)] if using else [])
    if only_review and not using:
        raise RuntimeError("Choose who does the second look first.")

    if APP["provider"] == "custom":
        address(APP["url"], load_key("custom"))   # a question to the person belongs before an hour of work, not after it

    def work(job):
        m.edit()   # notes down what each Keep and Remove is about, before the findings change
        answers = {}
        if not only_review:
            answers = go_through(m, track, job.tick, job.halt.is_set)
            models.rest()
            m.edit()
        try:
            with media.awake():
                look(job)
        finally:   # where the new second look has no answer, the old one for the same stretch still counts
            if answers:
                with m.lock:
                    now = m.folder.read("review.json", {})
                    m.folder.write("review.json", {**{str(i): answers[tuple(q["frames"])] for i, q in enumerate(m.quick) if tuple(q["frames"]) in answers}, **now})
                    m.found = m.plan = None

    def look(job):
        if using:
            c = client()   # after the scan, so both never fill the memory together
            r = judge.review(m.folder, m.info, m.data, m.quick, c, APP["depth"], m.settings["own_scenes"], lambda x, note: job.tick("review", x, note), job.halt.is_set)
            job.tick("review", 1)
            if r["unanswered"] and not job.halt.is_set():
                no, other = r["declined"], r["unanswered"] - r["declined"]
                why = ([f"The helper declined to look at {no} of {r['asked']} moments, which happens with violent or sexual pictures. Another helper, or the one on this computer, may do it."] if no else []) \
                    + ([f"{other} of {r['asked']} moments got no answer ({(r['trouble'] or ['no reason given'])[0]}). Run the second look again to fill them in."] if other else [])
                job["note"] = " ".join(why + ["The fast result is used there."])
            elif not job.halt.is_set():
                job["note"] = ""
            with m.lock:
                m.found = m.plan = None
    if not (m.folder / "settings.json").exists():   # what it begins with stays, whatever becomes usual later
        m.store({"settings.json": m.settings})
    JOBS.start(m.id, "review" if only_review else "scan", stages, work)


def whole_only(m):
    if "of" in m.info:
        raise RuntimeError("This is only a try of ten minutes. Go through the whole film first.")


def start_export(m, dest):
    whole_only(m)
    m.must_be_here()
    dest = Path(m.info["path"]).parent / Path(tidy(dest)).expanduser()   # a bare name lands beside the original
    if dest.suffix.lower() not in (".mkv", ".mp4"):
        raise RuntimeError("Choose a name that ends in .mkv or .mp4.")
    if not dest.parent.is_dir():
        raise RuntimeError("That folder doesn't exist.")
    try:   # better now than after half an hour of work
        t = dest.parent / f".matinee-{secrets.token_hex(4)}"
        t.touch()
        t.unlink()
    except OSError:
        raise RuntimeError("You can't save in that folder. Choose another one.") from None
    p, s = copy.deepcopy(m.edit()), copy.deepcopy(m.settings)

    def work(job):
        r = render.export(m.folder, m.info, m.data, p, s, dest, job.tick, job.halt.is_set)
        m.folder.write("result.json", r)
    JOBS.start(m.id, "export", [("sound", "Removing words from the sound", 0.25), ("picture", "Making the new film", 1.0), ("check", "Checking the finished film", 0.03)], work)


def fetch(url, to, size, sha, tick=lambda f: None, stop=lambda: False):
    """Downloads one file, carries on where a stopped download left off, and only accepts exactly the file we know."""
    part = to.with_name(to.name + ".part")
    got = part.stat().st_size if part.exists() else 0
    if got > size:
        got = 0
    if got < size:
        q = urllib.request.Request(url, headers={"User-Agent": "Matinee", **({"Range": f"bytes={got}-"} if got else {})})
        try:
            with urllib.request.urlopen(q, timeout=60, context=media.trust()) as r:
                got = got if r.status == 206 else 0
                with open(part, "ab" if got else "wb") as o:
                    while b := r.read(1 << 20):
                        o.write(b)
                        got += len(b)
                        tick(min(1, got / size))
                        if stop():
                            raise scan.Stopped()
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError):
            got = -1
    if got < size:
        raise RuntimeError("The download was cut off. Check your internet connection and try again; it carries on from here.")
    with open(part, "rb") as o:
        if got != size or hashlib.file_digest(o, "sha256").hexdigest() != sha:
            o.close()
            part.unlink()
            raise RuntimeError("The download arrived damaged, so it was thrown away. Try again.")
    part.replace(to)


def start_download():
    d = media.ROOT / "models/vlm"
    d.mkdir(parents=True, exist_ok=True)

    left = sum(size - (d / (name + ".part")).stat().st_size if (d / (name + ".part")).exists() else size for name, _, size, _ in LOCAL_MODEL if not (d / name).exists())
    if shutil.disk_usage(d).free < left + 1e9:
        raise RuntimeError(f"This needs {left / 1e9 + 1:.1f} GB of free space, and only {shutil.disk_usage(d).free / 1e9:.1f} GB is left.")

    def work(job):
        with media.awake():
            for name, url, size, sha in LOCAL_MODEL:
                if (d / name).exists():
                    job.tick(name, 1)
                    continue
                fetch(url, d / name, size, sha, lambda f: job.tick(name, f), job.halt.is_set)
        APP["provider"] = "local"
        save_app()
    JOBS.start("", "download", [("model.gguf", "Downloading the helper that checks scenes", 0.8), ("eyes.gguf", "Downloading the part that sees pictures", 0.2)], work)


# --- the window's questions ---

def places():
    out = [{"name": "Home", "path": str(Path.home())}]
    for n in ("Videos", "Movies", "Downloads", "Desktop"):
        if (Path.home() / n).is_dir():
            out.append({"name": n, "path": str(Path.home() / n)})
    if media.WIN:
        out += [{"name": f"{c}:", "path": f"{c}:\\"} for c in string.ascii_uppercase if Path(f"{c}:\\").exists()]
    else:
        for base in (Path("/run/media") / os.environ.get("USER", "-"), Path("/media") / os.environ.get("USER", "-"), Path("/Volumes")):
            if base.is_dir():
                out += [{"name": p.name, "path": str(p)} for p in sorted(base.iterdir()) if p.is_dir()]
    return out


def browse(d):
    p = Path(tidy(d)).expanduser()
    if not p.is_dir():
        raise RuntimeError("That folder can't be opened.")
    dirs, files = [], []
    try:
        for e in os.scandir(p):
            try:
                if e.name.startswith((".", "$")):
                    continue
                if e.is_dir():
                    dirs.append({"name": e.name, "path": e.path})
                elif e.name.lower().endswith(media.EXTS):
                    files.append({"name": e.name, "path": e.path, "size": e.stat().st_size})
            except OSError:
                continue
    except PermissionError:
        raise RuntimeError("You don't have permission to open that folder.") from None
    key = lambda x: x["name"].lower()
    return {"path": str(p), "up": str(p.parent) if p.parent != p else None, "dirs": sorted(dirs, key=key), "files": sorted(files, key=key), "places": places()}


def about():
    lib, used = [], dict.fromkeys(plan.EXTRAS, 0)
    for d in LIB.iterdir() if LIB.is_dir() else []:
        i = scan.Folder(d).read("info.json")
        if i and "of" not in i:
            at = Movie.file(d.name, i["path"])
            lib.append({"id": d.name, "name": i["name"], "duration": i["duration"], "scanned": (d / "scan.json").exists(), "here": at == "here", "changed": at == "changed", "when": d.stat().st_mtime})
            for k in (earlier_settings(scan.Folder(d)) or {}).get("extras", []):
                used[k] += 1
    gb = lambda p: sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.is_dir() else 0
    if not lib and APP["told"] != VERSION:   # new here: nothing has changed for this person
        APP["told"] = VERSION
        save_app()
    return {"version": VERSION, "fresh": APP["told"] != VERSION, "ask_language": not (lib or APP["language"] or APP["language_asked"] or installed_language()), "movies": sorted(lib, key=lambda m: -m["when"]), "job": JOBS.view(), "app": APP, "used": used, "space": gb(LIB),
            "providers": [{"id": k, "name": v["name"], "note": v["note"], "ready": bool(judge.local_files()) if k == "local" else bool(judge.claude_path()) if k == "claude-code" else bool(load_key(k)) or k == "custom", "model": APP["models"].get(k) or v["model"]} for k, v in judge.PROVIDERS.items()],
            "learned": LEARN.count(), "update": news.newer() if APP["updates"] else None, "can_update": bool(update.here()), "update_failed": update.FAILED, "ending": media.ENDING, "can_run_local": judge.engine_works(), "picker": bool(window.CHOOSE), "window": window.KIND,
            "catalog": {"blind": [k for k, v in catalog.SCENES.items() if k not in ("flashing", "loud") and not v[3] and not v[4]], "scenes": {k: v[:3] for k, v in catalog.SCENES.items()}, "words": {k: v[:2] for k, v in catalog.WORDS.items()}, "weight": catalog.WEIGHT, "presets": catalog.PRESETS, "fears": fears.listed(), "examples": tongues.EXAMPLES}}


HALL = stream.Hall()


def home(b):
    """Phone and TV at home, as the window asks for it."""
    do = b.get("do")
    if do == "on":
        SHARE.start(b.get("film") or SHARE.film, b.get("ip", ""))
    elif do == "off":
        SHARE.stop()
    elif do == "film":
        SHARE.choose(b.get("film"))
    elif do == "invite":
        SHARE.invite(b.get("role"))
    elif do == "remove":
        SHARE.remove(b.get("device"))
    return SHARE.view()


def show_in_folder(path):
    p = Path(path)
    if media.WIN:
        subprocess.Popen(["explorer", "/select,", str(p)])
    else:
        subprocess.Popen(["open", "-R", str(p)] if sys.platform == "darwin" else ["xdg-open", str(p.parent)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


CLIPS, NAP = threading.Lock(), [None]


def nap():
    """Previews come in bursts, so the models stay for a minute after the last one, then give their memory back."""
    def go():
        with CLIPS:
            if not JOBS.busy():
                models.rest()
    if NAP[0]:
        NAP[0].cancel()
    NAP[0] = threading.Timer(60, go)
    NAP[0].daemon = True
    NAP[0].start()


def clip(m, b):
    p, f = m.edit(), float(media.fps(m.info))
    if b.get("cut"):
        c = next((c for c in p["cuts"] if c["id"] == b["cut"]), None)
        if not c:
            raise RuntimeError("This join changed in another window. The list is up to date again now.")
        at = (c["a"], c["b"])
    else:
        at = (int(float(b["a"]) * f), int(float(b["b"]) * f))
    edited = bool(b.get("edited", True))
    side = 4.0 if edited or at[1] - at[0] < 40 * f else 1.0
    key = hashlib.sha1(json.dumps([VERSION, m.info["aindex"], at, edited, *(p.get(k) for k in stream.CHANGES)]).encode()).hexdigest()[:12]
    name = f"clip-{key}.mp4"
    with CLIPS:
        if not (m.folder / name).exists():
            old = sorted(m.folder.dir.glob("clip-*.mp4"), key=lambda x: x.stat().st_mtime)
            for x in old[:-20]:
                x.unlink(missing_ok=True)
            part = m.folder / f"clip-{key}.part.mp4"
            render.preview(m.folder, m.info, m.data, p, m.settings, at, part, edited, side)
            part.replace(m.folder / name)
            nap()
    return {"url": f"/media/{m.id}/{name}"}


def mark(m, b):
    """A box drawn on one picture of a shot. It is followed through that shot; without a box, all of the picture is blurred again."""
    here = track.shot(m.data, int(b["at"]))
    box = check_box(b) if b.get("box") else None
    if box:
        track.find(m.folder, m.info, m.data, box)
    with m.lock:
        was = m.settings
        m.change({**m.settings, "boxes": [x for x in m.settings["boxes"] if not here[0] <= x["at"] < here[1]] + ([box] if box else [])})
        return was


def lost(m, b):
    """What is said in a cut, or the pictures that could go with one of its lines."""
    m.edit()
    s = {**m.settings, "lines": []}
    p, seams = plan.make(m.folder, m.info, m.data, m.found, s), plan.Seams(m.folder, m.info, m.data)
    if "line" not in b:
        return lines.offer(m.folder, m.info, m.data, p, seams, m.found, s, lambda x: plan.wanted(x, s), int(b["at"]))
    with CLIPS:
        try:
            return {"pictures": lines.pictures(m.folder, m.info, m.data, p, seams, {k: float(b["line"][k]) for k in "ab"}, None if b.get("own") is None else int(b["own"]))}
        finally:
            nap()


def post(path, b):
    if path == "home":
        return home(b)
    if path == "pick":   # the system's own Open or Save window; the page then sends the path like a typed one
        return {"path": window.choose(b.get("save") is True, tidy(b.get("where") or ""))}
    if path == "show-window":
        if b.get("film"):
            window.FILMS.put(tidy(b["film"]))
        window.SHOW.set()
        return {}
    if path == "open":
        m = Movie.open(b["path"])
        with MLOCK:
            m = MOVIES.setdefault(m.id, m)
        return m.view()
    if path == "app":
        k = b.get("provider")
        needs_model(k, str(b.get("model", APP["models"].get(k, ""))).strip())   # before anything is saved
        if k == "custom" and "url" in b:
            address(str(b["url"]).strip()[:300], b.get("key") or load_key(k))
        if b.get("provider") in (*judge.PROVIDERS, "none"):
            APP["provider"] = b["provider"]
        if b.get("depth") in ("balanced", "thorough"):
            APP["depth"] = b["depth"]
        if "model" in b and b.get("provider") in judge.PROVIDERS:
            APP["models"][b["provider"]] = str(b["model"]).strip()[:120]
        if "url" in b:
            APP["url"] = str(b["url"]).strip()[:300]
        if "key" in b and b.get("provider") in ("anthropic", "openai", "gemini", "custom"):
            save_key(b["provider"], b["key"])
        APP["seen_note"] = bool(b.get("seen_note", APP.get("seen_note")))
        save_app()
        return about()
    if path == "home-http":   # the person's yes to this one address
        APP["home_http"] = str(b["url"]).strip()[:300]
        save_app()
        return {}
    if path == "unlearn":
        LEARN.forget()
        return about()
    if path == "website":
        webbrowser.open(news.SITE)
        return {}
    if path == "text":
        APP["text"] = b["size"] if b.get("size") in (100, 125, 150) else 100
        save_app()
        return {"app": APP}
    if path == "language":
        APP["language"] = b["to"] if b.get("to") in languages.NAMES else ""
        APP["language_asked"] = True
        save_app()
        return {"app": APP}
    if path == "switch":
        if b.get("name") not in SWITCHES:
            raise KeyError(path)
        APP[b["name"]] = b.get("on") is True
        save_app()
        return {"app": APP}
    if path == "told":   # what is new in this version was read
        APP["told"] = VERSION
        save_app()
        return {"app": APP}
    if path == "lead":
        APP["lead"] = {k: min(10, max(0, int(b.get(k, APP["lead"].get(k, v))))) for k, v in LEAD.items()}
        save_app()
        return {"app": APP}
    if path == "extra":
        if b.get("name") not in plan.EXTRAS:
            raise KeyError(path)
        APP["extras"] = {**APP["extras"], b["name"]: b.get("on") is True}
        save_app()
        for m in list(MOVIES.values()):
            with m.lock:
                m.plan = None
        return {"app": APP}
    if path == "wrong-list":
        return {"list": wrong.read(), "text": wrong.text(b.get("names") is True)}
    if path == "wrong-drop":
        wrong.drop(b.get("film"), b.get("id"))
        return {"list": wrong.read()}
    if path == "wrong-save":
        return {"file": wrong.save(b.get("text") or wrong.text())}
    if path == "wrong-page":   # opens it in the browser; the person sends it there, or not
        webbrowser.open(wrong.page(b.get("text", "")))
        return {}
    if path == "usual":   # what new films begin with; nothing given: Matinee's own again
        APP["usual"] = {k: v for k, v in movie(b["id"]).settings.items() if k in USUAL} if b.get("id") else None
        save_app()
        return {"app": APP}
    if path == "test":
        k = b.get("provider")   # what is on the screen, saved or not
        if k not in judge.PROVIDERS:
            raise RuntimeError("Choose one first.")
        if k == "local":
            return {"ok": bool(judge.local_files())}
        secret, url = str(b.get("key") or "").strip() or load_key(k), str(b.get("url") or "").strip()[:300]
        if k == "custom":
            address(url, secret)   # asks about the address as it was typed, not about a page below it
        c = judge.connect(k, secret, str(b.get("model") or "").strip(), url, APP["home_http"])
        names = c.models()
        if k == "claude-code":
            from PIL import Image
            import io
            o = io.BytesIO()
            Image.new("RGB", (64, 64), "gray").save(o, "JPEG")
            judge.parse(c.ask(o.getvalue(), "Stills 1 to 1. A test picture."), [0])
        return {"ok": True, "models": names}
    if path == "download":
        start_download()
        return {}
    if path == "update":
        update.start(JOBS, fetch)
        return {}
    if path == "stop":
        JOBS.halt.set()
        return {}
    if path == "show":
        show_in_folder((movie(b["id"]).folder.read("result.json") or {})["file"])
        return {}
    m = movie(b.get("id"))
    if path == "settings":
        with m.lock:
            new, left = stepped(m.settings, b["steps"]) if "steps" in b else (merged(m.settings, b), 0)
            was = m.settings
            m.change(new)
            LEARN.note(m, {x["at"][1]: x["to"] for x in steps(was, new) if x["at"][0] == "picks"})
            return {**m.view(), "left": left}
    elif path == "learned":   # the person's answer to a suggestion
        with m.lock:
            was = m.settings
            new = LEARN.answer(was, b.get("yes") is True, m.change)
            return {**m.view(), "did": steps(was, m.settings) if new else []}
    elif path == "again":   # an older film: what judging its scenes again would change, and then doing or undoing it
        if b.get("do") == "yes":
            m.renew()
        elif b.get("do") == "back":
            m.before_that()
        elif b.get("do") == "hide":
            m.store({"again.json": b.get("what") if b.get("what") in ("ask", "done") else ""})
        else:
            return m.again()[2]
    elif path == "lost":
        return lost(m, b)
    elif path == "seen":   # looked at, so that one can stop and go on another day
        with m.lock:
            m.store({"seen.json": list(dict.fromkeys(str(i)[:20] for i in b["ids"]))[:20000]})
        return {}
    elif path == "wrong":   # not right: it stays in the film, and is remembered here
        ids, on = [str(i)[:20] for i in b["ids"]], b.get("on") is True
        with m.lock:
            was = m.settings
            m.change(merged(was, {"picks": {i: "keep" if on else None for i in ids}}))
            try:
                wrong.note(m, ids, on, VERSION)
            except OSError:
                m.change(was)
                raise
            return {**m.view(), "did": steps(was, m.settings)}
    elif path == "box":
        was = mark(m, b)
        return {**m.view(), "did": steps(was, m.settings)}
    elif path == "scan":
        start_scan(m, bool(b.get("only_review")), b.get("track"))
    elif path == "export":
        start_export(m, b["dest"])
    elif path == "clip":
        return clip(m, b)
    elif path == "whole":   # from the ten minutes on to the whole film
        if "of" in m.info:
            m = movie(m.info["of"])
        catch_up(m)
    elif path == "try":
        m.must_be_here()
        id = tryout.begin(m, float(b.get("at") or 0), LIB)
        with MLOCK:
            MOVIES.pop(id, None)
        m = movie(id)
        if not m.data:
            start_scan(m)
    elif path == "edl":
        whole_only(m)
        m.must_be_here()
        d = Path(m.info["path"]).with_suffix(".edl")
        if d.exists() and not b.get("replace"):
            return {"exists": d.name}
        d.write_text(render.edl(m.edit(), float(media.fps(m.info))), "utf8")
        return {"file": str(d)}
    elif path == "summary":
        m.must_be_here()
        return summary.save(m, b.get("replace") is True, b.get("lang", "en"))
    elif path == "subtitles":
        whole_only(m)
        return captions.save(m, b.get("replace") is True)
    elif path == "forget":
        if JOBS.busy() and JOBS.now["movie"] in (m.id, tryout.id_of(m.id)):
            raise RuntimeError("Stop the work on this film first.")
        with MLOCK:
            MOVIES.pop(m.id, None)
        shutil.rmtree(m.folder.dir, ignore_errors=True)
        tryout.drop(m.id, LIB)
        for id in (m.id, tryout.id_of(m.id)):
            LEARN.drop(id)
        return about()
    else:
        raise KeyError(path)
    return m.view()


def mine_alone(peer):
    """On Linux everyone on the computer can read a browser's address in the list of programs, key and all. So the caller must also be this person."""
    if sys.platform != "linux":
        return True
    ip = f"{int.from_bytes(bytes(map(int, peer[0].split('.'))), sys.byteorder):08X}"
    port = f":{peer[1]:04X}"
    for _ in range(20):   # the list isn't read in one piece: while others come and go, a line can be missed
        try:
            for table, at in (("tcp", ip + port), ("tcp6", "0000000000000000FFFF0000" + ip + port)):
                with open("/proc/net/" + table) as f:
                    for x in map(str.split, f):
                        if x[1] == at and x[3] != "06":   # 06: an ended connection that used the same number; it belongs to nobody
                            return int(x[7]) == os.getuid()
        except OSError:
            return True
        time.sleep(0.01)
    return False


PAGE = ("/", "/base.js", "/text.js", "/access.js", "/edit.js", "/player.js", "/review.js", "/picture.js", "/limits.js", "/scenes.js", "/own.js", "/keys.js", "/care.js", "/more.js", "/app.js", "/style.css", "/icon.svg")
HERE = ("127.0.0.1", "localhost", window.NAME)   # names that only ever mean this computer


class Answers(BaseHTTPRequestHandler):
    """Sends files and data: for the window here, and for paired devices in share.py."""
    protocol_version = "HTTP/1.1"
    policy = "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"

    def log_message(self, *a):
        pass

    def _language(self):
        return languages.choose(APP["language"] or installed_language(), self.headers.get("accept-language"))

    def _json(self, d, code=200):
        self._bytes(json.dumps(d).encode(), "application/json", code)

    def _bytes(self, b, kind, code=200):
        self.send_response(code)
        self.send_header("content-type", kind)
        self.send_header("content-length", str(len(b)))
        self.send_header("cache-control", "no-store")
        if kind.startswith("text/html"):
            self.send_header("content-security-policy", self.policy)
        self.end_headers()
        self.wfile.write(b)

    def _file(self, p, cache=False):
        size = p.stat().st_size
        a, z, code = 0, size - 1, 200
        r = re.fullmatch(r"bytes=([0-9]{0,18})-([0-9]{0,18})", self.headers.get("range", ""))
        if r and r[0] != "bytes=-":
            x, y = r.groups()
            a, z = (int(x), min(int(y), size - 1) if y else size - 1) if x else (max(0, size - int(y)), size - 1)
            code = 206
            if a > z:
                self.send_response(416)
                self.send_header("content-range", f"bytes */{size}")
                self.send_header("content-length", "0")
                return self.end_headers()
        self.send_response(code)
        self.send_header("content-type", {".js": "text/javascript", ".css": "text/css", ".html": "text/html; charset=utf-8", ".svg": "image/svg+xml"}.get(p.suffix) or mimetypes.guess_type(p.name)[0] or "application/octet-stream")
        self.send_header("content-length", str(z - a + 1))
        self.send_header("accept-ranges", "bytes")
        self.send_header("cache-control", "max-age=86400" if cache else "no-store")
        self.send_header("x-content-type-options", "nosniff")
        if p.suffix == ".html":
            self.send_header("content-security-policy", self.policy)
        if code == 206:
            self.send_header("content-range", f"bytes {a}-{z}/{size}")
        self.end_headers()
        with open(p, "rb") as f:
            f.seek(a)
            left = z - a + 1
            while left > 0 and (b := f.read(min(left, 1 << 18))):
                self.wfile.write(b)
                left -= len(b)


SHARE = share.Share(Answers, lambda: HALL, movie)


class Handler(Answers):
    key = ""

    def _allowed(self, q):
        if not mine_alone(self.client_address):
            return False
        host = (self.headers.get("host") or "").rsplit(":", 1)[0]
        mine = self.headers.get("x-matinee") or q.get("k", [""])[0]
        origin = urllib.parse.urlsplit(self.headers.get("origin") or "").hostname
        return (origin in (None, *HERE)) and host in HERE and secrets.compare_digest(mine.encode(), Handler.key.encode())

    def _here(self):
        """The page holds this line open for as long as its window lives."""
        self.close_connection = True
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.send_header("cache-control", "no-store")
        self.end_headers()
        with window.ONE_PAGE:
            window.PAGES["open"] += 1
        try:
            mine = window.PAGES["round"]
            while True:
                if window.PAGES["round"] != mine:
                    self.wfile.write(b"event: bye\ndata:\n\n")
                    return
                try:   # a film given to the program from outside, for whichever page comes first
                    say = f"data: {json.dumps(window.FILMS.get(timeout=0.5))}\n\n".encode()
                except queue.Empty:
                    say = b": here\n\n"
                self.wfile.write(say)
                self.wfile.flush()
        finally:
            with window.ONE_PAGE:
                window.PAGES["open"] -= 1
                window.PAGES["seen"] = time.time()

    def handle_one_request(self):
        self.policy = type(self).policy   # one line carries many requests; what one of them set is not for the next
        super().handle_one_request()

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        q, path = urllib.parse.parse_qs(u.query), urllib.parse.unquote(u.path)
        try:
            if path in PAGE:   # the page itself holds nothing private
                return self._file(WEB / ("index.html" if path == "/" else path[1:]))
            if path == "/lang.js":
                return self._bytes(languages.script(self._language()), "text/javascript")
            if not self._allowed(q):
                return self._json({"error": "Not allowed"}, 403)
            if path == "/api/here":
                return self._here()
            if path == "/api/job":
                return self._json({"job": JOBS.view()})
            if path == "/api/about":
                return self._json(about())
            if path == "/api/browse":
                return self._json(browse(q.get("dir", [""])[0]))
            if path == "/api/captions":
                return self._json(captions.original(movie(q["id"][0])))
            if path == "/api/summary":
                self.policy = "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'self'"
                return self._bytes(summary.page(summary.facts(movie(q["id"][0])), self._language()).encode(), "text/html; charset=utf-8")
            if path == "/api/movie":
                m = movie(q["id"][0])
                catch_up(m)
                return self._json(m.view())
            if path.startswith("/media/"):
                _, _, id, *rest = path.split("/")
                base = movie(id).folder.dir.resolve()
                p = base.joinpath(*rest).resolve()
                if base in p.parents and p.suffix in (".jpg", ".mp4") and p.is_file():
                    return self._file(p, p.suffix == ".jpg")
            self._json({"error": "Not found"}, 404)
        except (BrokenPipeError, ConnectionError):
            pass
        except Exception as e:
            if not isinstance(e, (RuntimeError, KeyError, OSError)):
                traceback.print_exc()
            self._json({"error": plain(e)}, 400)

    def do_POST(self):
        try:
            body = self.rfile.read(max(0, min(int(self.headers.get("content-length") or 0), 4 << 20)))
            if not self._allowed({}):
                return self._json({"error": "Not allowed"}, 403)
            path, got = self.path.removeprefix("/api/"), []

            def work():
                try:
                    got[:] = post(path, json.loads(body or b"{}")), 200
                except Exception as e:
                    if not isinstance(e, (RuntimeError, judge.Refused, KeyError, OSError)):
                        traceback.print_exc()
                    got[:] = {"error": plain(e), "failed": True, **({"home": e.url} if isinstance(e, judge.AtHome) else {})}, 400
            if path not in ("pick", "clip", "box", "lost", "again"):
                work()
                return self._json(*got)
            t = threading.Thread(target=work, daemon=True)
            t.start()
            t.join(QUIET)
            if not t.is_alive():
                return self._json(*got)
            # Someone looks around in the file window, or a preview takes long. A web view gives up after a minute of silence, so blanks go out until the answer is there.
            self.close_connection = True
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            while t.is_alive():
                self.wfile.write(b" ")
                t.join(QUIET)
            self.wfile.write(json.dumps(got[0]).encode())
        except (BrokenPipeError, ConnectionError):
            pass


# --- start ---

QUIET = 10   # seconds without an answer before blanks go out


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self):
        """Python's own version also looks up this computer's name, which is slow and makes macOS ask about the home network."""
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = "127.0.0.1", self.server_address[1]

    def handle_error(self, request, address):
        """A page that closes in the middle of an answer is nothing to write down."""
        if not isinstance(sys.exc_info()[1], ConnectionError):
            traceback.print_exc()


def serve(port=0, key=None):
    Handler.key = key or secrets.token_urlsafe(24)
    s = Server(("127.0.0.1", port), Handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, f"http://127.0.0.1:{s.server_address[1]}/#{Handler.key}"


def main():
    update.tidy()
    news.keep_asking(lambda: APP["updates"])
    return window.main(serve, JOBS)
