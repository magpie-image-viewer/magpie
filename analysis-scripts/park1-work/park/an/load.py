"""Shared loader: field/park1/frames.csv (af_field.py, --fd-lag-cr3 2) joined with 1-s-gap bursts.
B = burst id by capture-time gap > 1 s (crosses the 100EOSR5/101EOSR5 boundary, unlike af_field's burst).
Segments `seg` = runs inside a burst with dt <= 70 ms (buffer/press gaps break the lag-2 alignment).
fd2 = fd_mm two frames later in the same segment (integer lag 2, AF-WOBBLE-VALIDATION §8).
WAT-off bursts are flagged (watoff) and dropped by default (user instruction 2026-09-24); `keep` re-admits listed bursts
(only H3 uses it: the WAT-off jay bursts B190, B191, re-admitted by the user)."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import numpy as np, pandas as pd

R = f'{PATHS.REPO}/field/park1/'
P = f'{PATHS.RAWS}/park1-work/park/'
COC = 0.03


def load(drop_watoff=True, gap=1.0, keep=()):
    f = pd.read_csv(R + 'frames.csv', low_memory=False)
    f = f.sort_values(['ts', 'dir', 'file']).reset_index(drop=True)
    dt = f.ts.diff()
    f['B'] = (dt.fillna(1e9) > gap).cumsum() - 1
    f['j'] = f.groupby('B').cumcount()  # frame index within the 1-s burst
    f['dtB'] = f.groupby('B').ts.diff()
    f['seg'] = ((f.dtB.isna()) | (f.dtB > 0.07)).cumsum()
    f['ext'] = np.where(
        f.RFLensType.astype(str).str.contains('1.4') | f.LensModel.astype(str).str.contains('1.4x'), '1.4x', 'bare'
    )
    f['set'] = (
        'TS'
        + f.AFTrackingSensitivity.astype(int).map('{:+d}'.format)
        + ' AD'
        + f.AFAccelDecelTracking.astype(int).map('{:+d}'.format)
    )
    f['watoff'] = f.groupby('B').WholeAreaTracking.transform(lambda v: (v == 'Off').any())
    f['nB'] = f.groupby('B').file.transform('size')
    f['fd2'] = f.groupby('seg').fd_mm.shift(-2)
    f['fl'] = pd.to_numeric(f.fl, errors='coerce')
    f['fnum'] = pd.to_numeric(f.fnum, errors='coerce')
    s = f.fd2.fillna(f.fd_mm)
    f['dof2'] = 2 * f.fnum * COC * s**2 / f.fl**2
    f['tB'] = (f.ts - f.groupby('B').ts.transform('min')) * 1000
    if drop_watoff:
        f = f[
            ~f.watoff | f.B.isin(keep)
        ].copy()  # keep: WAT-off bursts explicitly re-admitted (H3 jay, user 2026-09-24)
    return f


def runs(bursts):
    """bursts: DataFrame with columns B, start, set (one row per burst, >=10 frames, WAT on), sorted by time."""
    b = bursts.sort_values('start').copy()
    b['run'] = (b.set != b.set.shift()).cumsum()
    return b
