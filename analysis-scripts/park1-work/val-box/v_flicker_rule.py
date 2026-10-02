"""Validator: in-flight flicker on the analyst's pair set (rel 1..14, box on bird in both frames, consecutive rel), exact vs 2 % rule."""

import numpy as np, pandas as pd
import v_load as V

b, rf, m = V.load()
x = pd.read_pickle('keyed/v_frames.pkl')
fs = V.fate_sample(b)
x2 = (
    x.merge(fs[['B', 't0']].rename(columns={'t0': 't0f'}), on='B')
    .merge(rf[['id', 'j', 'bob']], on=['id', 'j'], how='left')
    .sort_values(['B', 'j'])
)
x2['rel'] = x2.j - x2.t0f
x2['sq2'] = x2.box_kind == 'head'
p = x2.groupby('B').shift(1)
ok = x2.hb & (p.hb == True) & (x2.dt <= 0.045) & (p.rel == x2.rel - 1)
for nm, sel in [
    ('flight, box on bird both frames (rel 1-14)', ok & (x2.bob == 1) & (p.bob == 1) & (x2.rel >= 1) & (x2.rel <= 14)),
    ('pre-t0 (t0-8..t0-1)', ok & (x2.rel <= -1) & (x2.rel >= -8)),
]:
    q, pq = x2[sel], p[sel]
    for c in ['square', 'sq2']:
        fl = (q[c] != pq[c].astype(bool)).sum()
        print(
            '%-44s %-6s rule: pairs %d, flips %d, %.2f /s, takeoffs %d'
            % (nm, 'exact' if c == 'square' else '2 %', len(q), fl, fl / (len(q) / 30), q.B.nunique())
        )
