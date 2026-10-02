"""EXIF bin vs strip-predicted bin agreement by lag (lag-specific fit of bin mid on z_focus), strip-ok stills, per batch."""

import sys

sys.path.insert(0, '.')
from vlib import *

S = pd.read_pickle('S.pkl')
pairs = sorted(set(zip(S.fd_lo.dropna(), S.fd_hi.dropna())))
LO = np.array([p[0] for p in pairs]) * 1000
HI = np.array([p[1] for p in pairs]) * 1000
for b in BATCHES:
    g = S[S.batch == b]
    out = []
    for L in (-3, -2, -1, 0):
        Z, LOe = [], []
        for tk, h in g.groupby('tk', sort=False):
            z = h.zf.values
            lo = h.fd_lo.values * 1000
            n = len(h)
            for k in range(n):
                if 0 <= k - L < n and np.isfinite(z[k]) and np.isfinite(lo[k - L]):
                    Z.append(z[k])
                    LOe.append(lo[k - L])
        Z, LOe = np.array(Z), np.array(LOe)
        mid = np.array([(l + HI[np.searchsorted(LO, l)]) / 2 for l in LOe])
        c = np.polyfit(Z, mid, 1)
        pr = np.polyval(c, Z)
        ib = np.clip(np.searchsorted(LO, pr, side='right') - 1, 0, len(LO) - 1)
        ie = np.searchsorted(LO, LOe)
        out.append(f'lag {L:+d}: same bin {np.mean(ib == ie):.3f}, >=2 bins off {np.mean(np.abs(ib - ie) >= 2):.4f}')
    print(f'{b:8} ' + ' | '.join(out))
