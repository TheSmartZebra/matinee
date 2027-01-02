"""Taking in speech on the graphics chip, with the engine that is bundled for the optional helper (ggml: Vulkan, or Metal on a Mac).

Only the first half of Whisper runs here: turning half a minute of sound into what its second half reads. That is most of its work.
It uses the same model file. It runs as a small program of its own, so that a bad driver can't take Matinee down with it:
if it crashes, hangs or gives other answers than the processor, the processor does the work, as on a computer without such a chip."""
import ctypes as C
import struct
import subprocess
import sys
import threading
import time

import numpy as np

from . import media

SOUND, TAKEN = (128, 3000), (1, 1500, 1280)   # the sizes of Whisper large-v3 and its turbo form
PATIENCE = 90   # seconds; the first start also prepares the chip's programs


def place():
    """(folder of the engine, name of the part for the graphics chip), or None."""
    names = ("ggml-vulkan.dll",) if media.WIN else ("libggml-metal.dylib",) if sys.platform == "darwin" else ("libggml-vulkan.so",)
    return next(((d / "runtime", n) for d in (media.TOOLS, media.ROOT) for n in names if (d / "runtime" / n).exists()), None)


class Chip:
    """The running helper. One piece at a time; `due` says how long a new one would take, waiting included."""

    def __init__(self):
        self.turn, self.count, self.queue, self.each, self.last = threading.Lock(), threading.Lock(), 0, 0.0, 0.0
        # Not one of a scan's own programs: it stays for the next film, and ends by itself when Matinee does
        self.p = subprocess.Popen([sys.executable, "-X", "utf8", "-m", "matinee.chip"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=media.BUNDLE, **media.HIDE)

    def due(self):
        return (self.queue + 1) * self.each

    def __call__(self, sound):
        """What the chip makes of the sound, or None when it can't be used (any more)."""
        with self.count:
            self.queue += 1
        try:
            with self.turn:
                if self.p.poll() is not None:
                    return None
                clock = threading.Timer(PATIENCE, self.p.kill)
                clock.daemon = True
                clock.start()
                t = time.perf_counter()
                try:
                    self.p.stdin.write(np.ascontiguousarray(sound, np.float32).tobytes())
                    self.p.stdin.flush()
                    size = int(np.prod(TAKEN)) * 4
                    got = self.p.stdout.read(size)
                finally:
                    clock.cancel()
                if len(got) != size:
                    return None
                self.last = t = time.perf_counter() - t
                self.each = t if not self.each else self.each * 0.7 + t * 0.3
                return np.frombuffer(bytearray(got), np.float32).reshape(TAKEN)   # one that may be written to, as the next step wants
        except (OSError, ValueError):
            return None
        finally:
            with self.count:
                self.queue -= 1

    def close(self):
        self.p.kill()
        self.p.wait()
        for x in (self.p.stdin, self.p.stdout):
            try:
                x.close()
            except OSError:
                pass


def same(a, b):
    """Whether two results mean the same. Rounding differs; in silence single moments may differ a lot, in both."""
    a, b = a.reshape(-1, TAKEN[2]).astype(np.float64), b.reshape(-1, TAKEN[2]).astype(np.float64)
    if a.shape != b.shape or not np.isfinite(a).all():
        return False
    near = (a * b).sum(1) / (np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1) + 1e-9)
    return bool(np.median(near) > 0.97)


# --- the helper's own side ---

def weights(path):
    """The first half of the model, as {name: numbers}, read from the file's own list without loading the rest."""
    kinds, out = {0: np.float32, 1: np.int8, 2: np.int16, 4: np.float16}, {}
    with open(path, "rb") as f:
        def one(kind):
            return struct.unpack("<" + kind, f.read(struct.calcsize(kind)))[0]

        def text():
            return f.read(one("H"))[:-1].decode()
        if one("I") != 6:
            raise ValueError("another kind of model file")
        text()
        one("I")
        for _ in range(one("I")):
            name, shape = text(), [one("I") for _ in range(one("B"))]
            kind, size = one("B"), one("I")
            if name.startswith("encoder/") and kind in kinds:
                out[name[8:]] = (f.tell(), shape, kinds[kind])
            f.seek(size, 1)
    m = np.memmap(path, np.uint8, "r")
    return {k: np.frombuffer(m, t, int(np.prod(s)) if s else 1, at).reshape(s) for k, (at, s, t) in out.items()}


P, I, L, F, Z = C.c_void_p, C.c_int, C.c_int64, C.c_float, C.c_size_t
F32, F16, Q8 = 0, 1, 8   # ggml's numbers for its number types


class Init(C.Structure):
    _fields_ = [("size", Z), ("buffer", P), ("no_alloc", C.c_bool)]


CALLS = {
    "ggml_init": (P, Init), "ggml_new_tensor": (P, P, I, I, C.POINTER(L)), "ggml_tensor_overhead": (Z,), "ggml_graph_overhead": (Z,),
    "ggml_mul_mat": (P, P, P, P), "ggml_add": (P, P, P, P), "ggml_mul": (P, P, P, P), "ggml_norm": (P, P, P, F), "ggml_gelu_erf": (P, P, P),
    "ggml_conv_1d": (P, P, P, P, I, I, I), "ggml_reshape_3d": (P, P, P, L, L, L), "ggml_reshape_2d": (P, P, P, L, L), "ggml_permute": (P, P, P, I, I, I, I),
    "ggml_transpose": (P, P, P), "ggml_cont": (P, P, P), "ggml_flash_attn_ext": (P, P, P, P, P, P, F, F, F), "ggml_new_graph": (P, P), "ggml_build_forward_expand": (None, P, P),
    "ggml_backend_load": (P, C.c_char_p), "ggml_backend_reg_dev_count": (Z, P), "ggml_backend_reg_dev_get": (P, P, Z), "ggml_backend_dev_type": (I, P), "ggml_backend_dev_init": (P, P, C.c_char_p),
    "ggml_backend_dev_supports_op": (C.c_bool, P, P), "ggml_backend_alloc_ctx_tensors": (P, P, P), "ggml_backend_tensor_set": (None, P, P, Z, Z), "ggml_backend_tensor_get": (None, P, P, Z, Z),
    "ggml_backend_graph_compute": (I, P, P), "ggml_gallocr_new": (P, P), "ggml_gallocr_alloc_graph": (C.c_bool, P, P), "ggml_backend_get_default_buffer_type": (P, P),
}


class Engine:
    """ggml's own functions, by their names without the ggml_ in front."""

    def __init__(self, folder):
        ends = ("ggml-base.dll", "ggml.dll") if media.WIN else ("libggml-base.dylib", "libggml.dylib") if sys.platform == "darwin" else ("libggml-base.so", "libggml.so")
        libs = []
        for n in ends:
            at = next(iter(sorted(folder.glob(n + "*"))), folder / n)   # some systems' copies only have the long names
            libs.append(C.CDLL(str(at), C.RTLD_GLOBAL) if not media.WIN else C.CDLL(str(at), winmode=0x1100))   # its own folder and the system's
        for name, (res, *args) in CALLS.items():
            f = next(getattr(x, name) for x in libs if hasattr(x, name))
            f.restype, f.argtypes = res, args
            setattr(self, name[5:], f)


def packed(q, scale):
    """Whole-number weights in ggml's form: blocks of 32, each with its step size."""
    out = np.empty((len(q), q.shape[1] // 32), [("step", "<f2"), ("q", "i1", 32)])
    out["step"], out["q"] = (1 / scale)[:, None], q.reshape(len(q), -1, 32)
    return out


class Encoder:
    def __init__(self, folder, part, model):
        g = self.g = Engine(folder)
        reg = g.backend_load(str(folder / part).encode())
        devices = [g.backend_reg_dev_get(reg, i) for i in range(g.backend_reg_dev_count(reg))] if reg else []
        kind = {d: g.backend_dev_type(d) for d in devices}
        device = next((d for want in (1, 2) for d in devices if kind[d] == want), None)   # a card of its own before a built-in one
        self.b = device and g.backend_dev_init(device, None)
        if not self.b:
            raise OSError("no graphics chip")
        w, todo, room = weights(model), [], g.tensor_overhead()
        keep = self.keep = g.init(Init(room * 2000, None, True))

        def new(kind, data, shape):
            x = g.new_tensor(keep, kind, len(shape), (L * len(shape))(*shape))
            todo.append((x, data))
            return x

        def plain(name, shape=None):
            a = w[name].astype(np.float32)
            return new(F32, a, shape or a.shape[::-1])

        def linear(name, part=0, parts=1):
            q, s, bias = (np.split(w[name + x], parts)[part] for x in ("/weight", "/weight_scale", "/bias"))
            return new(Q8, packed(q, s), q.shape[::-1]), new(F32, bias.astype(np.float32), bias.shape)

        def conv(name):
            a = (w[name + "/weight"] / w[name + "/weight_scale"][:, None, None]).astype(np.float16)
            return new(F16, a, a.shape[::-1]), plain(name + "/bias", (1, TAKEN[2]))
        c1, c2, places, layers = conv("conv1"), conv("conv2"), plain("position_encodings/encodings"), []
        while f"layer_{len(layers)}/ffn/linear_0/weight" in w:
            a, f = (f"layer_{len(layers)}/{x}/" for x in ("self_attention", "ffn"))
            layers.append(([plain(a + "layer_norm/" + x) for x in ("gamma", "beta")], [linear(a + "linear_0", i, 3) for i in range(3)], linear(a + "linear_1"),
                           [plain(f + "layer_norm/" + x) for x in ("gamma", "beta")], linear(f + "linear_0"), linear(f + "linear_1")))
        last = [plain("layer_norm/" + x) for x in ("gamma", "beta")]
        self.x = g.new_tensor(keep, F32, 2, (L * 2)(*SOUND[::-1]))
        if not g.backend_alloc_ctx_tensors(keep, self.b):
            raise MemoryError("not enough memory for the graphics chip")
        for x, a in todo:
            a = np.ascontiguousarray(a)
            g.backend_tensor_set(x, a.ctypes.data, 0, a.nbytes)
        c = self.work = g.init(Init(room * 3000 + g.graph_overhead() * 2, None, True))
        steps, wide = TAKEN[1:]
        heads = int(w["num_heads"].ravel()[0]) if "num_heads" in w else wide // 64

        def norm(x, by):
            return g.add(c, g.mul(c, g.norm(c, x, 1e-5), by[0]), by[1])

        def through(x, by):
            return g.add(c, g.mul_mat(c, by[0], x), by[1])
        x = g.gelu_erf(c, g.add(c, g.conv_1d(c, c1[0], self.x, 1, 1, 1), c1[1]))
        x = g.gelu_erf(c, g.add(c, g.conv_1d(c, c2[0], x, 2, 1, 1), c2[1]))
        x = g.add(c, g.cont(c, g.transpose(c, x)), places)
        each = wide // heads
        for n1, qkv, out, n2, up, down in layers:
            y = norm(x, n1)
            q, k, v = (g.permute(c, g.reshape_3d(c, through(y, z), each, heads, steps), 0, 2, 1, 3) for z in qkv)
            x = g.add(c, x, through(g.reshape_2d(c, g.flash_attn_ext(c, q, k, v, None, each ** -0.5, 0, 0), wide, steps), out))
            x = g.add(c, x, through(g.gelu_erf(c, through(norm(x, n2), up)), down))
        self.y, self.plan = norm(x, last), g.new_graph(c)
        g.build_forward_expand(self.plan, self.y)
        self.room = g.gallocr_new(g.backend_get_default_buffer_type(self.b))
        if not g.gallocr_alloc_graph(self.room, self.plan):
            raise MemoryError("not enough memory for the graphics chip")

    def __call__(self, sound):
        out = np.empty(TAKEN, np.float32)
        self.g.backend_tensor_set(self.x, sound.ctypes.data, 0, sound.nbytes)
        if self.g.backend_graph_compute(self.b, self.plan):
            raise OSError("the graphics chip failed")
        self.g.backend_tensor_get(self.y, out.ctypes.data, 0, out.nbytes)
        return out


def main():
    import os
    answer = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)   # whatever the engine or a driver prints must not get into the answers
    found = place()
    if not found:
        return 3
    take_in, size = Encoder(*found, media.models() / "whisper/model.bin"), int(np.prod(SOUND)) * 4
    while len(x := sys.stdin.buffer.read(size)) == size:
        answer.write(take_in(np.frombuffer(x, np.float32)).tobytes())
        answer.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
