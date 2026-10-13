"""PROTOTYPE, not runtime code.

Same tower as 2026-10-14-nn-timing.py, built as an ONNX graph with the onnx helper (random weights, no PyTorch)
and run on onnxruntime's CPU provider, to estimate the runtime cost per frame with the inference engine the
viewer already ships for the detector. Threads: 1 and 4 (intra-op).
"""

import time
import numpy as np
import onnx
from onnx import helper, TensorProto, numpy_helper
import onnxruntime as ort

TOWER = [(2, 16, 1), (16, 24, 1), (24, 32, 2), (32, 32, 1), (32, 48, 2), (48, 48, 1), (48, 64, 2)]
HEAD = [(64, 32), (32, 3)]


def build(rng):
    nodes, inits = [], []
    x = 'x'
    for k, (i, o, s) in enumerate(TOWER):
        W = (rng.standard_normal((o, i, 3, 3)) * np.sqrt(2 / (i * 9))).astype(np.float32)
        inits += [numpy_helper.from_array(W, f'w{k}'), numpy_helper.from_array(np.zeros(o, np.float32), f'b{k}')]
        nodes.append(
            helper.make_node(
                'Conv', [x, f'w{k}', f'b{k}'], [f'c{k}'], kernel_shape=[3, 3], pads=[1, 1, 1, 1], strides=[s, s]
            )
        )
        nodes.append(helper.make_node('Relu', [f'c{k}'], [f'r{k}']))
        x = f'r{k}'
    for k, (i, o) in enumerate(HEAD):
        W = (rng.standard_normal((o, i, 1, 1)) * np.sqrt(2 / i)).astype(np.float32)
        inits += [numpy_helper.from_array(W, f'hw{k}'), numpy_helper.from_array(np.zeros(o, np.float32), f'hb{k}')]
        nodes.append(helper.make_node('Conv', [x, f'hw{k}', f'hb{k}'], [f'h{k}'], kernel_shape=[1, 1]))
        x = f'h{k}'
        if k < len(HEAD) - 1:
            nodes.append(helper.make_node('Relu', [x], [f'hr{k}']))
            x = f'hr{k}'
    g = helper.make_graph(
        nodes,
        'tower',
        [helper.make_tensor_value_info('x', TensorProto.FLOAT, [1, 2, None, None])],
        [helper.make_tensor_value_info(x, TensorProto.FLOAT, None)],
        inits,
    )
    m = helper.make_model(g, opset_imports=[helper.make_opsetid('', 17)])
    m.ir_version = 10
    return m.SerializeToString()


def main():
    rng = np.random.default_rng(0)
    model = build(rng)
    for th in (1, 4):
        so = ort.SessionOptions()
        so.intra_op_num_threads = th
        so.inter_op_num_threads = 1
        sess = ort.InferenceSession(model, so, providers=['CPUExecutionProvider'])
        for side in (240, 384):
            x = rng.standard_normal((1, 2, side, side)).astype(np.float32)
            sess.run(None, {'x': x})
            t = []
            for _ in range(10):
                t0 = time.perf_counter()
                sess.run(None, {'x': x})
                t.append(time.perf_counter() - t0)
            print(f'threads {th} side {side}: {np.median(t) * 1e3:.1f} ms')


if __name__ == '__main__':
    main()
