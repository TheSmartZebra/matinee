"""The second half of the installers: takes Matinee's files out of the installer itself, several at a time.

    python unpack.py check <installer>            is every byte of it all right?
    python unpack.py <installer> <empty folder>   unpack

pack/pack.py writes what this reads. Runs on the bundled Python, before anything else of Matinee is there.
"""
import json
import lzma
import os
import sys
import threading
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

MARK = b"MATINEE1"


def index(f):
    """The list of files, and where the packed blocks begin."""
    size = f.seek(0, 2)
    f.seek(max(0, size - 24))
    end = f.read(24)
    n, data = int.from_bytes(end[:8], "little"), int.from_bytes(end[8:16], "little")
    if end[16:] != MARK or n + data + 24 > size:
        raise ValueError("the file isn't complete")
    f.seek(size - 24 - n)
    return json.loads(lzma.decompress(f.read(n))), size - 24 - n - data


def each(source, work):
    """Calls work(block, packed bytes) for every block, on a few threads. Prints how far it is."""
    with open(source, "rb") as f:
        ix, at = index(f)
        lock, local, done, last, total = threading.Lock(), threading.local(), 0, -1, sum(b["packed"] for b in ix["blocks"])

        def one(job):
            nonlocal done, last
            b, start = job
            with lock:
                f.seek(start)
                raw = f.read(b["packed"])
            if len(raw) != b["packed"] or zlib.crc32(raw) != b["crc"]:
                raise ValueError("a part of the file is damaged")
            work(ix, b, raw)
            with lock:
                done += b["packed"]
                if work is not nothing and done * 20 // total > last:
                    last = done * 20 // total
                    print(f"{last * 5}%", flush=True)

        jobs = []
        for b in ix["blocks"]:
            jobs.append((b, at))
            at += b["packed"]
        with ThreadPoolExecutor(max(2, min(8, os.cpu_count() or 2))) as pool:
            for r in [pool.submit(one, j) for j in jobs]:
                r.result()
    return ix


def nothing(ix, b, raw):
    pass


def unpack(source, to):
    to = Path(to)
    with open(source, "rb") as f:
        ix = index(f)[0]
    for d in sorted({str(Path(p).parent) for p, *_ in ix["files"] + ix["links"]}):
        (to / d).mkdir(parents=True, exist_ok=True)
    for p, size, _ in ix["files"]:
        with open(to / p, "wb") as o:
            o.truncate(size)

    def put(ix, b, raw):
        plain = lzma.decompress(raw, lzma.FORMAT_RAW, filters=b["filters"])
        at = 0
        for i, start, n in b["parts"]:
            with open(to / ix["files"][i][0], "r+b") as o:
                o.seek(start)
                o.write(memoryview(plain)[at:at + n])
            at += n
        if at != len(plain):
            raise ValueError("a part of the file is damaged")

    each(source, put)
    if os.name != "nt":
        for p, _, mode in ix["files"]:
            os.chmod(to / p, mode)
        for p, target in ix["links"]:
            os.symlink(target, to / p)


if __name__ == "__main__":
    try:
        each(sys.argv[2], nothing) if sys.argv[1] == "check" else unpack(sys.argv[1], sys.argv[2])
    except (ValueError, KeyError, EOFError, lzma.LZMAError) as e:
        sys.exit(f"This file is damaged ({e}). Download it again.")
    except OSError as e:
        sys.exit(f"Can't write the files: {e.strerror or e}")
