"""Validator: takeoff-type driver (fly vs hop) with within-run permutation and run-cluster OLS; TS within species."""

import numpy as np, pandas as pd
import v_load as V

rng = np.random.default_rng(3)
b, rf, m = V.load()
t = V.fate_sample(b)
w = V.window(t, rf)
s = w.groupby('id').bob.mean().rename('share')
t = t.merge(s, on='id')
iso = m.groupby('B').iso.median().rename('iso')
t = t.merge(iso, on='B')
t = t[t.takeoff_type.isin(['fly', 'hop'])].copy()
t['fly'] = (t.takeoff_type == 'fly').astype(float)
print(
    'n %d (fly %d hop %d), runs %d; runs with both types: %d'
    % (len(t), t.fly.sum(), (1 - t.fly).sum(), t.run.nunique(), (t.groupby('run').fly.nunique() == 2).sum())
)
obs = t[t.fly == 1].share.mean() - t[t.fly == 0].share.mean()


def within_run_perm(d, col, n=20000):
    x = d.share.values
    g = d[col].values.astype(bool)
    runs = d.run.values
    idx = [np.where(runs == r)[0] for r in np.unique(runs)]

    # within-run statistic: mean over runs with both groups of (mean fly - mean hop), weighted by run size
    def stat(gg):
        v, wts = [], []
        for ii in idx:
            a, c = x[ii][gg[ii]], x[ii][~gg[ii]]
            if len(a) and len(c):
                v.append(a.mean() - c.mean())
                wts.append(len(ii))
        return np.average(v, weights=wts)

    o = stat(g)
    cnt = 0
    for _ in range(n):
        gg = g.copy()
        for ii in idx:
            gg[ii] = rng.permutation(g[ii])
        cnt += abs(stat(gg)) >= abs(o) - 1e-12
    return o, (cnt + 1) / (n + 1)


print(
    'fly - hop pooled %.3f; within-run (runs with both, size-weighted) %.3f, within-run perm p %.5f'
    % (obs, *within_run_perm(t, 'fly'))
)
# OLS with run-cluster bootstrap
t['dense'] = (t.clutter == 'dense').astype(float)
t['some'] = (t.clutter == 'some').astype(float)
t['dark'] = (t.tone == 'dark').astype(float)
t['ldist'] = np.log(t.fd_m)
t['liso'] = np.log(t.iso)
t['ext'] = t.ext14.astype(float)
t['spt'] = t.spot.astype(float)
t['ts'] = t.TS / 2
cols = ['fly', 'dense', 'some', 'dark', 'ldist', 'ext', 'spt', 'liso', 'ts']
for c in ['ldist', 'liso']:
    t[c] = (t[c] - t[c].mean()) / t[c].std()


def ols(d):
    X = np.column_stack([np.ones(len(d))] + [d[c].values for c in cols])
    y = d.share.values
    return np.linalg.lstsq(X, y, rcond=None)[0][1:]


est = ols(t)
runs = t.run.unique()
B = []
for _ in range(4000):
    rs = rng.choice(runs, len(runs))
    d = pd.concat([t[t.run == r] for r in rs])
    if d.fly.nunique() < 2:
        continue
    B.append(ols(d))
B = np.array(B)
for k, c in enumerate(cols):
    lo, hi = np.percentile(B[:, k], [2.5, 97.5])
    p = 2 * min(np.mean(B[:, k] <= 0), np.mean(B[:, k] >= 0))
    print('  %-6s %+.2f [%+.2f, %+.2f] boot p %.4f' % (c, est[k], lo, hi, p))
print('bootstrap reps kept', len(B))
# TS within species (secondary endpoint sample)
ts = pd.read_csv('keyed/v_ts_takeoffs.csv')
for sp in ['blue tit', 'hooded crow', 'great tit']:
    d = ts[ts.species == sp]
    print(
        'TS within %-12s: TS-2 %.2f (n %d, runs %s) vs TS+2 %.2f (n %d, runs %s)'
        % (
            sp,
            d[d.TS == -2].share.mean(),
            (d.TS == -2).sum(),
            sorted(d[d.TS == -2].run.unique()),
            d[d.TS == 2].share.mean(),
            (d.TS == 2).sum(),
            sorted(d[d.TS == 2].run.unique()),
        )
    )
# coding sensitivity for clutter: reference = some (as in bx_drivers) vs reference = clear
t['clear'] = (t.clutter == 'clear').astype(float)
for cc in [
    ['fly', 'dense', 'clear', 'dark', 'ldist', 'ext', 'spt', 'liso', 'ts'],
    ['fly', 'dense', 'dark', 'ldist', 'ext', 'spt', 'liso', 'ts'],
]:
    cols = cc
    est = ols(t)
    B = []
    for _ in range(3000):
        rs = rng.choice(runs, len(runs))
        d = pd.concat([t[t.run == r] for r in rs])
        B.append(ols(d))
    B = np.array(B)
    k = cols.index('dense')
    print(
        'clutter coding %s: dense %+.2f [%+.2f, %+.2f] p %.3f'
        % (
            'ref some (dense, clear dummies)' if 'clear' in cc else 'dense vs rest',
            est[k],
            *np.percentile(B[:, k], [2.5, 97.5]),
            2 * min(np.mean(B[:, k] <= 0), np.mean(B[:, k] >= 0)),
        )
    )
    if 'clear' in cc:
        k2 = cols.index('clear')
        print('   clear vs some %+.2f [%+.2f, %+.2f]' % (est[k2], *np.percentile(B[:, k2], [2.5, 97.5])))
