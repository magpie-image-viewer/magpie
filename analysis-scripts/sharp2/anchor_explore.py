#!/usr/bin/env python3
"""Exploratory (post-hoc) look at anchor2 after the held-out test: medians by rating x ISO band, sharp vs
soft only, and the fit rejection rate. Not used for any choice.
usage: python3 analysis-scripts/sharp2/anchor_explore.py SCORES.csv
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys
import numpy as np
import pandas as pd

sys.path.insert(0, f'{PATHS.REPO}/analysis-scripts/sharp2')
sys.path.insert(0, f'{PATHS.REPO}/analysis-scripts/fieldlib')  # research modules (sharp2, validate_screen)
sys.path.insert(0, PATHS.REPO)
from anchor_eval import A2, auc  # noqa: E402

A = pd.read_csv(A2, usecols=['dir', 'file', 'band', 'kind', 'moving', 'sel', 'rating', 'es', 'rej'])
d = A.merge(pd.read_csv(sys.argv[1]), on=['dir', 'file'])
d = d[d.rating.isin(['sharp', 'slight', 'soft'])]
with pd.option_context('display.width', 200):
    for c in ('es', 'at0.25', 'p10', 'med', 'n', 'rej'):
        print(f'\n{c}: median by rating x ISO band')
        print(d.pivot_table(index='rating', columns='band', values=c, aggfunc='median').round(3).to_string())
    for lab, neg in (('sharp vs soft', ['soft']), ('sharp vs slight', ['slight'])):
        g = d[d.rating.isin(['sharp'] + neg)]
        y = (g.rating == 'sharp').astype(int).values
        print(
            f'\n{lab}: n {len(g)}  '
            + '  '.join(
                f'{c} {auc(s * g[c].values, y):.3f}' for c, s in (('es', 1), ('at0.25', -1), ('p10', -1), ('med', -1))
            )
        )
    print('\nby kind:')
    for k, g in d.groupby('kind'):
        y = (g.rating == 'sharp').astype(int).values
        print(
            k,
            len(g),
            int(y.sum()),
            '  '.join(f'{c} {auc(s * g[c].values, y):.3f}' for c, s in (('es', 1), ('at0.25', -1), ('med', -1))),
        )
    print('\nSpearman es vs at0.25:', round(d['es'].rank().corr(d['at0.25'].rank()), 3))

# by optics (post-hoc): es cut and AUC per lens
F = pd.read_csv(f'{PATHS.REPO}/field/park1/frames.csv', usecols=['dir', 'file', 'LensModel'], low_memory=False)
e = d.merge(F, on=['dir', 'file'])
import sharp2 as S2  # noqa: E402

for k, g in e.groupby('LensModel'):
    y = (g.rating == 'sharp').astype(int).values
    p = g.es.values >= S2.ES_CUT
    print(
        f'{k}: n {len(g)} sharp {y.sum()}  es AUC {auc(g.es.values, y):.3f}  at0.25 AUC {auc(-g["at0.25"].values, y):.3f}  '
        f'es>=cut se {p[y == 1].mean():.2f} sp {(~p[y == 0]).mean():.2f}'
    )
