"""Lens speed limits, all phases / sets (frames_lens.pkl). A step = consecutive images j-1 -> j in one segment, both with
fd2. Per step: mm = |d fd2|; dioptre change dD = |d (1000 / fd2)| in 1/m (the focus group's travel is roughly
proportional to dD at a fixed focal length); speed = dD / dt (dt = capture-time difference, 30 fps ~ 33 ms).
DOF in dioptres = 2 N c / f^2 is independent of distance, so a speed limit in D/s is also a limit in DOF/s at fixed f, N.
Tables: by distance band, p50 / p90 / p99 / max of mm per frame and of D/s; by focal length / extender; log-log slope
of the per-band p99 mm/frame on distance (2 = dioptre-limited, 0 = mm-limited).
Monotone moves: maximal runs of same-sign steps >= 0.1 DOF; for those with total >= 2 DOF: frames, total (DOF, mm, D),
peak and mean speed (D/s), set / phase. Usage: python3 lens_speed.py > speed.txt  (writes speed.png)"""

import numpy as np, pandas as pd
import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt
from lens_load import OUT

fr = pd.read_pickle(OUT + 'frames_lens.pkl').sort_values(['B', 'j'])
fr['grp'] = np.where(fr.cls == 'TO', 'TO-' + fr.phase, fr.cls)
g = fr.groupby('seg')
fr['fd_prev'] = g.fd2.shift()
fr['j_prev'] = g.j.shift()
fr['ts_prev'] = g.ts.shift()
s = fr[fr.fd2.notna() & fr.fd_prev.notna() & (fr.j - fr.j_prev == 1)].copy()
s['dt'] = s.ts - s.ts_prev
s['mm'] = (s.fd2 - s.fd_prev).abs()
s['dD'] = (1000 / s.fd2 - 1000 / s.fd_prev).abs()
s['Dps'] = s.dD / s.dt.clip(lower=0.02)
s['sm'] = (s.fd2 + s.fd_prev) / 2 / 1000
s['dofD'] = 2 * s.fnum * 0.03 / s.fl**2 * 1000  # DOF in 1/m
s['stepdof'] = s.dD / s.dofD
print(f'steps {len(s)}; dt median {s.dt.median() * 1000:.1f} ms, p99 {s.dt.quantile(0.99) * 1000:.1f} ms')
bands = [0, 8, 12, 16, 25, 40, 1e4]
s['band'] = pd.cut(s.sm, bands)
q = lambda p: lambda v: v.quantile(p)
t = s.groupby('band', observed=True).agg(
    n=('mm', 'size'),
    mm_p50=('mm', 'median'),
    mm_p90=('mm', q(0.9)),
    mm_p99=('mm', q(0.99)),
    mm_max=('mm', 'max'),
    Dps_p50=('Dps', 'median'),
    Dps_p90=('Dps', q(0.9)),
    Dps_p99=('Dps', q(0.99)),
    Dps_max=('Dps', 'max'),
    dofstep_p99=('stepdof', q(0.99)),
    dofstep_max=('stepdof', 'max'),
)
print('\n== per distance band (m): mm per frame and dioptre speed (1/m per s)')
print(t.round(3).to_string())
mid = np.array([np.sqrt(max(b.left, 4) * min(b.right, 90)) for b in t.index])
sl = np.polyfit(np.log(mid), np.log(t.mm_p99.values), 1)[0]
sl2 = np.polyfit(np.log(mid), np.log(t.mm_max.values), 1)[0]
print(f'log-log slope of p99 mm/frame on distance: {sl:.2f}; of max: {sl2:.2f}  (2 = constant dioptre speed)')
print('\n== by focal length / extender (steps, p99 and max D/s, p99 DOF/frame)')
s['flx'] = s.fl.round(-1).astype(int).astype(str) + ' ' + s.ext
print(
    s.groupby('flx')
    .agg(
        n=('mm', 'size'),
        Dps_p90=('Dps', q(0.9)),
        Dps_p99=('Dps', q(0.99)),
        Dps_max=('Dps', 'max'),
        dof_p99=('stepdof', q(0.99)),
    )
    .round(3)
    .to_string()
)
print('\n== by set / phase (p90 / p99 / max D/s)')
print(
    s.groupby('grp')
    .agg(
        n=('mm', 'size'),
        Dps_p90=('Dps', q(0.9)),
        Dps_p99=('Dps', q(0.99)),
        Dps_max=('Dps', 'max'),
        dof_p90=('stepdof', q(0.9)),
        dof_p99=('stepdof', q(0.99)),
    )
    .round(3)
    .to_string()
)
print('\n== top 12 single steps by D/s')
print(
    s.sort_values('Dps', ascending=False)[
        ['B', 'grp', 'j', 'file', 'fd_prev', 'fd2', 'mm', 'dD', 'Dps', 'stepdof', 'kind', 'fl', 'ext']
    ]
    .head(12)
    .round(3)
    .to_string(index=False)
)
# monotone moves
mv = []
for B, d in s.sort_values(['B', 'j']).groupby('B'):
    sg = np.sign(d.fd2.values - d.fd_prev.values)
    big = d.stepdof.values >= 0.1
    jj = d.j.values
    segs = d.seg.values
    i = 0
    while i < len(d):
        if not big[i]:
            i += 1
            continue
        k = i
        while (
            k + 1 < len(d) and big[k + 1] and sg[k + 1] == sg[i] and jj[k + 1] == jj[k] + 1 and segs[k + 1] == segs[i]
        ):
            k += 1
        x = d.iloc[i : k + 1]
        tot = x.stepdof.sum()
        if tot >= 2:
            mv.append(
                dict(
                    B=B,
                    grp=x.grp.iloc[0],
                    j0=int(x.j.iloc[0] - 1),
                    j1=int(x.j.iloc[-1]),
                    frames=k - i + 1,
                    tot_dof=tot,
                    tot_mm=abs(x.fd2.iloc[-1] - x.fd_prev.iloc[0]),
                    from_m=x.fd_prev.iloc[0] / 1000,
                    to_m=x.fd2.iloc[-1] / 1000,
                    peak_Dps=x.Dps.max(),
                    mean_Dps=x.dD.sum() / x.dt.sum(),
                    kind=','.join(sorted(set(x.kind))),
                )
            )
        i = k + 1
M = pd.DataFrame(mv)
print(f'\n== monotone moves >= 2 DOF: {len(M)}; by set {M.grp.value_counts().to_dict()}')
print(
    M.groupby('grp')
    .agg(
        n=('B', 'size'),
        frames_med=('frames', 'median'),
        frames_max=('frames', 'max'),
        tot_dof_med=('tot_dof', 'median'),
        peak_Dps_med=('peak_Dps', 'median'),
        peak_Dps_max=('peak_Dps', 'max'),
        mean_Dps_med=('mean_Dps', 'median'),
    )
    .round(2)
    .to_string()
)
print('frames per move:', M.frames.value_counts().sort_index().to_dict())
print(M.sort_values('tot_dof', ascending=False).head(15).round(2).to_string(index=False))
# interval-categorical columns (pd.cut bands) are written as strings: pandas 2.3 cannot unpickle them (2026-09-24 fix)
s.assign(**{c: s[c].astype(str) for c in s.columns if isinstance(s[c].dtype, pd.CategoricalDtype)}).to_pickle(
    OUT + 'steps.pkl'
)
M.to_csv(OUT + 'moves.csv', index=False)
fig, ax = plt.subplots(1, 2, figsize=(11, 4))
ax[0].scatter(s.sm, s.mm, s=3, alpha=0.3, color='#4a6fa5')
xs = np.geomspace(3, 150, 50)
for D, ls in ((s.Dps.quantile(0.99), '--'), (s.Dps.max(), ':')):
    ax[0].plot(xs, D / 30 * xs**2 * 1000, ls, color='k', lw=1, label=f'{D:.2f} 1/m per s at 30 fps')
ax[0].set_xscale('log')
ax[0].set_yscale('log')
ax[0].set_xlabel('lens distance (m)')
ax[0].set_ylabel('|step| mm per frame')
ax[0].legend(fontsize=7)
ax[0].set_ylim(0.5, None)
ax[1].scatter(s.sm, s.Dps, s=3, alpha=0.3, color='#4a6fa5')
ax[1].set_xscale('log')
ax[1].set_yscale('log')
ax[1].set_xlabel('lens distance (m)')
ax[1].set_ylabel('dioptre speed (1/m per s)')
ax[1].set_ylim(1e-3, None)
fig.suptitle('Lens steps, park1 (lag-2 tag 0x4058), all sets')
fig.tight_layout()
fig.savefig(OUT + 'speed.png', dpi=110)
