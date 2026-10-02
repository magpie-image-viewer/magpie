"""Validator's own loader (independent of analysis-scripts/wobble)."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import numpy as np, pandas as pd

R = f'{PATHS.REPO}/'
SSD = f'{PATHS.DATA}/'
BATCHES = ['batch7', 'batch10', 'batch11', 'batch12', 'batch13', 'batch14', 'batch15']
CSV = {b: 'bird_edgefix_frames.csv' for b in ['batch7', 'batch10', 'batch11', 'batch12', 'batch13']}
CSV.update(batch14='bird_frames.csv', batch15='bird_frames.csv')
SIM2 = ['batch10', 'batch11', 'batch12', 'batch13', 'batch14']


def load(b):
    d = pd.read_csv(R + 'cr3/' + b + '/' + CSV[b], low_memory=False)
    d = d[(d.status == 'ok') & d.takeoff.notna()].copy()
    d['batch'] = b
    # camera time: 'YYYY:MM:DD HH:MM:SS.ss+TZ' -> seconds
    t = d.time.astype(str).str.extract(r'(\d{4}):(\d\d):(\d\d) (\d\d):(\d\d):(\d\d)\.?(\d*)')
    base = pd.to_datetime(t[0] + '-' + t[1] + '-' + t[2] + ' ' + t[3] + ':' + t[4] + ':' + t[5], errors='coerce')
    frac = t[6].fillna('').apply(lambda s: float('0.' + s) if s else 0.0)
    d['cam_s'] = (base - pd.Timestamp('2026-01-01')).dt.total_seconds() + frac
    d['tk'] = d.batch + ':' + d.takeoff.astype(int).astype(str)
    d = d.sort_values(['tk', 'cam_s', 'file']).reset_index(drop=True)
    d['k'] = d.groupby('tk').cumcount()
    d['perch'] = d.t_ms < 0
    d['fly'] = (d.t_ms >= 0) & (d.bird_in == 1)
    d['on'] = (d.af_overlap.fillna(0) >= 0.25) & (d.af_frozen.fillna(0) != 1) & (d.af_mode == 'single')
    d['zf'] = np.where(d.focus_state == 'ok', d.z_focus_mm, np.nan)
    d['fdm'] = (d.fd_lo + d.fd_hi) / 2 * 1000.0
    return d


def load_all(bs=BATCHES):
    return pd.concat([load(b) for b in bs], ignore_index=True)


def flight_keep(h):
    """validator drop rule: in camera order keep flight stills whose t_ms advances."""
    keep = []
    last = -1e9
    for i, t in zip(h.index, h.t_ms.values):
        if t > last:
            keep.append(i)
            last = t
    return h.loc[keep]


def fisher(a, b, c, d):
    """two-sided Fisher exact p for [[a, b], [c, d]]"""
    from math import comb

    n1, n2, m = a + b, c + d, a + c
    pr = lambda x: comb(n1, x) * comb(n2, m - x) / comb(n1 + n2, m)
    p0 = pr(a)
    return min(1.0, sum(pr(x) for x in range(max(0, m - n2), min(n1, m) + 1) if pr(x) <= p0 * (1 + 1e-9)))


def spearman(x, y):
    x = pd.Series(x).rank().values
    y = pd.Series(y).rank().values
    return np.corrcoef(x, y)[0, 1]


def boot_tk(df, stat, n=2000, seed=11, strata=None):
    """bootstrap over takeoffs (tk column); stat(df)->float"""
    rng = np.random.default_rng(seed)
    groups = {k: g for k, g in df.groupby('tk')}
    keys = np.array(list(groups))
    out = []
    for _ in range(n):
        pick = rng.choice(keys, len(keys))
        out.append(stat(pd.concat([groups[k] for k in pick])))
    return stat(df), np.nanquantile(out, 0.025), np.nanquantile(out, 0.975)


def interp_at(y, pos):
    """y sampled at integer positions; linear interpolation at fractional positions (NaN outside)"""
    out = np.full(len(pos), np.nan)
    lo = np.floor(pos).astype(int)
    fr = pos - lo
    m = (lo >= 0) & (lo + 1 < len(y)) | ((fr == 0) & (lo >= 0) & (lo < len(y)))
    for i in np.where(m)[0]:
        if fr[i] == 0:
            out[i] = y[lo[i]]
        else:
            out[i] = y[lo[i]] * (1 - fr[i]) + y[lo[i] + 1] * fr[i]
    return out
