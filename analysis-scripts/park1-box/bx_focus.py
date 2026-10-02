"""Where the lens is, by box state (FIELD-PARK1-BOX.md §6). Loose definitions, no hunting analysis (lens agent's job).

usage: python3 bx_focus.py > focus.txt
Lens = fd2 (tag 0x4058 two frames later inside the segment, load.py); DOF = dof2 (c = 0.03 mm).
1. Perched frames (no-takeoff bursts; takeoff bursts before t0): bird distance d_b = median fd2 over the burst's
   small square (head/eye, <= 350 px) boxes; dev = (fd2 - d_b) / DOF. Bursts with >= 3 such frames. The head frames
   define d_b, so their spread is a floor; body / large-square / no-subject frames are compared against it.
2. Frame-to-frame lens steps |dfd2| / DOF by box transition (perched pairs, both fd2 defined).
3. Takeoffs (fate sample): lens relative to the perch distance (median fd2 at t0-3..t0-1), by rel frame and by the
   rater's box_on_bird, and by the eye class of the first-loss frame (eye/labels_S3.csv).
4. The eye-labelled perched frames of S1: dev by label.
CIs: burst-cluster bootstrap of medians / shares.
"""

import numpy as np, pandas as pd
from bx_load import OUT
from bx_stats import boot, fmt

f = pd.read_pickle(OUT + 'frames_box2.pkl')
f['st'] = np.where(f.bs == 'head', np.where(f.box_size <= 350, 'head<=350', 'square>350'), f.bs)
per = f[((f.bset == 'no_takeoff') | ((f.bset == 'takeoff') & (f.phase == 'pre'))) & ~f.jay_watoff].copy()
h = per[(per.st == 'head<=350') & per.fd2.notna() & ~per.jump_b]
db = h.groupby('B').fd2.agg(['median', 'size'])
db = db[db['size'] >= 3]['median']
per = per[per.B.isin(db.index)].copy()
per['db'] = per.B.map(db)
per['dev'] = (per.fd2 - per.db) / per.dof2
per = per[per.dev.notna()]
per['adev'] = per.dev.abs()
print('== 1. perched frames: lens vs the burst\'s head-box distance, by box state (%d bursts)' % per.B.nunique())
rows = []
for st, g in per.groupby('st'):
    g = g.assign(
        o1=(g.adev > 1).astype(float),
        o05=(g.adev > 0.5).astype(float),
        front=(g.dev < -1).astype(float),
        back=(g.dev > 1).astype(float),
    )
    rows.append(
        dict(
            state=st,
            frames=len(g),
            bursts=g.B.nunique(),
            med_absdev=fmt(boot(g, lambda d: d.adev.median(), cl='B', n=1000)),
            gt_05DOF=fmt(boot(g, lambda d: d.o05.mean(), cl='B', n=1000), pct=True),
            gt_1DOF=fmt(boot(g, lambda d: d.o1.mean(), cl='B', n=1000), pct=True),
            front_gt1=round(g.front.mean(), 3),
            back_gt1=round(g.back.mean(), 3),
        )
    )
print(pd.DataFrame(rows).set_index('state').to_string())
# the same within bursts that have both head and body frames (paired)
both = per.groupby('B').st.agg(lambda v: {'head<=350', 'body'} <= set(v))
pb = per[per.B.isin(both[both].index)]
x = pb.groupby(['B', 'st']).adev.apply(lambda v: (v > 1).mean()).unstack()
d = (x['body'] - x['head<=350']).dropna()
bs = [np.random.default_rng(k).choice(d.values, len(d)).mean() for k in range(2000)]
print(
    '  paired within %d bursts with both: share |dev| > 1 DOF body - head = %+.3f [%+.3f, %+.3f]'
    % (len(d), d.mean(), np.percentile(bs, 2.5), np.percentile(bs, 97.5))
)

print('\n== 2. frame-to-frame lens step |dfd2| (DOF) by box transition, perched pairs')
s = f[((f.bset == 'no_takeoff') | ((f.bset == 'takeoff') & (f.phase == 'pre'))) & ~f.jay_watoff].sort_values(['B', 'j'])
p = s.groupby('B').shift(1)
ok = s.pair & s.fd2.notna() & p.fd2.notna()
s = s[ok].assign(step=(s.fd2 - p.fd2).abs() / s.dof2, prev=p.bs[ok])
s['tr'] = np.where(
    s.prev.isin(['head', 'body']) & s.bs.isin(['head', 'body']),
    np.where(s.jump_b, 'jump', np.where(s.flip, 'flip head<->body', 'same class, no jump')),
    np.where(
        s.prev.isin(['head', 'body']),
        'box -> no subject',
        np.where(s.bs.isin(['head', 'body']), 'no subject -> box', 'no subject'),
    ),
)
rows = []
for tr, g in s.groupby('tr'):
    g = g.assign(o1=(g.step > 0.5).astype(float))
    rows.append(
        dict(
            transition=tr,
            steps=len(g),
            bursts=g.B.nunique(),
            median=round(g.step.median(), 3),
            mean=fmt(boot(g, lambda d: d.step.mean(), cl='B', n=1000), 3),
            gt_05DOF=fmt(boot(g, lambda d: d.o1.mean(), cl='B', n=1000), pct=True),
        )
    )
print(pd.DataFrame(rows).set_index('transition').to_string())

print('\n== 3. takeoffs: lens relative to the perch distance (median fd2 at t0-3..t0-1), DOF units')
t = pd.read_pickle(OUT + 'fate_frames.pkl')
ref = t[(t.rel >= -3) & (t.rel <= -1)].groupby('B').fd2.median()
t = t.assign(ref=t.B.map(ref))
t['d'] = (t.fd2 - t.ref) / t.dof2
t = t[t.d.notna() & (t.rel >= 0) & (t.rel <= 14)]
t['ad'] = t.d.abs()
for nm, g in [
    ('box on bird (rater yes)', t[t.bob == 1]),
    ('box off bird, single box (rater no)', t[(t.bob == 0) & t.single]),
    ('no subject box', t[~t.single]),
]:
    g = g.assign(o1=(g.ad > 1).astype(float))
    print(
        '  %-36s frames %4d takeoffs %3d | median |lens - perch| %.2f DOF; share > 1 DOF %s'
        % (nm, len(g), g.B.nunique(), g.ad.median(), fmt(boot(g, lambda d: d.o1.mean(), cl='B', n=1000), pct=True))
    )
lab = pd.read_csv(OUT + 'eye/labels_S3.csv').merge(pd.read_csv(OUT + 'eye/key_S3.csv')[['pid', 'B', 'rel']], on='pid')
for cls in ['perch', 'near_clutter', 'trail']:
    Bs = lab[lab.at_loss == cls]
    g = t.merge(Bs[['B', 'rel']].rename(columns={'rel': 'r0'}), on='B')
    g = g[(g.rel >= g.r0) & (g.bob == 0) & g.single]
    if len(g):
        print(
            '  after first loss, eye class %-13s: frames %3d takeoffs %2d | median |lens - perch| %.2f DOF; > 1 DOF %.0f%%'
            % (cls, len(g), g.B.nunique(), g.ad.median(), 100 * (g.ad > 1).mean())
        )
print('  by rel frame (all takeoffs): median |lens - perch| (DOF)')
print('   ' + '  '.join('%d:%.2f' % (k, v) for k, v in t.groupby('rel').ad.median().items()))
print('   on-bird ' + '  '.join('%d:%.2f' % (k, v) for k, v in t[t.bob == 1].groupby('rel').ad.median().items()))
print(
    '   off-bird'
    + '  '.join('%d:%.2f' % (k, v) for k, v in t[(t.bob == 0) & t.single].groupby('rel').ad.median().items())
)

print('\n== 4. S1 eye-labelled perched frames: lens vs head-box distance')
l1 = pd.read_csv(OUT + 'eye/labels_S1.csv').merge(
    pd.read_csv(OUT + 'eye/key_S1.csv')[['pid', 'B', 'j', 'kind']], on='pid'
)
g = l1.merge(per[['B', 'j', 'dev', 'dof2', 'fd2', 'db']], on=['B', 'j'], how='left')
print(
    g.groupby('label')
    .agg(
        n=('pid', 'size'),
        with_lens=('dev', 'count'),
        med_dev=('dev', 'median'),
        med_absdev=('dev', lambda v: v.abs().median()),
        gt1=('dev', lambda v: (v.abs() > 1).mean()),
    )
    .round(2)
    .to_string()
)
