"""Reading a film on the graphics chip: it unpacks the pictures and makes them small, and only the small ones come back.

Everything after that is the same as without it. Each way is tried on the film itself before it is used, next to the
processor's own way: drivers differ too much to assume that one works, or gives the same pictures."""
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

from . import media

# (name for ffmpeg, kind of picture it keeps on the chip, filter that makes it small, encoder that takes it from there)
CUDA = ("cuda", "cuda", "scale_cuda=w={w}:h={h}:format={f}", ("h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "26", "-b:v", "0"))
WAYS = {"win32": (CUDA, ("qsv", "qsv", "vpp_qsv=w={w}:h={h}:format={f}", ("h264_qsv", "-global_quality", "25")),
                  ("d3d11va", "d3d11", "scale_d3d11=width={w}:height={h}:format={f}", ("h264_amf", "-rc", "cqp", "-qp_i", "25", "-qp_p", "25"))),
        "darwin": (("videotoolbox", "videotoolbox_vld", "scale_vt=w={w}:h={h}", ("h264_videotoolbox", "-q:v", "65")),),
        "linux": (CUDA, ("vaapi", "vaapi", "scale_vaapi=w={w}:h={h}:format={f}", ("h264_vaapi", "-qp", "25")))}
PLAIN = ("libx264", "-preset", "ultrafast", "-crf", "25")
HIGH = 480   # the playing copy is never higher, and nothing needs more
TRY = 8      # seconds of film for the comparison
GIVE_UP = 40


class Failed(Exception):
    """The chip stopped half way through a film. It has to be read again, the usual way."""


def graph(info, way, pics, every, tiny):
    """(ffmpeg options before the film, its filters, encoder of the playing copy): [tiny] every frame for shot finding, [p] the playing copy, [still] one in `every`."""
    square, size = "scale=trunc(iw*sar/2)*2:ih,setsar=1", f"scale=-2:'trunc(min({HIGH},ih)/2)*2':flags=fast_bilinear"
    start, tone = f"[0:{info['vindex']}]{media.grid(info)}{pics}", f"{media.tonemap(info)}format=yuv420p"
    small, pick = f"scale={tiny[1]}:{tiny[0]}:flags=area,format=rgb24[tiny]", f"select='not(mod(n,{every}))'"
    if not way:   # made small once, then everything else from that
        return [], f"{start},{square},{size},split[a][b];[a]{small};[b]{tone},split[p][q];[q]{pick},scale=-2:270[still]", PLAIN
    name, kept, scale, encoder = way
    f, full = ("p010le", "yuv420p10le") if info["pix"].endswith(("10le", "10be")) else ("nv12", "yuv420p")
    a, b = (int(x) if x.isdigit() and int(x) else 1 for x in (info["sar"] + ":1").split(":")[:2])   # pixels that aren't square become so
    high = min(HIGH, info["height"]) // 2 * 2
    fill = {"w": round(info["width"] * a / b * high / info["height"] / 2) * 2, "h": high, "f": f.removesuffix("le") if name != "cuda" else f}
    # The stills, which decide what is found, come back whole and are made small the same way as without the chip
    before, stays = ["-hwaccel", name, "-hwaccel_output_format", kept], encoder and f == "nv12" and not info["hdr"]
    made = f"setsar=1,split[p][a];[a]hwdownload,format={f},{small}" if stays else f"hwdownload,format={f},setsar=1,split[a][b];[a]{small};[b]{tone}[p]"
    return before, (
        f"{start},split[h][s];[h]{scale.format(**fill)},{made};"
        f"[s]{pick},hwdownload,format={f},format={full},{square},{size},{tone},scale=-2:270[still]"), encoder if stays else PLAIN


def _look(info, way):
    """A few seconds read this way: every frame, the stills and the playing copy, all tiny, and how long it took."""
    before, chain, encoder = graph(info, way, "", 12, (27, 48))
    at, same = max(0, info.get("first", 0) + info["duration"] * 0.4), "scale=48:27:flags=area,format=rgb24"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        every, few, copy = (Path(d) / x for x in ("every", "few", "copy.mp4"))
        steps = [[*before, "-ss", f"{at:.3f}", "-t", str(TRY), "-i", info["path"], "-filter_complex", chain.replace(":start_time=0", "") + f";[still]{same}[few]", "-map", "[tiny]", "-f", "rawvideo", every,
                  "-map", "[few]", "-fps_mode", "passthrough", "-f", "rawvideo", few, "-map", "[p]", "-c:v", *encoder, "-g", "48", copy],
                 ["-i", copy, "-vf", same, "-fps_mode", "passthrough", "-f", "rawvideo", Path(d) / "again"]]
        took = []
        for s in steps:
            t = time.perf_counter()
            p = media.popen([media.tool("ffmpeg"), "-nostdin", "-v", "error", "-y", *s], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                if p.wait(GIVE_UP):
                    return None, GIVE_UP
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
                return None, GIVE_UP
            took.append(time.perf_counter() - t)
        got = [np.fromfile(x, np.uint8).astype(np.int16) for x in (every, few, Path(d) / "again")]
    return (got if all(map(len, got)) else None), took[0]


def _alike(a, b):
    return a is not None and all(x.shape == y.shape and np.abs(x - y).mean() < 1.5 for x, y in zip(a, b))


def best(info):
    """The chip's way to read this film, or None for the usual one."""
    if info["width"] * info["height"] < 600_000 or info["interlaced"] or media.rgb(info) or info["duration"] < 120:
        return None   # little to gain, or not possible
    ways = WAYS.get(sys.platform, ())
    plain, slow = _look(info, None) if ways else (None, 0)
    if plain is None:
        return None
    for w in ways:
        for w in (w, (*w[:3], None)):   # if need be without its encoder
            got, t = _look(info, w)
            # It may take a little longer: what counts is that the processor is free for the rest meanwhile
            if _alike(got, plain) and t < slow * 2:
                return w
    return None
