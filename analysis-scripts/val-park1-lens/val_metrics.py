"""Validator's per-phase lens metrics (own implementation).
phase: NT/JAY burst = 'perch'; TO burst = 'pre' (j < t0) / 'post' (j >= t0); other sets = one phase.
ref = median lens position (fd2) of the phase's lens frames (>= 3 needed); post: ref = pre ref.
o = (fd2 - ref) / DOF(ref), DOF with the phase's median focal length and f-number. + = lens behind the ref.
exc1 = maximal run of consecutive lens frames (same segment) with |o| >= 1 and the same sign.
Writes val_phases.csv, val_episodes.csv, val_frames.pkl."""

import numpy as np, pandas as pd
from val_load import load, V, C


def runs_of(o, seg, thr):
    eps = []
    i = 0
    n = len(o)
    while i < n:
        if abs(o[i]) >= thr:
            k = i
            while k + 1 < n and seg[k + 1] == seg[i] and abs(o[k + 1]) >= thr and np.sign(o[k + 1]) == np.sign(o[i]):
                k += 1
            eps.append((i, k))
            i = k + 1
        else:
            i += 1
    return eps


def main():
    f, b = load()
    f['o'] = np.nan
    f['ref'] = np.nan
    f['dofref'] = np.nan
    rows, eps = [], []
    pre_ref = {}
    f['po'] = f.phase.map({'pre': 0, 'post': 2}).fillna(1)
    for (B, ph), d in f.sort_values(['B', 'po', 'j']).groupby(['B', 'phase'], sort=False):
        L = d[d.fd2.notna()].sort_values('j')
        N, fl = d.fnum.median(), d.fl.median()
        if ph == 'post':
            ref = pre_ref.get(B, np.nan)
        else:
            ref = L.fd2.median() if len(L) >= 3 else np.nan
            if ph == 'pre':
                pre_ref[B] = ref
        row = dict(
            B=B,
            phase=ph,
            cls=d.cls.iloc[0],
            run=d.run.iloc[0],
            n=len(d),
            n_fd=len(L),
            fl=fl,
            N=N,
            ts=d.ts_set.iloc[0],
            ad=d.ad_set.iloc[0],
            area=d.AFAreaMode.iloc[0],
            ext14=bool(d.ext14.iloc[0]),
            scene=d.scene.iloc[0],
            clutter=d.clutter.iloc[0],
            tone=d.tone.iloc[0],
            species=d.species.iloc[0],
            t0=d.t0.iloc[0],
            t_start=d.ts.min(),
            iso=d.iso.median(),
            ev=d.ev.median(),
            jay=bool(d.jay.iloc[0]),
            ref_m=ref / 1000,
            head=(d.kind == 'head').mean(),
        )
        if len(L) < 3 or not np.isfinite(ref):
            rows.append(row)
            continue
        dref = 2 * N * C * ref**2 / fl**2
        o = ((L.fd2 - ref) / dref).values
        f.loc[L.index, 'o'] = o
        f.loc[L.index, 'ref'] = ref
        f.loc[L.index, 'dofref'] = dref
        seg = L.seg.values
        row.update(
            dof_mm=dref,
            sd=np.std(o, ddof=1),
            rng=np.ptp(o),
            off1=np.mean(np.abs(o) >= 1),
            off05=np.mean(np.abs(o) >= 0.5),
            off2=np.mean(np.abs(o) >= 2),
            n_off1=int(np.sum(np.abs(o) >= 1)),
            n_off05=int(np.sum(np.abs(o) >= 0.5)),
            dur_s=len(L) / 30.0,
        )
        E = runs_of(o, seg, 1.0)
        row['n_exc1'] = len(E)
        E05 = runs_of(o, seg, 0.5)
        row['n_exc05'] = len(E05)
        for i0, i1 in E:
            pk = i0 + int(np.argmax(np.abs(o[i0 : i1 + 1])))
            eps.append(
                dict(
                    B=B,
                    phase=ph,
                    cls=row['cls'],
                    run=row['run'],
                    j0=int(L.j.values[i0]),
                    j1=int(L.j.values[i1]),
                    jpk=int(L.j.values[pk]),
                    peak=o[pk],
                    dur=i1 - i0 + 1,
                    at_start=(i0 == 0),
                    file_pk=L.key.values[pk],
                    ts=row['ts'],
                    scene=row['scene'],
                    clutter=row['clutter'],
                    area=row['area'],
                    dof_mm=dref,
                    ref_m=ref / 1000,
                )
            )
        rows.append(row)
    ph = pd.DataFrame(rows)
    ep = pd.DataFrame(eps)
    ph.to_csv(V + 'val_phases.csv', index=False)
    ep.to_csv(V + 'val_episodes.csv', index=False)
    f.to_pickle(V + 'val_frames.pkl')
    b.to_csv(V + 'val_bursts.csv', index=False)
    print(ph[ph.n_fd >= 3].groupby(['cls', 'phase']).size())


if __name__ == '__main__':
    main()
