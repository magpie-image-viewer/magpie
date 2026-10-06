"""throwaway: per-frame step of the causal BootsTAPIR as a flat-tensor module (for ONNX export / ncnn)"""

import os, sys, torch

sys.path.insert(0, os.environ['TAPNET_DIR'])
from tapnet.torch import tapir_model


def load():
    m = tapir_model.TAPIR(pyramid_level=1, use_casual_conv=True)
    m.load_state_dict(
        torch.load(os.path.join(os.environ['TAPIR_CKPT'], 'causal_bootstapir_checkpoint.pt'), map_location='cpu')
    )
    return m.eval()


def init(m, frame0, q):
    """-> (flat query tensors list, flat state list, state keys) for frame0 (1,1,H,W,3) in [-1,1], q (1,N,3) t y x"""
    g = m.get_feature_grids(frame0, is_training=False)
    qf = m.get_query_features(frame0, is_training=False, query_points=q, feature_grids=g)
    st = m.construct_initial_causal_state(q.shape[1], len(qf.resolutions) - 1)
    keys = [sorted(d.keys()) for d in st]
    flat_q = list(qf.lowres) + list(qf.hires)
    flat_s = [d[k] for d, ks in zip(st, keys) for k in ks]
    return flat_q, flat_s, keys, qf.resolutions


class Step(torch.nn.Module):
    def __init__(self, m, keys, res, nlow, hw=None):
        super().__init__()
        self.m, self.keys, self.res, self.nl, self.hw = m, keys, res, nlow, hw

    def forward(self, frame, *flat):
        from tapnet.torch.tapir_model import QueryFeatures

        nq = 2 * self.nl
        low, hi = tuple(flat[: self.nl]), tuple(flat[self.nl : nq])
        qf = QueryFeatures(low, hi, tuple(self.res))
        s = flat[nq:]
        ctx, i = [], 0
        for ks in self.keys:
            ctx.append({k: s[i + j] for j, k in enumerate(ks)})
            i += len(ks)
        g = self.m.get_feature_grids(frame, is_training=False)
        t = self.m.estimate_trajectories(
            self.hw or frame.shape[-3:-1],
            is_training=False,
            feature_grids=g,
            query_features=qf,
            query_points_in_video=None,
            query_chunk_size=64,
            causal_context=ctx,
            get_causal_context=True,
        )
        out = [t['tracks'][-1], t['occlusion'][-1], t['expected_dist'][-1]]
        for d, ks in zip(t['causal_context'], self.keys):
            out += [d[k] for k in ks]
        return tuple(out)
