"""(a) Blinded stage-1 1:1 ratings of the pre-takeoff frames t0-2 / t0-1 (main rater) as a proxy for 'the resting lens
position (the pre median) is off the head'; (b) stage-1 calibration agreement (orders 1-8, all four raters) on scene,
clutter, takeoff, bird_judgeable; (c) NT set and scene by main rater. Read only from park_blind/.
Usage: python3 val_ratings_checks.py > val_ratings_checks.txt"""

import warnings

warnings.filterwarnings('ignore')
import numpy as np, pandas as pd
from val_load import V, W, ratings

f = pd.read_pickle(V + 'val_frames.pkl')
to = f[f.cls == 'TO'].copy()
to['k'] = to.j - to.t0
x = to[to.k.isin([-2, -1]) & to.rating.notna()]
print('== (a) t0-2 / t0-1 rated frames by source x rating')
print(pd.crosstab(x.source, x.rating).to_string())
x1 = x[x.source == '1to1']
print('1to1 by main rater:')
print(pd.crosstab(x1.rater, x1.rating).to_string())
print(
    'median |o| (pre-median ref) by rating:',
    x1.groupby('rating').o.apply(lambda v: np.nanmedian(np.abs(v))).round(2).to_dict(),
)
b = (
    x1[x1.rating.isin(['sharp', 'soft'])]
    .groupby('B')
    .agg(soft=('rating', lambda v: (v == 'soft').any()), sharp=('rating', lambda v: (v == 'sharp').any()))
)
print(
    f'bursts with a judged 1to1 pre frame: {len(b)}; any soft {int(b.soft.sum())}; all soft {int((b.soft & ~b.sharp).sum())}'
)
r, fr = ratings()
fr = fr.merge(r[['id', 't0']], on='id')
fr['k'] = fr.frame - fr.t0
y = fr[fr.k.isin([-2, -1]) & (fr.source == '1to1') & fr.rating.isin(['soft', 'sharp'])]
print('reasons:', y.groupby('rating').reason.value_counts(dropna=False).to_dict())
print('\n== (b) calibration agreement, orders 1-8')
r1 = pd.read_csv(W + 'park_blind/ratings_bursts_R1.csv')
r1 = r1[r1.order <= 8]
X = [r1.assign(rater=1)] + [pd.read_csv(W + f'park_blind/overlap_bursts_R{k}.csv').assign(rater=k) for k in (2, 3, 4)]
X = pd.concat(X)
X['ground'] = X.scene == 'ground'
for c in ('scene', 'ground', 'clutter', 'takeoff', 'bird_judgeable'):
    t = X.pivot_table(index='order', columns='rater', values=c, aggfunc='first')
    print(f'  {c}: all four agree in {int((t.nunique(axis=1) == 1).sum())} of {len(t)}')
bb = pd.read_csv(V + 'val_bursts.csv')
print('\n== (c) sets by main rater')
print(pd.crosstab(bb.rater, bb.cls).to_string())
print(pd.crosstab(bb[bb.cls == 'NT'].rater, bb[bb.cls == 'NT'].scene).to_string())
