"""Talks to ffmpeg. Every picture position is a frame number on one fixed grid, so nothing can drift."""
import contextvars
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
from fractions import Fraction
from functools import lru_cache
from pathlib import Path

import numpy as np

WIN = sys.platform == "win32"
HIDE = {"creationflags": 0x08000000} if WIN else {}   # no black console windows on Windows
EXTS = (".mkv", ".mp4", ".m4v", ".mov", ".avi", ".webm", ".ts", ".m2ts", ".mpg", ".mpeg", ".wmv", ".vob", ".ogv", ".flv")
ROOT = Path(os.environ.get("MATINEE_HOME") or (Path(os.environ["LOCALAPPDATA"]) / "Matinee" if WIN else Path.home() / ("Library/Application Support/Matinee" if sys.platform == "darwin" else ".local/share/matinee")))
BUNDLE = Path(__file__).resolve().parent.parent   # where the installer puts tools and models
TOOLS = next((d for d in (BUNDLE / platform.machine(),) if d.is_dir()), BUNDLE)   # the Mac app holds one set per kind of chip
RATE = 48000
ENDING = ".mp4" if sys.platform == "darwin" else ".mkv"   # QuickTime can't open .mkv


def trust():
    """The computer's own list of trusted websites plus a bundled one, since not every system keeps its list where Python looks."""
    import ssl
    c = ssl.create_default_context()
    try:
        import certifi
        c.load_verify_locations(certifi.where())
    except (ImportError, OSError):
        pass
    return c


def models():
    return next((p for p in (BUNDLE / "models", ROOT / "models") if (p / "whisper/model.bin").exists()), ROOT / "models")


def tool(name):
    mine = TOOLS / "ffmpeg" / (name + (".exe" if WIN else ""))
    found = str(mine) if mine.exists() else shutil.which(name)
    if not found:
        raise RuntimeError(f"{name} is missing. Install ffmpeg, or reinstall Matinee.")
    return found


class awake:
    """Keeps the computer from dozing off in the middle of a long job. The screen may still go dark."""
    def __enter__(self):
        self.p = None
        try:
            if WIN:
                import ctypes
                ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
            else:
                me = str(os.getpid())
                exe, args = ("caffeinate", ["-i", "-w", me]) if sys.platform == "darwin" else ("systemd-inhibit", ["--what=idle", "--mode=block", "--who=Matinee", "--why=Working on a film", "tail", "-f", f"--pid={me}", "/dev/null"])
                if shutil.which(exe):
                    self.p = popen([exe, *args], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, AttributeError):
            pass   # then it may sleep; the work goes on when it wakes
        return self

    def __exit__(self, *_):
        if WIN:
            try:
                import ctypes
                ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
            except (OSError, AttributeError):
                pass
        elif self.p:
            self.p.terminate()
            self.p.wait()


def cores():
    """How many processor threads this program may use."""
    try:
        return len(os.sched_getaffinity(0)) or 1
    except AttributeError:
        return os.cpu_count() or 4


def memory():
    """The computer's memory in GB."""
    try:
        if WIN:
            import ctypes

            class Status(ctypes.Structure):
                _fields_ = [("size", ctypes.c_uint32), ("load", ctypes.c_uint32), *((x, ctypes.c_uint64) for x in ("total", "free", "c", "d", "e", "f", "g"))]
            m = Status()
            m.size = ctypes.sizeof(m)
            return m.total / 1e9 if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)) else 8.0
        return os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 1e9
    except (OSError, ValueError, AttributeError):
        return 8.0


class Stopped(Exception):
    """The person pressed Stop."""


KIN = contextvars.ContextVar("kin", default=None)   # the piece of work that new programs belong to


class kin:
    """One piece of work and the programs it starts. None of them outlives it, however it ends. Once `stop` says so they are
    ended at once, which also wakes up whoever waits for them, and the work ends as Stopped."""
    def __init__(self, stop=None):
        self.stop, self.all, self.lock, self.over, self.halted = stop, [], threading.Lock(), threading.Event(), False

    def __enter__(self):
        self.mark = KIN.set(self)
        if self.stop:
            threading.Thread(target=self._watch, daemon=True).start()
        return self

    def _watch(self):
        while not self.over.wait(0.2):
            if self.stop():
                self.halted = True
                return self._end()

    def add(self, p):
        with self.lock:
            self.all = [x for x in self.all if x.poll() is None] + [p]
            if self.halted or self.over.is_set():
                p.kill()

    def _end(self):
        with self.lock:
            for p in self.all:
                if p.poll() is None:
                    p.kill()

    def __exit__(self, kind, e, _):
        KIN.reset(self.mark)
        self.over.set()
        self._end()
        for p in self.all:
            p.wait()
        if self.halted and isinstance(e, Exception) and not isinstance(e, Stopped):
            raise Stopped() from e


def along(f):
    """`f` for another thread, whose programs then belong to the same piece of work as this one's."""
    here = contextvars.copy_context()
    return lambda *a: here.run(f, *a)


def run(args, **k):
    p = popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **k)
    try:
        out, err = p.communicate()
    except BaseException:
        p.kill()
        p.wait()
        raise
    if p.returncode:
        raise RuntimeError(err.decode("utf8", "replace").strip()[-600:] or f"{args[0]} failed")
    return out


def popen(args, pipesize=0, **k):
    """Starts a program. Wide pipes are quicker, but Linux refuses them to someone whose programs hold many; then the usual ones do."""
    p = subprocess.Popen([str(a) for a in args], **{"stdin": subprocess.DEVNULL, **HIDE, **k})
    if pipesize and sys.platform == "linux":
        import fcntl
        for x in (p.stdin, p.stdout):
            try:
                if x:
                    fcntl.fcntl(x, fcntl.F_SETPIPE_SZ, pipesize)
            except OSError:
                pass
    if KIN.get():
        KIN.get().add(p)
    return p


def _long(s):
    """How long a track says it is, in seconds. Matroska writes it as 01:32:10.5 in a tag."""
    t = s.get("duration") or next((x for k, x in s.get("tags", {}).items() if k.upper().startswith("DURATION")), "0")
    try:
        return sum(float(x) * k for x, k in zip(reversed(t.split(":")), (1, 60, 3600)))
    except ValueError:
        return 0


def probe(path):
    try:
        d = json.loads(run([tool("ffprobe"), "-v", "error", "-show_streams", "-show_format", "-show_chapters", "-of", "json", path]))
    except (RuntimeError, ValueError) as e:
        if "is missing" in str(e):
            raise
        raise RuntimeError("This isn't a film Matinee can read. It may be damaged or copy-protected.") from None
    v = [s for s in d["streams"] if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic")]
    if not v:
        raise RuntimeError("There is no picture in this file.")
    v = v[0]
    turned = any(abs(int(float(x.get("rotation", 0)))) % 180 == 90 for x in v.get("side_data_list", []))   # a phone held upright
    if turned:
        v["width"], v["height"] = v["height"], v["width"]
        v["sample_aspect_ratio"] = ":".join(reversed(v.get("sample_aspect_ratio", "1:1").split(":")))
    audio = [s for s in d["streams"] if s["codec_type"] == "audio"]
    subs = [s for s in d["streams"] if s["codec_type"] == "subtitle"]
    fps = next((Fraction(v[k]) for k in ("avg_frame_rate", "r_frame_rate") if v.get(k, "0/0") not in ("0/0", "0/1")), Fraction(24))
    known = [Fraction(n, m) for n, m in ((24000, 1001), (24, 1), (25, 1), (30000, 1001), (30, 1), (50, 1), (60000, 1001), (60, 1))]
    near = min(known, key=lambda k: abs(k - fps))
    fps = near if abs(near - fps) < Fraction(1, 50) else min(fps, Fraction(60)).limit_denominator(1001)
    trc = v.get("color_transfer", "")
    dovi = [x for x in v.get("side_data_list", []) if "DOVI" in x.get("side_data_type", "")]
    side = v.get("side_data_list", [])
    if trc == "smpte2084" and not any("Mastering" in x.get("side_data_type", "") for x in side):   # some files keep it with the pictures
        try:
            one = json.loads(run([tool("ffprobe"), "-v", "error", "-select_streams", str(v["index"]), "-read_intervals", "%+#1", "-show_frames", "-show_entries", "frame=side_data_list", "-of", "json", path]))
            side = side + [x for fr in one.get("frames", [])[:1] for x in fr.get("side_data_list", [])]
        except (RuntimeError, ValueError):
            pass
    lang = lambda s: s.get("tags", {}).get("language", "")
    long = max((_long(s) for s in (v, *audio)), default=0)   # the file's own length may be that of a subtitle that runs on after the end
    # English first, since the word lists are English, but never a track where someone talks about the film
    aside = lambda s: any(s.get("disposition", {}).get(k) for k in ("comment", "visual_impaired", "hearing_impaired")) or bool(re.search(r"comment|descri|director", s.get("tags", {}).get("title", ""), re.I))
    best = max(audio, key=lambda s: (not aside(s), lang(s) in ("eng", "en"), s.get("disposition", {}).get("default", 0), s.get("channels", 0))) if audio else None
    return {"path": str(path), "name": Path(path).stem.encode("utf8", "replace").decode("utf8"), "duration": min(long or 1e9, float(d["format"].get("duration") or long)),
            "size": int(d["format"].get("size", 0)), "width": v["width"], "height": v["height"], "fps": [fps.numerator, fps.denominator],
            "vindex": v["index"], "vcodec": v["codec_name"], "pix": v.get("pix_fmt", "yuv420p"), "sar": v.get("sample_aspect_ratio", "1:1"),
            "color": {k: v.get(k) for k in ("color_range", "color_space", "color_transfer", "color_primaries")},
            "hdr": trc in ("smpte2084", "arib-std-b67"), "dolby5": bool(dovi and dovi[0].get("dv_profile") == 5),
            "interlaced": v.get("field_order", "progressive") not in ("progressive", "unknown"),
            "side": side,
            "audio": [{"index": s["index"], "codec": s["codec_name"], "channels": s.get("channels", 2), "layout": s.get("channel_layout", ""), "language": lang(s), "title": s.get("tags", {}).get("title", "")} for s in audio],
            "aindex": best["index"] if best else None,
            "subs": [{"index": s["index"], "codec": s["codec_name"], "language": lang(s), "title": s.get("tags", {}).get("title", ""), "forced": s.get("disposition", {}).get("forced", 0)} for s in subs],
            "chapters": [{"start": float(c["start_time"]), "end": float(c["end_time"]), "title": c.get("tags", {}).get("title", "")} for c in d.get("chapters", [])]}


def fps(info):
    return Fraction(*info["fps"])


def grid(info):
    """Filters that put any movie on the fixed frame grid. The scan and the final cut both use exactly this."""
    f = Fraction(*info["fps"])
    return ("bwdif=mode=send_frame," if info["interlaced"] else "") + f"fps=fps={f.numerator}/{f.denominator}:start_time=0"


def rgb(info):
    return info["color"].get("color_space") == "gbr" or info["pix"].startswith(("gbr", "rgb", "bgr", "argb", "abgr", "pal8"))


def colour(info):
    """What the film says about its own colours, as ffmpeg options. They belong on the raw pictures going in as well as on
    the new film: told only at the end, ffmpeg converts the colours a second time."""
    c = {"color_range": "tv", "color_space": "bt709", "color_transfer": "bt709", "color_primaries": "bt709"} if rgb(info) else info["color"]
    names = (("color_range", "-color_range"), ("color_space", "-colorspace"), ("color_transfer", "-color_trc"), ("color_primaries", "-color_primaries"))
    return [x for k, o in names if c.get(k) not in (None, "", "unknown", "unspecified", "reserved", "gbr") for x in (o, c[k])]


def tonemap(info):
    if not info["hdr"]:
        return ""
    return "zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p,"


@lru_cache(8)
def _taps(up, down):
    """A low-pass filter (Kaiser window), split into one short row per position between two samples."""
    m = max(up, down)
    t = np.arange(-10 * m, 10 * m + 1)
    h = np.sinc(t / m) * np.kaiser(len(t), 5.0)
    h *= up / h.sum()
    n = -(-len(h) // up)
    return np.pad(h, (0, n * up - len(h))).reshape(n, up).T[:, ::-1].astype(np.float32), 10 * m


def resample(x, up, down):
    """x [..., n] at up/down times its rate."""
    rows, half = _taps(up, down)
    n, size = x.shape[-1], rows.shape[1]
    out = np.empty((*x.shape[:-1], -(-n * up // down)), np.float32)
    padded = np.pad(x.astype(np.float32), [(0, 0)] * (x.ndim - 1) + [(size, size + half // up + 1)])
    for a in range(0, out.shape[-1], 1 << 18):
        at = np.arange(a, min(out.shape[-1], a + (1 << 18)), dtype=np.int64) * down + half
        first = at // up - size + 1 + size
        out[..., a:a + len(at)] = np.einsum("...ij,ij->...i", padded[..., first[:, None] + np.arange(size)], rows[at % up])
    return out


def even(x):
    return int(round(x / 2)) * 2
