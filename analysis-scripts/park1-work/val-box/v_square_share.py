"""Validator: square-box share per set with the exact-square rule vs af_field's 2 % rule (burst means)."""

import numpy as np, pandas as pd
import v_load as V

b, rf, m = V.load()
x = pd.read_pickle('keyed/v_frames.pkl')
fs = V.fate_sample(b)
x['sq2'] = x.box_kind == 'head'
s = x[x.hb]
r = np.abs(s.bw - s.bh) / np.maximum(s.bw, s.bh)
print(
    'single boxes %d: exact squares %d (median %d px), near-square <= 2 %% but not exact %d (median %d px, min %d)'
    % (
        len(s),
        s.square.sum(),
        s[s.square].bsz.median(),
        ((r <= 0.02) & ~s.square).sum(),
        s[(r <= 0.02) & ~s.square].bsz.median(),
        s[(r <= 0.02) & ~s.square].bsz.min(),
    )
)
print(pd.cut(r, [-1e-9, 0, 0.005, 0.01, 0.02, 0.03, 0.05, 0.1, 1]).value_counts().sort_index().to_string())
for nm, sel in [
    ('no takeoff', x.phase == 'NT'),
    ('pre-t0 (fate)', (x.phase == 'pre') & x.B.isin(fs.B)),
    ('t0..t0+14 (fate)', (x.phase == 'post') & x.B.isin(fs.B)),
    ('after t0+14', (x.phase == 'late') & x.B.isin(fs.B)),
]:
    d = x[sel & x.hb]
    g = d.groupby('B').agg(e=('square', 'mean'), a=('sq2', 'mean'))
    print(
        '%-18s bursts %3d  square share (burst mean) exact %.2f | 2 %% rule %.2f' % (nm, len(g), g.e.mean(), g.a.mean())
    )
