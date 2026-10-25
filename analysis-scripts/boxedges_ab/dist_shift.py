#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research spike 2026-10-25 (sparrow, Box Edges A/B): distribution shift of fa_tile75 between the arms against the
standardisation constants of field/merged.py (MAIN mu 0.20441 sd 0.04790; J5 mu 0.24913 sd 0.06119, read when box_src is jpeg), over the
frames of the card stacks, the old clean stacks and the diag frames. Prints per set and box_src: n, mean, sd, the mean z against the
constants, and paired B-A mean and sd of the difference (in sd units of the constants). Also the paired shift of the old stacks' s_crop
(the shown score before the Noise Ceiling, from score_stacks.py). Nothing is fitted.

usage: python dist_shift.py --card-a DIR --card-b DIR --old-a DIR --old-b DIR --diag-a JSON --diag-b JSON"""

import argparse
import glob
import json
import math
import os

import numpy as np

CONST = {
    'raw': (0.20440839658844565, 0.047903152468782566),
    'jpeg': (0.2491321812058849, 0.06118594969170665),
}  # merged.py MAIN z / J5 mu, sd


def fin(v):
    return v is not None and isinstance(v, (int, float)) and math.isfinite(v)


def load_scores(d):
    """{(file, frame name): pair dict} of a scores dir (card: <dir>/scores, old: <dir>/scores)"""
    out = {}
    for fp in sorted(glob.glob(os.path.join(d, 'scores', '*.json'))):
        j = json.load(open(fp))
        for f in j['frames']:
            out[(os.path.basename(fp), f['name'], f.get('path'))] = f.get('pair') or {}
    return out


def load_diag(fp):
    out = {}
    for r in json.load(open(fp)):
        out[(r['path'],)] = dict(fa_tile75=r.get('in_fa_tile75'), box_src=r.get('box_src'))
    return out


def stats(label, A, B, key='fa_tile75'):
    ks = sorted(set(A) & set(B), key=str)
    for src in ('raw', 'jpeg'):
        mu, sd = CONST[src]
        a = np.array([A[k].get(key) for k in ks if fin(A[k].get(key)) and A[k].get('box_src') == src], float)
        b = np.array([B[k].get(key) for k in ks if fin(B[k].get(key)) and B[k].get('box_src') == src], float)
        both = [
            k
            for k in ks
            if fin(A[k].get(key)) and fin(B[k].get(key)) and A[k].get('box_src') == src and B[k].get('box_src') == src
        ]
        if not len(a) and not len(b):
            continue
        d = np.array([B[k][key] - A[k][key] for k in both], float)
        ms = lambda x: f'{x.mean():.4f} sd {x.std(ddof=1) if len(x) > 1 else float("nan"):.4f}' if len(x) else 'n/a'  # noqa: E731
        za = (a.mean() - mu) / sd if len(a) else float('nan')
        zb = (b.mean() - mu) / sd if len(b) else float('nan')
        print(
            f'{label} | {src} | A n={len(a)} mean/sd {ms(a)} z_mean {za:+.2f} | B n={len(b)} mean/sd {ms(b)} z_mean {zb:+.2f} | '
            f'paired n={len(d)} B-A mean {d.mean() if len(d) else float("nan"):+.4f} ({d.mean() / sd if len(d) else float("nan"):+.2f} sd) '
            f'sd {d.std(ddof=1) if len(d) > 1 else float("nan"):.4f}; constants mu {mu:.4f} sd {sd:.4f}'
        )


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    for k in ('card-a', 'card-b', 'old-a', 'old-b', 'diag-a', 'diag-b'):
        ap.add_argument('--' + k, required=True)
    a = ap.parse_args()
    print('# fa_tile75 distribution shift, arm A (offset 0) vs arm B (16 grids)\n')
    ca, cb = load_scores(a.card_a), load_scores(a.card_b)
    oa, ob = load_scores(a.old_a), load_scores(a.old_b)
    da, db = load_diag(a.diag_a), load_diag(a.diag_b)
    stats('card', ca, cb)
    stats('old', oa, ob)
    stats('diag', da, db)
    allA = {('c',) + k: v for k, v in ca.items()}
    allA.update({('o',) + k: v for k, v in oa.items()})
    allA.update({('d',) + k: v for k, v in da.items()})
    allB = {('c',) + k: v for k, v in cb.items()}
    allB.update({('o',) + k: v for k, v in ob.items()})
    allB.update({('d',) + k: v for k, v in db.items()})
    stats('all', allA, allB)
    print(
        '\n# old stacks: paired shift of the shown crop score s_crop and of the model logit_crop (merged27 on the arm values)'
    )
    ks = sorted(set(oa) & set(ob), key=str)
    for key in ('s_crop', 'logit_crop', 'p_crop'):
        d = np.array([ob[k][key] - oa[k][key] for k in ks if fin(oa[k].get(key)) and fin(ob[k].get(key))], float)
        print(
            f'{key}: n={len(d)} B-A mean {d.mean():+.4f} sd {d.std(ddof=1):.4f} |diff|>1 point: {(np.abs(d) > 1).sum()}'
            if len(d)
            else key + ': n/a'
        )


if __name__ == '__main__':
    main()
