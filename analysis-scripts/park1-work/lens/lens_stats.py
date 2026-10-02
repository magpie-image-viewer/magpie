"""Small stats helpers (numpy only; scipy is not installed).
boot(d, fn, cluster): percentile CI of fn(d) by resampling clusters (runs) with replacement (default 4000).
perm_within(d, lab, fn_diff, strata): permutation p of a group label shuffled within strata (two-sided, |stat|).
perm_runs(d, lab, fn_diff): exact / Monte-Carlo permutation of a RUN-level label (setting assigned per run).
holm(ps): Holm-adjusted p-values."""

import itertools, warnings

warnings.filterwarnings("ignore", category=RuntimeWarning)
import numpy as np, pandas as pd

rng = np.random.default_rng(20260924)


def boot(d, fn, cluster='run', nb=4000, q=(0.025, 0.975)):
    if cluster is None:
        n = len(d)
        out = []
        for _ in range(nb):
            out.append(fn(d.iloc[rng.integers(0, n, n)]))
    else:
        d = d.reset_index(drop=True)
        ix = [np.asarray(v) for v in d.groupby(cluster).indices.values()]
        out = []
        for _ in range(nb):
            pick = rng.integers(0, len(ix), len(ix))
            out.append(fn(d.iloc[np.concatenate([ix[i] for i in pick])]))
    out = np.array(out, float)
    return np.nanquantile(out, q[0]), np.nanquantile(out, q[1]), np.nanstd(out)


def perm_within(d, lab, fn_diff, strata=None, n=4000):
    obs = fn_diff(d, d[lab].values)
    lab0 = d[lab].values
    cnt = 0
    st = d[strata].astype(str).values if strata is not None else np.zeros(len(d), str)
    ks = [np.where(st == k)[0] for k in np.unique(st)]
    for _ in range(n):
        L = lab0.copy()
        for ii in ks:
            L[ii] = rng.permutation(L[ii])
        s = fn_diff(d, L)
        cnt += np.isfinite(s) and abs(s) >= abs(obs) - 1e-12
    return obs, (cnt + 1) / (n + 1)


def perm_runs(d, lab, fn_diff, n=20000):
    """label constant within run; permute run labels (exact if feasible)"""
    rl = d.groupby('run')[lab].first()
    runs = rl.index.values
    labs = rl.values
    obs = fn_diff(d, d[lab].values)
    vals = np.unique(labs)
    k = int((labs == vals[0]).sum())
    combos = None
    from math import comb

    if comb(len(runs), k) <= n:
        combos = itertools.combinations(range(len(runs)), k)
    cnt = tot = 0
    runidx = d.run.map({r: i for i, r in enumerate(runs)}).values
    it = combos if combos is not None else (rng.choice(len(runs), k, replace=False) for _ in range(n))
    for c in it:
        L = np.full(len(runs), vals[1], dtype=object)
        L[list(c)] = vals[0]
        s = fn_diff(d, L[runidx])
        tot += 1
        cnt += np.isfinite(s) and abs(s) >= abs(obs) - 1e-12
    return obs, cnt / tot, tot


def holm(ps):
    ps = np.asarray(ps, float)
    o = np.argsort(ps)
    m = len(ps)
    adj = np.empty(m)
    run = 0
    for i, k in enumerate(o):
        run = max(run, (m - i) * ps[k])
        adj[k] = min(1, run)
    return adj


def fmt(x, lo, hi, nd=2):
    return f'{x:.{nd}f} [{lo:.{nd}f}, {hi:.{nd}f}]'
