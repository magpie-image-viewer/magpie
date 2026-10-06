import sys, torch, time, numpy as np

sys.path.insert(0, 'onnx')
import causal_wrap as cw
import onnxruntime as ort

torch.set_grad_enabled(False)
nt = int(sys.argv[2])
torch.set_num_threads(nt)
H, W = [int(x) for x in sys.argv[1].split('x')]
rgb = np.load('frames/tern-flight-0807/rgb2.npy', mmap_mode='r')
import torch.nn.functional as F


def mk(i):
    x = torch.from_numpy(np.ascontiguousarray(rgb[i][600:1624, 1500:2524])).permute(2, 0, 1)[None].float()
    y = F.interpolate(x, size=(H, W), mode='bilinear', antialias=True)
    return y.permute(0, 2, 3, 1)[None] / 255 * 2 - 1


frs = [mk(i) for i in range(6)]
m = cw.load()
q = torch.tensor([[[0.0, H / 2, W / 2]]])
fq, fs, keys, res = cw.init(m, frs[0], q)
step = cw.Step(m, keys, res, len(res))
so = ort.SessionOptions()
so.intra_op_num_threads = nt
so.graph_optimization_level = getattr(ort.GraphOptimizationLevel, sys.argv[3])
sess = ort.InferenceSession(f'onnx/causal_{H}x{W}.onnx', so, providers=['CPUExecutionProvider'])
names = [i.name for i in sess.get_inputs()]
st_t = list(fs)
st_o = [s.numpy() for s in fs]
tt, to = [], []
for i, fr in enumerate(frs):
    with torch.no_grad():
        t0 = time.perf_counter()
        out = step(fr, *fq, *st_t)
        tt.append(time.perf_counter() - t0)
    st_t = list(out[3:])
    allv = [fr.numpy()] + [x.numpy() for x in fq] + st_o
    allm = ['frame'] + [f'q{i}' for i in range(len(fq))] + [f's{i}' for i in range(len(st_o))]
    feed = {n: v for n, v in zip(allm, allv) if n in names}
    t0 = time.perf_counter()
    o = sess.run(None, feed)
    to.append(time.perf_counter() - t0)
    st_o = o[3:]
    print(
        i,
        'track torch',
        out[0].flatten().numpy().round(2),
        'ort',
        o[0].flatten().round(2),
        'occ',
        out[1].flatten().item(),
        o[1].flatten()[0],
        'dist',
        out[2].flatten().item(),
        o[2].flatten()[0],
    )
print('torch ms/frame (steady)', 1000 * np.median(tt[1:]), 'ort cpu ms/frame', 1000 * np.median(to[1:]), 'threads', nt)
