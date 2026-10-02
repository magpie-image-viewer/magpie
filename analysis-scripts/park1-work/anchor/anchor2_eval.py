#!/usr/bin/env python3
"""Score the user's round-2 ratings (bird inside the AF box) against the old es and
the new analysis-scripts/fieldlib/sharp2.py edge width w, both measured on the AF box of each frame.

Writes anchor2_joined.csv next to this script and prints repeat agreement, the
rating mix, and AUCs: sharp vs slight+soft (the focus question), and sharp vs
everything blurred (slight+soft+motion). "nobird" is left out of both.
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import os, sys
import numpy as np, pandas as pd
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, PATHS.REPO)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import anchor2_build as b

KEY = f'{PATHS.RAWS}/park1-blindkey/anchor2/anchor2_key.csv'
RAT = f'{PATHS.RAWS}/park1-blindkey/anchor2/ratings_user.csv'
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'anchor2_joined.csv')


def full(r):
    """all sharp2 outputs for the frame's AF box"""
    head, jpg = b.af_bird.read_cr3(os.path.join(b.RAW, r['dir'], r['file']))
    W, H, _ = b.tjdec.header(jpg)
    R, bb = b.sharp.region((r['x0'], r['y0'], r['x1'], r['y1']), W, H)
    y = b.tjdec.decode_gray(jpg, R)
    try:
        return b.sharp2.focus(y, (bb[0] - R[0], bb[1] - R[1], bb[2] - R[0], bb[3] - R[1]))
    except Exception as e:
        return {'err': str(e)}


def auc(pos, neg):
    """P(score of a positive > score of a negative), ties count half"""
    pos, neg = np.asarray(pos, float), np.asarray(neg, float)
    pos, neg = pos[np.isfinite(pos)], neg[np.isfinite(neg)]
    if not len(pos) or not len(neg):
        return float('nan')
    d = pos[:, None] - neg[None, :]
    return ((d > 0).sum() + 0.5 * (d == 0).sum()) / d.size


def main():
    k = pd.read_csv(KEY)
    r = pd.read_csv(RAT).groupby('id').last().reset_index()[['id', 'rating']]
    k = k.merge(r, on='id', how='left')
    rep = k[k.sel.str.startswith('repeat')]
    base = k[~k.sel.str.startswith('repeat')].copy()
    pair = rep.merge(base, on=['dir', 'file'], suffixes=('_rep', ''))
    print('repeats identical: %d/%d' % ((pair.rating_rep == pair.rating).sum(), len(pair)))
    for _, p in pair[pair.rating_rep != pair.rating].iterrows():
        print('  ', p.file, p.rating, '->', p.rating_rep)
    with ProcessPoolExecutor(max(1, os.cpu_count() - 2)) as ex:
        res = list(ex.map(full, base.to_dict('records'), chunksize=2))
    s2 = pd.DataFrame(res, index=base.index)
    base = base.drop(columns=['w_new']).join(s2)
    base.to_csv(OUT, index=False)
    print('\nratings:', base.rating.value_counts().to_dict())
    print(pd.crosstab([base.band, base.kind], base.rating).to_string())
    print(pd.crosstab(base.moving, base.rating).to_string())
    m = ['es', 'w', 'w25', 'cov', 'cov_sharp']
    sign = {'es': 1, 'w': -1, 'w25': -1, 'cov': 1, 'cov_sharp': 1}  # oriented so higher = sharper
    groups = {
        'all': base,
        **{f'band {g}': d for g, d in base.groupby('band')},
        **{f'kind {g}': d for g, d in base.groupby('kind')},
        **{f'{g}': d for g, d in base.groupby('moving')},
    }
    for title, neg in (
        ('sharp vs slight+soft', ('slight', 'soft')),
        ('sharp vs slight+soft+motion', ('slight', 'soft', 'motion')),
    ):
        print(f'\nAUC {title} (0.5 = chance, 1 = perfect)')
        rows = []
        for g, d in groups.items():
            P, N = d[d.rating == 'sharp'], d[d.rating.isin(neg)]
            rows.append(
                dict(
                    group=g,
                    n_sharp=len(P),
                    n_blur=len(N),
                    **{c: round(auc(sign[c] * P[c], sign[c] * N[c]), 3) for c in m},
                )
            )
        print(pd.DataFrame(rows).to_string(index=False))
    print('\nmedians by rating')
    print(base.groupby('rating')[m + ['n', 'sn']].median().round(3).to_string())


if __name__ == '__main__':
    main()
