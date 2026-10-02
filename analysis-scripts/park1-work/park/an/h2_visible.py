"""H2 check: does the image sharpness in the AF box follow the lens moves (so the hunting is visible,
not a metadata quirk)? And which tag lag fits the field lens (RF100-500 +/- 1.4x at 30 fps)?
V1 lag scan: stretches of consecutive eligible head-box frames (h2_metrics E-runs, P steps only) with >= 6
   frames and a lens range >= 1 DOF. For lag L = 0..5: x = fd_mm L stills later (same segment); fit
   es_rel ~ a + b x + c x^2 per stretch; mean R^2 over stretches vs a within-stretch shuffle null (2000 perms).
V2 zigzag triplets (two consecutive P steps of opposite sign, both >= 0.25 DOF): share where es_rel also
   reverses (d_es1 * d_es2 < 0) vs other P triplets (null for independent noise ~ 2/3), and the size of the
   es_rel steps there. (A 'phase lock' statistic was dropped: given both reversals it is 1 by construction.)
V3 |d es_rel| per P step by |d fd2| / DOF bin.
Usage: python3 h2_visible.py"""

import numpy as np, pandas as pd
from load import P

rng = np.random.default_rng(1)
fr = pd.read_pickle(P + 'an/h2_frames.pkl').reset_index(drop=True)
# fd_mm at lag L inside the segment
for L in range(0, 6):
    fr[f'x{L}'] = fr.groupby('seg').fd_mm.shift(-L)
ok = fr.elig & (fr.stepP | ~fr.step_ok)  # first frame of a run, or a P step
fr['prun'] = (~(fr.elig & fr.step_ok & fr.stepP)).cumsum()
fr.loc[~ok, 'prun'] = -1
runs = []
for rid, r in fr[ok].groupby('prun'):
    if len(r) < 6 or r.es_rel.isna().any():
        continue
    if (r.fd2.max() - r.fd2.min()) < r.dof2.median():
        continue
    runs.append(r)
print(
    f'V1: {len(runs)} stretches (>= 6 frames, lens range >= 1 DOF), {sum(len(r) for r in runs)} frames, '
    f'{len(set(int(r.B.iloc[0]) for r in runs))} bursts'
)


def r2(y, x):
    m = np.isfinite(x) & np.isfinite(y)
    y, x = y[m], x[m]
    if len(y) < 6:
        return np.nan
    x = (x - x.mean()) / (x.std() + 1e-9)
    A = np.c_[np.ones_like(x), x, x**2]
    c, *_ = np.linalg.lstsq(A, y, rcond=None)
    res = y - A @ c
    return 1 - res.var() / y.var() if y.var() > 0 else np.nan


out = {}
for L in range(6):
    v = [r2(r.es_rel.values, r[f'x{L}'].values) for r in runs]
    out[L] = np.nanmean(v)
null = []
for _ in range(2000):
    v = [r2(rng.permutation(r.es_rel.values), r['x2'].values) for r in runs]
    null.append(np.nanmean(v))
null = np.array(null)
print('mean R^2 of es_rel ~ quadratic(lens distance at lag L):', {L: round(v, 3) for L, v in out.items()})
print(
    f'shuffle null (lag 2): mean {null.mean():.3f}, 95th pct {np.quantile(null, 0.95):.3f}, 99.9th {np.quantile(null, 0.999):.3f}; '
    f'p(lag 2) = {(null >= out[2]).mean():.4f}'
)
# per-stretch best lag
best = []
for r in runs:
    v = [r2(r.es_rel.values, r[f'x{L}'].values) for L in range(6)]
    if np.all(np.isfinite(v)):
        best.append(int(np.argmax(v)))
print('best lag per stretch:', pd.Series(best).value_counts().sort_index().to_dict())
# bootstrap over stretches: mean R^2 difference lag 2 vs lag 0 and lag 2 vs lag 3
R = np.array([[r2(r.es_rel.values, r[f'x{L}'].values) for L in range(6)] for r in runs])
R = R[np.isfinite(R).all(1)]
bs = [R[rng.integers(0, len(R), len(R))].mean(0) for _ in range(4000)]
bs = np.array(bs)
for a, b in ((2, 0), (2, 1), (2, 3), (3, 0)):
    d = bs[:, a] - bs[:, b]
    print(
        f'  R^2(lag {a}) - R^2(lag {b}) = {R[:, a].mean() - R[:, b].mean():+.3f} [{np.quantile(d, 0.025):+.3f}, {np.quantile(d, 0.975):+.3f}]'
    )

# V2 zigzag triplets
st = fr[fr.elig].copy()
g = st.groupby('erun')
st['dfd'] = g.fd2.diff()
st['des'] = g.es_rel.diff()
st['sp'] = st.step_ok & st.stepP
st['dfd_n'] = g.dfd.shift(-1)
st['des_n'] = g.des.shift(-1)
st['sp_n'] = g.sp.shift(-1).fillna(False).astype(bool)
t = st[st.sp & st.sp_n & st.dfd.notna() & st.dfd_n.notna() & st.des.notna() & st.des_n.notna()].copy()
t['a1'] = t.dfd / t.dof2
t['a2'] = t.dfd_n / t.dof2
t['zz'] = (np.sign(t.a1) != np.sign(t.a2)) & (t.a1.abs() >= 0.25) & (t.a2.abs() >= 0.25)
t['ctrl'] = (t.a1.abs() < 0.1) & (t.a2.abs() < 0.1)
t['es_rev'] = t.des * t.des_n < 0
for name, m in (
    ('lens zigzag >= 0.25 DOF', t.zz),
    ('lens steady (< 0.1 DOF both steps)', t.ctrl),
    ('all other P triplets', ~t.zz),
):
    s = t[m]
    print(f'V2 {name}: n={len(s)}, es reverses {s.es_rev.mean():.2f}, median |d es_rel| {s.des.abs().median():.3f}')
z = t[t.zz]
bs = [z.es_rev.values[rng.integers(0, len(z), len(z))].mean() for _ in range(4000)]
print(f'   zigzag es-reversal share CI [{np.quantile(bs, 0.025):.2f}, {np.quantile(bs, 0.975):.2f}]')
# V3
s = st[st.sp & st.dfd.notna() & st.des.notna()].copy()
s['bin'] = pd.cut((s.dfd / s.dof2).abs(), [0, 0.05, 0.1, 0.25, 0.5, 1, 100], include_lowest=True)
print('V3 |d es_rel| by |d fd2|/DOF (P steps):')
print(
    s.groupby('bin', observed=True)
    .des.agg(n='size', med=lambda v: v.abs().median(), q75=lambda v: v.abs().quantile(0.75))
    .round(3)
    .to_string()
)
