"""The window around the page, so that Matinee is an app and not a tab.

Windows: Matinee.exe is the window (pack/launcher.c) and starts this program hidden; the two talk over two pipes.
Mac: a native window in this same program (mac.py).
Linux, and a Windows without WebView2: an app window of Chromium, Chrome, Brave or Edge, with its own profile and no address bar.
Linux without such a browser: a window of the system's own web view (gtk.py). Only without that too: the normal browser."""
import errno
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

from . import media

MAC = sys.platform == "darwin"
NAME = "matinee.localhost"   # browsers answer *.localhost themselves; it gives the app window on Linux a name of its own
CHOOSE = None   # the system's own file window: a function (save, where) that gives a path, or "" when the person changed their mind
ONE = threading.Lock()
QUIT = threading.Event()   # set when a newer version is waiting to take this one's place
SHOW = threading.Event()   # a second copy asks the first to show its window
HELD = None
KIND = ""   # "app": a browser's app window, "tab": a normal browser, otherwise a window of Matinee's own
FILMS = queue.Queue()   # given to the program from outside: `matinee film.mkv`
ONE_PAGE = threading.Lock()
PAGES = {"open": 0, "seen": 0.0, "round": 0}   # pages that hold a line open to this program, when the last one let go, and a number that goes up when they should close


# --- the system's own Open and Save windows ---

def choose(save, where):
    """One at a time. The request that asked waits; everything else goes on."""
    if not CHOOSE:
        raise RuntimeError("Type the place yourself: this computer has no window for choosing files.")
    if not ONE.acquire(blocking=False):
        raise RuntimeError("A window for choosing a file is already open.")
    try:
        return CHOOSE(save, where)
    finally:
        ONE.release()


def linux_chooser():
    if sys.platform != "linux":
        return None
    kinds = " ".join("*" + e for e in media.EXTS) + " " + " ".join("*" + e.upper() for e in media.EXTS)
    if (os.environ.get("XDG_CURRENT_DESKTOP", "").upper().find("KDE") >= 0 or not shutil.which("zenity")) and shutil.which("kdialog"):
        def args(save, where):
            return ["kdialog", "--title", "Save the new film as", "--getsavefilename", where, "*.mkv *.mp4|Films"] if save else ["kdialog", "--title", "Choose a film", "--getopenfilename", where, kinds + "|Films"]
    elif shutil.which("zenity"):
        def args(save, where):
            a = ["zenity", "--file-selection", "--title", "Save the new film as" if save else "Choose a film", "--filename", where if save else where.rstrip("/") + "/"]
            return a + (["--save", "--file-filter=Films | *.mkv *.mp4"] if save else [f"--file-filter=Films | {kinds}", "--file-filter=All files | *"])
    else:
        return None

    def go(save, where):
        r = subprocess.run(args(save, where), stdin=subprocess.DEVNULL, capture_output=True)
        return os.fsdecode(r.stdout).removesuffix("\n") if r.returncode == 0 else ""
    return go


# --- one copy at a time: two would write the same library ---

class Lock:
    """Held by the operating system, so a crash can't leave it behind. The address lies beside it, readable by this person only."""
    def __init__(self, root):
        self.file, self.note = open(root / "running.lock", "a+b"), root / "running.json"

    def take(self, wait=0.0):
        end = time.time() + wait
        while True:
            try:
                if media.WIN:
                    import msvcrt
                    self.file.seek(0)
                    msvcrt.locking(self.file.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(self.file, fcntl.LOCK_EX | fcntl.LOCK_NB)
                self.note.unlink(missing_ok=True)
                return True
            except OSError as e:
                if e.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    return True   # this kind of disk has no locks
                if time.time() >= end:
                    return False
                time.sleep(0.2)

    def tell(self, url):
        self.note.unlink(missing_ok=True)
        with os.fdopen(os.open(self.note, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as f:
            json.dump(url, f)

    def other(self, film=""):
        """Asks the copy that is already open to show its window, and a film in it. False when it doesn't answer: it may be starting, or closing."""
        try:
            url, _, key = json.loads(self.note.read_text()).partition("#")
            urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
                urllib.request.Request(url + "api/show-window", json.dumps({"film": film}).encode(), {"x-matinee": key, "content-type": "application/json"}), timeout=5).read()
            return True
        except (OSError, ValueError):
            return False


# --- Windows: the other end of Matinee.exe's pipes ---

class Host:
    def __init__(self, handles):
        import msvcrt
        a, b = (int(x) for x in handles.split(","))
        for h in (a, b):   # helpers such as ffmpeg must not hold the pipes open
            os.set_handle_inheritable(h, False)
        self.start(open(msvcrt.open_osfhandle(a, os.O_RDONLY), "rb", buffering=0), open(msvcrt.open_osfhandle(b, 0), "wb", buffering=0))

    def start(self, get, put):
        self.get, self.put, self.lock, self.picked, self.gone = get, put, threading.Lock(), queue.Queue(), threading.Event()
        threading.Thread(target=self.listen, daemon=True).start()

    def say(self, *fields):
        line = "\t".join(str(f).translate({9: " ", 10: " ", 13: " "}) for f in fields) + "\n"
        try:
            with self.lock:
                self.put.write(line.encode("utf8", "replace"))
        except OSError:
            self.gone.set()

    def listen(self):
        buf = b""
        try:
            while b := self.get.read(4096):
                *lines, buf = (buf + b).split(b"\n")
                for line in lines:
                    word, _, rest = line.decode("utf8", "replace").partition("\t")
                    if word == "picked":
                        self.picked.put(rest)
        except OSError:
            pass
        self.gone.set()
        self.picked.put("")

    def choose(self, save, where):
        while not self.picked.empty():
            self.picked.get_nowait()
        self.say("save", where) if save else self.say("open", where, ";".join("*" + e for e in media.EXTS))
        return "" if self.gone.is_set() else self.picked.get()

    def run(self, url, jobs):
        global CHOOSE
        CHOOSE = self.choose
        self.say("url", url)
        last = -1
        while not self.gone.wait(0.5):
            if QUIT.is_set():
                self.say("quit")
            v = jobs.view()
            now = int(v["part"] * 100) if v and v["state"] == "running" else -1
            if now != last:
                last = now
                self.say("work", now)
        jobs.halt.set()   # a running step stops at its next safe moment, and this program ends with it


# --- an app window from a browser that is already here ---

def browsers():
    """(program, folder for a profile of its own), the ones that can show a window without an address bar"""
    own = media.ROOT / "window"
    if media.WIN:
        for x in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe", r"BraveSoftware\Brave-Browser\Application\brave.exe", r"Chromium\Application\chrome.exe", r"Vivaldi\Application\vivaldi.exe"):
            for base in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
                if os.environ.get(base) and (p := Path(os.environ[base]) / x).exists():
                    yield [str(p)], own
        return
    if MAC:
        for x in ("Google Chrome", "Microsoft Edge", "Brave Browser", "Chromium"):
            if (p := Path(f"/Applications/{x}.app/Contents/MacOS/{x}")).exists():
                yield [str(p)], own
        return
    for x in ("chromium", "chromium-browser", "google-chrome-stable", "google-chrome", "brave", "brave-browser", "microsoft-edge-stable", "microsoft-edge", "vivaldi-stable", "vivaldi", "helium-browser",
              "brave-browser-beta", "brave-browser-nightly", "google-chrome-beta", "google-chrome-unstable"):
        if p := shutil.which(x):
            snap = {"chromium-browser": "chromium", "brave-browser": "brave"}.get(x, x)
            snapped = p.startswith("/snap/") or os.path.realpath(p) == "/usr/bin/snap" or x == "chromium-browser" and Path("/snap/bin/chromium").exists()
            yield [p], Path.home() / "snap" / snap / "common/matinee" if snapped else own   # a snap can only write in its own folder
    if fp := shutil.which("flatpak"):
        for x in ("org.chromium.Chromium", "com.google.Chrome", "com.brave.Browser", "com.microsoft.Edge", "com.vivaldi.Vivaldi", "io.github.ungoogled_software.ungoogled_chromium"):
            if any((d / "app" / x).is_dir() for d in (Path("/var/lib/flatpak"), Path.home() / ".local/share/flatpak")):
                yield [fp, "run", x], Path.home() / ".var/app" / x / "data/matinee"


def named(browser):
    """On Wayland a browser names its app windows itself. A hidden entry under that name gives the window Matinee's own name and icon in docks and switchers."""
    d = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "applications"
    if sys.platform != "linux" or not (d / "matinee.desktop").exists():   # not installed: leave no traces
        return
    kind = next((n for k, n in (("brave", "brave"), ("edge", "msedge"), ("vivaldi", "vivaldi")) if k in browser.lower()), "chrome")
    try:
        (d / f"{kind}-{NAME}__-Default.desktop").write_text("[Desktop Entry]\nType=Application\nName=Matinee\nIcon=matinee\nNoDisplay=true\nExec=matinee\n")
    except OSError:
        pass


def app_window(url):
    """Opens one and gives its process, or None. One that ends at once with an error couldn't start, so the next is tried."""
    if sys.platform == "linux":
        url = url.replace("127.0.0.1", NAME, 1)
    for cmd, profile in browsers():
        named(cmd[-1])
        try:
            w = media.popen([*cmd, f"--app={url}", f"--user-data-dir={profile}", "--class=Matinee", "--no-first-run", "--no-default-browser-check", "--window-size=1360,900", "--autoplay-policy=no-user-gesture-required",
                             "--disable-background-mode", "--disable-background-networking", "--disable-sync",
                             "--disable-component-update", "--disable-features=AutofillServerCommunication,NetworkTimeServiceQuerying"],   # fewer calls home by the browser itself; measured
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            continue
        try:
            if w.wait(1.5):
                continue
        except subprocess.TimeoutExpired:
            pass
        return w
    return None


def nothing(url):
    """Nothing here can be an app window."""
    if media.WIN:
        import ctypes
        text = ("Matinee needs a small part of Windows for its window, Microsoft WebView2. Nearly every PC has it, but this one doesn't.\n\n"
                "Microsoft gives it away free. Open its download page? Install it, then start Matinee again.")
        if ctypes.windll.user32.MessageBoxW(None, text, "Matinee", 0x44) == 6:
            os.startfile("https://developer.microsoft.com/microsoft-edge/webview2/consumer/")
        return False
    import webbrowser
    if webbrowser.open(url):
        return True
    note = "Matinee needs a web browser for its window. Install Firefox or Chromium, then open Matinee again."
    print(note, url, flush=True)
    tell(note)
    return False


def tell(text):
    if media.WIN:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "Matinee", 0x40)
    elif shutil.which("notify-send"):
        subprocess.run(["notify-send", "-a", "Matinee", "-i", "matinee", "Matinee", text], check=False)


def raise_window(w):
    """Bring the open window forward, where the desktop lets a program do that."""
    from . import gtk
    if gtk.present(w):
        return True
    if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") and shutil.which("hyprctl"):
        r = subprocess.run(["hyprctl", "dispatch", "focuswindow", "class:^(matinee|[a-z]+-matinee\\.localhost__-Default)$"], capture_output=True, text=True)
        return r.stdout.strip() == "ok"
    if os.environ.get("XDG_SESSION_TYPE") == "x11" and shutil.which("wmctrl"):
        return subprocess.run(["wmctrl", "-x", "-a", "Matinee"], capture_output=True).returncode == 0
    return False


def looking():
    return PAGES["open"] > 0 or time.time() - PAGES["seen"] < 6


def show(url):
    """The process behind the window, if there is one to wait for; False when nothing could be opened."""
    global KIND
    KIND = "app"
    if w := app_window(url):
        return w
    if sys.platform == "linux":
        from . import gtk
        if w := gtk.start(url):
            KIND = ""
            return w
    KIND = "tab"
    return None if nothing(url) else False


def stay(url, jobs):
    """Until the window is closed and no film is being made."""
    w, since, told = show(url), time.time(), False
    if w is False:
        return
    while True:
        if QUIT.is_set():
            PAGES["round"] += 1   # the page closes itself
            end = time.time() + 5
            while PAGES["open"] and time.time() < end:
                time.sleep(0.1)
            if w is not None and w.poll() is None:
                w.terminate()
            return
        if SHOW.wait(1):
            SHOW.clear()
            if not (looking() and raise_window(w)):
                PAGES["round"] += 1   # a browser's window can't be called forward: the old one closes, and a new one takes over where it was
                end = time.time() + 2
                while PAGES["open"] and time.time() < end:
                    time.sleep(0.1)
                n = show(url)
                w, since, told = n or w, time.time(), False
        # A browser that was still running takes the window over and the process ends at once, so the page counts as well
        if looking() or (w is not None and w.poll() is None) or time.time() - since < (15 if w else 90):
            told = False
            continue
        if not jobs.busy():
            if told:
                tell("The work is finished. Open Matinee to see it." if jobs.now["state"] == "done" else "The work has stopped. Open Matinee to see why.")
            return
        if not told:
            told = True
            tell(f"Matinee keeps working on {jobs.now['name'] or 'the download'}. Open Matinee to see how far it is, or to stop it.")


# --- start ---

def main(serve, jobs):
    global CHOOSE, HELD   # HELD: until this program ends, which may be after its last step has stopped
    media.ROOT.mkdir(parents=True, exist_ok=True)
    if not media.WIN:   # which films someone goes through is nobody else's business on a shared computer
        try:
            media.ROOT.chmod(0o700)
        except OSError:
            pass
    handles = next((a[9:] for a in sys.argv if a.startswith("--window=")), None)
    bare = "--no-window" in sys.argv
    film = next((os.path.abspath(a) for a in sys.argv[1:] if not a.startswith("-")), "")
    lock = HELD = Lock(media.ROOT)
    host = Host(handles) if handles else None
    if host:   # Matinee.exe already lets only one window live, but a closed one may still be stopping its work
        if not lock.take():
            host.say("wait")
            while not lock.take(1):
                if host.gone.is_set():
                    return 0
    else:
        end = time.time() + (2 if bare else 30)
        while not lock.take(0.4):
            if not bare and lock.other(film):
                return 0
            if time.time() > end:
                if sys.stderr:
                    print("Matinee is already open.", file=sys.stderr, flush=True)
                if not bare:
                    tell("Matinee is still finishing what it was doing. Try again in a moment.")
                return 1
    if not bare and (sys.stdout is None or (media.WIN or MAC) and not sys.stdout.isatty()):
        sys.stdout = sys.stderr = open(media.ROOT / "matinee.log", "w", encoding="utf8", buffering=1)
    server, url = serve()
    if bare:
        print(url, flush=True)
        threading.Event().wait()
    CHOOSE = linux_chooser()
    if handles:
        threading.Thread(target=shutil.rmtree, args=(media.ROOT / "window", True), daemon=True).start()   # Edge's profile, from before Matinee had its own window
        host.run(url, jobs)
        return 0
    if MAC:
        try:
            from . import mac
        except ImportError:
            pass   # running from source: use a browser window, as elsewhere
        else:
            if film:
                FILMS.put(film)
            lock.tell(url)   # so that a second copy can bring this one forward
            mac.window(url, jobs)
            return 0
    if film:
        FILMS.put(film)
    lock.tell(url)
    try:
        stay(url, jobs)
    finally:
        lock.note.unlink(missing_ok=True)
    return 0
