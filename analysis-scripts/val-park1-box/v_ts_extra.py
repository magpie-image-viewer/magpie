"""Validator: TS extras - takeoff-weighted run-level exact permutation, composition checks, rater strata."""

import itertools
import numpy as np, pandas as pd

rng = np.random.default_rng(21)
t = pd.read_csv('keyed/v_ts_takeoffs.csv')


def tw_runexact(d):
    runs = d.run.unique()
    ts = d.groupby('run').TS.first()
    obs = d[d.TS == 2].share.mean() - d[d.TS == -2].share.mean()
    k = (ts == 2).sum()
    v = []
    for c in itertools.combinations(runs, k):
        g = d.run.isin(c)
        v.append(d[g].share.mean() - d[~g].share.mean())
    return obs, np.mean(np.abs(v) >= abs(obs) - 1e-12), len(v)


print('takeoff-weighted run-level exact: diff %+.3f p %.3f (%d)' % tw_runexact(t))
small = ~t.species.isin(['hooded crow'])
for name, d in [
    ('no crows', t[small]),
    ('no crows, without run 4', t[small & (t.run != 4)]),
    ('crows only', t[~small]),
]:
    a, c = d[d.TS == -2], d[d.TS == 2]
    print(
        '%-26s TS-2 %.2f (n %d, runs %s) TS+2 %.2f (n %d, runs %s) diff %+.2f'
        % (
            name,
            a.share.mean(),
            len(a),
            sorted(a.run.unique()),
            c.share.mean(),
            len(c),
            sorted(c.run.unique()),
            c.share.mean() - a.share.mean(),
        )
    )


def perm_strat(d, strata, n=20000):
    obs = d[d.TS == 2].share.mean() - d[d.TS == -2].share.mean()
    x = d.share.values
    g = (d.TS == 2).values
    s = d[strata].values
    cnt = 0
    for _ in range(n):
        gg = g.copy()
        for u in np.unique(s):
            ii = np.where(s == u)[0]
            gg[ii] = rng.permutation(g[ii])
        cnt += abs(x[gg].mean() - x[~gg].mean()) >= abs(obs) - 1e-12
    return obs, (cnt + 1) / (n + 1)


print('stratified by main rater: diff %+.3f p %.3f' % perm_strat(t, 'rater'))
print(
    'stratified by takeoff type: diff %+.3f p %.3f' % perm_strat(t[t.takeoff_type.isin(['fly', 'hop'])], 'takeoff_type')
)
