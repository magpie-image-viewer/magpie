# THROWAWAY spike code (RAW-only high noise, 2026-10-11). Not runtime. numpy only.
import numpy as np, sys
import common as C

S = C.load_set()
rows = C.read_ew('854')
E = C.join_ew(S, rows)
mu0, tau0 = C.eb_prior(rows)
xe = C.xe(E['y'], E['se'], mu0, tau0)
iso, sn = S['iso'], S['sn']
print(S['n'], 'iso', {int(i): int((iso == i).sum()) for i in np.unique(iso)})
print('sn pct', np.percentile(sn, [0, 10, 33, 50, 67, 90, 99, 100]))
print(
    'tile75 nan',
    int(np.isnan(S['Xn'][:, 1]).sum()),
    'ew states',
    {s: int((E['state'] == s).sum()) for s in np.unique(E['state'])},
)
for lo in (6400, 12800, 16000):
    m = iso >= lo
    print(
        lo,
        int(m.sum()),
        'sharp',
        int(S['y_a'][m].sum()),
        'bursts',
        len(np.unique(S['grp'][m])),
        'sn med',
        np.median(sn[m]),
    )
print('ord', {k: int((S['ord'] == k).sum()) for k in range(4)})
