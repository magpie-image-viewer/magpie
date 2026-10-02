#!/usr/bin/env python3
"""Calibration table: median es (sharp.py box_es60) and sharp2 w_at25 by GT |focus error| bin (DOF/2 units)
and stress level, screen cr3, with the takeoff count per bin and a monotonicity flag.
usage: python3 analysis-scripts/sharp2/calib.py --split dev|test
"""

import argparse, os, pickle, sys
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import stats, rule_eval as R  # noqa: E402

BINS = [0, 0.5, 1, 1.5, 2, 3, 5, 1e9]
BLAB = ['0-0.5', '0.5-1', '1-1.5', '1.5-2', '2-3', '3-5', '>5']

ap = argparse.ArgumentParser()
ap.add_argument('--split', default='dev')
a = ap.parse_args()
pf, of = R.FILES[a.split]
t = pd.read_pickle(f'{R.C}/set.pkl')
t = t[(t.split == a.split) & (t.group == 'cr3')]
keep = set(t.id)
rows = []
for p in pf:
    for r in pickle.load(open(f'{R.C}/{p}', 'rb')):
        if r['id'] in keep:
            s = stats.summarise(r['w'].astype(np.float64), r['a'].astype(np.float64), r['per_fit'], r['side'])
            rows.append(dict(id=r['id'], level=r['level'], at25=s['at0.25']))
o = pd.concat([pd.read_pickle(f'{R.C}/{p}') for p in of], ignore_index=True)
o = o[o.cand == 'old'][['id', 'level', 'box_es60']].rename(columns={'box_es60': 'es'})
d = pd.DataFrame(rows).merge(o, on=['id', 'level']).merge(t[['id', 'takeoff', 'aerr']], on='id')
d['bin'] = pd.cut(d.aerr, BINS, labels=BLAB, include_lowest=True)
print('takeoffs per bin:', d[d.level == 0].groupby('bin', observed=True).takeoff.nunique().to_dict())
print('stills per bin:', d[d.level == 0].groupby('bin', observed=True).size().to_dict())
for c, sgn in (('es', -1), ('at25', 1)):
    p = d.pivot_table(index='level', columns='bin', values=c, aggfunc='median', observed=True)
    mono = p.apply(lambda r: bool(np.all(np.diff(sgn * r.values) >= 0)), axis=1)
    p['monotonic'] = mono
    print(f'\n{c}: median by |err| bin')
    print(p.round(3).to_string())
    nn = d.assign(isn=d[c].isna()).pivot_table(
        index='level', columns='bin', values='isn', aggfunc='mean', observed=True
    )
    print('NaN share')
    print(nn.round(3).to_string())
