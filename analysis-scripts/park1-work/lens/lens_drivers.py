"""What drives the lens behaviour on perched birds. Unit = burst (NT + the 2 JAY bursts, one 'perch' phase each;
sensitivities: without JAY; NT + TO pre phases). Outcomes per burst (lens_metrics.py):
  off1 (PRIMARY, fixed before this script was run): share of lens frames >= 1 DOF from the burst median;
  secondary: exc1 = excursion episodes /s, held1 = episodes with the box held on the bird /s, rev05 = reversals >= 0.5
  DOF /s, travel (DOF/s), sd (DOF).
Covariates: clutter dense vs clear / some vs clear (blind raters), scene ground vs rest (raters), log lens distance,
  head-box frame share >= 0.5, log median box px, log ISO, MeasuredEV, dark vs light tone, 1.4x extender, focal length
  < 500 mm, AF area Spot vs Flexible Zone 1, TS +2 vs -2 (A/D +2), A/D 0 vs +2 (TS -2).
Binary covariates: difference of means (level 1 - level 0), 95 % CI by bootstrap over runs, p by permutation of the
  covariate within runs (only runs holding both levels inform it); runs informative listed. TS: run-level permutation
  (the setting is constant per run). Continuous covariates: Spearman rho, run-bootstrap CI, within-run permutation p.
Multiplicity: Holm over the covariates for the primary outcome. Multivariable: quasi-binomial logistic regression of the
  off-frame counts (IRLS) on dense clutter, ground scene, log distance, head share, log ISO, Spot; odds ratios with
  run-bootstrap CIs (reported only as a check of the univariate picture).
Usage: python3 lens_drivers.py [nojay] [withpre] > drivers[_...].txt"""

import sys
import numpy as np, pandas as pd
from lens_load import OUT
from lens_stats import boot, perm_within, perm_runs, holm, rng

NOJ = 'nojay' in sys.argv
PRE = 'withpre' in sys.argv
ph = pd.read_csv(OUT + 'phases.csv')
ep = pd.read_csv(OUT + 'episodes.csv')
keep = ph.cls.isin(['NT'] + ([] if NOJ else ['JAY'])) & (ph.phase == 'perch')
if PRE:
    keep |= (ph.cls == 'TO') & (ph.phase == 'pre')
b = ph[keep & (ph.n_fd >= 3)].copy()
e1 = ep[ep.kind == 'exc1']
cnt = e1.groupby(['B', 'phase']).agg(n_held=('held', 'sum')).reset_index()
b = b.merge(cnt, on=['B', 'phase'], how='left').fillna({'n_held': 0})
b['exc1'] = b.n_exc1 / b.dur_s
b['held1'] = b.n_held / b.dur_s
b['rev05r'] = b.n_rev05 / b.dur_s
b['dense'] = np.where(b.clutter == 'dense', 1, np.where(b.clutter == 'clear', 0, np.nan))
b['some'] = np.where(b.clutter == 'some', 1, np.where(b.clutter == 'clear', 0, np.nan))
b['ground'] = (b.scene == 'ground').astype(float)
b['logd'] = np.log(b.ref_m)
b['headb'] = (b['head'] >= 0.5).astype(float)
b['logpx'] = np.log(b.box_px)
b['logiso'] = np.log(b.iso)
b['dark'] = np.where(b.tone == 'dark', 1, np.where(b.tone == 'light', 0, np.nan))
b['ext14'] = (b.ext == '1.4x').astype(float)
b['wide'] = (b.fl < 490).astype(float)
b['spot'] = (b.area == 'Spot AF').astype(float)
b['ts'] = np.where(b.set == 'TS+2 AD+2', 1, np.where(b.set == 'TS-2 AD+2', 0, np.nan))
b['ad0'] = np.where(b.set == 'TS-2 AD+0', 1, np.where(b.set == 'TS-2 AD+2', 0, np.nan))
print(f'bursts {len(b)} ({b.cls.value_counts().to_dict()}), runs {b.run.nunique()}; lens time {b.dur_s.sum():.1f} s')
OUTC = ['off1', 'exc1', 'held1', 'rev05r', 'travel', 'sd']
BIN = ['dense', 'some', 'ground', 'headb', 'dark', 'ext14', 'wide', 'spot', 'ts', 'ad0']
CON = ['logd', 'logpx', 'logiso', 'mev']
LBL = dict(
    dense='clutter dense vs clear',
    some='clutter some vs clear',
    ground='scene ground vs other',
    headb='head box share >= 0.5',
    dark='dark vs light bird',
    ext14='1.4x extender',
    wide='focal < 500 mm',
    spot='Spot vs FZ1',
    ts='TS +2 vs -2 (A/D +2)',
    ad0='A/D 0 vs +2 (TS -2)',
    logd='log distance',
    logpx='log box px',
    logiso='log ISO',
    mev='MeasuredEV',
)


def spear(x, y):
    m = np.isfinite(x) & np.isfinite(y)
    if m.sum() < 6:
        return np.nan
    rx, ry = pd.Series(x[m]).rank().values, pd.Series(y[m]).rank().values
    return np.corrcoef(rx, ry)[0, 1]


rows = []
for out in OUTC:
    for c in BIN + CON:
        d = b[b[c].notna() & b[out].notna()]
        if c in BIN:
            if d[c].nunique() < 2:
                continue
            fn = lambda dd, L=None, c=c: (
                np.mean(dd[out].values[(dd[c].values if L is None else L) == 1])
                - np.mean(dd[out].values[(dd[c].values if L is None else L) == 0])
            )
            obs = fn(d)
            lo, hi, se = boot(d, lambda dd: fn(dd), 'run', 1000)
            if c in ('ts', 'ad0'):
                if d.groupby('run')[c].nunique().max() > 1 or d.run[d[c] == 1].nunique() < 2:
                    p, inf = np.nan, 'run-level: n/a (one run)' if d.run[d[c] == 1].nunique() < 2 else 'mixed'
                else:
                    _, p, tot = perm_runs(d, c, lambda dd, L: fn(dd, L), 5000)
                    inf = f'runs {d.run[d[c] == 1].nunique()} vs {d.run[d[c] == 0].nunique()} (run permutation, {tot})'
            else:
                both = d.groupby('run')[c].transform('nunique') == 2
                dd = d[both]
                if len(dd) and dd.run.nunique() >= 2:
                    _, p = perm_within(dd, c, lambda x, L: fn(x, L), 'run', 2000)
                else:
                    p = np.nan
                inf = f'{dd.run.nunique()} runs hold both ({len(dd)} bursts)'
            rows.append(
                dict(
                    outcome=out,
                    covariate=LBL[c],
                    n1=int((d[c] == 1).sum()),
                    n0=int((d[c] == 0).sum()),
                    effect=obs,
                    lo=lo,
                    hi=hi,
                    mde=2.8 * se,
                    p=p,
                    informative=inf,
                )
            )
        else:
            fn = lambda dd, L=None, c=c: spear((dd[c].values if L is None else L).astype(float), dd[out].values)
            obs = fn(d)
            lo, hi, se = boot(d, lambda dd: fn(dd), 'run', 1000)
            _, p = perm_within(d, c, lambda x, L: fn(x, L), 'run', 2000)
            rows.append(
                dict(
                    outcome=out,
                    covariate=LBL[c] + ' (Spearman)',
                    n1=len(d),
                    n0=np.nan,
                    effect=obs,
                    lo=lo,
                    hi=hi,
                    mde=2.8 * se,
                    p=p,
                    informative='within-run permutation',
                )
            )
R = pd.DataFrame(rows)
for out in OUTC:
    r = R[R.outcome == out].copy()
    ok = r.p.notna()
    r.loc[ok, 'p_holm'] = holm(r.p[ok].values)
    R.loc[r.index, 'p_holm'] = r.p_holm
pd.set_option('display.width', 250)
for out in OUTC:
    base = b[out].mean()
    print(
        f'\n== outcome {out} (mean over bursts {base:.3f}); effect = level 1 - level 0 (binary) or Spearman rho; '
        f'CI = run bootstrap; p = within-run (or run-level) permutation; Holm over the covariates of this outcome'
    )
    print(R[R.outcome == out].drop(columns='outcome').round(3).to_string(index=False))
R.to_csv(OUT + 'drivers' + ('_nojay' if NOJ else '') + ('_withpre' if PRE else '') + '.csv', index=False)


# multivariable quasi-binomial logistic on off-frame counts
def logit_fit(X, y, n, it=60):
    beta = np.zeros(X.shape[1])
    for _ in range(it):
        eta = X @ beta
        p = 1 / (1 + np.exp(-eta))
        W = n * p * (1 - p) + 1e-9
        z = eta + (y - n * p) / W
        A = X.T @ (W[:, None] * X) + 1e-6 * np.eye(X.shape[1])
        nb = np.linalg.solve(A, X.T @ (W * z))
        if np.max(np.abs(nb - beta)) < 1e-8:
            return nb
        beta = nb
    return beta


cols = ['dense', 'ground', 'logd', 'headb', 'logiso', 'spot']
d = b.copy()
d['dense'] = (d.clutter == 'dense').astype(float)
d = d.dropna(subset=cols + ['off1'])
d['k'] = np.round(d.off1 * d.n_fd)
d['nn'] = d.n_fd
X = np.c_[np.ones(len(d)), d[cols].values]
beta = logit_fit(X, d.k.values, d.nn.values)
runs = d.run.unique()
bs = []
ix = {r: np.where(d.run.values == r)[0] for r in runs}
for _ in range(1000):
    pick = np.concatenate([ix[r] for r in rng.choice(runs, len(runs))])
    s = d.iloc[pick]
    if s.k.sum() < 5:
        continue
    bs.append(logit_fit(np.c_[np.ones(len(s)), s[cols].values], s.k.values, s.nn.values))
bs = np.array(bs)
print(
    f'\n== multivariable quasi-binomial logistic of off-frames (|o| >= 1 DOF): {len(d)} bursts, {int(d.k.sum())} off frames of '
    f'{int(d.nn.sum())}; odds ratio [run-bootstrap 95 % CI, {len(bs)} resamples]'
)
for i, c in enumerate(cols):
    print(
        f'  {c:7s} OR {np.exp(beta[i + 1]):.2f} [{np.exp(np.nanquantile(bs[:, i + 1], 0.025)):.2f}, {np.exp(np.nanquantile(bs[:, i + 1], 0.975)):.2f}]'
    )
# outcome by clutter / scene / distance band (descriptive)
b['band'] = pd.cut(b.ref_m, [0, 8, 12, 16, 25, 40, 1e3])
for c in ('clutter', 'scene', 'band', 'tone', 'area', 'set'):
    print(f'\n-- by {c}')
    print(
        b.groupby(c, observed=True)
        .agg(
            bursts=('B', 'size'),
            runs=('run', 'nunique'),
            off1=('off1', 'mean'),
            off05=('off05', 'mean'),
            exc1=('n_exc1', lambda v: v.sum()),
            held=('n_held', 'sum'),
            time=('dur_s', 'sum'),
            rev05=('n_rev05', 'sum'),
            sd=('sd', 'median'),
            dof_mm=('dof_mm', 'median'),
        )
        .assign(exc1_rate=lambda t: t.exc1 / t.time, rev05_rate=lambda t: t.rev05 / t.time)
        .round(3)
        .to_string()
    )
