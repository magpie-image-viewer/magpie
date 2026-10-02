"""Small stats helpers (numpy only; scipy is not installed).

Cluster bootstrap: two-stage (resample runs, then bursts inside each drawn run), percentile 95 % CI.
  Implemented on row-index arrays: each replicate is one df.iloc[idx] (fast).
Run-level permutation: exact over all splits of run labels when feasible, else Monte Carlo.
Stratified burst permutation: shuffle labels inside strata.
"""

import itertools
from math import comb
import numpy as np, pandas as pd

RNG = np.random.default_rng(20260924)


def _cl_index(df, cl):
    codes = pd.factorize(df[cl])[0]
    return [np.flatnonzero(codes == k) for k in range(codes.max() + 1)]


def _draw(cls, rng, two_stage=True):
    pick = rng.integers(0, len(cls), len(cls))
    parts = []
    for k in pick:
        g = cls[k]
        parts.append(g[rng.integers(0, len(g), len(g))] if (two_stage and len(g) > 1) else g)
    return np.concatenate(parts)


def boot(df, stat, cl='run', n=2000, two_stage=True, rng=RNG):
    """stat(df) -> float. Returns (est, lo, hi, se)."""
    df = df.reset_index(drop=True)
    est = stat(df)
    cls = _cl_index(df, cl)
    vals = []
    for _ in range(n):
        with np.errstate(all='ignore'):
            vals.append(stat(df.iloc[_draw(cls, rng, two_stage)]))
    v = np.array(vals, float)
    v = v[np.isfinite(v)]
    if not len(v):
        return est, np.nan, np.nan, np.nan
    return est, np.percentile(v, 2.5), np.percentile(v, 97.5), v.std()


def mean_of(col):
    return lambda d: d[col].mean()


def pooled(num, den):
    return lambda d: d[num].sum() / d[den].sum() if d[den].sum() > 0 else np.nan


def diff_boot(a, b, stat, cl='run', n=2000, rng=RNG):
    """difference stat(b) - stat(a), independent two-stage cluster bootstraps of both groups."""
    a = a.reset_index(drop=True)
    b = b.reset_index(drop=True)
    ea, eb = stat(a), stat(b)
    ca, cb = _cl_index(a, cl), _cl_index(b, cl)
    vals = []
    for _ in range(n):
        with np.errstate(all='ignore'):
            vals.append(stat(b.iloc[_draw(cb, rng)]) - stat(a.iloc[_draw(ca, rng)]))
    v = np.array(vals, float)
    v = v[np.isfinite(v)]
    return eb - ea, np.percentile(v, 2.5), np.percentile(v, 97.5), v.std()


def run_perm(df, label, val_stat, a, b, cl='run', max_exact=20000, n_mc=20000, rng=RNG):
    """Run-level permutation of a label that is constant within runs. Statistic = val_stat(b) - val_stat(a).
    Returns (obs, p two-sided, n_perm)."""
    d = df[df[label].isin([a, b])].reset_index(drop=True)
    runs = d.groupby(cl)[label].first()
    ids = list(runs.index.values)
    nb = int((runs == b).sum())
    obs = val_stat(d[d[label] == b]) - val_stat(d[d[label] == a])
    rows = {r: np.flatnonzero(d[cl].values == r) for r in ids}
    if comb(len(ids), nb) <= max_exact:
        it = itertools.combinations(range(len(ids)), nb)
    else:
        it = (tuple(rng.choice(len(ids), nb, replace=False)) for _ in range(n_mc))
    stats = []
    for c in it:
        sb = set(c)
        ib = np.concatenate([rows[ids[k]] for k in sb])
        ia = np.concatenate([rows[ids[k]] for k in range(len(ids)) if k not in sb])
        with np.errstate(all='ignore'):
            stats.append(val_stat(d.iloc[ib]) - val_stat(d.iloc[ia]))
    s = np.array(stats, float)
    s = s[np.isfinite(s)]
    p = np.sum(np.abs(s) >= abs(obs) - 1e-12) / len(s)
    return obs, p, len(s)


def strat_perm(df, label, val_stat, a, b, strata, n=4000, rng=RNG):
    """Burst-level permutation of label inside strata (list of column names). Returns (obs, p)."""
    d = df[df[label].isin([a, b])].reset_index(drop=True)
    obs = val_stat(d[d[label] == b]) - val_stat(d[d[label] == a])
    groups = [
        np.flatnonzero(pd.factorize(d[strata].astype(str).agg('|'.join, axis=1))[0] == k)
        for k in range(d[strata].astype(str).agg('|'.join, axis=1).nunique())
    ]
    lab = d[label].values
    stats = []
    for _ in range(n):
        L = lab.copy()
        for g in groups:
            L[g] = rng.permutation(L[g])
        with np.errstate(all='ignore'):
            stats.append(val_stat(d[L == b]) - val_stat(d[L == a]))
    s = np.array(stats, float)
    s = s[np.isfinite(s)]
    return obs, (np.sum(np.abs(s) >= abs(obs) - 1e-12) + 1) / (len(s) + 1)


def fmt(t, k=2, pct=False):
    e, lo, hi = t[:3]
    if pct:
        return '%.0f%% [%.0f, %.0f]' % (100 * e, 100 * lo, 100 * hi)
    return ('%.' + str(k) + 'f [%.' + str(k) + 'f, %.' + str(k) + 'f]') % (e, lo, hi)
