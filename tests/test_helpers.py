"""The online helpers against a pretend provider: what is sent, what is read back, and that a key never leaves unprotected."""
import io
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

from matinee import app, judge, plan

ANSWER = json.dumps({"about": "Two people fight", "found": [{"what": "fighting", "strength": 3, "stills": [1, 2], "why": "punches"}]})


class Fake(BaseHTTPRequestHandler):
    seen, reply = [], (200, None)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        Fake.seen.append((self.path, dict(self.headers), body))
        code, data = Fake.reply
        data = data or ({"content": [{"type": "text", "text": ANSWER}], "stop_reason": "end_turn"} if "messages" == self.path.split("/")[-1] else {"choices": [{"message": {"content": ANSWER}}]})
        data = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


class Helpers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = HTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=cls.s.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.s.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.s.shutdown()
        cls.s.server_close()

    def setUp(self):
        Fake.seen, Fake.reply = [], (200, None)

    def check(self, c):
        got = judge.parse(c.ask(b"\xff\xd8picture", "Look at these"), [10, 11, 12])
        self.assertEqual(got["found"][0]["what"], "fighting")
        self.assertEqual(got["found"][0]["stills"], [10, 11])
        return Fake.seen[-1]

    def test_anthropic(self):
        path, head, body = self.check(judge.Anthropic("k1", "claude-haiku-5-5", self.url))
        self.assertEqual((path, head["x-api-key"]), ("/v1/messages", "k1"))
        self.assertEqual(body["messages"][0]["content"][0]["type"], "image")

    def test_openai_style(self):
        path, head, body = self.check(judge.OpenAI("k2", "m", self.url))
        self.assertEqual((path, head["authorization"]), ("/chat/completions", "Bearer k2"))

    def test_a_refused_key_stops_with_the_reason(self):
        Fake.reply = (401, {"error": {"message": "invalid key"}})
        with self.assertRaisesRegex(judge.Refused, "invalid key"):
            judge.Anthropic("bad", "m", self.url).ask(b"x", "t")

    def test_too_busy_can_be_tried_again(self):
        Fake.reply = (429, {"error": {"message": "slow down"}})
        with self.assertRaises(RuntimeError) as e:
            judge.OpenAI("k", "m", self.url).ask(b"x", "t")
        self.assertNotIsInstance(e.exception, judge.Refused)

    def leads(self, *ips):
        """As if every name led to these addresses."""
        return mock.patch.object(judge.socket, "getaddrinfo", lambda host, port, **k: [(10 if ":" in i else 2, 1, 6, "", (i, port)) for i in ips])

    def test_where_an_address_leads(self):
        for url in ("http://localhost:1/v1", "http://LOCALHOST:1", "http://127.0.0.1:1", "http://127.8.9.1:1", "http://[::1]:1"):
            self.assertTrue(judge.reach(url, key=True), url)
        self.assertIsNone(judge.reach("HTTPS://example.com/v1", key=True))
        for ip in ("10.1.2.3", "172.16.0.1", "172.31.255.1", "192.168.1.5", "fd00::5", "fe80::1%eth0", "::ffff:192.168.1.5"):
            with self.leads(ip):
                with self.assertRaises(judge.AtHome):
                    judge.reach("http://pc:11434/v1")
                with self.assertRaisesRegex(judge.Refused, "send a key"):
                    judge.reach("http://pc:11434/v1", key=True, allowed=True)
                self.assertTrue(judge.reach("http://pc:11434/v1", allowed=True))
        tricks = ["http://localhost.example.com/v1", "http://localhost@example.com/v1", "http://127.0.0.1@example.com", "HTTP://EXAMPLE.COM", "http://192.168.1.5.example.com"]
        for ips in (("93.184.216.34",), ("192.168.1.5", "93.184.216.34"), ("172.32.0.1",), ("192.169.0.1",), ("2606:2800::1",), ("::ffff:93.184.216.34",), ("0.0.0.0",)):
            for url in tricks:
                with self.leads(*ips), self.assertRaisesRegex(judge.Refused, "needs https"):
                    judge.reach(url, allowed=True)
        for url in ("", "localhost:11434/v1", "ftp://localhost", "http://", "http://[::1", "http://localhost:99999"):
            with self.assertRaisesRegex(judge.Refused, "whole address"):
                judge.reach(url)

    def test_nothing_is_sent_before_the_yes(self):
        """The pretend provider stands for a computer at home: it is counted as one for this test."""
        home = self.url.replace("127.0.0.1", "pc")
        real = judge.socket.getaddrinfo
        with mock.patch.object(judge.socket, "getaddrinfo", lambda host, *a, **k: real("127.0.0.1", *a, **k)), mock.patch.object(judge.ipaddress.IPv4Address, "is_loopback", False), \
                mock.patch.object(judge, "HOME", [judge.ipaddress.ip_network("127.0.0.0/8")]):
            with self.assertRaises(judge.AtHome):
                judge.connect("custom", "", "m", home, "http://another").ask(b"x", "t")
            with self.assertRaisesRegex(judge.Refused, "send a key"):
                judge.connect("custom", "k", "m", home, home).ask(b"x", "t")
            self.assertEqual(Fake.seen, [])
            _, head, _ = self.check(judge.connect("custom", "", "m", home, home))
            self.assertEqual(head["Host"], home.removeprefix("http://"))

    def test_a_redirect_is_not_followed(self):
        Fake.reply = (307, {"error": "elsewhere"})
        with self.assertRaises(RuntimeError):
            judge.OpenAI("", "m", self.url).ask(b"x", "t")
        self.assertEqual(len(Fake.seen), 1)

    def test_settings_ask_and_an_old_setting_asks_once(self):
        was = dict(app.APP)
        try:
            with tempfile.TemporaryDirectory() as t, mock.patch.object(app.media, "ROOT", Path(t)), mock.patch.object(app, "load_key", lambda k: ""), mock.patch.object(app, "about", dict), self.leads("192.168.1.5"):
                mine = {"provider": "custom", "model": "m", "url": "http://pc:1/v1"}
                with self.assertRaises(judge.AtHome):
                    app.post("app", mine)
                with self.assertRaises(judge.AtHome) as e:   # "Try it"
                    app.post("test", mine)
                self.assertEqual(e.exception.url, mine["url"])
                self.assertNotEqual(app.APP["url"], mine["url"])
                app.post("home-http", {"url": mine["url"]})
                app.post("app", mine)
                self.assertEqual(app.APP["url"], mine["url"])
                with self.assertRaises(judge.AtHome):
                    app.post("app", {**mine, "url": "http://other:1/v1"})
                app.APP.update(home_http="")   # as 1.0.0 left it
                m = mock.Mock(info={"aindex": None, "audio": []}, id="x", folder=Path(t), settings={})
                with mock.patch.object(app.JOBS, "start") as start:
                    with self.assertRaises(judge.AtHome) as e:
                        app.start_scan(m, only_review=True)
                    start.assert_not_called()
                    app.post("home-http", {"url": e.exception.url})
                    app.start_scan(m, only_review=True)
                    start.assert_called_once()
        finally:
            app.APP.clear()
            app.APP.update(was)

    def test_no_key_over_plain_http(self):
        for key in ("k", ""):
            with self.leads("93.184.216.34"), self.assertRaisesRegex(judge.Refused, "needs https"):
                judge.OpenAI(key, "m", "http://example.com/v1").ask(b"x", "t")


class Client:
    """Answers each stretch from a list; an exception in it is raised."""
    workers = 1

    def __init__(self, answers):
        self.answers, self.asked = list(answers), 0

    def ask(self, jpeg, text):
        self.asked += 1
        a = self.answers.pop(0) if self.answers else '{"about": "calm", "found": []}'
        if isinstance(a, Exception):
            raise a
        return a


class SecondLook(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        from matinee import scan
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.folder = scan.Folder(Path(t.name))
        (Path(t.name) / "stills").mkdir()
        b = io.BytesIO()
        Image.new("RGB", (64, 36)).save(b, "JPEG")
        for i in range(400):
            (Path(t.name) / f"stills/{i:06d}.jpg").write_bytes(b.getvalue())
        self.info = {"fps": [24, 1]}
        now, real = [0.0], judge.time   # a pretend clock, so waiting takes no time
        judge.time = SimpleNamespace(time=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))
        self.addCleanup(setattr, judge, "time", real)

    def look(self, quick, answers):
        n = quick[-1]["frames"][1]
        data = {"found_words": [], "words": [], "every": 24, "shots": [[a, a + 48] for a in range(0, n, 48)], "flashes": [], "bangs": [], "frames": n}
        old, judge.media.fps = judge.media.fps, lambda i: 24.0
        try:
            c = Client(answers)
            r = judge.review(self.folder, self.info, data, quick, c, "thorough")
            return r, plan.findings(self.folder, self.info, data, quick), c
        finally:
            judge.media.fps = old

    def beat(self, k, n=24, **where):
        return {"frames": [k * n * 24, (k + 1) * n * 24], "stills": [k * n, (k + 1) * n], "scores": {c: 0.97 for c in where}, "where": where, "sounds": []}

    def test_marked_stills_are_shown(self):
        q = self.beat(0, nudity=[4, 5], blood=[10], kissing=[21, 22])
        pick = judge.choose(q)
        self.assertEqual(len(pick), 9)
        self.assertTrue({4, 5} & set(pick) and 10 in pick and {21, 22} & set(pick))
        self.assertEqual(judge.choose(self.beat(0)), [0, 3, 6, 9, 12, 14, 17, 20, 23])
        self.assertEqual({(x["strength"], x["note"]) for x in self.look([q], [])[1]}, {(2, plan.CLEARED)})   # seen, and doubted: mild from now on

    def test_what_was_never_shown_stays(self):
        q = [self.beat(0, nudity=[4, 5])]
        self.folder.write("review.json", {"0": {"about": "calm", "found": []}})   # an answer from version 0.1.0
        self.assertEqual([x["what"] for x in self.look(q, [])[1]], ["nudity"])

    def test_declined_stretches_do_not_stop_the_rest(self):
        q = [self.beat(k, 4, blood=[k * 4]) for k in range(40)]
        r, found, c = self.look(q, [judge.Declined()] * 12)
        self.assertEqual((r["unanswered"], r["declined"], c.asked), (12, 12, 40))
        self.assertEqual({x["what"] for x in found}, {"blood"})

    def test_a_lost_connection_stops_it(self):
        q = [self.beat(k, 4) for k in range(40)]
        r, _, c = self.look(q, [OSError()] * 400)
        self.assertEqual((r["unanswered"], r["trouble"], c.asked), (40, ["no connection"], 32))
