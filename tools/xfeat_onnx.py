# SPDX-License-Identifier: GPL-3.0-or-later
"""Build xfeat.onnx from the official XFeat weights, without torch (used by launch.py --get-models; never imported
at runtime).

XFeat ("XFeat: Accelerated Features for Lightweight Image Matching", Potje et al., CVPR 2024; Apache-2.0,
https://github.com/verlab/accelerated_features) is the keypoint and descriptor network behind the Point Tracker's seed
matches (field/pointtrack.py). The authors publish xfeat.pt, a PyTorch checkpoint (a zip of a pickled state dict).
This script reads it with the standard library and numpy, writes the same network as an ONNX graph with the `onnx`
package, and checks the graph on a synthetic image with onnxruntime. The graph is the backbone plus the heatmap and
the 5 x 5 non-maximum-suppression mask of XFeat.detectAndCompute (detection threshold 0.05), for any input size that
is a multiple of 32:

  input   x     (1, 1, H, W) float32, a grey image (any scale: the first layer is an instance norm)
  outputs M1    (1, 64, H/8, W/8)  L2-normalised dense descriptors
          K1h   (1, 1, H, W)       keypoint heatmap (softmax over the 64 cells of each 8 x 8 block)
          H1    (1, 1, H/8, W/8)   reliability map
          mask  (1, 1, H, W)       uint8, 1 at the 5 x 5 local maxima of K1h above 0.05

The sparse step (score = K1h x bilinear H1, top-k, bicubic descriptor sampling) stays in numpy in field/pointtrack.py.
Usage: python tools/xfeat_onnx.py <xfeat.pt> <out.onnx> [--check]"""

import argparse
import collections
import pickle
import sys
import zipfile

import numpy as np

NMS_T = 0.05  # XFeat's detection threshold
EPS_IN = 1e-5  # InstanceNorm2d eps
EPS_BN = 1e-5  # BatchNorm2d eps

# (state dict prefix, in channels, out channels, kernel, stride, padding) of every BasicLayer: conv, BN (no affine), ReLU
BLOCKS = {
    'block1': [(1, 4, 3, 1, 1), (4, 8, 3, 2, 1), (8, 8, 3, 1, 1), (8, 24, 3, 2, 1)],
    'block2': [(24, 24, 3, 1, 1), (24, 24, 3, 1, 1)],
    'block3': [(24, 64, 3, 2, 1), (64, 64, 3, 1, 1), (64, 64, 1, 1, 0)],
    'block4': [(64, 64, 3, 2, 1), (64, 64, 3, 1, 1), (64, 64, 3, 1, 1)],
    'block5': [(64, 128, 3, 2, 1), (128, 128, 3, 1, 1), (128, 128, 3, 1, 1), (128, 64, 1, 1, 0)],
}
_DT = {'FloatStorage': np.float32, 'DoubleStorage': np.float64, 'HalfStorage': np.float16, 'LongStorage': np.int64}


class _Storage:
    def __init__(self, dtype):
        self.dtype = dtype


def _rebuild(storage, offset, size, stride, *_):
    """torch._utils._rebuild_tensor_v2: a strided view of the storage as a numpy array"""
    isz = np.dtype(storage.dtype).itemsize
    a = np.lib.stride_tricks.as_strided(
        storage.arr[offset:], shape=tuple(size), strides=tuple(s * isz for s in stride), writeable=False
    )
    return np.array(a)


class _Reader(pickle.Unpickler):
    def __init__(self, f, zf, base):
        super().__init__(f)
        self.zf, self.base = zf, base

    def find_class(self, module, name):
        if (module, name) == ('collections', 'OrderedDict'):
            return collections.OrderedDict
        if name == '_rebuild_tensor_v2':
            return _rebuild
        if module == 'torch' and name in _DT:
            return lambda: _Storage(_DT[name])
        raise pickle.UnpicklingError(f'unexpected {module}.{name} in the checkpoint')

    def persistent_load(self, pid):
        kind, stype, key = pid[0], pid[1], pid[2]
        if kind != 'storage':
            raise pickle.UnpicklingError(f'unexpected persistent id {kind!r}')
        st = stype()
        st.arr = np.frombuffer(self.zf.read(f'{self.base}/data/{key}'), st.dtype)
        return st


def read_state(path):
    """-> {name: numpy array} of the state dict of a PyTorch zip checkpoint (no torch needed)"""
    with zipfile.ZipFile(path) as zf:
        pk = next(n for n in zf.namelist() if n.endswith('/data.pkl'))
        base = pk[: -len('/data.pkl')]
        with zf.open(pk) as f:
            return dict(_Reader(f, zf, base).load())


def build(sd):
    """-> the onnx ModelProto of the network from the state dict sd"""
    import onnx
    from onnx import TensorProto as T
    from onnx import helper as h
    from onnx import numpy_helper as nh

    nodes, inits = [], []
    cnt = [0]

    def name(p):
        cnt[0] += 1
        return f'{p}{cnt[0]}'

    def init(arr, p='w'):
        n = name(p)
        inits.append(nh.from_array(np.ascontiguousarray(arr), n))
        return n

    def node(op, ins, n_out=1, **kw):
        outs = [name(op.lower()) for _ in range(n_out)]
        nodes.append(h.make_node(op, ins, outs, **kw))
        return outs[0] if n_out == 1 else outs

    def conv(x, key, k, s, p, bias=True):
        w = sd[key + '.weight'].astype(np.float32)
        ins = [x, init(w)]
        if bias:
            ins.append(init(sd[key + '.bias'].astype(np.float32), 'b'))
        return node('Conv', ins, kernel_shape=[k, k], strides=[s, s], pads=[p] * 4)

    def layer(x, key, k, s, p):  # BasicLayer: Conv2d (no bias), BatchNorm2d (no affine), ReLU
        y = conv(x, key + '.layer.0', k, s, p, bias=False)
        c = sd[key + '.layer.1.running_mean'].shape[0]
        y = node(
            'BatchNormalization',
            [
                y,
                init(np.ones(c, np.float32)),
                init(np.zeros(c, np.float32)),
                init(sd[key + '.layer.1.running_mean'].astype(np.float32)),
                init(sd[key + '.layer.1.running_var'].astype(np.float32)),
            ],
            epsilon=EPS_BN,
        )
        return node('Relu', [y])

    def seq(x, pre, spec):
        for i, (_, _, k, s, p) in enumerate(spec):
            x = layer(x, f'{pre}.{i}', k, s, p)
        return x

    def hw(x):  # the spatial size (H, W) of x as an int64 vector
        return node('Slice', [node('Shape', [x]), init(np.array([2], np.int64)), init(np.array([4], np.int64))])

    x = 'x'
    x = node('InstanceNormalization', [x, init(np.ones(1, np.float32)), init(np.zeros(1, np.float32))], epsilon=EPS_IN)
    x1 = seq(x, 'block1', BLOCKS['block1'])
    sk = node('AveragePool', [x], kernel_shape=[4, 4], strides=[4, 4])
    sk = conv(sk, 'skip1.1', 1, 1, 0)
    x2 = seq(node('Add', [x1, sk]), 'block2', BLOCKS['block2'])
    x3 = seq(x2, 'block3', BLOCKS['block3'])
    x4 = seq(x3, 'block4', BLOCKS['block4'])
    x5 = seq(x4, 'block5', BLOCKS['block5'])
    size3 = node('Concat', [init(np.array([1, 64], np.int64)), hw(x3)], axis=0)

    def up(t):  # F.interpolate(t, size of x3, mode='bilinear') (align_corners False)
        return node(
            'Resize',
            [t, '', '', size3],
            mode='linear',
            coordinate_transformation_mode='half_pixel',
        )

    f = node('Add', [node('Add', [x3, up(x4)]), up(x5)])
    f = seq(f, 'block_fusion', [(64, 64, 3, 1, 1), (64, 64, 3, 1, 1)])
    feats = conv(f, 'block_fusion.2', 1, 1, 0)
    hm = layer(feats, 'heatmap_head.0', 1, 1, 0)
    hm = layer(hm, 'heatmap_head.1', 1, 1, 0)
    H1 = node('Sigmoid', [conv(hm, 'heatmap_head.2', 1, 1, 0)])
    u = node('SpaceToDepth', [x], blocksize=8)  # pixel_unshuffle(x, 8); one channel: the same order as unfold
    kp = u
    for i in range(3):
        kp = layer(kp, f'keypoint_head.{i}', 1, 1, 0)
    kp = conv(kp, 'keypoint_head.3', 1, 1, 0)  # (1, 65, h, w) logits
    # M1 = F.normalize(feats, dim=1)
    nrm = node('ReduceL2', [feats], axes=[1], keepdims=1)
    M1 = node('Div', [feats, node('Max', [nrm, init(np.array(1e-12, np.float32))])])
    # K1h: softmax over the 65 channels, the first 64 laid out as 8 x 8 blocks
    s = node(
        'Slice',
        [
            node('Softmax', [kp], axis=1),
            init(np.array([0], np.int64)),
            init(np.array([64], np.int64)),
            init(np.array([1], np.int64)),
        ],
    )
    hh = hw(kp)  # (h, w)
    # (1, 64, h, w) -> (1, h, w, 64) -> (1, h, w, 8, 8) -> (1, h, 8, w, 8) -> (1, 1, 8 h, 8 w)
    s = node('Transpose', [s], perm=[0, 2, 3, 1])
    sh5 = node('Concat', [init(np.array([1], np.int64)), hh, init(np.array([8, 8], np.int64))], axis=0)
    s = node('Reshape', [s, sh5])
    s = node('Transpose', [s], perm=[0, 1, 3, 2, 4])
    full = node(
        'Concat', [init(np.array([1, 1], np.int64)), node('Mul', [hh, init(np.array([8, 8], np.int64))])], axis=0
    )
    K1h = node('Reshape', [s, full])
    lm = node('MaxPool', [K1h], kernel_shape=[5, 5], strides=[1, 1], pads=[2, 2, 2, 2])
    eq = node('Equal', [K1h, lm])
    gt = node('Greater', [K1h, init(np.array(NMS_T, np.float32))])
    mask = node('Cast', [node('And', [eq, gt])], to=T.UINT8)
    outs = [(M1, 'M1'), (K1h, 'K1h'), (H1, 'H1'), (mask, 'mask')]
    for src, nm in outs:
        nodes.append(h.make_node('Identity', [src], [nm]))
    g = h.make_graph(
        nodes,
        'xfeat',
        [h.make_tensor_value_info('x', T.FLOAT, [1, 1, 'h', 'w'])],
        [
            h.make_tensor_value_info('M1', T.FLOAT, [1, 64, None, None]),
            h.make_tensor_value_info('K1h', T.FLOAT, [1, 1, 'h', 'w']),
            h.make_tensor_value_info('H1', T.FLOAT, [1, 1, None, None]),
            h.make_tensor_value_info('mask', T.UINT8, [1, 1, 'h', 'w']),
        ],
        inits,
    )
    m = h.make_model(g, opset_imports=[h.make_opsetid('', 17)], producer_name='magpie-xfeat-onnx')
    m.ir_version = 8
    onnx.checker.check_model(m)
    return m


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('pt', help='the official xfeat.pt')
    ap.add_argument('out', help='the ONNX file to write')
    ap.add_argument('--check', action='store_true', help='run the graph on a synthetic image (onnxruntime)')
    a = ap.parse_args()
    sd = read_state(a.pt)
    m = build(sd)
    with open(a.out, 'wb') as f:
        f.write(m.SerializeToString())
    if a.check:
        import onnxruntime as ort

        s = ort.InferenceSession(a.out, providers=['CPUExecutionProvider'])
        rng = np.random.default_rng(1)
        g = np.clip(np.cumsum(rng.normal(size=(256, 384)), axis=1) * 8 + 128, 0, 255).astype(np.float32)
        M1, K1h, H1, mask = s.run(None, {'x': g[None, None]})
        if M1.shape != (1, 64, 32, 48) or K1h.shape != (1, 1, 256, 384) or not mask.any():
            sys.exit('xfeat.onnx check failed: unexpected outputs')
    print(f'wrote {a.out} ({len(m.graph.node)} nodes)')


if __name__ == '__main__':
    main()
