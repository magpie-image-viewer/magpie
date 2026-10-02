"""Frozen-box frames (af_field `frozen`) inside NT exc1 episodes: a frozen box counts as 'held' under the analyst's rule.
Usage: python3 val_frozen.py > val_frozen.txt"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import pandas as pd, numpy as np

f = pd.read_pickle(f'{PATHS.RAWS}/park1-work/val-lens/val_frames.pkl')
e = pd.read_csv(f'{PATHS.RAWS}/park1-work/lens/episodes.csv')
e = e[(e.kind == 'exc1') & (e.cls == 'NT')]
fz = []
for _, r in e.iterrows():
    x = f[(f.B == r.B) & f.j.between(r.j0, r.j1)]
    fz.append(x.frozen.fillna(0).astype(float).max())
e['frozen_any'] = fz
print(
    'NT exc1 episodes with any frozen-box frame:',
    int(e.frozen_any.sum()),
    'of',
    len(e),
    '; of the held ones:',
    int(e[e.held].frozen_any.sum()),
    'of',
    int(e.held.sum()),
)
print(
    'frozen share of NT lens frames:', round(f[(f.cls == 'NT') & f.o.notna()].frozen.fillna(0).astype(float).mean(), 3)
)
