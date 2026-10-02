"""Validator: pre-declared secondary box endpoint TS -2 vs TS +2 (A/D +2), takeoff- and run-level, LORO, strata."""

import itertools
import numpy as np, pandas as pd
import v_load as V

rng = np.random.default_rng(11)
b, rf, m = V.load()
tk = b[b.takeoff == 'yes'].sort_values('ts0')
first2 = tk.B.iloc[:2].tolist()
print(
    'session first 2 takeoffs (time order):',
    first2,
    tk[['B', 't0', 'af_on_bird_pre', 'TS', 'AD', 'run']].iloc[:3].to_dict('records'),
)
t = V.fate_sample(b)
t = t[t.AD == 2]
t = t[t.TS.isin([-2, 2])]
w = V.window(t, rf)
s = w.groupby('id').bob.agg(['mean', 'count']).rename(columns={'mean': 'share', 'count': 'ncall'}).reset_index()
t = t.merge(s, on='id', how='left')
t0 = t.copy()
t = t[~t.B.isin(first2) & (t.ncall >= 5)].copy()
print(
    'eligible before first-2 / >=5 rules: %d; after: %d (TS-2 %d, TS+2 %d); dropped by >=5: %s'
    % (len(t0), len(t), (t.TS == -2).sum(), (t.TS == 2).sum(), t0[t0.ncall < 5].B.tolist())
)
print('runs: TS-2 %s, TS+2 %s' % (sorted(t[t.TS == -2].run.unique()), sorted(t[t.TS == 2].run.unique())))


def diff(d):
    return d[d.TS == 2].share.mean() - d[d.TS == -2].share.mean()


def perm(d, n=20000, strata=None):
    obs = diff(d)
    x = d.share.values
    g = d.TS.values == 2
    cnt = 0
    for _ in range(n):
        if strata is None:
            gg = rng.permutation(g)
        else:
            gg = g.copy()
            for st in np.unique(d[strata].values):
                ii = np.where(d[strata].values == st)[0]
                gg[ii] = rng.permutation(g[ii])
        dd = x[gg].mean() - x[~gg].mean()
        cnt += abs(dd) >= abs(obs) - 1e-12
    return obs, (cnt + 1) / (n + 1)


def boot(d, n=5000):
    a, c = d[d.TS == -2].share.values, d[d.TS == 2].share.values
    v = [rng.choice(c, len(c)).mean() - rng.choice(a, len(a)).mean() for _ in range(n)]
    return np.percentile(v, [2.5, 97.5])


def runexact(d):
    r = d.groupby('run').agg(share=('share', 'mean'), TS=('TS', 'first'))
    obs = r[r.TS == 2].share.mean() - r[r.TS == -2].share.mean()
    runs = r.index.values
    k = (r.TS == 2).sum()
    vals = []
    for c in itertools.combinations(range(len(runs)), k):
        g = np.zeros(len(runs), bool)
        g[list(c)] = True
        vals.append(r.share.values[g].mean() - r.share.values[~g].mean())
    vals = np.array(vals)
    return obs, np.mean(np.abs(vals) >= abs(obs) - 1e-12), len(vals), r


obs, p = perm(t)
print(
    '\nPRE-DECLARED: TS-2 %.3f (n %d) vs TS+2 %.3f (n %d); +2 - (-2) = %.3f %s; perm p %.3f'
    % (
        t[t.TS == -2].share.mean(),
        (t.TS == -2).sum(),
        t[t.TS == 2].share.mean(),
        (t.TS == 2).sum(),
        obs,
        boot(t).round(2),
        p,
    )
)
o, pr, nc, r = runexact(t)
print('run-level exact (mean of run means): diff %.3f, p %.3f over %d assignments' % (o, pr, nc))
print(r.assign(n=t.groupby('run').size()).round(2).to_string())
t['block'] = pd.cut(t.run, [0, 4, 10, 14, 19], labels=[1, 2, 3, 4])
print(
    'stratified by time block: p %.3f; by extender: p %.3f' % (perm(t, strata='block')[1], perm(t, strata='ext14')[1])
)
for name, sel in [
    ('fly', t.takeoff_type == 'fly'),
    ('hop', t.takeoff_type == 'hop'),
    ('bare', ~t.ext14),
    ('1.4x', t.ext14),
    ('without run 4', t.run != 4),
    ('6-25 m', t.fd_m.between(6, 25)),
    ('clutter some/dense', t.clutter.isin(['some', 'dense'])),
    ('Spot', t.spot),
    ('FZ1', ~t.spot),
]:
    d = t[sel]
    if (d.TS == 2).sum() < 2 or (d.TS == -2).sum() < 2:
        print('%-20s n %d/%d' % (name, (d.TS == -2).sum(), (d.TS == 2).sum()))
        continue
    o, p = perm(d, 10000)
    ro, rp, nc, _ = runexact(d) if d.run.nunique() > 2 else (np.nan, np.nan, 0, None)
    print(
        '%-20s n %2d/%2d  %.2f vs %.2f  diff %+.2f %s p %.3f | run-level %+.2f p %.2f (%d)'
        % (
            name,
            (d.TS == -2).sum(),
            (d.TS == 2).sum(),
            d[d.TS == -2].share.mean(),
            d[d.TS == 2].share.mean(),
            o,
            boot(d, 2000).round(2),
            p,
            ro,
            rp,
            nc,
        )
    )
print('\nleave-one-run-out:')
for ru in sorted(t.run.unique()):
    d = t[t.run != ru]
    print('  drop run %2d (TS %+d, n %2d): diff %+.3f' % (ru, t[t.run == ru].TS.iloc[0], (t.run == ru).sum(), diff(d)))
# arms
print(
    '\narms: ',
    t.groupby('TS')
    .agg(
        n=('id', 'size'),
        ext14=('ext14', 'mean'),
        spot=('spot', 'mean'),
        dist=('fd_m', 'median'),
        fly=('takeoff_type', lambda x: (x == 'fly').mean()),
        clear=('clutter', lambda x: (x == 'clear').mean()),
        dark=('tone', lambda x: (x == 'dark').mean()),
    )
    .round(2)
    .to_string(),
)
print('\nspecies by arm:\n', pd.crosstab(t.species, t.TS).to_string())
# alternative reading of "first 2 takeoffs": the first two ELIGIBLE takeoffs
t2 = t0[t0.ncall >= 5].sort_values('ts0').iloc[2:]
print(
    '\nalt exclusion (first two eligible dropped: %s): diff %+.3f p %.3f'
    % (t0[t0.ncall >= 5].sort_values('ts0').B.iloc[:2].tolist(), *perm(t2, 10000))
)
t.to_csv('keyed/v_ts_takeoffs.csv', index=False)
