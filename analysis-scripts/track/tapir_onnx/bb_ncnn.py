import sys, time, numpy as np, torch

sys.path.insert(0, 'onnx')
sys.path.insert(0, 'tapnet')
import ncnn, backbone

torch.set_grad_enabled(False)
H, W = int(sys.argv[1]), int(sys.argv[2])
vk = sys.argv[3] == 'vk'
fp16 = len(sys.argv) > 4 and sys.argv[4] == 'fp16'
nt = int(sys.argv[5]) if len(sys.argv) > 5 else 4
import causal_wrap as cw

m = cw.load()
bb = backbone.BB(m).eval()
torch.manual_seed(0)
x = torch.rand(1, 3, H, W) * 2 - 1
ref = [t.numpy() for t in bb(x)]
net = ncnn.Net()
net.opt.use_vulkan_compute = vk
net.opt.num_threads = nt
net.opt.use_fp16_packed = net.opt.use_fp16_storage = net.opt.use_fp16_arithmetic = fp16
net.load_param(f'ncnn/backbone_{H}x{W}.ncnn.param')
net.load_model(f'ncnn/backbone_{H}x{W}.ncnn.bin')
ts = []
for i in range(6):
    t0 = time.perf_counter()
    ex = net.create_extractor()
    ex.input('in0', ncnn.Mat(x[0].numpy().copy()).clone())
    r0, o0 = ex.extract('out0')
    r1, o1 = ex.extract('out1')
    ts.append(time.perf_counter() - t0)
a0, a1 = np.array(o0), np.array(o1)
print('out shapes', a0.shape, a1.shape, 'ret', r0, r1)
for a, r, n in ((a0, ref[0], 'lat'), (a1, ref[1], 'hi')):
    a = a.reshape(r.shape) if a.size == r.size else a
    print(n, a.shape, r.shape, 'maxabs diff', np.abs(a - r).max(), 'ref maxabs', np.abs(r).max())
print(
    'ms per call (median steady)',
    1000 * np.median(ts[1:]),
    'first',
    1000 * ts[0],
    'vk',
    vk,
    'fp16',
    fp16,
    'threads',
    nt,
)
