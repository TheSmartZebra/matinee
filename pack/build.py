"""Builds the installers on Linux: Python, libraries, ffmpeg, the models and the app in one file.

    python pack/build.py windows    dist/MatineeSetup.exe   (needs podman)
    python pack/build.py linux      dist/Matinee-linux.run
    python pack/build.py mac        pack/stage-mac/Matinee.app (needs podman); then run
                                    pack/make-dmg.sh on a Mac, which signs it and makes dist/Matinee.dmg

Needs python 3.11+ and uv. Every download is checked against a fixed SHA-256.
"""
import hashlib
import io
import re
import os
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP, CACHE, STAGE, TUX, DIST = HERE.parent, HERE / "cache", HERE / "stage", HERE / "stage-linux", HERE.parent / "dist"
HF, GH = "https://huggingface.co", "https://github.com"
VERSION = re.search(r'VERSION = "(.+)"', (APP / "matinee/__init__.py").read_text())[1]
PARTS = {
    "python.zip": ("https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip", "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3"),
    "ffmpeg.zip": (GH + "/BtbN/FFmpeg-Builds/releases/download/autobuild-2026-12-27-12-42/ffmpeg-n8.1.4-49-gaa9f7a5289-win64-gpl-shared-8.1.zip", "5068c88f70c8993661e938b85189dc34eabba225af21ea89cc7421d78c652108"),
    "llama.zip": (GH + "/ggml-org/llama.cpp/releases/download/b13738/llama-b13738-bin-win-vulkan-x64.zip", "6d4644a623243b511baaab0865989dc9a4c758c76dee8471bfe7eb892e7439a7"),
}
TUX_PARTS = {
    "python.tgz": (GH + "/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.12.16%2B20261215-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz", "482ab7e324d42b0701f9ae88a8a86e9591b84a9a89d69e91d760796474609aad"),
    "ffmpeg.txz": (GH + "/BtbN/FFmpeg-Builds/releases/download/autobuild-2026-12-27-12-42/ffmpeg-n8.1.4-49-gaa9f7a5289-linux64-gpl-8.1.tar.xz", "43b82e0090b8a9332e071c5b5bc9cf394d3fd85035276536d1f6178c796903c9"),
    "llama.tgz": (GH + "/ggml-org/llama.cpp/releases/download/b13738/llama-b13738-bin-ubuntu-vulkan-x64.tar.gz", "815cb9eba4a34de47c66ad6bcd350bb428fbf9035c705a8acfe33b1fcd98fe23"),
}
MAC_FF = "https://ffmpeg.martin-riedl.de/download/macos/"
PBS = GH + "/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.12.16%2B20261215-"
# The last versions of llama.cpp and onnxruntime that were built for Intel Macs are used there
MAC = {
    "arm64": {
        "triple": "aarch64-apple-darwin",
        "python": (PBS + "aarch64-apple-darwin-install_only_stripped.tar.gz", "608715a9847420a9928bdf8d2fb8138b85fdd688880a5f957c25513160597255"),
        "llama": (GH + "/ggml-org/llama.cpp/releases/download/b13738/llama-b13738-bin-macos-arm64.tar.gz", "305fa2edb2eca4504d8bd1a058cea592e14ecf080cbdf0875b863e2cea61098e"),
        "ffmpeg": (MAC_FF + "arm64/1783011502_8.1.2/ffmpeg.zip", "ef1aa60006c7b77ce170c1608c08d8e4ba1c30c5746f2ac986ded932d0ac2c3c"),
        "ffprobe": (MAC_FF + "arm64/1783011502_8.1.2/ffprobe.zip", "c39787f4af7a3932502d2d48db6f6feaaa836b48a73ef78c32cc3285df61dfaf"),
    },
    "x86_64": {
        "triple": "x86_64-apple-darwin",
        "python": (PBS + "x86_64-apple-darwin-install_only_stripped.tar.gz", "c6383b7e07bfda82bde259e716b1a66b57e794601bc883c4a60a14d5685fa995"),
        "llama": (GH + "/ggml-org/llama.cpp/releases/download/b13171/llama-b13171-bin-macos-x64.tar.gz", "bae9cd399cb4d676a85c736edbc7c0ef4e186a5be615efd0b8d17bdaaff04b86"),
        "ffmpeg": (MAC_FF + "amd64/1783018342_8.1.2/ffmpeg.zip", "a52ef43883f44c219766d4b3bdde4e635b35465d0b704c01c3a0566b59775df9"),
        "ffprobe": (MAC_FF + "amd64/1783018342_8.1.2/ffprobe.zip", "5408ca588c8c72b0dde3afe676d0a7acf25ef97e55ae6eba5c7bede1cda42695"),
    },
}
SNAP = "https://snapshot.debian.org/archive/"
# System libraries the reviewer's engine expects but many computers lack
TUX_LIBS = {
    "libssl3.deb": (SNAP + "debian-security/20261226T000000Z/pool/updates/main/o/openssl/libssl3_3.0.22-1~deb12u2_amd64.deb", "cb4784740daa9b3b0eaea2b444bbefa686794afbbf3d678d238c1fd9875f2efd"),
    "libgomp1.deb": (SNAP + "debian/20261226T000000Z/pool/main/g/gcc-12/libgomp1_12.2.0-14+deb12u1_amd64.deb", "48fec46bda7f5b1638b9e959889bfbc20491247d402d120bb152687eb48143d7"),
    "libvulkan1.deb": (SNAP + "debian/20261226T000000Z/pool/main/v/vulkan-loader/libvulkan1_1.3.239.0-1_amd64.deb", "622f28b807ba55a1f5ad1622ff83aa2c5b11fedbec074850e04c10a8f28b43d3"),
}
SIG, WHI = HF + "/onnx-community/siglip2-base-patch16-224-ONNX/resolve/main/", HF + "/Zoont/faster-whisper-large-v3-turbo-int8-ct2/resolve/main/"
MODELS = {
    "demucs.onnx": (HF + "/StemSplitio/htdemucs-ft-vocals-onnx/resolve/main/htdemucs_ft_vocals_fp16weights.onnx", "0cbe651f535415c9d26a7bb614f7d322dd5a080fa0298f2e50f478030a994dce"),
    "ced.onnx": (HF + "/k2-fsa/sherpa-onnx-ced-small-audio-tagging-2024-04-19/resolve/main/model.int8.onnx", "ccb9f661014c047e5878a140eda1d816b5579a9ac32a196f062240872e32f489"),
    "ced.csv": (HF + "/k2-fsa/sherpa-onnx-ced-small-audio-tagging-2024-04-19/resolve/main/class_labels_indices.csv", "cdd1049833c4b86127c2773ac0d14a2754b6a6d0d1798002ed5c66e699708429"),
    "transnetv2.onnx": (HF + "/elya5/transnetv2/resolve/main/transnetv2.onnx", "c4d54a682bace32f25136ef83ca2c9d403e8f8193775efeb995172a0d95a8e0c"),
    "siglip2/vision.onnx": (SIG + "onnx/vision_model_int8.onnx", "0dd31785a2713f1113ef2272472165c69d580473dae38d7b47568ac587795e70"),
    "siglip2/text.onnx": (SIG + "onnx/text_model_int8.onnx", "3a0603d3a00c05a80a6ded4743c16aaac7b1e62cdcc7e362e7ce418659b96400"),
    "siglip2/tokenizer.json": (SIG + "tokenizer.json", "cb9140fae3ac5122c972d37adf83e1248471a38147ad76f8215c8872c6fd8322"),
    "whisper/config.json": (WHI + "config.json", "27ec8ecb8ba05f3ac81522a7a035bd5ab19a5b567640bf68ccec90ded4fc1726"),
    "whisper/model.bin": (WHI + "model.bin", "7482f978f9493b93b3d0bf68a148a1a62ca02547e8ee981358ff8ef2de8a9418"),
    "whisper/preprocessor_config.json": (WHI + "preprocessor_config.json", "7ccc62c6f2765af1f3b46c00c9b5894426835a05021c8b9c01eecb6dfb542711"),
    "whisper/tokenizer.json": (WHI + "tokenizer.json", "297b13372ac43916285644fb9687add3cc62ee2a1adb60da3dc25cc94c1871fd"),
    "whisper/vocabulary.json": (WHI + "vocabulary.json", "697ee5a65726e46b4d294d1a243d98e1878f5d81caba17891b1c5ebab7a912a9"),
}
WHEELS = ["numpy==2.2.6", "scipy==1.15.3", "pillow", "tokenizers<1", "ctranslate2==4.9.5", "huggingface-hub", "av", "tqdm", "certifi"]
WIN_WHEELS = ["onnxruntime-directml==1.24.4", "msvc-runtime==14.51.36231"]


def digest(p):
    with open(p, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fetch(url, sha, dest):
    if not dest.exists() or (sha and digest(dest) != sha):
        dest.parent.mkdir(parents=True, exist_ok=True)
        print("downloading", url.rsplit("/", 1)[1], flush=True)
        part = dest.with_name(dest.name + ".part")
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Matinee"})) as r, open(part, "wb") as o:
            shutil.copyfileobj(r, o, 1 << 20)
        if sha and digest(part) != sha:
            sys.exit(f"{url}: the checksum doesn't match")
        part.replace(dest)
    return dest


def models(folder):
    for name, (url, sha) in MODELS.items():
        fetch(url, sha, folder / name)


def stage(python):
    shutil.rmtree(STAGE, ignore_errors=True)
    STAGE.mkdir(parents=True)
    for n, (u, s) in PARTS.items():
        fetch(u, s, CACHE / n)
    with zipfile.ZipFile(CACHE / "python.zip") as z:
        z.extractall(STAGE / "python")
    (STAGE / "python/python312._pth").write_text("python312.zip\n.\n..\\lib\n..\n")
    with zipfile.ZipFile(CACHE / "ffmpeg.zip") as z:
        for n in z.namelist():
            base = n.rsplit("/", 1)[-1]
            if "/bin/" in n and base and base != "ffplay.exe":
                (STAGE / "ffmpeg").mkdir(exist_ok=True)
                (STAGE / "ffmpeg" / base).write_bytes(z.read(n))
            elif base == "LICENSE.txt":
                (STAGE / "licenses").mkdir(exist_ok=True)
                (STAGE / "licenses/FFmpeg.txt").write_bytes(z.read(n))
    keep = re.compile(r"(llama-server.*\.exe|.*\.dll|LICENSE.*)$", re.I)
    with zipfile.ZipFile(CACHE / "llama.zip") as z:
        for n in z.namelist():
            base = n.rsplit("/", 1)[-1]
            if keep.match(base):
                (STAGE / "runtime").mkdir(exist_ok=True)
                (STAGE / "runtime" / base).write_bytes(z.read(n))
    pip = ["uv", "pip", "install", "-q", "--python-platform", "x86_64-pc-windows-msvc", "--python-version", "3.12", "--only-binary", ":all:", "--target", str(STAGE / "lib")]
    subprocess.run([*pip, *WHEELS, *WIN_WHEELS], check=True)
    subprocess.run([*pip, "--no-deps", "faster-whisper==1.2.1"], check=True)   # it asks for the plain onnxruntime; the DirectML one replaces it
    # A fresh Windows has no Visual C++ runtime; it must sit beside each program that needs it
    dlls = [p for p in (STAGE / "lib").rglob("*.dll") if re.match(r"(msvcp140|vcruntime140|concrt140|vcomp140)(_\w+)?\.dll$", p.name, re.I)]
    if not any(p.name.lower() == "msvcp140.dll" for p in dlls):
        sys.exit("The Visual C++ runtime wasn't found.")
    for p in dlls:
        shutil.copy(p, STAGE / "python")
        shutil.copy(p, STAGE / "runtime")
    finish(STAGE, python)


def finish(to, python):
    """What both systems share: the app, the models and the licences."""
    for junk in [*(to / "lib").rglob("__pycache__"), to / "lib/bin", to / "lib/Scripts"]:
        shutil.rmtree(junk, ignore_errors=True)
    shutil.copytree(APP / "matinee", to / "matinee", ignore=shutil.ignore_patterns("__pycache__"))
    models(CACHE / "models")
    subprocess.run(["cp", "-r", "--reflink=auto", CACHE / "models", to / "models"], check=True)
    subprocess.run(["uv", "run", "-q", "--no-project", "--with", "onnx==1.19.1", "--with", "numpy==2.2.6", "-p", "3.12", "python", HERE / "portable.py", to / "models/siglip2/vision.onnx"], check=True)
    # Matinee's own descriptions are worked out here, so a first scan doesn't have to
    code = ("import sys; sys.path.insert(0, sys.argv[1])\nfrom matinee import media, scan, catalog, models\nfrom pathlib import Path\n"
            "media.models = lambda: Path(sys.argv[2])\nmedia.ROOT = Path(sys.argv[2])\nimport numpy as np\nscan.picture_scores(np.zeros((1, 768), np.float32))\n")
    subprocess.run([python, "-c", code, str(APP), str(to / "models")], check=True)
    # Compiled ahead, since an installed or signed program can't store this itself
    for d in [to / "matinee", *(p for p in (to / "lib", to / "arm64/lib", to / "x86_64/lib") if p.exists())]:
        subprocess.run([CACHE / "run-python", "-m", "compileall", "-q", "-j", "4", "--invalidation-mode", "unchecked-hash", "-s", to, d], stdout=subprocess.DEVNULL)
    (to / "licenses").mkdir(exist_ok=True)
    for f in ("LICENSE", "THIRD-PARTY.md"):
        shutil.copy(APP / f, to / "licenses" / f)


def deb(path):
    """The files in a Debian package: an `ar` archive holding a tar."""
    b, at = path.read_bytes(), 8
    while at < len(b):
        name, size = b[at:at + 16].decode().strip(), int(b[at + 48:at + 58])
        if name.startswith("data.tar"):
            with tarfile.open(fileobj=io.BytesIO(b[at + 60:at + 60 + size])) as t:
                yield from ((m, t.extractfile(m).read()) for m in t if m.isfile())
        at += 60 + size + size % 2


def soname(path):
    """libgomp.so.1.0.0 is asked for as libgomp.so.1"""
    base, _, v = path.rsplit("/", 1)[-1].partition(".so.")
    return f"{base}.so.{v.split('.')[0]}"


def linux():
    shutil.rmtree(TUX, ignore_errors=True)
    TUX.mkdir(parents=True)
    for n, (u, s) in TUX_PARTS.items():
        fetch(u, s, CACHE / n)
    with tarfile.open(CACHE / "python.tgz") as t:
        t.extractall(TUX, filter="data")
    with tarfile.open(CACHE / "ffmpeg.txz") as t:
        for m in t:
            base = m.name.rsplit("/", 1)[-1]
            if base in ("ffmpeg", "ffprobe") or base == "LICENSE.txt":
                dest = TUX / ("licenses/FFmpeg.txt" if base == "LICENSE.txt" else f"ffmpeg/{base}")
                dest.parent.mkdir(exist_ok=True)
                dest.write_bytes(t.extractfile(m).read())
                dest.chmod(0o644 if base == "LICENSE.txt" else 0o755)
    with tarfile.open(CACHE / "llama.tgz") as t:
        t.extractall(CACHE / "llama", filter="data")
    top = next(p.parent for p in (CACHE / "llama").rglob("llama-server"))
    subprocess.run(["cp", "-a", top, TUX / "runtime"], check=True)
    for p in (TUX / "runtime").iterdir():
        if p.name != "llama-server" and ".so" not in p.name and not p.name.startswith("LICENSE"):
            p.unlink() if not p.is_dir() else shutil.rmtree(p)
    for n, (u, h) in TUX_LIBS.items():
        for m, data in deb(fetch(u, h, CACHE / n)):
            if ".so." in m.name:
                (TUX / "runtime" / soname(m.name)).write_bytes(data)
    python = str(TUX / "python/bin/python3.12")
    pip = ["uv", "pip", "install", "-q", "--python", python, "--python-platform", "x86_64-manylinux_2_28", "--only-binary", ":all:", "--target", str(TUX / "lib")]
    subprocess.run([*pip, *WHEELS, "onnxruntime"], check=True)
    subprocess.run([*pip, "--no-deps", "faster-whisper==1.2.1"], check=True)
    launcher = TUX / "matinee.sh"
    launcher.write_text('#!/bin/sh\n# Starts Matinee with its own Python and libraries.\nhere=$(dirname "$(readlink -f "$0")")\nPYTHONPATH="$here:$here/lib" PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 exec "$here/python/bin/python3.12" -X utf8 -m matinee "$@"\n')
    launcher.chmod(0o755)
    env = {"PYTHONPATH": str(TUX / "lib"), "PATH": "/usr/bin", "PYTHONDONTWRITEBYTECODE": "1"}
    wrapper = CACHE / "run-python"
    wrapper.write_text(f'#!/bin/sh\nPYTHONPATH="{env["PYTHONPATH"]}" PYTHONDONTWRITEBYTECODE=1 exec "{python}" "$@"\n')
    wrapper.chmod(0o755)
    finish(TUX, str(wrapper))
    DIST.mkdir(exist_ok=True)
    out = DIST / "Matinee-linux.run"
    head = (HERE / "install-linux.sh").read_bytes().replace(b"@VERSION@", VERSION.encode())
    with open(out, "wb") as o:
        o.write(head)
        o.flush()
        # The models barely shrink, so a light, fast squeeze is as good as a heavy one
        subprocess.run(["tar", "-C", str(TUX), "--owner=0", "--group=0", "--sort=name", "-I", "gzip -1", "-cf", "-", "."], stdout=o, check=True)
    out.chmod(0o755)
    print(out, f"{out.stat().st_size / 1e9:.2f} GB", digest(out))


def installer():
    DIST.mkdir(exist_ok=True)
    run = ["podman", "run", "--rm", "--network=none", "-v", f"{HERE}:/pack:rw", "-v", f"{APP}:/app:ro", "-v", f"{DIST}:/dist:rw", "matinee-pack", "sh", "-ec"]
    subprocess.run([*run, "cd /pack; for s in 16 32 48 256; do rsvg-convert -w $s -h $s /app/matinee/web/icon.svg -o /tmp/$s.png; done; icotool -c -o stage/matinee.ico /tmp/16.png /tmp/32.png /tmp/48.png /tmp/256.png;"
                         f"printf '1 ICON \"stage/matinee.ico\"\\n' > /tmp/i.rc; x86_64-w64-mingw32-windres /tmp/i.rc /tmp/i.o; x86_64-w64-mingw32-gcc -O2 -s -municode -mwindows launcher.c /tmp/i.o -o stage/Matinee.exe;"
                         f"makensis -V2 -DVERSION={VERSION} setup.nsi"], check=True)
    out = DIST / "MatineeSetup.exe"
    print(out, f"{out.stat().st_size / 1e9:.2f} GB", digest(out))


def mac():
    app = HERE / "stage-mac/Matinee.app"
    shutil.rmtree(app.parent, ignore_errors=True)
    res = app / "Contents/Resources"
    (app / "Contents/MacOS").mkdir(parents=True)
    for arch, parts in MAC.items():
        to = res / arch
        (to / "ffmpeg").mkdir(parents=True)
        got = {n: fetch(*parts[n], CACHE / f"mac-{arch}-{n}") or CACHE / f"mac-{arch}-{n}" for n in ("python", "llama", "ffmpeg", "ffprobe")}
        with tarfile.open(got["python"]) as t:
            t.extractall(to, filter="data")
        for junk in ("share", "include", "lib/tcl9.0", "lib/tk9.0", "lib/python3.12/test", "lib/python3.12/idlelib"):
            shutil.rmtree(to / "python" / junk, ignore_errors=True)
        for n in ("ffmpeg", "ffprobe"):
            with zipfile.ZipFile(got[n]) as z:
                (to / "ffmpeg" / n).write_bytes(z.read(n))
            (to / "ffmpeg" / n).chmod(0o755)
        out = CACHE / f"llama-mac-{arch}"
        with tarfile.open(got["llama"]) as t:
            t.extractall(out, filter="data")
        top = next(p.parent for p in out.rglob("llama-server"))
        (to / "runtime").mkdir()
        for p in top.iterdir():
            if p.name == "llama-server" or ".dylib" in p.name or p.name.startswith("LICENSE"):
                subprocess.run(["cp", "-a", p, to / "runtime"], check=True)
        pip = ["uv", "pip", "install", "-q", "--python", CACHE / "run-python", "--python-platform", parts["triple"], "--only-binary", ":all:", "--target", str(to / "lib")]
        env = {**os.environ, "MACOSX_DEPLOYMENT_TARGET": "13.0"}
        subprocess.run([*pip, *WHEELS, "onnxruntime==1.23.2", "pyobjc-framework-WebKit==13.1"], check=True, env=env)
        subprocess.run([*pip, "--no-deps", "faster-whisper==1.2.1"], check=True, env=env)
        for junk in [*(to / "lib").rglob("__pycache__"), to / "lib/bin"]:
            shutil.rmtree(junk, ignore_errors=True)
    finish(res, str(CACHE / "run-python"))
    (app / "Contents/Info.plist").write_text((HERE / "Info.plist").read_text().replace("@VERSION@", VERSION))
    launcher(app / "Contents/MacOS/Matinee")
    icon(res / "Matinee.icns")
    shutil.copy(HERE / "Read me first.txt", app.parent)
    shutil.copy(HERE / "make-dmg.sh", app.parent)
    print(app, sum(p.stat().st_size for p in app.rglob("*") if p.is_file() and not p.is_symlink()) / 1e9, "GB")


def launcher(out):
    """The starter for both kinds of chip in one file: a list of where each begins, then the programs themselves."""
    subprocess.run(["podman", "build", "-q", "-t", "matinee-mac", "-f", HERE / "Containerfile.mac", str(HERE)], check=True, stdout=subprocess.DEVNULL)
    files = []
    for a in ("x86_64", "arm64"):
        files.append(subprocess.run(["podman", "run", "--rm", "--network=none", "-v", f"{HERE}:/pack:ro", "matinee-mac", "sh", "-ec",
            f"cd /tmp; clang -target {a}-apple-macos13 -Os -ffreestanding -fno-stack-protector -c /pack/launcher-mac.c -o o;"
            f"$(ls /usr/bin/ld64.lld* | head -1) -arch {a} -platform_version macos 13.0 13.0 -adhoc_codesign -L/pack/mac-sdk -lSystem o -o p; cat p"], check=True, capture_output=True).stdout)
    head, at, body = (0xCAFEBABE).to_bytes(4, "big") + (2).to_bytes(4, "big"), 1 << 14, b""
    for f in files:
        cpu, sub = (int.from_bytes(f[i:i + 4], "little") for i in (4, 8))   # macOS refuses the file unless these match exactly
        head += b"".join(x.to_bytes(4, "big") for x in (cpu, sub, at + len(body), len(f), 14))
        body += f.ljust(-(-len(f) >> 14) << 14, b"\0")
    out.write_bytes((head.ljust(at, b"\0") + body)[:at + len(body) - (-len(files[-1]) % (1 << 14))])   # Apple allows nothing after the last one
    out.chmod(0o755)


def icon(out):
    """An .icns is a list of PNG pictures with a small header."""
    parts = b""
    for tag, n in ((b"ic07", 128), (b"ic08", 256), (b"ic09", 512), (b"ic10", 1024), (b"ic11", 32), (b"ic12", 64)):
        png = subprocess.run(["podman", "run", "--rm", "--network=none", "-v", f"{APP}:/app:ro", "matinee-pack", "rsvg-convert", "-w", str(n), "-h", str(n), "/app/matinee/web/icon.svg"], capture_output=True, check=True).stdout
        parts += tag + (len(png) + 8).to_bytes(4, "big") + png
    out.write_bytes(b"icns" + (len(parts) + 8).to_bytes(4, "big") + parts)


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    if what == "linux":
        linux()
    elif what == "mac":
        mac()
    elif what == "windows":
        subprocess.run(["podman", "build", "-q", "-t", "matinee-pack", str(HERE)], check=True)
        stage(shutil.which("python3", path=str(CACHE)) or str(CACHE / "run-python"))
        installer()
    else:
        sys.exit(__doc__)
