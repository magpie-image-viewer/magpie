"""Stage-2 calibration agreement (6 shared bursts, 4 raters): Fleiss kappa, pairwise Cohen kappa, per-burst spread;
bootstrap CI for the kappas over images (validator's own code)."""

import numpy as np, pandas as pd
from vcommon import *
from v_build import *

r, asg, man, k2 = stage2()
b, fr = stage1()
cal_ids = asg[asg.calibration == 1].id.unique()
c = r[r.id.isin(cal_ids)].merge(b[['id', 'B', 'set', 't0i']], on='id')
c['win'] = (c.kind == 'frame') & (c.frame >= c.t0i) & (c.frame <= c.t0i + 14)
print('calibration bursts (B, set, t0):', c.groupby('B')[['set', 't0i']].first().reset_index().values.tolist())
cats = ['sharp', 'soft', 'cant_judge']


def fleiss(sub):
    t = sub.pivot_table(index=['id', 'frame', 'kind'], columns='rater', values='rating', aggfunc='first')
    t = t.dropna()
    cnt = np.stack([(t == k).sum(1).values for k in cats], 1).astype(float)
    n = cnt.sum(1)[0]
    P = ((cnt**2).sum(1) - n) / (n * (n - 1))
    p = cnt.sum(0) / cnt.sum()
    Pe = (p**2).sum()
    k = (P.mean() - Pe) / (1 - Pe)
    allag = (cnt.max(1) == n).mean()
    return k, allag, len(t), cnt


def boot_fleiss(sub, nb=5000, seed=301):
    t = sub.pivot_table(index=['id', 'frame', 'kind'], columns='rater', values='rating', aggfunc='first').dropna()
    cnt = np.stack([(t == k).sum(1).values for k in cats], 1).astype(float)
    n = cnt.sum(1)[0]
    rng = np.random.default_rng(seed)
    ks = []
    for _ in range(nb):
        cc = cnt[rng.integers(0, len(cnt), len(cnt))]
        P = ((cc**2).sum(1) - n) / (n * (n - 1))
        p = cc.sum(0) / cc.sum()
        Pe = (p**2).sum()
        if Pe < 1:
            ks.append((P.mean() - Pe) / (1 - Pe))
    return np.percentile(ks, [2.5, 97.5])


for name, sub in [
    ('all 31', c),
    ('frames only', c[c.kind == 'frame']),
    ('window t0..t0+14', c[c.win]),
    ('REF only', c[c.kind == 'ref']),
]:
    k, ag, n, cnt = fleiss(sub)
    print(f'{name:18s}: images {n}, Fleiss kappa {k:.3f} CI {ci(boot_fleiss(sub))}, all-4 agree {ag:.2f}')
# sharp vs soft on images all 4 judged
for name, sub in [('all', c), ('window', c[c.win])]:
    t = sub.pivot_table(index=['id', 'frame', 'kind'], columns='rater', values='rating', aggfunc='first').dropna()
    t = t[(t != 'cant_judge').all(1)]
    cnt = np.stack([(t == k).sum(1).values for k in ['sharp', 'soft']], 1).astype(float)
    n = 4
    P = ((cnt**2).sum(1) - n) / (n * (n - 1))
    p = cnt.sum(0) / cnt.sum()
    Pe = (p**2).sum()
    print(f'sharp/soft kappa ({name}, images all 4 judged: {len(t)}): {(P.mean() - Pe) / (1 - Pe):.3f}')
# pairwise Cohen kappa
t = c.pivot_table(index=['id', 'frame', 'kind'], columns='rater', values='rating', aggfunc='first').dropna()
for i, a in enumerate(t.columns):
    for bb in t.columns[i + 1 :]:
        po = (t[a] == t[bb]).mean()
        pe = sum((t[a] == k).mean() * (t[bb] == k).mean() for k in cats)
        print(f'  Cohen {a}-{bb}: {(po - pe) / (1 - pe):.2f}', end='')
print()
print('sharp calls per rater (31 images):', (t == 'sharp').sum().to_dict())
# window images table (keyed by B)
w = c[c.win].pivot_table(index=['B', 'frame'], columns='rater', values='rating', aggfunc='first')
print(w.to_string())
# per-burst share spread in window
ps = (
    c[c.win & c.rating.isin(['sharp', 'soft'])]
    .groupby(['B', 'rater'])
    .rating.apply(lambda v: (v == 'sharp').mean())
    .unstack()
)
print(ps.round(2).to_string())
print('range per burst:', (ps.max(1) - ps.min(1)).round(2).to_dict())
