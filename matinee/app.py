"""The local app: a small server only this computer can reach, and a window that shows it."""
import copy
import hashlib
import json
import mimetypes
import os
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
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import VERSION, catalog, judge, media, models, plan, render, scan

WEB = Path(__file__).parent / "web"
LIB = media.ROOT / "library"
LOCAL_MODEL = [("model.gguf", "https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/resolve/main/Qwen3.5-4B-Q4_K_M.gguf"), ("eyes.gguf", "https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/resolve/main/mmproj-F16.gguf")]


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
    if media.WIN:
        f.write_bytes(_dpapi(data, True))
    else:
        os.close(os.open(f, os.O_CREAT | os.O_WRONLY, 0o600))
        os.chmod(f, 0o600)
        f.write_bytes(data)


def load_key(kind):
    try:
        b = (media.ROOT / "keys" / kind).read_bytes()
        return (_dpapi(b, False) if media.WIN else b).decode()
    except OSError:
        return ""


# --- movies ---

def fresh_settings():
    p = catalog.PRESETS["little"]
    return {"preset": "little", "scenes": dict(p["scenes"]), "words": dict(p["words"]), "own_words": [], "own_scenes": [], "picks": {}, "mine": [], "word_way": "lift", "quality": "good"}


def merged(old, b):
    """Two windows can be open: each sends only what it changed, so neither undoes the other."""
    s = {**old, **b.get("settings", {})}
    s["picks"] = {k: v for k, v in {**s["picks"], **b.get("picks", {})}.items() if v}
    s["mine"] = [m for m in s["mine"] if m["id"] not in b.get("mine_drop", [])] + b.get("mine_add", [])
    return s


def check_settings(s):
    """Only known fields and sane values get in, whatever the window sends."""
    d = fresh_settings()
    num = lambda x, lo, hi: min(hi, max(lo, x))
    d["preset"] = s.get("preset") if s.get("preset") in catalog.PRESETS else "custom"
    d["scenes"] = {c: int(num(int(s.get("scenes", {}).get(c, 0)), 0, 4)) for c in catalog.SCENES}
    d["words"] = {w: bool(s.get("words", {}).get(w)) for w in catalog.WORDS}
    for k in ("own_words", "own_scenes"):
        d[k] = list(dict.fromkeys(re.sub(r"\s+", " ", str(x)).strip().lower()[:60] for x in s.get(k, []) if str(x).strip()))[:60]
    d["picks"] = {str(k): v for k, v in s.get("picks", {}).items() if v in ("keep", "remove")}
    d["mine"] = [{"id": str(m["id"])[:20], "way": "mute" if m.get("way") == "mute" else "cut", "a": float(m["a"]), "b": float(m["b"])} for m in s.get("mine", []) if float(m["b"]) > float(m["a"]) >= 0]
    d["word_way"] = "cut" if s.get("word_way") == "cut" else "lift"
    d["quality"] = s.get("quality") if s.get("quality") in ("best", "good", "small") else "good"
    return d


def tidy(path):
    return str(path).strip().strip("\"'").strip() or str(Path.home())


class Movie:
    def __init__(self, id):
        self.id, self.folder, self.lock = id, scan.Folder(LIB / id), threading.RLock()
        self.info = self.folder.read("info.json")
        self.settings = self.folder.read("settings.json") or fresh_settings()
        self._load()

    def _load(self):
        self.data, self.quick = self.folder.read("scan.json"), self.folder.read("quick.json")
        self.found = self.plan = None

    @classmethod
    def open(cls, path):
        try:
            p = Path(tidy(path)).expanduser().resolve(strict=True)
        except OSError:
            raise RuntimeError("There is no file there.") from None
        if not p.is_file():
            raise RuntimeError("That isn't a file.")
        st = p.stat()
        id = hashlib.sha1(os.fsencode(p) + f"|{st.st_size}|{int(st.st_mtime)}".encode()).hexdigest()[:16]
        new = not (LIB / id / "info.json").exists()
        info = media.probe(p) if new else None
        m = cls(id)
        if new:
            m.info = info
            m.folder.write("info.json", info)
        return m

    def edit(self):
        with self.lock:
            if self.data and self.plan is None:
                self.found = plan.findings(self.folder, self.info, self.data, self.quick)
                self.plan = plan.make(self.folder, self.info, self.data, self.found, self.settings)
            return self.plan

    def change(self, s):
        with self.lock:
            s = check_settings(s)
            s["mine"] = [{**m, "b": min(m["b"], self.info["duration"])} for m in s["mine"] if m["a"] < self.info["duration"]]
            words, scenes = s["own_words"] != self.settings["own_words"], s["own_scenes"] != self.settings["own_scenes"]
            self.settings = s
            self.folder.write("settings.json", s)
            if self.data and words:
                keep = [w for w in self.data["found_words"] if w["what"] != "custom"]
                mine = scan.find_words(self.data["words"], self.data["cues"], s["own_words"], listed=False) if s["own_words"] else []
                self.data["found_words"] = sorted(keep + mine, key=lambda w: w["start"])
                self.folder.write("scan.json", self.data)
            if self.data and scenes:
                self.quick = scan.quick_findings(self.folder, self.info, self.data, s["own_scenes"])
                self.folder.write("quick.json", self.quick)
            if words or scenes:
                self.found = None
            self.plan = plan.make(self.folder, self.info, self.data, self.found, s) if self.data and self.found is not None else None
            self.edit()

    def left_behind(self):
        """Tracks of the original that the new film won't have, in one sentence."""
        i, text = self.info, ("subrip", "ass", "ssa", "mov_text", "webvtt", "text")
        a = len(i["audio"]) - 1
        s = len(i["subs"]) - any(x["codec"] in text and x["language"] in ("eng", "en", "", "und") for x in i["subs"])
        some = " and ".join(f"{n} other {what}{'s' if n > 1 else ''}" for n, what in ((a, "sound track"), (s, "subtitle track")) if n > 0)
        return f"The new film keeps the main sound and English subtitles. {some[0].upper() + some[1:]} won’t be in it." if some else ""

    def view(self):
        p = self.edit()
        d = {"id": self.id, "name": self.info["name"], "path": self.info["path"], "here": Path(self.info["path"]).exists(), "duration": self.info["duration"], "left_behind": self.left_behind(), "width": self.info["width"], "height": self.info["height"],
             "fps": float(media.fps(self.info)), "hdr": self.info["hdr"], "settings": self.settings, "scanned": bool(self.data), "job": JOBS.view(self.id), "result": self.folder.read("result.json")}
        if self.data:
            f, on = float(media.fps(self.info)), set(p["gone"])
            rev = self.folder.read("review.json", {})
            d.update(plan=p, every=self.data["every"], stills=self.data["stills"], reviewed=len(rev), beats=len(self.quick), subtitles=bool(self.data["cues"]), language=self.data["language"],
                     found=[{**{k: x[k] for k in ("id", "kind", "what", "name", "note", "by", "sure")}, "text": x.get("text", ""), "strength": x.get("strength", 0), "start": round(x["a"] / f, 2), "end": round(x["b"] / f, 2), "on": x["id"] in on} for x in self.found])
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
    if isinstance(e, RuntimeError):
        return str(e)
    if isinstance(e, PermissionError):
        return "You don't have permission to do that there."
    if isinstance(e, FileNotFoundError):
        return "A file it needs isn't there any more."
    if isinstance(e, OSError) and e.errno == 28:
        return "The disk is full."
    return str(e).strip("'") or type(e).__name__


def load_app():
    try:
        return json.loads((media.ROOT / "app.json").read_text("utf8"))
    except (OSError, ValueError):
        return {"provider": "local" if judge.local_files() else "none", "models": {}, "url": "", "depth": "balanced", "seen_note": False}


APP = load_app()


def save_app():
    media.ROOT.mkdir(parents=True, exist_ok=True)
    (media.ROOT / "app.json").write_text(json.dumps(APP), "utf8")


def client():
    k = APP["provider"]
    return judge.connect(k, load_key(k), APP["models"].get(k, ""), APP["url"])


def start_scan(m, only_review=False):
    using = APP["provider"] != "none"
    stages = ([] if only_review else list(scan.STAGES)) + ([("review", "A careful second look", 1.0)] if using else [])
    if only_review and not using:
        raise RuntimeError("Choose who does the second look first.")

    def work(job):
        if not only_review:
            (m.folder / "review.json").unlink(missing_ok=True)
            m.data = scan.scan(m.folder, m.info, m.settings["own_words"], job.tick, job.halt.is_set)
            models.rest()
            m._load()
            m.edit()
        if using:
            c = client()   # after the scan, so both never fill the memory together
            r = judge.review(m.folder, m.info, m.data, m.quick, c, APP["depth"], m.settings["own_scenes"], lambda x, note: job.tick("review", x, note), job.halt.is_set)
            job.tick("review", 1)
            if r["unanswered"] and not job.halt.is_set():
                job["note"] = f"{r['unanswered']} of {r['asked']} moments got no answer ({(r['trouble'] or ['no reason given'])[0]}). The fast result is used there. Run the second look again to fill them in."
            elif not job.halt.is_set():
                job["note"] = ""
            with m.lock:
                m.found = m.plan = None
    JOBS.start(m.id, "review" if only_review else "scan", stages, work)


def start_export(m, dest):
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
    JOBS.start(m.id, "export", [("sound", "Lifting words out of the sound", 0.25), ("picture", "Making the picture", 1.0), ("check", "Checking the finished film", 0.03)], work)


def start_download():
    d = media.ROOT / "models/vlm"
    d.mkdir(parents=True, exist_ok=True)

    def work(job):
        for i, (name, url) in enumerate(LOCAL_MODEL):
            if (d / name).exists():
                job.tick(name, 1)
                continue
            part = d / (name + ".part")
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Matinee"}), timeout=60, context=media.trust()) as r, open(part, "wb") as o:
                size, got = int(r.headers["content-length"]), 0
                while b := r.read(1 << 20):
                    o.write(b)
                    got += len(b)
                    job.tick(name, got / size)
                    if job.halt.is_set():
                        raise scan.Stopped()
            if got != size:
                raise RuntimeError("The download was cut off. Try again.")
            part.replace(d / name)
        APP["provider"] = "local"
        save_app()
    JOBS.start("", "download", [("model.gguf", "Downloading the reviewer", 0.8), ("eyes.gguf", "Downloading its eyes", 0.2)], work)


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
    lib = []
    for d in LIB.iterdir() if LIB.is_dir() else []:
        i = scan.Folder(d).read("info.json")
        if i:
            lib.append({"id": d.name, "name": i["name"], "duration": i["duration"], "scanned": (d / "scan.json").exists(), "here": Path(i["path"]).exists(), "when": d.stat().st_mtime})
    gb = lambda p: sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.is_dir() else 0
    return {"version": VERSION, "movies": sorted(lib, key=lambda m: -m["when"]), "job": JOBS.view(), "app": APP, "space": gb(LIB),
            "providers": [{"id": k, "name": v["name"], "note": v["note"], "ready": bool(judge.local_files()) if k == "local" else bool(judge.claude_path()) if k == "claude-code" else bool(load_key(k)) or k == "custom", "model": APP["models"].get(k) or v["model"]} for k, v in judge.PROVIDERS.items()],
            "ending": media.ENDING, "can_run_local": judge.engine_works(),
            "catalog": {"scenes": {k: v[:3] for k, v in catalog.SCENES.items()}, "words": {k: v[:2] for k, v in catalog.WORDS.items()}, "presets": catalog.PRESETS}}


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
    key = hashlib.sha1(json.dumps([at, edited, p["cuts"], p["lifts"], p["softs"]]).encode()).hexdigest()[:12]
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


def post(path, b):
    if path == "open":
        m = Movie.open(b["path"])
        with MLOCK:
            m = MOVIES.setdefault(m.id, m)
        return m.view()
    if path == "app":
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
    if path == "test":
        k = b.get("provider")   # what is on the screen, saved or not
        if k not in judge.PROVIDERS:
            raise RuntimeError("Choose one first.")
        if k == "local":
            return {"ok": bool(judge.local_files())}
        c = judge.connect(k, str(b.get("key") or "").strip() or load_key(k), str(b.get("model") or "").strip(), str(b.get("url") or "").strip())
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
    if path == "stop":
        JOBS.halt.set()
        return {}
    if path == "show":
        show_in_folder((movie(b["id"]).folder.read("result.json") or {})["file"])
        return {}
    m = movie(b.get("id"))
    if path == "settings":
        with m.lock:
            m.change(merged(m.settings, b))
    elif path == "scan":
        start_scan(m, bool(b.get("only_review")))
    elif path == "export":
        start_export(m, b["dest"])
    elif path == "clip":
        return clip(m, b)
    elif path == "edl":
        d = Path(m.info["path"]).with_suffix(".edl")
        if d.exists() and not b.get("replace"):
            return {"exists": d.name}
        d.write_text(render.edl(m.edit(), float(media.fps(m.info))), "utf8")
        return {"file": str(d)}
    elif path == "forget":
        if JOBS.busy() and JOBS.now["movie"] == m.id:
            raise RuntimeError("Stop the work on this film first.")
        with MLOCK:
            MOVIES.pop(m.id, None)
        shutil.rmtree(m.folder.dir, ignore_errors=True)
        return about()
    else:
        raise KeyError(path)
    return m.view()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    key, seen = "", time.time()

    def log_message(self, *a):
        pass

    def _allowed(self, q):
        host = (self.headers.get("host") or "").rsplit(":", 1)[0]
        mine = self.headers.get("x-matinee") or q.get("k", [""])[0]
        origin = urllib.parse.urlsplit(self.headers.get("origin") or "").hostname
        return (origin in (None, "127.0.0.1", "localhost")) and host in ("127.0.0.1", "localhost") and secrets.compare_digest(mine.encode(), Handler.key.encode())

    def _json(self, d, code=200):
        b = json.dumps(d).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(b)))
        self.send_header("cache-control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def _file(self, p, cache=False):
        size = p.stat().st_size
        a, z, code = 0, size - 1, 200
        r = self.headers.get("range", "")
        if r.startswith("bytes=") and "," not in r:
            x, _, y = r[6:].partition("-")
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
            self.send_header("content-security-policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
        if code == 206:
            self.send_header("content-range", f"bytes {a}-{z}/{size}")
        self.end_headers()
        with open(p, "rb") as f:
            f.seek(a)
            left = z - a + 1
            while left > 0 and (b := f.read(min(left, 1 << 18))):
                self.wfile.write(b)
                left -= len(b)

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        q, path = urllib.parse.parse_qs(u.query), urllib.parse.unquote(u.path)
        Handler.seen = time.time()
        try:
            if path in ("/", "/app.js", "/style.css", "/icon.svg"):   # the page itself holds nothing private
                return self._file(WEB / ("index.html" if path == "/" else path[1:]))
            if not self._allowed(q):
                return self._json({"error": "Not allowed"}, 403)
            if path == "/api/about":
                return self._json(about())
            if path == "/api/job":
                return self._json({"job": JOBS.view()})
            if path == "/api/browse":
                return self._json(browse(q.get("dir", [""])[0]))
            if path == "/api/movie":
                return self._json(movie(q["id"][0]).view())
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
            self._json({"error": plain(e)}, 400)

    def do_POST(self):
        try:
            body = self.rfile.read(min(int(self.headers.get("content-length") or 0), 4 << 20))
            if not self._allowed({}):
                return self._json({"error": "Not allowed"}, 403)
            Handler.seen = time.time()
            try:
                d, code = post(self.path.removeprefix("/api/"), json.loads(body or b"{}")), 200
            except Exception as e:
                if not isinstance(e, (RuntimeError, judge.Refused, KeyError, OSError)):
                    traceback.print_exc()
                d, code = {"error": plain(e)}, 400
            self._json(d, code)
        except (BrokenPipeError, ConnectionError):
            pass


# --- the window ---

def browser():
    """An app window from a browser that is already here. Edge comes with every Windows 10 and 11."""
    if media.WIN:
        for base in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
            for x in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe", r"BraveSoftware\Brave-Browser\Application\brave.exe"):
                p = Path(os.environ.get(base, "")) / x
                if os.environ.get(base) and p.exists():
                    return str(p)
    if sys.platform == "darwin":
        for x in ("Google Chrome", "Microsoft Edge", "Brave Browser", "Chromium"):
            if (p := Path(f"/Applications/{x}.app/Contents/MacOS/{x}")).exists():
                return str(p)
    return next((p for x in ("chromium", "brave", "brave-browser", "google-chrome-stable", "google-chrome", "microsoft-edge") if (p := shutil.which(x))), None)


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self):
        """Python's own version also looks up this computer's name, which is slow and makes macOS ask about the home network."""
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = "127.0.0.1", self.server_address[1]


def serve(port=0, key=None):
    Handler.key = key or secrets.token_urlsafe(24)
    s = Server(("127.0.0.1", port), Handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, f"http://127.0.0.1:{s.server_address[1]}/#{Handler.key}"


def main():
    media.ROOT.mkdir(parents=True, exist_ok=True)
    if "--no-window" not in sys.argv and (sys.stdout is None or sys.platform in ("win32", "darwin") and not sys.stdout.isatty()):
        sys.stdout = sys.stderr = open(media.ROOT / "matinee.log", "w", encoding="utf8", buffering=1)
    server, url = serve()
    if "--no-window" in sys.argv:
        print(url, flush=True)
        threading.Event().wait()
    if sys.platform == "darwin":
        try:
            from . import mac
        except ImportError:
            pass   # running from source: use a browser window, as elsewhere
        else:
            return mac.window(url, JOBS)
    exe = browser()
    if not exe:
        import webbrowser
        if not webbrowser.open(url):
            note = "Matinee needs a web browser for its window. Install one, or open this address in any browser on this computer:"
            print(note, url, flush=True)
            if shutil.which("notify-send"):
                subprocess.run(["notify-send", "Matinee", "Matinee needs a web browser for its window. Install Firefox or Chromium, then open Matinee again."], check=False)
        while time.time() - Handler.seen < 90 or JOBS.busy():
            time.sleep(5)
        return
    w = media.popen([exe, f"--app={url}", f"--user-data-dir={media.ROOT / 'window'}", "--no-first-run", "--no-default-browser-check", "--window-size=1360,900", "--autoplay-policy=no-user-gesture-required", "--disable-background-mode"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    began = time.time()
    w.wait()
    # A window that was already open takes over and this one returns at once; the page's own calls then show it is alive.
    while JOBS.busy() or (time.time() - Handler.seen < 20 if time.time() - began < 15 or time.time() - Handler.seen < 4 else False):
        time.sleep(2)
