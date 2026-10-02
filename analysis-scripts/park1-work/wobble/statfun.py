"""bootstrap / sign-test helpers shared by imgan.py and onset.py"""

import numpy as np


def boot_cl(vals, cl, n=4000, seed=5):
    vals = np.asarray(vals, float)
    cl = np.asarray(cl)
    m = np.isfinite(vals)
    vals, cl = vals[m], cl[m]
    u = np.unique(cl)
    by = {c: vals[cl == c] for c in u}
    rng = np.random.default_rng(seed)
    bs = [np.mean(np.concatenate([by[c] for c in rng.choice(u, len(u))])) for _ in range(n)]
    return vals.mean(), np.quantile(bs, 0.025), np.quantile(bs, 0.975), len(vals), len(u)


def sign_p(x):
    from math import comb

    x = np.asarray(x)
    x = x[np.isfinite(x) & (x != 0)]
    n = len(x)
    k = int((x > 0).sum())
    if n == 0:
        return np.nan
    p = sum(comb(n, i) for i in range(n + 1) if abs(i - n / 2) >= abs(k - n / 2)) / 2**n
    return min(1, p)
