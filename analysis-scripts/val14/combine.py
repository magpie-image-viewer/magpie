import sys

sys.path.insert(0, '.')
import numpy as np
from math import comb, erf, sqrt

rng = np.random.default_rng(2)


def post_diff(data, a0=1.0, n=200000):
    # independent Beta(1,1) per batch x arm; power prior a0 on batch 13; common-effect summary = precision-weighted mean of per-batch RD draws
    rds = []
    ws = []
    for (k1, n1, k2, n2), w in data:
        p1 = rng.beta(1 + w * k1, 1 + w * (n1 - k1), n)
        p2 = rng.beta(1 + w * k2, 1 + w * (n2 - k2), n)
        rds.append(p1 - p2)
    return rds


def exact_strat(tabs):
    dist = {0: 1.0}
    obs = 0
    for k1, n1, k2, n2 in tabs:
        K = k1 + k2
        N = n1 + n2
        obs += k1
        h = {x: comb(n1, x) * comb(n2, K - x) / comb(N, K) for x in range(max(0, K - n2), min(K, n1) + 1)}
        nd = {}
        for u, pu in dist.items():
            for x, px in h.items():
                nd[u + x] = nd.get(u + x, 0) + pu * px
        dist = nd
    return sum(v for k, v in dist.items() if k >= obs)


b14P = (14, 44, 7, 45)
b14F = (14, 44, 8, 45)
b13all = (4, 26, 0, 18)
b13dart = (3, 5, 0, 4)
b13strict = (2, 26, 0, 18)
for nm, tabs in [
    ('b14 P alone', [b14P]),
    ('b13 all + b14 P', [b13all, b14P]),
    ('b13 darts + b14 P', [b13dart, b14P]),
    ('b13 strict + b14 P', [b13strict, b14P]),
    ('b13 all + b14 floor(gap-honest)', [b13all, b14F]),
]:
    print(
        f'{nm:32s} exact batch-stratified one-sided p {exact_strat(tabs):.4f}  (takeoff-level, ignores block clustering)'
    )
# Bayesian: pooled RD under exchangeable... simple: average of per-batch RD weighted by n
for nm, data in [
    ('b14 only', [(b14P, 1)]),
    ('b13 darts(a0=1)+b14', [(b13dart, 1), (b14P, 1)]),
    ('b13 all(a0=0.5)+b14', [(b13all, 0.5), (b14P, 1)]),
]:
    rds = post_diff(data)
    w = np.array([d[0][1] + d[0][3] for d in data], float) * np.array([d[1] for d in data])
    w /= w.sum()
    rd = sum(wi * r for wi, r in zip(w, rds))
    print(
        f'{nm:24s} P(RD>0) {np.mean(rd > 0):.3f}  RD median {np.median(rd):.3f} 95% [{np.percentile(rd, 2.5):.3f},{np.percentile(rd, 97.5):.3f}]'
    )
