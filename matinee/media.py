"""Talks to ffmpeg. Every picture position is a frame number on one fixed grid, so nothing can drift."""
import json
import os
import platform
import shutil
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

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
    return next((p for p in (BUNDLE / "models", ROOT / "models") if (p / "demucs.onnx").exists()), ROOT / "models")


def tool(name):
    mine = TOOLS / "ffmpeg" / (name + (".exe" if WIN else ""))
    found = str(mine) if mine.exists() else shutil.which(name)
    if not found:
        raise RuntimeError(f"{name} is missing. Install ffmpeg, or reinstall Matinee.")
    return found


def run(args, **k):
    r = subprocess.run([str(a) for a in args], capture_output=True, stdin=subprocess.DEVNULL, **HIDE, **k)
    if r.returncode:
        raise RuntimeError(r.stderr.decode("utf8", "replace").strip()[-600:] or f"{args[0]} failed")
    return r.stdout


def popen(args, **k):
    return subprocess.Popen([str(a) for a in args], **{"stdin": subprocess.DEVNULL, **HIDE, **k})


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
    best = max(audio, key=lambda s: (s.get("disposition", {}).get("default", 0), lang(s) in ("eng", "en"), s.get("channels", 0))) if audio else None
    return {"path": str(path), "name": Path(path).stem.encode("utf8", "replace").decode("utf8"), "duration": float(d["format"].get("duration") or v.get("duration") or 0),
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


def even(x):
    return int(round(x / 2)) * 2
