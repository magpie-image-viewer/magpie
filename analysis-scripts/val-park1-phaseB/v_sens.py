"""Pre-declared sensitivities (§4.1 items 2, 4, 5) plus distance/extender/selection probes, validator's own code.
Also: test-inversion (shift-model) permutation CIs at takeoff and run level."""

import numpy as np, pandas as pd
from vcommon import *
from v_build import *

p = build()
r, asg, man, k2 = stage2()


def strat(y, g, s, wtype='n'):
    y, g, s = map(np.asarray, (y, g, s))
    g = g.astype(bool)
    num = den = 0.0
    for h in np.unique(s):
        m = s == h
        if g[m].any() and (~g[m]).any():
            n1, n0 = (g & m).sum(), (~g & m).sum()
            w = m.sum() if wtype == 'n' else n1 * n0 / (n1 + n0)
            num += w * (y[m & g].mean() - y[m & ~g].mean())
            den += w
    return num / den if den else np.nan, den


def strat_perm(y, g, s, wtype='n', n=20000, seed=501):
    y, g, s = np.asarray(y, float), np.asarray(g, bool), np.asarray(s)
    obs, used = strat(y, g, s, wtype)
    rng = np.random.default_rng(seed)
    idx = [np.where(s == h)[0] for h in np.unique(s)]
    null = np.empty(n)
    for k in range(n):
        gg = g.copy()
        for ix in idx:
            gg[ix] = rng.permutation(g[ix])
        null[k] = strat(y, gg, s, wtype)[0]
    return obs, (np.sum(np.abs(null) >= abs(obs) - 1e-12) + 1) / (n + 1), used


def line(name, q, strata=None, wtype='n', col='share'):
    y, g = q[col].values, q.arm.values
    if strata is None:
        c, _ = boot(y, g, n=20000, seed=502)
        d, pp, _ = perm_mc(y, g, n=100000, seed=503)
        rl = q.groupby('run').agg(y=(col, 'mean'), arm=('arm', 'first')).reset_index()
        rtxt = ''
        if rl.arm.nunique() == 2:
            ro, rp, rn, _ = exact_runs(rl.y, rl.arm)
            rtxt = f' | runs {int((~rl.arm).sum())}/{int(rl.arm.sum())} {ro:+.3f} exact p {rp:.3f}'
        print(f'{name:52s} n {int((~g).sum()):2d}/{int(g.sum()):2d} diff {d:+.3f} CI {ci(c)} p {pp:.3f}{rtxt}')
    else:
        s = q[strata].values if isinstance(strata, str) else strata
        d0, p0, _ = perm_mc(y, g, n=50000, seed=504, strata=s)
        d1, p1, used = strat_perm(y, g, s, wtype)
        print(
            f'{name:52s} n {int((~g).sum()):2d}/{int(g.sum()):2d} plain {d0:+.3f} p {p0:.3f}; weighted({wtype}) {d1:+.3f} p {p1:.3f} (bursts in mixed strata {used:.0f})'
        )


print('=== pre-declared ===')
line('primary', p)
line('4a stage-2 rater stratum', p, 's2rater')
# 4b rater-centred: rater mean share over all their own stage-2 bursts (window, >=1 judged), calibration = raters' mean
sa, x, pr = build(return_all=True, min_j=1)
own = pr[pr.cal == 0].groupby('rater').sh.mean()
calm = own.mean()
print('   rater means over own stage-2 bursts (eligible TS+-2, window):', own.round(3).to_dict())
# also over ALL their stage-2 bursts incl. other settings
sa_all, xa, pra = build(return_all=True, min_j=1, sets=(A, B, 'TS+0 AD+2', 'TS-2 AD+0', 'TS+2 AD+0'))
own_all = pra[pra.cal == 0].groupby('rater').sh.mean()
print('   rater means over all own stage-2 bursts (all settings, window):', own_all.round(3).to_dict())
for nm, mref in (('own TS+-2', own), ('own all settings', own_all)):
    q = p.copy()
    q['c'] = q.share - q.s2rater.map(mref).fillna(mref.mean())
    line(f'4b rater-centred ({nm})', q, col='c')
line('5a >=3 judged', build(min_j=3))
line('5a >=3, calibration each-rater rule', build(min_j=3, cal='each'))
line('5b time-block stratum', p, 'block')
line('5b time-block stratum', p, 'block', wtype='cmh')
line('5c fly-only', p[p.takeoff_type == 'fly'])
line('   hop-only (not declared)', p[p.takeoff_type == 'hop'])
line('5d bare lens only', p[p.ext == 'bare'])
line('5d extender stratum', p, 'ext')
line('5d clutter stratum', p, 'clutter')
line('5d scene stratum', p, 'scene')
p['band3'] = pd.cut(p.fd_m, [0, 12, 25, 1e3], labels=['<12', '12-25', '>25'])
line('5d distance band <12/12-25/>25 (analyst)', p, 'band3')
p['nearfar'] = np.where(p.fd_m < 30, 'near', 'far')
line('   near/far split at 30 m (natural gap 21-44 m)', p, 'nearfar')
line('   near/far split at 30 m', p, 'nearfar', wtype='cmh')
line('   near only (< 30 m)', p[p.fd_m < 30])
line('   far only (> 30 m)', p[p.fd_m > 30])
line('   near, bare lens only', p[(p.fd_m < 30) & (p.ext == 'bare')])
line('5d 6-25 m', p[p.fd_m.between(6, 25)])
line('5e run level (see run column)', p)
line('item 2: takeoff yes + unclear', build(takeoffs=('yes', 'unclear')))
line('first-2 = first 2 eligible', build(first2='eligible'))
line('no first-2 exclusion', build(first2='none'))
line('bird_judgeable == yes only', p[p.bird_judgeable == 'yes'])
line('drop second-session rater images', build(drop_second=True))
line('drop second-session, >=3', build(drop_second=True, min_j=3))
line('calibration share = pooled frames (>=3)', build(min_j=3, cal='pooled'))

# regression: share ~ arm + log(dist) + ext + clutter, Freedman-Lane
q = p.copy()
X0 = np.column_stack(
    [
        np.ones(len(q)),
        np.log(q.fd_m),
        (q.ext == '1.4x').astype(float),
        (q.clutter == 'some').astype(float),
        (q.clutter == 'dense').astype(float),
    ]
)
X = np.column_stack([X0, q.arm.astype(float)])
yv = q.share.values
beta = np.linalg.lstsq(X, yv, rcond=None)[0]
b0 = np.linalg.lstsq(X0, yv, rcond=None)[0]
fit0 = X0 @ b0
res0 = yv - fit0
rng = np.random.default_rng(505)
cnt = 0
N = 20000
for _ in range(N):
    ys = fit0 + rng.permutation(res0)
    bb = np.linalg.lstsq(X, ys, rcond=None)[0]
    cnt += abs(bb[-1]) >= abs(beta[-1])
print(
    f'regression share ~ log dist + ext + clutter + arm: arm {beta[-1]:+.3f}, Freedman-Lane p {(cnt + 1) / (N + 1):.3f}; '
    f'log-dist coef {beta[1]:+.3f}'
)
X0b = X0[:, :2]
Xb = np.column_stack([X0b, q.arm.astype(float)])
beta2 = np.linalg.lstsq(Xb, yv, rcond=None)[0]
print(f'regression share ~ log dist + arm: arm {beta2[-1]:+.3f}')


# test-inversion CIs (shift model)
def inv_ci(y, g, exact=True, grid=np.arange(-0.70, 0.701, 0.005)):
    acc = []
    for d0 in grid:
        yy = y - d0 * g
        if exact:
            _, pp, _, _ = perm_exact(yy, g)
        else:
            _, pp, _, _ = exact_runs(yy, g)
        if pp > 0.05:
            acc.append(d0)
    return (min(acc), max(acc)) if acc else (np.nan, np.nan)


y, g = p.share.values, p.arm.values.astype(bool)
print(
    'takeoff-level exact-permutation test-inversion 95% CI:',
    ['%+.3f' % v for v in inv_ci(y, g, grid=np.arange(-0.5, 0.501, 0.01))],
)
rl = p.groupby('run').agg(y=('share', 'mean'), arm=('arm', 'first')).reset_index()
print(
    'run-level exact-permutation test-inversion 95% CI (3 vs 7 runs):',
    ['%+.3f' % v for v in inv_ci(rl.y.values, rl.arm.values.astype(bool), exact=False)],
)
# t-based run-level CI
sdr = pooled_sd(rl.y, rl.arm)
d_r = mdiff(rl.y, rl.arm)
se = sdr * np.sqrt(1 / 3 + 1 / 7)
print(f'run-level t(8) 95% CI: [{d_r - 2.306 * se:+.3f}, {d_r + 2.306 * se:+.3f}]')
se_b = pooled_sd(y, g) * np.sqrt(1 / 8 + 1 / 18)
print(f'takeoff-level t(24) 95% CI: [{mdiff(y, g) - 2.064 * se_b:+.3f}, {mdiff(y, g) + 2.064 * se_b:+.3f}]')
