# THROWAWAY (nn run 2 eval): onnxruntime CPU timing of model.onnx per crop (time.perf_counter, median of 30 after 5 warm-ups)
import time, numpy as np, onnxruntime as ort, sys

m = sys.argv[1]
for thr in (1, 8):
    so = ort.SessionOptions()
    so.intra_op_num_threads = thr
    so.inter_op_num_threads = 1
    s = ort.InferenceSession(m, so, providers=['CPUExecutionProvider'])
    for side in (256, 480, 768):
        p = (side + 64) // 2
        x = np.random.default_rng(0).standard_normal((1, 2, p, p)).astype(np.float32)
        for _ in range(5):
            s.run(None, {'x': x})
        t = []
        for _ in range(30):
            a = time.perf_counter()
            s.run(None, {'x': x})
            t.append(time.perf_counter() - a)
        print(
            f'threads {thr} side {side} plane {p}x{p}: median {np.median(t) * 1e3:.1f} ms, min {min(t) * 1e3:.1f}, max {max(t) * 1e3:.1f}'
        )
