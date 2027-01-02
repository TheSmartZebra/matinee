"""Notices when someone keeps deciding the same way, and then asks once whether that should be the rule.

It changes nothing by itself. What it remembers stays in one file on this computer: for each choice the kind and strength of
what was found, and which film it was (a number, not its name). It can be switched off and forgotten.
"""
import json
import threading

from . import media

ENOUGH, FILMS, SHARE = 8, 2, 0.9   # so many choices about the same thing, in so many films, this much of one mind
MOST = 4000                        # choices remembered


class Learn:
    def __init__(self, on=lambda: True):
        self.on, self.lock = on, threading.RLock()

    def _read(self):
        try:
            d = json.loads((media.ROOT / "learn.json").read_text("utf8"))
            return {"seen": dict(d["seen"]), "no": dict(d["no"]), "always": {"scenes": dict(d["always"]["scenes"]), "words": dict(d["always"]["words"])}}
        except (OSError, ValueError, KeyError, TypeError):
            return {"seen": {}, "no": {}, "always": {"scenes": {}, "words": {}}}

    def _write(self, d):
        media.ROOT.mkdir(parents=True, exist_ok=True)
        new = media.ROOT / "learn.json.part"
        new.write_text(json.dumps(d), "utf8")
        new.replace(media.ROOT / "learn.json")

    def note(self, m, picks):
        """Choices the person just made by hand; None takes one back."""
        if not picks or not self.on():
            return
        m.edit()
        here, film = {x["id"]: x for x in m.found or []}, getattr(m, "info", {}).get("of") or m.id   # a try of ten minutes is the same film
        with self.lock:
            d = self._read()
            for id, way in picks.items():
                x, key = here.get(id), f"{film}:{id}"
                d["seen"].pop(key, None)
                if x and way and not x["what"].startswith("custom") and x["by"] != "you":
                    d["seen"][key] = ["word" if x["kind"] == "word" else "scene", x["what"], x.get("strength", 0) if x["kind"] != "word" else 0, way]
            d["seen"] = dict(list(d["seen"].items())[-MOST:])
            try:
                self._write(d)
            except OSError:   # the choice itself is saved; this only learns from it
                pass

    def _sums(self, d):
        """{(kind, what, strength): [kept, removed, films, done in another way]}"""
        out = {}
        for key, (kind, what, strength, way) in d["seen"].items():
            s = out.setdefault((kind, what, strength), [0, 0, set(), 0])
            s[{"keep": 0, "remove": 1}.get(way, 3)] += 1
            s[2].add(key.split(":")[0])
        return out

    def suggest(self, settings):
        """The one thing most worth asking, or None: {what, kind, strength, way, times, of, films, change}"""
        if not self.on():
            return None
        with self.lock:
            d = self._read()
        sums, best = self._sums(d), None
        for (kind, what, strength), (kept, gone, films, other) in sums.items():
            n, way = kept + gone + other, "keep" if kept > gone else "remove"
            if n < ENOUGH or len(films) < FILMS or max(kept, gone) < SHARE * n or n < d["no"].get(f"{what} {strength} {way}", -ENOUGH) + ENOUGH:
                continue
            if kind == "word":
                if what not in settings["words"] or settings["words"][what] == (way == "remove"):
                    continue
                change = {"words": {what: way == "remove"}}
            else:
                if what not in settings["scenes"]:
                    continue
                limit = settings["scenes"][what]
                goes = limit > 0 and strength > 4 - limit
                new = 4 - strength if way == "keep" else 5 - strength
                # A limit counts for everything weaker or stronger too, so nothing known about those may speak against it
                against = any(k == kind and w == what and (s < strength and g > kp if way == "keep" else s > strength and kp > g) for (k, w, s), (kp, g, *_) in sums.items())
                if goes == (way == "remove") or against or (way == "keep" and strength > 3):
                    continue
                change = {"scenes": {what: new}}
            if best is None or n > best["of"]:
                best = {"kind": kind, "what": what, "strength": strength, "way": way, "times": max(kept, gone), "of": n, "films": len(films), "change": change}
        return best

    def answer(self, settings, yes, take=lambda new: None):
        """Settings with the last suggestion taken, for this film and as the start for new ones; or None, and it isn't asked again soon.
        `take` gets them first: where that fails, nothing is noted here either."""
        with self.lock:
            s, d = self.suggest(settings), self._read()
            if not s:
                return None
            d["no"][f"{s['what']} {s['strength']} {s['way']}"] = s["of"]
            new = None
            if yes:
                for k, v in s["change"].items():
                    d["always"][k].update(v)
                new = {**settings, "preset": "custom", **{k: {**settings[k], **v} for k, v in s["change"].items()}}
                take(new)
            self._write(d)
            return new

    def start(self, settings):
        """The settings a new film begins with: what was agreed to before is already in them."""
        a = self._read()["always"] if self.on() else {}
        if not any(a.values()):
            return settings
        return {**settings, "preset": "custom", **{k: {**settings[k], **{w: v for w, v in a[k].items() if w in settings[k]}} for k in ("scenes", "words")}}

    def drop(self, film):
        with self.lock:
            d = self._read()
            keep = {k: v for k, v in d["seen"].items() if not k.startswith(film + ":")}
            if len(keep) < len(d["seen"]):
                self._write({**d, "seen": keep})

    def forget(self):
        with self.lock:
            (media.ROOT / "learn.json").unlink(missing_ok=True)

    def answered(self):
        """Has a question ever been answered? Then someone uses this."""
        d = self._read()
        return bool(d["no"]) or any(d["always"].values())

    def count(self):
        d = self._read()
        return len(d["seen"]) + sum(map(len, d["always"].values()))
