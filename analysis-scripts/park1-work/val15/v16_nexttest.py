"""Sample size for the proposed next test (two arms, exact test stratified by 2 sessions, alpha 0.05 two-sided),
own simulation; also the literal-schedule check for batch 15 and CI width scaling for a same-plane twig rerun."""

import numpy as np
from vlib import exact_strat, load, flights_by_time

rng = np.random.default_rng(16)


def power(p1, p2, n_per_arm, B=3000):
    h = n_per_arm // 2
    rej = 0
    for _ in range(B):
        tb = [(rng.binomial(h, p1), h, rng.binomial(h, p2), h) for _ in range(2)]
        rej += exact_strat(tb)['p2'] < 0.05
    return rej / B


for p1, p2 in ((0.9, 0.6), (0.9, 0.7), (0.1, 0.4), (0.1, 0.3), (0.05, 0.25)):
    print(
        'rates %.2f vs %.2f:' % (p1, p2),
        '  '.join('n/arm %d: %.2f' % (n, power(p1, p2, n)) for n in (30, 40, 50, 60, 80)),
    )
# CI width scaling for a bigger same-plane rerun
print(
    'same-plane rerun: CI half-width now ~18 pts at 80 takeoffs; for +-10 pts need ~%d takeoffs'
    % round(80 * (18 / 10) ** 2)
)
rows = load('batch15')
fls = flights_by_time(rows)
ts = [f[0]['TS'] for f in fls]
lit = [-2 if (k // 2) % 2 == 0 else 2 for k in range(len(ts))]
print(
    'batch 15 flights matching the literal ABAB-by-2 schedule from -2:',
    sum(a == b for a, b in zip(ts, lit)),
    'of',
    len(ts),
)
dt = (fls[-1][-1]['T'] - fls[0][0]['T']) / len(fls)
print(
    'batch 15 mean time per flight %.1f s; stills per flight %.1f; MB per flight ~%.0f'
    % (dt, np.mean([len(f) for f in fls]), 6.9 * np.mean([len(f) for f in fls]))
)
