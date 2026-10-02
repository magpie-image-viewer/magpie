"""Coordinator items (a) and (b).
(a) TS -2 vs TS +2 at A/D +2 on excursions away from the bird (Canon: TS governs how long AF stays on the subject when
    an obstacle intervenes). Unit = burst (NT + JAY perch; sensitivity + TO pre phases). Outcomes: exc1 episodes /s,
    held1 = episodes with the box held on the bird /s (the clutter case), off1 share, and per episode the duration
    (frames) and the share that return within the burst. Estimate = TS+2 - TS-2, stratified by the raters' clutter
    label: weighted mean of per-stratum differences (weights = bursts in the stratum holding both TS), plus the
    unstratified difference. CI: bootstrap of runs within each TS group (4000); p: exact run-level permutation of the
    TS labels (the setting is constant per run; 8 TS-2 vs 6 TS+2 runs -> 3003 splits) with the same stratified statistic;
    MDE = 2.8 x bootstrap SE. Episode-level outcomes: mean over episodes, run-level permutation too.
(b) Direction of excursions away from the bird: sign of the peak offset (tool; the eye check agrees with it in 17/19
    judgeable cases) - near (lens in front of the bird: foreground) vs far (behind: background) - for exc1 and exc05
    episodes in perched phases, by AF area (Spot / Flexible Zone 1), WAT (only the two WAT-off jay bursts are in the
    data), clutter, scene, box held; CI of the near share by run bootstrap; Spot vs FZ1 within runs holding both
    (permutation of the burst's area label within run). Also the sign of the burst-start offset o0 (lens_start.py).
Usage: python3 lens_ts_dir.py [withpre] > ts_dir[_withpre].txt"""

import sys
import numpy as np, pandas as pd
from lens_load import OUT
from lens_stats import perm_runs, perm_within, rng

PRE = 'withpre' in sys.argv
ph = pd.read_csv(OUT + 'phases.csv')
ep = pd.read_csv(OUT + 'episodes.csv')
keep = ph.cls.isin(['NT', 'JAY']) & (ph.phase == 'perch')
if PRE:
    keep |= (ph.cls == 'TO') & (ph.phase == 'pre')
b = ph[keep & (ph.n_fd >= 3)].copy()
e1 = ep[(ep.kind == 'exc1')].merge(b[['B', 'phase']], on=['B', 'phase'])
b = b.merge(e1.groupby(['B', 'phase']).agg(n_held=('held', 'sum')).reset_index(), on=['B', 'phase'], how='left').fillna(
    {'n_held': 0}
)
b['exc1'] = b.n_exc1 / b.dur_s
b['held1'] = b.n_held / b.dur_s
t = b[b.set.isin(['TS-2 AD+2', 'TS+2 AD+2'])].copy()
t['ts'] = (t.set == 'TS+2 AD+2').astype(int)
print(
    f'(a) bursts TS-2 {int((t.ts == 0).sum())} ({t[t.ts == 0].run.nunique()} runs), TS+2 {int((t.ts == 1).sum())} ({t[t.ts == 1].run.nunique()} runs)'
)
print(pd.crosstab(t.clutter, t.set).to_string())


def strat_diff(d, L, col):
    L = np.asarray(L).astype(float)
    num = den = 0.0
    for cl in ('clear', 'some', 'dense'):
        m = d.clutter.values == cl
        a, c = d[col].values[m & (L == 1)], d[col].values[m & (L == 0)]
        if len(a) and len(c):
            w = m.sum()
            num += w * (a.mean() - c.mean())
            den += w
    return num / den if den else np.nan


def plain(d, L, col):
    L = np.asarray(L).astype(float)
    return d[col].values[L == 1].mean() - d[col].values[L == 0].mean()


def boot_ts(d, fn, nb=4000):
    g = {k: [np.where(d.run.values == r)[0] for r in d[d.ts == k].run.unique()] for k in (0, 1)}
    out = []
    for _ in range(nb):
        ix = np.concatenate([g[k][i] for k in (0, 1) for i in rng.integers(0, len(g[k]), len(g[k]))])
        s = d.iloc[ix]
        out.append(fn(s, s.ts.values))
    out = np.array(out)
    return np.nanquantile(out, 0.025), np.nanquantile(out, 0.975), np.nanstd(out)


t = t.reset_index(drop=True)
print(
    '\n  outcome     TS-2 mean  TS+2 mean   diff (unstratified) [CI] p_run  | clutter-stratified diff [CI] p_run  MDE'
)
for col in ('exc1', 'held1', 'off1', 'n_exc1'):
    m0, m1 = t[t.ts == 0][col].mean(), t[t.ts == 1][col].mean()
    o1 = plain(t, t.ts.values, col)
    lo1, hi1, _ = boot_ts(t, lambda s, L: plain(s, L, col))
    _, p1, tot = perm_runs(t, 'ts', lambda s, L: plain(s, L, col))
    o2 = strat_diff(t, t.ts.values, col)
    lo2, hi2, se2 = boot_ts(t, lambda s, L: strat_diff(s, L, col))
    _, p2, _ = perm_runs(t, 'ts', lambda s, L: strat_diff(s, L, col))
    print(
        f'  {col:9s} {m0:9.3f} {m1:10.3f}   {o1:+.3f} [{lo1:+.3f}, {hi1:+.3f}] {p1:.3f}  | {o2:+.3f} [{lo2:+.3f}, {hi2:+.3f}] {p2:.3f}  {2.8 * se2:.3f}  ({tot} splits)'
    )
print('\n  per clutter stratum (bursts TS-2 / TS+2; mean exc1 /s; held1 /s; off1)')
print(
    t.groupby(['clutter', 'set'])
    .agg(
        bursts=('B', 'size'),
        runs=('run', 'nunique'),
        exc1=('exc1', 'mean'),
        held1=('held1', 'mean'),
        off1=('off1', 'mean'),
    )
    .round(3)
    .to_string()
)
# episode level
ee = e1.merge(t[['B', 'phase', 'ts']], on=['B', 'phase'])
ee['ret1'] = (ee.ret == 'return').astype(float)
for col in ('dur_fr', 'ret1'):
    m0, m1 = ee[ee.ts == 0][col].mean(), ee[ee.ts == 1][col].mean()
    _, p, tot = perm_runs(ee, 'ts', lambda s, L: plain(s, L, col))
    print(
        f'  episodes: {col} TS-2 {m0:.2f} (n {int((ee.ts == 0).sum())}) vs TS+2 {m1:.2f} (n {int((ee.ts == 1).sum())}): {m1 - m0:+.2f}, run permutation p {p:.3f}'
    )
hh = ee[ee.held]
print(
    f'  held episodes: dur TS-2 {hh[hh.ts == 0].dur_fr.mean():.2f} (n {int((hh.ts == 0).sum())}) vs TS+2 {hh[hh.ts == 1].dur_fr.mean():.2f} (n {int((hh.ts == 1).sum())})'
)
print('  per-run exc1 rate (pooled) and held1:')
rr = (
    t.groupby(['run', 'set'])
    .agg(
        bursts=('B', 'size'),
        n_exc1=('n_exc1', 'sum'),
        n_held=('n_held', 'sum'),
        time=('dur_s', 'sum'),
        ground=('scene', lambda v: np.mean(v == 'ground')),
    )
    .reset_index()
)
rr['exc1_rate'] = rr.n_exc1 / rr.time
rr['held_rate'] = rr.n_held / rr.time
print(rr.round(2).to_string(index=False))

# (b) direction
print('\n(b) direction of perched excursions (tool sign of the peak; near = lens in front of the bird)')
ph2 = ph[(ph.cls.isin(['NT', 'JAY']) & (ph.phase == 'perch')) | ((ph.cls == 'TO') & (ph.phase == 'pre'))]
E = ep.merge(ph2[['B', 'phase']], on=['B', 'phase'])
E['near'] = (E.peak < 0).astype(float)
for kind in ('exc1', 'exc05'):
    x = E[E.kind == kind]
    runs = x.run.unique()
    ix = {r: np.where(x.run.values == r)[0] for r in runs}
    bs = [x.near.values[np.concatenate([ix[r] for r in rng.choice(runs, len(runs))])].mean() for _ in range(4000)]
    print(
        f'\n-- {kind}: {len(x)} episodes in {x.B.nunique()} bursts / {len(runs)} runs; near share {x.near.mean():.2f} '
        f'[{np.quantile(bs, 0.025):.2f}, {np.quantile(bs, 0.975):.2f}]'
    )
    for c in ('area', 'watoff', 'clutter', 'scene', 'held', 'set'):
        print(
            x.groupby(c)
            .agg(
                episodes=('B', 'size'),
                bursts=('B', 'nunique'),
                runs=('run', 'nunique'),
                near=('near', 'mean'),
                peak_med=('peak', lambda v: v.abs().median()),
            )
            .round(2)
            .to_string()
        )
    x = x.copy()
    x['spot'] = (x.area == 'Spot AF').astype(int)
    bb = x.groupby('B').agg(run=('run', 'first'), spot=('spot', 'first'), near=('near', 'mean')).reset_index()
    both = bb.groupby('run').spot.transform('nunique') == 2
    dd = bb[both]
    if dd.run.nunique() >= 1 and len(dd) >= 4:
        obs, p = perm_within(
            dd, 'spot', lambda s, L: s.near.values[L == 1].mean() - s.near.values[L == 0].mean(), 'run', 4000
        )
        print(
            f'  Spot - FZ1 near share (burst means), within {dd.run.nunique()} runs holding both ({len(dd)} bursts): {obs:+.2f}, p {p:.3f}'
        )
st = pd.read_csv(OUT + 'start_phases.csv')
so = st[st.o0.abs() >= 1]
print(
    f'\n-- burst-start offsets >= 1 DOF (lens_start.py): {len(so)}; near {int((so.o0 < 0).sum())}, far {int((so.o0 > 0).sum())}; by area:'
)
print(
    so.groupby('area').o0.agg(n='size', near=lambda v: int((v < 0).sum()), far=lambda v: int((v > 0).sum())).to_string()
)
