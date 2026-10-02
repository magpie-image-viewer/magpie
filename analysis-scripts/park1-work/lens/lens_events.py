"""Lens settling after box events, perched phases (NT, JAY perch, TO pre), from frames_lens.pkl.
Event at frame e (box state of image e vs image e-1, both in the same segment): h2b head->body, b2h body->head,
  s2l single->lost (multi-point), l2s lost->single, jump (single->single same kind, af_field jump = centre moved > 1 box size).
Control frames: single box at e-1 and e with the same kind, no jump, and no event at e-2..e+2 (same phases).
Lens response (image-aligned lag-2 trace): r_k = (fd2[e+k] - fd2[e-1]) / DOF_ref for k = 0..6 (needs fd2 at e-1 and at
  least e..e+3 in the segment). maxabs = max |r_k|, k = 0..6; net = |r at the last available k <= 6|;
  settle_k = first k >= 0 after which the next 3 steps are all < 0.25 DOF (NaN if none within the window).
Per burst: mean of maxabs over its events of a type and over its controls; contrast = event - control (bursts that have
  both), mean over bursts with a run-bootstrap CI. Also the share of events with maxabs >= 1 DOF vs controls.
Usage: python3 lens_events.py > events.txt"""

import numpy as np, pandas as pd
from lens_load import OUT
from lens_stats import boot

fr = pd.read_pickle(OUT + 'frames_lens.pkl')
per = fr[fr.cls.isin(['NT', 'JAY']) | ((fr.cls == 'TO') & (fr.phase == 'pre'))].sort_values(['B', 'j']).copy()
rows = []
for B, d in per.groupby('B'):
    d = d.sort_values('j').reset_index(drop=True)
    kind, seg, jj, fd, dof = d.kind.values, d.seg.values, d.j.values, d.fd2.values, d.dofref.values
    jump = d.jump.values
    ev = np.full(len(d), '', dtype=object)
    for e in range(1, len(d)):
        if seg[e] != seg[e - 1] or jj[e] != jj[e - 1] + 1:
            continue
        a, b = kind[e - 1], kind[e]
        if a == 'head' and b == 'body':
            ev[e] = 'h2b'
        elif a == 'body' and b == 'head':
            ev[e] = 'b2h'
        elif a in ('head', 'body') and b == 'lost':
            ev[e] = 's2l'
        elif a == 'lost' and b in ('head', 'body'):
            ev[e] = 'l2s'
        elif a == b and a in ('head', 'body') and jump[e] == 1:
            ev[e] = 'jump'
    for e in range(1, len(d)):
        typ = ev[e]
        if typ == '':
            if not (kind[e - 1] == kind[e] and kind[e] in ('head', 'body') and jump[e] == 0):
                continue
            if any(ev[k] != '' for k in range(max(0, e - 2), min(len(d), e + 3))):
                continue
            typ = 'ctrl'
        if not np.isfinite(fd[e - 1]):
            continue
        ks = [k for k in range(0, 7) if e + k < len(d) and seg[e + k] == seg[e] and np.isfinite(fd[e + k])]
        if len(ks) < 4 or ks[:4] != [0, 1, 2, 3]:
            continue
        ks = [k for i, k in enumerate(ks) if k == i]
        r = (fd[[e + k for k in ks]] - fd[e - 1]) / dof[e]
        steps = np.abs(np.diff(np.r_[0, r]))
        settle = np.nan
        for k in range(len(r) - 3):
            if np.all(steps[k + 1 : k + 4] < 0.25):
                settle = k
                break
        rows.append(
            dict(
                B=B,
                run=d.run.iloc[0],
                cls=d.cls.iloc[0],
                typ=typ,
                j=jj[e],
                maxabs=np.max(np.abs(r)),
                net=abs(r[-1]),
                r1=r[1],
                settle=settle,
                kind_before=kind[e - 1],
            )
        )
E = pd.DataFrame(rows)
print('== events (perched phases):', E.typ.value_counts().to_dict())
print(
    E.groupby('typ')
    .agg(
        n=('B', 'size'),
        bursts=('B', 'nunique'),
        maxabs_med=('maxabs', 'median'),
        maxabs_p90=('maxabs', lambda v: v.quantile(0.9)),
        ge1=('maxabs', lambda v: np.mean(v >= 1)),
        ge05=('maxabs', lambda v: np.mean(v >= 0.5)),
        net_med=('net', 'median'),
        settle_med=('settle', 'median'),
        no_settle=('settle', lambda v: v.isna().mean()),
    )
    .round(3)
    .to_string()
)
print('\n== event - control, per burst (mean maxabs in DOF; bursts with both); run-bootstrap 95 % CI')
for typ in ('h2b', 'b2h', 's2l', 'l2s', 'jump'):
    pb = E[E.typ.isin([typ, 'ctrl'])].groupby(['B', 'typ']).maxabs.mean().unstack()
    pb = pb.dropna()
    if len(pb) < 5:
        print(f'  {typ}: {len(pb)} bursts with both, skipped')
        continue
    pb['d'] = pb[typ] - pb['ctrl']
    pb = pb.join(E.groupby('B').run.first())
    lo, hi, _ = boot(pb.reset_index(), lambda v: v.d.mean(), 'run', 2000)
    p1 = E[E.typ.isin([typ, 'ctrl'])].groupby(['B', 'typ']).maxabs.apply(lambda v: np.mean(v >= 1)).unstack().dropna()
    p1['d'] = p1[typ] - p1['ctrl']
    p1 = p1.join(E.groupby('B').run.first())
    lo1, hi1, _ = boot(p1.reset_index(), lambda v: v.d.mean(), 'run', 2000)
    print(
        f'  {typ}: {len(pb)} bursts; maxabs event {pb[typ].mean():.2f} vs control {pb.ctrl.mean():.2f}: {pb.d.mean():+.2f} [{lo:+.2f}, {hi:+.2f}];'
        f' share >= 1 DOF {p1[typ].mean():.2f} vs {p1.ctrl.mean():.2f}: {p1.d.mean():+.2f} [{lo1:+.2f}, {hi1:+.2f}]'
    )
E.to_csv(OUT + 'events.csv', index=False)
