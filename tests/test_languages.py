import json
import re
import shutil
import subprocess
import unittest

from matinee import catalog, fears, judge, languages, scan, summary

WEB = languages.FILE.parent
SAID = ["3 cuts", "15 cuts, 4 min in all", "About 4 minutes, in 11 cuts close together. You lose: “Keep it. Stop.”", "45% of the film stays, in 16 pieces.", "“stop” at 1:02", "Keep “stop” at 1:02",
        "fighting at 1:00, weapons at 2:00", "For example: fighting at 1:00, kissing at 2:10.", "Close", " Close ", "close", "It was at /home/x. y/a.mkv. Put it back, or open it from its new place.", "Xyzzy plugh.", "0:12", "",
        "The film isn't at its place any more. Put it back, or open it from its new place.", "Second look: off", "Second look: Ollama", "Violence", "7:44, not scanned yet", "a\n\nClose", "With the settings for young children, the fast look finds most violent and frightening scenes by itself, but it also cuts harmless ones. Close", "Spanish and French", "You usually keep “Fighting” (mild). Keep it from now on?"]


class Languages(unittest.TestCase):
    def test_the_file_is_whole(self):
        for lang in ("es", "fr"):
            w = languages.words(lang)
            self.assertGreater(len(w), 500)
            for k, v in w.items():
                self.assertTrue(v.strip(), k)
                holes = lambda s: {h[2] for h in languages.HOLE.finditer(s)}
                self.assertEqual(holes(k), holes(v), k)
                if v in w:   # what is translated already must not be translated again into something else
                    self.assertEqual(w[v], v, (k, v))
        self.assertEqual(set(languages.words("es")), set(languages.words("fr")))
        keys = [x for x in languages.FILE.read_text("utf8").splitlines() if x.startswith("= ")]
        self.assertEqual(len(keys), len(set(keys)))

    def test_everything_that_can_be_chosen_has_words(self):
        said = [x for v in catalog.SCENES.values() for x in v[1:3]] + [v[0] for v in summary.AREAS.values()] + [v[0] for v in catalog.WORDS.values()] + [x for p in catalog.PRESETS.values() for x in (p["name"], p["note"])] \
            + [x for v in fears.listed().values() for x in (v["name"], v["hint"])] + [s[1] for s in scan.STAGES]
        for lang in ("es", "fr"):
            same = set(languages.words(lang).items())
            self.assertEqual([s for s in said if languages.tr(s, lang) == s and (s, s) not in same], [])

    def test_sentences(self):
        tr = lambda s: languages.tr(s, "es")
        self.assertEqual(tr("Keep “stop” at 1:02"), "Dejar “stop” en 1:02")   # what is said in a film stays as it is
        self.assertEqual(tr("You usually keep “Fighting” (mild). Keep it from now on?"), "Sueles dejar “Peleas” (leve). ¿Dejarlo a partir de ahora?")
        self.assertEqual((tr("Xyzzy plugh."), tr("close"), languages.tr("Close", "en")), ("Xyzzy plugh.", "cerrar", "Close"))

    def test_which_one(self):
        c = languages.choose
        self.assertEqual([c("", "es-MX,es;q=0.9,en;q=0.8"), c("", "de-DE,de;q=0.9,fr;q=0.5,en;q=0.1"), c("fr", "es"), c("", "en-US,en;q=0.9,es;q=0.8"), c("x", ""), c("", None), c("", "nonsense;;q=,")],
                         ["es", "fr", "fr", "en", "en", "en", "en"])

    def test_a_page(self):
        got = languages.page('<html lang="en"><style>p{}</style><h1 data-raw>Close</h1><p class="x">Close <i>Cancel</i></p><b>A &amp; B</b></html>', "es")
        self.assertEqual(got, '<html lang="es"><style>p{}</style><h1 data-raw>Close</h1><p class="x">Cerrar <i>Cancelar</i></p><b>A &amp; B</b></html>')

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_window_says_the_same(self):
        base = (WEB / "base.js").read_text("utf8")
        part = base[base.index("const WORDS"):base.index("// Text that is set later")]
        for lang in ("es", "fr"):
            js = languages.script(lang).decode().split(";document.")[0] + ";" + part + f"process.stdout.write(JSON.stringify({json.dumps(SAID)}.map(tr)))"
            self.assertEqual(json.loads(subprocess.run(["node", "-"], input=js.encode(), capture_output=True, check=True).stdout), [languages.tr(s, lang) for s in SAID])


if __name__ == "__main__":
    unittest.main()
