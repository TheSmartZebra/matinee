"""Packs a folder onto the end of an installer, for unpack.py to take out again.

Big files are cut into blocks and small ones of the same kind are put together, so a computer can unpack several at once in
little memory. Each block is packed with whichever setting makes it smallest: a model's numbers and a program's code differ.
"""
import hashlib
import json
import lzma
import os
import zlib
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

MARK = b"MATINEE1"
WHOLE, TOGETHER = 32 << 20, 64 << 20


def lz(lc, lp, pb, size):
    return {"id": lzma.FILTER_LZMA2, "preset": 6, "lc": lc, "lp": lp, "pb": pb, "dict_size": size}


def ways(kind):
    if kind == "numbers":
        return [[lz(0, 0, 0, 1 << 20)], [lz(0, 1, 1, 1 << 20)], [lz(0, 2, 2, 1 << 20)], [lz(3, 0, 0, 1 << 20)]]
    if kind == "code":
        return [[{"id": lzma.FILTER_X86}, lz(3, 0, 2, TOGETHER)], [lz(3, 0, 2, TOGETHER)]]
    return [[lz(4, 0, 0, TOGETHER)], [lz(3, 0, 2, TOGETHER)]]


def squeeze(job):
    folder, kind, parts, kept = job
    plain = b""
    for path, start, n in parts:
        with open(Path(folder) / path, "rb") as f:
            f.seek(start)
            plain += f.read(n)
    # The systems share their models, and the next build shares nearly everything, so packed blocks are kept
    done = Path(kept) / hashlib.sha256(repr(ways(kind)).encode() + plain).hexdigest()
    if done.exists():
        i, raw = done.read_bytes()[0], done.read_bytes()[1:]
        os.utime(done)
        return raw, ways(kind)[i]
    middle = plain[len(plain) // 2:][:4 << 20]   # a taste is enough to tell which setting suits
    i = min(range(len(ways(kind))), key=lambda i: len(lzma.compress(middle, lzma.FORMAT_RAW, filters=ways(kind)[i])))
    raw = lzma.compress(plain, lzma.FORMAT_RAW, filters=ways(kind)[i])
    part = done.with_suffix(f".{os.getpid()}")
    part.write_bytes(bytes([i]) + raw)
    part.replace(done)
    return raw, ways(kind)[i]


def kind(path, size):
    p = path.lower()
    if p.endswith((".onnx", ".bin")) and size > 1 << 20:
        return "numbers"
    return "code" if p.endswith((".dll", ".pyd", ".exe")) or ".so" in p or (size > 100_000 and "." not in p.rsplit("/", 1)[-1]) else "text"


def pack(folder, out, kept, skip=()):
    """Appends every file in `folder`, except the top folders and files named in `skip`, to the open file `out`.
    `kept` is a folder for packed blocks, to use again next time."""
    Path(kept).mkdir(parents=True, exist_ok=True)
    folder, files, links = Path(folder), [], []
    for p in sorted(folder.rglob("*")):
        rel = p.relative_to(folder).as_posix()
        if rel.split("/")[0] in skip:
            continue
        if p.is_symlink():
            links.append([rel, os.readlink(p)])
        elif p.is_file():
            files.append([rel, p.stat().st_size, p.stat().st_mode & 0o777])
    jobs = []
    for k in ("numbers", "code", "text"):
        limit, now, full = WHOLE if k == "numbers" else TOGETHER, [], 0
        mine = [i for i, (p, n, _) in enumerate(files) if n and kind(p, n) == k]
        for i in sorted(mine, key=lambda i: (Path(files[i][0]).suffix, Path(files[i][0]).name)):   # like beside like
            at, n = 0, files[i][1]
            while at < n:
                take = min(n - at, limit - full)
                now.append((i, at, take))
                at, full = at + take, full + take
                if full == limit:
                    jobs.append((k, now))
                    now, full = [], 0
        if now:
            jobs.append((k, now))
    blocks, total = [], 0
    with ProcessPoolExecutor(min(8, os.cpu_count() or 2)) as pool:   # up to 700 MB of memory each
        work = pool.map(squeeze, [(str(folder), k, [(files[i][0], a, n) for i, a, n in parts], str(kept)) for k, parts in jobs])
        for (_, parts), (raw, filters) in zip(jobs, work):
            out.write(raw)
            total += len(raw)
            # Reading needs only the shape of the settings, not how hard the packing tried
            slim = [{a: b for a, b in f.items() if a != "preset"} for f in filters]
            blocks.append({"packed": len(raw), "crc": zlib.crc32(raw), "filters": slim, "parts": parts})
    ix = lzma.compress(json.dumps({"files": files, "links": links, "blocks": blocks}).encode())
    out.write(ix + len(ix).to_bytes(8, "little") + total.to_bytes(8, "little") + MARK)
    return total
