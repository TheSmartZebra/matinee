"""The online helpers against a pretend provider: what is sent, what is read back, and that a key never leaves unprotected."""
import io
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from matinee import judge, plan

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

    def test_no_key_over_plain_http(self):
        with self.assertRaisesRegex(judge.Refused, "unprotected"):
            judge.OpenAI("k", "m", "http://example.com/v1").ask(b"x", "t")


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
