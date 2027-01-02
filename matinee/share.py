"""Phone and TV at home: a second, much smaller server that the home network can reach. Off until a parent switches it on.

What it gives out is only this: one film the parent chose, edited, to every paired device; and to a phone paired for it, the
scenes that were found in that film and the choice what happens to them. It knows no folders, settings, keys or logs.

Who gets in: only private addresses, only under this computer's own address (so a web page elsewhere can't reach it under
another name), and only devices paired with a code that lives five minutes, works once and dies after five wrong guesses.
After that a device shows a long random key, of which only a hash is kept here. The line isn't encrypted: browsers refuse
home-made certificates, so this is for a home network and not for a hotel's.
"""
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import socket
import threading
import time
import traceback
import urllib.parse
from http.server import ThreadingHTTPServer
from pathlib import Path

from . import languages, media, plan, qr, stream, window

WEB = Path(__file__).parent / "web"
PAGE = {"/": "home.html", **{"/" + x: x for x in ("home.js", "base.js", "text.js", "review.js", "tv.js", "style.css", "icon.svg")}}
PORT = 8737
HOME = [ipaddress.ip_network(x) for x in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
ROLES = ("review", "watch")
CODE, TRIES = 300, 5          # seconds a pairing code lives, wrong guesses it survives
MOST, FORGET = 12, 90 * 86400  # paired devices; seconds after which an unused one is forgotten
CROWD, EACH = 24, 12           # connections at once: in all, and from one device (a browser opens up to six, and two may share an address)
ASKING, ANSWER = 20, 120      # seconds a device may take to ask for something, and to fetch the whole answer
ALONE = 60                    # seconds without a window of Matinee until it switches itself off
LONG = 60                     # seconds of a scene that a phone is shown


def at_home(ip):
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return a.version == 4 and any(a in n for n in HOME)


def addresses():
    """This computer's own addresses in a home network. Nothing is sent: the system only says which one it would use."""
    out = []
    for to in ("192.0.2.1", "192.168.255.254", "10.255.255.254", "172.31.255.254"):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect((to, 9))
                ip = s.getsockname()[0]
        except OSError:
            continue
        if at_home(ip) and ip not in out:
            out.append(ip)
    return out


def kind_of(agent):
    """A plain word for the list of devices; what the device says about itself is never shown."""
    for k, n in (("SmartTV|SMART-TV|Tizen|Web0S|webOS|BRAVIA|AFT|CrKey|Android TV|HbbTV", "TV"), ("iPhone", "iPhone"), ("iPad", "iPad"), ("Android.*Mobile", "Android phone"), ("Android", "Android tablet"), ("Windows|Macintosh|Linux|CrOS", "Computer")):
        if re.search(k, agent or ""):
            return n
    return "Device"


digest = lambda key: hashlib.sha256(key.encode()).hexdigest()   # the keys are long and random, so a fast hash is enough


class Share:
    def __init__(self, answers, hall, movie):
        """answers: the base class that sends files; hall(): who watches; movie(id)"""
        self.answers, self.hall, self.movie, self.clips = answers, hall, movie, threading.Lock()
        self.server, self.film, self.code, self.lock, self.ip = None, None, None, threading.RLock(), ""
        self.devices, self.port = None, PORT

    # --- what is kept between two starts: the devices, never whether it is on ---
    def _load(self):
        if self.devices is None:
            try:
                d = json.loads((media.ROOT / "share.json").read_text("utf8"))
                self.devices = {x["id"]: {k: x[k] for k in ("id", "hash", "role", "name", "since", "seen")} for x in d["devices"] if x["role"] in ROLES}
                self.port = int(d["port"])
            except (OSError, ValueError, KeyError, TypeError):
                self.devices = {}
        for id in [id for id, x in self.devices.items() if time.time() - x["seen"] > FORGET]:
            del self.devices[id]

    def _save(self):
        new = media.ROOT / "share.json.part"
        new.unlink(missing_ok=True)
        with os.fdopen(os.open(new, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600), "w", encoding="utf8") as o:
            json.dump({"port": self.port, "devices": list(self.devices.values())}, o)
        new.replace(media.ROOT / "share.json")

    # --- the parent's side ---
    def start(self, film, ip=""):
        with self.lock:
            self._load()
            can = addresses()
            if not can:
                raise RuntimeError("This computer isn’t in a home network right now. Connect it to the same Wi-Fi as your phone or TV.")
            ip = ip if ip in can else can[0]
            self.choose(film)
            if self.server and self.ip == ip:
                return
            self.stop()
            self._listen(ip)
            threading.Thread(target=self._watch, args=(self.server,), daemon=True).start()

    def _listen(self, ip):
        for port in (self.port, 0):
            try:
                self.server = Server((ip, port), handler(self))
                break
            except OSError:
                if not port:
                    raise RuntimeError("Matinee couldn’t open a door to the home network.") from None
        self.ip, self.port = ip, self.server.server_address[1]
        self._save()
        threading.Thread(target=self.server.serve_forever, args=(0.2,), daemon=True).start()

    def stop(self):
        with self.lock:
            s, self.server, self.code = self.server, None, None
        if s:
            s.shutdown()
            s.server_close()
            s.cut()
            self.hall().leave(*[v for v in list(self.hall().shows) if v.startswith("home ")])

    def choose(self, film):
        m = self.movie(film)
        if not m.data:
            raise RuntimeError("Go through the film first.")
        self.film = m.id

    def _watch(self, server):
        """Switches it off once Matinee's window is gone, and keeps the computer awake while someone watches."""
        began, awake = time.time(), None
        while self.server is server:
            time.sleep(2)
            if not window.PAGES["open"] and time.time() - max(began, window.PAGES["seen"]) > ALONE:
                self.stop()
            busy = any(v.startswith("home ") and time.time() - s.tracks["v"].used < 60 for v, s in list(self.hall().shows.items()))
            if busy and not awake:
                awake = media.awake()
                awake.__enter__()
            elif awake and not busy:
                awake.__exit__(None, None, None)
                awake = None
        if awake:
            awake.__exit__(None, None, None)

    def invite(self, role):
        """A code to type and a longer one inside the QR code. Each new one ends the one before."""
        if not self.server:
            raise RuntimeError("Switch it on first.")
        if role not in ROLES:
            raise RuntimeError("Choose what the device is for.")
        with self.lock:
            if len(self.devices) >= MOST:
                raise RuntimeError("Many devices are paired already. Remove one first.")
            self.code = {"code": f"{secrets.randbelow(10 ** 6):06d}", "token": secrets.token_urlsafe(16), "role": role, "until": time.monotonic() + CODE, "left": TRIES}

    def remove(self, id):
        with self.lock:
            self._load()
            if self.devices.pop(id, None):
                self._save()
        self.hall().leave("home " + id)

    def view(self):
        """For Matinee's own window."""
        with self.lock:
            self._load()
            on, c = bool(self.server), self.code
            if c and time.monotonic() > c["until"]:
                c = self.code = None
            at = f"{self.ip}:{self.port}"
            try:
                name = self.movie(self.film).info["name"] if self.film else ""
            except KeyError:
                name = ""
            return {"on": on, "address": f"http://{at}" if on else "", "film": {"id": self.film, "name": name} if on else None, "devices": [{k: x[k] for k in ("id", "role", "name", "since", "seen")} for x in self.devices.values()],
                    "others": [a for a in addresses() if a != self.ip] if on else [],
                    "code": {"code": c["code"], "role": c["role"], "left": round(c["until"] - time.monotonic()), "qr": qr.rows(f"http://{at}/#{c['token']}")} if on and c else None}

    # --- the devices' side ---
    def pair(self, said, agent):
        """The new device's key, or None. Every guess counts, whoever makes it."""
        with self.lock:
            c = self.code
            if not c or time.monotonic() > c["until"] or not isinstance(said, str):
                return None
            said = said.strip().replace(" ", "")
            if not any(hmac.compare_digest(said.encode(errors="replace"), c[k].encode()) for k in ("code", "token")):
                c["left"] -= 1
                if c["left"] <= 0:
                    self.code = None
                return None
            self.code = None
            id, key = secrets.token_hex(8), secrets.token_urlsafe(32)
            self.devices[id] = {"id": id, "hash": digest(key), "role": c["role"], "name": kind_of(agent), "since": int(time.time()), "seen": int(time.time())}
            self._save()
            return f"{id}.{key}"

    def clip(self, m, a, b):
        """A piece of the light copy around one scene, taken out as it is, so that it is there at once."""
        p = m.folder / f"clip-{hashlib.sha1(f'{a:.2f} {b:.2f} {m.info['aindex']}'.encode()).hexdigest()[:12]}.mp4"
        with self.clips:
            if not p.exists():
                for x in sorted(m.folder.dir.glob("clip-*.mp4"), key=lambda x: x.stat().st_mtime)[:-20]:
                    x.unlink(missing_ok=True)
                part = p.with_suffix(".part.mp4")
                media.run([media.tool("ffmpeg"), "-nostdin", "-v", "error", "-y", "-ss", f"{a:.3f}", "-i", m.folder / "proxy.mp4", "-t", f"{b - a:.3f}", "-c", "copy", "-movflags", "+faststart", part])
                part.replace(p)
        return p

    def who(self, cookie):
        """The paired device behind a request, or None."""
        m = re.search(r"(?:^|;\s*)matinee=([0-9a-f]{16})\.([\w-]{43})(?:;|$)", cookie or "")
        d = self.devices.get(m[1]) if m else None
        if not hmac.compare_digest(digest(m[2] if m else ""), d["hash"] if d else "0" * 64):
            return None
        now = int(time.time())
        if now - d["seen"] > 600:
            with self.lock:
                d["seen"] = now
                self._save()
        return d


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"   # on Windows that would let another program take the same door

    def __init__(self, *a):
        self.room, self.lines, self.door = threading.BoundedSemaphore(CROWD), {}, threading.Lock()   # lines: who is at the other end, and until when
        super().__init__(*a)

    def server_bind(self):
        """Without looking up this computer's name, as in app.Server."""
        import socketserver
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address

    def verify_request(self, request, address):
        return at_home(address[0])

    def process_request(self, request, address):
        with self.door:
            few = sum(who == address[0] for who, _ in self.lines.values()) < EACH and self.room.acquire(blocking=False)
            if few:
                self.lines[request] = (address[0], time.monotonic() + ASKING)
        if not few:
            return self.shutdown_request(request)
        super().process_request(request, address)

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            with self.door:
                self.lines.pop(request, None)
            self.room.release()

    def more(self, request, seconds):
        """A new time limit for this connection."""
        with self.door:
            if request in self.lines:
                self.lines[request] = (self.lines[request][0], time.monotonic() + seconds)

    def service_actions(self):
        """Several times a second: ends what takes too long, however steadily it trickles."""
        now = time.monotonic()
        with self.door:
            late = [r for r, (_, until) in self.lines.items() if until < now]
        self.cut(late)

    def cut(self, which=None):
        """Ends the connections that are still open: switched off means off."""
        with self.door:
            which = list(self.lines) if which is None else which
        for r in which:
            try:
                r.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def handle_error(self, request, address):
        pass   # nothing that a stranger sends is worth a line in a log


def handler(share):
    class Handler(share.answers):
        timeout = 20   # seconds a silent connection is kept
        server_version, sys_version = "Matinee", ""
        policy = "default-src 'self'; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; form-action 'none'; base-uri 'none'"

        def end_headers(self):
            self.send_header("referrer-policy", "no-referrer")
            self.send_header("cross-origin-resource-policy", "same-origin")
            super().end_headers()

        def _no(self, code, **more):
            self._json({"error": {401: "Pair this device first.", 403: "Not allowed.", 404: "Not found.", 410: "The edit has changed.", 429: "That code doesn’t fit."}.get(code, "That didn’t work."), **more}, code)

        def _from_here(self, changes):
            """Asked by our own page under this computer's own address. That shuts out other web pages, also ones that
            pretend to live at this address (DNS rebinding): their Host is another name."""
            at = f"{share.ip}:{share.port}"
            origin = self.headers.get("origin")
            return self.headers.get_all("host") == [at] and (origin == f"http://{at}" and self.headers.get("x-matinee") == "1" if changes else origin in (None, f"http://{at}")) and self.headers.get("sec-fetch-site", "same-origin") in ("same-origin", "none")

        def _film(self):
            return share.movie(share.film)

        def do_GET(self):
            self._answer(self._get, False)

        def do_POST(self):
            self._answer(self._post, True)

        def handle_one_request(self):
            self.server.more(self.connection, ASKING)
            super().handle_one_request()

        def _answer(self, work, changes):
            self.server.more(self.connection, ANSWER)
            try:
                if share.server is None or not at_home(self.client_address[0]) or not self._from_here(changes):
                    self.close_connection = True
                    return self._no(403)
                try:
                    path = urllib.parse.urlsplit(self.path).path
                except ValueError:   # such as //[
                    return self._no(400)
                work(path)
            except (BrokenPipeError, ConnectionError, TimeoutError):
                self.close_connection = True
            except stream.Gone:
                self._no(410)
            except RuntimeError as e:
                self._no(400, **({"error": str(e)} if str(e) in PLAIN else {}))
            except Exception:
                traceback.print_exc()   # for this computer's log; the device only hears that it didn't work
                self._no(400)

        def _get(self, path):
            if path in PAGE:
                return self._file(WEB / PAGE[path])
            if path == "/lang.js":   # each device in its own language, unless one was chosen
                return self._bytes(languages.script(self._language()), "text/javascript")
            d = share.who(self.headers.get("cookie"))
            if not d:
                return self._no(401)
            if path == "/me":
                return self._json({"role": d["role"], "film": self._film().info["name"]})
            if path.startswith("/watch/"):
                return self._bytes(*share.hall().ask("home " + d["id"], self._film(), path[7:]))
            if d["role"] != "review":
                return self._no(403)
            if path == "/found":
                return self._json(found(self._film()))
            if m := re.fullmatch(r"/scene/([0-9a-f]{10}(?:\.[0-9a-f]{10}){0,40})/(still\.jpg|clip\.mp4|ready)", path):
                return self._scene(self._film(), m[1].split("."), m[2])
            self._no(404)

        def _scene(self, m, ids, what):
            m.edit()
            xs = [x for x in m.found if x["id"] in ids]
            if len(xs) != len(set(ids)):
                return self._no(404)
            f = float(media.fps(m.info))
            a, b = min(x["a"] for x in xs) / f, max(x["b"] for x in xs) / f
            if what == "still.jpg":
                p = m.folder / f"stills/{min(m.data['stills'] - 1, int((a + b) / 2 * f / m.data['every'] + 1e-6)):06d}.jpg"
                return self._file(p) if p.is_file() else self._no(404)
            p = share.clip(m, max(0, a - 1.5), min(b, a + LONG) + 1)
            return self._json({}) if what == "ready" else self._file(p)

        def _post(self, path):
            try:
                size = int(self.headers.get("content-length") or 0)
            except ValueError:
                size = -1
            if not 0 <= size <= 1 << 14 or self.headers.get("transfer-encoding"):
                self.close_connection = True
                return self._no(400)
            try:
                b = json.loads(self.rfile.read(size) or b"{}")
            except (ValueError, RecursionError):
                b = None
            if not isinstance(b, dict):
                return self._no(400)
            if path == "/pair":
                key = share.pair(b.get("code"), self.headers.get("user-agent"))
                if not key:
                    return self._no(429)
                self.cookie = f"matinee={key}; Path=/; Max-Age={FORGET}; HttpOnly; SameSite=Strict"
                return self._json({"role": share.who("matinee=" + key)["role"]})
            d = share.who(self.headers.get("cookie"))
            if not d:
                return self._no(401)
            if path != "/choose" or d["role"] != "review":
                return self._no(403)
            m, picks = self._film(), b.get("picks")
            m.edit()
            here = {x["id"] for x in m.found}
            if not isinstance(picks, dict) or len(picks) > 200 or any(i not in here or w not in (None, *plan.WAYS) for i, w in picks.items()):
                return self._no(400)
            was = b.get("was")   # an undo: only where that is still what was chosen
            with m.lock:
                now = m.settings["picks"]
                m.pick({i: w for i, w in picks.items() if not isinstance(was, dict) or now.get(i) == was.get(i)})
            self._json(found(m, brief=True))

        cookie = ""

        def send_header(self, name, value):
            super().send_header(name, value)
            if name == "content-type" and self.cookie:
                super().send_header("set-cookie", self.cookie)
                self.cookie = ""
    return Handler


PLAIN = {"Too many screens are watching already.", "The film can't be shown from there.", "Go through the film first.", "With these settings nothing of the film would be left.", "The preview couldn't be made."}


def found(m, brief=False):
    """What was found in the film, without anything else Matinee knows about it."""
    m.edit()
    f, on, picks = float(media.fps(m.info)), set(m.plan["gone"]), m.settings["picks"]
    if brief:
        return {"on": sorted(on), "picks": picks, "ways": {x["id"]: plan.way(x, m.used()) for x in m.found}}
    return {"name": m.info["name"], "picks": picks, "found": [{**{k: x[k] for k in ("id", "kind", "what", "name", "note", "by", "sure")}, **plan.tied(x), "text": x.get("text", ""), "strength": x.get("strength", 0), "start": round(x["a"] / f, 2), "end": round(x["b"] / f, 2), "on": x["id"] in on, "way": plan.way(x, m.used())} for x in m.found]}
