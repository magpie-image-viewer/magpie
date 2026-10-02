"""Burst-start convergence (lens_metrics.py columns o0, otag0, otag1, conv_j, start_off; frames_lens.pkl o_late).
Question: do the first (pre-capture) frames start off focus and converge? Per phase starting at j = 0 (NT / JAY perch,
TO pre with >= 3 lens frames at j >= 4). ref_late = median lens distance of frames j >= 4 of that phase.
  profile: median and 90th percentile of |o_late| by frame index j = 0..15 (NT; TO pre up to t0 - 1), and the share of
           frames with |o_late| >= 0.5 / >= 1, with a run-bootstrap CI for j = 0 vs the mean of j = 6..12 (NT).
  also the lens at images -2 / -1 (raw tag of frames 0 / 1: otag0 / otag1), box state at j = 0..3, es_rel at j = 0..3
  relative to later frames (image evidence), and the bursts that start >= 1 DOF off with their convergence frame.
  AF area (Spot vs Flexible Zone 1): WAT on -> should matter for first acquisition only: start_off / |o0| by area, overall
  and within the runs holding both areas (permutation within run).
Usage: python3 lens_start.py > start.txt"""

import numpy as np, pandas as pd
from lens_load import OUT
from lens_stats import boot, perm_within

ph = pd.read_csv(OUT + 'phases.csv')
fr = pd.read_pickle(OUT + 'frames_lens.pkl')
ph = ph[ph.o0.notna()].copy()
ph['grp'] = np.where(ph.cls == 'TO', 'TO-pre', ph.cls)
print('== phases with a start estimate:', ph.grp.value_counts().to_dict())
for g in ('NT', 'TO-pre'):
    d = ph[ph.grp == g]
    print(f'\n-- {g}: n {len(d)}, runs {d.run.nunique()}')
    for c in ('o0', 'otag1', 'otag0'):
        a = d[c].abs()
        print(
            f'  |{c}| median {a.median():.2f}, p90 {a.quantile(0.9):.2f}; share >= 0.5 {np.mean(a >= 0.5):.2f}, >= 1 {np.mean(a >= 1):.2f}, '
            f'>= 2 {np.mean(a >= 2):.2f}; sign (+ = behind) of those >= 1: near {int((d[c][a >= 1] < 0).sum())}, far {int((d[c][a >= 1] > 0).sum())}'
        )
    fn = lambda x: np.mean(x.o0.abs() >= 1)
    lo, hi, _ = boot(d, fn, 'run', 2000)
    print(
        f'  start >= 1 DOF off: {fn(d):.2f} [{lo:.2f}, {hi:.2f}] (run bootstrap); conv_j among those: '
        f'{d[d.start_off].conv_j.describe()[["count", "50%", "max"]].to_dict()}, never converged {int(d[d.start_off].conv_j.isna().sum())}'
    )
    print(f'  conv_j (all): {d.conv_j.value_counts().sort_index().to_dict()}')
    print(f'  box at frame 0: {d.box0.value_counts().to_dict()}')

# profile by frame index
f = fr[fr.o_late.notna()].copy()
f['grp'] = np.where(f.cls == 'TO', 'TO-pre', f.cls)
f['a'] = f.o_late.abs()
print('\n== profile |o_late| by frame index j (DOF): median / p90 / share >= 0.5 / share >= 1 / n')
for g in ('NT', 'TO-pre'):
    x = f[(f.grp == g) & (f.j <= 15)]
    t = x.groupby('j').a.agg(
        med='median',
        p90=lambda v: v.quantile(0.9),
        ge05=lambda v: np.mean(v >= 0.5),
        ge1=lambda v: np.mean(v >= 1),
        n='size',
    )
    print(f'-- {g}')
    print(t.round(2).T.to_string())
x = f[(f.grp == 'NT')].copy()
x['early'] = x.j == 0
d = x[(x.j == 0) | x.j.between(6, 12)]


def diff(dd):
    return np.mean(dd[dd.j == 0].a >= 1) - np.mean(dd[dd.j.between(6, 12)].a >= 1)


lo, hi, _ = boot(d, diff, 'run', 2000)
print(f'\nNT: share >= 1 DOF off at j = 0 minus j = 6..12: {diff(d):+.3f} [{lo:+.3f}, {hi:+.3f}]')


def diff05(dd):
    return np.mean(dd[dd.j == 0].a >= 0.5) - np.mean(dd[dd.j.between(6, 12)].a >= 0.5)


lo, hi, _ = boot(d, diff05, 'run', 2000)
print(f'NT: share >= 0.5 DOF off at j = 0 minus j = 6..12: {diff05(d):+.3f} [{lo:+.3f}, {hi:+.3f}]')

# box state and es_rel by j (NT + TO-pre)
allf = fr[fr.cls.isin(['NT', 'JAY']) | ((fr.cls == 'TO') & (fr.phase == 'pre'))]
print('\n== box state by frame index (NT + JAY + TO pre): share lost / head / body')
print(allf[allf.j <= 12].groupby('j').kind.value_counts(normalize=True).unstack().round(2).T.to_string())
# es_rel early vs later within burst
e = allf[allf.single & allf.es_rel.notna()]
m = (
    e.groupby('B')
    .apply(
        lambda v: pd.Series(
            dict(e0=v[v.j <= 1].es_rel.mean(), eL=v[v.j.between(4, 12)].es_rel.mean(), run=v.run.iloc[0])
        ),
        include_groups=False,
    )
    .dropna()
)
m['d'] = m.e0 - m.eL
lo, hi, _ = boot(m.reset_index(), lambda v: v.d.mean(), 'run', 2000)
print(
    f'\nes_rel(j <= 1) - es_rel(j 4..12), single box, per burst: mean {m.d.mean():+.3f} [{lo:+.3f}, {hi:+.3f}], n {len(m)}'
)
so = ph[ph.start_off]
s2 = so.merge(m[['d']], left_on='B', right_index=True, how='left')
print(
    f'   in bursts starting >= 1 DOF off: {s2.d.mean():+.3f} (n {s2.d.notna().sum()}); in the rest: '
    f'{m.loc[~m.index.isin(so.B)].d.mean():+.3f}'
)
print('\n== bursts starting >= 1 DOF off')
print(
    so[
        [
            'B',
            'grp',
            'run',
            'set',
            'area',
            'species',
            'scene',
            'clutter',
            'fd_m',
            'dof_mm',
            'otag0',
            'otag1',
            'o0',
            'conv_j',
            'box0',
        ]
    ]
    .round(2)
    .to_string(index=False)
)

# AF area and start
print('\n== AF area: start_off and |o0| (NT + TO pre)')
ph['spot'] = (ph.area == 'Spot AF').astype(int)
ph['a0'] = ph.o0.abs()
print(
    ph.groupby('area')
    .agg(
        n=('B', 'size'),
        runs=('run', 'nunique'),
        start_off=('start_off', 'mean'),
        a0_med=('a0', 'median'),
        conv_med=('conv_j', 'median'),
    )
    .round(3)
    .to_string()
)
both = ph.groupby('run').spot.transform('nunique') == 2
d = ph[both]
fn = lambda dd, L: np.mean(dd.start_off.values[L == 1]) - np.mean(dd.start_off.values[L == 0])
obs, p = perm_within(d, 'spot', fn, 'run', 4000)
print(
    f'within runs holding both areas ({d.run.nunique()} runs, {len(d)} phases): start_off Spot - FZ1 {obs:+.3f}, perm p {p:.3f}'
)
fn2 = lambda dd, L: np.median(dd.a0.values[L == 1]) - np.median(dd.a0.values[L == 0])
obs, p = perm_within(d, 'spot', fn2, 'run', 4000)
print(f'   median |o0| Spot - FZ1 {obs:+.3f}, perm p {p:.3f}')
ph.to_csv(OUT + 'start_phases.csv', index=False)
