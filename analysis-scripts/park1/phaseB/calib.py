"""Phase B, §4.1 item 3: stage-2 calibration agreement on the 6 shared bursts (S1-S4).
Fleiss kappa (sharp / soft / cant_judge) on all 31 images, on the 25 non-REF images, on the frames t0..t0+14 (the
primary window); kappa sharp vs soft among images all four raters judged; pairwise agreement; per-burst share spread.
Sensitivity: S2 orders 25, 27, 28 (calibration bursts) were rated in the second agent session -> kappa for S1/S3/S4.
Also the raters' own-burst sharp rates by arm (strictness is balanced by setting only if the assignment is).
Usage: python3 calib.py > calib.txt"""
import itertools
import numpy as np, pandas as pd
from common import stage1, stage2, fleiss, A, Bs

pd.set_option('display.width', 200)
b, _ = stage1()
r, asg, k2 = stage2()
cal = r[r.calibration == 1].merge(b[['id', 'B', 'set', 't0']], on='id')
cal['t0'] = cal.t0.astype(int)
cats = ['sharp', 'soft', 'cant_judge']


def kappa_block(d, raters, label):
    w = d[d.rater.isin(raters)].pivot_table(index=['id', 'frame', 'kind'], columns='rater', values='rating', aggfunc='first')
    w = w.dropna()
    tab = np.array([[sum(row == c for row in rr) for c in cats] for rr in w.values])
    k3 = fleiss(tab)
    allj = w[w.isin(['sharp', 'soft']).all(axis=1)]
    tab2 = np.array([[sum(v == c for v in rr) for c in ('sharp', 'soft')] for rr in allj.values])
    k2_ = fleiss(tab2) if len(tab2) else np.nan
    unan = (w.nunique(axis=1) == 1).mean()
    print(f'{label}: {len(w)} images x {len(raters)} raters; Fleiss kappa 3-level {k3:.2f}; all-agree {unan:.2f}; '
          f'images all judged {len(allj)}: kappa sharp/soft {k2_:.2f}, all-agree {(allj.nunique(axis=1) == 1).mean():.2f}')
    return w


print('calibration bursts:', cal.groupby('B').agg(set=('set', 'first'), t0=('t0', 'first'),
                                                   images=('frame', lambda v: len(v) // 4)).to_string(), sep='\n')
R4 = ['S1', 'S2', 'S3', 'S4']
w = kappa_block(cal, R4, 'all images (REF + frames)')
kappa_block(cal[cal.kind == 'frame'], R4, 'frames only (no REF)')
win = cal[(cal.kind == 'frame') & (cal.frame >= cal.t0) & (cal.frame <= cal.t0 + 14)]
kappa_block(win, R4, 'frames t0..t0+14 (primary window)')
kappa_block(cal, ['S1', 'S3', 'S4'], 'sensitivity S1/S3/S4 only, all images')
kappa_block(win, ['S1', 'S3', 'S4'], 'sensitivity S1/S3/S4 only, window')

print('\ncategory counts per rater (all 31 calibration images):')
print(pd.crosstab(cal.rater, cal.rating).to_string())
print('\npairwise raw agreement / Cohen kappa (all images, 3-level):')
for a_, b_ in itertools.combinations(R4, 2):
    x, y = w[a_], w[b_]
    po = (x == y).mean()
    pe = sum((x == c).mean() * (y == c).mean() for c in cats)
    print(f'  {a_}-{b_}: agreement {po:.2f}, kappa {(po - pe) / (1 - pe):.2f}')
print('\nimage-level ratings (calibration):')
print(w.reset_index().merge(b[['id', 'B']], on='id').drop(columns='id').to_string(index=False))

print('\nper-burst share sharp / (sharp + soft), by rater: window t0..t0+14 and all non-REF frames')
for lab, d in (('window', win), ('all frames', cal[cal.kind == 'frame'])):
    g = d.assign(s=(d.rating == 'sharp').astype(int), j=d.rating.isin(['sharp', 'soft']).astype(int)).groupby(['B', 'rater'])
    t = (g.s.sum() / g.j.sum().replace(0, np.nan)).unstack()
    n = g.j.sum().unstack()
    t['range'] = t[R4].max(axis=1) - t[R4].min(axis=1)
    t['sd'] = t[R4].std(axis=1)
    print(f'-- {lab} (share; judged counts below)')
    print(t.round(2).to_string()); print(n.to_string())
    print(f'   median range {t.range.median():.2f}, max range {t.range.max():.2f}, mean SD {t.sd.mean():.2f}')

print('\nown (non-calibration) bursts: sharp share over judged window frames, by rater and arm (TS+-2 only)')
own = r[(r.calibration == 0) & (r.kind == 'frame')].merge(b[['id', 'set', 't0']], on='id')
own = own[own.set.isin([A, Bs]) & (own.frame >= own.t0) & (own.frame <= own.t0 + 14) & own.rating.isin(['sharp', 'soft'])]
print(own.assign(sh=(own.rating == 'sharp').astype(int)).pivot_table(index='rater', columns='set', values='sh',
                                                                        aggfunc=['mean', 'size']).round(3).to_string())
