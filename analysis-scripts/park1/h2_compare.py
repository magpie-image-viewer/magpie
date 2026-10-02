"""H2 contrasts (exploratory). Unit = burst; cluster = run (consecutive bursts with the same TS/AD).
Bursts enter if they have >= 0.2 s of P steps (h2_metrics). Rates are pooled: sum(count) / sum(P-time).
Effect = difference of pooled rates (per s; travel in DOF/s). CIs: 4000 bootstrap resamples, (a) over bursts within
group, (b) over runs within group (not possible for a single-run group). Permutation tests shuffle the group label
over bursts inside strata (distance band, and time block for the TS contrast) or over whole runs (exact).
MDE (80 % power, two-sided 5 %) ~ 2.8 x bootstrap SE.
Usage: python3 h2_compare.py [any] > h2_compare[_any].txt"""

import itertools, sys, numpy as np, pandas as pd
from load import P

SUF = '_any' if len(sys.argv) > 1 and sys.argv[1] == 'any' else ''
rng = np.random.default_rng(7)
NB = 4000
b = pd.read_csv(P + f'an/h2_bursts{SUF}.csv')
b = b[b.P_time >= 0.2].copy()
b['band'] = pd.cut(b.fd_m, [0, 8, 12, 16, 25, 40, 1e4], labels=['<8', '8-12', '12-16', '16-25', '25-40', '>40']).astype(
    str
)
blk = {
    r: k
    for k, rs in enumerate([(1, 2, 3, 4), (5, 6, 7, 8, 9, 10), (11, 12, 13, 14), (15, 16, 17, 18, 19)], 1)
    for r in rs
}
b['block'] = b.run.map(blk)
MET = {
    'rev0.5 /s (primary)': 'P_rev0.5',
    'rev1.0 /s': 'P_rev1.0',
    'zigzag0.25 /s': 'P_zz0.25',
    'zigzag0.5 /s': 'P_zz0.5',
    'travel DOF/s': 'P_travel',
}


def rate(d, c):
    return d[c].sum() / d.P_time.sum() if d.P_time.sum() > 0 else np.nan


def anyrev(d):
    return (d['P_rev0.5'] > 0).mean()


def boot(d, c, by_run):
    if by_run:
        runs = d.run.unique()
        if len(runs) < 2:
            return np.full(NB, np.nan)
        grp = {r: d[d.run == r] for r in runs}
        out = []
        for _ in range(NB):
            s = pd.concat([grp[r] for r in rng.choice(runs, len(runs))])
            out.append(rate(s, c) if c else anyrev(s))
        return np.array(out)
    idx = np.arange(len(d))
    v = d[c].values if c else (d['P_rev0.5'].values > 0).astype(float)
    t = d.P_time.values
    out = []
    for _ in range(NB):
        k = rng.integers(0, len(d), len(d))
        out.append(v[k].sum() / t[k].sum() if c else v[k].mean())
    return np.array(out)


def perm_strat(d, gcol, a, bb, c, strata, n=4000):
    d = d[d[gcol].isin([a, bb])]
    stat = lambda lab: (
        (rate(d[lab == bb], c) - rate(d[lab == a], c))
        if c
        else ((d[lab == bb]['P_rev0.5'] > 0).mean() - (d[lab == a]['P_rev0.5'] > 0).mean())
    )
    lab0 = d[gcol].values
    obs = stat(lab0)
    cnt = 0
    keys = d[strata].astype(str).agg('|'.join, axis=1).values if strata else np.zeros(len(d))
    for _ in range(n):
        lab = lab0.copy()
        for k in np.unique(keys):
            m = keys == k
            lab[m] = rng.permutation(lab[m])
        s = stat(lab)
        cnt += abs(s) >= abs(obs) - 1e-12
    return obs, (cnt + 1) / (n + 1)


def contrast(title, A, Bg, strata=None, by_run=True, gcol='grp'):
    print(f'\n### {title}')
    print(
        f'  A: {len(A)} bursts, {A.run.nunique()} runs, P-time {A.P_time.sum():.1f} s, median fd {A.fd_m.median():.1f} m, '
        f'DOF {A.dof_mm.median():.0f} mm | B: {len(Bg)} bursts, {Bg.run.nunique()} runs, P-time {Bg.P_time.sum():.1f} s, '
        f'median fd {Bg.fd_m.median():.1f} m, DOF {Bg.dof_mm.median():.0f} mm'
    )
    d = pd.concat([A.assign(grp='A'), Bg.assign(grp='B')])
    for name, c in list(MET.items()) + [('share of bursts with >= 1 reversal', None)]:
        ra, rb = (rate(A, c), rate(Bg, c)) if c else (anyrev(A), anyrev(Bg))
        cnt = (
            f' (counts {int(A[c].sum()) if c != "P_travel" else A[c].sum():.0f} vs {int(Bg[c].sum()) if c != "P_travel" else Bg[c].sum():.0f})'
            if c
            else ''
        )
        db = boot(Bg, c, False) - boot(A, c, False)
        s = f'  {name:36s} A {ra:6.2f}  B {rb:6.2f}{cnt}  B-A {rb - ra:+6.2f}  CI bursts [{np.nanquantile(db, 0.025):+.2f}, {np.nanquantile(db, 0.975):+.2f}] MDE {2.8 * np.nanstd(db):.2f}'
        if by_run:
            dr = boot(Bg, c, True) - boot(A, c, True)
            if np.isfinite(dr).any():
                s += f'  CI runs [{np.nanquantile(dr, 0.025):+.2f}, {np.nanquantile(dr, 0.975):+.2f}]'
        if strata is not None:
            obs, p = perm_strat(d, 'grp', 'A', 'B', c, strata)
            s += f'  perm p ({"x".join(strata) if strata else "none"}) {p:.3f}'
        print(s)


print(f'bursts with >= 0.2 s of P steps: {len(b)}')
print(
    b.groupby('set')
    .agg(
        bursts=('B', 'size'),
        runs=('run', 'nunique'),
        Ptime=('P_time', 'sum'),
        rev05=('P_rev0.5', 'sum'),
        rev10=('P_rev1.0', 'sum'),
        zz025=('P_zz0.25', 'sum'),
        zz05=('P_zz0.5', 'sum'),
        travel=('P_travel', 'sum'),
        fd=('fd_m', 'median'),
        dof=('dof_mm', 'median'),
    )
    .round(2)
    .to_string()
)
print('\nper run (rate = rev0.5 per P-second; travel DOF/s):')
rt = b.groupby('run').apply(
    lambda d: pd.Series(
        dict(
            set=d.set.iloc[0],
            bursts=len(d),
            Ptime=d.P_time.sum(),
            rev=d['P_rev0.5'].sum(),
            rate=rate(d, 'P_rev0.5'),
            travel=rate(d, 'P_travel'),
            fd=d.fd_m.median(),
        )
    ),
    include_groups=False,
)
print(rt.round(2).to_string())
t2 = b[b.set == 'TS-2 AD+2']
t0 = b[b.set == 'TS-2 AD+0']
contrast('C1a  TS-2: A/D +2 (A, all runs) vs A/D 0 (B, run 12); strata = distance band', t2, t0, ['band'])
contrast('C1b  TS-2: A/D +2 time neighbours (runs 11, 14, 16) vs A/D 0', t2[t2.run.isin([11, 14, 16])], t0, ['band'])
contrast('C1c  TS-2: A/D +2 run 11 only (just before) vs A/D 0', t2[t2.run == 11], t0, ['band'], by_run=False)
lo, hi = t0.fd_m.min(), t0.fd_m.max()
m2 = t2[(t2.fd_m >= lo) & (t2.fd_m <= hi) & (t2.ext == 'bare')]
contrast(
    f'C1d  TS-2: A/D +2 distance-matched ({lo:.1f}-{hi:.1f} m, bare lens) vs A/D 0; strata = band',
    m2,
    t0[t0.ext == 'bare'],
    ['band'],
)
h = t0.head_px.median()
contrast(
    f'C1e  C1d restricted to bursts with median head box <= 250 px (eye box)',
    m2[m2.head_px <= 250],
    t0[t0.head_px <= 250],
    ['band'],
)
# run-level position of run 12 among TS-2 AD+2 runs with >= 1 s P-time
rr = rt[(rt.set == 'TS-2 AD+2') & (rt.Ptime >= 1)]
r12 = rt.loc[12]
print(
    f'\nrun-level: A/D 0 run 12 rate {r12.rate:.2f}/s, travel {r12.travel:.2f}; TS-2 A/D +2 runs (P-time >= 1 s, n={len(rr)}): '
    f'rates {sorted(rr.rate.round(2).tolist())}, travel {sorted(rr.travel.round(2).tolist())}; '
    f'rank of run 12 rate among {len(rr) + 1}: {int((rr.rate < r12.rate).sum()) + 1} (1 = lowest)'
)
# C2: TS at A/D +2
a2 = b[b.AD == 2] if 'AD' in b else b[b.set.str.endswith('AD+2')]
tsm, tsp, ts0 = b[b.set == 'TS-2 AD+2'], b[b.set == 'TS+2 AD+2'], b[b.set == 'TS+0 AD+2']
contrast('C2a  A/D +2: TS -2 (A) vs TS +2 (B); strata = time block x distance band', tsm, tsp, ['block', 'band'])
contrast(
    'C2b  A/D +2: TS -2 (A) vs TS +2 (B), distance 6-25 m only; strata = block x band',
    tsm[tsm.fd_m.between(6, 25)],
    tsp[tsp.fd_m.between(6, 25)],
    ['block', 'band'],
)
contrast('C2c  A/D +2: TS -2 (A) vs TS 0 (B)', tsm, ts0, ['band'])
# exact run-level permutation, TS-2 vs TS+2 runs (rate per run, weighted by P-time = pooled)
runs_m = sorted(tsm.run.unique())
runs_p = sorted(tsp.run.unique())
allr = runs_m + runs_p
for c in ('P_rev0.5', 'P_travel'):
    obs = rate(tsp, c) - rate(tsm, c)
    cnt = tot = 0
    for pick in itertools.combinations(allr, len(runs_p)):
        Bp = b[b.run.isin(pick)]
        Am = b[b.run.isin([r for r in allr if r not in pick])]
        tot += 1
        cnt += abs(rate(Bp, c) - rate(Am, c)) >= abs(obs) - 1e-12
    print(
        f'exact run-level permutation TS+2 vs TS-2 ({len(runs_p)} vs {len(runs_m)} runs, {tot} splits), {c}: diff {obs:+.2f}, p = {cnt / tot:.3f}'
    )
b.to_csv(P + f'an/h2_bursts_used{SUF}.csv', index=False)

# moving (M) stretches: descriptive pooled rates per setting, all bursts with >= 0.1 s of M steps
bm = pd.read_csv(P + f'an/h2_bursts{SUF}.csv')
bm = bm[bm.M_time >= 0.1]
print(f'\nM (moving-box) stretches: {len(bm)} bursts with >= 0.1 s of M steps')
for s_, d in bm.groupby('set'):
    t = d.M_time.sum()
    if t <= 0:
        continue
    v = d['M_rev0.5'].values
    tt = d.M_time.values
    bs = [v[k].sum() / tt[k].sum() for k in (rng.integers(0, len(d), len(d)) for _ in range(NB))]
    print(
        f'  {s_}: {len(d)} bursts, M-time {t:.1f} s, rev0.5 {int(v.sum())} -> {v.sum() / t:.2f}/s [{np.quantile(bs, 0.025):.2f}, {np.quantile(bs, 0.975):.2f}], '
        f'zigzag0.25 {int(d["M_zz0.25"].sum())} -> {d["M_zz0.25"].sum() / t:.2f}/s, travel {d.M_travel.sum() / t:.2f} DOF/s'
    )
