"""Primary: per-block differences, ICC by run, leave-one-run-out at burst and run level."""

import numpy as np, pandas as pd
from vcommon import *
from v_build import *

p = build()
for bl, q in p.groupby('block'):
    if q.arm.nunique() == 2:
        print(f'block {bl}: {int((~q.arm).sum())} vs {int(q.arm.sum())}: diff {mdiff(q.share, q.arm):+.3f}')
    else:
        print(f'block {bl}: one arm only ({len(q)})')
d = p[['share', 'run']]
k = d.groupby('run').size()
n_, a_ = len(d), len(k)
m0 = (n_ - (k**2).sum() / n_) / (a_ - 1)
msb = (k * (d.groupby('run').share.mean() - d.share.mean()) ** 2).sum() / (a_ - 1)
msw = ((d.share - d.groupby('run').share.transform('mean')) ** 2).sum() / (n_ - a_)
print(f'ICC by run {(msb - msw) / (msb + (m0 - 1) * msw):+.3f}')
rl = p.groupby('run').agg(y=('share', 'mean'), arm=('arm', 'first'), n=('share', 'size')).reset_index()
print('leave-one-run-out:')
for r_ in rl.run:
    q = p[p.run != r_]
    rr = rl[rl.run != r_]
    print(
        f'  drop run {r_:2d} ({"TS+2" if rl.set_index("run").arm[r_] else "TS-2"}, {rl.set_index("run").n[r_]} takeoffs): '
        f'burst diff {mdiff(q.share, q.arm):+.3f}; run-mean diff {mdiff(rr.y, rr.arm):+.3f}'
    )
