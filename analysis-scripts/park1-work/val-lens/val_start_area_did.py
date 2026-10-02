"""(start - end mirror) share >= 1 DOF, Spot - FZ1 within runs holding both areas (NT + JAY + TO pre phases).
Input val_start_phases.csv (val_start.py). Usage: python3 val_start_area_did.py > val_start_area_did.txt"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import warnings

warnings.filterwarnings('ignore')
import numpy as np, pandas as pd
from val_stats import perm_within

S = pd.read_csv(f'{PATHS.RAWS}/park1-work/val-lens/val_start_phases.csv')
S = S[S.o_end.notna()].copy()
S['spot'] = S.area.str.startswith('Spot').astype(int)
S['d'] = (np.abs(S.o0) >= 1).astype(float) - (np.abs(S.o_end) >= 1).astype(float)
rb = S.groupby('run').spot.nunique()
x = S[S.run.isin(rb[rb == 2].index)]
st = lambda z, L: z.d.values[L == 1].mean() - z.d.values[L == 0].mean()
obs, p = perm_within(x, 'spot', st, 'run', 5000)
print(
    f'(start - end) share >= 1 DOF, Spot - FZ1 within runs holding both: {obs:+.3f}, p {p:.3f} ({x.run.nunique()} runs, {len(x)} phases)'
)
print(
    'all perch+pre phases: FZ1 start-end %+.3f (n %d), Spot %+.3f (n %d)'
    % (S[S.spot == 0].d.mean(), (S.spot == 0).sum(), S[S.spot == 1].d.mean(), (S.spot == 1).sum())
)
