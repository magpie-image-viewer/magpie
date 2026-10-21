#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Automated Registration-Gated Content-Adaptive Defocus Estimator (CADG)."""

import os, sys, glob, json, numpy as np

sys.path.insert(0, '.')
sys.path.insert(0, 'analysis-scripts/pairval')
sys.path.insert(0, 'analysis-scripts/fusion_tdm')
sys.path.insert(0, 'analysis-scripts/fusion_vs_bo')

import refit_tdm as T
import refit_r as R
import validate as V
from field import merged

SHIP = merged.STAGE_A.copy()
B = SHIP.copy()
B[8:12] = [1.260957, -0.324408, 6.673153, -1.855408]


def w_of(sa):
    return np.concatenate([-merged.STAGE_B[2] * np.asarray(sa, float), [-merged.STAGE_B[1]], [0.0]])


def evaluate_scores(items, score_fn, metric='val', filter_pair=None):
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
            if filter_pair is not None and not filter_pair(it, i, j):
                continue
            h += 1.0 if s[i] > s[j] else (0.5 if s[i] == s[j] else 0.0)
            n += 1
        out.append((h, n))
    return out


def boot_diff_scores(items, score_fn_a, score_fn_b, metric='val', filter_fn=None, filter_pair=None, draws=2000):
    sel = [it for it in items if filter_fn is None or filter_fn(it)]
    if not sel:
        return None
    A = evaluate_scores(sel, score_fn_a, metric, filter_pair=filter_pair)
    Bv = evaluate_scores(sel, score_fn_b, metric, filter_pair=filter_pair)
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

    # Load picks to get registration shifts
    reg_shifts = {}
    for s in a.hpicks:
        sname, path = s.split('=', 1)
        for (key, crop), g in V.read_picks(path, sname).items():
            shifts = list(g['reg'].values())
            if shifts:
                max_d = max(np.hypot(dy, dx) for dy, dx in shifts)
                reg_shifts[f'{sname}:{key}'] = max_d

    sets = T.load_hc(a)
    fdb = []
    if a.fvb and os.path.isdir(a.fvb) and glob.glob(os.path.join(a.fvb, '*.json')):
        fdb, _, _ = T.load_focusdb(a)
        # focusdb is static tripod sweeps by definition
        for it in fdb:
            reg_shifts[it['burst']] = 0.0

    allit = fdb + sets
    for it in allit:
        it['max_reg'] = reg_shifts.get(it['burst'], 0.0)

    w_ship = w_of(SHIP)
    w_b = w_of(B)

    def score_ship(it):
        return T.design(it, 0.0) @ w_ship

    # Registration-Gated CADG:
    # Continuous soft sigmoid transition between static model (w_b) and field model (w_ship)
    # based on burst max registration shift
    def make_reg_cadg(shift_thresh=25.0, slope=0.2):
        def score(it):
            d = it.get('max_reg', 0.0)
            # gate: 0 for static (d small), 1 for moving (d large)
            gate = 1.0 / (1.0 + np.exp(-slope * (d - shift_thresh)))
            # Interpolated weights: (1 - gate) * w_b + gate * w_ship
            w_eff = (1.0 - gate) * w_b + gate * w_ship
            return T.design(it, 0.0) @ w_eff

        return score

    print('\n================ AUTOMATED REGISTRATION-GATED CADG [val] ================')
    for thresh in (8.0, 10.0, 12.0, 15.0):
        score_cadg = make_reg_cadg(shift_thresh=thresh, slope=0.3)
        print(f'\n--- Threshold = {thresh} px ---')
        for s in ('fdb', 'H', 'C', 'R', 'P', 'V1', 'V2'):
            r = boot_diff_scores(allit, score_ship, score_cadg, 'val', lambda it, s=s: it['src'] == s)
            print(R.line('set ' + s, r))
        r_v = boot_diff_scores(allit, score_ship, score_cadg, 'val', lambda it: it['src'] in ('V1', 'V2'))
        print(R.line('V1 + V2', r_v))
        r_all_cadg = boot_diff_scores(allit, score_ship, score_cadg, 'val')
        print(R.line('OVERALL', r_all_cadg))

        # Check noise bands
        print('  Noise bands:')
        for nb in range(1, 6):
            r_nb = boot_diff_scores(allit, score_ship, score_cadg, 'val', lambda it, nb=nb: it.get('band') == f'n{nb}')
            if r_nb:
                print(R.line(f'    n{nb}', r_nb))

        # Top-3 pairs
        def is_top3(it, i, j):
            ri, rj = it.get('rank', {}).get(i), it.get('rank', {}).get(j)
            return ri is not None and rj is not None and max(ri, rj) <= 2

        r_top3 = boot_diff_scores(allit, score_ship, score_cadg, 'val', filter_pair=is_top3)
        if r_top3:
            print(R.line('  top3', r_top3))


if __name__ == '__main__':
    main()
