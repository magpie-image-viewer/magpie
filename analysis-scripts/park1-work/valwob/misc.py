"""(i) EXIF gain by lag per batch (old page: analyst's lag vs lag -2); (iii) cost of episodes; (iv) takeoff share vs threshold.
(same-bin agreement by lag is in samebin.py)"""

import sys

sys.path.insert(0, '.')
from vlib import *
from episodes import build, BINS

S = pd.read_pickle('S.pkl')
E = pd.read_pickle('ep.pkl')
FL = pd.read_pickle('fl.pkl')
S['fdb'] = np.searchsorted(BINS, S.fd_lo.values).astype(float)
EDGES = np.array(BINS) * 1000
print('(i) EXIF vs strip by lag: gain over box-on flight steps >= 10 mm')
for b in BATCHES:
    g = S[S.batch == b]
    out = []
    for L in (-3, -2, -1, 0):
        X, Y = [], []
        for tk, h in g.groupby('tk', sort=False):
            h = h.reset_index(drop=True)
            n = len(h)
            F = flight_keep(h[h.fly])
            idx = F.index.values
            for k in range(1, len(idx)):
                i0, i1 = idx[k - 1], idx[k]
                if not (h.on[i0] and h.on[i1]) or i1 - L >= n or i0 - L < 0:
                    continue
                dz = h.zf[i1] - h.zf[i0]
                de = h.fdm[i1 - L] - h.fdm[i0 - L]
                if np.isfinite(dz) and np.isfinite(de) and abs(dz) >= 10:
                    X.append(dz)
                    Y.append(de)
        out.append(f'lag {L:+d}: gain {np.polyfit(X, Y, 1)[0]:.2f} (n {len(X)})')
    print(f'   {b:8} ' + ' | '.join(out))
# (iii) cost: share of stills with |err| > DOF/2, episode stills vs non-episode usable flight stills, stratified by batch x head-depth tercile
F = FL[FL.batch.isin(SIM2) & FL.use].copy()
F['soft'] = F.focus_err_dof.abs() > 1
F['zt'] = F.groupby('batch').z_head_mm.transform(lambda x: pd.qcut(x, 3, labels=False))
F['inep'] = F.ep != ''
mu = F[~F.inep].groupby(['batch', 'zt']).soft.mean()
ref = np.array([mu[(b, z)] for b, z in zip(F[F.inep].batch, F[F.inep].zt)])
print(
    f'\n(iii) outside DOF: episode stills {F[F.inep].soft.mean():.3f} (n {F.inep.sum()}) vs same-stratum non-episode usable flight stills {ref.mean():.3f}; '
    f'median |err| {F[F.inep].focus_err_mm.abs().median():.1f} vs {F[~F.inep].focus_err_mm.abs().median():.1f} mm'
)
print(
    '   F1 episodes with max step >= DOF/2 at the head:',
    round(
        (
            E[E.kind == 'F1']
            .merge(F.groupby('tk').dof_mm.median().rename('dof'), left_on='tk', right_index=True)
            .pipe(lambda d: (d.amp >= d.dof / 2).mean())
        ),
        2,
    ),
)
# (iv) share of bird-sim2 takeoffs with any episode vs F1 threshold
ntk = FL[FL.batch.isin(SIM2)].tk.nunique()
for thr in (8, 10, 12, 15, 20):
    Et, _ = build(S[S.batch.isin(SIM2)], thr=thr)
    print(
        f'   thr {thr}: takeoffs with any F1/F2 {Et.tk.nunique()}/{ntk} = {Et.tk.nunique() / ntk:.2f}; with F1 {Et[Et.kind == "F1"].tk.nunique() / ntk:.2f}'
    )
