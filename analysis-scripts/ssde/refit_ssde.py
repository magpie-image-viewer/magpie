#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""research tool 2026-10-21 -- Scale-Space Defocus Estimator (SSDE) and Edge-Protected Detail fits.
Evaluates novel sharpness directions against human ground truth on all available sets.
"""

import argparse
import collections
import glob
import io
import json
import math
import os
import sys
import contextlib

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'pairval'))
sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'fusion_tdm'))
sys.path.insert(0, os.path.join(REPO, 'analysis-scripts', 'fusion_vs_bo'))

import refit_tdm as T
import refit_r as R
import fvb_lib as FL
from field import merged, pairs

SHIP = merged.STAGE_A.copy()
B = SHIP.copy()
B[8:12] = [1.260957, -0.324408, 6.673153, -1.855408]
FIT_SETS = ('fdb', 'H', 'C')
EVAL_ONLY = ('P', 'V1', 'V2')


def w_of(sa):
    return np.concatenate([-merged.STAGE_B[2] * np.asarray(sa, float), [-merged.STAGE_B[1]], [0.0]])


def define_combos():
    e = np.eye(12)
    # 0: z_fa_p, 1: z_fa_tile75, 2: z_x_E, 3: Lx_z_fa_p, 4: Lx_z_fa_tile75, 5: Lx_z_x_E
    # 6: les, 7: Lx_les, 8: tdf, 9: Lx_tdf, 10: tdm, 11: Lx_tdm
    out = {
        # Baseline candidate B
        'B_detail': e[[8, 9, 10, 11]],
        # Edge-protected Detail: les + tdf + tdm
        'SSDE_edge_detail': e[[6, 7, 8, 9, 10, 11]],
        # Tile + Edge + Detail: fa_tile75 + les + tdf + tdm
        'SSDE_all_detail': e[[1, 4, 6, 7, 8, 9, 10, 11]],
        # Coupled Spectral Slope: tdm increases while tdf/les compensate
        'SSDE_slope_comp': np.array(
            [
                e[10] - e[8],  # tdm - tdf
                e[11] - e[9],  # Lx_tdm - Lx_tdf
                e[6],  # les
                e[7],  # Lx_les
            ]
        ),
        # Balanced pivot: pivots of tdm and les
        'SSDE_pivot_edge': np.array(
            [
                1.0 * e[10] - e[11],  # tdm pivot
                1.0 * e[8] - e[9],  # tdf pivot
                1.0 * e[6] - e[7],  # les pivot
            ]
        ),
    }
    return out


def in_pool(it, pool):
    return it['src'] in FIT_SETS or (pool != 'base' and it['src'] == 'R')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--hc', required=True)
    ap.add_argument('--fvb', default='')
    ap.add_argument('--set', default='')
    ap.add_argument('--disagree', default='')
    ap.add_argument('--picks', default='')
    ap.add_argument('--verdicts', default='')
    ap.add_argument('--dverdicts', default='')
    ap.add_argument('--hpicks', action='append', required=True)
    ap.add_argument('--lams', type=float, nargs='+', default=[0.5, 1.0, 2.0, 5.0, 10.0])
    a = ap.parse_args()

    sets = T.load_hc(a)
    fdb = []
    if a.fvb and os.path.isdir(a.fvb) and glob.glob(os.path.join(a.fvb, '*.json')):
        fdb, _, _ = T.load_focusdb(a)
    allit = fdb + sets

    print(f'Total items: {len(allit)}, fdb: {len(fdb)}, other: {len(sets)}')
    print(
        'Pairs per set:',
        {s: sum(len(it['pairs']) for it in allit if it['src'] == s) for s in ('fdb', 'H', 'C', 'R', 'P', 'V1', 'V2')},
    )

    # Prepare designs
    for it in allit:
        it['X'] = T.design(it, 0.0)

    pool_all = [it for it in allit if it['src'] in FIT_SETS + ('R',)]
    evalset = [it for it in allit if it['src'] in EVAL_ONLY]

    ub = sorted({it['burst'] for it in pool_all})
    rng = np.random.default_rng(0)
    rng.shuffle(ub)
    fo = {b: k % 5 for k, b in enumerate(ub)}

    combos = define_combos()
    print('\nEvaluating Combinations across pools and lambdas:')
    for arm, K in combos.items():
        print(f'\n=== ARM: {arm} ===')
        for pool in ('+R', '+Rbal'):
            for lam in a.lams:
                W = [None] * len(pool_all)
                for k in range(5):
                    tr = [it for it in pool_all if fo[it['burst']] != k and in_pool(it, pool)]
                    sa = R.fit_combo(tr, K, lam, pool)
                    for q, it in enumerate(pool_all):
                        if fo[it['burst']] == k:
                            W[q] = w_of(sa)
                sa_all = R.fit_combo([it for it in pool_all if in_pool(it, pool)], K, lam, pool)
                R.summarise(pool_all, evalset, W, sa_all, f'{arm} {pool} lam={lam:g}')


if __name__ == '__main__':
    main()
