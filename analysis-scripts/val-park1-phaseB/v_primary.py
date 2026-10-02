"""Validator's re-derivation of the phase-B primary: sample flow, per-takeoff shares, diff, bootstrap CI,
Monte-Carlo + exact permutation p, exact run permutation, MDE (normal, t, simulated permutation power)."""

import sys
import numpy as np, pandas as pd
from vcommon import *
from v_build import *

b, fr = stage1()
r, asg, man, k2 = stage2()
fl = frame_level()

print('=== SAMPLE FLOW (per arm: TS-2 = A, TS+2 = B) ===')
for arm in (A, B):
    c = b[b.set == arm]
    ty = c[c.takeoff == 'yes']
    tu = c[c.takeoff == 'unclear']
    print(
        f'{arm}: candidates {len(c)} (runs {c.run.nunique()}); takeoff yes {len(ty)} (unclear {len(tu)}; '
        f'unclear with t0 {int(tu.t0i.notna().sum())})'
    )
    print(
        f'   yes & t0==0: {int((ty.t0i == 0).sum())}; yes & t0>0: {int((ty.t0i > 0).sum())}; '
        f'af_pre among yes: {ty.af_on_bird_pre.value_counts().to_dict()}'
    )
    print(
        f'   t0==0 rows af_pre: {ty[ty.t0i == 0].af_on_bird_pre.value_counts().to_dict()}; '
        f'in_air_at_start among yes: {ty.in_air_at_start.value_counts().to_dict()}'
    )
bb = b.sort_values('B')
print(
    'first takeoffs of the session (B, set, takeoff, t0, af_pre):',
    bb[bb.takeoff.isin(['yes', 'unclear'])][['B', 'set', 'takeoff', 't0i', 'af_on_bird_pre']].head(4).values.tolist(),
)
s, x, pr = build(return_all=True)
print('eligible after first-2 (TS+2 = True):', s.groupby('arm').size().to_dict())
sall, _, _ = build(first2='none', return_all=True)
print(
    '   eligible without first-2 rule:',
    sall.groupby('arm').size().to_dict(),
    ' dropped by first-2:',
    sorted(set(sall.B) - set(s.B)),
)
for arm, g in s.groupby('arm'):
    print(
        f'arm TS+2={arm}: takeoffs {len(g)}, window frames {int(g.win_n.sum())}, locatable {int(g.n_loc.sum())} '
        f'({g.n_loc.sum() / g.win_n.sum():.3f}), judged {g.nj.sum():.1f}, >=5 locatable {int((g.n_loc >= 5).sum())}, '
        f'>=5 judged {int(g.in_primary.sum())}, runs in primary {g[g.in_primary].run.nunique()}, '
        f'median loc/takeoff {g.n_loc.median()}'
    )
cal = s[s.s2rater == 'cal']
print('calibration bursts among eligible:', cal[['B', 'set', 'nj', 'share', 'n_loc']].values.tolist())
# union rule for calibration: frames judged by >= 1 rater
xc = x[x.id.isin(cal.id)]
un = xc[xc.rating.isin(['sharp', 'soft'])].groupby('id').frame.nunique()
print(
    'calibration: frames judged by >=1 rater (union):',
    {int(s.set_index('id').B[i]): int(v) for i, v in un.items()},
    ' by all raters: ',
    {
        int(s.set_index('id').B[i]): int(v)
        for i, v in xc[xc.rating.isin(['sharp', 'soft'])]
        .groupby(['id', 'frame'])
        .size()
        .eq(4)
        .groupby('id')
        .sum()
        .items()
    },
)

p = s[s.in_primary].copy()
# distance at the window (median lens distance over t0..t0+14 frames) and DOF
fl_ = fl[['Bm', 'j', 'fd_mm', 'dof']]
wd = []
for _, row in p.iterrows():
    q = fl_[(fl_.Bm == row.B) & (fl_.j >= row.t0i) & (fl_.j <= row.t0i + 14)]
    wd.append((q.fd_mm.median() / 1000, q.dof.median() / 1000))
p['fd_win'], p['dof_win'] = zip(*wd)
p['ext14'] = p.ext == '1.4x'
cols = [
    'B',
    'set',
    'run',
    'block',
    's2rater',
    'nj',
    'ns',
    'share',
    'takeoff_type',
    'scene',
    'clutter',
    'bird_judgeable',
    'fd_m',
    'fd_win',
    'dof_win',
    'ext',
    'win_n',
    'n_loc',
]
p[cols].to_csv(V + 'v_bursts_primary.csv', index=False, float_format='%.4f')
print('\n=== PER-TAKEOFF (keyed by B) ===')
print(p[cols].to_string(index=False, float_format=lambda v: f'{v:.3f}'))

y, g = p.share.values, p.arm.values
print('\n=== PRIMARY ===')
for arm in (False, True):
    q = p[p.arm == arm]
    print(
        f'TS+2={arm}: n {len(q)}, runs {q.run.nunique()} {sorted(q.run.unique())}, mean {q.share.mean():.3f}, '
        f'median {q.share.median():.3f}, SD {q.share.std():.3f}'
    )
ci95, bd = boot(y, g, n=50000, seed=101)
obs, pmc, null = perm_mc(y, g, n=200000, seed=102)
obs2, pex, nsplit, dex = perm_exact(y, g)
print(
    f'diff TS+2 - TS-2 = {obs:+.4f}; bootstrap 95% CI {ci(ci95)}; MC perm p {pmc:.4f} (200k); exact p {pex:.4f} over {nsplit} splits'
)
ci_c, _ = boot(y, g, n=20000, seed=103, clusters=p.run.values)
print(f'cluster bootstrap (runs within arm) CI {ci(ci_c)}')
# run level
rl = p.groupby('run').agg(y=('share', 'mean'), arm=('arm', 'first'), n=('share', 'size')).reset_index()
ro, rp, rn, rds = exact_runs(rl.y, rl.arm)
rci, _ = boot(rl.y.values, rl.arm.values, n=50000, seed=104)
print(
    f'run level: {rl.arm.sum()} vs {(~rl.arm).sum()} runs; diff {ro:+.4f}, bootstrap-over-runs CI {ci(rci)}, exact p {rp:.4f} over {rn}'
)
print(rl.to_string(index=False))
# MDE
sd = pooled_sd(y, g)
print(
    f'\nMDE normal (pooled SD {sd:.3f}): {mde_normal(y, g):.3f}; t(24) version: {(2.0639 + 0.8569) * sd * np.sqrt(1 / 8 + 1 / 18):.3f}'
)
print(
    f'MDE from exact null: 97.5th pct |d| {np.percentile(np.abs(dex), 95):.3f} + 0.84*SD(null) {0.8416 * dex.std():.3f} = '
    f'{np.percentile(np.abs(dex), 95) + 0.8416 * dex.std():.3f}'
)
sdr = pooled_sd(rl.y, rl.arm)
print(
    f'run level MDE normal (pooled SD of run means {sdr:.3f}, 3 vs 7): {2.8016 * sdr * np.sqrt(1 / 3 + 1 / 7):.3f}; '
    f't(8): {(2.306 + 0.889) * sdr * np.sqrt(1 / 3 + 1 / 7):.3f}'
)
# exact run permutation: smallest attainable two-sided p with these run means
print('run level: smallest attainable two-sided exact p =', round(np.mean(np.abs(rds) >= np.abs(rds).max() - 1e-12), 4))
if '--sim' in sys.argv:
    out = mde_sim(y, g, deltas=np.arange(0.20, 0.61, 0.04), nsim=1000, nperm=1000)
    print('simulated power of the permutation test (shift, clipped to [0,1]):', out)
# equivalence reading: which effects does the CI exclude? TOST-style 90 % CI
ci90 = np.percentile(bd, [5, 95])
print(
    f'90% bootstrap CI {ci(ci90)} -> equivalence margin needed to claim equivalence at 5 %: +/-{max(abs(ci90[0]), abs(ci90[1])):.3f}'
)
# test-inversion CIs: see v_sens.py
