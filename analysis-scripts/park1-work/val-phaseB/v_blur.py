"""POST HOC: blur type of 'soft' calls in the primary window by arm; defocus-only outcome."""

import numpy as np, pandas as pd
from vcommon import *
from v_build import *

s, x, pr = build(return_all=True)
p = s[s.in_primary]
xx = x[x.id.isin(p.id)].merge(p[['id', 'arm', 'B']], on='id')
print(pd.crosstab(xx.arm, xx.rating.where(xx.rating != 'soft', 'soft_' + xx.blur.fillna('na'))).to_string())
# defocus share per takeoff (non-cal only; cal bursts are not in the primary)
g = xx[xx.rating.isin(['sharp', 'soft'])].groupby('B')
dd = pd.DataFrame(
    dict(defoc=g.apply(lambda v: ((v.rating == 'soft') & (v.blur == 'defocus')).mean()), arm=g.arm.first())
)
dd = dd.join(p.set_index('B').run)
d, pp, _ = perm_mc(dd.defoc.values, dd.arm.values, n=100000, seed=701)
print(
    f'defocus-soft share of judged frames: A {dd[~dd.arm].defoc.mean():.3f} B {dd[dd.arm].defoc.mean():.3f} diff {d:+.3f} p {pp:.3f}'
)
