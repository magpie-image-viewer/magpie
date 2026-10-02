"""Shared loaders for the wobble / outlier analysis (numpy + pandas only)."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import json, os, numpy as np, pandas as pd

R = f'{PATHS.REPO}/'
SSD = f'{PATHS.DATA}/'
W = os.path.dirname(os.path.abspath(__file__))
BATCHES = ['batch7', 'batch10', 'batch11', 'batch12', 'batch13', 'batch14', 'batch15']
FN = {b: 'bird_edgefix' for b in ['batch7', 'batch10', 'batch11', 'batch12', 'batch13']}
FN.update(batch14='bird', batch15='bird')


def load(b, only_ok=True):
    df = pd.read_csv(f'{R}cr3/{b}/{FN[b]}_frames.csv', low_memory=False)
    df['batch'] = b
    if only_ok:
        df = df[df.status == 'ok'].copy()
    df['ts'] = pd.to_datetime(df.time.str.slice(0, 22), format='%Y:%m:%d %H:%M:%S.%f', errors='coerce')
    df = df.sort_values(['ts', 'file']).reset_index(drop=True)
    df['fd_mid'] = (df.fd_lo + df.fd_hi) / 2 * 1000
    df['tk'] = df.batch + ':' + df.takeoff.astype('Int64').astype(str)
    df['ad'] = df.AFAccelDecelTracking
    df['tsens'] = df.AFTrackingSensitivity
    df['zf_ok'] = np.where(df.focus_state == 'ok', df.z_focus_mm, np.nan)
    return df


def load_all(batches=BATCHES):
    return pd.concat([load(b) for b in batches], ignore_index=True)


def rulers(b):
    """file -> (u array, sharpness array) from the af_bird cache (64-bin strip profile)."""
    d = json.load(open(f'{R}cr3/{b}/{FN[b]}_cache.json'))
    out = {}
    for k, v in d.items():
        if v.get('_ruler'):
            a = np.array(v['_ruler'], float)
            out[v['file']] = (a[:, 0], a[:, 1])
    return out


def cache_rows(b, keys=('_H', '_aspect', '_boxes')):
    d = json.load(open(f'{R}cr3/{b}/{FN[b]}_cache.json'))
    return {v['file']: {k: v.get(k) for k in keys} for v in d.values()}


def boot_ci(x, f=np.mean, n=4000, seed=1, alpha=0.05):
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    if len(x) == 0:
        return np.nan, np.nan, np.nan
    rng = np.random.default_rng(seed)
    bs = np.array([f(x[rng.integers(0, len(x), len(x))]) for _ in range(n)])
    return f(x), np.quantile(bs, alpha / 2), np.quantile(bs, 1 - alpha / 2)


def wilson(k, n, z=1.96):
    if n == 0:
        return np.nan, np.nan
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def fisher_p(a, b, c, d):
    """two-sided Fisher exact test for [[a, b], [c, d]] (no scipy)."""
    from math import comb

    n1, n2, m1 = a + b, c + d, a + c
    N = n1 + n2

    def pr(x):
        return comb(n1, x) * comb(n2, m1 - x) / comb(N, m1)

    p0 = pr(a)
    lo, hi = max(0, m1 - n2), min(n1, m1)
    return min(1.0, sum(pr(x) for x in range(lo, hi + 1) if pr(x) <= p0 * (1 + 1e-9)))
