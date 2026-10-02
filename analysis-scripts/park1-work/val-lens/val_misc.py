"""Remaining §0 numbers, own code: box-class events, lens speed, lens range in perched phases, direction (near share),
drivers (dark, clutter, MeasuredEV), scaling of excursion peaks with distance.
Usage: python3 val_misc.py > val_misc.txt"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import warnings

warnings.filterwarnings('ignore')
import numpy as np, pandas as pd
from val_load import V
from val_stats import boot_runs, perm_within, spearman

f = pd.read_pickle(V + 'val_frames.pkl')
ph = pd.read_csv(V + 'val_phases.csv')
ph = ph[ph.n_fd >= 3].copy()
ep = pd.read_csv(V + 'val_episodes.csv')
perch = f[f.phase.isin(['perch', 'pre']) & f.o.notna()].copy()

# ---- (1) box events: head->body, body->head, jump; response = max |o(j+k) - o(j-1)|, k=0..6 (same segment, lens frames)
print('== (1) box events (perched phases: perch + pre)')
rows = []
for (B, p), d in f[f.phase.isin(['perch', 'pre'])].groupby(['B', 'phase']):
    d = d.sort_values('j').reset_index(drop=True)
    kind = d.kind.values
    o = d.o.values
    seg = d.seg.values
    jump = d.jump.fillna(0).values
    for i in range(1, len(d)):
        if seg[i] != seg[i - 1] or not np.isfinite(o[i - 1]):
            continue
        ev = None
        if kind[i - 1] == 'head' and kind[i] == 'body':
            ev = 'h2b'
        elif kind[i - 1] == 'body' and kind[i] == 'head':
            ev = 'b2h'
        elif kind[i] in ('head', 'body') and kind[i - 1] == kind[i] and jump[i] == 1:
            ev = 'jump'
        win = [k for k in range(i, min(i + 7, len(d))) if seg[k] == seg[i] and np.isfinite(o[k])]
        if len(win) < 4:
            continue
        resp = np.max(np.abs(o[win] - o[i - 1]))
        near_ev = False
        for k in range(max(1, i - 2), min(len(d), i + 3)):
            if kind[k] != kind[k - 1] or jump[k] == 1:
                near_ev = True
        if ev is None and not near_ev and kind[i] in ('head', 'body'):
            ev = 'ctrl'
        if ev:
            rows.append(dict(B=B, phase=p, run=d.run.iloc[0], ev=ev, resp=resp, big=resp >= 1))
E = pd.DataFrame(rows)
print(
    E.groupby('ev')
    .agg(n=('resp', 'size'), bursts=('B', 'nunique'), med=('resp', 'median'), big=('big', 'mean'))
    .round(3)
    .to_string()
)
ctrl = E[E.ev == 'ctrl'].groupby(['B', 'phase']).agg(c=('resp', 'mean'), cb=('big', 'mean'))
for ev in ('h2b', 'b2h', 'jump'):
    x = (
        E[E.ev == ev]
        .groupby(['B', 'phase'])
        .agg(e=('resp', 'mean'), eb=('big', 'mean'), run=('run', 'first'))
        .join(ctrl, how='inner')
    )
    x['d'] = x.e - x.c
    x['db'] = x.eb - x.cb
    x = x.reset_index()
    lo, hi, _ = boot_runs(x, lambda z: z.d.mean(), 3000)
    lo2, hi2, _ = boot_runs(x, lambda z: z.db.mean(), 3000)
    print(
        f'  {ev}: bursts {len(x)} event-control max|move| {x.d.mean():+.3f} [{lo:+.3f},{hi:+.3f}] DOF; share>=1 {x.db.mean():+.3f} [{lo2:+.3f},{hi2:+.3f}]'
    )

# ---- (2) lens speed: one-frame steps between consecutive lens frames (same segment), in DOF (local) and dioptre/s
print('\n== (2) lens speed')
g = f[f.fd2.notna()].sort_values(['seg', 'j']).copy()
g['nfd'] = g.groupby('seg').fd2.shift(-1)
g['nj'] = g.groupby('seg').j.shift(-1)
g['nts'] = g.groupby('seg').ts.shift(-1)
g = g[(g.nj == g.j + 1)]
g['dmm'] = (g.nfd - g.fd2).abs()
g['dD_s'] = (1000 / g.fd2 - 1000 / g.nfd).abs() / (g.nts - g.ts)
g['dDOF'] = g.dmm / g.dof
for lab, sel in (
    ('all', g.index == g.index),
    ('perched NT/JAY/pre', g.phase.isin(['perch', 'pre'])),
    ('post', g.phase == 'post'),
):
    x = g[sel]
    i = x.dDOF.idxmax()
    k = x.dD_s.idxmax()
    print(
        f'  {lab}: steps {len(x)}; max step {x.dDOF.max():.1f} local DOF ({x.loc[i, "dmm"]:.0f} mm at {x.loc[i, "fd2"] / 1000:.1f} m, B{x.loc[i, "B"]}); '
        f'max {x.dD_s.max():.3f} D/s (B{x.loc[k, "B"]}, {x.loc[k, "dmm"]:.0f} mm at {x.loc[k, "fd2"] / 1000:.1f} m); p99 {x.dD_s.quantile(0.99):.3f} D/s'
    )
print('  steps >= 4 local DOF:', int((g.dDOF >= 4).sum()), ' by phase:', g[g.dDOF >= 4].phase.value_counts().to_dict())

# ---- (3) lens range in perched phases relative to the phase median
print('\n== (3) lens range (perched phases perch + pre)')
pp = f[f.phase.isin(['perch', 'pre']) & f.fd2.notna() & f.ref.notna()]
r = pp.fd2 / pp.ref
print(
    f'  fd2 / phase median: min {r.min():.3f} max {r.max():.3f}; lens min {pp.fd2.min() / 1000:.2f} m max {pp.fd2.max() / 1000:.1f} m; '
    f'phases {pp.groupby(["B", "phase"]).ngroups}; phases reaching |o| >= 3: {int((pp.assign(a=np.abs(pp.o)).groupby(["B", "phase"]).a.max() >= 3).sum())}'
)

# ---- (4) direction: share of perched exc1 episodes nearer than the ref; by area within runs
print('\n== (4) direction of perched exc1 episodes')
e = ep[ep.phase.isin(['perch', 'pre'])].copy()
e['near'] = (e.peak < 0).astype(float)
lo, hi, _ = boot_runs(e, lambda z: z.near.mean(), 3000)
print(
    f'  n {len(e)} ({e.B.nunique()} bursts, {e.run.nunique()} runs): near share {e.near.mean():.2f} [{lo:.2f},{hi:.2f}]; '
    f'FZ1 {e[e.area.str.startswith("Flex")].near.mean():.2f} (n {int(e.area.str.startswith("Flex").sum())}) Spot {e[e.area.str.startswith("Spot")].near.mean():.2f}'
)
eb = e.groupby('B').agg(near=('near', 'mean'), run=('run', 'first'))
lo, hi, _ = boot_runs(eb.reset_index(), lambda z: z.near.mean(), 3000)
print(f'  burst-averaged near share {eb.near.mean():.2f} [{lo:.2f},{hi:.2f}] (each burst weighted equally)')

# ---- (5) drivers: dark vs light, clutter dense vs clear, MeasuredEV (Spearman) on off1, NT + JAY
print('\n== (5) drivers on off1 (NT + JAY)')
m = ph[ph.phase == 'perch'].copy()
m['dark'] = np.where(m.tone == 'dark', 1, np.where(m.tone == 'light', 0, np.nan))
for lab, col, a, b in (('dark vs light', 'dark', 1, 0),):
    x = m[m[col].notna()]
    fn = lambda z: z[z[col] == a].off1.mean() - z[z[col] == b].off1.mean()
    lo, hi, _ = boot_runs(x, fn, 3000)
    inf = x.groupby('run')[col].nunique()
    xx = x[x.run.isin(inf[inf == 2].index)]
    _, p = perm_within(xx, col, lambda z, L: z.off1.values[L == a].mean() - z.off1.values[L == b].mean(), 'run', 4000)
    print(f'  {lab}: {fn(x):+.3f} [{lo:+.3f},{hi:+.3f}] p within run {p:.3f} ({(inf == 2).sum()} runs)')
x = m[m.clutter.isin(['dense', 'clear'])].copy()
x['dn'] = (x.clutter == 'dense').astype(int)
fn = lambda z: z[z.dn == 1].off1.mean() - z[z.dn == 0].off1.mean()
lo, hi, _ = boot_runs(x, fn, 3000)
print(f'  clutter dense vs clear: {fn(x):+.3f} [{lo:+.3f},{hi:+.3f}]')
# MeasuredEV from frames (median per phase) - own merge of the exif_h3 table
ex = pd.read_csv(f'{PATHS.RAWS}/park1-work/park/h3/exif_h3.tsv', sep='\t', header=None, dtype=str)
ex = ex.iloc[:, [0, 1, 5]]
ex.columns = ['dir', 'file', 'mev']
ex['dir'] = ex.dir.str.replace('./', '', regex=False)
ex['mev'] = pd.to_numeric(ex.mev, errors='coerce')
fm = f.merge(ex, on=['dir', 'file'], how='left')
mev = fm[fm.phase == 'perch'].groupby('B').mev.median()
m = m.merge(mev.rename('mev'), left_on='B', right_index=True, how='left')
rho = spearman(m.mev, m.off1)
lo, hi, _ = boot_runs(m[m.mev.notna()], lambda z: spearman(z.mev, z.off1), 2000)
g0 = m[m.scene == 'ground']
g1 = m[m.scene != 'ground']
print(
    f'  MeasuredEV Spearman with off1: {rho:+.2f} [{lo:+.2f},{hi:+.2f}]; within ground {spearman(g0.mev, g0.off1):+.2f}, '
    f'within other {spearman(g1.mev, g1.off1):+.2f}; median EV ground {g0.mev.median():.2f} other {g1.mev.median():.2f}'
)

# ---- (6) scaling of perched exc1 peak (mm) with distance, 500 mm f/7.1 bare
print('\n== (6) scaling of |peak| mm with distance (perched exc1, fl 500, N 7.1)')
e2 = ep[ep.phase.isin(['perch', 'pre'])].merge(ph[['B', 'phase', 'fl', 'N', 'ext14']], on=['B', 'phase'])
e2 = e2[(e2.fl == 500) & (e2.N == 7.1) & ~e2.ext14]
X = np.log(e2.ref_m.values)
Y = np.log(np.abs(e2.peak.values) * e2.dof_mm.values)
sl = np.polyfit(X, Y, 1)[0]
print(f'  n {len(e2)}, slope {sl:.2f} (2 = constant in DOF units)')
