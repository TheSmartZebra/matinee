"""The parent lock: a PIN for everything but watching the edited film.

It stops children, not experts: whoever can open files on this computer can delete lock.json, and that is also how a
forgotten PIN is reset. Only a salted, slow hash of the PIN is kept, and wrong guesses make everyone wait.
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time

from . import media

FREE = 5                                # wrong guesses before the waiting starts
WAITS = (30, 60, 120, 300, 900)         # seconds after the 5th, 6th ... wrong guess; the last one goes on
STAY = 15 * 60                          # seconds without anything being done until it locks itself
COST = {"n": 1 << 16, "r": 8, "p": 1}   # 64 MB and a good tenth of a second for each guess


def _hash(pin, salt, cost):
    return hashlib.scrypt(pin.encode(), salt=salt, maxmem=1 << 28, dklen=32, **cost)


class Shut(RuntimeError):
    """Asked for something that needs the PIN."""


class Lock:
    def __init__(self, now=time.time):
        self.now, self.seen, self.turn = now, None, threading.RLock()

    @property
    def file(self):
        return media.ROOT / "lock.json"

    def _read(self):
        """{} without a lock. A file that can't be read still locks: damaging it must not be a way in."""
        try:
            d = json.loads(self.file.read_text("utf8"))
            return d if isinstance(d, dict) and d.get("hash") else {"hash": "", "broken": True}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            return {"hash": "", "broken": True}

    def _write(self, d):
        media.ROOT.mkdir(parents=True, exist_ok=True)
        new = self.file.with_name("lock.json.part")
        new.unlink(missing_ok=True)
        with os.fdopen(os.open(new, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600), "w", encoding="utf8") as o:
            json.dump(d, o)
        new.replace(self.file)

    @property
    def on(self):
        return bool(self._read())

    @property
    def shut(self):
        with self.turn:
            if self.seen is not None and not 0 <= self.now() - self.seen < STAY:
                self.seen = None
            return self.seen is None and self.on

    def touch(self):
        """Something was done by the person who knows the PIN, so it stays open a while longer."""
        with self.turn:
            if not self.shut:
                self.seen = self.now()

    def wait(self, d=None):
        """Seconds until the next guess is allowed."""
        d = self._read() if d is None else d
        return max(0, min(round(d.get("until", 0) - self.now()), WAITS[-1]))

    def _check(self, pin):
        d = self._read()
        if not d:
            return
        if d.get("broken"):
            raise Shut(f"The file with the PIN is damaged. To start again without a PIN, close Matinee and delete {self.file}")
        if w := self.wait(d):
            raise Shut(f"Too many wrong tries. Wait {w} seconds.")
        # Counted before the check, so that stopping the program in the middle doesn't give a free guess
        wrong = d.get("wrong", 0) + 1
        self._write({**d, "wrong": wrong, "until": self.now() + WAITS[min(wrong - FREE, len(WAITS) - 1)] if wrong >= FREE else 0})
        if not hmac.compare_digest(_hash(str(pin), bytes.fromhex(d["salt"]), d["cost"]), bytes.fromhex(d["hash"])):
            raise Shut("That isn’t the PIN." + (f" Wait {self.wait()} seconds before the next try." if wrong >= FREE else ""))
        self._write({**d, "wrong": 0, "until": 0})

    def open(self, pin):
        with self.turn:
            self._check(pin)
            self.seen = self.now()

    def set(self, pin, old=""):
        pin = str(pin)
        if not re.fullmatch(r"[0-9]{4,12}", pin):
            raise RuntimeError("Choose a PIN of 4 to 12 digits.")
        with self.turn:
            self._check(old)
            salt = secrets.token_bytes(16)
            self._write({"salt": salt.hex(), "cost": COST, "hash": _hash(pin, salt, COST).hex(), "wrong": 0, "until": 0})
            self.seen = self.now()

    def drop(self, pin):
        with self.turn:
            self._check(pin)
            self.file.unlink(missing_ok=True)
            self.seen = None

    def close(self, film=None):
        """Locks now. `film` is the one that can be watched, edited, while it is locked."""
        with self.turn:
            d = self._read()
            if d and not d.get("broken") and film != d.get("film"):
                self._write({**d, "film": film})
            self.seen = None

    @property
    def film(self):
        return self._read().get("film")

    def must_be_open(self):
        if self.shut:
            raise Shut("Matinee is locked. Enter the PIN first.")
