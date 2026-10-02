#!/usr/bin/env python3
"""Distribution of sharp.py box_es60 on all park1 / gdrive frames with an AF box, by optics and ISO band
(no labels): NaN share (where the rule falls back to sharp2), percentiles, share >= ES_CUT.
usage: python3 analysis-scripts/sharp2/field_es_dist.py
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys
import numpy as np
import pandas as pd

sys.path.insert(0, PATHS.REPO)
sys.path.insert(0, f'{PATHS.REPO}/analysis-scripts/fieldlib')  # research modules (sharp2, validate_screen)
import sharp2 as S2  # noqa: E402

for nm in ('park1', 'gdrive0924'):
    f = pd.read_csv(f'{PATHS.REPO}/field/{nm}/frames.csv', low_memory=False)
    f = f[f.mbox.notna()].copy()
    f['optics'] = (
        f.LensModel.str.replace('RF100-500mm F4.5-7.1 L IS USM', 'RF100-500')
        .str.replace('RF70-200mm F2.8 L IS USM Z', 'RF70-200')
        .str.replace(' + EXTENDER RF', ' +')
    )
    f['band'] = pd.cut(f.iso, [0, 1600, 3200, 6399, 1e9], labels=['<=1600', '1601-3200', '3201-6399', '>=6400'])
    print(f'\n{nm}: {len(f)} frames with an AF box')
    for key in ('optics', 'band'):
        g = f.groupby(key, observed=True).box_es60
        t = pd.DataFrame(
            {
                'n': g.size(),
                'nan': g.apply(lambda s: s.isna().mean()),
                'p50': g.median(),
                'p90': g.quantile(0.9),
                'p95': g.quantile(0.95),
                'p99': g.quantile(0.99),
                f'>= {S2.ES_CUT}': g.apply(lambda s: (s >= S2.ES_CUT).sum() / max(s.notna().sum(), 1)),
            }
        )
        print(t.round(3).to_string())
