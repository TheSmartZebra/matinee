import sys
from pathlib import Path

if sys.platform == "darwin" and not Path(sys.executable).name.startswith("python"):
    # Inside the Mac app the running program is Matinee itself. Libraries that start a Python helper need the real one, not a second Matinee.
    real = Path(sys.prefix) / "bin/python3.12"
    if real.exists():
        sys.executable = str(real)

USAGE = """Matinee {}
  matinee [FILM]          open the window, with this film if one is named
  matinee cli FILM ...    work without a window; "matinee cli --help" lists its options
  matinee --version"""


def asked(args):
    """What a command line wants before anything is opened: (text, exit code), or None to go on."""
    from matinee import VERSION
    if "--version" in args:
        return f"Matinee {VERSION}", 0
    if "--help" in args or "-h" in args:
        return USAGE.format(VERSION), 0
    odd = [a for a in args if a.startswith("--") and a != "--no-window" and not a.startswith("--window=")]
    return (f"Matinee doesn't know {odd[0]}.\n{USAGE.format(VERSION)}", 2) if odd else None


if __name__ == "__main__":
    if sys.argv[1:2] != ["cli"] and (say := asked(sys.argv[1:])):
        out = sys.stderr if say[1] else sys.stdout
        if out:   # a Windows program without a console has none
            print(say[0], file=out)
        sys.exit(say[1])
    from matinee import app, cli
    sys.exit(cli.main(sys.argv[2:]) if sys.argv[1:2] == ["cli"] else app.main())
