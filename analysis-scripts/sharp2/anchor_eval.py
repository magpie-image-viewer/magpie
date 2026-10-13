#!/usr/bin/env python3
"""Held-out field test against the user's own park1 ratings (round 2: 'is the bird inside the whole AF box
sharp, any part counting'), $MAGPIE_RAWS/park1-work/anchor/anchor2_joined.csv (dir, file, iso, band,
kind, moving, sel, rating, es). Only dir/file/iso/band/kind/moving/sel/rating/es are read from it; every
new score is recomputed here with the current analysis-scripts/fieldlib/sharp2.py on the af_field AF box (field/park1/frames.csv
mbox, sharp.region crop), as af_field would see it.

usage: python3 analysis-scripts/sharp2/anchor_eval.py [--boot 2000] [--out-csv FILE] [--scores-cache FILE]
Label: sharp = 1 vs slight + soft = 0 (motion, nobird excluded). AUC with a cluster bootstrap over park1 bursts
(field/park1/frames.csv burst id), paired difference to es with its CI; overall, the 112 stratified rows,
and by ISO band. Widths are flipped (lower = sharper).
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import argparse, os, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = PATHS.REPO
sys.path.insert(0, HERE)
sys.path.insert(0, REPO)
sys.path.insert(0, f'{PATHS.REPO}/analysis-scripts/fieldlib')  # research modules (sharp2, validate_screen)
from core import af_bird
import stats  # noqa: E402
from field import sharp, tjdec  # noqa: E402
import sharp2 as S2  # noqa: E402

A2 = f'{PATHS.RAWS}/park1-work/anchor/anchor2_joined.csv'
RAW = f'{PATHS.RAWS}/shoots/park1'
WIDTHS = ('med', 'p10', 'p25', 'strong0.1', 'strong0.25', 'at0.25', 'at0.5', 'at1.0')


def work(a):
    d, f, mbox = a
    jpg = af_bird.read_cr3(os.path.join(RAW, d, f))[1]
    W, H, _ = tjdec.header(jpg)
    box = tuple(float(v) for v in mbox.split(','))
    R, b = sharp.region(box, W, H)
    y = tjdec.decode_gray(jpg, R).astype(np.float32)
    cb = (b[0] - R[0], b[1] - R[1], b[2] - R[0], b[3] - R[1])
    o = S2.focus(y, cb, return_points=True)
    s = stats.summarise(o['_w'], o['_a'], o['_per_fit'], o['_side'])
    s.update(
        dir=d,
        file=f,
        w=o['w'],
        cov=o['cov'],
        cov_sharp=o['cov_sharp'],
        sn=o['sn'],
        n=o['n'],
        es60_re=sharp.measures(y, cb)['box_es60'],
    )
    if hasattr(S2, 'score'):
        s.update({f'score_{k}': v for k, v in S2.score(o).items() if isinstance(v, (int, float))})
    return s


def auc(s, y):
    ok = np.isfinite(s)
    s, y = s[ok], y[ok]
    n1, n0 = int(y.sum()), int((1 - y).sum())
    if not n1 or not n0:
        return np.nan
    r = pd.Series(s).rank().values
    return (r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--boot', type=int, default=2000)
    ap.add_argument('--out-csv')
    ap.add_argument('--scores-cache')
    ap.add_argument('-j', type=int, default=8)
    ap.add_argument('--compute-only', action='store_true', help='fill --scores-cache, print nothing about labels')
    a = ap.parse_args()
    A = pd.read_csv(A2, usecols=['dir', 'file', 'iso', 'band', 'kind', 'moving', 'sel', 'rating', 'es'])
    F = pd.read_csv(
        os.path.join(REPO, 'field/park1/frames.csv'), usecols=['dir', 'file', 'mbox', 'burst'], low_memory=False
    )
    A = A.merge(F, on=['dir', 'file'], how='left')
    if a.scores_cache and os.path.exists(a.scores_cache):
        S = pd.read_csv(a.scores_cache)
    else:
        with ProcessPoolExecutor(a.j) as ex:
            S = pd.DataFrame(list(ex.map(work, [(r.dir, r.file, r.mbox) for r in A.itertuples()])))
        if a.scores_cache:
            S.to_csv(a.scores_cache, index=False)
    if a.compute_only:
        print(f'{len(S)} scored')
        return
    d = A.merge(S, on=['dir', 'file'])
    d = d[d.rating.isin(['sharp', 'slight', 'soft'])].copy()
    d['y'] = (d.rating == 'sharp').astype(int)
    print(
        f'{len(d)} frames (sharp {int(d.y.sum())}, slight {int((d.rating == "slight").sum())}, soft {int((d.rating == "soft").sum())}), '
        f'{d.burst.nunique()} bursts; es60 recomputed vs file es: median |diff| {np.nanmedian(np.abs(d.es60_re - d.es)):.3g}'
    )
    cols = (
        ['es']
        + [c for c in WIDTHS + ('w', 'cov_sharp', 'cov') if c in d]
        + [c for c in d.columns if c.startswith('score_')]
    )
    sign = {c: (-1 if c in WIDTHS or c == 'w' else 1) for c in cols}
    rng = np.random.default_rng(20260925)
    strata = [('all', d), ('stratified112', d[d.sel != 'disagree'])] + [(f'ISO {b}', g) for b, g in d.groupby('band')]
    rows = []
    for sname, g in strata:
        y = g.y.values
        bursts = g.burst.values
        ub = np.unique(bursts)
        idx = {k: np.flatnonzero(bursts == k) for k in ub}
        boots = [np.concatenate([idx[k] for k in rng.choice(ub, len(ub))]) for _ in range(a.boot)]
        base = sign['es'] * g['es'].values
        for c in cols:
            s = sign[c] * g[c].values.astype(float)
            s_nan = np.where(np.isfinite(s), s, -np.inf)  # NaN = least sharp
            est = auc(s_nan, y)
            diff = est - auc(base, y)
            bs = np.array([(auc(s_nan[i], y[i]), auc(s_nan[i], y[i]) - auc(base[i], y[i])) for i in boots])
            lo, hi = np.nanpercentile(bs[:, 0], [2.5, 97.5])
            dlo, dhi = np.nanpercentile(bs[:, 1], [2.5, 97.5])
            rows.append(
                dict(
                    stratum=sname,
                    n=len(g),
                    n_sharp=int(y.sum()),
                    score=c,
                    auc=est,
                    lo=lo,
                    hi=hi,
                    diff_vs_es=diff,
                    dlo=dlo,
                    dhi=dhi,
                    nan=float(np.mean(~np.isfinite(g[c].values.astype(float)))),
                )
            )
    t = pd.DataFrame(rows)
    with pd.option_context('display.width', 200, 'display.max_rows', 500):
        print(t.round(3).to_string(index=False))
    if a.out_csv:
        t.to_csv(a.out_csv, index=False)


if __name__ == '__main__':
    main()
