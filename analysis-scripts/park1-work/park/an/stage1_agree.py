"""Stage-1 agreement on the calibration set (orders 1-8: R1 main ratings + R2-R4 overlap files) and R1's repeat
(orders 1-5). Takeoff call, t0, af_on_bird_pre, and per-frame box_on_bird in t0..t0+14 (the secondary endpoint).
box_on_bird coding: yes = 1; no / none (no red box) = 0; unclear dropped. Pairwise % agreement and Fleiss' kappa on
frames rated by all four. Also the per-burst share of frames with the box on the bird (the endpoint) per rater.
Reads only rating files (no key). Usage: python3 stage1_agree.py"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import itertools, numpy as np, pandas as pd

BL = f'{PATHS.RAWS}/park1-work/park_blind/'
B, F = [], []
b = pd.read_csv(BL + 'ratings_bursts_R1.csv')
b['rater'] = 'R1'
B.append(b[b.order <= 8])
f = pd.read_csv(BL + 'ratings_frames_R1.csv')
f['rater'] = 'R1'
F.append(f[f.id.isin(b[b.order <= 8].id)])
for r in (2, 3, 4):
    b = pd.read_csv(BL + f'overlap_bursts_R{r}.csv')
    b['rater'] = f'R{r}'
    B.append(b)
    f = pd.read_csv(BL + f'overlap_frames_R{r}.csv')
    f['rater'] = f'R{r}'
    F.append(f)
B, F = pd.concat(B), pd.concat(F)
print('== burst calls (orders 1-8)')
print(B.pivot_table(index=['order', 'id'], columns='rater', values='t0', aggfunc='first').to_string())
print(B.pivot_table(index=['order', 'id'], columns='rater', values='af_on_bird_pre', aggfunc='first').to_string())
F = F.merge(B[['id', 'rater', 't0']], on=['id', 'rater'])
F = F[(F.frame >= F.t0) & (F.frame <= F.t0 + 14)]
F['bob'] = F.box_on_bird.map({'yes': 1, 'no': 0, 'none': 0})
w = F.pivot_table(index=['id', 'frame'], columns='rater', values='bob', aggfunc='first')
full = w.dropna()
print(f'\n== box_on_bird, frames t0..t0+14: {len(w)} frames rated by >= 1 rater, {len(full)} by all 4')
for a, c in itertools.combinations(full.columns, 2):
    print(f'  {a}-{c}: agreement {(full[a] == full[c]).mean():.2f}')
# Fleiss kappa
n = full.shape[1]
p1 = full.sum(1) / n
P_i = (full.sum(1) * (full.sum(1) - 1) + (n - full.sum(1)) * (n - full.sum(1) - 1)) / (n * (n - 1))
pbar = full.values.mean()
Pe = pbar**2 + (1 - pbar) ** 2
kappa = (P_i.mean() - Pe) / (1 - Pe)
print(
    f'  Fleiss kappa {kappa:.2f} (share yes {pbar:.2f}); frames where all 4 agree {((full.sum(1) == 0) | (full.sum(1) == n)).mean():.2f}'
)
e = F.groupby(['id', 'rater']).bob.mean().unstack()
print('\n== per-burst share of frames t0..t0+14 with the box on the bird (endpoint), by rater')
print(e.round(2).to_string())
print(
    f'  max between-rater range per burst: median {(e.max(1) - e.min(1)).median():.2f}, max {(e.max(1) - e.min(1)).max():.2f}'
)
# stage-1 sharp calls by rater (the non-comparability)
print('\n== stage-1 rating by rater on the calibration frames (t0..t0+14)')
print(pd.crosstab(F.rater, F.rating).to_string())
# R1 repeat
rb = pd.read_csv(BL + 'repeat_bursts_R1.csv')
rf = pd.read_csv(BL + 'repeat_frames_R1.csv')
ob = pd.read_csv(BL + 'ratings_bursts_R1.csv')
of = pd.read_csv(BL + 'ratings_frames_R1.csv')
m = rb.merge(ob, on='id', suffixes=('_rep', '_orig'))
print('\n== R1 repeat (orders 1-5): takeoff / t0 / af_pre')
print(
    m[
        ['id', 'takeoff_orig', 'takeoff_rep', 't0_orig', 't0_rep', 'af_on_bird_pre_orig', 'af_on_bird_pre_rep']
    ].to_string(index=False)
)
mf = rf.merge(of, on=['id', 'frame'], suffixes=('_rep', '_orig'))
print(
    f'  frames in both: {len(mf)}; rating agreement {(mf.rating_rep == mf.rating_orig).mean():.2f}; '
    f'box_on_bird agreement {(mf.box_on_bird_rep == mf.box_on_bird_orig).mean():.2f}'
)
