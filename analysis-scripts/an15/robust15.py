"""Batch 15 robustness of the primary TS -2 vs +2 twig result (all secondary to the primary test).
 R1 all eligible crossings (twig A and B), clustered by takeoff (cluster bootstrap, takeoff-level permutation)
 R2 af_compare's definition (box overlap >= 0.25 only, no frozen / single-box check)
 R3 cluster permutation over the runs of same-TS flights actually shot; sign-flip over adjacent A/B run pairs
 R4 time: exact test stratified by type x session third; by half; held vs flight index
 R5 distance: z_head drift, exact test stratified by type x z_head tercile, nearest-z_head matched pairs within type
usage: python3 robust15.py > robust15.txt"""

import sys
import numpy as np, pandas as pd

sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from lib15 import *

d = load('batch15')
t = takeoff_table(d)
P = pd.read_csv(f'{SP}/prim15.csv')
Q = P[~P.warm].copy()
rng = np.random.default_rng(15)


def tabs_of(E, y='held', strata='scen'):
    out = []
    for s in sorted(E[strata].unique()):
        a = E[(E[strata] == s) & (E.TS == -2)][y]
        b = E[(E[strata] == s) & (E.TS == 2)][y]
        if len(a) and len(b):
            out.append((int(a.sum()), len(a), int(b.sum()), len(b)))
    return out


def line(label, tabs):
    ex = exact_strat(tabs)
    rd, lo, hi = mh_rd(tabs)
    x1 = sum(t[0] for t in tabs)
    n1 = sum(t[1] for t in tabs)
    x0 = sum(t[2] for t in tabs)
    n0 = sum(t[3] for t in tabs)
    print(
        f'  {label:58} -2 {x1:3d}/{n1:<3d} +2 {x0:3d}/{n0:<3d}  MH RD {rd * 100:+5.1f} [{lo * 100:+5.1f}, {hi * 100:+5.1f}]  exact p = {ex["p_two"]:.3f}'
    )
    return ex['p_two']


# ---------------- R1 all crossings ----------------
print('=== R1: all eligible crossings (twig A + twig B), flights 5-84 ===')
C = []
for _, r in t[t.flight > 4].iterrows():
    for c in crossings(d[d.takeoff == r.takeoff]):
        c.update(flight=r.flight, takeoff=r.takeoff, TS=r.TS, scen=r.scen, run=r.run, zh=r.zh)
        C.append(c)
C = pd.DataFrame(C)
E = C[C.eligible].copy()
E['held'] = E.held.astype(float)
E['twig'] = np.where(E.k == 0, 'A', 'B')
print(
    f'  crossings: {len(C)} ({C.eligible.sum()} eligible); per takeoff: {C.groupby("takeoff").size().value_counts().to_dict()}'
)
print(f'  ineligible crossings: box off before {(~C.pre_on).sum()}, no clear still after {(~C.has_clear).sum()}')
for (tw, sc), g in E.groupby(['twig', 'scen']):
    a = g[g.TS == -2].held
    b = g[g.TS == 2].held
    print(
        f'  twig {tw} {TYPE[sc]:7} -2 {int(a.sum()):2d}/{len(a):<2d} ({a.mean():4.0%})  +2 {int(b.sum()):2d}/{len(b):<2d} ({b.mean():4.0%})'
        f'  t_start median {g.t_start.median():.0f} ms'
    )
a = E[E.TS == -2].held
b = E[E.TS == 2].held
print(f'  all: -2 {int(a.sum())}/{len(a)} ({a.mean():.0%}), +2 {int(b.sum())}/{len(b)} ({b.mean():.0%})')
# per-takeoff share of eligible crossings held; stratified permutation over takeoffs (strata = type)
pt = (
    E.groupby('takeoff')
    .agg(y=('held', 'mean'), TS=('TS', 'first'), scen=('scen', 'first'), n=('held', 'size'))
    .reset_index()
)


def crossing_rd(E_, lab):
    # crossing-level rate difference, type-stratified with MH weights on crossing counts
    num = den = 0
    for sc in (1, 2):
        g = E_[E_.scen == sc]
        a = g[g.TS == -2].held
        b = g[g.TS == 2].held
        w = len(a) * len(b) / (len(a) + len(b))
        num += w * (a.mean() - b.mean())
        den += w
    return num / den


obs = crossing_rd(E, '')
# cluster bootstrap: resample takeoffs within type x TS, keep all their crossings
groups = {k: g.takeoff.unique() for k, g in E.groupby(['scen', 'TS'])}
byk = {k: g for k, g in E.groupby('takeoff')}
bs = []
for _ in range(5000):
    parts = []
    for k, tks in groups.items():
        parts += [byk[x] for x in rng.choice(tks, len(tks))]
    bs.append(crossing_rd(pd.concat(parts), ''))
lo, hi = np.percentile(bs, [2.5, 97.5])
# permutation of takeoff TS labels within type
lab = t.set_index('takeoff').TS
tks = E.drop_duplicates('takeoff')[['takeoff', 'scen', 'TS']].reset_index(drop=True)
cnt = 0
B = 5000
for _ in range(B):
    perm = tks.copy()
    for sc in (1, 2):
        m = perm.scen == sc
        perm.loc[m, 'TS'] = rng.permutation(perm.loc[m, 'TS'].values)
    Ep = E.drop(columns='TS').merge(perm[['takeoff', 'TS']], on='takeoff')
    cnt += abs(crossing_rd(Ep, '')) >= abs(obs) - 1e-12
print(
    f'  crossing-level RD (-2 minus +2, type-stratified): {obs * 100:+.1f} pts, cluster bootstrap 95% CI [{lo * 100:+.1f}, {hi * 100:+.1f}],'
    f' takeoff-label permutation within type p = {(cnt + 1) / (B + 1):.3f}'
)
line('twig B only (second crossing), first-eligible-B per takeoff', tabs_of(E[E.twig == 'B']))
line(
    '"any eligible crossing held" per takeoff',
    tabs_of(E.groupby('takeoff').agg(held=('held', 'max'), TS=('TS', 'first'), scen=('scen', 'first')).reset_index()),
)
line(
    '"all eligible crossings held" per takeoff',
    tabs_of(E.groupby('takeoff').agg(held=('held', 'min'), TS=('TS', 'first'), scen=('scen', 'first')).reset_index()),
)

# ---------------- R2 af_compare definition ----------------
print('\n=== R2: af_compare definition (on = af_overlap >= 0.25 only) ===')
R2 = []
for _, r in t.iterrows():
    c = first_eligible(d[d.takeoff == r.takeoff], on='on_l')
    R2.append(dict(flight=r.flight, TS=r.TS, scen=r.scen, held=float(c['held']) if c else np.nan, elig=c is not None))
R2 = pd.DataFrame(R2)
line('first eligible crossing, flights 5-84, loose on', tabs_of(R2[(R2.flight > 4) & R2.elig]))
line('first eligible crossing, all 84 flights, loose on', tabs_of(R2[R2.elig]))
# differences strict vs loose, primary crossing
m = Q.merge(R2[['flight', 'held']], on='flight', suffixes=('', '_l'))
print(
    f'  primary takeoffs where strict and loose outcome differ: {(m.held != m.held_l).sum()} of {len(m)}'
    + (
        ': ' + ', '.join(f'flight {x.flight} TS {x.TS:+.0f}' for x in m[m.held != m.held_l].itertuples())
        if (m.held != m.held_l).any()
        else ''
    )
)
# frozen/multi at the clear still
fc = d.set_index('file')
cl = Q.file_clear.map(lambda f: (fc.loc[f, 'af_mode'], fc.loc[f, 'af_frozen'], fc.loc[f, 'af_overlap']))
Q['clear_mode'] = [x[0] for x in cl]
Q['clear_frozen'] = [x[1] for x in cl]
Q['clear_ov'] = [x[2] for x in cl]
print('  state of the box at the first clear still, not held:')
print(
    Q[Q.held == 0]
    .groupby(['TS', 'type'])
    .apply(
        lambda g: pd.Series(
            dict(
                n=len(g),
                multi=(g.clear_mode == 'multi').sum(),
                frozen=(g.clear_frozen == 1).sum(),
                overlap0=(g.clear_ov == 0).sum(),
                overlap_lt25=((g.clear_ov > 0) & (g.clear_ov < 0.25)).sum(),
            )
        )
    )
    .to_string()
)

# ---------------- R3 run-cluster permutation ----------------
print('\n=== R3: clusters = runs of consecutive same-TS flights as shot (flights 5-84) ===')
print(f'  runs: {Q.run.nunique()}; sizes {Q.groupby("run").size().value_counts().to_dict()}')
obs_rd = mh_rd(tabs_of(Q))[0]
runs = Q.groupby('run').TS.first()
cnt = 0
B = 20000
Qv = Q[['run', 'scen', 'held']].copy()
for _ in range(B):
    lab = pd.Series(rng.permutation(runs.values), index=runs.index)
    Qv['TS'] = Qv.run.map(lab)
    if Qv.TS.nunique() < 2:
        continue
    cnt += abs(mh_rd(tabs_of(Qv))[0]) >= abs(obs_rd) - 1e-12
print(
    f'  run-label permutation (runs keep their flights; TS labels shuffled over runs): MH RD {obs_rd * 100:+.1f} pts, p = {(cnt + 1) / (B + 1):.3f}'
)
# adjacent pairs of runs (A run followed by B run, or B then A), sign flip within pair
rl = runs.reset_index()
rl['pair'] = np.arange(len(rl)) // 2
Qp = Q.merge(rl[['run', 'pair']], on='run')
pp = []
for p_, g in Qp.groupby('pair'):
    if g.TS.nunique() < 2:
        continue
    # within pair and type: held(-2) - held(+2), averaged over the types present in both
    diffs = []
    for sc in (1, 2):
        a = g[(g.scen == sc) & (g.TS == -2)].held
        b = g[(g.scen == sc) & (g.TS == 2)].held
        if len(a) and len(b):
            diffs.append(a.mean() - b.mean())
    if diffs:
        pp.append(np.mean(diffs))
pp = np.array(pp)
flips = np.array([np.mean(pp * rng.choice([-1, 1], len(pp))) for _ in range(20000)])
print(
    f'  {len(pp)} adjacent A/B run pairs: mean within-pair, within-type difference {pp.mean() * 100:+.1f} pts,'
    f' sign-flip p = {(np.sum(np.abs(flips) >= abs(pp.mean()) - 1e-12) + 1) / 20001:.3f};'
    f' pairs favouring -2 / +2 / tie: {(pp > 0).sum()} / {(pp < 0).sum()} / {(pp == 0).sum()}'
)
bsp = [rng.choice(pp, len(pp)).mean() for _ in range(20000)]
print(
    f'  pair-bootstrap 95% CI of the mean pair difference [{np.percentile(bsp, 2.5) * 100:+.1f}, {np.percentile(bsp, 97.5) * 100:+.1f}]'
)

# ---------------- R4 time ----------------
print('\n=== R4: time ===')
Q['third'] = pd.cut(Q.flight, [4, 30, 57, 84], labels=['5-30', '31-57', '58-84'])
Q['half'] = np.where(Q.flight <= 44, '5-44', '45-84')
Q['st3'] = Q.scen.astype(str) + '_' + Q.third.astype(str)
Q['st2'] = Q.scen.astype(str) + '_' + Q.half
line('exact test stratified by type x session third', tabs_of(Q, strata='st3'))
line('exact test stratified by type x half', tabs_of(Q, strata='st2'))
for h, g in Q.groupby('half'):
    line(f'half {h} only (type-stratified)', tabs_of(g))
for th, g in Q.groupby('third', observed=True):
    a = g[g.TS == -2]
    b = g[g.TS == 2]
    print(
        f'  third {th}: -2 slow {int(a[a.scen == 1].held.sum())}/{(a.scen == 1).sum()} medium {int(a[a.scen == 2].held.sum())}/{(a.scen == 2).sum()};'
        f'  +2 slow {int(b[b.scen == 1].held.sum())}/{(b.scen == 1).sum()} medium {int(b[b.scen == 2].held.sum())}/{(b.scen == 2).sum()}'
    )
# linear probability trend: held ~ flight within type x TS (slope per 10 flights), bootstrap CI
for (sc, ts), g in Q.groupby(['scen', 'TS']):
    x = g.flight.values
    y = g.held.values
    sl = np.polyfit(x, y, 1)[0] * 10
    bsl = []
    for _ in range(4000):
        i = rng.integers(0, len(x), len(x))
        if np.ptp(x[i]) > 0:
            bsl.append(np.polyfit(x[i], y[i], 1)[0] * 10)
    print(
        f'  {TYPE[sc]:7} TS {ts:+.0f}: held trend {sl * 100:+.1f} pts per 10 flights [{np.percentile(bsl, 2.5) * 100:+.1f}, {np.percentile(bsl, 97.5) * 100:+.1f}]'
    )
# medium only, pooled TS, trend
g = Q[Q.scen == 2]
print(
    f'  medium, both TS: held flights 5-44 {g[g.flight <= 44].held.mean():.0%} (n {int((g.flight <= 44).sum())}), 45-84 {g[g.flight > 44].held.mean():.0%} (n {int((g.flight > 44).sum())})'
)

# ---------------- R5 distance ----------------
print('\n=== R5: camera distance (median z_head per takeoff, all stills) ===')
for (sc, ts), g in Q.groupby(['scen', 'TS']):
    print(
        f'  {TYPE[sc]:7} TS {ts:+.0f}: z_head median {g.zh.median():.0f} [IQR {g.zh.quantile(0.25):.0f}-{g.zh.quantile(0.75):.0f}], range {g.zh.min():.0f}-{g.zh.max():.0f}'
    )
print(
    f'  z_head vs flight: slope {np.polyfit(Q.flight, Q.zh, 1)[0] * 80:+.0f} mm over flights 5-84; '
    f'first 10 flights median {Q.zh.iloc[:10].median():.0f}, last 10 {Q.zh.iloc[-10:].median():.0f}'
)
# per type z tercile
Q['zt'] = Q.groupby('scen').zh.transform(lambda z: pd.qcut(z.rank(method='first'), 3, labels=False))
Q['stz'] = Q.scen.astype(str) + '_' + Q.zt.astype(str)
line('exact test stratified by type x z_head tercile (within type)', tabs_of(Q, strata='stz'))
# held vs z_head within type (point-biserial, both TS)
for sc, g in Q.groupby('scen'):
    print(
        f'  {TYPE[sc]:7}: z_head held {g[g.held == 1].zh.median():.0f} vs not held {g[g.held == 0].zh.median():.0f} mm'
    )
# matched pairs: within type, greedy nearest z_head (caliper 10 mm), without replacement
pairs = []
for sc, g in Q.groupby('scen'):
    A = g[g.TS == -2].copy()
    Bq = g[g.TS == 2].copy()
    used = set()
    cand = sorted(((abs(a.zh - b.zh), a.flight, b.flight) for a in A.itertuples() for b in Bq.itertuples()))
    ua, ub = set(), set()
    for dz, fa, fb in cand:
        if dz <= 10 and fa not in ua and fb not in ub:
            ua.add(fa)
            ub.add(fb)
            pairs.append((sc, fa, fb, dz))
pr = pd.DataFrame(pairs, columns=['scen', 'fa', 'fb', 'dz'])
hv = Q.set_index('flight').held
pr['ya'] = pr.fa.map(hv)
pr['yb'] = pr.fb.map(hv)
b01 = ((pr.ya == 1) & (pr.yb == 0)).sum()
b10 = ((pr.ya == 0) & (pr.yb == 1)).sum()
from math import comb

nd = b01 + b10
pm = min(1, 2 * sum(comb(nd, k) for k in range(0, min(b01, b10) + 1)) / 2**nd) if nd else 1
print(
    f'  z_head-matched pairs within type (caliper 10 mm): {len(pr)} pairs (slow {int((pr.scen == 1).sum())}, medium {int((pr.scen == 2).sum())}),'
    f' median |dz| {pr.dz.median():.0f} mm; held -2 {int(pr.ya.sum())}/{len(pr)}, +2 {int(pr.yb.sum())}/{len(pr)};'
    f' discordant -2 only {b01}, +2 only {b10}, exact McNemar p = {pm:.3f}'
)
ov = Q[
    (Q.zh >= Q[Q.TS == 2].zh.min())
    & (Q.zh <= Q[Q.TS == 2].zh.max())
    & (Q.zh >= Q[Q.TS == -2].zh.min())
    & (Q.zh <= Q[Q.TS == -2].zh.max())
]
line('common z_head support only', tabs_of(ov))
