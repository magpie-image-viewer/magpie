"""Stage-1 main rater as a selection factor: locatable share and entry into the primary by stage-1 rater and arm."""

import numpy as np, pandas as pd
from vcommon import *
from v_build import *

s, x, pr = build(return_all=True)
s['loc_share'] = s.n_loc / s.win_n
print(pd.crosstab(s.r1, s.arm, margins=True).to_string())
print(
    s.groupby(['r1', 'arm'])
    .agg(n=('B', 'size'), loc=('loc_share', 'mean'), enter=('in_primary', 'mean'))
    .round(3)
    .to_string()
)
d, p_, _ = perm_mc(s.loc_share.values, s.arm.values, n=50000, seed=801, strata=s.r1.values)
print(f'locatable share, stage-1-rater-stratified perm: diff {d:+.3f} p {p_:.3f}')
p = s[s.in_primary]
print('primary sample stage-1 rater x arm:', pd.crosstab(p.r1, p.arm).to_dict())
d, p_, _ = perm_mc(p.share.values, p.arm.values, n=50000, seed=802, strata=p.r1.values)
print(f'primary, stage-1-rater-stratified perm: diff {d:+.3f} p {p_:.3f}')
