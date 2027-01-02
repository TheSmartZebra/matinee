"""The editor in a real browser: every change is saved for its own film, in order, also when answers are slow or saving fails.
Needs node 22 or newer and a browser of Chromium's family; without them it is left out."""
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from matinee import app, scan, share, stream
from tests.test_edit import film, ready

BROWSER = next((b for b in map(shutil.which, (os.environ.get("BROWSER_FOR_TESTS") or "-", "chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "brave-browser", "brave", "brave-browser-nightly", "microsoft-edge")) if b), None)
NODE = shutil.which("node")
NEW = NODE and int(subprocess.run([NODE, "-v"], capture_output=True, text=True).stdout.strip().lstrip("v").split(".")[0] or 0) >= 22


class Page:
    def __init__(self, url, folder):
        self.p = subprocess.Popen([NODE, str(Path(__file__).with_name("page.mjs")), BROWSER, str(folder), url], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.read()

    def read(self):
        line = self.p.stdout.readline()
        if not line:
            raise RuntimeError("the browser is gone")
        d = json.loads(line)
        if "error" in d:
            raise AssertionError(d["error"])
        return d.get("value")

    def ask(self, **d):
        self.p.stdin.write(json.dumps(d) + "\n")
        self.p.stdin.flush()
        return self.read()

    def js(self, x):
        return self.ask(js=x)

    def until(self, x, seconds=20):
        end = time.time() + seconds
        while time.time() < end:
            try:
                if self.js(f"return !!({x})"):
                    return
            except AssertionError:
                pass
            time.sleep(0.05)
        raise AssertionError(f"waited in vain: {x}\n{self.ask(wrong=True)}\n" + str(self.js("return document.body.innerText.slice(0, 600)")))

    def key(self, key, code="", mod=0, vk=0):
        self.ask(key=key, code=code, mod=mod, vk=vk)

    def close(self):
        self.p.stdin.close()
        try:
            self.p.wait(10)
        except subprocess.TimeoutExpired:
            self.p.terminate()
            self.p.wait(10)
        self.p.stdout.close()


@unittest.skipUnless(BROWSER and NEW, "no browser to try it in")
class Editor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.t = t = Path(cls.tmp.name)
        for p in (mock.patch.object(app, "LIB", t / "library"), mock.patch.object(app.media, "ROOT", t), mock.patch.dict(app.APP, {"extras": {}, "usual": None, "learn": False, "updates": False, "provider": "none"}), mock.patch.dict(app.MOVIES, clear=True)):
            p.start()
            cls.addClassCleanup(p.stop)
        cls.ids = []
        for name in "ab":
            film(t / (name + ".mkv"), "24", 20)
            m = app.Movie.open(t / (name + ".mkv"))
            _, data = ready(m.folder, t / (name + ".mkv"))
            m.folder.write("scan.json", {**data, "wording": scan.WORDING, "strobes": []})
            np.savez(m.folder / "scores.npz", **dict(np.load(m.folder / "scores.npz")), vecs=np.zeros((data["stills"], 768), "f2"))
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(t / (name + ".mkv")), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(m.folder / "proxy.mp4")], check=True, stdin=subprocess.DEVNULL)
            m.folder.write("quick.json", [{"frames": [k * 96, k * 96 + 48], "stills": [], "scores": {"fighting": 0.99}, "where": {"fighting": [k * 8 + 1]}} for k in range(4)])
            cls.ids.append(m.id)
        cls.wait, cls.full, cls.log = 0, False, []
        real = app.post

        def post(path, b):
            if path in ("settings", "wrong", "box"):
                time.sleep(cls.wait)
                if cls.full:
                    raise OSError(28, "No space left on device")
            if path in ("settings", "export"):
                cls.log.append(path)
            return {} if path == "export" else real(path, b)
        p = mock.patch.object(app, "post", post)
        p.start()
        cls.addClassCleanup(p.stop)
        cls.server, cls.url = app.serve()
        cls.addClassCleanup(cls.server.server_close)
        cls.addClassCleanup(cls.server.shutdown)
        cls.page = Page(cls.url, t / "profile")
        cls.addClassCleanup(cls.page.close)

    def setUp(self):
        type(self).wait, type(self).full = 0, False
        self.log.clear()
        for id in self.ids:
            m = app.movie(id)
            m.change({**app.fresh_settings(), "scenes": {**app.fresh_settings()["scenes"], "fighting": 3}})
        self.page.ask(go=self.url)
        self.page.until("document.querySelector('.lib')")
        self.open(0)
        self.page.ask(wrong=True)

    def tearDown(self):
        type(self).wait, type(self).full = 0, False
        self.assertEqual(self.page.ask(wrong=True), [])   # nothing broke unseen

    def open(self, n):
        self.page.js(f"await openId('{self.ids[n]}')")
        self.page.until(f"film && film.id === '{self.ids[n]}' && document.querySelector('#list .scene')")

    def saved(self, n=0):
        return json.loads((app.LIB / self.ids[n] / "settings.json").read_text())

    def found(self, n=0):
        return [x["id"] for x in app.movie(self.ids[n]).view()["found"]]

    def done(self):
        self.page.until("!lines_.size && !document.querySelector('dialog[open]')")

    def test_quick_review_saves(self):
        x = self.found()
        for wait in (0, 1.5):
            type(self).wait = wait
            self.page.js("reviewPage()")
            self.page.until("document.querySelector('#quick .ways button')")
            self.page.js("document.activeElement.blur()")
            for k in "kck":
                self.page.key(k)
            self.page.js("await home()")
            self.assertEqual(self.saved()["picks"], {x[0]: "keep", x[1]: "remove", x[2]: "keep"})
            self.assertEqual(self.page.js("return [...document.querySelectorAll('.note')].map(x => x.textContent)"), [])
            app.movie(self.ids[0]).change({**app.movie(self.ids[0]).settings, "picks": {}})
            self.open(0)

    def test_quick_review_takes_back(self):
        x = self.found()
        self.page.js("reviewPage()")
        self.page.until("document.querySelector('#quick .ways button')")
        self.page.js("document.activeElement.blur()")
        self.page.key("k")
        self.page.key("k")
        self.page.until("!lines_.size")
        app.movie(self.ids[0]).pick({x[1]: "blur"})   # on a phone
        self.page.key("u")
        self.page.key("u")
        self.page.until("!lines_.size")
        self.assertEqual(self.saved()["picks"], {x[1]: "blur"})

    def test_first_start_and_what_is_new(self):
        with tempfile.TemporaryDirectory() as t, mock.patch.object(app, "LIB", Path(t)), mock.patch.dict(app.APP, {"language": "", "language_asked": False, "told": ""}):
            self.page.ask(go=self.url)
            self.page.until("document.querySelectorAll('#dlg[open] [lang]').length === 3")
            self.page.js("setTimeout(() => document.querySelector('#dlg [lang=es]').click())")
            self.page.until("LANGUAGE.code === 'es' && document.querySelector('.start') && !document.querySelector('#dlg[open]')")
            self.assertEqual((app.APP["language"], app.APP["told"]), ("es", app.VERSION))   # nothing is new to someone new
        with mock.patch.dict(app.APP, {"language": "", "told": "1.0.1"}):
            self.page.ask(go=self.url)
            self.page.until("document.querySelector('.start .advice li')")
            self.assertFalse(self.page.js("return !!document.querySelector('#dlg[open]')"))
            self.page.js("document.querySelector('.start .advice button').click()")
            self.page.until("document.querySelector('.lib') && !document.querySelector('.start .advice')")
            self.assertEqual(app.APP["told"], app.VERSION)
        app.save_app()

    def test_show_and_sort(self):
        m = app.movie(self.ids[0])
        was = m.quick
        m.quick = [{"frames": [k * 96, k * 96 + 96], "stills": [], "scores": {what: 0.99}, "where": {what: list(range(k * 8, k * 8 + n))}} for k, (what, n) in enumerate((("fighting", 1), ("kissing", 7), ("alcohol", 3), ("nudity", 5)))]
        m.folder.write("quick.json", m.quick)
        m.found = None
        m.change({**app.fresh_settings(), "preset": "custom", "scenes": {**dict.fromkeys(app.fresh_settings()["scenes"], 0), "fighting": 4, "kissing": 4, "alcohol": 4, "nudity": 4}})
        try:
            self.page.ask(go=self.url)
            self.page.until("document.querySelector('.lib')")
            self.open(0)
            shown = lambda: self.page.js("return [...document.querySelectorAll('#list .scene')].map(e => rowsNow().find(x => keyOf(x) === e.dataset.k).what)")
            tick = lambda t: self.page.js(f"[...document.querySelectorAll('.sieve label')].find(l => l.textContent.startsWith({t!r})).querySelector('input').click()")
            sort = lambda k: self.page.js(f"const s = document.querySelector('.orders select'); s.value = '{k}'; s.dispatchEvent(new Event('change'))")
            self.assertEqual(shown(), ["fighting", "kissing", "alcohol", "nudity"])
            sort("long")
            self.assertEqual(shown(), ["kissing", "nudity", "fighting", "alcohol"])   # equally long ones stay in the film's order
            sort("type")
            self.assertEqual(shown(), ["fighting", "kissing", "nudity", "alcohol"])
            self.assertEqual(self.page.js("return [...document.querySelectorAll('.headed')].map(e => e.textContent)"), ["Violence and gore", "Sex, romance and nudity", "Alcohol, drugs and smoking"])
            self.page.js("document.querySelector('.orders button').click()")
            tick("Sex, romance")
            self.assertEqual(shown(), ["kissing", "nudity"])
            tick("Nudity")
            self.assertEqual(shown(), ["nudity"])
            tick("Nudity")
            tick("Sex, romance")
            self.page.js("[...document.querySelectorAll('.sieve button')].find(b => b.textContent === 'Keep all 2').click()")
            self.page.until("!lines_.size")
            keep = {x["what"]: x["way"] for x in m.view()["found"]}
            self.assertEqual(keep, {"fighting": "cut", "kissing": "keep", "alcohol": "cut", "nudity": "keep"})
            self.page.js("undo()")
            self.page.until("!lines_.size && !Object.keys(film.settings.picks).length")
            self.page.js("[...document.querySelectorAll('.sieve button')].find(b => b.textContent === 'Show everything').click()")
            self.assertEqual(len(shown()), 4)
            sort("time")
        finally:
            m.quick = was
            m.folder.write("quick.json", was)
            m.found = None

    def test_every_kind_of_change(self):
        """One of each, asked for at once with slow answers, and then home right away."""
        x = self.found()
        type(self).wait = 0.4
        self.page.js(f"""pick(['{x[0]}'], 'keep');
            change({{ settings: {{ scenes: {{ ...film.settings.scenes, blood: 1 }}, preset: 'custom' }} }});
            change({{ settings: {{ words: {{ ...film.settings.words, body: true }} }} }});
            change({{ settings: {{ said: {{ darn: false }} }} }});
            change({{ settings: {{ fears: ['loud'] }} }});
            change({{ settings: {{ own_words: ['clown'] }} }});
            change({{ settings: {{ word_way: 'cut' }} }});
            change({{ mine_add: [{{ id: 'm1', way: 'cut', a: 5, b: 6 }}] }});
            request('wrong', {{ ids: ['{x[1]}'], on: true }});
            request('box', {{ at: 200, box: [.2, .2, .4, .4] }});
            change({{ picks: {{ '{x[2]}': 'remove' }} }});
            await home()""")
        s = self.saved()
        self.assertEqual(s["picks"], {x[0]: "keep", x[1]: "keep", x[2]: "remove"})
        self.assertEqual((s["scenes"]["blood"], s["words"]["body"], s["said"], s["fears"], s["own_words"], s["word_way"], s["preset"]), (1, True, {"darn": False}, ["loud"], ["clown"], "cut", "custom"))
        self.assertEqual([m["id"] for m in s["mine"]], ["m1"])
        self.assertEqual(len(s["boxes"]), 1)

    def test_on_a_phone(self):
        """Three quick choices with slow answers, and the page is closed; one more, taken back after someone chose anew."""
        x, real = self.found(), app.Movie.pick

        def slow(m, picks):
            time.sleep(0.8)
            real(m, picks)
        with mock.patch.object(share, "PORT", 0), mock.patch.object(share, "HOME", [share.ipaddress.ip_network("127.0.0.0/8")]), mock.patch.object(share, "addresses", lambda: ["127.0.0.1"]), mock.patch.object(app.Movie, "pick", slow):
            at = share.Share(app.Answers, lambda: stream.Hall(), app.movie)
            at.port = 0
            at.start(self.ids[0])
            self.addCleanup(at.stop)
            at.invite("review")
            self.page.ask(go=f"http://{at.ip}:{at.port}/#{at.code['token']}")
            self.page.until("document.querySelector('.door h1') && document.querySelector('.door button')")
            self.page.js("await scenes(); document.activeElement.blur()")
            for k in "kck":
                self.page.key(k)
            self.page.ask(go="about:blank")
            want = {x[0]: "keep", x[1]: "remove", x[2]: "keep"}
            end = time.time() + 15
            while self.saved()["picks"] != want and time.time() < end:
                time.sleep(0.05)
            self.assertEqual(self.saved()["picks"], want)
            time.sleep(1)   # one device gets only so many connections at once
            self.page.ask(go=f"http://{at.ip}:{at.port}/")
            self.page.until("document.querySelector('.door button')")
            self.page.js("await scenes(); document.activeElement.blur()")
            self.page.until("document.querySelector('#quick .ways button')")
            self.page.key("k")
            end = time.time() + 10
            while self.saved()["picks"].get(x[3]) != "keep" and time.time() < end:
                time.sleep(0.05)
            real(app.movie(self.ids[0]), {x[3]: "blur"})   # at the computer
            self.page.key("u")
            time.sleep(2)
            self.assertEqual(self.saved()["picks"], {**want, x[3]: "blur"})

    def test_slow_answers(self):
        type(self).wait = 1.5
        x = self.found()
        self.page.js("for (const i of film.found.slice(0, 3)) { pick([i.id], 'keep'); await new Promise(r => setTimeout(r, 120)); } $('#home').click()")
        self.page.until("!film")
        self.assertEqual(self.saved()["picks"], dict.fromkeys(x[:3], "keep"))

    def test_another_film_meanwhile(self):
        type(self).wait = 1.5
        a, b = self.found(0), self.found(1)
        self.page.js(f"pick([film.found[0].id], 'keep'); await openId('{self.ids[1]}'); pick([film.found[1].id], 'keep'); await home()")
        self.assertEqual((self.saved(0)["picks"], self.saved(1)["picks"]), ({a[0]: "keep"}, {b[1]: "keep"}))

    def test_making_the_film_waits(self):
        type(self).wait = 1.5
        self.page.js("pick([film.found[0].id], 'remove'); await new Promise(r => setTimeout(r, 100)); pick([film.found[1].id], 'remove'); $('#make').click()")
        self.page.until("document.querySelector('#dlg .end .go')")
        self.page.js("$('#dlg .end .go').click()")
        end = time.time() + 20
        while "export" not in self.log and time.time() < end:
            time.sleep(0.05)
        self.assertEqual(self.log[-1], "export")
        self.assertEqual(len(self.saved()["picks"]), 2)
        self.page.js("close()")

    def test_closing_the_window(self):
        type(self).wait = 0.6
        x = self.found()
        self.page.js("for (const i of film.found.slice(0, 3)) { pick([i.id], 'keep'); await new Promise(r => setTimeout(r, 60)); }")
        self.page.ask(go="about:blank")
        end = time.time() + 10
        while len(self.saved()["picks"]) < 3 and time.time() < end:
            time.sleep(0.05)
        self.assertEqual(self.saved()["picks"], dict.fromkeys(x[:3], "keep"))

    def test_a_full_disk(self):
        x, was = self.found()[0], self.saved()
        type(self).full = True
        for act in (f"pick(['{x}'], 'keep')", "change({ mine_add: [{ id: 'm1', way: 'cut', a: 5, b: 6 }] }).catch(e => say(e.message))"):
            self.page.js(act)
            self.page.until("document.querySelector('.note')")
            self.assertIn("wasn’t saved. The disk is full.", self.page.js("return $('.note').textContent"))
            self.done()
            self.assertEqual(self.page.js(f"return [film.found.find(x => x.id === '{x}').on, film.settings.picks, film.settings.mine, past.length]"), [True, {}, [], 0])
        self.assertEqual(self.saved(), was)
        self.page.js(f"pick(['{x}'], 'keep'); $('#home').click(); await new Promise(r => setTimeout(r, 600))")   # one sees it before one goes
        self.assertTrue(self.page.js("return !!film && !!$('.note')"))

    def test_one_refused_change_leaves_the_others(self):
        x = self.found()
        self.page.js(f"pick(['{x[0]}'], 'keep'); change({{ settings: {{ fears: ['spiders'] }} }}).catch(e => say(e.message)); pick(['{x[1]}'], 'keep')")   # its model isn't here
        self.page.until("!lines_.size && $('.note')")
        self.assertEqual((self.saved()["picks"], self.saved()["fears"]), ({x[0]: "keep", x[1]: "keep"}, []))

    def test_undo_leaves_other_windows_alone(self):
        x, m = self.found(), app.movie(self.ids[0])
        self.page.js(f"pick(['{x[0]}'], 'keep'); await settled(); change({{ settings: {{ preset: 'custom', scenes: {{ ...film.settings.scenes, blood: 0 }} }} }}); await settled()")
        m.change(app.merged(m.settings, {"picks": {x[1]: "blur"}, "settings": {"scenes": {**m.settings["scenes"], "war": 1}, "fears": ["loud"]}}))   # another window
        self.page.js("await undo(); await undo()")
        s = self.saved()
        self.assertEqual((s["picks"], s["scenes"]["war"], s["fears"], s["scenes"]["blood"]), ({x[1]: "blur"}, 1, ["loud"], app.fresh_settings()["scenes"]["blood"]))
        self.assertEqual(s["preset"], "custom")   # not what the age group says, so not its name
        self.page.js("await redo()")
        m.pick({x[0]: "mute"})   # the same one, chosen anew elsewhere
        self.page.js("await undo()")
        self.assertEqual(self.saved()["picks"], {x[0]: "mute", x[1]: "blur"})
        self.assertIn("another window", self.page.js("return $('.note').textContent"))

    def test_undo_of_the_rest(self):
        x, was = self.found(), self.saved()
        self.page.js(f"await request('wrong', {{ ids: ['{x[1]}'], on: true }}); await request('box', {{ at: 200, box: [.2, .2, .4, .4] }}); await change({{ mine_add: [{{ id: 'm1', way: 'cut', a: 5.004, b: 6.0071 }}] }}); await undo(); await undo(); await undo()")
        self.assertEqual(self.saved(), was)

    def test_letters_leave_a_hidden_list_alone(self):
        self.page.js("chosen = keyOf(rowsNow()[0]); document.activeElement.blur(); $('[data-face=limits]').click(); document.activeElement.blur()")
        for k in "kbm":
            self.page.key(k)
        self.page.js("await settled()")
        self.assertEqual(self.saved()["picks"], {})
        self.page.js("$('[data-face=scenes]').click(); document.activeElement.blur()")
        self.page.key("k")
        self.page.js("await settled()")
        self.assertEqual(len(self.saved()["picks"]), 1)

    def test_undo_on_a_russian_keyboard(self):
        self.page.js("pick([film.found[0].id], 'keep'); await settled(); document.activeElement.blur()")
        self.page.key("я", "KeyZ", 2, 90)
        self.page.js("await settled()")
        self.assertEqual(self.saved()["picks"], {})
        self.page.key("н", "KeyY", 2, 89)
        self.page.js("await settled()")
        self.assertEqual(len(self.saved()["picks"]), 1)

    def test_an_own_cut_in_the_making(self):
        self.page.js("ownCut(null, 120); document.activeElement.blur()")
        self.assertEqual(self.page.js("return [filtering(), $('#sign').textContent]"), [False, "Original"])
        self.page.key("e", "KeyE")
        self.assertEqual(self.page.js("return [filtering(), $('#sign').textContent, !!within(5.5), !!mark]"), [True, "Edited", True, True])
        self.page.js("$('#home').click()")
        self.page.until("$('#ask').open")
        self.page.js("$('#ask').close('')")
        self.page.until("!$('#ask').open")
        self.assertTrue(self.page.js("return !!film && !!mark"))
        self.page.js("await saveOwn(); await home()")
        self.assertEqual(len(self.saved()["mine"]), 1)

    def test_extras_used_by_older_films(self):
        m = app.movie(self.ids[0])
        m.change({**m.settings, "extras": ["flashing"]})
        self.page.js("await home(); $('#more').click()")
        self.page.until("$('#dlg').open")
        self.assertEqual(self.page.js("return [...document.querySelectorAll('#dlg [data-some]')].map(i => [i.indeterminate, i.closest('label').textContent.includes('one film you opened before')])"), [[True, True]])
        self.page.js("close()")


if __name__ == "__main__":
    unittest.main()
