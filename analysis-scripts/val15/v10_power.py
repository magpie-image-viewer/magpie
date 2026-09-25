"""Power of the primary design (n per cell 20/20 slow, 18/22 medium; exact stratified test, alpha 0.05), own simulation.
Scenarios: (1) the analyst's (rates centred on pooled per-type rates, clipped); (2) TS -2 fixed at the observed per-type
rate and TS +2 lower by delta (a TS +2 penalty, no clipping at 1); (3) batch-7-shaped: TS +2 collapses in slow only;
(4) constant odds ratio."""
import numpy as np
from vlib import exact_strat

rng = np.random.default_rng(1510)
N = [(20, 20), (18, 22)]
P0 = [35 / 40, 18 / 40]
OBS2 = [18 / 20, 9 / 18]          # observed TS -2 rates


def power(q1s, q2s, B=5000):
    rej = 0
    for _ in range(B):
        tb = [(rng.binomial(n1, q1), n1, rng.binomial(n2, q2), n2) for (n1, n2), q1, q2 in zip(N, q1s, q2s)]
        rej += exact_strat(tb)['p2'] < 0.05
    return rej / B


print('(1) analyst scenario (centred on pooled rate, clipped):')
for d in (0.0, 0.20, 0.28, 0.38):
    q1 = [min(1, p + d * n2 / (n1 + n2)) for p, (n1, n2) in zip(P0, N)]
    q2 = [max(0, p - d * n1 / (n1 + n2)) for p, (n1, n2) in zip(P0, N)]
    print('   RD %+.2f: power %.3f  (rates -2 %s, +2 %s)' % (d, power(q1, q2), np.round(q1, 2), np.round(q2, 2)))
print('(2) TS -2 at observed rates, TS +2 lower by delta in both types:')
for d in (0.20, 0.25, 0.30, 0.38):
    q2 = [max(0, p - d) for p in OBS2]
    print('   RD %+.2f: power %.3f' % (d, power(OBS2, q2)))
print('(3) batch-7-shaped: TS +2 slow drops to X, medium unchanged (0.45 both):')
for x in (0.3, 0.5, 0.6, 0.7):
    print('   slow TS+2 %.1f vs TS-2 0.90: power %.3f' % (x, power([0.90, 0.45], [x, 0.45])))
print('(4) medium-only effect, slow 0.875 both:')
for d in (0.2, 0.3, 0.4):
    print('   medium RD %+.2f: power %.3f' % (d, power([0.875, 0.45 + d / 2], [0.875, 0.45 - d / 2])))
