"""Box jumps after takeoff, classified with the blind rater's box_on_bird before and after the jump (FIELD-PARK1-BOX.md).

usage: python3 bx2_jumps.py > jumps2.txt     (reads box/fate_frames.pkl = bx_fate.py frames of the 85-takeoff fate sample)
Jump = both frames single subject box, 30 fps neighbours, centre moved > 0.5 x (size_prev + size_cur) (bx_metrics.py).
Frames t0-2 .. t0+14 (the rated window); from/to = rater's box_on_bird (yes / no; none cannot occur with a single box).
Also: jump vs non-jump frame pairs as a cause of first loss (was the first-loss frame reached by a jump?).
Perched jumps are covered by the census eye check S2 (bx_extra.py).
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import numpy as np, pandas as pd

BOX = f'{PATHS.RAWS}/park1-work/box/'
t = pd.read_pickle(BOX + 'fate_frames.pkl').sort_values(['B', 'j'])
p = t.groupby('B').shift(1)
t['bob_prev'] = p.bob
t['rel_prev'] = p.rel
w = t[(t.rel >= -1) & (t.rel <= 14) & (t.rel_prev == t.rel - 1) & t.pair_ss]
J = w[w.jump_b]
print(
    'single-box 30-fps pairs in t0-1..t0+14: %d, of which jumps %d (%.1f%%) in %d takeoffs'
    % (len(w), len(J), 100 * len(J) / len(w), J.B.nunique())
)
lab = lambda v: v.map({1.0: 'on', 0.0: 'off'}).fillna('unrated')
ct = pd.crosstab(lab(J.bob_prev), lab(J.bob), margins=True)
print('\n== jumps: rater box_on_bird before (rows) -> after (cols)')
print(ct.to_string())
nj = w[~w.jump_b]
print('\n== non-jump pairs, same table (for comparison)')
print(pd.crosstab(lab(nj.bob_prev), lab(nj.bob), margins=True).to_string())
on = w[w.bob_prev == 1]
print(
    '\nP(off after | on before): jump pairs %.2f (n=%d), non-jump pairs %.2f (n=%d)'
    % ((on[on.jump_b].bob == 0).mean(), on.jump_b.sum(), (on[~on.jump_b].bob == 0).mean(), (~on.jump_b).sum())
)
off = w[w.bob_prev == 0]
print(
    'P(on after | off before): jump pairs %.2f (n=%d), non-jump pairs %.2f (n=%d)'
    % ((off[off.jump_b].bob == 1).mean(), off.jump_b.sum(), (off[~off.jump_b].bob == 1).mean(), (~off.jump_b).sum())
)
tk = pd.read_csv(BOX + 'fate_takeoffs.csv', index_col=0)
lost = tk[tk.fate.isin(['perch', 'moved'])]
k = t.merge(lost[['first_off']], left_on='B', right_index=True)
k = k[k.rel == k.first_off]
print(
    '\nfirst-loss frames with a single box: %d; reached by a jump from the previous frame: %d; head<->body flip at that frame: %d'
    % (len(k), int(k.jump_b.sum()), int(k.flip.sum()))
)
print(
    'box size ratio (first-loss / previous frame): median %.2f, IQR %.2f-%.2f'
    % tuple(
        np.nanpercentile(
            (k.box_size / t.set_index(['B', 'j']).box_size.reindex(list(zip(k.B, k.j - 1))).values), [50, 25, 75]
        )
    )
)
