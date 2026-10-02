"""Inventory of the analysis sets (FIELD-PARK1-BOX.md §1).  usage: python3 bx_inv.py > inv.txt"""

import numpy as np, pandas as pd
from bx_load import OUT

pd.set_option('display.width', 250)
pd.set_option('display.max_columns', 40)
pd.set_option('display.max_rows', 400)
b = pd.read_csv(OUT + 'bursts_box.csv', index_col=0)
f = pd.read_pickle(OUT + 'frames_box2.pkl')


def q(x):
    x = pd.Series(x).dropna()
    return '%.1f [%.1f-%.1f]' % (x.median(), x.quantile(0.25), x.quantile(0.75)) if len(x) else '-'


SETS = ['no_takeoff', 'takeoff', 'unclear', 'short', 'jay_watoff']
rows = []
for s in SETS:
    g = b[b.bset == s]
    fr = f[f.bset == s]
    rows.append(
        dict(
            set=s,
            bursts=len(g),
            frames=int(g.n.sum()),
            runs=g.run.nunique(),
            n_med=g.n.median(),
            dist_m=q(g.fd_m),
            dof_mm=q(g.dof_mm),
            bird_px=q(g.bird_px),
            head_px=q(g.head_px),
            body_px=q(g.body_px),
            iso=q(g.iso),
            ev=q(g.ev),
            ext14=int((g.ext == '1.4x').sum()),
            spot=int((g.area == 'Spot AF').sum()),
            head=(fr.bs == 'head').mean(),
            body=(fr.bs == 'body').mean(),
            multi=(fr.bs == 'multi').mean(),
            none=(fr.bs == 'none').mean(),
        )
    )
print('== sets (bursts; medians [IQR] over bursts; box classes pooled over frames)')
print(pd.DataFrame(rows).set_index('set').round(3).to_string())

print('\n== takeoff bursts: phase frames and box classes (pooled frames)')
t = f[f.bset == 'takeoff']
print(
    t.groupby('phase')
    .bs.value_counts(normalize=True)
    .unstack()
    .round(3)
    .join(t.groupby('phase').size().rename('frames'))
)
print(
    'takeoff type',
    b[b.bset == 'takeoff'].ttype.value_counts().to_dict(),
    '| in air at start',
    int((b[b.bset == 'takeoff'].in_air == 1).sum()),
    '| af_on_bird_pre',
    b[b.bset == 'takeoff'].pre_on.value_counts().to_dict(),
)
print(
    't0 (frames):',
    q(b[(b.bset == 'takeoff') & (b.t0 > 0)].t0),
    '; frames after t0 in burst:',
    q((b.n - b.t0)[(b.bset == 'takeoff') & (b.t0 > 0)]),
)

for col in ['tone', 'scene', 'clutter', 'set', 'area', 'ext', 'block']:
    print('\n== bursts by', col)
    print(pd.crosstab(b[col].fillna('-'), b.bset)[[c for c in SETS if c in b.bset.unique()]])

print('\n== species (bursts) by set')
print(pd.crosstab(b.species.fillna('-'), b.bset)[SETS].sort_values('no_takeoff', ascending=False))

print('\n== run table: time order, setting, bursts per set')
r = b.groupby('run').agg(
    t=('time', lambda v: min(v)[11:16]),
    t1=('time', lambda v: max(v)[11:16]),
    set=('set', 'first'),
    dist=('fd_m', 'median'),
)
r = r.join(pd.crosstab(b.run, b.bset)).join(b.groupby('run').tone.agg(lambda v: v.value_counts().to_dict()))
print(r.to_string())

print('\n== takeoff bursts per setting (takeoff = yes), af_on_bird_pre = yes in brackets')
tt = b[b.bset == 'takeoff']
print(pd.crosstab(tt.set, tt.pre_on))

print('\n== clutter x tone x set (all rated bursts, >=10 frames)')
rb = b[b.bset.isin(['no_takeoff', 'takeoff', 'unclear'])]
print(pd.crosstab([rb.clutter, rb.tone], rb.set))

print('\n== bird size estimate check: head/body box vs estimated bird length (px), single-box frames, rated bursts')
s = f[f.single & f.bset.isin(['no_takeoff', 'takeoff']) & f.bird_px.notna()]
s = s.assign(rel=s.box_size / s.bird_px)
print(s.groupby('bs').rel.describe().round(2))
print(s.groupby(['tone', 'bs']).rel.median().unstack().round(2))
