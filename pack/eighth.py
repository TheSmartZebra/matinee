"""Lets the model that finds camera cuts calculate with 8-bit whole numbers: the same cuts for well under half the work.

eighth.py model.onnx cut_ranges.json   (after lighter.py, before half.py)

cut_ranges.json holds the smallest and largest number that went into and came out of every sum, over blocks from all over
three free films (Tears of Steel, Sintel, Night of the Living Dead), some with flashes added. Weights use 7 bits, which is
safe on processors without VNNI. What isn't a sum over pictures stays as it was."""
import json
import sys
from pathlib import Path

import numpy as np
import onnx
from onnxruntime.quantization import CalibrationMethod, QuantType
from onnxruntime.quantization.calibrate import TensorData, TensorsData
from onnxruntime.quantization.qdq_quantizer import QDQQuantizer

path, ranges = sys.argv[1], json.loads(Path(sys.argv[2]).read_text("utf8"))
m = onnx.load(path)
convs = [n for n in m.graph.node if n.op_type == "Conv"]
for n in convs:
    n.name = n.name or n.output[0]
missing = {x for n in convs for x in (n.input[0], n.output[0])} - set(ranges)
if missing:
    sys.exit(f"The model changed; measure the ranges again ({len(missing)} are missing).")
seen = TensorsData(CalibrationMethod.MinMax, {k: TensorData(lowest=np.float32(a), highest=np.float32(b)) for k, (a, b) in ranges.items()})
q = QDQQuantizer(m, per_channel=True, reduce_range=True, weight_qType=QuantType.QInt8, activation_qType=QuantType.QUInt8, tensors_range=seen,
                 nodes_to_quantize=[n.name for n in convs], nodes_to_exclude=[], op_types_to_quantize=["Conv"], extra_options={})
q.quantize_model()
q.model.save_model_to_file(path)
onnx.checker.check_model(path)
print(path, len(convs), "sums in 8 bits,", round(Path(path).stat().st_size / 1e6, 1), "MB")
