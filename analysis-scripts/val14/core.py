"""Independent batch-14 loader (validator 14). pandas, own session/block reconstruction."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import pandas as pd, numpy as np

CSV = f'{PATHS.REPO}/cr3/{{}}/bird_frames.csv'
NUM = [
    't_ms',
    'rep',
    'af_overlap',
    'z_head_mm',
    'z_box_mm',
    'z_focus_mm',
    'focus_err_mm',
    'dof_mm',
    'focus_u',
    'fd_lo',
    'fd_hi',
    'AFAccelDecelTracking',
    'eye_x',
    'eye_y',
    'bird_in',
    'af_frozen',
    'screen_turn',
    'hover',
]


def raw(b='batch14'):
    d = pd.read_csv(CSV.format(b), dtype=str)
    d['ts'] = pd.to_datetime(d.time.str[:22], format='%Y:%m:%d %H:%M:%S.%f', errors='coerce')
    for c in NUM:
        d[c] = pd.to_numeric(d[c], errors='coerce')
    return d


def takeoffs(b='batch14', merge=None):
    d = raw(b)
    d = d[(d.status == 'ok') & (d.code_fmt == '5')].copy()
    if merge:
        d['takeoff'] = d.takeoff.replace(merge)
    d = d.sort_values(['ts', 'file'])
    return d


def flight(g):
    """flight stills, camera order, drop non-advancing t_ms (V13 'drop')."""
    g = g[(g.t_ms >= 0) & (g.bird_in == 1)]
    keep = []
    last = -1
    for t in g.t_ms.values:
        keep.append(t > last)
        last = max(last, t) if t > last else last
    return g[np.array(keep, bool)] if len(g) else g


def vel2(t, z):
    n = len(z)
    v = np.full(n, np.nan)
    for i in range(n):
        a = max(0, i - 2)
        b = min(n - 1, i + 2)
        if t[b] > t[a]:
            v[i] = (z[b] - z[a]) / (t[b] - t[a])
    return v


def runs(mask, skip=None):
    """longest run of True; stills where skip is True neither count nor break."""
    best = []
    cur = []
    for i, m in enumerate(mask):
        if skip is not None and skip[i] and not m:
            continue
        if m:
            cur.append(i)
        else:
            if len(cur) > len(best):
                best = cur
            cur = []
    if len(cur) > len(best):
        best = cur
    return best
