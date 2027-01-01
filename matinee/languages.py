"""Matinee's own words in other languages. The English sentence itself is the key; whatever has no translation stays
English. web/languages.txt holds them, web/base.js does the same lookup in the window (a test compares the two).

In a sentence, {0} stands for anything, {#0} for a number or a time. What stands between “ ” is film text or a name and is
left alone, unless it is written {~0}."""
import functools
import html
import json
import re
from pathlib import Path

FILE = Path(__file__).with_name("web") / "languages.txt"
NAMES = {"en": "English", "es": "Español", "fr": "Français"}
HOLE = re.compile(r"\{([#~]?)(\d)\}")


@functools.lru_cache
def words(lang):
    """{English: translation}"""
    out, key = {}, ""
    for line in FILE.read_text("utf8").splitlines():
        mark, _, text = line.partition(" ")
        if mark == "=":
            key = text.replace("'", "’")
        elif mark == lang:
            out[key] = text
    return out


def choose(wanted, header=""):
    """The language to show: the one chosen in the settings, else the first of the browser's (so the system's) that is here."""
    if wanted in NAMES:
        return wanted
    asked = [(-float(q or 1), i, tag.lower()) for i, (tag, q) in enumerate(re.findall(r"([A-Za-z]{2,3})(?:-[\w-]+)?\s*(?:;\s*q=(\d(?:\.\d+)?))?\s*(?:,|$)", header or ""))]
    return next((tag for _, _, tag in sorted(asked) if tag in NAMES), "en")


def script(lang):
    """What the page needs to speak this language."""
    return f"const LANGUAGE={json.dumps({'code': lang, 'names': NAMES, 'words': {} if lang == 'en' else words(lang)})};document.documentElement.lang=LANGUAGE.code;".encode()


def page(text, lang):
    """A finished page of HTML: everything that stands between its tags, except in elements marked raw."""
    if lang == "en":
        return text
    def say(m):
        return m[1] + html.escape(tr(html.unescape(m[2]), lang), quote=False)
    return re.sub(r"(<(?!style|script)[^<>]*(?<! data-raw)>)([^<>]+)(?=<)", say, text).replace('<html lang="en">', f'<html lang="{lang}">')


def _pattern(key):
    out, at, holes = "", 0, []
    for m in HOLE.finditer(key):
        out += re.escape(key[at:m.start()]) + (r"([\d.,:]+)" if m[1] == "#" else "(.+?)")
        holes.append((m[2], m[1] == "~" or key[m.start() - 1:m.start()] != "“"))
        at = m.end()
    return re.compile(out + re.escape(key[at:]), re.S), holes, len(HOLE.sub("", key))


@functools.lru_cache
def _patterns(lang):
    got = [(*_pattern(k), v) for k, v in words(lang).items() if HOLE.search(k)]
    return sorted(got, key=lambda x: -x[2])


@functools.lru_cache(4096)
def tr(s, lang):
    if lang == "en" or not re.search("[A-Za-z]", s):
        return s
    t = s.strip()
    at = s.index(t)
    return s[:at] + (_find(t, lang) or t) + s[at + len(t):]


def _find(t, lang):
    w = words(lang)
    if "\n" in t:
        return "\n".join(tr(p, lang) for p in t.split("\n"))
    t = t.replace("'", "’")
    if t in w:
        return w[t]
    for rx, holes, n, v in _patterns(lang):
        m = (n > 8 or len(t) < 60) and rx.fullmatch(t)   # "{0} and {1}" is for lists, not for whole sentences
        if m:
            got = {n: tr(m[i], lang) if deep else m[i] for i, (n, deep) in enumerate(holes, 1)}
            return HOLE.sub(lambda h: got[h[2]], v)
    if t[0].islower() and t[0].upper() + t[1:] in w:
        v = w[t[0].upper() + t[1:]]
        return v[0].lower() + v[1:]
    for cut in (r"(?<=[.!?]) +", r"(?<=[,;]) +"):   # several sentences, then the parts of one
        parts = re.split(cut, t)
        if len(parts) > 1:
            return " ".join(tr(p, lang) for p in parts)
    if t[-1] in ".,;:" and len(t) > 1:
        return tr(t[:-1], lang) + t[-1]
    return None
