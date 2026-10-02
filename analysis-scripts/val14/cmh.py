import sys

sys.path.insert(0, '.')
import pandas as pd, numpy as np
from math import comb

T = pd.read_pickle('tk14.pkl')
T = T[T.takeoff != '11'].copy()
for col in ['P', 'floor', 'floorgap']:
    T['y'] = T[col].fillna(False).astype(bool).astype(int)
    T['st'] = T.sess.astype(str) + '_' + T.bpair.astype(str)
    # exact conditional distribution of X = sum over strata of -2 stalls, given margins (convolution of hypergeometrics)
    dist = {0: 1.0}
    obs = 0
    E = 0
    MHn = 0
    MHd = 0
    for s, g in T.groupby('st'):
        n1 = (g.ad == -2).sum()
        n2 = (g.ad == 2).sum()
        K = g.y.sum()
        N = n1 + n2
        if n1 == 0 or n2 == 0:
            continue
        a = g[g.ad == -2].y.sum()
        obs += a
        h = {x: comb(n1, x) * comb(n2, K - x) / comb(N, K) for x in range(max(0, K - n2), min(K, n1) + 1)}
        nd = {}
        for u, pu in dist.items():
            for x, px in h.items():
                nd[u + x] = nd.get(u + x, 0) + pu * px
        dist = nd
        MHn += (a * n2 - (K - a) * n1) / N
        MHd += n1 * n2 / N
    p0 = dist[obs]
    p = sum(v for k, v in dist.items() if v <= p0 * (1 + 1e-9))
    pone = sum(v for k, v in dist.items() if k >= obs)
    print(
        f'{col}: exact stratified (block-pair strata, matched only) X={obs} two-sided p={p:.4f} one-sided {pone:.4f}; MH RD {MHn / MHd:.3f}'
    )
