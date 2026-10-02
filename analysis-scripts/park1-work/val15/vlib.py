"""Validator's own loader / helpers for batch 15 (independent of analysis-scripts/an15)."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import csv, collections, math, itertools
from datetime import datetime
import numpy as np

R = f'{PATHS.REPO}/cr3'
NUMS = [
    't_ms',
    'occl',
    'af_overlap',
    'af_overlap2',
    'af_on_bird',
    'af_box_rel',
    'af_lag_ms',
    'focus_lag_ms',
    'z_head_mm',
    'z_box_mm',
    'z_focus_mm',
    'focus_err_mm',
    'dof_mm',
    'focus_err_dof',
    'screen_turn',
    'bird_px',
    'rep',
    'scen',
    'takeoff',
    'bird_in',
    'bird',
    'af_frozen',
    'speed',
    'fd_lo',
    'fd_hi',
    'af_eye_dist',
]


def fnum(v):
    if v in (None, '', 'nan'):
        return None
    try:
        return float(v)
    except ValueError:
        return None


def ts(s):
    # '2026:09:24 03:49:41.52+02:00'
    return datetime.strptime(s[:22], '%Y:%m:%d %H:%M:%S.%f').timestamp()


def load(batch, fname='bird_frames.csv'):
    rows = []
    for r in csv.DictReader(open(f'{R}/{batch}/{fname}')):
        if r['status'] != 'ok':
            continue
        d = dict(r)
        for k in NUMS:
            d[k] = fnum(r.get(k))
        d['T'] = ts(r['time'])
        d['TS'] = int(r['AFTrackingSensitivity']) if r['AFTrackingSensitivity'] not in ('', 'n/a') else None
        d['AD'] = int(r['AFAccelDecelTracking']) if r['AFAccelDecelTracking'] not in ('', 'n/a') else None
        d['nbox'] = len([b for b in r['af_boxes'].split(';') if b]) if r['af_boxes'] else 0
        rows.append(d)
    rows.sort(key=lambda d: d['T'])
    return rows


def flights_by_time(rows, gap=3.0):
    """Own takeoff segmentation, ignoring the setting: consecutive stills in capture-time order with the same
    (rep, scen) and < gap s apart."""
    out, cur, prev = [], [], None
    for d in rows:
        key = (d['rep'], d['scen'])
        if cur and (key != prev or d['T'] - cur[-1]['T'] > gap):
            out.append(cur)
            cur = []
        cur.append(d)
        prev = key
    if cur:
        out.append(cur)
    return out


def on_bird(d, thr=0.25, need_single=True, excl_frozen=True):
    if need_single and d['af_mode'] != 'single':
        return False
    if (d['af_overlap'] or 0) < thr:
        return False
    if excl_frozen and d['af_frozen'] == 1:
        return False
    return True


def flight_stills(fl, order='t'):
    s = [d for d in fl if d['t_ms'] is not None and d['t_ms'] >= 0 and d['bird_in'] == 1]
    if order == 't':
        s.sort(key=lambda d: (d['t_ms'], d['T']))
    else:
        s.sort(key=lambda d: d['T'])
    return s


def crossings(seq, thr=0.0):
    """runs of stills with occl > thr: list of (i, j) with seq[i:j] occluded"""
    out, i = [], 0
    while i < len(seq):
        if (seq[i]['occl'] or 0) > thr:
            j = i
            while j < len(seq) and (seq[j]['occl'] or 0) > thr:
                j += 1
            out.append((i, j))
            i = j
        else:
            i += 1
    return out


# ---------- statistics ----------
def hyper_pmf(N, K, n):
    """distribution of X = successes among n draws, population N with K successes"""
    lo, hi = max(0, n - (N - K)), min(n, K)
    tot = math.comb(N, n)
    return {x: math.comb(K, x) * math.comb(N - K, n - x) / tot for x in range(lo, hi + 1)}


def exact_strat(tables):
    """tables: list of (a, n1, c, n2) with a/n1 successes in group 1, c/n2 in group 2.
    Exact conditional test (all margins fixed): S = sum a. two-sided p = sum P(s) <= P(obs) (+tol)."""
    dist = {0: 1.0}
    obs = 0
    for a, n1, c, n2 in tables:
        pm = hyper_pmf(n1 + n2, a + c, n1)
        nd = collections.defaultdict(float)
        for s, p in dist.items():
            for x, q in pm.items():
                nd[s + x] += p * q
        dist = nd
        obs += a
    pobs = dist[obs]
    two = sum(p for s, p in dist.items() if p <= pobs * (1 + 1e-7))
    ge = sum(p for s, p in dist.items() if s >= obs)
    le = sum(p for s, p in dist.items() if s <= obs)
    mid = min(ge, le) - 0.5 * pobs
    exp = sum(s * p for s, p in dist.items())
    return dict(p2=min(1, two), p_ge=ge, p_le=le, midp2=min(1, 2 * mid), S=obs, E=exp)


def mh_rd(tables):
    """Mantel-Haenszel risk difference with Sato variance; tables (a, n1, c, n2)"""
    num = den = 0.0
    P = Q = 0.0
    for a, n1, c, n2 in tables:
        N = n1 + n2
        if n1 == 0 or n2 == 0:
            continue
        w = n1 * n2 / N
        num += (a * n2 - c * n1) / N
        den += w
        b, d = n1 - a, n2 - c
        P += (n1**2 * c - n2**2 * a + n1 * n2 * (n2 - n1) / 2) / N**2  # Sato (1989)
        Q += (a * (n2 - c) + c * (n1 - a)) / (2 * N)
    rd = num / den
    var = (rd * P + Q) / den**2
    se = math.sqrt(max(var, 0))
    return rd, rd - 1.96 * se, rd + 1.96 * se


def newcombe(a, n1, c, n2, z=1.96):
    def wilson(x, n):
        p = x / n
        den = 1 + z * z / n
        cen = (p + z * z / (2 * n)) / den
        h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
        return cen - h, cen + h

    p1, p2 = a / n1, c / n2
    l1, u1 = wilson(a, n1)
    l2, u2 = wilson(c, n2)
    d = p1 - p2
    return d, d - math.sqrt((p1 - l1) ** 2 + (u2 - p2) ** 2), d + math.sqrt((u1 - p1) ** 2 + (p2 - l2) ** 2)


def fisher2(a, n1, c, n2):
    return exact_strat([(a, n1, c, n2)])['p2']


def holm(ps):
    idx = sorted(range(len(ps)), key=lambda i: ps[i])
    out, m, run = [0] * len(ps), len(ps), 0
    for k, i in enumerate(idx):
        run = max(run, min(1, (m - k) * ps[i]))
        out[i] = run
    return out


_rng = np.random.default_rng(5)


def strat_perm(vals, B=20000):
    """vals: list of (TS, scen, value); MH-weighted mean of per-type differences (-2 minus +2), permutation within type,
    stratified bootstrap CI"""
    vals = [v for v in vals if v[2] is not None and not np.isnan(v[2])]

    def stat(lab):
        ds, ws = [], []
        for sc in (1, 2):
            a = [v[2] for v, l in zip(vals, lab) if v[1] == sc and l == -2]
            b = [v[2] for v, l in zip(vals, lab) if v[1] == sc and l == 2]
            if a and b:
                ds.append(np.mean(a) - np.mean(b))
                ws.append(len(a) * len(b) / (len(a) + len(b)))
        return np.average(ds, weights=ws)

    lab = [v[0] for v in vals]
    obs = stat(lab)
    idx = {sc: [k for k, v in enumerate(vals) if v[1] == sc] for sc in (1, 2)}
    null = []
    for _ in range(B):
        L = list(lab)
        for sc in (1, 2):
            p = _rng.permutation([L[k] for k in idx[sc]])
            for k, x in zip(idx[sc], p):
                L[k] = x
        null.append(stat(L))
    boots = []
    for _ in range(3000):
        smp = []
        for sc in (1, 2):
            for t in (-2, 2):
                g = [v for v in vals if v[1] == sc and v[0] == t]
                smp += [g[k] for k in _rng.integers(0, len(g), len(g))]
        boots.append(stat_of(smp))
    return obs, np.mean(np.abs(null) >= abs(obs) - 1e-12), np.percentile(boots, [2.5, 97.5])


def stat_of(vals):
    ds, ws = [], []
    for sc in (1, 2):
        a = [v[2] for v in vals if v[1] == sc and v[0] == -2]
        b = [v[2] for v in vals if v[1] == sc and v[0] == 2]
        if a and b:
            ds.append(np.mean(a) - np.mean(b))
            ws.append(len(a) * len(b) / (len(a) + len(b)))
    return np.average(ds, weights=ws)
