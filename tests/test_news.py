"""The question for a newer version: once a day, without saying anything, and never in the way."""
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from matinee import media, news


class News(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.asked, self.says = [], b'{"tag_name": "v99.1.0", "body": "x"}'

        def urlopen(q, **k):
            self.asked.append(q)
            if isinstance(self.says, Exception):
                raise self.says
            return io.BytesIO(self.says)
        for p in (mock.patch.object(media, "ROOT", Path(d.name)), mock.patch.object(news.urllib.request, "urlopen", urlopen)):
            p.start()
            self.addCleanup(p.stop)

    def test_once_a_day(self):
        self.assertIsNone(news.newer())
        self.assertEqual([news.ask(1e9 + h * 3600) for h in (0, 1, 23, 24.1, 30)], [True, False, False, True, False])
        self.assertEqual(news.newer(), "99.1.0")
        q = self.asked[0]
        self.assertEqual((q.full_url, q.headers, q.data, q.get_method()), (news.LIST, {"User-agent": "Matinee"}, None, "GET"))

    def test_trouble_is_silent(self):
        for k, says in enumerate((OSError("no net"), b"<html>log in</html>", b"[]", b'{"tag_name": "nightly"}', b'{"tag_name": null}', b'{"tag_name": "v0.1.0"}', b'{"tag_name": "v1.0.0<script>"}')):
            self.says = says
            self.assertTrue(news.ask(1e9 + k * 90000))
            self.assertIsNone(news.newer(), says)
        self.assertEqual(len(self.asked), 7)


if __name__ == "__main__":
    unittest.main()
