#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Regression target (iii): a distribution of the per-frame blur u_geo.
"""Target u_geo = the blur disc of the focus geometry per frame (log2 px), an AGENT-derived label (hiiso / card geometry fit,
never human); available for the H and C frames only (823 frames, 59 bursts). Row = the single-frame readings and their burst
median-relative versions plus the file's context (no burst position: in a stack it would read the focus order directly).
Arms, held out by scene (leave one scene out), quantiles 0.1 / 0.5 / 0.9:
  m14     u_geo = a + b u_hat_merged14 (a, b on the training scenes) with a Gaussian interval from the training residual sd
  ridge   numpy ridge regression on the same rows, lambda by grouped CV, Gaussian interval from the training residual sd
  tabicl  TabICLRegressor v2, predict(output_type='quantiles')
Prints MAE of the median, mean within-burst Spearman, 80% interval coverage and width, pinball loss, with scene-bootstrap CIs.

usage: regress.py --table T --out O"""

import argparse
import json
import math
import os

import numpy as np

READ = ['z_fa_p', 'z_fa_tile75', 'z_x_E', 'les', 'tdf', 'tdm', 'Ln', 'cut', 'gd_z', 'bl_rel']
QS = [0.1, 0.5, 0.9]
Z90 = 1.2816  # Gaussian 0.9 quantile


def nan(x):
    return float('nan') if x is None else float(x)


def rows_of(table):
    out = []
    for ck, f in table['frames'].items():
        if f['set'] not in ('H', 'C'):
            continue
        R = [r for r in f['rows'] if r['ugeo'] is not None]
        if len(R) < 3:
            continue
        A = np.array([[nan(r[n]) for n in READ] for r in R])
        med = np.nanmedian(A, axis=0)
        for r, a in zip(R, A):
            ctx = [
                math.log2(r['iso'] or 100),
                nan(r['fnum']),
                nan(r['fl']),
                math.log2(r['exp_s']) if r['exp_s'] else float('nan'),
                nan(r['airy']),
                nan(r['is_on']),
                nan(r['craw']),
                nan(r['n_af']),
                nan(r['box_w']),
            ]
            out.append(
                dict(
                    ck=ck,
                    scene=f['scene'],
                    set=f['set'],
                    y=r['ugeo'],
                    uhat=r['uhat'],
                    x=np.concatenate([a, a - med, ctx]),
                )
            )
    return out


def fillnan(X, ref):
    med = np.nanmedian(ref, axis=0)
    med = np.where(np.isfinite(med), med, 0.0)
    return np.where(np.isfinite(X), X, med)


def ridge_fit(X, y, lam):
    mu, sd = X.mean(0), X.std(0) + 1e-9
    Z = np.hstack([(X - mu) / sd, np.ones((len(X), 1))])
    pen = np.full(Z.shape[1], lam)
    pen[-1] = 1e-9
    w = np.linalg.solve(Z.T @ Z + np.diag(pen), Z.T @ y)
    return lambda Xn: np.hstack([(Xn - mu) / sd, np.ones((len(Xn), 1))]) @ w


def ridge_predict(Xtr, ytr, gtr, Xte):
    ug = sorted(set(gtr))
    best, bl = 10.0, 1e9
    for lam in (1.0, 10.0, 100.0, 1000.0):
        e = []
        for k in range(5):
            te = np.array([ug.index(g) % 5 == k for g in gtr])
            f = ridge_fit(Xtr[~te], ytr[~te], lam)
            e.append(np.mean((f(Xtr[te]) - ytr[te]) ** 2))
        if np.mean(e) < bl:
            bl, best = np.mean(e), lam
    f = ridge_fit(Xtr, ytr, best)
    sd = float(np.std(ytr - f(Xtr)))
    return f(Xte), sd


def pinball(q, y, a):
    d = y - q
    return float(np.mean(np.maximum(a * d, (a - 1) * d)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--table', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--ne', type=int, default=4)
    a = ap.parse_args()
    from tabicl import TabICLRegressor

    rows = rows_of(json.load(open(a.table)))
    X = np.array([r['x'] for r in rows])
    y = np.array([r['y'] for r in rows])
    sc = np.array([r['scene'] for r in rows])
    ck = np.array([r['ck'] for r in rows])
    uh = np.array([r['uhat'] for r in rows])
    path = [
        os.path.join(r, f)
        for r, _, fs in os.walk(os.environ['HF_HOME'])
        for f in fs
        if f == 'tabicl-regressor-v2-20260212.ckpt'
    ][0]
    Q = {n: np.zeros((len(y), 3)) for n in ('m14', 'ridge', 'tabicl')}
    for s in sorted(set(sc)):
        te, tr = sc == s, sc != s
        Xtr, Xte = fillnan(X[tr], X[tr]), fillnan(X[te], X[tr])
        b, a0 = np.polyfit(uh[tr], y[tr], 1)
        sd = float(np.std(y[tr] - (a0 + b * uh[tr])))
        mid = a0 + b * uh[te]
        Q['m14'][te] = np.stack([mid - Z90 * sd, mid, mid + Z90 * sd], 1)
        m, sd = ridge_predict(Xtr, y[tr], sc[tr], Xte)
        Q['ridge'][te] = np.stack([m - Z90 * sd, m, m + Z90 * sd], 1)
        reg = TabICLRegressor(
            model_path=path, allow_auto_download=False, n_estimators=a.ne, device='cpu', random_state=0
        )
        reg.fit(Xtr, y[tr])
        Q['tabicl'][te] = np.asarray(reg.predict(Xte, output_type='quantiles', alphas=QS))
        print('scene', s, int(te.sum()), flush=True)
    json.dump(
        dict(
            y=y.tolist(),
            scene=sc.tolist(),
            ck=ck.tolist(),
            set=[r['set'] for r in rows],
            **{k: v.tolist() for k, v in Q.items()},
        ),
        open(a.out, 'w'),
    )
    print(f'frames {len(y)}, bursts {len(set(ck))}, scenes {len(set(sc))}; u_geo is an AGENT-derived label')
    ug = sorted(set(sc))
    gi = {g: np.flatnonzero(sc == g) for g in ug}
    rng = np.random.default_rng(1)
    draws = [np.concatenate([gi[ug[i]] for i in rng.integers(0, len(ug), len(ug))]) for _ in range(1000)]

    def spear(q):
        out = []
        for c in set(ck):
            i = ck == c
            if i.sum() >= 4:
                r1, r2 = np.argsort(np.argsort(q[i, 1])), np.argsort(np.argsort(y[i]))
                out.append(np.corrcoef(r1, r2)[0, 1])
        return float(np.nanmean(out))

    for n, q in Q.items():
        mae = np.abs(q[:, 1] - y).mean()
        cov = ((y >= q[:, 0]) & (y <= q[:, 2])).mean()
        width = (q[:, 2] - q[:, 0]).mean()
        pb = np.mean([pinball(q[:, j], y, al) for j, al in enumerate(QS)])
        print(
            f'{n:7s} MAE(median) {mae:.3f} log2 px | within-burst Spearman {spear(q):.3f} | 80% interval coverage {100 * cov:.1f}% width {width:.2f} | mean pinball {pb:.3f}'
        )
    for p, qn in (('tabicl', 'm14'), ('tabicl', 'ridge'), ('ridge', 'm14')):
        e1, e2 = np.abs(Q[p][:, 1] - y), np.abs(Q[qn][:, 1] - y)
        d = [(e1[i] - e2[i]).mean() for i in draws]
        print(
            f'MAE {p} minus {qn}: {np.mean(e1 - e2):+.3f} [{np.percentile(d, 2.5):+.3f}, {np.percentile(d, 97.5):+.3f}] (scene bootstrap)'
        )
    print('u_geo sd', float(y.std()), 'MAE of the constant median', float(np.abs(y - np.median(y)).mean()))


if __name__ == '__main__':
    main()
