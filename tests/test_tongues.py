"""Spanish and French words: what is found, what is left alone, subtitles in the film's own language, and English as before."""
import re
import tempfile
import unittest
from pathlib import Path

from matinee import app, catalog, render, scan, tongues

SWEAR = {"es": {
    "fword": ["¡Joder, qué frío!", "Me estás jodiendo", "No me chingues", "Vete a la chingada", "JODER"],
    "strong": ["¡Mierda!", "Eres un cabrón", "Son unos gilipollas", "hijo de puta", "¡Coño!", "No seas pendejo"],
    "deity": ["¡Dios mío!", "¡Por Dios!"],
    "mild": ["¡Maldita sea!", "¡Carajo!", "pinche coche"],
    "threat": ["Te voy a matar", "Está muerto", "lo mataron"],
    "substance": ["Estás borracho", "Dame una cerveza"],
    "body": ["Me hago pis", "el culo"],
    "insult": ["¡Idiota!", "¡Cállate!", "Eres estúpida", "qué ESTUPIDO"]},
  "fr": {
    "fword": ["Va te faire enculer", "espèce d'enculé", "Il m'a niqué"],
    "strong": ["Merde alors !", "Putain !", "Quel connard", "Tabarnak !", "une salope", "fils de pute"],
    "deity": ["Oh mon Dieu !", "nom de Dieu"],
    "mild": ["C'est foutu", "Quel bordel"],
    "threat": ["Je vais te tuer", "Il est mort", "Ils l'ont tué"],
    "substance": ["Il est ivre", "Une bière", "l'alcool"],
    "body": ["Je dois faire pipi", "il a pété", "elle pète"],
    "insult": ["Espèce d'idiot", "Ta gueule !", "imbécile", "Ferme-la !"]}}
CLEAN = {"es": ["Hola, ¿cómo estás?", "Coge el autobús", "Vamos a la playa con mi papa", "El computador está en la mesa", "El negro es un color", "La concha del mar", "Mi tío Dios-dado vive en Madrid", "Adiós, amigo", "Un disputado partido", "el matemático", "El médico me curó", "una ventana abierta", "el cultivo", "Gracias a Dios estamos en casa", "La película es muy buena", "el pico de la montaña", "Son las cinco y media", "Matilde tiene un gato"],
  "fr": ["Bonjour, comment allez-vous ?", "Peter est mon ami", "Un concert à Paris", "Je suis content", "La conduite est difficile", "Le contrat est signé", "Il a peur", "Le calice est en or", "une baguette", "La chatte dort sur le lit avec ses chatons", "Une amputation", "La reine et le roi", "Le tableau noir", "Mon cousin Dieudonné", "Il habite à Condé", "Adieu mes amis", "Le petit garçon", "J'ai perdu mon bonnet", "un accès violent", "la cloche se met en branle", "Il est attardé dans la rue", "Il faut que ça pète"]}


def said(text):
    return [[i * .3, i * .3 + .25, w, 1] for i, w in enumerate(text.split())]


class Words(unittest.TestCase):
    def test_found(self):
        for lang, kinds in SWEAR.items():
            for kind, lines in kinds.items():
                for t in lines:
                    with self.subTest(t, lang=lang):
                        self.assertIn(kind, {h["what"] for h in scan.match(said(t), language=lang)})

    def test_left_alone(self):
        for lang, lines in CLEAN.items():
            for t in lines:
                with self.subTest(t, lang=lang):
                    self.assertEqual([(h["what"], h["text"]) for h in scan.match(said(t), language=lang)], [])

    def test_lists(self):
        for lang in tongues.SPOKEN:
            kinds, innocent = tongues.compiled(lang)
            self.assertEqual([k for k, _ in kinds], list(catalog.WORDS))
            self.assertEqual(set(tongues.EXAMPLES[lang]), set(catalog.WORDS))
            for rx in [innocent, *(r for _, r in kinds)]:
                self.assertIsNone(rx.fullmatch(""))

    def test_own_words_come_first_and_english_stays_english(self):
        self.assertEqual([h["what"] for h in scan.match(said("el gato negro"), ["gato"], language="es")], ["custom"])
        for t in ("Oh shit, joder", "He dies, merde", "what the hell"):
            self.assertEqual(scan.match(said(t)), scan.match(said(t), language="en"))
            self.assertEqual(scan.match(said(t)), scan.match(said(t), language="de"))

    def test_written_in(self):
        for text, lang in (("No sé lo que me dices, pero está en la casa de mi madre", "es"), ("Je ne sais pas ce que tu veux, il est dans la maison", "fr"), ("I don't know what you want, it is in the house", "en"), ("Hm.", "")):
            self.assertEqual(tongues.written_in([[0, 1, text]]), lang)


class Subtitles(unittest.TestCase):
    def test_both_tracks_find_one_word(self):
        words = [[1, 1.3, "Oh", .9], [1.4, 1.8, "mierda", .9]]
        got = scan.find_words(words, [[.8, 2, "Oh shit"]], language="es", more=[([[.8, 2, "Oh, mierda."]], "es")])
        self.assertEqual([(w["what"], w["text"]) for w in got], [("strong", "mierda")])

    def test_only_written(self):
        got = scan.find_words([], [], language="fr", more=[([[10, 12, "Quel connard !"]], "fr")])
        self.assertEqual([(w["what"], w.get("by")) for w in got], [("strong", "subtitles")])

    def test_cleaned(self):
        plan = {"cuts": []}
        lift = [{"a": 1, "b": 1.5, "text": "mierda", "what": ["strong"]}]
        srt = render.subtitles([[0.5, 2, "¡Mierda! Vámonos, <i>cabrón</i>."], [8, 9, "Adiós"]], plan, 24, lift, language="es")
        self.assertNotRegex(srt, "(?i)mierda|cabrón|¡")
        self.assertIn("Vámonos", srt)
        self.assertIn("Adiós", srt)
        self.assertNotIn("Merde", render.subtitles([[0.5, 2, "Merde, on y va."]], plan, 24, [{"a": 1, "b": 1.5, "text": "merde", "what": ["strong"]}], language="fr"))

    def test_picked(self):
        with tempfile.TemporaryDirectory() as d:
            film = Path(d) / "film.mkv"
            one = "1\n00:00:01,000 --> 00:00:02,000\n{}\n"
            (Path(d) / "film.srt").write_text(one.format("english"), "utf8")
            (Path(d) / "film.es-419.srt").write_text(one.format("latino"), "utf8")
            (Path(d) / "film.french.srt").write_text(one.format("québec"), "utf8")
            (Path(d) / "film.essay.srt").write_text(one.format("no"), "utf8")
            info = {"path": str(film), "subs": []}
            self.assertEqual(scan.own_subtitles(info, "es")[0][2], "latino")
            self.assertEqual(scan.own_subtitles(info, "fr")[0][2], "québec")
            self.assertEqual(scan.subtitles(None, info)[0][2], "english")

    def test_an_older_scan(self):
        old = {"cues": [[1, 2, "Hi"]], "language": "es"}
        self.assertEqual(scan.tracks(old), [(old["cues"], "en")])
        self.assertEqual(scan.lines(old), old["cues"])


if __name__ == "__main__":
    unittest.main()
