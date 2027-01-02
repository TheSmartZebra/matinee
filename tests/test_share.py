"""The door to the home network: what strangers, other web pages and paired devices can and can't do there."""
import http.client
import json
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from matinee import app, media, share, stream
from tests.test_stream import Film

KEYS = {"id", "kind", "what", "name", "note", "by", "sure", "text", "strength", "start", "end", "on", "way"}


class Home(unittest.TestCase):
    """On this computer's own line, which stands in for a home network."""
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        t = self.root = Path(d.name)
        m = self.m = Film(t, [(4, 8, "cut")], secs=12)
        m.info.update(name="holiday film", path=str(t / "a.mkv"))
        m.settings, m.picked = app.fresh_settings(), []
        m.found = [{"id": "0123456789", "kind": "scene", "what": "fighting", "name": "Fighting", "note": "", "by": "heard", "sure": 1, "strength": 2, "a": 48, "b": 72, "secret": "x"}]
        m.pick, m.lock = lambda p: m.picked.append(p), threading.RLock()
        (m.folder / "stills").mkdir()
        (m.folder / "stills/000005.jpg").write_bytes(b"jpg")
        for p in (mock.patch.object(media, "ROOT", t), mock.patch.object(share, "PORT", 0), mock.patch.object(share, "HOME", [share.ipaddress.ip_network("127.0.0.0/8")]),
                  mock.patch.object(share, "addresses", lambda: ["127.0.0.1"])):
            p.start()
            self.addCleanup(p.stop)
        self.hall = stream.Hall()

        self.share = share.Share(app.Answers, lambda: self.hall, lambda id: {"ab": m}[id])
        self.share.port = 0
        self.share.start("ab")
        self.addCleanup(self.share.stop)
        self.at = f"127.0.0.1:{self.share.port}"

    def ask(self, path, body=None, cookie="", method=None, raw=None, **head):
        c = http.client.HTTPConnection("127.0.0.1", self.share.port, timeout=40)
        h = {"Host": self.at, **({"Cookie": "matinee=" + cookie} if cookie else {})}
        if body is not None or raw is not None:
            h.update({"Origin": "http://" + self.at, "x-matinee": "1"})
        h.update({k.replace("_", "-"): v for k, v in head.items()})
        h = {k: v for k, v in h.items() if v is not None}
        try:
            c.putrequest(method or ("GET" if "Origin" not in h and body is None and raw is None else "POST"), path, skip_host=True, skip_accept_encoding=True)
            data = raw if raw is not None else json.dumps(body).encode() if body is not None else b""
            for k, v in h.items():
                c.putheader(k, v)
            if data and "content-length" not in {k.lower() for k in h}:
                c.putheader("Content-Length", str(len(data)))
            c.endheaders(data)
            r = c.getresponse()
            self.head = dict(r.getheaders())
            return r.status, r.read()
        finally:
            c.close()

    def paired(self, role="review"):
        self.share.invite(role)
        self.assertEqual(self.ask("/pair", {"code": self.share.code["code"]})[0], 200)
        k = self.head["set-cookie"]
        self.assertIn("HttpOnly; SameSite=Strict", k)
        return k.split("=", 1)[1].split(";")[0]

    def test_strangers_get_nothing(self):
        for path in ("/me", "/found", "/watch/about.json", "/watch/x/v0.m4s", "/scene/0123456789/clip.mp4", "/media/ab/proxy.mp4", "/api/about", "/api/browse?dir=/", "/app.js", "/../app.py", "/%2e%2e/app.py", "/index.html", "//etc/passwd", "/share.json"):
            code, b = self.ask(path)
            self.assertEqual(code, 401, path)
            self.assertNotIn(b"holiday", b)
        for path in ("/choose", "/api/export", "/api/open"):
            self.assertEqual(self.ask(path, {"picks": {}})[0], 401, path)
        self.assertEqual(self.ask("/")[0], 200)
        self.assertIn("frame-ancestors 'none'", self.head["content-security-policy"])
        k = self.paired()
        for bad in (k[:-1] + ("a" if k[-1] != "a" else "b"), "0" * 16 + k[16:], k.split(".")[0] + ".", k + "a", "../" + k, k.upper()):
            self.assertEqual(self.ask("/me", cookie=bad)[0], 401, bad)
        self.assertEqual(self.ask("/me", cookie=k)[0], 200)

    def test_each_device_in_its_own_language(self):
        for asked, code in (("es-ES,es;q=0.9", b'"code": "es"'), ("de", b'"code": "en"')):
            got = self.ask("/lang.js", accept_language=asked)
            self.assertEqual((got[0], code in got[1], b"holiday" in got[1]), (200, True, False))

    def test_codes_work_once_and_not_for_long(self):
        self.assertEqual(self.ask("/pair", {"code": "000000"})[0], 429)   # nobody was invited
        self.share.invite("watch")
        good = self.share.code["code"]
        bad = "000000" if good != "000000" else "111111"
        for _ in range(share.TRIES):
            self.assertEqual(self.ask("/pair", {"code": bad})[0], 429)
        self.assertEqual(self.ask("/pair", {"code": good})[0], 429)
        self.share.invite("watch")
        token = self.share.code["token"]
        for odd in (None, 7, ["x"], {"a": 1}, "", "１２３４５６", "x" * 9000):
            self.assertEqual(self.ask("/pair", {"code": odd})[0], 429)
        self.share.invite("watch")
        self.assertEqual(self.ask("/pair", {"code": token})[0], 429)   # a new code ends the old one
        token = self.share.code["token"]
        self.assertEqual(self.ask("/pair", {"code": token})[0], 200)
        self.assertEqual(self.ask("/pair", {"code": token})[0], 429)
        self.share.invite("watch")
        self.share.code["until"] = time.monotonic() - 1
        self.assertEqual(self.ask("/pair", {"code": self.share.code["code"]})[0], 429)
        self.assertNotIn(token, (self.root / "share.json").read_text())

    def test_only_one_of_many_at_once_gets_the_code(self):
        self.share.invite("watch")
        code, got = self.share.code["code"], []
        all_ = [threading.Thread(target=lambda: got.append(self.share.pair(code, "x"))) for _ in range(20)]
        [t.start() for t in all_], [t.join() for t in all_]
        self.assertEqual(len([g for g in got if g]), 1)

    def test_other_web_pages_are_kept_out(self):
        k = self.paired()
        for host in ("evil.example", "evil.example:" + self.at.split(":")[1], "localhost:" + self.at.split(":")[1], "127.0.0.1", "", None):   # DNS rebinding
            self.assertEqual(self.ask("/found", cookie=k, Host=host)[0], 403, host)
            self.assertEqual(self.ask("/", Host=host)[0], 403, host)
        for head in ({"Origin": "http://evil.example"}, {"Origin": "null"}, {"Origin": None}, {"Origin": "https://" + self.at}, {"x-matinee": None}, {"sec_fetch_site": "cross-site"}, {"sec_fetch_site": "same-site"}):
            self.assertEqual(self.ask("/choose", {"picks": {"0123456789": "keep"}}, k, **head)[0], 403, head)
        self.assertEqual(self.ask("/found", cookie=k, method="GET", Origin="http://evil.example")[0], 403)
        self.assertEqual(self.ask("/found", cookie=k, sec_fetch_site="cross-site")[0], 403)
        self.assertEqual(self.m.picked, [])
        self.assertFalse([x for x in self.head if x.lower().startswith("access-control")])
        for method in ("OPTIONS", "PUT", "DELETE", "HEAD", "TRACE"):
            self.assertEqual(self.ask("/found", cookie=k, method=method)[0], 501, method)

    def test_a_tv_only_watches(self):
        k = self.paired("watch")
        self.assertEqual(json.loads(self.ask("/me", cookie=k)[1]), {"role": "watch", "film": "holiday film"})
        for path in ("/found", "/scene/0123456789/clip.mp4", "/scene/0123456789/still.jpg"):
            self.assertEqual(self.ask(path, cookie=k)[0], 403, path)
        self.assertEqual(self.ask("/choose", {"picks": {"0123456789": "keep"}}, k)[0], 403)
        self.assertEqual(self.m.picked, [])
        self.only_what_is_allowed(k)
        code, b = self.ask("/watch/about.json", cookie=k)
        d = json.loads(b)
        self.assertEqual(code, 200)
        self.assertLess(d["long"], 8.5)   # four of twelve seconds are gone, and nothing tells where
        self.assertNotIn("cuts", b.decode())
        self.assertEqual(self.ask(f"/watch/{d['key']}/v0.m4s", cookie=k)[0], 200)
        self.assertIn(b"v0.m4s", self.ask(f"/watch/{d['key']}/v.m3u8", cookie=k)[1])
        for bad in ("../ab/proxy.mp4", "proxy.mp4", "v0.m4s/..", "%2e%2e/proxy.mp4"):
            self.assertEqual(self.ask(f"/watch/{d['key']}/{bad}", cookie=k)[0], 410, bad)

    def only_what_is_allowed(self, k):
        """No paired device reaches the original, settings, files, the list of devices or any other action."""
        for path in ("/media/ab/proxy.mp4", "/media/ab/stills/000005.jpg", "/api/about", "/api/movie?id=ab", "/api/browse?dir=/", "/api/summary?id=ab", "/api/captions?id=ab", "/api/home", "/share.json", "/app.js"):
            self.assertIn(self.ask(path, cookie=k)[0], (403, 404), path)
        for path in ("open", "settings", "export", "clip", "scan", "forget", "edl", "app", "test", "download", "stop", "show", "pick", "try", "summary", "subtitles", "learned", "unlearn", "switch", "language", "home"):
            for at in ("/" + path, "/api/" + path):
                self.assertEqual(self.ask(at, {"id": "ab", "path": "/etc/passwd", "do": "invite", "role": "review"}, k)[0], 403, at)
        self.assertIsNone(self.share.code)

    def test_a_phone_goes_through_scenes(self):
        k = self.paired()
        self.only_what_is_allowed(k)
        d = json.loads(self.ask("/found", cookie=k)[1])
        self.assertEqual((set(d), set(d["found"][0]) - {"scene", "unsure"}), ({"name", "picks", "found"}, KEYS))
        self.assertNotIn(str(self.root), json.dumps(d))
        self.assertEqual(self.ask("/scene/0123456789/still.jpg", cookie=k), (200, b"jpg"))
        self.assertEqual(self.ask("/scene/0123456789/clip.mp4", cookie=k, Range="bytes=4-7"), (206, b"ftyp"))
        clip = self.root / "clip.mp4"
        clip.write_bytes(self.ask("/scene/0123456789/clip.mp4", cookie=k)[1])
        self.assertAlmostEqual(media.probe(clip)["duration"], 3.5, delta=0.2)   # two to three seconds into the film, and a little around it
        self.m.found[0]["id"] = "ten-0123456789"   # a choice that came along from the first ten minutes
        self.assertEqual(self.ask("/scene/ten-0123456789/still.jpg", cookie=k), (200, b"jpg"))
        self.m.found[0]["id"] = "0123456789"
        for bad in ("/scene/9999999999/clip.mp4", "/scene/0123456789/proxy.mp4", "/scene/../still.jpg", "/scene/0123456789.9999999999/still.jpg"):
            self.assertEqual(self.ask(bad, cookie=k)[0], 404, bad)
        self.assertEqual(self.ask("/choose", {"picks": {"0123456789": "mute"}}, k)[0], 200)
        self.assertEqual(self.m.picked, [{"0123456789": "mute"}])
        for bad in ({"0123456789": "explode"}, {"nobody": "keep"}, {"0123456789": {"a": 1}}, ["x"], "x", None):
            self.assertEqual(self.ask("/choose", {"picks": bad, "settings": {"own_words": ["x"]}}, k)[0], 400, bad)
        self.assertEqual(len(self.m.picked), 1)

    def test_odd_requests(self):
        k = self.paired()
        for head, raw in (({"Content-Length": "99999999"}, b"x"), ({"Content-Length": "-5"}, b"x"), ({"Content-Length": "x"}, b"x"), ({}, b"["), ({}, b"[1]"), ({}, b"[" * 9000), ({"Transfer-Encoding": "chunked", "Content-Length": "0"}, b"")):
            self.assertEqual(self.ask("/choose", raw=raw, cookie=k, **head)[0], 400, (head, raw[:9]))
        with mock.patch.object(share.traceback, "print_exc") as log:   # what a stranger sends leaves no trace in the log
            for path in ("//[", "/%00", "/scene/%ff/clip.mp4", "http://[::1", "/watch/" + "9" * 5000, "/watch/x/v%D9%A3.m4s"):
                self.assertIn(self.ask(path, cookie=k)[0], (400, 404, 410), path)
            self.share.invite("watch")
            for code in ("\ud800", "\x00", "１２３４５６", "9" * 9999, 5, None, [], {"a": 1}):
                self.assertIn(self.ask("/pair", {"code": code})[0], (400, 429), code)
            for picks in ({"\ud800": "keep"}, {"0123456789": "\ud800"}, {"0123456789": []}):
                self.assertEqual(self.ask("/choose", {"picks": picks}, k)[0], 400)
            log.assert_not_called()
        for r in ("bytes=x-", "bytes=-", "bytes=5-1", "bytes=999999999-", "bytes=0-1,3-4", "x" * 2000):
            self.assertIn(self.ask("/home.js", Range=r)[0], (200, 416), r)
        with mock.patch.object(share.Server, "verify_request", lambda s, r, a: share.at_home("8.8.8.8")):
            with self.assertRaises((ConnectionError, http.client.HTTPException)):
                self.ask("/")

    def test_a_crowd_doesn_t_lock_it_up(self):
        here = ("127.0.0.1", self.share.port)
        lines = [socket.create_connection(here) for _ in range(20)]
        time.sleep(0.5)
        self.assertEqual(len(self.share.server.lines), share.EACH)          # one device can't take every place
        other = socket.create_connection(here, source_address=("127.0.0.2", 0))
        other.sendall(f"GET / HTTP/1.1\r\nHost: {self.at}\r\n\r\n".encode())
        self.assertIn(b" 200 ", other.recv(4096))
        lines += [socket.create_connection(here, source_address=(f"127.0.0.{n}", 0)) for n in range(3, 8) for _ in range(9)]
        time.sleep(0.5)
        self.assertLessEqual(len(self.share.server.lines), share.CROWD)
        for s in (*lines, other):
            s.close()
        time.sleep(0.5)
        self.assertEqual(self.ask("/")[0], 200)

    def test_a_trickle_is_cut_off(self):
        """A byte now and then doesn't hold a place for ever."""
        with mock.patch.object(share, "ASKING", 1):
            s = socket.create_connection(("127.0.0.1", self.share.port), timeout=5)
            s.sendall(b"GET / HTTP/1.1\r\n")
            t = time.monotonic()
            with self.assertRaises(ConnectionError):
                while time.monotonic() - t < 6:
                    s.sendall(b"a")
                    time.sleep(0.1)
            self.assertLess(time.monotonic() - t, 3)
            s.close()
        self.assertEqual(self.ask("/")[0], 200)

    def test_off_means_off(self):
        k = self.paired()
        s = socket.create_connection(("127.0.0.1", self.share.port), timeout=5)
        s.sendall(f"GET /me HTTP/1.1\r\nHost: {self.at}\r\nCookie: matinee={k}\r\n\r\n".encode())
        got = b""
        while b"}" not in got:
            got += s.recv(4000)
        self.share.stop()
        try:
            self.assertEqual(s.recv(100), b"")
        except ConnectionError:
            pass
        with self.assertRaises(OSError):
            self.ask("/")
        self.assertFalse(self.share.view()["on"])
        fresh = share.Share(app.Answers, lambda: self.hall, lambda id: self.m)
        self.assertEqual((fresh.view()["on"], len(fresh.view()["devices"])), (False, 1))   # a new start: off, but the phone is remembered
        self.share.start("ab")
        self.at = f"127.0.0.1:{self.share.port}"
        self.assertEqual(self.ask("/me", cookie=k)[0], 200)
        self.share.remove(k.split(".")[0])
        self.assertEqual(self.ask("/me", cookie=k)[0], 401)

    def test_it_ends_with_the_window(self):
        with mock.patch.dict(app.window.PAGES, open=0, seen=0), mock.patch.object(share, "ALONE", 0.5):
            end = time.time() + 8
            while self.share.server and time.time() < end:
                time.sleep(0.2)
        self.assertIsNone(self.share.server)


class Addresses(unittest.TestCase):
    def test_home_only(self):
        for ip, ok in (("192.168.1.9", True), ("10.0.0.2", True), ("172.20.1.1", True), ("172.32.0.1", False), ("127.0.0.1", False), ("8.8.8.8", False), ("100.64.0.1", False), ("169.254.1.1", False), ("::1", False), ("fe80::1", False), ("x", False)):
            self.assertEqual(share.at_home(ip), ok, ip)
        self.assertTrue(all(map(share.at_home, share.addresses())))


if __name__ == "__main__":
    unittest.main()
