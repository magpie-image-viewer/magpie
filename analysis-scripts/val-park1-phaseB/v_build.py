"""Build the per-takeoff tables for the TS primary from the raw rating files + keys (validator's own code).

build(...) returns a per-burst DataFrame (one row per eligible takeoff) with outcome columns; keyed by B.
Declared rules (§4.1 + §4 + FIELD-TEST-1 §1-2):
  sample     = TS-2/AD+2 vs TS+2/AD+2, main-rater takeoff == yes, af_on_bird_pre == yes (excludes t0 = 0 / na)
  first-2    = drop the session's first 2 takeoffs in time order (declared: 'the first 2 takeoffs of the session')
  outcome    = sharp / (sharp + soft) over stage-2 'frame' images with t0 <= frame <= t0+14 (main-rater t0)
  >= 5 judged; calibration bursts -> mean of the four raters' shares
"""

import numpy as np, pandas as pd
from vcommon import *

BLOCK = {}
for r_ in range(1, 20):
    BLOCK[r_] = 1 if r_ <= 4 else 2 if r_ <= 10 else 3 if r_ <= 14 else 4


def frame_level():
    f, bur, cand = inventory()
    f = f[f.Bm.isin(cand.Bm)]
    f['dof'] = 2 * f.fnum * COC * (f.fd_mm) ** 2 / f.fl**2
    return f


def build(
    takeoffs=('yes',),
    first2='session',
    first2_pool=('yes',),
    min_j=5,
    cal='mean_n',
    drop_second=False,
    frame_mask=None,
    sets=(A, B),
    return_all=False,
):
    b, fr = stage1()
    r, asg, man, k2 = stage2()
    b = b.sort_values('B').reset_index(drop=True)
    b['block'] = b.run.map(BLOCK)
    # first two takeoffs of the session (time order = B order)
    to_session = b[b.takeoff.isin(first2_pool)].B.tolist()
    s = b[b.set.isin(sets) & b.takeoff.isin(takeoffs) & b.t0i.notna() & (b.af_on_bird_pre == 'yes')].copy()
    s['first2'] = s.B.isin(to_session[:2])
    if first2 == 'session':
        s = s[~s.first2]
    elif first2 == 'eligible':
        s = s.iloc[2:]
    s['t0i'] = s.t0i.astype(int)
    s['win_n'] = np.minimum(15, s.n - s.t0i)
    # locatable = a stage-2 ordinary crop exists in the window
    mf = man[man.kind == 'frame'].merge(s[['id', 't0i']], on='id')
    mf = mf[(mf.frame >= mf.t0i) & (mf.frame <= mf.t0i + 14)]
    s['n_loc'] = s.id.map(mf.groupby('id').size()).fillna(0).astype(int)
    # stage-2 ratings in the window
    x = r[r.kind == 'frame'].merge(s[['id', 't0i']], on='id')
    x = x[(x.frame >= x.t0i) & (x.frame <= x.t0i + 14)]
    x = x.merge(asg[['rater', 'order', 'id', 'calibration']], on=['rater', 'order', 'id'])
    if drop_second:
        sec = {('S1', 29), ('S2', 24), ('S2', 25), ('S2', 26), ('S2', 27), ('S2', 28)}
        x = x[[(a, o) not in sec for a, o in zip(x.rater, x.order)]]
    if frame_mask is not None:
        x = x[frame_mask(x)]
    x['sh'] = (x.rating == 'sharp').astype(int)
    x['ju'] = x.rating.isin(['sharp', 'soft']).astype(int)
    pr = x.groupby(['id', 'rater']).agg(ns=('sh', 'sum'), nj=('ju', 'sum'), cal=('calibration', 'max')).reset_index()
    pr['sh'] = pr.ns / pr.nj.where(pr.nj > 0)
    rows = []
    for i, g in pr.groupby('id'):
        if g.cal.iloc[0] == 1:
            if cal == 'mean_n':
                nj = g.nj.mean()
                share = g.sh.mean()  # mean over raters with >=1 judged
            elif cal == 'each':
                q = g[g.nj >= min_j]
                nj = q.nj.mean() if len(q) else 0
                share = q.sh.mean() if len(q) else np.nan
            elif cal == 'max':
                nj = g.nj.max()
                share = g.sh.mean()
            elif cal == 'pooled':
                nj = g.nj.mean()
                share = g.ns.sum() / g.nj.sum() if g.nj.sum() else np.nan
            rows.append(dict(id=i, share=share, nj=nj, nraters=len(g), s2rater='cal', ns=g.ns.mean()))
        else:
            g = g.iloc[0]
            rows.append(dict(id=i, share=g.sh, nj=g.nj, nraters=1, s2rater=g.rater, ns=g.ns))
    o = pd.DataFrame(rows)
    s = s.merge(o, on='id', how='left')
    s['nj'] = s.nj.fillna(0)
    s['arm'] = s.set == B
    s['in_primary'] = (s.nj >= min_j) & s.share.notna()
    if return_all:
        return s, x, pr
    return s[s.in_primary].copy()


def box_table(takeoffs=('yes',), first2='session', min_calls=5, sets=(A, B)):
    """secondary endpoint: stage-1 main rater's box_on_bird over t0..t0+14 (yes=1, no/none=0, unclear dropped)."""
    b, fr = stage1()
    s, _, _ = build(takeoffs=takeoffs, first2=first2, return_all=True, sets=sets)
    y = fr.merge(s[['id', 't0i']], on='id')
    y = y[(y.frame >= y.t0i) & (y.frame <= y.t0i + 14)]
    y = y[y.box_on_bird.isin(['yes', 'no', 'none'])]
    y['on'] = (y.box_on_bird == 'yes').astype(int)
    g = y.groupby('id').agg(calls=('on', 'size'), on=('on', 'sum'))
    s['calls'] = s.id.map(g.calls).fillna(0).astype(int)
    s['box_share'] = s.id.map(g.on) / s.calls.where(s.calls > 0)
    s['unclear_calls'] = s.id.map(
        fr.merge(s[['id', 't0i']], on='id')
        .query('frame>=t0i and frame<=t0i+14 and box_on_bird=="unclear"')
        .groupby('id')
        .size()
    ).fillna(0)
    return s[s.calls >= min_calls].copy(), s
