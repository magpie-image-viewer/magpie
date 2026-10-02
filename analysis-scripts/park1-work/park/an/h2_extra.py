"""H2 extras: reversal amplitude by setting; lens excursion inside P stretches (range of fd2 over each run of
consecutive P frames, in DOF); share of bursts with a P excursion >= 2 DOF ('pull through focus with the box on
the head'). Uses h2_frames.pkl / h2_reversals.csv (head-box variant) and bursts with >= 0.2 s P-time.
Usage: python3 h2_extra.py"""

import numpy as np, pandas as pd
from load import P

rng = np.random.default_rng(3)
fr = pd.read_pickle(P + 'an/h2_frames.pkl')
rv = pd.read_csv(P + 'an/h2_reversals.csv')
bu = pd.read_csv(P + 'an/h2_bursts.csv')
bu = bu[bu.P_time >= 0.2]
r = rv[(rv.REV == 0.5) & (rv.state == 'P')].merge(bu[['B', 'set']], on='B')
print('P reversals >= 0.5 DOF: amplitude (min of the two swings)')
print(
    r.groupby('set')
    .agg(
        n=('B', 'size'),
        bursts=('B', 'nunique'),
        amp_dof_med=('amp_dof', 'median'),
        amp_mm_med=('amp_mm', 'median'),
        amp_mm_max=('amp_mm', 'max'),
    )
    .round(2)
    .to_string()
)
print(
    f'all: n={len(r)}, median {r.amp_dof.median():.2f} DOF = {r.amp_mm.median():.0f} mm, IQR {r.amp_mm.quantile(0.25):.0f}-{r.amp_mm.quantile(0.75):.0f} mm'
)
ok = fr.elig & fr.step_ok & fr.stepP
fr['pr'] = (~ok).cumsum()
x = fr[ok | (fr.elig & ok.shift(-1).fillna(False).astype(bool))]
ex = []
for (B, pr), g in fr[fr.elig].groupby(['B', 'pr']):
    g = g[g.step_ok & g.stepP | g.index.isin([g.index[0]])]
    if len(g) < 4:
        continue
    ex.append(
        dict(B=B, n=len(g), range_dof=(g.fd2.max() - g.fd2.min()) / g.dof2.median(), range_mm=g.fd2.max() - g.fd2.min())
    )
ex = pd.DataFrame(ex)
m = (
    ex.groupby('B')
    .agg(maxrange=('range_dof', 'max'), maxmm=('range_mm', 'max'))
    .reset_index()
    .merge(bu[['B', 'set', 'run', 'fd_m']], on='B')
)
print('\nlens range inside P stretches (>= 4 frames), per burst max, DOF units:')
print(m.groupby('set').maxrange.describe()[['count', '25%', '50%', '75%', 'max']].round(2).to_string())
m['pull2'] = m.maxrange >= 2
out = m.groupby('set').pull2.agg(['sum', 'size', 'mean']).round(2)
print('\nbursts with a P-stretch lens range >= 2 DOF (pull through focus with a still head box):')
print(out.to_string())
for a, b in (('TS-2 AD+2', 'TS+2 AD+2'), ('TS-2 AD+2', 'TS-2 AD+0')):
    A, Bq = m[m.set == a].pull2.values.astype(float), m[m.set == b].pull2.values.astype(float)
    d = [Bq[rng.integers(0, len(Bq), len(Bq))].mean() - A[rng.integers(0, len(A), len(A))].mean() for _ in range(4000)]
    print(f'  {b} - {a}: {Bq.mean() - A.mean():+.2f} [{np.quantile(d, 0.025):+.2f}, {np.quantile(d, 0.975):+.2f}]')
print('\nlargest P-stretch ranges:')
print(m.sort_values('maxrange', ascending=False).head(10).round(2).to_string(index=False))
