#!/usr/bin/env python3
"""Screen-calibrated thresholds carried to the field. Threshold = Youden-optimal cut between in focus
(|err| <= 1 DOF/2) and out (|err| > 2) on screen dev cr3, at the clean level and pooled over all stress
levels (noise 3200/6400/12800, low contrast, clutter). Then applied unchanged to the user's anchor2
field ratings (sharp vs slight + soft): sensitivity, specificity, balanced accuracy, cluster bootstrap
over bursts. anchor2 is not used to set anything here.

usage: python3 analysis-scripts/sharp2/thresh_transfer.py [--boot 1000]
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import argparse, os, pickle, sys
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import stats  # noqa: E402
from anchor_eval import A2  # noqa: E402

C = f'{PATHS.DATA}/_sharp2_cache'


def screen():
    rows = []
    for p in ('pts_all_v1.pkl', 'pts_dev_clut.pkl'):
        for r in pickle.load(open(f'{C}/{p}', 'rb')):
            s = stats.summarise(r['w'].astype(np.float64), r['a'].astype(np.float64), r['per_fit'], r['side'])
            rows.append(dict(id=r['id'], level=r['level'], at25=s['at0.25']))
    w = pd.DataFrame(rows)
    o = pd.concat([pd.read_pickle(f'{C}/{p}') for p in ('ev_dev3.pkl', 'ev_dev_clut_old.pkl')], ignore_index=True)
    o = o[o.cand == 'old'][['id', 'level', 'box_es60']].rename(columns={'box_es60': 'es'})
    t = pd.read_pickle(f'{C}/set.pkl')
    d = w.merge(o, on=['id', 'level']).merge(t[['id', 'takeoff', 'split', 'group', 'aerr']], on='id')
    d = d[(d.split == 'dev') & (d.group == 'cr3') & ((d.aerr <= 1) | (d.aerr > 2))]
    d['y'] = (d.aerr <= 1).astype(int)
    return d


def youden(s, y, sign):
    """best cut on sign*s (higher = sharper); NaN counts as not sharp"""
    v = np.where(np.isfinite(s), sign * s, -np.inf)
    cand = np.unique(v[np.isfinite(v)])
    cand = np.quantile(cand, np.linspace(0.01, 0.99, 400))
    P, N = y.sum(), (1 - y).sum()
    j = [(v[y == 1] >= c).sum() / P + (v[y == 0] < c).sum() / N - 1 for c in cand]
    return sign * cand[int(np.argmax(j))]


def rates(s, y, cut, sign):
    v = np.where(np.isfinite(s), sign * s, -np.inf)
    pred = v >= sign * cut
    se = pred[y == 1].mean()
    sp = (~pred[y == 0]).mean()
    return se, sp, (se + sp) / 2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--boot', type=int, default=1000)
    a = ap.parse_args()
    rng = np.random.default_rng(3)
    d = screen()
    A = pd.read_csv(A2, usecols=['dir', 'file', 'band', 'rating', 'es'])
    S = pd.read_csv(f'{C}/anchor2_scores_v1.csv')[['dir', 'file', 'at0.25']].rename(columns={'at0.25': 'at25'})
    F = pd.read_csv(f'{PATHS.REPO}/field/park1/frames.csv', usecols=['dir', 'file', 'burst'], low_memory=False)
    f = A.merge(S, on=['dir', 'file']).merge(F, on=['dir', 'file'])
    f = f[f.rating.isin(['sharp', 'slight', 'soft'])]
    yf = (f.rating == 'sharp').astype(int).values
    ub = f.burst.unique()
    fb = [np.concatenate([np.flatnonzero(f.burst.values == k) for k in rng.choice(ub, len(ub))]) for _ in range(a.boot)]
    tk = d.takeoff.unique()
    for col, sign in (('es', 1), ('at25', -1)):
        for nm, dd in (('clean', d[d.level == 0]), ('all levels', d)):
            cut = youden(dd[col].values, dd.y.values, sign)
            g = {k: np.flatnonzero(dd.takeoff.values == k) for k in tk}
            cb = []
            for _ in range(min(a.boot, 200)):
                i = np.concatenate([g[k] for k in rng.choice(tk, len(tk)) if k in g])
                cb.append(youden(dd[col].values[i], dd.y.values[i], sign))
            se0, sp0, ba0 = rates(dd[col].values, dd.y.values, cut, sign)
            se, sp, ba = rates(f[col].values, yf, cut, sign)
            bb = np.array([rates(f[col].values[i], yf[i], cut, sign) for i in fb])
            lo, hi = np.nanpercentile(bb, [2.5, 97.5], axis=0)
            print(
                f'{col:5s} screen cut ({nm:10s}) {cut:.3f} [{np.percentile(cb, 2.5):.3f},{np.percentile(cb, 97.5):.3f}]  '
                f'screen se {se0:.2f} sp {sp0:.2f} | anchor2 se {se:.2f} [{lo[0]:.2f},{hi[0]:.2f}] sp {sp:.2f} [{lo[1]:.2f},{hi[1]:.2f}] '
                f'bal.acc {ba:.2f} [{lo[2]:.2f},{hi[2]:.2f}]'
            )
    for cut in (0.20,):
        se, sp, ba = rates(f['es'].values, yf, cut, 1)
        print(
            f'es fixed cut {cut} (suggested by the coordinator from anchor2 itself, in-sample): se {se:.2f} sp {sp:.2f} bal.acc {ba:.2f}'
        )


if __name__ == '__main__':
    main()
