#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Evaluation of new single-frame STAGE_A weights on full human ground truth."""

import os, sys, glob, json, numpy as np

sys.path.insert(0, '.')
sys.path.insert(0, 'analysis-scripts/pairval')
sys.path.insert(0, 'analysis-scripts/fusion_tdm')
sys.path.insert(0, 'analysis-scripts/fusion_vs_bo')

import refit_tdm as T
import refit_r as R
from field import merged

SHIP_ORIG = np.array(
    [
        0.118275163344096,
        0.9967567509197369,
        -0.01485877086193905,
        -0.14583832690149462,
        -0.32511711012482036,
        -0.03615350234809596,
        3.343913080160574,
        -1.7336143849902974,
        2.567441871868113,
        -0.5820573675910928,
        2.967161409259038,
        -0.1198516829206174,
    ]
)

STAGE_A_NEW = merged.STAGE_A.copy()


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

    sets = T.load_hc(a)
    fdb = []
    if a.fvb and os.path.isdir(a.fvb) and glob.glob(os.path.join(a.fvb, '*.json')):
        fdb, _, _ = T.load_focusdb(a)

    allit = fdb + sets

    w_old = w_of(SHIP_ORIG)
    w_new = w_of(STAGE_A_NEW)

    def score_old(it):
        return T.design(it, 0.0) @ w_old

    def score_new(it):
        return T.design(it, 0.0) @ w_new

    print('\n================ NEW SINGLE-FRAME STAGE_A EVALUATION [val] ================')
    for s in ('fdb', 'H', 'C', 'R', 'P', 'V1', 'V2'):
        r = boot_diff_scores(allit, score_old, score_new, 'val', lambda it, s=s: it['src'] == s)
        print(R.line('set ' + s, r))
    r_v = boot_diff_scores(allit, score_old, score_new, 'val', lambda it: it['src'] in ('V1', 'V2'))
    print(R.line('V1 + V2', r_v))
    r_all = boot_diff_scores(allit, score_old, score_new, 'val')
    print(R.line('OVERALL', r_all))

    # Noise bands
    print('  Noise bands:')
    for nb in range(1, 6):
        r_nb = boot_diff_scores(allit, score_old, score_new, 'val', lambda it, nb=nb: it.get('band') == f'n{nb}')
        if r_nb:
            print(R.line(f'    n{nb}', r_nb))

    # Top-3 pairs
    def is_top3(it, i, j):
        ri, rj = it.get('rank', {}).get(i), it.get('rank', {}).get(j)
        return ri is not None and rj is not None and max(ri, rj) <= 2

    r_top3 = boot_diff_scores(allit, score_old, score_new, 'val', filter_pair=is_top3)
    if r_top3:
        print(R.line('  top3', r_top3))


if __name__ == '__main__':
    main()
