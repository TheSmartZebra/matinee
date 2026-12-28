"""Rewrites a model's signed 8-bit convolutions as unsigned ones. The arithmetic is the same, and older onnxruntime versions
(the last one for Intel Macs) only know the unsigned kind. Usage: portable.py model.onnx"""
import sys

import numpy as np
import onnx
from onnx import numpy_helper as nh

m = onnx.load(sys.argv[1])
init = {t.name: t for t in m.graph.initializer}
done = 0
for n in m.graph.node:
    if n.op_type != "ConvInteger" or init[n.input[1]].data_type != onnx.TensorProto.INT8:
        continue
    for name in (n.input[1], n.input[3]):   # the weights and their zero point move up by 128 together
        if init[name].data_type == onnx.TensorProto.INT8:
            assert sum(name in x.input for x in m.graph.node) == 1
            init[name].CopyFrom(nh.from_array((nh.to_array(init[name]).astype(np.int16) + 128).astype(np.uint8), name))
    done += 1
if done:
    onnx.save(m, sys.argv[1])
print(sys.argv[1], done, "changed")
