"""Claim: burst starts off focus (NT). Own re-derivation + edge-effect null.
ref_late = median fd2 of lens frames j >= 4 of the perch phase (needs >= 3). o0 = frame-0 offset.
Null for the 'edge' artefact: the mirror image at the burst END: o_end = offset of the last lens frame from the median
of lens frames j <= last-4, same DOF. If starts are special (pre-capture before convergence), share(|o0|>=1) >> share(|o_end|>=1).
Also: profile of |o| >= 1 by j with the late ref, frame 0 minus 6-12 with a run bootstrap, and convergence.
Usage: python3 val_start.py > val_start.txt"""

import numpy as np, pandas as pd
from val_load import V
from val_stats import boot_runs, perm_within

f = pd.read_pickle(V + 'val_frames.pkl')
ph = pd.read_csv(V + 'val_phases.csv')
rows = []
prof = []
for (B, phs), d in f[f.phase.isin(['perch', 'pre'])].groupby(['B', 'phase']):
    L = d[d.fd2.notna()].sort_values('j')
    if len(L) < 3 or L.j.iloc[0] != 0:
        continue
    late = L[L.j >= 4]
    if len(late) < 3:
        continue
    N, fl = d.fnum.median(), d.fl.median()
    rl = late.fd2.median()
    dref = 2 * N * 0.03 * rl**2 / fl**2
    ol = (L.fd2.values - rl) / dref
    jj = L.j.values
    seg = L.seg.values
    consec = np.r_[False, (seg[1:] == seg[:-1]) & (np.diff(jj) == 1)]
    conv = np.nan
    for k in range(len(ol) - 2):
        if np.all(np.abs(ol[k : k + 3]) < 0.5) and np.all(consec[k + 1 : k + 3]):
            conv = jj[k]
            break
    # end mirror
    early = L[L.j <= L.j.iloc[-1] - 4]
    o_end = np.nan
    if len(early) >= 3:
        re = early.fd2.median()
        de = 2 * N * 0.03 * re**2 / fl**2
        o_end = (L.fd2.values[-1] - re) / de
    tag0 = d.sort_values('j').fd_mm.values[0]
    rows.append(
        dict(
            B=B,
            phase=phs,
            cls=d.cls.iloc[0],
            run=d.run.iloc[0],
            area=d.AFAreaMode.iloc[0],
            scene=d.scene.iloc[0],
            n_fd=len(L),
            o0=ol[0],
            otag0=(tag0 - rl) / dref,
            o_end=o_end,
            conv=conv,
            box0=d.sort_values('j').kind.iloc[0],
            species=d.species.iloc[0],
            dof=dref,
        )
    )
    for jv, ov in zip(jj, ol):
        prof.append(
            dict(B=B, phase=phs, cls=d.cls.iloc[0], run=d.run.iloc[0], j=jv, off1=abs(ov) >= 1, off05=abs(ov) >= 0.5)
        )
S = pd.DataFrame(rows)
P = pd.DataFrame(prof)
S.to_csv(V + 'val_start_phases.csv', index=False)
for g, sel in (('NT', S.cls == 'NT'), ('TO pre', S.phase == 'pre'), ('NT+JAY', S.phase == 'perch')):
    d = S[sel]
    fn = lambda x: np.mean(np.abs(x.o0) >= 1)
    lo, hi, _ = boot_runs(d, fn, 3000)
    de = d[d.o_end.notna()]
    fe = lambda x: np.mean(np.abs(x.o_end) >= 1)
    lo2, hi2, _ = boot_runs(de, fe, 3000)
    print(
        f'{g}: n {len(d)}  |o0|>=1 {fn(d):.3f} [{lo:.3f},{hi:.3f}]  |o0|>=0.5 {np.mean(np.abs(d.o0) >= 0.5):.3f}  '
        f'|o0|>=2 {np.mean(np.abs(d.o0) >= 2):.3f}  tag(img-2)>=1 {np.mean(np.abs(d.otag0) >= 1):.3f} | END mirror (n {len(de)}) '
        f'|o_end|>=1 {fe(de):.3f} [{lo2:.3f},{hi2:.3f}] >=0.5 {np.mean(np.abs(de.o_end) >= 0.5):.3f}'
    )
nt = S[S.cls == 'NT']
off = nt[np.abs(nt.o0) >= 1]
print(
    f'\nNT starts >= 1 DOF off: {len(off)}; converge {off.conv.notna().sum()} median conv j {off.conv.median()} max {off.conv.max()}; '
    f'never: {off[off.conv.isna()].B.tolist()}; box0 {off.box0.value_counts().to_dict()}; near {int((off.o0 < 0).sum())} far {int((off.o0 > 0).sum())}'
)
print(
    '   off-start bursts by run:',
    off.run.value_counts().to_dict(),
    ' scene:',
    off.scene.value_counts().to_dict(),
    ' area:',
    off.area.value_counts().to_dict(),
)
# paired within-burst start vs end (same bursts)
both = nt[nt.o_end.notna()].copy()
both['d'] = (np.abs(both.o0) >= 1).astype(float) - (np.abs(both.o_end) >= 1).astype(float)
lo, hi, _ = boot_runs(both, lambda x: x.d.mean(), 3000)
print(f'\nNT paired start - end share >= 1 DOF: {both.d.mean():+.3f} [{lo:+.3f},{hi:+.3f}] (n {len(both)})')
both['d05'] = (np.abs(both.o0) >= 0.5).astype(float) - (np.abs(both.o_end) >= 0.5).astype(float)
lo, hi, _ = boot_runs(both, lambda x: x.d05.mean(), 3000)
print(f'NT paired start - end share >= 0.5 DOF: {both.d05.mean():+.3f} [{lo:+.3f},{hi:+.3f}]')
# profile
p = P[P.cls == 'NT']
pr = p.groupby('j').agg(n=('off1', 'size'), off1=('off1', 'mean'), off05=('off05', 'mean'))
print('\nNT profile (late ref):')
print(pr.head(22).round(3).T.to_string())


# frame 0 minus frames 6-12, per burst then mean; run bootstrap
def f0m(x):
    a = x[x.j == 0].groupby('B').off1.mean()
    c = x[x.j.between(6, 12)].groupby('B').off1.mean()
    return a.mean() - c.mean()


lo, hi, _ = boot_runs(p, f0m, 2000)
print(f'\nframe 0 minus 6-12 (>=1 DOF): {f0m(p):+.3f} [{lo:+.3f},{hi:+.3f}]')
# same but end: last frame minus the frames 6-12 before the end, using the phase-median ref (symmetric reference)
fr = f[(f.cls == 'NT') & f.o.notna()].copy()
fr['k'] = fr.groupby('B').cumcount()
fr['kr'] = fr.groupby('B').cumcount(ascending=False)
fr['a'] = np.abs(fr.o) >= 1
st = fr[fr.k == 0].a.mean()
en = fr[fr.kr == 0].a.mean()
mid = fr[(fr.k >= 6) & (fr.kr >= 6)].a.mean()
print(f'\nphase-median ref: |o|>=1 at first lens frame {st:.3f}, at last lens frame {en:.3f}, middle frames {mid:.3f}')
st05 = (np.abs(fr[fr.k == 0].o) >= 0.5).mean()
en05 = (np.abs(fr[fr.kr == 0].o) >= 0.5).mean()
print(f'                  |o|>=0.5 first {st05:.3f}, last {en05:.3f}')
# by reverse index profile
rp = fr.groupby('kr').a.mean().head(12)
print('  reverse profile (0 = last lens frame):', rp.round(3).to_dict())
fp = fr.groupby('k').a.mean().head(12)
print('  forward profile (phase-median ref):', fp.round(3).to_dict())
# AF area at start: Spot vs FZ1 within runs holding both (NT + JAY + pre)
S['spot'] = S.area.str.startswith('Spot').astype(int)
S['off0'] = (np.abs(S.o0) >= 1).astype(float)
S['abs0'] = np.abs(S.o0)
print('\nstart off by area (all perch+pre phases):', S.groupby('area').off0.agg(['mean', 'size']).round(3).to_dict())
runs_both = S.groupby('run').spot.nunique()
rb = runs_both[runs_both == 2].index
d = S[S.run.isin(rb)].copy()
stat = lambda x, L: x.off0.values[L == 1].mean() - x.off0.values[L == 0].mean()
print(f'  runs with both: {len(rb)}; phases {len(d)}')
obs, p1 = perm_within(d, 'spot', stat, 'run', 5000)
stat2 = lambda x, L: np.median(x.abs0.values[L == 1]) - np.median(x.abs0.values[L == 0])
obs2, p2 = perm_within(d, 'spot', stat2, 'run', 5000)
print(f'  Spot - FZ1 share off {obs:+.3f} p {p1:.3f}; median |o0| {obs2:+.3f} p {p2:.3f}')
d['rs'] = d.run.astype(str) + d.scene.astype(str)
obs, p1 = perm_within(d, 'spot', stat, 'rs', 5000)
print(f'  within run x scene: Spot - FZ1 share off {obs:+.3f} p {p1:.3f}')
print(d.groupby(['run', 'area', 'scene']).agg(n=('off0', 'size'), off=('off0', 'sum')).to_string())

# --- added: symmetric tests with the phase-median ref, and end mirror by AF area
print('\n== symmetric (phase-median ref), paired per burst, NT')
g = fr.groupby('B')
q = pd.DataFrame(
    {
        'first': g.apply(lambda x: float(abs(x.o.iloc[0]) >= 1)),
        'last': g.apply(lambda x: float(abs(x.o.iloc[-1]) >= 1)),
        'run': g.run.first(),
    }
)
q['d'] = q['first'] - q['last']
lo, hi, _ = boot_runs(q.reset_index(), lambda x: x.d.mean(), 3000)
print(f'  first - last lens frame, share >= 1 DOF: {q.d.mean():+.3f} [{lo:+.3f},{hi:+.3f}] n {len(q)}')
print('\n== start vs end mirror by AF area (NT+JAY+pre)')
S['offE'] = (np.abs(S.o_end) >= 1).astype(float)
print(S.groupby('area')[['off0', 'offE']].mean().round(3).to_string())
d = S[S.run.isin(rb)].copy()
statE = lambda x, L: x.offE.values[L == 1].mean() - x.offE.values[L == 0].mean()
obs, p1 = perm_within(d, 'spot', statE, 'run', 5000)
print(f'  END mirror Spot - FZ1 within runs holding both: {obs:+.3f} p {p1:.3f}')
