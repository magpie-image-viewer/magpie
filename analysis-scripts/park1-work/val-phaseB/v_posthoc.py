"""Check the post hoc items of §8.8 with own code: REF cant_judge, misplaced ordinary crops and the 1,400 px cap,
crop size vs sharp calls, and the primary re-runs that drop the affected bursts."""

import numpy as np, pandas as pd
from PIL import Image
from vcommon import *
from v_build import *

r, asg, man, k2 = stage2()
b, fr = stage1()
man = man.merge(k2[['id', 'B', 'set']], on='id')
man['w'] = [Image.open(S2D + f).size[0] for f in man.file]
man['h'] = [Image.open(S2D + f).size[1] for f in man.file]
print('crop widths: min', man.w.min(), 'max', man.w.max(), ' h - w:', (man.h - man.w).value_counts().to_dict())
print(
    'images with width >= 1400:',
    int((man.w >= 1400).sum()),
    ' by kind',
    man[man.w >= 1400].kind.value_counts().to_dict(),
)
man['mp'] = man.w * man.h / 1e6
rr = r.merge(man[['id', 'frame', 'kind', 'w', 'mp', 'B', 'set']], on=['id', 'frame', 'kind'], validate='m:1')
rr = rr.merge(b[['id', 't0i', 'run', 'ext']], on='id')
o = rr[rr.kind == 'frame']
mis = o.reason.isin(['not_in_crop', 'cut_off'])
print(
    f'ordinary rater-images {len(o)}; not_in_crop+cut_off {int(mis.sum())} ({mis.mean():.3f}); by rater',
    o.assign(m=mis).groupby('rater').m.mean().round(3).to_dict(),
)
o = o.assign(m=mis, capped=o.w >= 1400)
print('miss rate capped vs not:', o.groupby('capped').m.agg(['sum', 'size', 'mean']).to_dict())
print('miss rate by extender:', o.groupby('ext').m.mean().round(3).to_dict())
pb = o.groupby('B').agg(
    n=('m', 'size'),
    k=('m', 'sum'),
    set=('set', 'first'),
    run=('run', 'first'),
    ext=('ext', 'first'),
    capped=('capped', 'mean'),
)
flag = pb[(pb.k >= 3) | ((pb.k >= 2) & (pb.k / pb.n >= 0.3))]
print('flagged bursts (>=3, or >=30 % with >=2):\n', flag.to_string())
# REF
ref = rr[rr.kind == 'ref']
print(
    'REF ratings:',
    ref.rating.value_counts().to_dict(),
    ' REF cant_judge reasons:',
    ref[ref.rating == 'cant_judge'].reason.value_counts().to_dict(),
)
refmiss = ref[ref.reason.isin(['not_in_crop', 'cut_off'])].B.unique()
print('bursts with a REF rated not_in_crop/cut_off:', len(refmiss))
# notes mentioning misplaced / no bird in REF
nt = ref[ref.notes.fillna('').str.contains('no bird|misplac|only leaves|stems|not in crop|no head', case=False)]
print('REF notes suggesting a miss:', len(nt.B.unique()))

# primary re-runs
p = build()


def res(name, q):
    y, g = q.share.values, q.arm.values
    c, _ = boot(y, g, n=20000, seed=401)
    d, pp, _ = perm_mc(y, g, n=100000, seed=402)
    rl = q.groupby('run').agg(y=('share', 'mean'), arm=('arm', 'first')).reset_index()
    ro, rp, _, _ = exact_runs(rl.y, rl.arm)
    print(
        f'{name:40s} n {int((~g).sum())}/{int(g.sum())} diff {d:+.3f} CI {ci(c)} p {pp:.3f} | run {ro:+.3f} exact p {rp:.3f}'
    )


res('primary', p)
res('drop REF not_in_crop/cut_off bursts', p[~p.B.isin(refmiss)])
res('drop flagged misplaced-crop bursts', p[~p.B.isin(flag.index)])
res('drop both', p[~p.B.isin(refmiss) & ~p.B.isin(flag.index)])
# crop size
big = o.mp > 1.15
print('share of ordinary images > 1.15 MP:', round(big.mean(), 3))
j = o[o.rating.isin(['sharp', 'soft'])].assign(
    sh=lambda d: (d.rating == 'sharp').astype(int), big=lambda d: d.mp > 1.15
)
st = j.groupby(['B', 'rater'])
ds, ws = [], []
for k, gg in st:
    if gg.big.nunique() == 2:
        ds.append(gg[gg.big].sh.mean() - gg[~gg.big].sh.mean())
        ws.append(len(gg))
obs = np.average(ds, weights=ws)
rng = np.random.default_rng(403)
null = []
groups = [gg for _, gg in st if gg.big.nunique() == 2]
for _ in range(5000):
    dd = []
    for gg in groups:
        bb = rng.permutation(gg.big.values)
        dd.append(gg.sh.values[bb].mean() - gg.sh.values[~bb].mean())
    null.append(np.average(dd, weights=ws))
print(
    f'within (burst, rater): large - small {obs:+.3f} over {len(ds)} strata, perm p {np.mean(np.abs(null) >= abs(obs)):.3f}'
)
# crop size by arm (primary sample, window images)
w_ = o[o.B.isin(p.B) & (o.frame >= o.t0i) & (o.frame <= o.t0i + 14)]
print('mean MP of window images, primary sample, by set:', w_.groupby('set').mp.mean().round(3).to_dict())
# B82/B84/B85: judged and shares (primary window)
s_all, x, pr = build(return_all=True)
print(s_all[s_all.B.isin([82, 84, 85])][['B', 'set', 'run', 'n_loc', 'nj', 'share', 's2rater']].to_string(index=False))
# what fraction of B82's window images were misplaced, and what were the ratings?
print(o[o.B == 82][['frame', 'rating', 'blur', 'reason', 'w']].to_string(index=False))
