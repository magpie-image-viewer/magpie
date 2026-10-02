"""Takeoff box fate, consolidated: KM by takeoff type, first-loss timing by eye class, recovery, pixel-identical share.

usage: python3 bx2_fate.py > fate2.txt   (reads box/fate_takeoffs.csv, box/fate_frames.pkl, box/eye/labels_S3.csv + key_S3.csv)
Sample = bx_fate.py (85 takeoffs: takeoff = yes, t0 >= 1, af_on_bird_pre = yes). Frame = 33.3 ms at 30 fps.
Class at first loss: 'followed' (never off the bird in t0..t0+14), 'no_box' (no subject box), else the S3 eye label.
CIs: run-cluster bootstrap (bx_stats.boot) for shares/means; KM medians read off the curve.
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, numpy as np, pandas as pd

sys.path.insert(0, f'{PATHS.RAWS}/park1-work/box')
from bx_fate import km
from bx_stats import boot, mean_of

BOX = f'{PATHS.RAWS}/park1-work/box/'
tk = pd.read_csv(BOX + 'fate_takeoffs.csv', index_col=0)
l3 = pd.read_csv(BOX + 'eye/labels_S3.csv').merge(pd.read_csv(BOX + 'eye/key_S3.csv')[['pid', 'B']], on='pid')
tk = tk.join(l3.set_index('B')[['at_loss', 'at_plus3']])
tk['cls'] = np.where(tk.fate == 'followed', 'followed', np.where(tk.fate == 'multi', 'no_box', tk.at_loss))


def med(k):
    x = k[k.S <= 0.5]
    return x.rel.min() if len(x) else np.nan


print('== KM, box never off the bird since t0 (frames after t0; 33 ms each)')
for nm, g in [('all', tk), ('fly', tk[tk.ttype == 'fly']), ('hop', tk[tk.ttype == 'hop'])]:
    k = km(g)
    print(
        '  %-4s n=%2d  S(1) %.2f S(2) %.2f S(3) %.2f S(5) %.2f S(10) %.2f S(14) %.2f  median frame %s (~%s ms)'
        % (
            nm,
            len(g),
            k.S[1],
            k.S[2],
            k.S[3],
            k.S[5],
            k.S[10],
            k.S[14],
            med(k),
            '-' if np.isnan(med(k)) else int(round(33.3 * med(k))),
        )
    )
print('\n== class at first loss (n=85; S3 eye label where a single box was off the bird)')
for nm, g in [('all', tk), ('fly', tk[tk.ttype == 'fly']), ('hop', tk[tk.ttype == 'hop'])]:
    print('  %-4s ' % nm + ', '.join('%s %d' % kv for kv in g.cls.value_counts().items()))
for c in ['perch', 'near_clutter', 'trail', 'followed']:
    e = boot(tk.assign(y=(tk.cls == c).astype(float)), mean_of('y'))
    print('  share %-12s %.2f [%.2f, %.2f] (run bootstrap)' % (c, e[0], e[1], e[2]))
print('\n== first-loss frame (rel) by class: median [IQR], n')
print(tk[tk.cls != 'followed'].groupby('cls').first_off.describe()[['count', '25%', '50%', '75%']].round(1).to_string())
print('\n== recovery: a later rated frame on the bird (blind rater), and eye class 3 frames after the first loss')
print(
    tk[tk.cls != 'followed']
    .groupby('cls')
    .agg(n=('recovered', 'size'), recovered=('recovered', 'sum'), on_at_end=('on_at_end', 'sum'))
    .to_string()
)
print('  eye class +3 frames:', l3.at_plus3.value_counts().to_dict())
ft = pd.read_pickle(BOX + 'fate_frames.pkl')
rows = []
for B, x in tk[tk.cls.isin(['perch', 'near_clutter', 'trail', 'background'])].iterrows():
    g = ft[(ft.B == B) & (ft.rel >= x.first_off) & (ft.rel <= 14) & ft.single].sort_values('rel')
    rows.append(
        dict(
            cls=x.cls,
            frames=len(g),
            same=g.same.mean(),
            frozen=g.frozen.mean(),
            ident_run=(g.af_boxes == g.af_boxes.shift()).sum(),
        )
    )
r = pd.DataFrame(rows)
print(
    '\n== box after the first loss (single-box frames to t0+14): share pixel-identical to the previous frame, af_field frozen'
)
print(
    r.groupby('cls')
    .agg(takeoffs=('frames', 'size'), frames=('frames', 'sum'), same=('same', 'mean'), frozen=('frozen', 'mean'))
    .round(2)
    .to_string()
)
print('\n== per-takeoff share on the bird (t0..t0+14): distribution')
print(
    '  quantiles',
    tk.share_on.quantile([0.1, 0.25, 0.5, 0.75, 0.9]).round(2).to_dict(),
    '| share = 1:',
    int((tk.share_on == 1).sum()),
    '| share <= 0.2:',
    int((tk.share_on <= 0.2).sum()),
)
