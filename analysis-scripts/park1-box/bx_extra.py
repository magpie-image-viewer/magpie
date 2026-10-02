"""Extra checks for FIELD-PARK1-BOX.md: pre-takeoff profile, eye-label summaries with Wilson CIs, box size at loss,
TS x extender, TS x eye class, head share vs bird size within species.

usage: python3 bx_extra.py > extra.txt
"""

import numpy as np, pandas as pd
from bx_load import OUT
from bx_stats import boot, mean_of, fmt, run_perm

pd.set_option('display.width', 250)
pd.set_option('display.max_columns', 40)  # 2026-09-24 validator: the TS x class table was truncated

f = pd.read_pickle(OUT + 'frames_box2.pkl')
b = pd.read_csv(OUT + 'bursts_box.csv', index_col=0)
tk = pd.read_csv(OUT + 'fate_takeoffs.csv', index_col=0)


def wilson(k, n, z=1.96):
    if n == 0:
        return np.nan, np.nan
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def share_table(s, name):
    n = s.notna().sum()
    print('  %s (n=%d):' % (name, n))
    for k, v in s.value_counts().items():
        lo, hi = wilson(v, n)
        print('     %-14s %3d  %4.0f%% [%2.0f, %2.0f]' % (k, v, 100 * v / n, 100 * lo, 100 * hi))


print('== pre-takeoff profile: box class by frame relative to t0 (takeoffs with t0 >= 1), vs no-takeoff bursts')
t = f[(f.bset == 'takeoff') & (f.t0 >= 1)]
g = t[(t.rel >= -10) & (t.rel <= 3)].groupby('rel')
prof = pd.DataFrame(
    dict(
        frames=g.size(),
        single=g.single.mean(),
        head_of_single=g.apply(lambda d: (d.bs == 'head').sum() / max(1, d.single.sum())),
        flip=g.apply(lambda d: d.flip.sum() / max(1, d.pair_ss.sum())),
        jump=g.apply(lambda d: d.jump_b.sum() / max(1, d.pair_ss.sum())),
    )
)
print(prof.round(3).to_string())
nt = f[f.bset == 'no_takeoff']
print(
    '  no-takeoff bursts: single %.3f head_of_single %.3f flip/pair %.3f jump/pair %.3f'
    % (
        nt.single.mean(),
        (nt.bs == 'head').sum() / nt.single.sum(),
        nt.flip.sum() / nt.pair_ss.sum(),
        nt.jump_b.sum() / nt.pair_ss.sum(),
    )
)
# early vs late pre-t0 within the same takeoffs
e = t[(t.rel >= -12) & (t.rel <= -6)]
l = t[(t.rel >= -3) & (t.rel <= -1)]
Bs = sorted(set(e.B) & set(l.B))
d = []
for B in Bs:
    a, c = e[(e.B == B) & e.single], l[(l.B == B) & l.single]
    if len(a) and len(c):
        d.append(((c.bs == 'head').mean() - (a.bs == 'head').mean(), b.at[B, 'run']))
d = pd.DataFrame(d, columns=['dd', 'run'])
print('  head share t0-3..t0-1 minus t0-12..t0-6, within %d takeoffs: %s' % (len(d), fmt(boot(d, mean_of('dd')), 3)))

print('\n== eye labels with Wilson 95% CIs')
l1 = pd.read_csv(OUT + 'eye/labels_S1.csv').merge(pd.read_csv(OUT + 'eye/key_S1.csv'), on='pid')
l1['size'] = l1.af_boxes.str.split(',', expand=True).astype(float).pipe(lambda x: np.maximum(x[2] - x[0], x[3] - x[1]))
share_table(l1[l1.kind == 'head'].label, 'S1 square (head/eye) boxes, perched')
share_table(l1[(l1.kind == 'head') & (l1['size'] <= 350)].label, 'S1 square boxes <= 350 px')
share_table(l1[(l1.kind == 'head') & (l1['size'] > 350)].label, 'S1 square boxes > 350 px')
share_table(l1[l1.kind == 'body'].label, 'S1 non-square (body) boxes, perched')
l1 = l1.join(b[['tone', 'species']], on='B')
print('  S1 square boxes by tone:', l1[l1.kind == 'head'].groupby('tone').label.value_counts().to_dict())
l2 = pd.read_csv(OUT + 'eye/labels_S2.csv').merge(pd.read_csv(OUT + 'eye/key_S2.csv'), on='pid')
share_table(l2.dest, 'S2 perched jumps: destination')
share_table(l2.prev_on, 'S2 perched jumps: box on the bird before the jump')
print(
    '  S2 bursts: %d; jumps from off-bird that land on the bird: %d of %d'
    % (l2.B.nunique(), ((l2.prev_on == 'no') & (l2.dest == 'same_bird')).sum(), (l2.prev_on == 'no').sum())
)
print('  S2 by kind transition:', pd.crosstab(l2.kind_prev + '->' + l2.kind, l2.dest).to_dict())
l3 = pd.read_csv(OUT + 'eye/labels_S3.csv').merge(pd.read_csv(OUT + 'eye/key_S3.csv'), on='pid')
share_table(l3.at_loss, 'S3 first-loss frame (single box): where the box is')
share_table(l3.at_plus3, 'S3 three frames later')
print('  S3 metadata fate x eye class:')
print(pd.crosstab(l3.fate, l3.at_loss))
l4 = pd.read_csv(OUT + 'eye/labels_S4.csv').merge(pd.read_csv(OUT + 'eye/key_S4.csv'), on='pid')
share_table(l4.label, 'S4 no-subject frames: where the in-focus points are')
print(pd.crosstab(l4.grp, l4.label))

print('\n== all takeoffs of the fate sample: what the box did (metadata fate + eye class at first loss)')
tk2 = tk.join(l3.set_index('B')[['at_loss', 'at_plus3']])
tk2['final'] = np.where(
    tk2.fate == 'followed',
    'followed (never lost in window)',
    np.where(tk2.fate == 'multi', 'no subject box', 'box ' + tk2.at_loss.fillna('?')),
)
share_table(tk2.final, 'fate sample (85 takeoffs)')
for tt in ['fly', 'hop']:
    share_table(tk2[tk2.ttype == tt].final, '  %s only' % tt)

print('\n== box size at first loss vs t0-1 (eye class perch): ratio, identical coordinates')
ft = pd.read_pickle(OUT + 'fate_frames.pkl')
r = []
for _, x in l3.iterrows():
    g = ft[ft.B == x.B].set_index('rel')
    s0, s1 = g.loc[-1].box_size, g.loc[x.rel].box_size
    post = g[(g.index >= x.rel) & (g.index <= 14) & g.single]
    r.append(
        dict(
            cls=x.at_loss,
            ratio=s1 / s0,
            same_prev=post.same.mean(),
            frozen=post.frozen.mean(),
            kind0=g.loc[-1].bs,
            kind1=g.loc[x.rel].bs,
        )
    )
r = pd.DataFrame(r)
print(
    r.groupby('cls')
    .agg(
        n=('ratio', 'size'),
        size_ratio_med=('ratio', 'median'),
        grew_gt1_5=('ratio', lambda v: (v > 1.5).mean()),
        same_as_prev=('same_prev', 'mean'),
        af_frozen=('frozen', 'mean'),
    )
    .round(2)
    .to_string()
)
print('  kind at t0-1 -> first loss:', pd.crosstab(r.kind0, r.kind1).to_dict())

print('\n== TS x extender, pre-declared endpoint sample (bx_ts.py sample, recomputed here)')
tt = tk[(tk.index != 1) & tk.set.isin(['TS-2 AD+2', 'TS+2 AD+2']) & (tk.n_rated >= 5)]
print(tt.groupby(['ext', 'set']).share_on.agg(['mean', 'size']).round(2).to_string())
print(tt.groupby(['ext', 'set']).run.unique().to_string())

print('\n== TS x eye class at first loss (exploratory; A/D +2 only)')
x = tk2[tk2.set.isin(['TS-2 AD+2', 'TS+2 AD+2'])]
print(pd.crosstab(x.set, x.final))

print('\n== perched head share vs estimated bird size, within species (bursts: no-takeoff + pre-t0)')
ph = pd.read_csv(OUT + 'phase_metrics.csv')
ph = ph[
    (((ph.bset == 'no_takeoff') & (ph.phase == 'all')) | ((ph.bset == 'takeoff') & (ph.phase == 'pre')))
    & (ph.n_single > 0)
]
for sp in ['blue tit', 'white wagtail', 'hooded crow', 'great spotted woodpecker', 'great tit']:
    g = ph[ph.species == sp]
    if len(g) >= 8:
        c = np.corrcoef(np.log(g.bird_px), g.p_head)[0, 1]
        med = g.bird_px.median()
        print(
            '  %-24s n=%3d  r(log px, head share)=%+.2f   head share small half %.2f / large half %.2f'
            % (sp, len(g), c, g[g.bird_px <= med].p_head.mean(), g[g.bird_px > med].p_head.mean())
        )
