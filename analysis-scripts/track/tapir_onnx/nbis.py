"""throwaway: pnnx -> ncnn check of a TAPIR sub-module. usage: bisect.py part H W"""

import sys, subprocess, time, numpy as np, torch

sys.path.insert(0, 'onnx')
sys.path.insert(0, 'tapnet')
import ncnn, causal_wrap as cw

torch.set_grad_enabled(False)
part, H, W = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
m = cw.load()


class P(torch.nn.Module):
    def __init__(s):
        super().__init__()
        s.m = m

    def forward(s, x):
        if part == 'raw':
            o = s.m.resnet_torch(x)
            l = o['resnet_unit_3'].permute(0, 2, 3, 1)
            return s.m.extra_convs(l).permute(0, 3, 1, 2), o['resnet_unit_1']
        if part == 'extra':
            return s.m.extra_convs({'resnet_unit_3': x})['resnet_unit_3'] if False else s.m.extra_convs(x)
        o = s.m.resnet_torch(x)
        if part == 'resnet':
            return o['resnet_unit_3'], o['resnet_unit_1']
        if part == 'extra':  # x is NHWC lat input here
            return s.m.extra_convs(x)


if part == 'extra':
    x = torch.randn(1, H, W, 256) * 0.5
    shp = f'[1,{H},{W},256]'
else:
    x = torch.rand(1, 3, H, W) * 2 - 1
    shp = f'[1,3,{H},{W}]'
mod = P().eval()
ref = mod(x)
ref = ref if isinstance(ref, tuple) else (ref,)
name = f'ncnn/{part}_{H}x{W}'
torch.jit.trace(mod, x).save(name + '.pt')
subprocess.run(['venv/bin/pnnx', name + '.pt', f'inputshape={shp}'], capture_output=True)
for vk in (False, True):
    net = ncnn.Net()
    net.opt.use_vulkan_compute = vk
    net.opt.num_threads = int(__import__('os').environ.get('NT', '4'))
    net.opt.use_fp16_packed = net.opt.use_fp16_storage = net.opt.use_fp16_arithmetic = False
    net.load_param(name + '.ncnn.param')
    net.load_model(name + '.ncnn.bin')
    ex = net.create_extractor()
    ex.input('in0', ncnn.Mat(x[0].numpy().copy()).clone())
    for i, r in enumerate(ref):
        _, o = ex.extract(f'out{i}')
        a = np.array(o)
        a = a.reshape(r.shape[1:]) if a.size == r[0].numel() else a
        d = np.abs(a - r[0].numpy()).max()
        print(
            part,
            'vk' if vk else 'cpu',
            f'out{i}',
            a.shape,
            tuple(r.shape),
            'maxdiff',
            d,
            'refmax',
            float(r.abs().max()),
        )
