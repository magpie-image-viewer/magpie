"""Finer MDE grid for the primary test (same simulation as primary15.py: per-type n, rates centred on the pooled
per-type held rate, exact stratified test, two-sided 0.05).  usage: python3 mde15.py > mde15.txt"""

import sys
import numpy as np

sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from lib15 import *

tab = [(18, 20, 17, 20), (9, 18, 9, 22)]
ns = [(n1, n0) for _, n1, _, n0 in tab]
p0 = [(a + c) / (b + e) for a, b, c, e in tab]
rng = np.random.default_rng(151)


def power(delta, B=6000):
    rej = 0
    for _ in range(B):
        tb = []
        for (n1, n0), p in zip(ns, p0):
            q1 = np.clip(p + delta * n0 / (n1 + n0), 0, 1)
            q0 = np.clip(p - delta * n1 / (n1 + n0), 0, 1)
            tb.append((rng.binomial(n1, q1), n1, rng.binomial(n0, q0), n0))
        rej += exact_strat(tb)['p_two'] < 0.05
    return rej / B


for g in [0.0, 0.26, 0.27, 0.28, 0.29, -0.26, -0.27, -0.28, -0.29]:
    print(f'RD {g * 100:+.0f} pts: power {power(g):.3f}')


# medium-only effect (the type where the batch 7 effect could still live): delta only in medium stratum
def power_med(delta, B=6000):
    rej = 0
    for _ in range(B):
        tb = [(rng.binomial(20, p0[0]), 20, rng.binomial(20, p0[0]), 20)]
        n1, n0 = ns[1]
        p = p0[1]
        tb.append(
            (
                rng.binomial(n1, np.clip(p + delta * n0 / (n1 + n0), 0, 1)),
                n1,
                rng.binomial(n0, np.clip(p - delta * n1 / (n1 + n0), 0, 1)),
                n0,
            )
        )
        rej += exact_strat(tb)['p_two'] < 0.05
    return rej / B


for g in [0.3, 0.4, 0.5]:
    print(f'effect only in medium, RD {g * 100:+.0f} pts there: power {power_med(g):.3f}')
