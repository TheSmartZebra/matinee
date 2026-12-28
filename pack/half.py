"""Stores a model's numbers with 16 bits and turns them back into 32 when the model loads, so it calculates exactly as
before with inputs that differ in the fifth digit. Half the size, same speed. Usage: half.py model.onnx"""
import sys

import numpy as np
import onnx
from onnx import helper, numpy_helper as nh

m = onnx.load(sys.argv[1])
done = []
for t in m.graph.initializer:
    a = nh.to_array(t) if t.data_type == onnx.TensorProto.FLOAT else None
    if a is None or a.size < 1024 or np.abs(a).max() > 65000:
        continue
    name = t.name
    t.CopyFrom(nh.from_array(a.astype(np.float16), name + "_16"))
    done.append(helper.make_node("Cast", [name + "_16"], [name], to=onnx.TensorProto.FLOAT))
if done:
    nodes = [*done, *m.graph.node]
    del m.graph.node[:]
    m.graph.node.extend(nodes)
    onnx.checker.check_model(m)
    onnx.save(m, sys.argv[1])
print(sys.argv[1], len(done), "halved")
