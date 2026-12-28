import sys
from pathlib import Path

if sys.platform == "darwin" and not Path(sys.executable).name.startswith("python"):
    # Inside the Mac app the running program is Matinee itself. Libraries that start a Python helper need the real one, not a second Matinee.
    real = Path(sys.prefix) / "bin/python3.12"
    if real.exists():
        sys.executable = str(real)

from matinee import app, cli  # noqa: E402

if __name__ == "__main__":
    sys.exit(cli.main(sys.argv[2:]) if sys.argv[1:2] == ["cli"] else app.main())
