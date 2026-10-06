"""throwaway: TAPIR backbone (ResNet + extra convs, L2-normalised) as a module; export to ONNX and pnnx/ncnn"""

import sys, torch

sys.path.insert(0, 'onnx')
sys.path.insert(0, 'tapnet')
import causal_wrap as cw


class BB(torch.nn.Module):
    def __init__(s, m):
        super().__init__()
        s.m = m

    def forward(s, x):  # x (1,3,H,W) in [-1,1]
        o = s.m.resnet_torch(x)
        lat = o['resnet_unit_3'].permute(0, 2, 3, 1)
        hi = o['resnet_unit_1'].permute(0, 2, 3, 1)
        lat = s.m.extra_convs(lat)
        lat = lat / torch.sqrt(torch.clamp((lat**2).sum(-1, keepdim=True), min=1e-12))
        hi = hi / torch.sqrt(torch.clamp((hi**2).sum(-1, keepdim=True), min=1e-12))
        return lat, hi


if __name__ == '__main__':
    torch.set_grad_enabled(False)
    H, W = int(sys.argv[1]), int(sys.argv[2])
    m = cw.load()
    bb = BB(m).eval()
    x = torch.rand(1, 3, H, W) * 2 - 1
    torch.onnx.export(
        bb,
        x,
        f'onnx/backbone_{H}x{W}.onnx',
        opset_version=17,
        dynamo=False,
        input_names=['x'],
        output_names=['lat', 'hi'],
    )
    tr = torch.jit.trace(bb, x)
    tr.save(f'ncnn/backbone_{H}x{W}.pt')
    print('ok', [t.shape for t in bb(x)])
