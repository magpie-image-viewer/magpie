"""Time-neighbour comparison (FIELD-TEST-1 §2: 'a sensitivity analysis blocks on time (consecutive takeoffs)'):
each TS+2 run vs the TS-2 runs immediately before and after it (runs of other settings skipped); also nearest-in-time
TS-2 takeoff for each TS+2 takeoff. Descriptive; 3-4 pairs cannot reach significance."""

import numpy as np, pandas as pd
from vcommon import *
from v_build import *

p = build()
bx, ball = box_table()
key = pd.read_csv(KEY + 'blind_key.csv')
t0 = key.set_index('B').ts0
for name, q, col in (('primary share', p, 'share'), ('box share', bx, 'box_share')):
    rl = q.groupby('run').agg(y=(col, 'mean'), arm=('arm', 'first'), n=(col, 'size')).reset_index()
    a = rl[~rl.arm].set_index('run')
    b_ = rl[rl.arm].set_index('run')
    diffs = []
    print(f'--- {name}')
    for r_, row in b_.iterrows():
        before = a[a.index < r_].index.max() if (a.index < r_).any() else None
        after = a[a.index > r_].index.min() if (a.index > r_).any() else None
        nb = [x for x in (before, after) if x is not None]
        ref = a.loc[nb].y.mean()
        diffs.append(row.y - ref)
        print(
            f'  TS+2 run {r_:2d} ({row.n:2d} takeoffs) {row.y:.3f} vs TS-2 runs {nb} {a.loc[nb].y.round(3).tolist()} -> {row.y - ref:+.3f}'
        )
    print(
        f'  mean of run-vs-neighbours differences {np.mean(diffs):+.3f} (signs {np.sign(diffs).astype(int).tolist()})'
    )
    # nearest-in-time takeoff
    q = q.assign(ts=q.B.map(t0))
    A_ = q[~q.arm]
    B_ = q[q.arm]
    nn = [B_.iloc[i][col] - A_.iloc[np.argmin(np.abs(A_.ts.values - B_.iloc[i].ts))][col] for i in range(len(B_))]
    print(f'  nearest-in-time TS-2 takeoff for each TS+2 takeoff: mean paired diff {np.mean(nn):+.3f} over {len(nn)}')
