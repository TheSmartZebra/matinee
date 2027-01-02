"""No part that Matinee brings along may report to its maker. Asked of a fresh program, as libraries do it while they load."""
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent
ASK = """
import os, sys
before = []
class Watch:
    def find_spec(self, name, path=None, target=None):
        if name in ("onnxruntime", "ctranslate2", "faster_whisper", "huggingface_hub", "tokenizers"):
            before.append((name, os.environ.get("ORT_DISABLE_TELEMETRY"), os.environ.get("HF_HUB_OFFLINE")))
sys.meta_path.insert(0, Watch())
from matinee import media, models
ort = models._ort()
import faster_whisper.vad
assert before[0][0] == "onnxruntime" and all(x[1:] == ("1", "1") for x in before), before
ort.InferenceSession(sys.argv[1], providers=["CPUExecutionProvider"])
print(media.run([sys.executable, "-c", "import os; print(os.environ['ORT_DISABLE_TELEMETRY'])"]).decode().strip())
"""


class Quiet(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("onnxruntime") and importlib.util.find_spec("faster_whisper"), "needs onnxruntime and faster-whisper")
    def test_the_real_library_keeps_quiet(self):
        import faster_whisper
        model = next(Path(faster_whisper.__file__).parent.glob("assets/*.onnx"))
        mine = {k: v for k, v in os.environ.items() if k not in ("ORT_DISABLE_TELEMETRY", "DO_NOT_TRACK", "HF_HUB_OFFLINE", "HF_HUB_DISABLE_TELEMETRY", "CI", "GITHUB_ACTIONS")}
        for was in ({}, {"ORT_DISABLE_TELEMETRY": "0", "HF_HUB_OFFLINE": "0"}):   # whatever was set before
            with self.subTest(was), tempfile.TemporaryDirectory() as home:
                r = subprocess.run([sys.executable, "-c", ASK, str(model)], cwd=ROOT, capture_output=True, text=True,
                                   env={**mine, "HOME": home, "USERPROFILE": home, "LOCALAPPDATA": home, "XDG_CACHE_HOME": home + "/.cache", "MATINEE_HOME": home + "/matinee", **was})
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(r.stdout.strip().splitlines()[-1], "1")
                self.assertEqual([p for p in Path(home).rglob("*") if p.name in (".onnxruntime", "DeveloperTools")], [])

    def test_every_way_in_sets_it(self):
        """Nothing in Matinee may load the library around models._ort(), and no launcher may forget it."""
        for p in (ROOT / "matinee").glob("*.py"):
            self.assertEqual(p.read_text("utf8").count("import onnxruntime"), p.name == "models.py", p.name)
        for name in ("install-linux.sh", "build.py", "launcher.c", "launcher-mac.c"):
            self.assertIn("ORT_DISABLE_TELEMETRY", (ROOT / "pack" / name).read_text("utf8"), name)


if __name__ == "__main__":
    unittest.main()
