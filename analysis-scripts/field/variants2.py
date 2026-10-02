import sys, os, time
import numpy as np, pandas as pd
from concurrent.futures import ProcessPoolExecutor
from auc_dev import auc
from variants import maxf, minf


def es_feats(g, b, k=21, mr_abs=40, mr_rel=None, top=0.1):
    gx = np.zeros_like(g)
    gy = np.zeros_like(g)
    gx[:, 1:-1] = 0.5 * (g[:, 2:] - g[:, :-2])
    gy[1:-1, :] = 0.5 * (g[2:, :] - g[:-2, :])
    mag = np.hypot(gx, gy)
    rng = maxf(g, k) - minf(g, k)
    yb = g[b]
    mr = mr_abs
    if mr_rel is not None:
        p1, p99 = np.percentile(yb, (1, 99))
        mr = max(15, mr_rel * (p99 - p1))
    m = rng[b] >= mr
    v = mag[b][m]
    if v.size < 30:
        return np.nan, [np.nan] * 4, 0
    thr = np.quantile(v, 1 - top)
    s = m & (mag[b] >= thr)
    ratio = mag[b][s] / rng[b][s]
    ang = np.degrees(np.arctan2(gy[b][s], gx[b][s])) % 180  # gradient direction
    bins = ((ang + 22.5) // 45).astype(int) % 4  # 0: grad along x (vertical edge), 1: 45, 2: 90, 3: 135
    per = [float(np.median(ratio[bins == j])) if (bins == j).sum() >= 15 else np.nan for j in range(4)]
    return float(np.median(ratio)), per, int(s.sum())


def feats(a):
    i, box = a
    g = np.load(f'crops/{i}.npy').astype(np.float32)
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    H, W = g.shape
    x0, y0, x1, y1 = max(1, x0), max(1, y0), min(W - 1, x1), min(H - 1, y1)
    b = (slice(y0, y1), slice(x0, x1))
    out = {}
    t0 = time.perf_counter()
    e, per, n = es_feats(g, b)
    out['t'] = time.perf_counter() - t0
    out['es'] = e
    out['n'] = n
    for j in range(4):
        out[f'es_d{j}'] = per[j]
    out['es_rel35'] = es_feats(g, b, mr_rel=0.35)[0]
    out['es_rel25'] = es_feats(g, b, mr_rel=0.25)[0]
    out['es_top05'] = es_feats(g, b, top=0.05)[0]
    out['es_top20'] = es_feats(g, b, top=0.2)[0]
    out['es_mr60'] = es_feats(g, b, mr_abs=60)[0]
    return out


if __name__ == '__main__':
    s = pd.read_pickle('crops_meta.pkl')
    with ProcessPoolExecutor(12) as ex:
        F = pd.DataFrame(list(ex.map(feats, list(zip(s.index, s.cbox)), chunksize=8)), index=s.index)
    s = s.join(F.add_prefix('w_'))
    s.to_pickle('crops_feats2.pkl')
    a = s.err_box_dof.abs()
    print('es time ms median', F.t.median() * 1000)
    for c in [c for c in F.columns if c.startswith('es') and '_d' not in c]:
        print(
            f'{c:10s}',
            '  '.join(
                f"{b} {auc(s['w_' + c][(s.batch == b) & (a <= 1)], s['w_' + c][(s.batch == b) & (a > 2)]):.3f} nan {s['w_' + c][s.batch == b].isna().mean():.3f}"
                for b in ('batch12', 'batch14')
            ),
        )
    d = s[[f'w_es_d{j}' for j in range(4)]]
    s['mb'] = 1 - d.min(1) / d.max(1)
    print('direction-es anisotropy (screen, no motion) median by bin:')
    print(s.groupby(pd.cut(a, [0, 1, 2, 3, 100]).astype(str)).mb.describe().round(3))
