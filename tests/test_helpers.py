"""The online helpers against a pretend provider: what is sent, what is read back, and that a key never leaves unprotected."""
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from matinee import judge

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
