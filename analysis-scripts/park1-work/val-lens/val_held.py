"""'held' share of NT exc1 episodes by at_start (diff of the analyst's episodes.csv definition: an episode starting at the
phase's first lens frame has no frame before onset, so it can never be 'held').
Usage: python3 val_held.py > val_held.txt"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import pandas as pd

e = pd.read_csv(f'{PATHS.RAWS}/park1-work/lens/episodes.csv')
e = e[(e.kind == 'exc1') & (e.cls == 'NT')]
print(len(e), 'NT exc1 episodes; held', round(e.held.mean(), 2), '; at_start', round(e.at_start.mean(), 2))
print(e.groupby('at_start').held.agg(['mean', 'sum', 'size']).to_string())
