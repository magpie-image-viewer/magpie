import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, os

sys.path.insert(0, f'{PATHS.REPO}/field')
import numpy as np, pandas as pd
from concurrent.futures import ProcessPoolExecutor
from auc_dev import auc


def runmax(a, k, axis, fn):
    """running max over window k (centred) via doubling"""
    r = k // 2
    n = a.shape[axis]
    pad = [(0, 0)] * 2
    pad[axis] = (r, r)
    p = np.pad(a, pad, mode='edge')
    cur, w = p, 1
    while w * 2 <= k:
        sh = cur.take(range(w, cur.shape[axis]), axis=axis)
        cur = fn(cur.take(range(0, cur.shape[axis] - w), axis=axis), sh)
        w *= 2
    if w < k:
        rem = k - w
        sh = cur.take(range(rem, cur.shape[axis]), axis=axis)
        cur = fn(cur.take(range(0, cur.shape[axis] - rem), axis=axis), sh)
    return cur.take(range(0, n), axis=axis)


def maxf(a, k):
    return runmax(runmax(a, k, 0, np.maximum), k, 1, np.maximum)


def minf(a, k):
    return runmax(runmax(a, k, 0, np.minimum), k, 1, np.minimum)


def boxmean(a, k):
    c = np.cumsum(np.cumsum(np.pad(a, ((k // 2 + 1, k // 2), (k // 2 + 1, k // 2)), mode='edge'), 0), 1)
    return (c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]) / (k * k)


def feats(a):
    i, box = a
    g = np.load(f'crops/{i}.npy').astype(np.float32)
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    H, W = g.shape
    x0, y0, x1, y1 = max(1, x0), max(1, y0), min(W - 1, x1), min(H - 1, y1)
    lap = np.zeros_like(g)
    lap[1:-1, 1:-1] = 4 * g[1:-1, 1:-1] - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]
    b = (slice(y0, y1), slice(x0, x1))
    y = g[b]
    L = lap[b]
    out = {}
    out['lapn'] = np.sqrt((L**2).mean()) / max(y.std(), 1)
    out['lapmean'] = np.sqrt((L**2).mean()) / max(y.mean(), 1)
    # noise floor: 10th pct of 16x16 block Laplacian RMS in the whole crop
    hb, wb = (H - 2) // 16, (W - 2) // 16
    blk = (lap[1 : 1 + hb * 16, 1 : 1 + wb * 16] ** 2).reshape(hb, 16, wb, 16).mean((1, 3))
    floor = np.quantile(blk, 0.1)
    out['noise'] = np.sqrt(floor)
    out['lapn_nc'] = np.sqrt(max((L**2).mean() - floor, 0)) / max(y.std(), 1)
    lv = boxmean(g, 7)
    lvar = np.maximum(boxmean(g * g, 7) - lv * lv, 0)
    out['lcn'] = ((L**2) / (lvar[b] + 25)).mean()
    out['lcn_nc'] = (np.maximum(L**2 - floor, 0) / (lvar[b] + 25)).mean()
    gx = np.zeros_like(g)
    gy = np.zeros_like(g)
    gx[:, 1:-1] = 0.5 * (g[:, 2:] - g[:, :-2])
    gy[1:-1, :] = 0.5 * (g[2:, :] - g[:-2, :])
    mag = np.sqrt(gx * gx + gy * gy)
    for k in (15, 21, 31):
        rng = maxf(g, k) - minf(g, k)
        for mr in (25, 40):
            m = rng[b] >= mr
            v = mag[b][m]
            if v.size < 30:
                out[f'es{k}_{mr}'] = np.nan
                continue
            thr = np.quantile(v, 0.9)
            s = m & (mag[b] >= thr)
            out[f'es{k}_{mr}'] = np.median(mag[b][s] / rng[b][s])
    # hf with noise correction: fine-scale energy minus noise share
    d1 = (g[:, 1:] - g[:, :-1]) ** 2
    out['std'] = y.std()
    return out


if __name__ == '__main__':
    s = pd.read_pickle('crops_meta.pkl')
    with ProcessPoolExecutor(12) as ex:
        F = list(ex.map(feats, list(zip(s.index, s.cbox)), chunksize=8))
    F = pd.DataFrame(F, index=s.index)
    s = s.join(F.add_prefix('v_'))
    s.to_pickle('crops_feats.pkl')
    a = s.err_box_dof.abs()
    for c in F.columns:
        for b in ('batch12', 'batch14'):
            m = s.batch == b
            print(
                f'{c:12s} {b} AUC {auc(np.log(s["v_" + c][m & (a <= 1)]), np.log(s["v_" + c][m & (a > 2)])):.3f}',
                end='   ',
            )
        print()
