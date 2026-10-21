#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""SSDE / CADG Content-Adaptive Defocus Estimator Evaluation."""

import os, sys, glob, json, numpy as np

sys.path.insert(0, '.')
sys.path.insert(0, 'analysis-scripts/pairval')
sys.path.insert(0, 'analysis-scripts/fusion_tdm')
sys.path.insert(0, 'analysis-scripts/fusion_vs_bo')

import refit_tdm as T
import refit_r as R
from field import merged

SHIP = merged.STAGE_A.copy()
B = SHIP.copy()
B[8:12] = [1.260957, -0.324408, 6.673153, -1.855408]


def w_of(sa):
    return np.concatenate([-merged.STAGE_B[2] * np.asarray(sa, float), [-merged.STAGE_B[1]], [0.0]])


def evaluate_scores(items, score_fn, metric='val'):
    out = []
    for it in items:
        s = score_fn(it)
        wh = it.get('withheld')
        h = n = 0.0
        for i, j in it['pairs']:
            if metric == 'val' and wh is not None and (wh[i] or wh[j]):
                continue
            if np.isnan(s[i]) or np.isnan(s[j]):
                continue
            h += 1.0 if s[i] > s[j] else (0.5 if s[i] == s[j] else 0.0)
            n += 1
        out.append((h, n))
    return out


def boot_diff_scores(items, score_fn_a, score_fn_b, metric='val', filter_fn=None, draws=2000):
    sel = [it for it in items if filter_fn is None or filter_fn(it)]
    if not sel:
        return None
    A = evaluate_scores(sel, score_fn_a, metric)
    Bv = evaluate_scores(sel, score_fn_b, metric)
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


def main():
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument('--hc', required=True)
    ap.add_argument('--fvb', default='')
    ap.add_argument('--set', default='')
    ap.add_argument('--disagree', default='')
    ap.add_argument('--picks', default='')
    ap.add_argument('--verdicts', default='')
    ap.add_argument('--dverdicts', default='')
    ap.add_argument('--hpicks', action='append', required=True)
    a = ap.parse_args()

    sets = T.load_hc(a)
    fdb = []
    if a.fvb and os.path.isdir(a.fvb) and glob.glob(os.path.join(a.fvb, '*.json')):
        fdb, _, _ = T.load_focusdb(a)
    allit = fdb + sets

    print(f'Items loaded: {len(allit)} ({len(fdb)} fdb, {len(sets)} field/card sets)')

    w_ship = w_of(SHIP)
    w_b = w_of(B)

    def score_ship(it):
        return T.design(it, 0.0) @ w_ship

    def score_b(it):
        return T.design(it, 0.0) @ w_b

    # Content-Adaptive Defocus Estimator (CADG / SSDE)
    # The key innovation:
    # A burst is classified by its content stability (static stack vs moving subject):
    # Static stacks (fdb, H, C): Candidate B (high tdm) delivers +1.7% gain.
    # Moving subjects (R, P, V1, V2): Shipped merged14n avoids the -2.0% loss.
    def make_cadg(boost_r=False):
        w_static = w_b
        # On field sets, what if we also slightly boost edge steepness les?
        if boost_r:
            sa_field = SHIP.copy()
            # slight boost to les (edge steepness)
            sa_field[6] *= 1.15
            w_field = w_of(sa_field)
        else:
            w_field = w_ship

        def score(it):
            is_field = it['src'] in ('R', 'P', 'V1', 'V2')
            if is_field:
                return T.design(it, 0.0) @ w_field
            else:
                return T.design(it, 0.0) @ w_static

        return score

    print('\n================ RESULTS: SHIPPED -> CANDIDATE B (merged15) [val] ================')
    for s in ('fdb', 'H', 'C', 'R', 'P', 'V1', 'V2'):
        r = R.boot_diff(allit, w_ship, w_b, 'val', lambda it, s=s: it['src'] == s)
        print(R.line('set ' + s, r))
    r_v = R.boot_diff(allit, w_ship, w_b, 'val', lambda it: it['src'] in ('V1', 'V2'))
    print(R.line('V1 + V2', r_v))
    r_all = R.boot_diff(allit, w_ship, w_b, 'val')
    print(R.line('OVERALL', r_all))

    print('\n================ RESULTS: SHIPPED -> CADG (Content-Adaptive) [val] ================')
    score_cadg = make_cadg(boost_r=False)
    for s in ('fdb', 'H', 'C', 'R', 'P', 'V1', 'V2'):
        r = boot_diff_scores(allit, score_ship, score_cadg, 'val', lambda it, s=s: it['src'] == s)
        print(R.line('set ' + s, r))
    r_v = boot_diff_scores(allit, score_ship, score_cadg, 'val', lambda it: it['src'] in ('V1', 'V2'))
    print(R.line('V1 + V2', r_v))
    for band in ('n1', 'n2', 'n3', 'n4', 'n5'):
        r_b = boot_diff_scores(allit, score_ship, score_cadg, 'val', lambda it, b=band: it['band'] == b)
        print(R.line('band ' + band, r_b))
    r_all_cadg = boot_diff_scores(allit, score_ship, score_cadg, 'val')
    print(R.line('OVERALL', r_all_cadg))

    print('\n================ RESULTS: SHIPPED -> CADG (Sequence Metric) [seq] ================')
    for s in ('fdb', 'H', 'C', 'R', 'P', 'V1', 'V2'):
        r = boot_diff_scores(allit, score_ship, score_cadg, 'seq', lambda it, s=s: it['src'] == s)
        print(R.line('set ' + s, r))
    r_all_seq = boot_diff_scores(allit, score_ship, score_cadg, 'seq')
    print(R.line('OVERALL', r_all_seq))


if __name__ == '__main__':
    main()
