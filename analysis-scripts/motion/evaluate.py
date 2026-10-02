# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research code (motion spike). Run every motion estimator on every consecutive frame pair of the
bursts (cached 1/4 grey frames), split each field into background and residual clusters, and store the raw per-pair
results as results.pkl in the scratch folder. Usage: python evaluate.py <scratch>
Methods: global (track.bg_shift only), bpc (global + block-wise phase correlation), dis4 / dis8 / dis16 (OpenCV DIS
medium on 1/4, 1/8, 1/16-reduced frames from the 1/4 grey), disf8 (DIS ultrafast, 1/8), fb8 (Farneback 1/8).
Split: 'med' (mode of vectors) and 'aff' (RANSAC affine) with tau = TAU px at 1/4 scale."""

import os, sys, json, pickle, time
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import motionlib as M

TAU = 2.5  # inlier distance of the background model, px at 1/4 scale (10 full-size px)
MIN_CELLS = 4  # smallest residual cluster, grid cells of 32 px at 1/4 scale
S = sys.argv[1]
META = json.load(open(os.path.join(S, 'burst_meta.json')))
METHODS = {
    'bpc': lambda a, b: M.block_pc_init(a, b)[:6],
    'dis4': lambda a, b: M.flow_dis(a, b, 1, 'medium'),
    'dis8': lambda a, b: M.flow_dis(a, b, 2, 'medium'),
    'dis16': lambda a, b: M.flow_dis(a, b, 4, 'medium'),
    'disf8': lambda a, b: M.flow_dis(a, b, 2, 'fast'),
    'fb8': lambda a, b: M.flow_farneback(a, b, 2),
}
res = {}
for key in META:
    g = np.load(os.path.join(S, f'frames_{key}.npz'))['g']
    pairs = []
    for i in range(len(g) - 1):
        a, b = g[i], g[i + 1]
        rec = dict(i=i)
        for r in range(2):  # repeat: the second timing is the one kept
            gx, gy, gs, gms = M.bg_shift_full(a, b)
        rec['global'] = dict(bg=(gx / M.QS, gy / M.QS), strength=gs, ms=gms)
        for name, fn in METHODS.items():
            out = fn(a, b)
            ms_est = out[-1]
            X, Y, vx, vy = out[:4]
            wt = out[4] if name == 'bpc' else None
            ent = dict(ms=ms_est, X=X, Y=Y, vx=vx, vy=vy, wt=wt)
            for sm, kw in (('med', dict(model='median')), ('aff', dict(model='affine'))):
                t = time.perf_counter()
                sp = M.split(X, Y, vx, vy, wt, tau=TAU, **kw)
                if sp is None:
                    ent[sm] = None
                    continue
                cl = M.clusters(X, Y, sp, TAU, MIN_CELLS)
                cl = [
                    c
                    for c in cl
                    if (c['box'][2] - c['box'][0]) * (c['box'][3] - c['box'][1]) < 0.4 * a.shape[0] * a.shape[1]
                ]
                ent[sm] = dict(
                    bg=sp['bg'],
                    share=sp['share'],
                    clusters=cl,
                    ms=1e3 * (time.perf_counter() - t),
                    inl=sp['inl'],
                    ok=sp['ok'],
                )
            rec[name] = ent
        sp, X, Y, vx, vy, ms = M.mh_split(a, b)
        t = time.perf_counter()
        cl = M.clusters(X, Y, sp, TAU, 6, step=24.0)
        cl = [
            c for c in cl if (c['box'][2] - c['box'][0]) * (c['box'][3] - c['box'][1]) < 0.4 * a.shape[0] * a.shape[1]
        ]
        # 'mh' has no median/affine split: both entries hold the same result
        ent = dict(ms=ms, X=X, Y=Y, vx=vx, vy=vy, wt=None)
        ent['med'] = ent['aff'] = dict(
            bg=sp['bg'], share=sp['share'], clusters=cl, ms=1e3 * (time.perf_counter() - t), inl=sp['inl'], ok=sp['ok']
        )
        rec['mh'] = ent
        pairs.append(rec)
    res[key] = pairs
    print(key, len(pairs), 'pairs done', flush=True)
pickle.dump(res, open(os.path.join(S, 'results.pkl'), 'wb'))
