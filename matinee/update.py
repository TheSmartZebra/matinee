"""Installs a newer Matinee when the person asks for it: downloads the same file as the website offers, checks it, closes
Matinee, puts the new version in place of the old one and opens it again.

Films, choices and settings lie elsewhere and aren't touched. Whatever fails, the old version stays or the website's way is left."""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path

from . import VERSION, media, news, window

PLACE = media.ROOT / "update"
RELEASE = news.LIST.rsplit("/", 1)[0] + "/tags/v"
FILES = "https://github.com/TheSmartZebra/matinee/releases/download/v"
FAILED = ""   # the version that should have been here after the last start, and isn't
NEEDS = 4.5e9   # the download, the new version and for a moment the old one beside it

LINUX = r"""#!/bin/sh
# Waits until Matinee has closed, installs the new version and opens it. The installer tries the new one before the old one goes.
i=0; while kill -0 "$1" 2>/dev/null && [ $i -lt 120 ]; do sleep 1; i=$((i + 1)); done
MATINEE_APP="$3" sh "$2"
cd "$HOME"; exec "$3/matinee.sh"
"""
MAC = r"""#!/bin/sh
# Waits until Matinee has closed, puts the new app in place of the old one and opens it.
i=0; while kill -0 "$1" 2>/dev/null && [ $i -lt 120 ]; do sleep 1; i=$((i + 1)); done
at=$(mktemp -d); app="$3"; new="$app.new"; old="$app.old"
done_() { hdiutil detach -quiet "$at" || hdiutil detach -quiet -force "$at"; rmdir "$at"; }
if hdiutil attach -quiet -nobrowse -readonly -mountpoint "$at" "$2"; then
    rm -rf "$new" "$old"
    if ditto "$at/Matinee.app" "$new" && codesign --verify --deep --strict "$new" && mv "$app" "$old"; then
        if mv "$new" "$app"; then rm -rf "$old"; else mv "$old" "$app"; fi
    fi
    rm -rf "$new"; done_
fi
open "$app"
"""


def here():
    """(system, the folder or app to replace), or None where Matinee can't do it itself: run from source, from the disk image, or in a place it may not write."""
    b = media.BUNDLE
    if media.WIN:
        return ("windows", b) if (b / "uninstall.exe").exists() else None
    if sys.platform == "darwin":
        app = next((p for p in (b, *b.parents) if p.suffix == ".app"), None)
        ok = app and not str(app).startswith("/Volumes/") and "/AppTranslocation/" not in str(app)
        return ("mac", app) if ok and os.access(app.parent, os.W_OK) and os.access(app, os.W_OK) else None
    return ("linux", b) if sys.platform == "linux" and (b / "matinee.sh").exists() and os.access(b.parent, os.W_OK) and os.access(b, os.W_OK) else None


NAMES = {"windows": "MatineeSetup.exe", "mac": "Matinee.dmg", "linux": "Matinee-linux.run"}


def tidy():
    """At the start: clears what an update left behind, and notices one that didn't work."""
    global FAILED
    try:
        wanted = str(json.loads((PLACE / "wanted.json").read_text("utf8")))
        (PLACE / "wanted.json").unlink()
        FAILED = wanted if (news._number(wanted) or ()) > news._number(VERSION) else ""
    except (OSError, ValueError):
        pass
    if not FAILED and not news.newer():
        shutil.rmtree(PLACE, ignore_errors=True)


def look_up(version, name):
    """Size and checksum of a file of that version, as GitHub lists them."""
    try:
        with urllib.request.urlopen(urllib.request.Request(RELEASE + version, headers={"User-Agent": "Matinee"}), timeout=30, context=media.trust()) as r:
            x = next(a for a in json.loads(r.read(1 << 22))["assets"] if a["name"] == name)
        sha = re.fullmatch(r"sha256:([0-9a-f]{64})", x["digest"])[1]
        return int(x["size"]), sha
    except (OSError, ValueError, KeyError, TypeError, StopIteration):
        raise RuntimeError("The new version can't be reached right now. Check your internet connection and try again.") from None


def start(jobs, fetch):
    """Downloads in the background; when that is done and right, Matinee closes and the new one comes."""
    at, version = here(), news.newer()
    if not at or not version:
        raise RuntimeError("Matinee can't update itself here. Please use the website.")
    PLACE.mkdir(parents=True, exist_ok=True)
    for spot in {PLACE, Path(at[1]).parent}:
        if (free := shutil.disk_usage(spot).free) < NEEDS:
            raise RuntimeError(f"This needs {NEEDS / 1e9:.1f} GB of free space, and only {free / 1e9:.1f} GB is left.")
    file = PLACE / f"{version}-{NAMES[at[0]]}"

    def work(job):
        for old in PLACE.iterdir():   # of a version before this one
            if not old.name.startswith(version + "-"):
                old.unlink()
        size, sha = look_up(version, NAMES[at[0]])
        with media.awake():
            if file.exists():   # once more, and checked again
                file.replace(file.with_name(file.name + ".part"))
            fetch(FILES + f"{version}/{NAMES[at[0]]}", file, size, sha, lambda f: job.tick("new", f), job.halt.is_set)

        def go():
            while jobs.now is job and jobs.busy():
                threading.Event().wait(0.1)
            if jobs.now is job and job["state"] == "done":
                launch(at, file, version)
                window.QUIT.set()
        threading.Thread(target=go, daemon=True).start()
    jobs.start("", "update", [("new", "Downloading the new version", 1)], work)


def launch(at, file, version):
    """The part that outlives this program."""
    (PLACE / "wanted.json").write_text(json.dumps(version), "utf8")
    if at[0] == "windows":
        # /D must come last and takes the rest of the line as it is
        subprocess.Popen(f'"{file}" /UPDATE /D={at[1]}', creationflags=0x8 | 0x200, close_fds=True, cwd=str(PLACE))   # detached, a group of its own
        return
    script = PLACE / "go.sh"
    script.write_text(LINUX if at[0] == "linux" else MAC, "utf8")
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}   # they belong to the version that goes
    with open(PLACE / "log.txt", "wb") as log:
        subprocess.Popen(["/bin/sh", str(script), str(os.getpid()), str(file), str(at[1])], stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True, env=env, cwd=str(PLACE))
