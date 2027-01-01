"""Nothing that should be gone is ever seen or heard in "Watch edited", whatever the person does and however slow the players are.
The full round: MATINEE_SESSIONS=1000 python -m unittest tests.test_player"""
import os
import shutil
import subprocess
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

MANY = int(os.environ.get("MATINEE_SESSIONS", 40))


@unittest.skipUnless(shutil.which("node"), "needs node")
class Player(unittest.TestCase):
    maxDiff = None

    def test_known_traps_and_random_sessions(self):
        def run(x):
            return subprocess.run(["node", Path(__file__).with_name("player_sessions.js"), *map(str, x)], capture_output=True, text=True)
        modes = "chrome", "gain", "mac", "gtk"
        parts = [(mode, "cases") for mode in modes] + [(mode, at, min(20, MANY + 1 - at)) for mode in modes for at in range(1, MANY + 1, 20)]
        with ThreadPoolExecutor(min(len(parts), os.cpu_count() or 2)) as pool:
            self.assertEqual([r.stdout + r.stderr[-900:] for r in pool.map(run, parts) if r.returncode], [])


if __name__ == "__main__":
    unittest.main()
