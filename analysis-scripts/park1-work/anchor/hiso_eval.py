#!/usr/bin/env python3
"""AUC of every hiso_features.csv column: sharp vs blurred (slight, soft, and motion
for round 2), per rating round and ISO group. Higher-is-sharper orientation is
chosen on the pooled data and shown as the sign."""
import os, sys
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from anchor2_eval import auc

d = pd.read_csv(os.path.join(HERE, 'hiso_features.csv'))
d = d[d.rating.isin(['sharp', 'slight', 'soft', 'motion'])].copy()
d['y'] = (d.rating == 'sharp').astype(int)
d['hi'] = np.where(d.iso > 3200, 'iso>3200', 'iso<=3200')
skip = {'round', 'iso', 'bx0', 'by0', 'bx1', 'by1', 'y'}
cols = [c for c in d.columns if c not in skip and d[c].dtype.kind == 'f']
print('es40 vs viewer es: r = %.3f' % d[['es40', 'es_view']].corr().iloc[0, 1])
print(pd.crosstab([d['round'], d.hi], d.y).to_string(), '\n')
groups = [('r2 all', d['round'] == 2), ('r2 >3200', (d['round'] == 2) & (d.hi == 'iso>3200')),
          ('r2 <=3200', (d['round'] == 2) & (d.hi == 'iso<=3200')),
          ('r1 all', d['round'] == 1), ('r1 >3200', (d['round'] == 1) & (d.hi == 'iso>3200')),
          ('r1 head box >3200', (d['round'] == 1) & (d.hi == 'iso>3200') & (d.kind == 'head')),
          ('both >3200', d.hi == 'iso>3200')]
rows = []
for c in cols:
    sgn = 1 if auc(d.loc[d.y == 1, c], d.loc[d.y == 0, c]) >= 0.5 else -1
    row = dict(feature=c, sign='+' if sgn > 0 else '-')
    for g, m in groups:
        x = d[m]
        row[g] = round(auc(sgn * x.loc[x.y == 1, c], sgn * x.loc[x.y == 0, c]), 3)
    rows.append(row)
print(pd.DataFrame(rows).sort_values('both >3200', ascending=False).to_string(index=False))
