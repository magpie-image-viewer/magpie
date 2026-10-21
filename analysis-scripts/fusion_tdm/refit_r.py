#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""research tool 2026-10-23 -- follow-up of the Detail SNR refit (notes/eagle/2026-10-23-fusion-tdm-refit.md, section 9): why candidate
B (merged15) loses on set R, and variants that keep the gain without the R loss. Not runtime code.

Labels: human, the owner's own (focusdb sequences as in refit_tdm.py; H, C, R, P, V1, V2 decided picks through validate.read_picks).
Sets P, V1, V2 are never fitted. R enters the fit only in the arms marked "+R".

Metrics:
  seq   refit_tdm's metric: every labelled pair of a burst, all frames of the crop (no Empty Target withholding), weight 1 / sqrt(pairs)
  val   validate.py's metric: unweighted pooled agreement, pairs with a withheld frame (Empty Target, no logit_crop) left out

usage: python refit_r.py --fvb DIR --hc DIR --set v3.json --disagree d.json --picks P --verdicts V --dverdicts DV
       --hpicks H=H2.csv --hpicks C=C.csv --hpicks R=R.csv --hpicks P=P.csv --hpicks V1=V1.csv --hpicks V2=V2.csv"""

import argparse
import collections
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import refit_tdm as T  # noqa: E402
from field import merged  # noqa: E402

SHIP = merged.STAGE_A.copy()
B = SHIP.copy()
B[8:12] = [1.260957, -0.324408, 6.673153, -1.855408]
FIT_SETS = ('fdb', 'H', 'C')
EVAL_ONLY = ('P', 'V1', 'V2')
NAMES = list(merged.PHI) + ['Ln', 'ramp']


def w_of(sa):
    return np.concatenate([-merged.STAGE_B[2] * np.asarray(sa, float), [-merged.STAGE_B[1]], [0.0]])


def sa_of(w, al):
    return w[:12] / (al * -merged.STAGE_B[2])


def agree(items, w, metric):
    """(hits, total) per item under a metric"""
    out = []
    for it in items:
        s = T.design(it, 0.0) @ w
        wh = it.get('withheld')
        h = n = 0.0
        for i, j in it['pairs']:
            if metric == 'val' and wh is not None and (wh[i] or wh[j]):
                continue
            h += 1.0 if s[i] > s[j] else (0.5 if s[i] == s[j] else 0.0)
            n += 1
        out.append((h, n))
    return out


def boot_diff(items, wa, wb, metric, groups=None, draws=2000):
    """pooled agreement of a and b and b - a with a burst bootstrap; metric seq weights each pair 1 / sqrt(pairs of the item)"""
    sel = [it for it in items if groups is None or groups(it)]
    if not sel:
        return None
    A, Bv = agree(sel, wa, metric), agree(sel, wb, metric)
    wt = [1 / np.sqrt(len(it['pairs'])) if metric == 'seq' else 1.0 for it in sel]
    ub = sorted({it['burst'] for it in sel})
    bi = {b: k for k, b in enumerate(ub)}
    M = np.zeros((len(ub), 3))
    for it, (ha, na), (hb, _), w in zip(sel, A, Bv, wt):
        M[bi[it['burst']]] += [w * ha, w * hb, w * na]
    if M[:, 2].sum() == 0:
        return None
    t = M.sum(0)
    rng = np.random.default_rng(0)
    bs = []
    for _ in range(draws):
        s = M[rng.integers(0, len(ub), len(ub))].sum(0)
        if s[2] > 0:
            bs.append((s[1] - s[0]) / s[2])
    lo, hi = np.percentile(bs, [2.5, 97.5])
    npairs = int(sum(n for _, n in A))
    return t[0] / t[2], t[1] / t[2], lo, hi, npairs, len(ub)


def line(label, r):
    if r is None:
        return f'  {label:>22}: -'
    a, b, lo, hi, n, nb = r
    return f'  {label:>22}: {100 * a:5.1f} -> {100 * b:5.1f}  {100 * (b - a):+5.1f} [{100 * lo:+5.1f}, {100 * hi:+5.1f}]  ({n} pairs, {nb} bursts)'


ISO_G = {'iso<1600': 'iso<1600', '1600-5000': 'iso1600-5000', '>=6400': 'iso>=6400'}


def report(items, wa, wb, title, metric):
    print(f'\n-- {title} [{metric}]')
    for s in ('fdb', 'H', 'C', 'R', 'P', 'V1', 'V2'):
        print(line('set ' + s, boot_diff(items, wa, wb, metric, lambda it, s=s: it['src'] == s)))
    print(line('V1 + V2', boot_diff(items, wa, wb, metric, lambda it: it['src'] in ('V1', 'V2'))))
    for g, k in ISO_G.items():
        print(line('R ' + g, boot_diff(items, wa, wb, metric, lambda it, k=k: it['src'] == 'R' and it['iso'] == k)))
    for band in ('n1', 'n2', 'n3', 'n4', 'n5'):
        print(
            line('R ' + band, boot_diff(items, wa, wb, metric, lambda it, b=band: it['src'] == 'R' and it['band'] == b))
        )
    print(line('pooled H C P R V', boot_diff(items, wa, wb, metric, lambda it: it['src'] != 'fdb')))


def single_readings(items, title):
    """agreement of each stage-A reading alone (larger = sharper, centred) per set x band"""
    cols = {'tdm': 10, 'tdf': 8, 'les': 6, 'z_fa_tile75': 1, 'z_fa_p': 0, 'z_x_E': 2}
    print(f'\n-- single readings alone [{title}], unweighted agreement % (pairs)')
    keyf = {'set+band': lambda it: f'{it["src"]}:{it["band"]}'}
    G = collections.defaultdict(list)
    for it in items:
        G[keyf['set+band'](it)].append(it)
    for g in sorted(G):
        if not g.startswith(('R', 'H', 'fdb')):
            continue
        cells = []
        for nm, c in list(cols.items()) + [('ship', None), ('B', 'B')]:
            h = n = 0.0
            for it in G[g]:
                if c is None or c == 'B':
                    s = T.design(it, 0.0) @ w_of(SHIP if c is None else B)
                else:
                    D, _ = merged.centre(it['phi'])
                    s = D[:, c]
                for i, j in it['pairs']:
                    h += 1.0 if s[i] > s[j] else (0.5 if s[i] == s[j] else 0.0)
                    n += 1
            cells.append(f'{nm} {100 * h / n:5.1f}')
        print(f'  {g:>8} ({int(n)}): ' + ', '.join(cells))


def fit_arm(train, free, lam):
    w, al = T.fit(train, free, lam, 0.0)
    return w, al


def cv_arm(items, free, lam, folds=5, seed=0, lam_cv=False):
    """cross-fitted scores: per held-out item the weights of the fold that left it out -> list of w per item"""
    ub = sorted({it['burst'] for it in items})
    rng = np.random.default_rng(seed)
    rng.shuffle(ub)
    fo = {b: k % folds for k, b in enumerate(ub)}
    W = [None] * len(items)
    for k in range(folds):
        tr = [it for it in items if fo[it['burst']] != k]
        lm = T.choose(tr, free, seed + 1 + k, False)[0] if lam_cv else lam
        w, _ = T.fit(tr, free, lm, 0.0)
        for q, it in enumerate(items):
            if fo[it['burst']] == k:
                W[q] = w
    return W


def cv_report(items, W, title):
    """seq-metric held-out table of cross-fitted weights vs shipped (per item weights) and the adopt rule"""
    hits = {'F0': T.acc_items(items, w_of(SHIP), 0.0), 'X': [T.acc_items([it], w, 0.0)[0] for it, w in zip(items, W)]}
    res = T.table(items, hits, title)
    ok, r, worst, t3 = T.verdict_rule(res, 'X')
    rr = boot_diff_items(items, W, 'R')
    print(
        f'  rule: {"PASS" if ok else "fail"} all {100 * r[0]:+.1f} [{100 * r[1]:+.1f}, {100 * r[2]:+.1f}], worst band {100 * worst:+.1f}, '
        f'top3 {100 * t3:+.1f}; R {rr}'
    )


def boot_diff_items(items, W, src):
    sel = [(it, w) for it, w in zip(items, W) if it['src'] == src]
    if not sel:
        return '-'
    ub = sorted({it['burst'] for it, _ in sel})
    bi = {b: k for k, b in enumerate(ub)}
    M = np.zeros((len(ub), 3))
    for it, w in sel:
        (ha, na), (hb, _) = agree([it], w_of(SHIP), 'seq')[0], agree([it], w, 'seq')[0]
        wt = 1 / np.sqrt(len(it['pairs']))
        M[bi[it['burst']]] += [wt * ha, wt * hb, wt * na]
    rng = np.random.default_rng(0)
    bs = [(lambda s: (s[1] - s[0]) / s[2])(M[rng.integers(0, len(ub), len(ub))].sum(0)) for _ in range(2000)]
    t = M.sum(0)
    lo, hi = np.percentile(bs, [2.5, 97.5])
    return f'{100 * (t[1] - t[0]) / t[2]:+.1f} [{100 * lo:+.1f}, {100 * hi:+.1f}]'


def main():
    ap = argparse.ArgumentParser()
    for k in ('fvb', 'hc', 'set', 'disagree', 'picks', 'verdicts', 'dverdicts'):
        ap.add_argument('--' + k, required=True)
    ap.add_argument('--hpicks', action='append', required=True)
    ap.add_argument('--lams', type=float, nargs='+', default=[0.1, 10])
    a = ap.parse_args()
    fdb, _, _ = T.load_focusdb(a)
    sets = T.load_hc(a)
    allit = fdb + sets
    print('items per set', dict(collections.Counter(it['src'] for it in allit)))
    print(
        'pairs per set',
        {s: sum(len(it['pairs']) for it in allit if it['src'] == s) for s in ('fdb', 'H', 'C', 'R', 'P', 'V1', 'V2')},
    )
    # 1. reconcile: shipped vs B (merged15) on every set, both metrics
    for m in ('val', 'seq'):
        report(allit, w_of(SHIP), w_of(B), 'shipped merged14n -> B (merged15), fixed constants', m)
    # check: the design reproduces logit_crop's order on non-withheld pairs
    agr = tot = 0
    for it in sets:
        s, f = T.design(it, 0.0) @ w_of(SHIP), it['f_crop']
        for i, j in it['pairs']:
            if np.isfinite(f[i]) and np.isfinite(f[j]) and f[i] != f[j]:
                tot += 1
                agr += (s[i] > s[j]) == (f[i] > f[j])
    print(
        f'\ncheck: design @ shipped orders {agr}/{tot} non-withheld pairs as logit_crop (withholding changes the burst median)'
    )
    # 2. why: single readings
    single_readings(allit, 'all sets')
    # 3. variants on the 5-fold split by burst of fdb + H + C + R (R held out by the folds, or never fitted for the base pools)
    pool_all = [it for it in allit if it['src'] in FIT_SETS + ('R',)]
    evalset = [it for it in allit if it['src'] in EVAL_ONLY]
    for it in allit:
        it['X'] = T.design(it, 0.0)
    ub = sorted({it['burst'] for it in pool_all})
    rng = np.random.default_rng(0)
    rng.shuffle(ub)
    fo = {b: k % 5 for k, b in enumerate(ub)}
    rows = []
    for arm, K in combos().items():
        for pool in ('base', '+R', '+Rbal'):
            for lam in a.lams:
                W = [None] * len(pool_all)
                for k in range(5):
                    tr = [it for it in pool_all if fo[it['burst']] != k and in_pool(it, pool)]
                    sa = fit_combo(tr, K, lam, pool)
                    for q, it in enumerate(pool_all):
                        if fo[it['burst']] == k:
                            W[q] = w_of(sa)
                sa_all = fit_combo([it for it in pool_all if in_pool(it, pool)], K, lam, pool)
                rows.append((arm, pool, lam, W, sa_all))
                summarise(pool_all, evalset, W, sa_all, f'{arm} pool {pool} lambda {lam:g}')
    np.save(os.path.join(a.hc, '..', 'arms.npy'), {f'{r[0]}|{r[1]}|{r[2]}': r[4] for r in rows}, allow_pickle=True)


def combos():
    """free directions in STAGE_A space (rows of K over the 12 terms): B (4 Detail SNR weights), E (tdm, Lx_tdm), pivots: the change
    of the effective weight w + w_L Ln is d (L1 - Ln), zero at Ln = L1 (tdm and tdf, or tdm alone)"""
    e = np.eye(12)
    out = {'B': e[[8, 9, 10, 11]], 'E': e[[10, 11]]}
    for l1 in (0.5, 1.0, 1.5):
        out[f'pivot{l1:g}'] = np.array([l1 * e[10] - e[11], l1 * e[8] - e[9]])
        out[f'pivot{l1:g}-tdm'] = np.array([l1 * e[10] - e[11]])
    return out


def in_pool(it, pool):
    return it['src'] in FIT_SETS or (pool != 'base' and it['src'] == 'R')


def fit_combo(items, K, lam, pool):
    """pair logistic over the free directions K, offset = the shipped score at its logistic scale; ridge toward 0 in standardised units.
    Row weight 1 / sqrt(pairs of the burst); pool '+Rbal' scales each source (fdb, H, C, R) to the same total weight -> STAGE_A (12,)"""
    D, wt, src = [], [], []
    for it in items:
        X = it['X']
        w = 1 / np.sqrt(len(it['pairs']))
        for i, j in it['pairs']:
            D.append(X[i] - X[j])
            wt.append(w)
            src.append(it['src'])
    D, wt, src = np.array(D), np.array(wt), np.array(src)
    if pool == '+Rbal':
        for s in np.unique(src):
            wt[src == s] /= wt[src == s].sum()
    wt = wt / wt.sum() * len(items)
    W0 = w_of(SHIP)
    D, y, wt = np.vstack([D, -D]), np.concatenate([np.ones(len(D)), np.zeros(len(D))]), np.concatenate([wt, wt]) / 2
    f0 = D @ W0
    al = 1.0
    for _ in range(50):
        p = 1 / (1 + np.exp(-np.clip(al * f0, -30, 30)))
        al -= (wt * (p - y) * f0).sum() / ((wt * p * (1 - p) * f0 * f0).sum() + 1e-12)
    Z = D[:, :12] @ K.T
    sd = Z.std(axis=0)
    sd[sd == 0] = 1
    Z = Z / sd
    off = al * f0
    b = np.zeros(len(K))
    for _ in range(100):
        p = 1 / (1 + np.exp(-np.clip(Z @ b + off, -30, 30)))
        g = Z.T @ (wt * (p - y)) + lam * b
        H = (Z * (wt * p * (1 - p))[:, None]).T @ Z + lam * np.eye(len(K))
        st = np.linalg.solve(H, g)
        b -= st
        if np.abs(st).max() < 1e-9:
            break
    return SHIP + K.T @ (b / sd) / (al * -merged.STAGE_B[2])


def summarise(pool_all, evalset, W, sa, title):
    """held-out (cross-fitted) adopt-rule table on fdb + H + C + R and R / P+V lines"""
    hits = {
        'F0': T.acc_items(pool_all, w_of(SHIP), 0.0),
        'X': [T.acc_items([it], w, 0.0)[0] for it, w in zip(pool_all, W)],
    }
    import contextlib
    import io

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        res = T.table([it for it in pool_all], hits, title)
    ok, r, worst, t3 = T.verdict_rule(res, 'X')
    rr = boot_diff_items(pool_all, W, 'R')
    r6 = boot_diff_items(
        [it for it in pool_all if it['iso'] == 'iso>=6400'],
        [w for it, w in zip(pool_all, W) if it['iso'] == 'iso>=6400'],
        'R',
    )
    pv = boot_diff(evalset, w_of(SHIP), w_of(sa), 'val')
    bands = ' '.join(f'{g} {100 * res[g]["X"][0]:+.1f}' for g in ('n1', 'n2', 'n3', 'n4', 'n5') if g in res)
    eff = ' '.join(
        f'{nm} {SHIP[k]:+.2f}->{sa[k]:+.2f}' for k, nm in ((8, 'tdf'), (9, 'Lx_tdf'), (10, 'tdm'), (11, 'Lx_tdm'))
    )
    print(
        f'{title:>34}: {"PASS" if ok else "fail"} all {100 * r[0]:+.1f} [{100 * r[1]:+.1f}, {100 * r[2]:+.1f}] | {bands} | top3 {100 * t3:+.1f}'
        f' top1v2 {100 * res["top1v2"]["X"][0]:+.1f} | R {rr} | R>=6400 {r6} | P+V(val) {100 * (pv[1] - pv[0]):+.1f} | {eff}',
        flush=True,
    )


if __name__ == '__main__':
    main()
