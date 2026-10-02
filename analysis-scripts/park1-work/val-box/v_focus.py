"""Validator: lens (tag 0x4058 at integer lag 2) vs the perch distance by box state, t0..t0+14 (F-B6), time-matched."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import numpy as np, pandas as pd
import v_load as V

rng = np.random.default_rng(9)
b, rf, m = V.load()
m = m.sort_values(['B', 'j']).copy()
m['seg'] = (m.groupby('B').ts.diff().fillna(0) > 0.07).groupby(m.B).cumsum()
m['fd2'] = m.groupby(['B', 'seg']).fd_mm.shift(-2)
m['dof2'] = 2 * m.fnum * 0.03 * m.fd2**2 / m.fl**2
t = V.fate_sample(b)
x = m.merge(t[['B', 't0', 'run', 'takeoff_type']], on='B')
x['rel'] = x.j - x.t0
ref = x[(x.rel >= -3) & (x.rel <= -1)].groupby('B').fd2.median().rename('ref')
x = x.merge(ref, on='B')
x = x.merge(rf[['id', 'j', 'bob', 'box_on_bird']], on=['id', 'j'], how='left')
x['dofref'] = 2 * x.fnum * 0.03 * x.ref**2 / x.fl**2
x['dev'] = (x.fd2 - x.ref) / x.dofref
w = x[(x.rel >= 0) & (x.rel <= 14) & x.dev.notna()].copy()
w['state'] = np.where(
    w.box_on_bird == 'none', 'no_box', np.where(w.bob == 1, 'on', np.where(w.bob == 0, 'off_single', 'unclear'))
)


def clus(d, col, n=3000):
    runs = d.run.unique()
    v = []
    for _ in range(n):
        rs = rng.choice(runs, len(runs))
        v.append(pd.concat([d[d.run == r] for r in rs])[col].mean())
    return np.percentile(v, [2.5, 97.5])


w['gt1'] = (w.dev.abs() > 1).astype(float)
for s in ['on', 'off_single', 'no_box']:
    d = w[w.state == s]
    print(
        '%-10s frames %4d (takeoffs %2d): median |dev| %.2f DOF, > 1 DOF %.3f %s'
        % (s, len(d), d.B.nunique(), d.dev.abs().median(), d.gt1.mean(), clus(d, 'gt1').round(2))
    )
print('\ntime-matched: share > 1 DOF by rel bin and state')
w['rb'] = pd.cut(w.rel, [-1, 2, 5, 9, 14], labels=['0-2', '3-5', '6-9', '10-14'])
print(
    w[w.state.isin(['on', 'off_single'])]
    .pivot_table(index='rb', columns='state', values='gt1', aggfunc=['mean', 'count'], observed=True)
    .round(2)
    .to_string()
)
# within-takeoff paired: takeoffs with both on and off_single frames, rel 3..14
q = w[w.state.isin(['on', 'off_single']) & (w.rel >= 3)]
p = q.groupby(['B', 'state']).gt1.mean().unstack().dropna()
print(
    '\nwithin takeoff (rel 3-14, takeoffs with both states, n %d): on %.2f vs off %.2f, diff %+.2f'
    % (len(p), p.on.mean(), p.off_single.mean(), (p.off_single - p.on).mean())
)
# DOF scale: how large is 1 DOF here
print(
    'reference DOF in fate sample: median %.0f mm IQR %s'
    % (w.groupby('B').dofref.first().median(), w.groupby('B').dofref.first().quantile([0.25, 0.75]).round(0).values)
)
print(
    'frames lost to lag-2 (last 2 of a segment/burst): %d of %d in window'
    % (x[(x.rel >= 0) & (x.rel <= 14)].fd2.isna().sum(), ((x.rel >= 0) & (x.rel <= 14)).sum())
)
# lens after the first loss by S3 class (analyst labels; my labels on the 29 re-rated)
fl = pd.read_csv('keyed/v_fate_takeoffs.csv')
lab = pd.read_csv(f'{PATHS.RAWS}/park1-work/box/eye/labels_S3.csv').merge(
    pd.read_csv(f'{PATHS.RAWS}/park1-work/box/eye/key_S3.csv')[['pid', 'B']], on='pid'
)
mine = pd.read_csv('labels_S3_val_q.csv').merge(lab[['pid', 'B']], on='pid')
a = w.merge(fl[['id', 'tfl', 'lost']], on='id')
a = a[(a.lost == 1) & (a.rel >= a.tfl) & (a.state == 'off_single')]
for nm, L, col in [('analyst', lab, 'at_loss'), ('validator (29)', mine, 'first_loss')]:
    q = a.merge(L[['B', col]], on='B')
    print('\nlens after first loss by class (%s):' % nm)
    print(
        q.groupby(col)
        .agg(
            frames=('dev', 'size'),
            takeoffs=('B', 'nunique'),
            med_abs=('dev', lambda s: s.abs().median()),
            gt1=('gt1', 'mean'),
            med_signed=('dev', 'median'),
            behind=('dev', lambda s: (s > 0).mean()),
        )
        .round(2)
        .to_string()
    )
