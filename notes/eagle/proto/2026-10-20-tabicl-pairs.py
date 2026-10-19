#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Stage 2: pairwise arms on the table of 2026-10-20-tabicl-table.py.
"""Pair rows (owner picks, human; class 0 = A sharper, 1 = B sharper, 2 = cannot tell) from the frame table.

Row = [antisymmetric terms (A minus B, flip sign when A and B swap), symmetric terms (same under a swap)].
Burst centring cancels in a difference, so the burst-relative readings are the differences themselves; the symmetric
terms carry the burst-level context (mean level of the pair, ISO, aperture, ...).
Arms (all held out by scene, V1 / V2 from the all fit-set context, never in a context):
  m14     merged14 held-out u_hat verdict (lower u_hat = the owner's pick)  [no tie output]
  np3     numpy multinomial ridge logistic (Newton), swap augmentation, test-time symmetrisation, lambda by grouped CV
  tabicl  TabICLClassifier v2, same rows, same augmentation and symmetrisation, context = the training scenes' rows
Writes the per pair probabilities to --out (json) with timings.

usage: tabicl-pairs.py --table T --out O [--ne 4] [--folds loso|N] [--ctx-sweep]"""

import argparse
import json
import math
import os
import time

import numpy as np

ANTI = ['z_fa_p', 'z_fa_tile75', 'z_x_E', 'les', 'tdf', 'tdm', 'Ln', 'cut', 'gd_z', 'bl_rel', 'fd_rel', 'kdiff']
SYM = [
    'm_Ln',
    'm_cut',
    'm_fa_p',
    'log_iso',
    'fnum',
    'fl',
    'log_exp',
    'log_expfl',
    'is_on',
    'craw',
    'n_af',
    'airy',
    'box_w',
    'has_box',
    'absk',
    'nfr',
]


def nz(x):
    return 0.0 if x is None else float(x)


def pair_row(fa, fb, nfr):
    """feature vector of the pair (A, B) from two frame dicts of the table"""
    anti = []
    for n in ANTI[:10]:
        anti.append(nz(fa[n]) - nz(fb[n]) if fa[n] is not None and fb[n] is not None else 0.0)
    m = 0.5 * (nz(fa['fd_c']) + nz(fb['fd_c']))
    anti.append((nz(fa['fd_c']) - nz(fb['fd_c'])) / m if m else 0.0)
    anti.append(float(fa['k'] - fb['k']))
    mean = lambda n: 0.5 * (nz(fa[n]) + nz(fb[n]))
    bw = [x for x in (fa['box_w'], fb['box_w']) if x]
    sym = [
        mean('Ln'),
        mean('cut'),
        mean('z_fa_p'),
        math.log2(fa['iso'] or 100),
        fa['fnum'] or 0,
        fa['fl'] or 0,
        math.log2(fa['exp_s']) if fa['exp_s'] else 0,
        math.log2(fa['exp_s'] * fa['fl']) if fa['exp_s'] and fa['fl'] else 0,
        nz(fa['is_on']),
        nz(fa['craw']),
        nz(fa['n_af']),
        nz(fa['airy']),
        float(np.mean(bw)) if bw else 0.0,
        float(bool(bw)),
        abs(fa['k'] - fb['k']),
        nfr,
    ]
    return np.array(anti + sym, float)


def swap_row(x):
    y = x.copy()
    y[: len(ANTI)] *= -1
    return y


def build(table):
    fr, pairs = table['frames'], table['pairs']
    X, Y, meta = [], [], []
    for p in pairs:
        f = fr[p['ck']]
        byk = {r['k']: r for r in f['rows']}
        if p['a'] not in byk or p['b'] not in byk:
            continue  # a frame without a reading (Empty Target state): unrated
        fa, fb = byk[p['a']], byk[p['b']]
        X.append(pair_row(fa, fb, f['n_names']))
        Y.append({1: 0, 0: 1, -1: 2}[p['y']])
        meta.append(
            dict(set=p['set'], ck=p['ck'], scene=f['scene'], iso=f['iso'], ua=fa['uhat'], ub=fb['uhat'], kind=p['kind'])
        )
    return np.array(X), np.array(Y), meta


def augment(X, Y):
    Xs = np.array([swap_row(x) for x in X])
    Ys = np.where(Y == 2, 2, 1 - Y)
    return np.vstack([X, Xs]), np.concatenate([Y, Ys])


def symmetrise(P, Pswap):
    """P rows are [A, B, tie]; the swapped input gives [B, A, tie] for the same pair"""
    return 0.5 * (P + Pswap[:, [1, 0, 2]])


class RidgeMultinomial:
    """softmax regression, L2 penalty lam on the standardised weights (not on the intercept), Newton iterations"""

    def __init__(self, lam=10.0, iters=25):
        self.lam, self.iters = lam, iters

    def fit(self, X, Y, K=3):
        self.mu, self.sd = X.mean(0), X.std(0) + 1e-9
        Z = np.hstack([(X - self.mu) / self.sd, np.ones((len(X), 1))])
        n, d = Z.shape
        T = np.eye(K)[Y]
        W = np.zeros((d, K))
        pen = np.full(d, self.lam)
        pen[-1] = 1e-6
        for _ in range(self.iters):
            P = softmax(Z @ W)
            g = (Z.T @ (P - T) + pen[:, None] * W).ravel(order='F')
            H = np.zeros((d * K, d * K))
            for k in range(K):
                for l in range(K):
                    w = P[:, k] * ((k == l) - P[:, l])
                    H[k * d : (k + 1) * d, l * d : (l + 1) * d] = (Z * w[:, None]).T @ Z
            H += np.kron(np.eye(K), np.diag(pen)) + 1e-8 * np.eye(d * K)
            step = np.linalg.solve(H, g).reshape((d, K), order='F')
            W -= step
            if np.abs(step).max() < 1e-6:
                break
        self.W = W
        return self

    def predict_proba(self, X):
        Z = np.hstack([(X - self.mu) / self.sd, np.ones((len(X), 1))])
        return softmax(Z @ self.W)


def softmax(a):
    a = a - a.max(1, keepdims=True)
    e = np.exp(a)
    return e / e.sum(1, keepdims=True)


def logloss(P, Y):
    return float(-np.mean(np.log(np.clip(P[np.arange(len(Y)), Y], 1e-6, 1))))


def pick_lam(X, Y, groups, lams=(1.0, 10.0, 100.0, 1000.0), nf=5):
    """grouped CV (by scene) on the training rows only: the lambda with the lowest held-out log loss"""
    ug = sorted(set(groups))
    fold = {g: i % nf for i, g in enumerate(ug)}
    f = np.array([fold[g] for g in groups])
    best, bl = lams[0], 1e9
    for lam in lams:
        ll = []
        for k in range(nf):
            tr, te = f != k, f == k
            if not te.any():
                continue
            Xa, Ya = augment(X[tr], Y[tr])
            m = RidgeMultinomial(lam).fit(Xa, Ya)
            P = symmetrise(m.predict_proba(X[te]), m.predict_proba(np.array([swap_row(x) for x in X[te]])))
            ll.append(logloss(P, Y[te]))
        if np.mean(ll) < bl:
            bl, best = np.mean(ll), lam
    return best


def np3_fit_predict(Xtr, Ytr, gtr, Xte):
    lam = pick_lam(Xtr, Ytr, gtr)
    Xa, Ya = augment(Xtr, Ytr)
    m = RidgeMultinomial(lam).fit(Xa, Ya)
    Xs = np.array([swap_row(x) for x in Xte])
    return symmetrise(m.predict_proba(Xte), m.predict_proba(Xs)), lam


def tabicl_fit_predict(Xtr, Ytr, Xte, ne, ctx_cap=None, seed=0):
    from tabicl import TabICLClassifier

    hf = os.environ['HF_HOME']
    ck = [os.path.join(r, f) for r, _, fs in os.walk(hf) for f in fs if f == 'tabicl-classifier-v2-20260212.ckpt'][0]
    Xa, Ya = augment(Xtr, Ytr)
    if ctx_cap and len(Xa) > ctx_cap:
        sel = np.random.default_rng(seed).choice(len(Xa), ctx_cap, replace=False)
        Xa, Ya = Xa[sel], Ya[sel]
    clf = TabICLClassifier(model_path=ck, allow_auto_download=False, n_estimators=ne, device='cpu', random_state=seed)
    t0 = time.time()
    clf.fit(Xa, Ya)
    t_fit = time.time() - t0
    t0 = time.time()
    Xs = np.array([swap_row(x) for x in Xte])
    P = clf.predict_proba(np.vstack([Xte, Xs]))
    t_pred = time.time() - t0
    full = np.zeros((len(P), 3))
    full[:, clf.classes_.astype(int)] = P
    n = len(Xte)
    return symmetrise(full[:n], full[n:]), t_fit, t_pred


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--table', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--ne', type=int, default=4)
    ap.add_argument('--arms', default='np3,tabicl')
    ap.add_argument('--sweep', default='')
    ap.add_argument('--drop', default='', help='feature names zeroed (ablation); group names: POS, EXIF, EXTRA')
    a = ap.parse_args()
    X, Y, meta = build(json.load(open(a.table)))
    groups = dict(
        POS=['kdiff', 'fd_rel', 'absk', 'nfr'],
        EXIF=['log_iso', 'fnum', 'fl', 'log_exp', 'log_expfl', 'is_on', 'craw', 'n_af', 'airy', 'box_w', 'has_box'],
        EXTRA=['cut', 'gd_z', 'bl_rel', 'm_cut'],
    )
    for g in [d for d in a.drop.split(',') if d]:
        for n in groups.get(g, [g]):
            X[:, (ANTI + SYM).index(n)] = 0.0
    sets = np.array([m['set'] for m in meta])
    scenes = np.array([m['scene'] for m in meta])
    fit = np.isin(sets, ['H', 'C', 'P', 'R'])
    out = dict(meta=meta, Y=Y.tolist(), feat=ANTI + SYM, arms={}, timing={})
    arms = a.arms.split(',')
    N = len(Y)
    for arm in arms:
        P = np.zeros((N, 3))
        tf, tp, nrows = [], [], []
        folds = [(np.flatnonzero(fit & (scenes == s)), fit & (scenes != s)) for s in sorted(set(scenes[fit]))]
        folds.append((np.flatnonzero(~fit), fit))  # V1 + V2 scored with the all fit-set context
        for fi, (te, trm) in enumerate(folds):
            tr = np.flatnonzero(trm)
            if arm == 'np3':
                P[te], lam = np3_fit_predict(X[tr], Y[tr], scenes[tr], X[te])
            else:
                P[te], f, p = tabicl_fit_predict(X[tr], Y[tr], X[te], a.ne)
                tf.append(f)
                tp.append(p / (2 * max(len(te), 1)))
                nrows.append(2 * len(tr))
            print(arm, 'fold', fi + 1, len(folds), len(te), flush=True)
        out['arms'][arm] = P.tolist()
        if tf:
            out['timing'][arm] = dict(
                fit_s_mean=float(np.mean(tf)),
                pred_ms_per_row=1000 * float(np.mean(tp)),
                ctx_rows=float(np.mean(nrows)),
                ne=a.ne,
            )
        json.dump(out, open(a.out, 'w'))
    if a.sweep:
        sw = {}
        te = np.flatnonzero(~fit)
        tr = np.flatnonzero(fit)
        for cap in [int(c) for c in a.sweep.split(',')]:
            Ps = []
            for seed in range(3):
                P, f, p = tabicl_fit_predict(X[tr], Y[tr], X[te], a.ne, ctx_cap=cap, seed=seed)
                Ps.append(P.tolist())
            sw[cap] = dict(P=Ps, fit_s=f, pred_ms_per_row=1000 * p / (2 * len(te)))
            print('sweep', cap, flush=True)
        out['sweep_V'] = sw
        out['sweep_te'] = te.tolist()
        json.dump(out, open(a.out, 'w'))


if __name__ == '__main__':
    main()
