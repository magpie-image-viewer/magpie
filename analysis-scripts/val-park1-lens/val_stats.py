"""Validator's stats helpers (numpy only). Own implementation, seed 777."""

import itertools
from math import comb
import numpy as np, pandas as pd

rng = np.random.default_rng(777)


def boot_runs(d, fn, nb=4000, cluster='run', two_level=False):
    """percentile CI of fn(d), resampling clusters; two_level: also resample rows within each drawn cluster."""
    d = d.reset_index(drop=True)
    groups = [np.asarray(v) for v in d.groupby(cluster).indices.values()]
    out = np.empty(nb)
    for b in range(nb):
        pick = rng.integers(0, len(groups), len(groups))
        if two_level:
            ix = np.concatenate([groups[i][rng.integers(0, len(groups[i]), len(groups[i]))] for i in pick])
        else:
            ix = np.concatenate([groups[i] for i in pick])
        out[b] = fn(d.iloc[ix])
    return np.nanquantile(out, 0.025), np.nanquantile(out, 0.975), np.nanstd(out)


def perm_within(d, lab, stat, strata, n=5000):
    """two-sided permutation p, label shuffled within strata; stat(d, labels) -> float"""
    lab0 = d[lab].values
    obs = stat(d, lab0)
    st = (
        d[strata].astype(str).agg('|'.join, axis=1).values if isinstance(strata, list) else d[strata].astype(str).values
    )
    idx = [np.where(st == k)[0] for k in np.unique(st)]
    cnt = 0
    for _ in range(n):
        L = lab0.copy()
        for ii in idx:
            L[ii] = L[rng.permutation(ii)]
        s = stat(d, L)
        cnt += bool(np.isfinite(s) and abs(s) >= abs(obs) - 1e-12)
    return obs, (cnt + 1) / (n + 1)


def perm_runs_exact(d, lab, stat):
    """label constant within run; enumerate all assignments of the label to runs (exact, two-sided)."""
    rl = d.groupby('run')[lab].first()
    runs = list(rl.index)
    vals = sorted(rl.unique())
    k = int((rl == vals[0]).sum())
    obs = stat(d, d[lab].values)
    ridx = d.run.map({r: i for i, r in enumerate(runs)}).values
    cnt = tot = 0
    for c in itertools.combinations(range(len(runs)), k):
        L = np.full(len(runs), vals[1], dtype=object)
        L[list(c)] = vals[0]
        s = stat(d, L[ridx])
        tot += 1
        cnt += bool(np.isfinite(s) and abs(s) >= abs(obs) - 1e-12)
    return obs, cnt / tot, tot


def holm(p):
    p = np.asarray(p, float)
    o = np.argsort(p)
    m = len(p)
    adj = np.empty(m)
    run = 0
    for i, k in enumerate(o):
        run = max(run, (m - i) * p[k])
        adj[k] = min(1, run)
    return adj


def spearman(x, y):
    x = pd.Series(x).rank().values
    y = pd.Series(y).rank().values
    return np.corrcoef(x, y)[0, 1]
