"""throwaway: ORT WebGPU vs CPU on an exported onnx. usage: wgpu.py model.onnx [runs]"""

import sys, time, numpy as np, onnxruntime as ort

f = sys.argv[1]
n = int(sys.argv[2]) if len(sys.argv) > 2 else 10


def sess(p):
    so = ort.SessionOptions()
    so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_DISABLE_ALL
    return ort.InferenceSession(f, so, providers=p)


cpu = sess(['CPUExecutionProvider'])
try:
    gpu = sess(['WebGpuExecutionProvider', 'CPUExecutionProvider'])
except Exception as e:
    print('SESSION ERROR', type(e).__name__, str(e)[:600])
    sys.exit(1)
print('providers', gpu.get_providers())
rng = np.random.default_rng(0)
feed = {}
for i in cpu.get_inputs():
    sh = [d if isinstance(d, int) else 1 for d in i.shape]
    feed[i.name] = (rng.standard_normal(sh) * 0.3).astype(np.float32) if 'float' in i.type else np.zeros(sh, np.int64)
a = cpu.run(None, feed)
try:
    b = gpu.run(None, feed)
except Exception as e:
    print('RUN ERROR', type(e).__name__, str(e)[:800])
    sys.exit(1)
for k, (x, y) in enumerate(zip(a, b)):
    print(
        'out',
        k,
        x.shape,
        'maxdiff',
        float(np.nanmax(np.abs(x - y))),
        'nan',
        bool(np.isnan(y).any()),
        'refmax',
        float(np.abs(x).max()),
    )
for name, s in (('cpu', cpu), ('webgpu', gpu)):
    s.run(None, feed)
    t = time.perf_counter()
    for _ in range(n):
        s.run(None, feed)
    print(name, f'{(time.perf_counter() - t) * 1000 / n:.1f} ms/call')
