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

import pack

os.environ["ORT_DISABLE_TELEMETRY"] = "1"   # for the tools this starts as well
HERE = Path(__file__).resolve().parent
APP, CACHE, STAGE, TUX, DIST = HERE.parent, HERE / "cache", HERE / "stage", HERE / "stage-linux", HERE.parent / "dist"
HF, GH = "https://huggingface.co", "https://github.com"
VERSION = re.search(r'VERSION = "(.+)"', (APP / "matinee/__init__.py").read_text())[1]
# BtbN keeps its month-end builds for two years, the others for two weeks
PARTS = {
    "python.zip": ("https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip", "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3"),
    "ffmpeg.zip": (GH + "/BtbN/FFmpeg-Builds/releases/download/autobuild-2026-11-30-12-45/ffmpeg-n8.1.3-1018-g945159fc5b-win64-gpl-shared-8.1.zip", "c857d67074b27ebbe31f22aaffea840dbf471d199c141b7fa89f1f18c28c4022"),
    "webview2.zip": ("https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/1.0.4443.33/microsoft.web.webview2.1.0.4443.33.nupkg", "a570cb0767db31c525040c4f889aa32cedbd71ff92d5fc2e0e98b85f9530d44b"),
    "llama.zip": (GH + "/ggml-org/llama.cpp/releases/download/b13738/llama-b13738-bin-win-vulkan-x64.zip", "6d4644a623243b511baaab0865989dc9a4c758c76dee8471bfe7eb892e7439a7"),
}
TUX_PARTS = {
    "python.tgz": (GH + "/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.12.16%2B20261215-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz", "482ab7e324d42b0701f9ae88a8a86e9591b84a9a89d69e91d760796474609aad"),
    "ffmpeg.txz": (GH + "/BtbN/FFmpeg-Builds/releases/download/autobuild-2026-11-30-12-45/ffmpeg-n8.1.3-1018-g945159fc5b-linux64-gpl-shared-8.1.tar.xz", "e74164b65c9ea1487ace76af2c1ff7b3b1476bd4d62bd584b0fd986e0a8f3222"),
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
    "ced.onnx": (HF + "/k2-fsa/sherpa-onnx-ced-small-audio-tagging-2024-04-19/resolve/main/model.int8.onnx", "ccb9f661014c047e5878a140eda1d816b5579a9ac32a196f062240872e32f489"),
    "ced.csv": (HF + "/k2-fsa/sherpa-onnx-ced-small-audio-tagging-2024-04-19/resolve/main/class_labels_indices.csv", "cdd1049833c4b86127c2773ac0d14a2754b6a6d0d1798002ed5c66e699708429"),
    "transnetv2.onnx": (HF + "/elya5/transnetv2/resolve/main/transnetv2.onnx", "c4d54a682bace32f25136ef83ca2c9d403e8f8193775efeb995172a0d95a8e0c"),
    "siglip2/vision.onnx": (SIG + "onnx/vision_model.onnx", "c0573e3f4140c3a7c4e9cc5912bd6b26a033b46a6a8e8af26cbea262b163bcad"),
    "siglip2/text.onnx": (SIG + "onnx/text_model_int8.onnx", "3a0603d3a00c05a80a6ded4743c16aaac7b1e62cdcc7e362e7ce418659b96400"),
    "siglip2/tokenizer.json": (SIG + "tokenizer.json", "cb9140fae3ac5122c972d37adf83e1248471a38147ad76f8215c8872c6fd8322"),
    "whisper/config.json": (WHI + "config.json", "27ec8ecb8ba05f3ac81522a7a035bd5ab19a5b567640bf68ccec90ded4fc1726"),
    "whisper/model.bin": (WHI + "model.bin", "7482f978f9493b93b3d0bf68a148a1a62ca02547e8ee981358ff8ef2de8a9418"),
    "whisper/preprocessor_config.json": (WHI + "preprocessor_config.json", "7ccc62c6f2765af1f3b46c00c9b5894426835a05021c8b9c01eecb6dfb542711"),
    "whisper/tokenizer.json": (WHI + "tokenizer.json", "297b13372ac43916285644fb9687add3cc62ee2a1adb60da3dc25cc94c1871fd"),
    "whisper/vocabulary.json": (WHI + "vocabulary.json", "697ee5a65726e46b4d294d1a243d98e1878f5d81caba17891b1c5ebab7a912a9"),
}
SEES = "604b6f9539f61f3f8419759b5ea8284268ec725524f7f0b43272594cb46e18a4"   # the picture model as it was tested
CUTS = "7a8442b09a44e9a5cf51321a2722ccd6c749f5ae71c6cc473a1ca66f1f5323dc"   # the same for the model that finds camera cuts
# The voice lifter is made here from the authors' own file, and must come out exactly as it was tested
SPEAKER = ("https://zenodo.org/api/records/12701995/files/checkpoint-multi.ckpt/content", "abcfccf65446752a057f4a302c941479a54b7560ebf8d7bca039d2ea98e64cfc")
SPEAKS = "13b9567ae3072ac418d0c44f5133054750105dea7b3242be09f6f442b4ea9c33"
NOT_OURS = ("0cbe651f535415c9d26a7bb614f7d322dd5a080fa0298f2e50f478030a994dce", "5ee2990576760e32ca5c100e790e0086550dd79e395c881dcbe50404e6a6f43b")
# Named one by one and put in without what they ask for: the rest of it (a second ffmpeg, downloaders, algebra) is never used
WHEELS = ["numpy==2.2.6", "pillow==13.0.0", "tokenizers==0.23.3", "ctranslate2==4.9.5", "faster-whisper==1.2.1", "tqdm==4.70.2", "certifi==2026.11.20"]
WIN_WHEELS = ["onnxruntime-directml==1.24.4", "msvc-runtime==14.51.36231"]
TUX_WHEELS = ["onnxruntime==1.32.0"]
MAC_WHEELS = ["onnxruntime==1.23.2", "pyobjc-core==13.1", "pyobjc-framework-Cocoa==13.1", "pyobjc-framework-WebKit==13.1"]
# faster-whisper names these when it starts and calls them only to open a sound file or fetch a model, which Matinee never asks of it
STAND_INS = ("av", "huggingface_hub")
ENGINE_EXTRAS = re.compile(r"(lib)?llama-(batched-bench|bench|cli|completion|fit-params|perplexity|quantize)-impl\.")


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
            if keep.match(base) and not ENGINE_EXTRAS.match(base) and base != "ggml-rpc.dll":
                (STAGE / "runtime").mkdir(exist_ok=True)
                (STAGE / "runtime" / base).write_bytes(z.read(n))
    with zipfile.ZipFile(CACHE / "webview2.zip") as z:
        (STAGE / "WebView2Loader.dll").write_bytes(z.read("runtimes/win-x64/native/WebView2Loader.dll"))
        (STAGE / "licenses/WebView2.txt").write_bytes(z.read("LICENSE.txt"))
        (CACHE / "webview2").mkdir(exist_ok=True)
        (CACHE / "webview2/WebView2.h").write_bytes(z.read("build/native/include/WebView2.h"))
    libraries(STAGE / "lib", [*WHEELS, *WIN_WHEELS], "--python-platform", "x86_64-pc-windows-msvc", "--python-version", "3.12")
    # A fresh Windows has no Visual C++ runtime; it must sit beside each program that needs it
    dlls = [p for p in (STAGE / "lib").rglob("*.dll") if re.match(r"(msvcp140|vcruntime140|concrt140|vcomp140)(_\w+)?\.dll$", p.name, re.I)]
    if not any(p.name.lower() == "msvcp140.dll" for p in dlls):
        sys.exit("The Visual C++ runtime wasn't found.")
    for p in dlls:
        shutil.copy(p, STAGE / "python")
        shutil.copy(p, STAGE / "runtime")
    finish(STAGE, python)


def allowed(folder):
    """Stops the build if something is in it that may not be passed on: the weights of (HT-)Demucs are for research only."""
    for p in folder.rglob("*"):
        if "demucs" in p.name.lower() or p.is_file() and p.suffix == ".onnx" and (digest(p) in NOT_OURS or b"crosstransformer" in p.read_bytes()):
            sys.exit(f"{p} may not be in a package: its licence doesn't allow it.")
    # CC BY-SA asks for the names of the authors, the changes and the licence beside the file
    found = [p for p in folder.rglob("speech.onnx")]
    notes = [folder.rglob(n) for n in ("Bandit-v2.txt", "CC-BY-SA-4.0.txt")]
    texts = "".join(p.read_text() for n in notes for p in n)
    if len(found) != 1 or digest(found[0]) != SPEAKS or not all(t in texts for t in ("Watcharasupat", "zenodo.org/records/12701995", "converted to the ONNX format", "Section 8 -- Interpretation.")):
        sys.exit(f"{folder}: the voice lifter, its note or its licence text is missing.")


def speech():
    """speech.onnx: the speech part of Bandit v2, see bandit.py. Kept for the next build."""
    made = CACHE / "speech.onnx"
    if not made.exists() or digest(made) != SPEAKS:
        part = CACHE / "speech.part"
        raw = fetch(*SPEAKER, CACHE / "bandit-multi.ckpt")
        subprocess.run(["uv", "run", "-q", "--no-project", "--index", "https://download.pytorch.org/whl/cpu", "--with", "torch==2.16.0+cpu", "--with", "onnx==1.24.0", "--with", "numpy==2.5.5", "-p", "3.12", "python", HERE / "bandit.py", raw, part], check=True)
        if digest(part) != SPEAKS:
            sys.exit("The voice lifter came out different from the one that was tested.")
        part.replace(made)
    return made


def ready(raw):
    """The models as they ship: rewritten for the same answers with less space, memory and time. Kept for the next build."""
    old, new = ["--with", "onnx==1.19.1", "--with", "numpy==2.2.6"], ["--with", "onnx==1.24.0", "--with", "numpy==2.5.5", "--with", "onnxruntime==1.32.0"]
    see, text = "siglip2/vision.onnx", "siglip2/text.onnx"
    steps = [(old, "lighter.py", "transnetv2.onnx"), (new, "eighth.py", "transnetv2.onnx", HERE / "cut_ranges.json"), (old, "half.py", "transnetv2.onnx"), (new, "fold.py", see, HERE / "ranges.json", see), (old, "smaller_words.py", text, "siglip2/tokenizer.json")]
    scripts = b"".join((HERE / n).read_bytes() for n in ("lighter.py", "eighth.py", "cut_ranges.json", "half.py", "fold.py", "ranges.json", "smaller_words.py"))
    key = hashlib.sha256(scripts + "".join(sha for _, sha in MODELS.values()).encode() + (SEES + CUTS + SPEAKS).encode()).hexdigest()[:16]
    to = CACHE / f"ready-{key}"
    if not to.exists():
        part = CACHE / "ready.part"
        shutil.rmtree(part, ignore_errors=True)
        for n in MODELS:   # only what is named above, whatever else lies in the folder
            (part / n).parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(["cp", "--reflink=auto", raw / n, part / n], check=True)
        for needs, script, *args in steps:
            subprocess.run(["uv", "run", "-q", "--no-project", *needs, "-p", "3.12", "python", HERE / script, *(part / a for a in args)], check=True)
        if digest(part / see) != SEES:
            sys.exit("The picture model came out different from the one that was tested.")
        if digest(part / "transnetv2.onnx") != CUTS:
            sys.exit("The model for camera cuts came out different from the one that was tested.")
        shutil.copy(speech(), part / "speech.onnx")
        part.rename(to)
    return to


def libraries(lib, wheels, *where, env=None):
    """The Python libraries, without the parts of them that nothing here can reach."""
    subprocess.run(["uv", "pip", "install", "-q", *where, "--only-binary", ":all:", "--no-deps", "--target", str(lib), *wheels], check=True, env=env)
    for n in STAND_INS:
        (lib / f"{n}.py").write_text('"""Empty on purpose: see STAND_INS in pack/build.py."""\n')
    junk = [lib / n for n in ("bin", "Scripts", "share", "onnxruntime/transformers", "onnxruntime/tools", "onnxruntime/quantization", "onnxruntime/datasets", "onnxruntime/backend", "ctranslate2/converters", "numpy/f2py")]
    junk += [*lib.rglob("__pycache__"), *lib.glob("numpy/**/tests")]
    # onnxruntime's Python part holds the whole engine; the same engine lies beside it once more for C programs
    junk += [*lib.glob("onnxruntime/capi/libonnxruntime.*"), *lib.glob("onnxruntime/capi/onnxruntime.dll")]
    junk += [*lib.glob("PIL/_avif.*"), *lib.glob("pillow.libs/libavif-*"), *lib.glob("PIL/.dylibs/libavif.*")]
    for p in junk:
        shutil.rmtree(p) if p.is_dir() else p.unlink(missing_ok=True)


def slim(python, *also):
    """Leaves out what the bundled Python has for building programs, for its own windows and for installing more."""
    lib = python / "lib"
    for p in [python / "share", python / "include", *lib.glob("*tcl*"), *lib.glob("*tk9*"), *lib.glob("thread3*"), lib / "pkgconfig", *lib.glob("libpython*.tbd*"), *also,
              *(lib / "python3.12" / n for n in ("test", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3", "site-packages/pip", "pydoc_data")),
              *lib.glob("python3.12/site-packages/pip-*"), *lib.glob("python3.12/config-3.12*"), *lib.glob("python3.12/lib-dynload/_tkinter*"), *lib.glob("python3.12/lib-dynload/_xxtest*"),
              *(p for p in (python / "bin").iterdir() if p.name not in ("python", "python3", "python3.12"))]:
        shutil.rmtree(p) if p.is_dir() and not p.is_symlink() else p.unlink(missing_ok=True)


def finish(to, python):
    """What all systems share: the app, the models and the licences."""
    shutil.copytree(APP / "matinee", to / "matinee", ignore=shutil.ignore_patterns("__pycache__"))
    models(CACHE / "models")
    subprocess.run(["cp", "-r", "--reflink=auto", ready(CACHE / "models"), to / "models"], check=True)
    # Matinee's own descriptions are worked out here, so a first scan doesn't have to
    code = ("import sys; sys.path.insert(0, sys.argv[1])\nfrom matinee import media, scan, catalog, models\nfrom pathlib import Path\n"
            "media.models = lambda: Path(sys.argv[2])\nmedia.ROOT = Path(sys.argv[2])\nimport numpy as np\nscan.picture_scores(np.zeros((1, 768), np.float32))\n")
    subprocess.run([python, "-c", code, str(APP), str(to / "models")], check=True)
    # Compiled ahead, since an installed or signed program can't store this itself
    for d in [to / "matinee", *(p for a in ("", "arm64", "x86_64") for p in (to / a / "lib", to / a / "python/lib/python3.12") if p.exists())]:
        subprocess.run([CACHE / "run-python", "-m", "compileall", "-q", "-j", "4", "--invalidation-mode", "unchecked-hash", "-s", to, d], stdout=subprocess.DEVNULL)
    (to / "licenses").mkdir(exist_ok=True)
    for f in (APP / "LICENSE", APP / "THIRD-PARTY.md", *(HERE / "licenses").iterdir()):
        shutil.copy(f, to / "licenses" / f.name)
    allowed(to)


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
            # ffmpeg and ffprobe share their libraries, which they look for in ../lib
            if m.name.endswith(("/bin/ffmpeg", "/bin/ffprobe")) or "/lib/lib" in m.name and m.name.count(".so.") and (m.isfile() or m.name.rsplit(".so.")[1].isdigit()):
                m.name = "ffmpeg/" + m.name.split("/", 1)[1]
                t.extract(m, TUX, filter="data")
    for n in ("ffmpeg", "ffprobe"):
        (TUX / "ffmpeg" / n).symlink_to(f"bin/{n}")
    with tarfile.open(CACHE / "llama.tgz") as t:
        t.extractall(CACHE / "llama", filter="data")
    top = next(p.parent for p in (CACHE / "llama").rglob("llama-server"))
    subprocess.run(["cp", "-a", top, TUX / "runtime"], check=True)
    for p in (TUX / "runtime").iterdir():
        if p.name != "llama-server" and ".so" not in p.name and not p.name.startswith("LICENSE") or ENGINE_EXTRAS.match(p.name) or p.name == "libggml-rpc.so":
            p.unlink() if not p.is_dir() else shutil.rmtree(p)
    for n, (u, h) in TUX_LIBS.items():
        for m, data in deb(fetch(u, h, CACHE / n)):
            if ".so." in m.name:
                (TUX / "runtime" / soname(m.name)).write_bytes(data)
            elif m.name.endswith("/copyright"):
                (TUX / "licenses").mkdir(exist_ok=True)
                (TUX / "licenses" / f"{n.split('.')[0]}.txt").write_bytes(data)
    python = str(TUX / "python/bin/python3.12")
    slim(TUX / "python", *(TUX / "python/lib").glob("libpython*"))   # the program itself has all of Python in it
    libraries(TUX / "lib", [*WHEELS, *TUX_WHEELS], "--python", python, "--python-platform", "x86_64-manylinux_2_28")
    launcher = TUX / "matinee.sh"
    launcher.write_text('#!/bin/sh\n# Starts Matinee with its own Python and libraries.\nhere=$(dirname "$(readlink -f "$0")")\nORT_DISABLE_TELEMETRY=1 PYTHONPATH="$here:$here/lib" PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 exec "$here/python/bin/python3.12" -P -X utf8 -m matinee "$@"\n')
    launcher.chmod(0o755)
    env = {"PYTHONPATH": str(TUX / "lib"), "PATH": "/usr/bin", "PYTHONDONTWRITEBYTECODE": "1"}
    wrapper = CACHE / "run-python"
    wrapper.write_text(f'#!/bin/sh\nORT_DISABLE_TELEMETRY=1 PYTHONPATH="{env["PYTHONPATH"]}" PYTHONDONTWRITEBYTECODE=1 exec "{python}" "$@"\n')
    wrapper.chmod(0o755)
    finish(TUX, str(wrapper))
    DIST.mkdir(exist_ok=True)
    out = DIST / "Matinee-linux.run"
    shutil.copy(HERE / "unpack.py", TUX / "python")
    first = subprocess.run(["tar", "-C", str(TUX), "--owner=0", "--group=0", "--sort=name", "-I", "gzip -9", "-cf", "-", "python"], stdout=subprocess.PIPE, check=True).stdout
    with open(out, "wb") as o:   # the script, then Python for any computer to unpack, then the rest for that Python to unpack
        o.write((HERE / "install-linux.sh").read_bytes().replace(b"@VERSION@", VERSION.encode()).replace(b"@PYTHON@", str(len(first)).encode()))
        o.write(first)
        pack.pack(TUX, o, CACHE / "blocks", skip=("python",))
    out.chmod(0o755)
    print(out, f"{out.stat().st_size / 1e9:.2f} GB", digest(out))


def installer():
    DIST.mkdir(exist_ok=True)
    run = ["podman", "run", "--rm", "--network=none", "-v", f"{HERE}:/pack:rw", "-v", f"{APP}:/app:ro", "-v", f"{DIST}:/dist:rw", "matinee-pack", "sh", "-ec"]
    allowed(STAGE)
    size = sum(p.stat().st_size for p in STAGE.rglob("*") if p.is_file()) >> 10
    subprocess.run([*run, "cd /pack; for s in 16 32 48 256; do rsvg-convert -w $s -h $s /app/matinee/web/icon.svg -o /tmp/$s.png; done; icotool -c -o stage/matinee.ico /tmp/16.png /tmp/32.png /tmp/48.png /tmp/256.png;"
                         "echo '#include <eventtoken.h>' > /tmp/EventToken.h;"
                         f"printf '#define VERSION_NUM {VERSION.replace('.', ',')},0\\n#define VERSION_TEXT \"{VERSION}\"\\n' > /tmp/v.h;"
                         "x86_64-w64-mingw32-windres --include-dir=. -Ocoff --preprocessor-arg=-include --preprocessor-arg=/tmp/v.h matinee.rc /tmp/i.o;"
                         "x86_64-w64-mingw32-gcc -O2 -s -Wall -municode -mwindows -isystem /tmp -isystem cache/webview2 launcher.c /tmp/i.o -o stage/Matinee.exe -lole32 -loleaut32 -luuid -lcomctl32 -ldwmapi -lshell32 -ladvapi32;"
                         f"makensis -V2 -DVERSION={VERSION} -DSIZE={size} setup.nsi"], check=True)
    with open(DIST / "MatineeSetup.exe", "ab") as o:   # Windows runs the front part and doesn't mind what follows
        pack.pack(STAGE, o, CACHE / "blocks", skip=("python",))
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
        slim(to / "python")   # its libpython stays: the app's starter loads it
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
            if (p.name == "llama-server" or ".dylib" in p.name or p.name.startswith("LICENSE")) and not ENGINE_EXTRAS.match(p.name):
                subprocess.run(["cp", "-a", p, to / "runtime"], check=True)
        libraries(to / "lib", [*WHEELS, *MAC_WHEELS], "--python", CACHE / "run-python", "--python-platform", parts["triple"], env={**os.environ, "MACOSX_DEPLOYMENT_TARGET": "13.0"})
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
