#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research tool 2026-10-25 (one-shot refit spike) -- the near-miss grades (set N, owner's HUMAN grades of 2026-10-12) against the arms.

Frames: _scratch/nn-design/tables/N.csv (200 main frames; the 9 frames of burst park1-b206 are the sensitivity set and are dropped from
the main numbers, per notes/2026-10-12-raw-signal-for-algos.md section 9), joined to the records.json of the af_field passes of park1,
park30sep and cam0929-card1 at this commit (the AF-box rows the owner's grades were taken on). Grades are never fitted on.
  within-burst pairs: sharp against slight-or-soft (binary), a tie counts 0.5; scores A0 = the runtime burst rank (mg_rank) and S; arms =
  -u_fb, -u_one, S. Burst-level bootstrap 95 % CI (2000 draws), paired differences to A0 on the same draws.
  pooled AUC of S (sharp against slight-or-soft over all frames), bootstrap over bursts.

usage: nearmiss.py --work DIR --coefs coefs.json --cfg A1 --cfg A2 ...   (needs MAGPIE_DATA)"""

import argparse
import csv
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)
import arms  # noqa: E402
import evalarms  # noqa: E402

DATA = os.environ.get('MAGPIE_DATA', '')
DIRS = {
    'park1': 'fit_park1',
    'park30sep': 'fit_park30sep',
    'cam0929-card1': 'fit_cam0929-card1',
}  # shoot folder -> work subfolder
SENS = 'park1-b206'  # burst 01, the sensitivity set


def load(work):
    """the N frames with a record -> list of dict(burst, y (1 sharp), recs index data)"""
    recs = {}
    for shoot, sub in DIRS.items():
        p = os.path.join(work, sub, 'records.json')
        if os.path.isfile(p):
            for r in evalarms.load(work, sub):
                recs[r['key']] = r
    out, miss = [], 0
    with open(os.path.join(DATA, '_scratch', 'nn-design', 'tables', 'N.csv'), newline='', encoding='utf-8') as f:
        for r in csv.DictReader(f):
            parts = r['path'].split('/')
            rec = recs.get(parts[-2] + '/' + parts[-1])
            if rec is None:
                miss += 1
                continue
            out.append(dict(burst=r['burst'], y=1 if r['grade'] == 'sharp' else 0, rec=rec))
    print(f'N frames joined: {len(out)}; {miss} N rows without a rated record (unrated frame or pass not run)')
    return out


def pair_idx(rows):
    """(i, j, burst) for every within-burst pair of a sharp frame i and a not-sharp frame j"""
    out = []
    for b in sorted({r['burst'] for r in rows}):
        ix = [k for k, r in enumerate(rows) if r['burst'] == b]
        for i in ix:
            for j in ix:
                if rows[i]['y'] == 1 and rows[j]['y'] == 0:
                    out.append((i, j, b))
    return out


def pair_acc(s, pr):
    """per pair 1 / 0.5 / 0 that the sharp frame scores higher; NaN when a score is missing"""
    a = np.array([s[i] - s[j] for i, j, _ in pr])
    return np.where(np.isnan(a), np.nan, np.where(a > 0, 1.0, np.where(a == 0, 0.5, 0.0)))


def auc(s, y):
    """AUC of s for y (1 = sharp), ties 0.5"""
    p, n = s[y == 1], s[y == 0]
    if not len(p) or not len(n):
        return np.nan
    d = p[:, None] - n[None, :]
    return float(((d > 0) + 0.5 * (d == 0)).mean())


def boot_pairs(v, bursts, ref=None, draws=2000, seed=1):
    """mean of v (or v - ref) over pairs with a burst-level bootstrap -> (point, lo, hi)"""
    x = v if ref is None else v - ref
    ok = ~np.isnan(x)
    ub = sorted(set(bursts))
    bi = np.array([ub.index(b) for b in bursts])
    n = np.bincount(bi[ok], minlength=len(ub))
    k = np.bincount(bi[ok], weights=x[ok], minlength=len(ub))
    rng = np.random.default_rng(seed)
    ix = rng.integers(0, len(ub), size=(draws, len(ub)))
    ns, ks = n[ix].sum(1), k[ix].sum(1)
    q = np.percentile(ks[ns > 0] / ns[ns > 0], [2.5, 97.5])
    return k.sum() / n.sum(), q[0], q[1], int(n.sum())


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--work', required=True)
    ap.add_argument('--coefs')
    ap.add_argument('--cfg', action='append', default=[])
    ap.add_argument('--draws', type=int, default=2000)
    a = ap.parse_args()
    coefs = json.load(open(a.coefs, encoding='utf-8')) if a.coefs else None
    rows = [r for r in load(a.work) if r['burst'] != SENS]
    recs = [r['rec'] for r in rows]
    y = np.array([r['y'] for r in rows])
    print(
        f'main set: {len(rows)} frames, sharp {int(y.sum())}, not sharp {int((1 - y).sum())}, bursts {len({r["burst"] for r in rows})}'
    )
    sc = {
        'A0 rank (-mg_rank)': np.array([np.nan if r.get('rank') is None else -r['rank'] for r in recs]),
        'A0 S': np.array([r['score'] for r in recs]),
    }
    for c in a.cfg:
        arm, _, sw = c.partition(':')
        cf = fill = None
        if arm == 'A2':
            cf, fill = np.array(coefs[sw or 'none']['coef']), tuple(coefs[sw or 'none']['fill'])
        lv = arms.levels([r['feats'] for r in recs], arm, cf, fill, sw or None)
        sc[f'{c} -u_fb'] = -lv['u_fb']
        sc[f'{c} -u_one'] = -lv['u_one']
        sc[f'{c} S'] = lv['S']
    pr = pair_idx(rows)
    bu = [b for _, _, b in pr]
    print(f'binary pairs (sharp vs not sharp, within burst): {len(pr)}')
    print(
        '\n| score | pair accuracy % [95 % CI] | paired diff to A0 rank, pts | paired diff to A0 S, pts |\n|---|---|---|---|'
    )
    base = {k: pair_acc(sc[k], pr) for k in sc}
    for k, v in base.items():
        p = boot_pairs(v, bu, draws=a.draws)
        d1 = boot_pairs(v, bu, base['A0 rank (-mg_rank)'], a.draws)
        d2 = boot_pairs(v, bu, base['A0 S'], a.draws)
        print(
            f'| {k} | {100 * p[0]:.1f} [{100 * p[1]:.1f}, {100 * p[2]:.1f}] (n {p[3]}) | {100 * d1[0]:+.1f} [{100 * d1[1]:+.1f}, {100 * d1[2]:+.1f}] | {100 * d2[0]:+.1f} [{100 * d2[1]:+.1f}, {100 * d2[2]:+.1f}] |'
        )
    print('\npooled AUC of S, sharp vs not sharp (all frames; bootstrap over bursts)')
    ub = sorted({r['burst'] for r in rows})
    bi = np.array([ub.index(r['burst']) for r in rows])
    rng = np.random.default_rng(2)
    draws = [rng.integers(0, len(ub), len(ub)) for _ in range(a.draws)]
    for k in sc:
        if not k.endswith(' S'):
            continue
        s = sc[k]
        ok = ~np.isnan(s)
        pt = auc(s[ok], y[ok])
        bs = []
        for d in draws:
            ix = np.concatenate([np.where(bi == b)[0] for b in d])
            ix = ix[ok[ix]]
            bs.append(auc(s[ix], y[ix]))
        q = np.nanpercentile(bs, [2.5, 97.5])
        print(f'  {k:12s} AUC {pt:.3f} [{q[0]:.3f}, {q[1]:.3f}]  n {int(ok.sum())}')


if __name__ == '__main__':
    main()
