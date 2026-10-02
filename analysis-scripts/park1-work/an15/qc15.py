"""Batch 15 QC: screen-time vs camera-time consistency per takeoff (batch 14 had one takeoff with garbage t_ms),
position fits, occl runs.  usage: python3 qc15.py > qc15.txt"""

import sys
import numpy as np, pandas as pd

sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from lib15 import *

d = load('batch15')
t = takeoff_table(d)
bad = []
res_all = []
print(
    f"{'flt':>3} {'tk':>3} {'n':>3} {'nonadv':>6} {'jump>120':>8} {'resid p95 ms':>12} {'pos_fitted':>10} {'occ runs':>8}"
)
for _, r in t.iterrows():
    s = d[d.takeoff == r.takeoff].sort_values('ts')
    ct = (s.ts - s.ts.iloc[0]).dt.total_seconds().values * 1000
    tm = s.t_ms.values.astype(float)
    dt = np.diff(tm)
    nonadv = int((dt <= 0).sum())
    jumps = int((dt > 120).sum())
    off = np.median(tm - ct)
    res = np.abs(tm - ct - off)
    res_all += list(res)
    f = flight(s)
    occ = (f.occl.values > 0).astype(int)
    runs = int(((occ[1:] == 1) & (occ[:-1] == 0)).sum() + occ[0]) if len(occ) else 0
    flag = nonadv > 0 or jumps > 0 or np.percentile(res, 95) > 30
    if flag:
        bad.append(r.flight)
    print(
        f'{r.flight:3d} {r.takeoff:3d} {r.n:3d} {nonadv:6d} {jumps:8d} {np.percentile(res, 95):12.1f} '
        f'{int(s.pos_fitted.fillna(0).sum()):10d} {runs:8d}' + ('   <-- check' if flag else '')
    )
res_all = np.array(res_all)
print(
    f'\nall stills: |t_ms - camera time - offset| median {np.median(res_all):.1f} ms, p95 {np.percentile(res_all, 95):.1f}, max {res_all.max():.1f}'
)
print(f'flagged flights: {bad if bad else "none"}')
