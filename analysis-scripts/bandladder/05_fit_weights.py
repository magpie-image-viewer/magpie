# THROWAWAY analysis code (Band Ladder runtime wiring, 2026-10-14). Not runtime. numpy only.
"""Joint offset-logistic fit of the Registered Green Detail weight and the Band Ladder weight on set P (HUMAN Pair Rating
picks: label D_px of r1-weights/frames_u.csv through analysis-scripts/nn/ladder.py, 377 frames, 40 bursts, 353 registered).
Protocol of notes/2026-10-15-registered-green-detail-spec.md 3.1: target D < 3.02 px, the merged11 logit as a fixed offset,
features standardised, ridge 1 on the slopes (intercept free, left out of the term), Newton. Features: x_rel (runtime
burst_term on the Green Detail of the registered crop, row noise line) and bl_term = clip(bl_rel / 5, BL_MIN, BL_MAX)
(bandladder.burst_scores, pooled burst noise line). Metrics: pair accuracy (ladder.pacc, pairs with |du| > 0.28) of
merged11, merged11 + RGD (fixed 2.19, the current mg_p), and the LOBO (leave-one-burst-out) fits; paired differences with a
burst-bootstrap 95 % CI. Needs P_bl.csv from 04_p_features.py. Writes nothing but stdout.
Usage: python 05_fit_weights.py [bl_min bl_max]
"""

import csv
import importlib.util
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)
DATA = os.environ['MAGPIE_DATA']
SCR = os.path.join(DATA, '_scratch')
from field import bandladder, regdetail  # noqa: E402

spec = importlib.util.spec_from_file_location('ladder', os.path.join(REPO, 'analysis-scripts', 'nn', 'ladder.py'))
lad = importlib.util.module_from_spec(spec)
sys.modules['ladder'] = lad
spec.loader.exec_module(lad)

SCALE = 5.0  # bl_term = bl_rel / SCALE: bl_rel sums five octaves, so bl_rel / 5 is the mean octave log


def fit(X, y, off, lam=1.0, iters=80):
    """Newton for logistic(off + c + X w) with ridge lam on w; X (n, k) standardised -> (c, w)"""
    n, k = X.shape
    A = np.c_[np.ones(n), X]
    w = np.zeros(k + 1)
    R = lam * np.diag([0.0] + [1.0] * k)
    for _ in range(iters):
        q = 1 / (1 + np.exp(-(off + A @ w)))
        g = A.T @ (q - y) + R @ w
        H = (A * (q * (1 - q))[:, None]).T @ A + R + 1e-8 * np.eye(k + 1)
        s = np.linalg.solve(H, g)
        w -= s
        if np.abs(s).max() < 1e-10:
            break
    return w[0], w[1:]


def fit_raw(X, y, off):
    """the fit on standardised columns, returned per unit of the raw columns: (c, w_raw, sd)"""
    sd = X.std(axis=0)
    c, w = fit(X / sd, y, off)
    return c, w / sd, sd


def lobo(X, y, L, burst):
    s = np.full(len(y), np.nan)
    ws = []
    good = np.isfinite(L) & np.isfinite(y)
    for b in np.unique(burst):
        te, tr = burst == b, (burst != b) & good
        c, w, _ = fit_raw(X[tr], y[tr], L[tr])
        s[te] = L[te] + X[te] @ w
        ws.append(w)
    return s, np.array(ws)


def main():
    lo, hi = (float(sys.argv[1]), float(sys.argv[2])) if len(sys.argv) > 2 else (None, None)
    T = lad.build_table(SCR, os.path.join(SCR, 'rgd-spec', 'golden_P.csv'))
    R, lab = lad.readings(T)
    burst, u, D, L = lab['burst'], lab['u'], lab['D'], lab['L']
    bl = {(r['item'], r['frame']): r for r in csv.DictReader(open(os.path.join(SCR, 'sparrow-bl', 'P_bl.csv')))}
    n = len(T)
    E, mloc, m = np.full((n, 5), np.nan), np.full(n, np.nan), np.full(n, np.nan)
    a, b, gd = np.full(n, np.nan), np.full(n, np.nan), np.full(n, np.nan)
    for i, t in enumerate(T):
        r = bl.get((t['u']['item'], t['u']['frame']))
        if r:
            E[i] = [float(r['E%d' % k]) for k in range(5)]
            mloc[i], m[i], a[i], b[i] = float(r['mloc']), float(r['m']), float(r['a']), float(r['b'])
            gd[i] = float(r['gd_z']) if r['gd_z'] else np.nan
    has = np.isfinite(gd)
    xg = np.zeros(n)
    bx, brel = np.full(n, np.nan), np.full(n, np.nan)
    for bid in np.unique(burst):
        ix = np.flatnonzero(burst == bid)
        xg[ix] = regdetail.burst_term(gd[ix], has[ix])
        ab = bandladder.pool_noise(a[ix], b[ix])
        if ab is None:
            continue
        ok = ix[np.isfinite(m[ix])]
        bx[ok], brel[ok] = bandladder.burst_scores(E[ok], mloc[ok], m[ok], ab[0], ab[1])
    t_bl = brel / SCALE
    fin = np.isfinite(t_bl)
    print('frames', n, 'with gd', int(has.sum()), 'with bl', int(fin.sum()), 'bursts', len(np.unique(burst)))
    print('x_rel (runtime) pct 0/1/50/99/100:', np.round(np.percentile(xg[has], [0, 1, 50, 99, 100]), 2))
    print('bl_rel/5 pct 0/1/5/50/95/99/100:', np.round(np.percentile(t_bl[fin], [0, 1, 5, 50, 95, 99, 100]), 2))
    if lo is None:
        lo, hi = np.floor(np.percentile(t_bl[fin], 1) * 10) / 10, np.ceil(np.percentile(t_bl[fin], 99) * 10) / 10
    print('clip', lo, hi)
    tb = np.where(fin, np.clip(t_bl, lo, hi), 0.0)
    y = (D < lad.L1_PX).astype(float)
    P = lad.pair_index(burst, u, D)
    Xg, Xj = xg[:, None], np.c_[xg, tb]
    g = np.isfinite(L) & np.isfinite(D)
    n = int(g.sum())
    c1, w1, _ = fit_raw(Xg[g], y[g], L[g])
    cj, wj, sdj = fit_raw(Xj[g], y[g], L[g])
    cb, wb, _ = fit_raw(tb[g][:, None], y[g], L[g])
    print(
        'in-sample fits (target D < %.2f px, n %d): GD only w_gd %.3f | joint w_gd %.3f w_bl %.3f (sd %s) | BL only w_bl %.3f'
        % (lad.L1_PX, n, w1[0], wj[0], wj[1], np.round(sdj, 3), wb[0])
    )
    S = {
        'merged11': L,
        'merged11 + GD (2.19, current mg_p)': L + 2.19 * xg,
        'merged11 + GD (in-sample refit)': L + w1[0] * xg,
        'merged11 + GD + BL (joint in-sample)': L + Xj @ wj,
        'merged11 + BL only (in-sample)': L + wb[0] * tb,
    }
    s1, w_g = lobo(Xg, y, L, burst)
    sj, w_j = lobo(Xj, y, L, burst)
    S['merged11 + GD (LOBO refit)'] = s1
    S['merged11 + GD + BL (joint LOBO)'] = sj
    W = list(lad.boot_weights(burst, P, 1000))
    base = S['merged11 + GD (2.19, current mg_p)']
    print(
        'LOBO joint weights: w_gd %.2f (%.2f..%.2f) w_bl %.2f (%.2f..%.2f)'
        % (w_j[:, 0].mean(), w_j[:, 0].min(), w_j[:, 0].max(), w_j[:, 1].mean(), w_j[:, 1].min(), w_j[:, 1].max())
    )
    print('%-40s %6s %6s  d vs current mg_p [95 %% CI]' % ('score', 'pacc', 'pairs'))
    for k, s in S.items():
        pa, nn = lad.pacc(s, P)
        pas, _ = lad.pacc(s, P, P[3])
        d = pa - lad.pacc(base, P)[0]
        c = lad.ci([lad.pacc(s, P, None, w)[0] - lad.pacc(base, P, None, w)[0] for w in W])
        print('%-40s %6.3f %6d  sharp-end %.3f  %+.3f [%+.3f, %+.3f]' % (k, pa, nn, pas, d, c[0], c[1]))
    print('RESULT w_gd %.3f w_bl %.3f clip %s %s scale %s' % (wj[0], wj[1], lo, hi, SCALE))


if __name__ == '__main__':
    main()
