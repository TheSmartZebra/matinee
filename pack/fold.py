"""Makes the picture model small without spoiling it:  fold.py in.onnx ranges.json out.onnx

in.onnx is the public 32-bit picture half of SigLIP 2 (base, patch 16, 224). Plain 8-bit rounding ruins it: a few channels
carry numbers hundreds of times larger than the rest, and everything else is rounded away. So each channel is divided by a
factor in the normalising step before a multiplication, and the weights after it are multiplied by the same factor. The sums
stay the same, the numbers become even. Three multiplications stay in 32 bits, and weights use 7 bits, which is safe on
processors without VNNI. ranges.json holds the largest value seen per channel on stills from free films.
"""
import json
import os
import sys

import numpy as np
import onnx
from onnx import numpy_helper as nh
from onnxruntime.quantization import QuantType, quantize_dynamic

KEEP = "layers.5/mlp/fc2", "layers.9/mlp/fc2", "layers.0/mlp/fc2"


def places(g):
    """Every normalising step whose result goes only into multiplications: (name of the result, add, multiply, those multiplications)."""
    known, use = {i.name for i in g.initializer}, {}
    for n in g.node:
        for x in n.input:
            use.setdefault(x, []).append(n)
    made = {o: n for n in g.node for o in n.output}
    for n in g.node:
        if n.op_type == "Add" and n.name.endswith("/Add_1") and ("layer_norm" in n.name or "layernorm" in n.name):
            out = n.output[0]
            mul = made[[x for x in n.input if x not in known][0]]
            if mul.op_type == "Mul" and all(k.op_type == "MatMul" and k.input[1] in known and k.input[0] == out for k in use[out]):
                yield out, n, mul, use[out]


def fold(src, ranges, out):
    m = onnx.load(src)
    g, top = m.graph, json.load(open(ranges))
    known = {i.name: i for i in g.initializer}
    put = lambda name, a: known[name].CopyFrom(nh.from_array(a.astype(np.float32), name))
    for name, add, mul, after in places(g):
        w = [nh.to_array(known[k.input[1]]) for k in after]
        s = np.sqrt(np.maximum(np.array(top[name], np.float32), 1e-3) / np.maximum(np.max([np.abs(x).max(1) for x in w], 0), 1e-4))
        s = np.clip(s / np.exp(np.log(s).mean()), 1e-2, 1e2)
        for n in (add, mul):
            b = next(x for x in n.input if x in known)
            put(b, nh.to_array(known[b]) / s)
        for k, x in zip(after, w):
            put(k.input[1], x * s[:, None])
    names = [n.name for n in g.node if n.op_type in ("MatMul", "Gemm") and any(x in known for x in n.input) and not any(k in n.name for k in KEEP)]
    even = out + ".even"
    onnx.save(m, even)
    try:
        quantize_dynamic(even, out, weight_type=QuantType.QInt8, per_channel=True, reduce_range=True, nodes_to_quantize=names)
    finally:
        os.remove(even)


if __name__ == "__main__":
    fold(*sys.argv[1:4])
