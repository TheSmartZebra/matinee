"""Is there a newer Matinee? Asked at most once a day, of the public list of releases on GitHub.

It is an ordinary request that says nothing about this computer, its films or even which version is here. Whatever goes wrong
stays unsaid. It can be switched off, and then nothing is asked at all.
"""
import json
import re
import threading
import time
import urllib.request

from . import VERSION, media

LIST = "https://api.github.com/repos/TheSmartZebra/matinee/releases/latest"
SITE = "https://thesmartzebra.github.io/matinee/"
DAY = 86400


def _number(v):
    m = re.fullmatch(r"v?(\d{1,4})\.(\d{1,4})(?:\.(\d{1,4}))?", str(v).strip())
    return tuple(int(x or 0) for x in m.groups()) if m else None


def _read():
    try:
        d = json.loads((media.ROOT / "news.json").read_text("utf8"))
        return {"at": float(d["at"]), "newest": str(d["newest"])}
    except (OSError, ValueError, KeyError, TypeError):
        return {"at": 0, "newest": ""}


def _write(d):
    media.ROOT.mkdir(parents=True, exist_ok=True)
    new = media.ROOT / "news.json.part"
    new.write_text(json.dumps(d), "utf8")
    new.replace(media.ROOT / "news.json")


def ask(now=None):
    """Asks if the last time was a day ago. Returns whether it did."""
    now, d = time.time() if now is None else now, _read()
    if 0 <= now - d["at"] < DAY:
        return False
    try:
        _write({**d, "at": now})   # first, so that a failure isn't tried again before tomorrow either
        q = urllib.request.Request(LIST, headers={"User-Agent": "Matinee"})
        with urllib.request.urlopen(q, timeout=20, context=media.trust()) as r:
            tag = json.loads(r.read(1 << 20))["tag_name"]
        if _number(tag):
            _write({"at": now, "newest": str(tag).lstrip("v")})
    except Exception:   # no internet, a proxy's login page, GitHub having a bad day: none of it matters here
        pass
    return True


def newer():
    """The number of a newer version, as far as is known."""
    n = _number(_read()["newest"])
    return _read()["newest"] if n and n > _number(VERSION) else None


def keep_asking(on):
    """In the background, for as long as Matinee is open."""
    def go():
        time.sleep(10)   # the window comes first
        while True:
            if on():
                ask()
            time.sleep(1800)
    threading.Thread(target=go, daemon=True).start()
