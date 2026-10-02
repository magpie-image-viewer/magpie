"""Secondary endpoint (box on bird, stage-1 main rater) and locatable-frame counts, validator's own code."""

import numpy as np, pandas as pd
from vcommon import *
from v_build import *

b, fr = stage1()
bx, ball = box_table()
print(
    'eligible',
    len(ball),
    ' with >=5 box calls',
    len(bx),
    ' dropped (<5 calls):',
    ball[ball.calls < 5][['B', 'set', 'calls']].values.tolist(),
)
print('unclear box calls in windows (dropped):', int(ball.unclear_calls.sum()))
y, g = bx.box_share.values, bx.arm.values
for arm in (False, True):
    q = bx[bx.arm == arm]
    print(
        f'TS+2={arm}: n {len(q)}, runs {q.run.nunique()} {sorted(q.run.unique().tolist())}, mean {q.box_share.mean():.3f}'
    )
c95, _ = boot(y, g, n=50000, seed=201)
o, pmc, _ = perm_mc(y, g, n=200000, seed=202)
print(f'declared: diff {o:+.4f} CI {ci(c95)} MC p {pmc:.4f}')
if len(y) <= 60:
    pass
rl = (
    bx.groupby('run')
    .agg(
        y=('box_share', 'mean'),
        arm=('arm', 'first'),
        n=('box_share', 'size'),
        ext=('ext', lambda v: (v == '1.4x').mean()),
    )
    .reset_index()
)
ro, rp, rn, _ = exact_runs(rl.y, rl.arm)
print(f'run level (run means): diff {ro:+.4f} exact p {rp:.4f} over {rn}')
# run-label permutation with burst-level statistic (the box report's variant?)
runs_ = rl.run.values
arms_ = rl.arm.values
import itertools

obs = mdiff(y, g)
cnt = tot = 0
for c in itertools.combinations(range(len(runs_)), int(arms_.sum())):
    lab = dict(zip(runs_, np.isin(np.arange(len(runs_)), c)))
    gg = bx.run.map(lab).values.astype(bool)
    cnt += abs(mdiff(y, gg)) >= abs(obs) - 1e-12
    tot += 1
print(f'run-label permutation, burst-level statistic: p {cnt / tot:.4f} over {tot}')
print(rl.to_string(index=False))
# ICC / design effect
d = bx[['box_share', 'run']]
k = d.groupby('run').size()
n_, a_ = len(d), len(k)
m0 = (n_ - (k**2).sum() / n_) / (a_ - 1)
msb = (k * (d.groupby('run').box_share.mean() - d.box_share.mean()) ** 2).sum() / (a_ - 1)
msw = ((d.box_share - d.groupby('run').box_share.transform('mean')) ** 2).sum() / (n_ - a_)
icc = (msb - msw) / (msb + (m0 - 1) * msw)
print(
    f'ICC by run {icc:.3f}, m0 {m0:.2f}, deff {1 + (m0 - 1) * icc:.2f}; MDE unclustered {mde_normal(y, g):.3f}, '
    f'with deff {mde_normal(y, g) * np.sqrt(1 + (m0 - 1) * icc):.3f}'
)


def show(name, m):
    q = bx[m]
    if q.arm.nunique() < 2:
        print(f'{name}: one arm only')
        return
    yy, gg = q.box_share.values, q.arm.values
    cc, _ = boot(yy, gg, n=20000, seed=203)
    o, p_, _ = perm_mc(yy, gg, n=50000, seed=204)
    rr = q.groupby('run').agg(y=('box_share', 'mean'), arm=('arm', 'first')).reset_index()
    rp_ = exact_runs(rr.y, rr.arm)[1] if rr.arm.nunique() == 2 else np.nan
    print(
        f'{name:38s} n {int((~gg).sum())}/{int(gg.sum())}  A {yy[~gg].mean():.3f} B {yy[gg].mean():.3f} diff {o:+.3f} '
        f'CI {ci(cc)} p {p_:.3f}  runs {int((~rr.arm).sum())}/{int(rr.arm.sum())} run-exact p {rp_:.3f}'
    )


fdw = bx.fd_m
show('declared', np.ones(len(bx), bool))
show('bare lens', bx.ext == 'bare')
show('1.4x only', bx.ext == '1.4x')
show('without run 4', bx.run != 4)
show('6-25 m (burst median lens distance)', fdw.between(6, 25))
show('6-25 m without run 4', fdw.between(6, 25) & (bx.run != 4))
show('6-25 m bare lens', fdw.between(6, 25) & (bx.ext == 'bare'))
show('hop', bx.takeoff_type == 'hop')
show('fly', bx.takeoff_type == 'fly')
show('only the 26 primary bursts', bx.B.isin(pd.read_csv(V + 'v_bursts_primary.csv').B))
print('leave-one-run-out (burst level):')
for r_ in sorted(bx.run.unique()):
    q = bx[bx.run != r_]
    print(f'   drop run {r_:2d}: diff {mdiff(q.box_share, q.arm):+.3f}')
# stage-1 main rater x arm for the box sample (rater strictness)
print('stage-1 main rater x arm (box sample):', pd.crosstab(bx.r1, bx.arm).to_dict())
print('mean box share by stage-1 rater:', bx.groupby('r1').box_share.mean().round(3).to_dict())
o_, p_, _ = perm_mc(y, g, n=50000, seed=205, strata=bx.r1.values)
print(f'rater-stratified perm (plain diff): p {p_:.3f}')
# run 4 anatomy: what are the box=no frames? (stage-1 reason / source)
y4 = fr.merge(bx[['id', 't0i', 'run', 'arm', 'ext']], on='id')
y4 = y4[(y4.frame >= y4.t0i) & (y4.frame <= y4.t0i + 14)]
y4['grp'] = np.where(y4.run == 4, 'run4', np.where(y4.arm, 'TS+2 other', 'TS-2'))
print('box_on_bird calls by group:\n', pd.crosstab(y4.grp, y4.box_on_bird).to_string())
print(
    'reason when box_on_bird in (no, none):\n',
    pd.crosstab(
        y4[y4.box_on_bird.isin(['no', 'none'])].grp, y4[y4.box_on_bird.isin(['no', 'none'])].reason.fillna('-')
    ).to_string(),
)

print('\n=== LOCATABLE FRAMES (all 61 eligible) ===')
s, x, pr = build(return_all=True)
s['loc_share'] = s.n_loc / s.win_n
s['jud_share'] = s.nj / s.win_n
s['enters'] = s.in_primary.astype(float)
for col in ('loc_share', 'jud_share', 'enters'):
    yy, gg = s[col].values, s.arm.values
    cc, _ = boot(yy, gg, n=20000, seed=206)
    o, p_, _ = perm_mc(yy, gg, n=50000, seed=207)
    rr = s.groupby('run').agg(y=(col, 'mean'), arm=('arm', 'first')).reset_index()
    ro_, rp_, rn_, _ = exact_runs(rr.y, rr.arm)
    print(
        f'{col:10s}: A {yy[~gg].mean():.3f} B {yy[gg].mean():.3f} diff {o:+.3f} CI {ci(cc)} p {p_:.3f}; run level {ro_:+.3f} exact p {rp_:.3f} ({rn_})'
    )
print('per-run locatable share / entering primary:')
print(
    s.groupby(['run', 'set'])
    .agg(
        takeoffs=('B', 'size'),
        win=('win_n', 'sum'),
        loc=('n_loc', 'sum'),
        enter=('in_primary', 'sum'),
        ext=('ext', lambda v: (v == '1.4x').sum()),
    )
    .reset_index()
    .to_string(index=False)
)
s[['B', 'set', 'run', 'ext', 'fd_m', 'win_n', 'n_loc', 'nj', 'in_primary', 'share']].merge(
    bx[['B', 'calls', 'box_share']], on='B', how='left'
).to_csv(V + 'v_locatable_box.csv', index=False, float_format='%.4f')
