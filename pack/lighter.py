"""Rewrites the model that finds camera cuts so it needs less time for the same answers.
Usage: lighter.py transnetv2.onnx"""
import sys
from pathlib import Path

import numpy as np
import onnx
from onnx import helper as h, numpy_helper as nh


def shapes(m):
    m = onnx.shape_inference.infer_shapes(m)
    return m, {v.name: [d.dim_value for d in v.type.tensor_type.shape.dim] for v in [*m.graph.value_info, *m.graph.input, *m.graph.output]}


def transnet(path):
    """The same sums on flat pictures instead of blocks of film: onnxruntime is several times faster at those."""
    m, size = shapes(onnx.load(path))
    g, out, extra = m.graph, [], {}
    const = {t.name: t for t in g.initializer}
    made = {o: n for n in g.node for o in n.output}
    for n in [n for n in g.node if n.op_type == "BatchNormalization"]:   # its scaling goes straight into the sums before it
        join = made[n.input[0]]
        parts = [made[i] for i in join.input]
        if join.op_type != "Concat" or any(q.op_type != "Conv" or len(q.input) != 2 or sum(q.output[0] in u.input for u in g.node) > 1 for q in parts):
            continue
        scale, move, mean, var = (nh.to_array(const[i]).astype(np.float64) for i in n.input[1:5])
        eps, at = next(h.get_attribute_value(x) for x in n.attribute if x.name == "epsilon"), 0
        k = scale / np.sqrt(var + eps)
        for q in parts:
            w = nh.to_array(const[q.input[1]])
            s = slice(at, at + len(w))
            at += len(w)
            q.input[1] = q.output[0] + "/scaled"
            const[q.input[1]] = nh.from_array((w * k[s].reshape(-1, *[1] * (w.ndim - 1))).astype(np.float32), q.input[1])
            q.input.append(q.output[0] + "/bias")
            const[q.input[2]] = extra[q.input[2]] = nh.from_array((move - mean * k)[s].astype(np.float32), q.input[2])
        for u in g.node:
            for j, i in enumerate(u.input):
                if i == n.output[0]:
                    u.input[j] = join.output[0]
        g.node.remove(n)

    def shape(s):
        name = "shape/" + "x".join(map(str, s))
        extra[name] = nh.from_array(np.array(s, np.int64), name)
        return name

    for n in g.node:
        a = {x.name: h.get_attribute_value(x) for x in n.attribute}
        x, y, q = n.input[0] if n.input else "", n.output[0], n.output[0] + "/"
        i, o = size.get(x, []), size.get(y, [])
        if n.op_type not in ("Conv", "BatchNormalization") or len(i) != 5 or not all(i) or not all(o):
            out.append(n)
            continue
        assert i[0] == 1
        if n.op_type == "Conv" and a["kernel_shape"][0] == 1:   # within one picture: every picture on its own
            w = nh.to_array(const[n.input[1]])[:, :, 0]
            extra[q + "w"] = nh.from_array(w, q + "w")
            p = a["pads"]
            out += [h.make_node("Reshape", [x, shape(i[1:])], [q + "1"]), h.make_node("Transpose", [q + "1"], [q + "2"], perm=[1, 0, 2, 3]),
                    h.make_node("Conv", [q + "2", q + "w", *n.input[2:]], [q + "3"], kernel_shape=a["kernel_shape"][1:], pads=[p[1], p[2], p[4], p[5]], strides=a["strides"][1:]),
                    h.make_node("Transpose", [q + "3"], [q + "4"], perm=[1, 0, 2, 3]), h.make_node("Reshape", [q + "4", shape(o)], [y])]
        else:   # along time only (or no neighbours at all): a picture can be one long row
            flat, attr = [1, i[1], i[2], i[3] * i[4]], {}
            ins = list(n.input[1:])
            if n.op_type == "Conv":
                assert a["kernel_shape"][1:] == [1, 1]
                extra[q + "w"] = nh.from_array(nh.to_array(const[ins[0]])[..., 0], q + "w")
                ins[0], p = q + "w", a["pads"]
                attr = dict(kernel_shape=[a["kernel_shape"][0], 1], pads=[p[0], 0, p[3], 0], dilations=[a["dilations"][0], 1], strides=[1, 1])
            else:
                attr = {k: v for k, v in a.items() if k in ("epsilon", "momentum")}
            out += [h.make_node("Reshape", [x, shape(flat)], [q + "1"]), h.make_node(n.op_type, [q + "1", *ins], [q + "2"], **attr), h.make_node("Reshape", [q + "2", shape(o)], [y])]
    del g.node[:]
    g.node.extend(out)
    g.initializer.extend(extra.values())
    needed = {i for n in out for i in n.input}
    for t in [t for t in g.initializer if t.name not in needed]:
        g.initializer.remove(t)
    return m


if __name__ == "__main__":
    m = transnet(sys.argv[1])
    del m.graph.value_info[:]
    onnx.checker.check_model(m)
    onnx.save(m, sys.argv[1])
    print(sys.argv[1], round(Path(sys.argv[1]).stat().st_size / 1e6, 1), "MB")
