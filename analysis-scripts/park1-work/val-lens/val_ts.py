"""TS -2 vs +2 (A/D +2) on perched excursions: own re-derivation, exact run permutation, plus
(a) scene-stratified (ground vs other) instead of clutter-stratified, (b) nojay (drop the WAT-off jay bursts),
(c) run-level mean of per-run rates (each run weighted equally) as an alternative statistic, (d) per-run table.
Usage: python3 val_ts.py > val_ts.txt"""

import warnings

warnings.filterwarnings("ignore")
import numpy as np, pandas as pd
from val_load import V
from val_stats import perm_runs_exact, boot_runs

ph = pd.read_csv(V + 'val_phases.csv')
ph = ph[(ph.n_fd >= 3)]
d0 = ph[(ph.phase == 'perch') & (ph.ad == 2) & ph.ts.isin([-2, 2])].copy()
d0['lab'] = d0.ts.astype(int)
d0['ground'] = (d0.scene == 'ground').astype(int)


def rate(x):
    return x.n_exc1.sum() / x.dur_s.sum()


def diff_pooled(x, L):
    a, b = x[L == 2], x[L == -2]
    return rate(a) - rate(b)


def diff_strat(col):
    def f(x, L):
        out = []
        w = []
        for s, xs in x.groupby(col):
            Ls = L[x[col].values == s] if False else L[(x[col] == s).values]
            a, b = xs[Ls == 2], xs[Ls == -2]
            if len(a) and len(b) and a.dur_s.sum() > 0 and b.dur_s.sum() > 0:
                out.append(rate(a) - rate(b))
                w.append(xs.dur_s.sum())
        return np.average(out, weights=w) if out else np.nan

    return f


def diff_runmean(x, L):
    r = x.assign(L=L).groupby('run').apply(lambda y: pd.Series({'r': y.n_exc1.sum() / y.dur_s.sum(), 'L': y.L.iloc[0]}))
    return r[r.L == 2].r.mean() - r[r.L == -2].r.mean()


def share(x, L):
    return x[L == 2].off1.mean() - x[L == -2].off1.mean()


for name, d in (('main NT+JAY', d0), ('nojay', d0[~d0.jay])):
    print(
        f'== {name}: TS-2 {int((d.lab == -2).sum())} phases in {d[d.lab == -2].run.nunique()} runs, TS+2 '
        f'{int((d.lab == 2).sum())} in {d[d.lab == 2].run.nunique()} runs'
    )
    print(f'   rate TS-2 {rate(d[d.lab == -2]):.3f}/s TS+2 {rate(d[d.lab == 2]):.3f}/s')
    for sname, st in (
        ('pooled', diff_pooled),
        ('clutter-strat', diff_strat('clutter')),
        ('scene(ground)-strat', diff_strat('ground')),
        ('run-mean', diff_runmean),
        ('share off1', share),
    ):
        obs, p, n = perm_runs_exact(d, 'lab', st)
        print(f'   {sname:22s} diff {obs:+.3f}  exact run-perm p {p:.3f} ({n} splits)')
    # CI and MDE: bootstrap runs within arm
    bs = []
    rng = np.random.default_rng(5)
    ra = {k: [g for _, g in d[d.lab == k].groupby('run')] for k in (-2, 2)}
    for _ in range(3000):
        a = pd.concat([ra[2][i] for i in rng.integers(0, len(ra[2]), len(ra[2]))])
        b = pd.concat([ra[-2][i] for i in rng.integers(0, len(ra[-2]), len(ra[-2]))])
        bs.append(rate(a) - rate(b))
    bs = np.array(bs)
    print(
        f'   pooled diff CI [{np.quantile(bs, 0.025):+.3f},{np.quantile(bs, 0.975):+.3f}], MDE (2.8 SE) {2.8 * bs.std():.3f}/s'
    )
    print(
        '   ground share of lens time: TS-2 %.2f  TS+2 %.2f'
        % (
            d[(d.lab == -2) & (d.ground == 1)].dur_s.sum() / d[d.lab == -2].dur_s.sum(),
            d[(d.lab == 2) & (d.ground == 1)].dur_s.sum() / d[d.lab == 2].dur_s.sum(),
        )
    )
    for g in (1, 0):
        x = d[d.ground == g]
        print(
            f'   scene {"ground" if g else "other "}: TS-2 {rate(x[x.lab == -2]):.3f}/s ({x[x.lab == -2].run.nunique()} runs, '
            f'{x[x.lab == -2].dur_s.sum():.1f} s)  TS+2 {rate(x[x.lab == 2]):.3f}/s ({x[x.lab == 2].run.nunique()} runs, {x[x.lab == 2].dur_s.sum():.1f} s)'
        )
print('\n== per run (main)')
t = d0.groupby('run').agg(
    ts=('lab', 'first'),
    phases=('B', 'size'),
    lens_s=('dur_s', 'sum'),
    exc=('n_exc1', 'sum'),
    ground=('ground', 'mean'),
    dof=('dof_mm', 'median'),
    ref_m=('ref_m', 'median'),
)
t['rate'] = t.exc / t.lens_s
print(t.round(2).to_string())
# restrict to ground scenes and matched distance 8-16 m
x = d0[(d0.ground == 1) & d0.ref_m.between(8, 16)]
print(
    f'\n== ground, 8-16 m: TS-2 {rate(x[x.lab == -2]):.3f}/s ({x[x.lab == -2].run.nunique()} runs) TS+2 {rate(x[x.lab == 2]):.3f}/s '
    f'({x[x.lab == 2].run.nunique()} runs)'
)
if x.groupby('lab').run.nunique().min() >= 2:
    obs, p, n = perm_runs_exact(x, 'lab', diff_pooled)
    print(f'   diff {obs:+.3f} exact p {p:.3f} ({n})')

# --- analyst's statistic (mean over bursts of per-burst rate), stratified by scene instead of clutter
print('\n== mean-of-bursts exc1 rate, stratified by scene (ground / other), weights = bursts in stratum')
d0['exc1'] = d0.n_exc1 / d0.dur_s


def strat_mean(col, scol):
    def f(x, L):
        num = den = 0.0
        for s in x[scol].unique():
            m = (x[scol] == s).values
            a, c = x[col].values[m & (L == 2)], x[col].values[m & (L == -2)]
            if len(a) and len(c):
                w = m.sum()
                num += w * (a.mean() - c.mean())
                den += w
        return num / den if den else np.nan

    return f


for scol in ('clutter', 'ground', 'scene'):
    for col in ('exc1', 'off1'):
        st = strat_mean(col, scol)
        obs, p, n = perm_runs_exact(d0, 'lab', st)
        rng = np.random.default_rng(9)
        ra = {k: [g for _, g in d0[d0.lab == k].groupby('run')] for k in (-2, 2)}
        bs = []
        for _ in range(3000):
            s = pd.concat([ra[k][i] for k in (-2, 2) for i in rng.integers(0, len(ra[k]), len(ra[k]))])
            bs.append(st(s, s.lab.values))
        bs = np.array(bs)
        print(
            f'   strat {scol:8s} {col}: diff {obs:+.3f} [{np.nanquantile(bs, 0.025):+.3f},{np.nanquantile(bs, 0.975):+.3f}] exact p {p:.3f}  MDE {2.8 * np.nanstd(bs):.3f}'
        )
print(pd.crosstab(d0.scene, d0.lab).to_string())
