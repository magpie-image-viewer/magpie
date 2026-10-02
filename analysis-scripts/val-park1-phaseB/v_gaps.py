"""Capture gaps (> 70 ms, release/re-press) inside the window t0..t0+14 of eligible / primary takeoffs; window duration."""

import numpy as np, pandas as pd
from vcommon import *
from v_build import *

f = frame_level()
f['dt'] = f.groupby('Bm').tsec.diff()
s, x, pr = build(return_all=True)
rows = []
for _, r_ in s.iterrows():
    q = f[(f.Bm == r_.B) & (f.j >= r_.t0i) & (f.j <= r_.t0i + 14)]
    gaps = (q.dt.iloc[1:] > 0.07).sum() if len(q) > 1 else 0
    rows.append(dict(B=r_.B, arm=r_.arm, prim=r_.in_primary, gaps=int(gaps), dur=q.tsec.max() - q.tsec.min(), n=len(q)))
g = pd.DataFrame(rows)
print(
    g.groupby(['arm', 'prim'])
    .agg(
        n=('B', 'size'),
        with_gap=('gaps', lambda v: int((v > 0).sum())),
        dur_med=('dur', 'median'),
        dur_max=('dur', 'max'),
    )
    .to_string()
)
print(
    'primary bursts with a gap in the window:',
    g[g.prim & (g.gaps > 0)][['B', 'arm', 'gaps', 'dur', 'n']].values.tolist(),
)
p = s[s.in_primary]
keep = g[g.prim & (g.gaps == 0)].B
q = p[p.B.isin(keep)]
d, pp, _ = perm_mc(q.share.values, q.arm.values, n=50000, seed=901)
print(
    f'primary without windows that contain a capture gap: n {int((~q.arm).sum())}/{int(q.arm.sum())} diff {d:+.3f} p {pp:.3f}'
)
