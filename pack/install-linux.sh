#!/bin/sh
# Matinee @VERSION@ for Linux. Everything is inside this file; nothing is downloaded and no root is needed.
#   sh Matinee-linux.run              install or update
#   sh Matinee-linux.run --uninstall  remove the program (films and choices stay)
set -eu
export ORT_DISABLE_TELEMETRY=1 DO_NOT_TRACK=1   # a bundled library would report to its maker when the new copy is tried
usage() {
    echo "Matinee @VERSION@ for Linux"
    echo "  sh Matinee-linux.run              install or update, in $HOME/.local/opt/matinee"
    echo "  sh Matinee-linux.run --uninstall  remove the program; films, choices and settings stay"
    echo "  sh Matinee-linux.run --help       show this and change nothing"
}
case "$#:${1:-}" in   # before anything is touched
    0: | 1:--uninstall) ;;
    1:--help | 1:-h) usage; exit 0 ;;
    *) echo "Matinee's installer doesn't know: $*" >&2; usage >&2; exit 2 ;;
esac
to="${MATINEE_APP:-$HOME/.local/opt/matinee}"
bin="$HOME/.local/bin/matinee"
data="${XDG_DATA_HOME:-$HOME/.local/share}"
entry="$data/applications/matinee.desktop"
icon="$data/icons/hicolor/scalable/apps/matinee.svg"
open() {   # Matinee holds this file while it runs
    lock="${MATINEE_HOME:-$HOME/.local/share/matinee}/running.lock"
    [ -f "$lock" ] && command -v flock >/dev/null && ! flock -n "$lock" true
}
if open; then echo "Matinee is open. Close it first, then try again."; exit 1; fi
if [ "${1:-}" = "--uninstall" ]; then
    [ -f "$to/matinee.sh" ] || { echo "Matinee isn't installed in $to."; exit 0; }
    rm -rf "$to"
    if [ "$(readlink "$bin" 2>/dev/null || true)" = "$to/matinee.sh" ]; then rm -f "$bin"; fi
    rm -f "$entry" "$icon" "$data/applications/"*-matinee.localhost__-Default.desktop
    echo "Matinee is removed. Its working files are still in $HOME/.local/share/matinee; delete that folder too if you don't want them."
    exit 0
fi
[ "$(uname -m)" = "x86_64" ] || { echo "This version needs a 64-bit Intel or AMD computer."; exit 1; }
for t in tar gzip awk head tail; do command -v "$t" >/dev/null || { echo "Matinee's installer needs '$t'. Install it and try again."; exit 1; }; done
if [ -e "$to" ] && [ ! -f "$to/matinee.sh" ]; then echo "$to exists and isn't Matinee. Move it away first."; exit 1; fi
mkdir -p "$(dirname "$to")" "$(dirname "$bin")" "$(dirname "$entry")" "$(dirname "$icon")" 2>/dev/null || { echo "Can't write in your home folder ($HOME)."; exit 1; }
free=$(df -Pk "$(dirname "$to")" | awk 'NR==2 {print $4}')
[ "$free" -gt 2300000 ] || { echo "Matinee needs about 2.3 GB of free space."; exit 1; }
echo "Installing Matinee into $to ..."
new="$to.new"
rm -rf "$new"
mkdir "$new"
start=$(awk '/^__FILES__$/ {print NR + 1; exit}' "$0")
tail -n +"$start" "$0" 2>/dev/null | head -c @PYTHON@ | tar -xzf - -C "$new" || { rm -rf "$new"; echo "This file is damaged. Download it again."; exit 1; }
# Try the new copy before the old one goes
cannot() {
    rm -rf "$new"
    echo "Matinee can't run on this computer. It needs glibc 2.28 or newer (most Linux systems since 2018) and a home folder that programs may run from."
    exit 1
}
py="$new/python/bin/python3.12"
"$py" -c "import lzma" >/dev/null 2>&1 || cannot
"$py" -I -X utf8 "$new/python/unpack.py" "$0" "$new" || { rm -rf "$new"; exit 1; }
PYTHONPATH="$new/lib" "$py" -c "import numpy, tokenizers, ctranslate2, onnxruntime, faster_whisper" >/dev/null 2>&1 || cannot
"$new/ffmpeg/ffmpeg" -version >/dev/null 2>&1 || cannot
rm -rf "$to"
mv "$new" "$to"
if [ -e "$bin" ] && [ "$(readlink "$bin" || true)" != "$to/matinee.sh" ]; then
    echo "Left your own $bin alone."
else
    ln -sf "$to/matinee.sh" "$bin"
fi
cp "$to/matinee/web/icon.svg" "$icon"
exec=$(printf %s "$to/matinee.sh" | sed 's/[\\"`$]/\\\\&/g; s/%/%%/g')
cat > "$entry" <<EOF
[Desktop Entry]
Type=Application
Name=Matinee
Comment=Make a family version of a film you own
Exec="$exec" %f
Icon=matinee
StartupWMClass=Matinee
Categories=AudioVideo;Video;AudioVideoEditing;
Keywords=film;movie;family;filter;clean;
EOF
case ":$PATH:" in
    *":$(dirname "$bin"):"*) echo "Done. Open Matinee from your app menu, or type: matinee" ;;
    *) echo "Done. Open Matinee from your app menu, or run: $to/matinee.sh" ;;
esac
exit 0
__FILES__
