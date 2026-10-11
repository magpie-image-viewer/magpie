# THROWAWAY (merged10-fix, 2026-10-11). Not runtime. numpy only. HUMAN grades (the 854 set).
"""Shared pieces of q4 / q5: the data (features of the pruned and the full RAW box, RAW sigma), the leave-one-burst-out refit of the
merged10 form with options (frozen noise, burst-centred features), and the metrics: pooled AUC (sharp vs rest), within-burst pair
accuracy (binary: sharp vs not sharp; ordinal: every pair of different grade, ties 0.5), top-1 (the top frame has the burst's best
grade; bursts with a sharp and a not-sharp frame). Bootstrap over bursts, 1000 draws, seed 20261006, paired differences."""

import csv
import os
import numpy as np
import m1_models as M1
import p1_fit as P1
import t4_fusion as T4
import v3lib as L

OUT = os.environ['FUSCAL_OUT']
LAM = 5.0


def load_rows(name):
    return {r['path']: r for r in csv.DictReader(open(os.path.join(OUT, name)))}


def data():
    S, X, _ = M1.load()
    D = S['D']
    rows = P1.rb_rows()
    fap, t75, sg = P1.corrected(D, rows, 1.0)
    Xp = X.copy()
    Xp[:, 0], Xp[:, 1] = fap, t75
    sgp = np.where(np.isfinite(sg), sg, np.nanmedian(sg))
    out = dict(S=S, Xj=X, Xp=Xp, sgp=sgp)
    if os.path.exists(os.path.join(OUT, 'rb_full.csv')):
        rf = load_rows('rb_full.csv')
        fapf, t75f, sgf = P1.corrected(D, rf, 1.0)
        Xf = X.copy()
        Xf[:, 0], Xf[:, 1] = fapf, t75f
        out.update(Xf=Xf, sgf=np.where(np.isfinite(sgf), sgf, np.nanmedian(sgf)))
    return out


def burst_stat(v, grp, fn=np.nanmedian):
    out = np.empty(v.shape)
    for b in np.unique(grp):
        m = grp == b
        out[m] = fn(v[m], axis=0)
    return out


def lobo(S, X, sn, cent=None, frozen_test=False, frozen_train=False, cols=(0, 1, 2, 3, 4), lam=LAM):
    """OOF logit of the merged10 form. sn: noise sigma per row. frozen_test: score with the burst-median sigma; frozen_train: fit with it too.
    cent: indexes (within cols) of the standardised inputs that get a burst-centred copy (z minus the burst median) as extra terms"""
    n = len(X)
    grp, iso, y = S['grp'], S['iso'], S['y_a']
    cols = list(cols)
    Xc = X[:, cols]
    snm = burst_stat(sn, grp)
    snf = snm if frozen_train else sn
    snt = snm if frozen_test else sn
    fr = iso >= 1600
    out = np.full(n, np.nan)
    for g in np.unique(grp):
        te = grp == g
        tr = fr & ~te
        f = T4.fit_fus(Xc, np.zeros((n, 0)), snf, iso, y, tr)
        if cent is None:
            out[te] = f.logit(Xc[te], snt[te])
            continue
        Z = np.clip((np.where(np.isfinite(Xc), Xc, f.med) - f.mu) / f.sd, -6, 6)[:, list(cent)]
        Zc = Z - burst_stat(Z, grp)
        A = np.hstack([f.design(Xc, snf), Zc])
        w = L.fit(A[tr], y[tr], lam)
        At = np.hstack([f.design(Xc[te], snt[te]), Zc[te]])
        out[te] = w[0] + At @ w[1:]
    return out


# ---- metrics --------------------------------------------------------------------------------------------------------
def burst_table(s, S):
    """per burst [binary correct, binary pairs, ordinal correct, ordinal pairs, top1 hit, top1 eligible] -> (ub, array)"""
    grp, g = S['grp'], S['ord']
    ub = np.unique(grp)
    T = np.zeros((len(ub), 6))
    for k, b in enumerate(ub):
        m = grp == b
        gg, ss = g[m], s[m]
        D = ss[:, None] - ss[None, :]
        R = np.where(D > 0, 1.0, np.where(D == 0, 0.5, 0.0))
        hi = gg[:, None] > gg[None, :]
        T[k, 2], T[k, 3] = R[hi].sum(), hi.sum()
        bh = hi & (gg[:, None] == 3)
        T[k, 0], T[k, 1] = R[bh].sum(), bh.sum()
        if (gg == 3).any() and (gg < 3).any():
            T[k, 5] = 1
            T[k, 4] = float(gg[int(np.argmax(ss))] == 3)
    return ub, T


def draws(S, nb=1000):
    ub, inv = np.unique(S['grp'], return_inverse=True)
    rng = np.random.default_rng(L.SEED)
    cnt = np.zeros((nb, len(ub)))
    for i in range(nb):
        for b in rng.integers(0, len(ub), len(ub)):
            cnt[i, b] += 1
    return cnt, inv


def evaluate(models, S, ref, nb=1000, mask=None):
    """models: name -> OOF logit. Prints, for each, pooled AUC / binary pair accuracy / ordinal pair accuracy / top-1 with
    95 % CI and the paired difference against every name in ref (a list). mask: rows kept (bool), default all."""
    mask = np.ones(len(S['y_a']), bool) if mask is None else mask
    Sm = {
        k: (v[mask] if hasattr(v, '__len__') and len(v) == len(mask) else v)
        for k, v in S.items()
        if k in ('grp', 'ord', 'y_a', 'iso')
    }
    cnt, inv = draws(Sm, nb)
    y = Sm['y_a']
    ub = np.unique(Sm['grp'])
    # frame-level resample counts from burst counts
    W = cnt[:, inv]  # nb x n frame weights
    res = {}
    for name, z in models.items():
        z = z[mask]
        _, T = burst_table(z, Sm)
        pair = lambda c: (c @ T[:, 0]) / np.maximum(c @ T[:, 1], 1)
        ordd = lambda c: (c @ T[:, 2]) / np.maximum(c @ T[:, 3], 1)
        top = lambda c: (c @ T[:, 4]) / np.maximum(c @ T[:, 5], 1)
        one = np.ones(len(ub))
        o = [L.auc(z, y), pair(one), ordd(one), top(one)]
        # weighted AUC per draw
        a = np.empty(nb)
        order = np.argsort(z, kind='stable')
        zs, ys = z[order], y[order]
        for i in range(nb):
            w = W[i][order]
            wp, wn = w * (ys == 1), w * (ys == 0)
            cn = np.cumsum(wn)
            lo = np.searchsorted(zs, zs, 'left')
            hi = np.searchsorted(zs, zs, 'right')
            cn0 = np.concatenate([[0.0], cn])
            negbelow = (cn0[lo] + cn0[hi]) * 0.5
            a[i] = (wp * negbelow).sum() / (wp.sum() * wn.sum())
        bs = [a, pair(cnt.T.T), ordd(cnt), top(cnt)]
        res[name] = (o, bs)
    return res


def show(res, ref, title):
    names = ['pooled AUC', 'binary pair acc', 'ordinal pair acc', 'top-1']
    print(f'\n## {title}')
    for j, mn in enumerate(names):
        print(f' {mn}')
        for k, (o, bs) in res.items():
            lo, hi = np.percentile(bs[j], [2.5, 97.5])
            line = f'   {k:32s} {o[j]:.3f} [{lo:.3f}, {hi:.3f}]'
            for r in ref:
                if r == k or r not in res:
                    continue
                d = bs[j] - res[r][1][j]
                dl, dh = np.percentile(d, [2.5, 97.5])
                line += f'  vs {r}: {o[j] - res[r][0][j]:+.3f} [{dl:+.3f}, {dh:+.3f}]'
            print(line)


def lobo_pair(S, X, sn, mode='z', lam=LAM, cols=(0, 1, 2, 3, 4), anchor=None, frozen=False):
    """within-burst pairwise ridge logistic (the burst-ranker): inputs = the merged10 design (standardised inputs, their Ln products
    and Ln), trained on the difference of every pair of two frames of one burst with different human grades (sharper = 1, both
    orientations). Score = within-burst component only (mode 'z': standardised inputs only, 'full': whole design) centred on the burst
    median plus the burst median of the anchor logit (the merged10 OOF logit) so the scores of different bursts stay comparable.
    frozen: the Ln of the design is the burst median's (the pair model sees no noise jitter)"""
    n = len(X)
    grp, iso, y, g = S['grp'], S['iso'], S['y_a'], S['ord']
    cols = list(cols)
    Xc = X[:, cols]
    fr = iso >= 1600
    snm = burst_stat(sn, grp)
    snu = snm if frozen else sn
    ub = np.unique(grp)
    pairs = {}
    for b in ub:
        idx = np.where(grp == b)[0]
        gg = g[idx]
        hi = gg[:, None] > gg[None, :]
        i, j = np.where(hi)
        pairs[b] = (idx[i], idx[j])
    out = np.full(n, np.nan)
    k = len(cols)
    for b in ub:
        te = grp == b
        f = T4.fit_fus(Xc, np.zeros((n, 0)), sn, iso, y, fr & ~te)
        A = f.design(Xc, snu)
        if mode == 'z':
            A = A[:, :k]
        P = [pairs[c] for c in ub if c != b and len(pairs[c][0])]
        I = np.concatenate([p[0] for p in P])
        J = np.concatenate([p[1] for p in P])
        Dm = A[I] - A[J]
        Dd = np.vstack([Dm, -Dm])
        yy = np.concatenate([np.ones(len(Dm)), np.zeros(len(Dm))])
        w = L.fit(Dd, yy, lam)
        s = A[te] @ w[1:]
        out[te] = s - np.median(s) + (np.median(anchor[te]) if anchor is not None else 0.0)
    return out
