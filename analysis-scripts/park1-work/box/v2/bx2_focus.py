"""Box state vs lens (complements bx_focus.py; lens hunting itself is FIELD-PARK1-LENS.md).

usage: python3 bx2_focus.py > focus2.txt
1. Perched: share of frames with the lens > 1 DOF from the burst's small-head-box distance, body minus head,
   paired within bursts, run-cluster bootstrap (bx_focus.py used a burst bootstrap).
2. Takeoffs after the first loss, by S3 eye class: signed lens offset from the perch distance (median fd2 t0-3..t0-1),
   DOF units (+ = behind the perch, - = in front), median and share nearer, per takeoff then pooled.
3. Recovered first losses (blind rater): takeoff type and class.
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, numpy as np, pandas as pd

sys.path.insert(0, f'{PATHS.RAWS}/park1-work/box')
from bx_stats import boot, mean_of

BOX = f'{PATHS.RAWS}/park1-work/box/'
f = pd.read_pickle(BOX + 'frames_box2.pkl')
f['st'] = np.where(f.bs == 'head', np.where(f.box_size <= 350, 'head', 'sq>350'), f.bs)
per = f[((f.bset == 'no_takeoff') | ((f.bset == 'takeoff') & (f.phase == 'pre'))) & ~f.jay_watoff].copy()
h = per[(per.st == 'head') & per.fd2.notna() & ~per.jump_b]
db = h.groupby('B').fd2.agg(['median', 'size'])
db = db[db['size'] >= 3]['median']
per = per[per.B.isin(db.index) & per.fd2.notna()].copy()
per['dev'] = (per.fd2 - per.B.map(db)) / per.dof2
x = per[per.st.isin(['head', 'body'])].groupby(['B', 'st']).dev.apply(lambda v: (v.abs() > 1).mean()).unstack().dropna()
x = x.assign(dd=x['body'] - x['head']).join(per.groupby('B').run.first())
e = boot(x.reset_index(), mean_of('dd'))
print(
    '1. perched, paired within %d bursts (%d runs): share > 1 DOF body %.3f head %.3f, body - head %+.3f [%+.3f, %+.3f] (run bootstrap)'
    % (len(x), x.run.nunique(), x['body'].mean(), x['head'].mean(), e[0], e[1], e[2])
)
x2 = per[per.st.isin(['head', 'body'])].groupby(['B', 'st']).dev.apply(lambda v: v.abs().median()).unstack().dropna()
x2 = x2.assign(dd=x2['body'] - x2['head']).join(per.groupby('B').run.first())
e2 = boot(x2.reset_index(), mean_of('dd'))
print('   median |dev| body - head %+.3f [%+.3f, %+.3f] DOF' % e2[:3])

t = pd.read_pickle(BOX + 'fate_frames.pkl')
ref = t[(t.rel >= -3) & (t.rel <= -1)].groupby('B').fd2.median()
t['d'] = (t.fd2 - t.B.map(ref)) / t.dof2
tk = pd.read_csv(BOX + 'fate_takeoffs.csv', index_col=0)
l3 = pd.read_csv(BOX + 'eye/labels_S3.csv').merge(pd.read_csv(BOX + 'eye/key_S3.csv')[['pid', 'B']], on='pid')
tk = tk.join(l3.set_index('B')[['at_loss']])
tk['cls'] = np.where(tk.fate == 'followed', 'followed', np.where(tk.fate == 'multi', 'no_box', tk.at_loss))
print(
    '\n2. lens vs perch distance after the first loss (frames first_off..t0+14 with the rater calling the box off the bird)'
)
rows = []
for B, k in tk[tk.cls.isin(['perch', 'near_clutter', 'trail', 'background'])].iterrows():
    g = t[(t.B == B) & (t.rel >= k.first_off) & (t.rel <= 14) & (t.bob == 0) & t.d.notna()]
    if len(g):
        rows.append(
            dict(
                B=B,
                cls=k.cls,
                n=len(g),
                med=g.d.median(),
                amed=g.d.abs().median(),
                near=(g.d < 0).mean(),
                gt1=(g.d.abs() > 1).mean(),
            )
        )
r = pd.DataFrame(rows)
print(
    r.groupby('cls')
    .agg(
        takeoffs=('B', 'size'),
        frames=('n', 'sum'),
        median_signed=('med', 'median'),
        median_abs=('amed', 'median'),
        share_nearer=('near', 'mean'),
        share_gt1DOF=('gt1', 'mean'),
    )
    .round(2)
    .to_string()
)
g = t[(t.bob == 1) & (t.rel >= 0) & (t.rel <= 14) & t.d.notna()]
print(
    '   for comparison, frames with the box on the bird: %d frames, median signed %+.2f, |d| %.2f, share nearer %.2f'
    % (len(g), g.d.median(), g.d.abs().median(), (g.d < 0).mean())
)
print('\n3. recovered first losses:')
rc = tk[(tk.cls != 'followed') & (tk.recovered == 1)]
print(rc[['cls', 'ttype', 'first_off', 'species', 'fd_m']].to_string())
