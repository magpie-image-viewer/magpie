"""Extra probes: extender mechanism at matched distance (run 5 1.4x vs run 4), t0 = 0 exclusions by run,
unconditional composite endpoint (post hoc), bounds for the crop-cap bursts B84/B85, locatability ~ box share."""

import numpy as np, pandas as pd
from vcommon import *
from v_build import *

b, fr = stage1()
bx, ball = box_table()
print('box share by run x extender (box sample):')
print(
    bx.groupby(['run', 'set', 'ext'])
    .agg(n=('box_share', 'size'), box=('box_share', 'mean'), fd=('fd_m', 'median'))
    .round(3)
    .to_string()
)
print('\nt0 = 0 (airborne at frame 0) takeoffs by run:')
t0z = b[(b.takeoff == 'yes') & (b.t0i == 0) & b.set.isin([A, B])]
print(t0z.groupby(['run', 'set']).size().to_string())
print('takeoff yes by run (TS+-2):')
print(b[(b.takeoff == 'yes') & b.set.isin([A, B])].groupby(['run', 'set']).size().to_string())
# unconditional composite (post hoc): sharp frames / window frames, all 61 eligible
s, x, pr = build(return_all=True)
s['ns'] = s.ns.fillna(0)
s['uncond'] = s.ns / s.win_n
for col in ('uncond',):
    y, g = s[col].values, s.arm.values
    c, _ = boot(y, g, n=20000, seed=601)
    d, pp, _ = perm_mc(y, g, n=100000, seed=602)
    rl = s.groupby('run').agg(y=(col, 'mean'), arm=('arm', 'first')).reset_index()
    ro, rp, rn, _ = exact_runs(rl.y, rl.arm)
    print(
        f'\nPOST HOC unconditional: sharp frames / window frames (61 takeoffs): A {y[~g].mean():.3f} B {y[g].mean():.3f} '
        f'diff {d:+.3f} CI {ci(c)} p {pp:.3f}; run level {ro:+.3f} exact p {rp:.3f}'
    )
    for ext in ('bare',):
        q = s[s.ext == ext]
        y2, g2 = q[col].values, q.arm.values
        d2, p2, _ = perm_mc(y2, g2, n=50000, seed=603)
        print(f'   bare lens only: n {int((~g2).sum())}/{int(g2.sum())} diff {d2:+.3f} p {p2:.3f}')
    q = s[s.run != 4]
    d3, p3, _ = perm_mc(q[col].values, q.arm.values, n=50000, seed=604)
    print(f'   without run 4: diff {d3:+.3f} p {p3:.3f}')
# sharp among located, all takeoffs with >= 1 judged (frame-weighted by takeoff)
q = s[s.nj >= 1]
y, g = q.share.values, q.arm.values
d, pp, _ = perm_mc(y, g, n=100000, seed=605)
print(
    f'POST HOC share sharp, all takeoffs with >= 1 judged: n {int((~g).sum())}/{int(g.sum())} diff {d:+.3f} p {pp:.3f}'
)
# crop-cap bursts: bounds if B84/B85 had entered (share 0 or 1), B82 kept or dropped
p = build()
print('\nbounds for the crop-cap defect (run 4):')
extra = s[s.B.isin([84, 85])][['B', 'set', 'run', 'arm', 'ext', 'fd_m']].copy()
for keep82 in (True, False):
    for v84 in (0.0, 1.0):
        for v85 in (0.0, 1.0):
            e = extra.copy()
            e['share'] = np.where(e.B == 84, v84, v85)
            q = pd.concat([p if keep82 else p[p.B != 82], e], ignore_index=True)
            d, pp, _ = perm_mc(q.share.values, q.arm.values.astype(bool), n=20000, seed=606)
            print(
                f'   B82 {"kept" if keep82 else "drop"}, B84={v84:.0f}, B85={v85:.0f}: n {int((~q.arm.astype(bool)).sum())}/{int(q.arm.astype(bool).sum())} diff {d:+.3f} p {pp:.3f}'
            )
# does locatability track the box endpoint?
m = s.merge(ball[['B', 'box_share', 'calls']], on='B')
m = m[m.calls >= 5]
print(
    '\ncorr(locatable share, box share) over 59 takeoffs:', round(np.corrcoef(m.n_loc / m.win_n, m.box_share)[0, 1], 3)
)
print(
    'box share of takeoffs that enter the primary vs not:', m.groupby('in_primary').box_share.mean().round(3).to_dict()
)
