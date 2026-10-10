# THROWAWAY spike code (motion into Fusion, 2026-10-11). Not runtime. numpy only.
"""Shared helpers: data load, AUC, burst bootstrap, levels."""

import os
import numpy as np

S = os.environ['MFUSE']
LEV = (0.78, 0.31, 0.14)
BANDS = [
    ('ISO <1600', lambda i: i < 1600),
    ('ISO 1600-5000', lambda i: (i >= 1600) & (i <= 5000)),
    ('ISO >=6400', lambda i: i >= 6400),
]


def load():
    d = dict(np.load(os.path.join(S, 'data.npz'), allow_pickle=True))
    d['y'] = ((d['grade'] == 3) & (d['motion'] == 0)).astype(float)  # sharp and not motion-tagged
    d['ok'] = np.isfinite(d['mg_p'])
    return d


def sub(d, m):
    return {k: v[m] for k, v in d.items()}


def auc(s, y):
    s = np.asarray(s, float)
    y = np.asarray(y)
    pos, neg = s[y == 1], s[y == 0]
    if len(pos) == 0 or len(neg) == 0:
        return np.nan
    r = np.argsort(np.argsort(np.concatenate([pos, neg]), kind='stable'), kind='stable')
    from_ranks = _midrank(np.concatenate([pos, neg]))
    return (from_ranks[: len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg))


def _midrank(x):
    o = np.argsort(x, kind='stable')
    xs = x[o]
    r = np.empty(len(x))
    i = 0
    while i < len(x):
        j = i
        while j + 1 < len(x) and xs[j + 1] == xs[i]:
            j += 1
        r[o[i : j + 1]] = (i + j) / 2 + 1
        i = j + 1
    return r


def level(p):
    return (p >= LEV[2]).astype(int) + (p >= LEV[1]) + (p >= LEV[0])  # 0 soft .. 3 sharp


def boot(groups, fn, nb=2000, seed=20261011):
    """burst bootstrap of fn(weights per row) -> (est, lo, hi)"""
    u, inv = np.unique(groups, return_inverse=True)
    rng = np.random.default_rng(seed)
    est = fn(np.ones(len(groups)))
    vals = []
    for _ in range(nb):
        w = np.bincount(rng.integers(0, len(u), len(u)), minlength=len(u))[inv].astype(float)
        vals.append(fn(w))
    vals = np.array(vals)
    vals = vals[np.isfinite(vals)]
    return est, np.percentile(vals, 2.5), np.percentile(vals, 97.5)


def wauc(s, y, w):
    """weighted AUC (weights = bootstrap counts)"""
    m = w > 0
    s, y, w = s[m], y[m], w[m]
    pos, neg = y == 1, y == 0
    if w[pos].sum() == 0 or w[neg].sum() == 0:
        return np.nan
    o = np.argsort(s, kind='stable')
    s, y, w = s[o], y[o], w[o]
    # weighted ties: group equal scores
    u, idx = np.unique(s, return_index=True)
    wp = np.add.reduceat(w * (y == 1), idx)
    wn = np.add.reduceat(w * (y == 0), idx)
    cn = np.cumsum(wn) - wn
    return float((wp * (cn + 0.5 * wn)).sum() / (wp.sum() * wn.sum()))


def fmt(t):
    return '%.3f [%.3f, %.3f]' % t
