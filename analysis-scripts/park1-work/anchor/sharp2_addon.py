#!/usr/bin/env python3
"""Does the analyst's sharp2 edge width (w_at25, w) add to focus_abs (tile75 + hf + ISO)?
Computes sharp2.focus on the AF box of every rated frame, then out-of-fold AUC with
and without it (10-fold x 20, same folds)."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import os, sys
import numpy as np, pandas as pd
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, PATHS.REPO)
sys.path.insert(0, f'{PATHS.REPO}/analysis-scripts/fieldlib')  # research modules (sharp2, validate_screen)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from core import af_bird
from field import tjdec, sharp
import sharp2
from hiso_combo import fit
from anchor2_eval import auc


def s2(r):
    head, jpg = af_bird.read_cr3(os.path.join(f'{PATHS.RAWS}/shoots/park1', r['dir'], r['file']))
    W, H, _ = tjdec.header(jpg)
    R, b = sharp.region((r['bx0'], r['by0'], r['bx1'], r['by1']), W, H)
    y = tjdec.decode_gray(jpg, R)
    try:
        o = sharp2.focus(y, (b[0] - R[0], b[1] - R[1], b[2] - R[0], b[3] - R[1]))
    except Exception:
        o = {}
    return dict(key=r['key'], s2_w=o.get('w', np.nan), s2_w25=o.get('w_at25', np.nan))


def main():
    d = pd.read_csv(os.path.join(HERE, 'focus_abs_rated.csv'))
    with ProcessPoolExecutor(max(1, os.cpu_count() - 2)) as ex:
        d = d.merge(pd.DataFrame(list(ex.map(s2, d.to_dict('records'), chunksize=2))), on='key')
    d['liso'] = np.log2(d.iso / 1600)
    d['l_w25'] = np.log(d.s2_w25)
    d = d[d.fa_tile75.notna() & d.fa_hf.notna()]
    print('w_at25 NaN: %d of %d' % (d.s2_w25.isna().sum(), len(d)))
    d = d[d.s2_w25.notna()]
    hi = (d.iso > 3200).values
    y = d.y.values
    for name, cols in [
        ('focus_abs', ['fa_tile75', 'fa_hf', 'liso']),
        ('w25 alone', ['l_w25']),
        ('focus_abs + w25', ['fa_tile75', 'fa_hf', 'liso', 'l_w25']),
        ('es_view', ['es_view']),
    ]:
        X = d[cols].values
        P = np.zeros(len(d))
        rng = np.random.default_rng(1)
        for _ in range(20):
            f = rng.permutation(len(d)) % 10
            for k in range(10):
                tr, te = f != k, f == k
                mu, sd = X[tr].mean(0), X[tr].std(0)
                w = fit((X[tr] - mu) / sd, y[tr])
                P[te] += 1 / (1 + np.exp(-np.c_[np.ones(te.sum()), (X[te] - mu) / sd] @ w)) / 20
        r2 = (d['round'] == 2).values
        print(
            f'{name:16s} n {len(d)}  all {auc(P[y == 1], P[y == 0]):.3f}  >3200 {auc(P[hi & (y == 1)], P[hi & (y == 0)]):.3f}  '
            f'<=3200 {auc(P[~hi & (y == 1)], P[~hi & (y == 0)]):.3f}  round2 {auc(P[r2 & (y == 1)], P[r2 & (y == 0)]):.3f}  '
            f'round1 {auc(P[~r2 & (y == 1)], P[~r2 & (y == 0)]):.3f}'
        )


if __name__ == '__main__':
    main()
