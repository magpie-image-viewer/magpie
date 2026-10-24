"""THROWAWAY prototype code (research spike, branch sparrow-fallback-recal): one-shot ridge fit of the edge-path u_one on the frame's own
readings that also exist on fallback frames (no burst medians, no C, no x_E / ew_s which are the target's own measurement, no
fa_tile75 / fa_tiles which fallback frames structurally lack, no motion readings).

Rows: rated frames with an in-focus edge (the runtime condition), no motion cap, blur_px < 30, not a frame of the owner test folders
(same file name and AF box as a test frame). Target y = edge-path u_one minus l_lens (log2 sensor px; the lens term is added back after
the prediction, the floor log2 max(D_PIX, airy) is applied to the prediction as on the edge path). Fit: numpy ridge on standardised
inputs, rows with side <= SMALL px weighted W_SMALL, leave-one-scene-out (scene = folder/burst of the AF shoot: a burst is one subject
and one setting), ridge strength picked by the leave-one-scene-out error over LAMBDAS (a mild optimism, stated in the report).

usage: python fit.py OUT.json OUTDIR [OUTDIR ...]   (records.json in each)"""

import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
import testload as T  # noqa: E402

from field import merged  # noqa: E402

SMALL = 320.0  # px, side of a small box
W_SMALL = 3.0  # weight of a small-box row
LAMBDAS = (0.1, 1.0, 10.0, 100.0)  # ridge strengths tried
NAMES = (
    'log2 es_n50',
    'log2 fa_p',
    'tdf',
    'tdm',
    'raw_cut',
    'log2 box side',
    'Ln (noise term)',
    'log2 sn_ref',
    'lum_z2_log10',
    'lum_r2post',
    'log2 fa_hf',
)


def lg(v, eps=1e-4):
    return None if v is None or v <= 0 else math.log2(max(v, eps))


def inputs(r):
    """own-frame input vector of a record (None for a missing reading), in the order of NAMES"""
    f, x = r['feats'], r['extra']
    return [
        lg(f.get('es_n50')),
        lg(f.get('fa_p')),
        f.get('tdf'),
        f.get('tdm'),
        f.get('raw_cut'),
        lg(x.get('box_size')),
        r['L'],
        lg(f.get('sn_ref')),
        f.get('lum_z2_log10'),
        f.get('lum_r2post'),
        lg(x.get('fa_hf')),
    ]


def iso_band(iso):
    return '<1600' if iso < 1600 else ('1600-5000' if iso <= 5000 else ('>=6400' if iso >= 6400 else '5000-6400'))


def size_bin(s):
    return '<=160' if s <= 160 else ('161-320' if s <= 320 else ('321-640' if s <= 640 else '>640'))


def load_rows(outs):
    test_keys = {(r['key'].split('/')[-1], r['extra'].get('af_boxes')) for r in T.load()}
    rows = []
    for o in outs:
        for r in json.load(open(os.path.join(o, 'records.json'))):
            r['src'] = os.path.basename(o.rstrip('/'))
            rows.append(r)
    sel, drop = [], 0
    for r in rows:
        if not r['rated'] or not r['has_edge'] or r['motion']:
            continue
        bp = r['feats'].get('blur_px')
        if bp is not None and bp >= 30:
            continue
        if (r['key'].split('/')[-1], r['extra'].get('af_boxes')) in test_keys:
            drop += 1
            continue
        if r['extra'].get('box_size') is None or r['extra'].get('iso') is None:
            continue
        r['y'] = math.log2(max(merged.D_PIX, r['airy'], r['s_eff'])) + r['l_lens']
        sel.append(r)
    print(len(rows), 'frames', len(sel), 'fit rows;', drop, 'rows dropped as test-frame twins')
    return sel


def design(rs, med=None):
    X = np.array([[np.nan if v is None else v for v in inputs(r)] for r in rs], float)
    if med is None:
        med = np.nanmedian(X, axis=0)
    miss = np.isnan(X)
    X = np.where(miss, med, X)
    return X, med


def ridge(X, y, w, lam):
    mu = np.average(X, axis=0, weights=w)
    sd = np.sqrt(np.average((X - mu) ** 2, axis=0, weights=w)) + 1e-9
    Z = (X - mu) / sd
    ym = np.average(y, weights=w)
    A = Z.T @ (Z * w[:, None]) + lam * np.eye(Z.shape[1]) * w.sum() / len(w)
    b = np.linalg.solve(A, Z.T @ (w * (y - ym)))
    return b / sd, ym - (b / sd) @ mu  # coef per raw input unit, intercept


def pred(X, coef, ic, airy, ll):
    """u_one of the fallback: floor-applied ridge prediction plus the lens term"""
    p = X @ coef + ic
    return np.log2(np.maximum(np.maximum(2.0**p, merged.D_PIX), airy)) + ll


def stats(res, w=None):
    return float(np.sqrt(np.mean(res**2))), float(np.mean(res))


def main():
    out = sys.argv[1]
    rs = load_rows(sys.argv[2:])
    y = np.array([r['y'] for r in rs])
    ll = np.array([r['l_lens'] for r in rs])
    airy = np.array([r['airy'] for r in rs])
    side = np.array([r['extra']['box_size'] for r in rs], float)
    iso = np.array([r['extra']['iso'] for r in rs], float)
    usb = np.array([r['u_sb'] for r in rs])
    scene = np.array([f'{r["src"]}/{r["extra"].get("burst")}' for r in rs])
    w = np.where(side <= SMALL, W_SMALL, 1.0)
    X, med = design(rs)
    print('fit rows by ISO band x size bin')
    bands = ['<1600', '1600-5000', '5000-6400', '>=6400']
    bins = ['<=160', '161-320', '321-640', '>640']
    print('%10s' % '', *['%9s' % b for b in bins], '%9s' % 'all')
    for bd in bands:
        m = np.array([iso_band(i) == bd for i in iso])
        print(
            '%10s' % bd,
            *['%9d' % int((m & np.array([size_bin(s) == b for s in side])).sum()) for b in bins],
            '%9d' % m.sum(),
        )
    print('scenes', len(set(scene)))
    best = None
    for lam in LAMBDAS:
        p = np.zeros(len(y))
        for sc in set(scene):
            te = scene == sc
            coef, ic = ridge(X[~te], (y - ll)[~te], w[~te], lam)
            p[te] = pred(X[te], coef, ic, airy[te], ll[te])
        sd, bias = stats(y - p)
        print(f'lambda {lam:7.1f}: held-out rmse {sd:.3f} bias {bias:+.3f}')
        if best is None or sd < best[0]:
            best = (sd, lam, p)
    # null model: the leave-one-scene-out weighted mean of the target (what the ridge must beat to carry any information)
    p0 = np.zeros(len(y))
    for sc in set(scene):
        te = scene == sc
        p0[te] = np.average((y - ll)[~te], weights=w[~te]) + ll[te]
        p0[te] = np.log2(np.maximum(np.maximum(2.0 ** (p0[te] - ll[te]), merged.D_PIX), airy[te])) + ll[te]
    print(f'target sd {np.std(y):.3f}; constant (leave-one-scene-out mean) rmse/bias {stats(y - p0)}')
    print(
        'rows at the floor log2 max(D_PIX, airy)+l_lens: %.1f %%'
        % (100 * np.mean(y <= np.log2(np.maximum(merged.D_PIX, airy)) + ll + 1e-9))
    )
    sd, lam, p = best
    print(f'chosen lambda {lam}; baseline u_sb rmse/bias {stats(y - usb)}  new {stats(y - p)} (all rows, unweighted)')
    print('per band/size: n | u_sb rmse bias | new rmse bias')
    for bd in bands:
        for b in bins:
            m = np.array([iso_band(i) == bd and size_bin(s) == b for i, s in zip(iso, side)])
            if m.sum() < 5:
                continue
            print(
                f'{bd:10s} {b:8s} {int(m.sum()):5d} | %.3f %+.3f | %.3f %+.3f'
                % (*stats((y - usb)[m]), *stats((y - p)[m]))
            )
    sm = side <= SMALL
    print('small boxes (<=320):', int(sm.sum()), 'u_sb', stats((y - usb)[sm]), 'new', stats((y - p)[sm]))
    # bootstrap over scenes of the rmse difference (new minus u_sb), paired
    ids = sorted(set(scene))
    rng = np.random.default_rng(1)
    d = []
    for _ in range(1000):
        pick = rng.choice(len(ids), len(ids))
        m = np.concatenate([np.where(scene == ids[k])[0] for k in pick])
        d.append(stats((y - p)[m])[0] - stats((y - usb)[m])[0])
    print(
        'rmse new - u_sb, scene bootstrap 95%% CI: %.3f [%.3f, %.3f]'
        % (stats(y - p)[0] - stats(y - usb)[0], *np.percentile(d, [2.5, 97.5]))
    )
    coef, ic = ridge(X, y - ll, w, lam)
    print('final coefficients (per raw input unit), intercept %.4f; medians used for a missing reading' % ic)
    for n, c, m_ in zip(NAMES, coef, med):
        print(f'  {n:18s} {c:+.4f}   median {m_:.3f}')
    json.dump(dict(names=NAMES, coef=coef.tolist(), intercept=float(ic), median=med.tolist(), lam=lam), open(out, 'w'))


if __name__ == '__main__':
    main()
