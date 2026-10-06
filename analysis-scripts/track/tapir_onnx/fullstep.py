"""throwaway: pnnx conversion attempt of the whole causal step (256x256), then ncnn load. prints the exact failures"""

import sys, subprocess, torch

sys.path.insert(0, 'onnx')
sys.path.insert(0, 'tapnet')
import causal_wrap as cw

torch.set_grad_enabled(False)
torch.set_num_threads(4)
H = W = 256
m = cw.load()
fr = torch.rand(1, 1, H, W, 3) * 2 - 1
q = torch.tensor([[[0.0, H / 2, W / 2]]])
fq, fs, keys, res = cw.init(m, fr, q)
step = cw.Step(m, keys, res, len(res), (H, W))
args = (fr, *fq, *fs)
torch.jit.trace(step, args, check_trace=False).save('ncnn/step_256.pt')
shp = ','.join('[' + ','.join(str(d) for d in a.shape) + ']' for a in args)
r = subprocess.run(['venv/bin/pnnx', 'ncnn/step_256.pt', f'inputshape={shp}'], capture_output=True, text=True)
print('pnnx rc', r.returncode)
print(r.stdout[-1500:])
print(r.stderr[-1500:])
