"""Validator's own loader for the park box analysis (independent of box/bx_*.py).

Inputs (read only): field/park1/frames.csv, park/blind_key*.csv, park_blind/ratings_{bursts,frames}_R{1..4}.csv,
analysis-scripts/park1/phaseA/bursts_ge10.csv, phaseA2/species.csv.
Main rater by blind order: R1 1-62, R2 63-124, R3 125-185, R4 186-238 (FIELD-PARK1-ANALYSIS 4.1).
Outputs (in memory): bursts (238 rows), rframes (rated frames joined to metadata), meta (all frames with burst B, j).
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import numpy as np, pandas as pd

REPO = f'{PATHS.REPO}/'
PW = f'{PATHS.RAWS}/park1-work/'
RANGES = {1: (1, 62), 2: (63, 124), 3: (125, 185), 4: (186, 238)}


def parse_box(s):
    if not isinstance(s, str) or ';' in s:
        return None
    v = [float(x) for x in s.split(',')]
    if len(v) != 4 or (v[2] - v[0]) <= 0 or (v[3] - v[1]) <= 0:
        return None
    return v


def load():
    f = pd.read_csv(REPO + 'field/park1/frames.csv', low_memory=False)
    f = f.rename(columns={'File': 'file'})
    kf = pd.read_csv(PW + 'park/blind_key_frames.csv')
    k = pd.read_csv(PW + 'park/blind_key.csv')
    m = kf.merge(f, on=['dir', 'file'], how='left', validate='one_to_one')
    assert m.af_mode.notna().all()
    m = m.rename(columns={'frame': 'j'})
    # own box geometry
    bx = m.af_boxes.where(m.af_mode == 'single').map(parse_box)
    m['has_box'] = bx.notna()
    m['x0'] = bx.map(lambda b: b[0] if b else np.nan)
    m['y0'] = bx.map(lambda b: b[1] if b else np.nan)
    m['x1'] = bx.map(lambda b: b[2] if b else np.nan)
    m['y1'] = bx.map(lambda b: b[3] if b else np.nan)
    m['bw'] = m.x1 - m.x0
    m['bh'] = m.y1 - m.y0
    m['cx'] = (m.x0 + m.x1) / 2
    m['cy'] = (m.y0 + m.y1) / 2
    m['bsz'] = np.maximum(m.bw, m.bh)
    m['square'] = m.has_box & (np.abs(m.bw - m.bh) <= 1)
    m['TS'] = m.AFTrackingSensitivity
    m['AD'] = m.AFAccelDecelTracking
    m['ext14'] = m.RFLensType.str.contains('1.4x')
    m['spot'] = m.AFAreaMode.str.startswith('Spot')
    m = m.sort_values(['B', 'j']).reset_index(drop=True)
    # bursts + main-rater ratings
    rb, rf = [], []
    for r, (a, b) in RANGES.items():
        x = pd.read_csv(PW + 'park_blind/ratings_bursts_R%d.csv' % r)
        x = x[(x.order >= a) & (x.order <= b)]
        x['rater'] = r
        rb.append(x)
        y = pd.read_csv(PW + 'park_blind/ratings_frames_R%d.csv' % r)
        y = y[y.id.isin(x.id)]
        y['rater'] = r
        rf.append(y)
    rb = pd.concat(rb)
    rf = pd.concat(rf)
    assert rb.order.nunique() == 238 and len(rb) == 238
    bursts = k[['order', 'id', 'B', 'ts0', 'n', 'set', 'ext', 'area', 'run', 'fd_m', 'dof_mm', 'primary']].merge(
        rb.drop(columns=['order']), on='id', validate='one_to_one'
    )
    sp = pd.read_csv(REPO + 'analysis-scripts/park1/phaseA2/species.csv')[['B', 'species', 'tone']]
    bursts = bursts.merge(sp, on='B', how='left')
    # per-burst settings straight from EXIF (not from labels): must be constant inside a burst
    g = m.groupby('B')
    for c in ['TS', 'AD', 'ext14', 'spot', 'WholeAreaTracking']:
        assert (g[c].nunique() == 1).all(), c
        bursts = bursts.merge(g[c].first().rename(c).reset_index(), on='B')
    bursts = bursts.sort_values('ts0').reset_index(drop=True)
    rf = rf.rename(columns={'frame': 'j'}).merge(m, on=['id', 'j'], how='left', validate='one_to_one')
    assert rf.af_mode.notna().all()
    code = {'yes': 1.0, 'no': 0.0, 'none': 0.0}
    rf['bob'] = rf.box_on_bird.map(code)  # unclear -> NaN
    return bursts, rf, m


def fate_sample(bursts):
    t = bursts[(bursts.takeoff == 'yes') & (bursts.t0 >= 1) & (bursts.af_on_bird_pre == 'yes')].copy()
    t['t0'] = t.t0.astype(int)
    return t


def window(t, rf, lo=0, hi=14):
    w = rf.merge(t[['id', 't0']], on='id')
    w['rel'] = w.j - w.t0
    return w[(w.rel >= lo) & (w.rel <= hi)].copy()


def km(ev, ts, kmax=14):
    """ev: 1 if lost, time = first-loss rel; else censored at ts (last called rel). returns S(k), k=0..kmax"""
    ev = np.asarray(ev)
    ts = np.asarray(ts)
    S = []
    s = 1.0
    for k in range(kmax + 1):
        n = np.sum(ts >= k)
        d = np.sum((ts == k) & (ev == 1))
        if n > 0:
            s *= 1 - d / n
        S.append(s)
    return np.array(S)


def first_loss(w):
    """per takeoff: first rel with bob == 0; last rel with a call"""
    out = []
    for i, g in w.sort_values('rel').groupby('id'):
        c = g[g.bob.notna()]
        lost = c[c.bob == 0]
        out.append(
            dict(
                id=i,
                lost=int(len(lost) > 0),
                tfl=int(lost.rel.iloc[0]) if len(lost) else (int(c.rel.max()) if len(c) else -1),
                ncall=len(c),
                share=c.bob.mean() if len(c) else np.nan,
                last_rel=int(c.rel.max()) if len(c) else -1,
            )
        )
    return pd.DataFrame(out)
