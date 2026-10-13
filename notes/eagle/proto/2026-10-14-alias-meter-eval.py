# PROTOTYPE, not runtime code. eagle, 2026-10-14. numpy only.
"""Alias Meter evaluation against the Pair Rating picks (the user's own pairwise picks, HUMAN; pair-scale u per frame from
2026-10-13-r1-weights.py). Reads OUT/frames.csv of 2026-10-14-alias-meter-run.py.

  $MAGPIE_PY notes/eagle/proto/2026-10-14-alias-meter-eval.py [--boot 1000]

Frames: in_fits == 1 of frames_u.csv (the R1 fit set: items 1, 23, 26 out, items without a px scale out).
Metrics (sharper = smaller u; every statistic is oriented so that larger = sharper):
  rho_wb   mean within-burst Spearman of the statistic with -u (bursts with >= 4 frames)
  rho_s    the same among frames with D < 3 px only (bursts with >= 3 such frames): the sharp end
  pacc     within-burst pair accuracy, pairs with |du| > 0.28 log2 (2 W75)
  pacc_s   the same, both frames D < 3 px
  auc12    within-burst pairs, one frame D < 2 px and the other 2-3 px: share ordered right (a within-burst AUC)
  auc12p   pooled AUC D < 2 vs 2-3 px (across bursts, scale dependent)
Incremental value: leave-one-burst-out logistic regression of y = [D < 3 px] on logit(p_merged11) alone vs logit(p) + the
burst-centred alias statistic; AUC and within-burst pair accuracy of the LOBO score, paired difference with burst
bootstrap 95 % CI.
"""

import argparse
import csv
import math
import os
import sys

import numpy as np

DATA = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))),
    'magpie-data',
)
RNG = np.random.default_rng(14)


def rank(x):
    o = np.argsort(x, kind='mergesort')
    r = np.empty(len(x))
    r[o] = np.arange(len(x))
    xs = x[o]
    i = 0
    while i < len(x):
        j = i
        while j + 1 < len(x) and xs[j + 1] == xs[i]:
            j += 1
        r[o[i : j + 1]] = (i + j) / 2
        i = j + 1
    return r


def spearman(a, b):
    if len(a) < 3:
        return math.nan
    ra, rb = rank(a), rank(b)
    if ra.std() == 0 or rb.std() == 0:
        return math.nan
    return float(np.corrcoef(ra, rb)[0, 1])


def auc(score, lab):
    pos, neg = score[lab == 1], score[lab == 0]
    if len(pos) == 0 or len(neg) == 0:
        return math.nan
    d = pos[:, None] - neg[None, :]
    return float(((d > 0) + 0.5 * (d == 0)).mean())


def pairs_acc(s, u, D, burst, mode):
    c = n = 0.0
    for b in np.unique(burst):
        ix = np.where(burst == b)[0]
        for a in range(len(ix)):
            for bb in range(a + 1, len(ix)):
                i, j = ix[a], ix[bb]
                if mode == 'all' and abs(u[i] - u[j]) <= 0.28:
                    continue
                if mode == 'sharp' and (abs(u[i] - u[j]) <= 0.28 or D[i] >= 3 or D[j] >= 3):
                    continue
                if mode == '12':
                    if D[i] < 2 and 2 <= D[j] < 3:
                        pass
                    elif D[j] < 2 and 2 <= D[i] < 3:
                        pass
                    else:
                        continue
                n += 1
                x = (s[i] - s[j]) * (u[j] - u[i])
                c += 1.0 if x > 0 else 0.5 if x == 0 else 0.0
    return c, n


def wb_rho(s, u, D, burst, sharp=False, nmin=4):
    out = []
    for b in np.unique(burst):
        m = burst == b
        if sharp:
            m &= D < 3
        if m.sum() < (3 if sharp else nmin):
            continue
        r = spearman(s[m], -u[m])
        if r == r:
            out.append(r)
    return float(np.mean(out)) if out else math.nan, len(out)


def metrics(s, u, D, burst):
    ok = np.isfinite(s)
    s, u, D, burst = s[ok], u[ok], D[ok], burst[ok]
    c, n = pairs_acc(s, u, D, burst, 'all')
    cs, ns = pairs_acc(s, u, D, burst, 'sharp')
    c12, n12 = pairs_acc(s, u, D, burst, '12')
    m12 = D < 3
    return dict(
        n=int(len(s)),
        rho_wb=wb_rho(s, u, D, burst)[0],
        rho_s=wb_rho(s, u, D, burst, sharp=True)[0],
        pacc=c / n if n else math.nan,
        npairs=int(n),
        pacc_s=cs / ns if ns else math.nan,
        npairs_s=int(ns),
        auc12=c12 / n12 if n12 else math.nan,
        n12=int(n12),
        auc12p=auc(s[m12], (D[m12] < 2).astype(int)),
    )


def boot(fn, burst, B):
    ub = np.unique(burst)
    by = {b: np.where(burst == b)[0] for b in ub}
    out = []
    for _ in range(B):
        pick = RNG.choice(ub, len(ub), replace=True)
        # relabel resampled bursts so that a burst drawn twice is two bursts (pairs stay inside one copy)
        ix = np.concatenate([by[b] for b in pick])
        lab = np.concatenate([np.full(len(by[b]), k) for k, b in enumerate(pick)])
        out.append(fn(ix, lab))
    return out


def ci(v):
    v = np.array([x for x in v if x == x])
    return (float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))) if len(v) else (math.nan, math.nan)


def centred(s, burst):
    """burst-centred, burst-scaled rank of s in [-0.5, 0.5] (a within-burst feature: no cross-burst scale)"""
    out = np.full(len(s), np.nan)
    for b in np.unique(burst):
        m = (burst == b) & np.isfinite(s)
        if m.sum() < 2:
            if m.sum() == 1:
                out[m] = 0.0
            continue
        r = rank(s[m])
        out[m] = r / (m.sum() - 1) - 0.5
    return out


def logistic(X, y, lam=1.0, iters=50):
    w = np.zeros(X.shape[1])
    for _ in range(iters):
        p = 1 / (1 + np.exp(-(X @ w)))
        g = X.T @ (p - y) + lam * np.r_[0, w[1:]]
        H = (X * (p * (1 - p))[:, None]).T @ X + lam * np.diag(np.r_[0, np.ones(len(w) - 1)])
        w -= np.linalg.solve(H, g)
    return w


def lobo(Xf, y, burst):
    sc = np.full(len(y), np.nan)
    for b in np.unique(burst):
        te = burst == b
        w = logistic(Xf[~te], y[~te])
        sc[te] = Xf[te] @ w
    return sc


def f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return math.nan


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--boot', type=int, default=1000)
    ap.add_argument('--csv', default=os.path.join(DATA, '_scratch', 'alias-meter', 'frames.csv'))
    a = ap.parse_args()
    R = [r for r in csv.DictReader(open(a.csv)) if r['in_fits'] == '1']
    print(f'frames in the fit set: {len(R)}; errors: {sum(1 for r in R if r.get("err"))}')
    burst = np.array([int(r['item']) for r in R])
    u = np.array([f(r['u_log2']) for r in R])
    D = np.array([f(r['D_px']) for r in R])
    iso = np.array([f(r['iso']) for r in R])
    p11 = np.array([f(r['p_merged11']) for r in R])
    mot = np.array([r['motion'] == '1' for r in R])
    lg11 = np.log(np.clip(p11, 1e-4, 1 - 1e-4) / (1 - np.clip(p11, 1e-4, 1 - 1e-4)))
    S = {}
    for reg in ('c', 'b'):
        for k in ('A1', 'A2', 'A3', 'A4', 'E_D', 'z_D'):
            S[f'{reg}_{k}'] = np.array([f(r.get(f'{reg}_{k}')) for r in R])
    for reg in ('c', 'b'):
        eS = np.array([f(r.get(f'{reg}_E_S')) for r in R])
        vH = np.array([f(r.get(f'{reg}_varH')) for r in R])
        S[f'{reg}_S1'] = (
            eS / vH
        )  # in-band fine detail (hp of G1 + G2s, sigma 1 plane px), noise-normalised: the control
    S['m11 p'] = p11
    print(
        f'bursts {len(np.unique(burst))}; D < 2: {(D < 2).sum()}, 2-3: {((D >= 2) & (D < 3)).sum()}, >= 3: {(D >= 3).sum()}'
    )

    print('\n== coverage (share of frames; region c = pair crop, b = AF box)')
    for reg in ('c', 'b'):
        zD, zS = S[f'{reg}_z_D'], np.array([f(r.get(f'{reg}_z_S')) for r in R])
        for lo, hi, nm in (
            (0, 1600, 'ISO < 1600'),
            (1600, 6400, 'ISO 1600-5000'),
            (6400, 1e9, 'ISO >= 6400'),
            (0, 1e9, 'all'),
        ):
            m = (iso >= lo) & (iso < hi) & np.isfinite(zD)
            mm = m & (D < 3)
            print(
                f'  {reg} {nm:14s} n {m.sum():3d}: z_D >= 3 {np.mean(zD[m] >= 3):.2f} (D < 3 px: {np.mean(zD[mm] >= 3) if mm.any() else math.nan:.2f}),'
                f' z_S >= 3 {np.mean(zS[m] >= 3):.2f}; median A1 {np.nanmedian(S[f"{reg}_A1"][m]):+.3f}, k_noise'
                f' {np.nanmedian([f(r.get(f"{reg}_k_noise")) for r, q in zip(R, m) if q]):.3f}'
            )

    print('\n== univariate (larger = sharper), all frames of the fit set')
    keys = ['m11 p'] + [k for k in S if k != 'm11 p' and not k.endswith('E_D')]
    hdr = 'stat      n  rho_wb  rho_s  pacc (pairs)    pacc_s (pairs)  auc12 (pairs)  auc12p'
    print(hdr)
    for k in keys:
        mt = metrics(S[k], u, D, burst)
        print(
            f'{k:8s} {mt["n"]:3d}  {mt["rho_wb"]:+.3f}  {mt["rho_s"]:+.3f}  {mt["pacc"]:.3f} ({mt["npairs"]:4d})'
            f'   {mt["pacc_s"]:.3f} ({mt["npairs_s"]:3d})   {mt["auc12"]:.3f} ({mt["n12"]:3d})   {mt["auc12p"]:.3f}'
        )

    print('\n== per ISO band, within-burst rho with -u / pair accuracy (all, sharp end)')
    for lo, hi, nm in ((0, 1600, 'ISO < 1600'), (1600, 6400, 'ISO 1600-5000'), (6400, 1e9, 'ISO >= 6400')):
        m = (iso >= lo) & (iso < hi)
        print(f'  {nm}: {m.sum()} frames, {len(np.unique(burst[m]))} bursts')
        for k in ('m11 p', 'c_A1', 'c_A4', 'c_S1', 'b_A1', 'b_S1'):
            mt = metrics(S[k][m], u[m], D[m], burst[m])
            print(
                f'    {k:8s} rho_wb {mt["rho_wb"]:+.3f} rho_s {mt["rho_s"]:+.3f} pacc {mt["pacc"]:.3f} ({mt["npairs"]})'
                f' pacc_s {mt["pacc_s"]:.3f} ({mt["npairs_s"]}) auc12 {mt["auc12"]:.3f} ({mt["n12"]})'
            )

    print('\n== burst-bootstrap CIs, paired difference vs m11 p (pair accuracy all / sharp end / auc12)')
    for k in ('c_A1', 'c_A3', 'c_A4', 'b_A1', 'b_A4', 'c_S1', 'b_S1'):

        def fn(ix, lab, k=k):
            m1 = metrics(S[k][ix], u[ix], D[ix], lab)
            m0 = metrics(p11[ix], u[ix], D[ix], lab)
            return (
                m1['pacc'] - m0['pacc'],
                m1['pacc_s'] - m0['pacc_s'],
                m1['auc12'] - m0['auc12'],
                m1['rho_s'],
                m1['pacc_s'],
            )

        bs = boot(fn, burst, a.boot)
        m1 = metrics(S[k], u, D, burst)
        m0 = metrics(p11, u, D, burst)
        print(
            f'  {k}: pacc {m1["pacc"] - m0["pacc"]:+.3f} {ci([x[0] for x in bs])}, pacc_s {m1["pacc_s"] - m0["pacc_s"]:+.3f}'
            f' {ci([x[1] for x in bs])}, auc12 {m1["auc12"] - m0["auc12"]:+.3f} {ci([x[2] for x in bs])};'
            f' rho_s {m1["rho_s"]:+.3f} {ci([x[3] for x in bs])}; pacc_s {m1["pacc_s"]:.3f} {ci([x[4] for x in bs])}'
        )

    print('\n== incremental value over merged11 (LOBO logistic, y = D < 3 px)')
    y = (D < 3).astype(float)
    for k, base in (('c_A1', None), ('c_A4', None), ('b_A1', None), ('c_S1', None), ('c_A1', 'c_S1'), ('b_A1', 'b_S1')):
        cen = centred(S[k], burst)
        cb = centred(S[base], burst) if base else np.zeros(len(cen))
        ok = np.isfinite(cen) & np.isfinite(lg11) & np.isfinite(cb)
        X0 = np.stack([np.ones(ok.sum()), lg11[ok]] + ([cb[ok]] if base else []), 1)
        X1 = np.stack([np.ones(ok.sum()), lg11[ok]] + ([cb[ok]] if base else []) + [cen[ok]], 1)
        k = k + (f' over m11 + {base}' if base else '')
        bo, uo, Do = burst[ok], u[ok], D[ok]
        s0, s1 = lobo(X0, y[ok], bo), lobo(X1, y[ok], bo)
        w1 = logistic(X1, y[ok])

        def fn(ix, lab):
            a0, a1 = auc(s0[ix], y[ok][ix]), auc(s1[ix], y[ok][ix])
            p0, p1 = metrics(s0[ix], uo[ix], Do[ix], lab), metrics(s1[ix], uo[ix], Do[ix], lab)
            return a1 - a0, p1['pacc'] - p0['pacc'], p1['pacc_s'] - p0['pacc_s']

        bs = boot(fn, bo, a.boot)
        a0, a1 = auc(s0, y[ok]), auc(s1, y[ok])
        p0, p1 = metrics(s0, uo, Do, bo), metrics(s1, uo, Do, bo)
        print(
            f'  + {k} (weight {w1[-1]:+.2f} per burst-rank unit, n {ok.sum()}): AUC {a0:.3f} -> {a1:.3f}'
            f' ({a1 - a0:+.3f} {ci([x[0] for x in bs])}); pacc {p0["pacc"]:.3f} -> {p1["pacc"]:.3f}'
            f' ({p1["pacc"] - p0["pacc"]:+.3f} {ci([x[1] for x in bs])}); pacc_s {p0["pacc_s"]:.3f} -> {p1["pacc_s"]:.3f}'
            f' ({p1["pacc_s"] - p0["pacc_s"]:+.3f} {ci([x[2] for x in bs])})'
        )

    print('\n== motion-marked frames (the user\'s marks in the Pair Rating), burst-centred rank of the statistic')
    Rall = list(csv.DictReader(open(a.csv)))
    bm = np.array([int(r['item']) for r in Rall])
    for k in ('c_A1', 'c_A4', 'b_A1'):
        s = np.array([f(r.get(k)) for r in Rall])
        cen = centred(s, bm)
        for r, c in zip(Rall, cen):
            if r['motion'] == '1':
                ub = np.array([f(x['u_log2']) for x in Rall if x['item'] == r['item']])
                print(
                    f'  {k} item {r["item"]} {r["frame"]} D {f(r["D_px"]):.2f} px (burst median {2 ** np.nanmedian(ub):.2f}),'
                    f' ISO {r.get("iso")}: centred rank {c:+.2f}, value {f(r.get(k)):.4f}'
                )


if __name__ == '__main__':
    main()
