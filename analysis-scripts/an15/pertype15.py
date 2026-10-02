"""Per-type risk differences with Newcombe (hybrid Wilson score) 95% CIs, primary data (flights 5-84), and batch 7
slow / medium for comparison.  usage: python3 pertype15.py > pertype15.txt"""

import math


def wilson(x, n, z=1.96):
    p = x / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return c - h, c + h


def newcombe(x1, n1, x0, n0):
    p1, p0 = x1 / n1, x0 / n0
    l1, u1 = wilson(x1, n1)
    l0, u0 = wilson(x0, n0)
    d = p1 - p0
    return d, d - math.sqrt((p1 - l1) ** 2 + (u0 - p0) ** 2), d + math.sqrt((u1 - p1) ** 2 + (p0 - l0) ** 2)


for lab, x1, n1, x0, n0 in [
    ('batch 15 slow   (primary data)', 18, 20, 17, 20),
    ('batch 15 medium (primary data)', 9, 18, 9, 22),
    ('batch 7 slow', 3, 3, 0, 3),
    ('batch 7 medium', 1, 3, 0, 3),
    ('batch 7 all types (af_compare, all crossings)', 6, 16, 0, 16),
]:
    d, lo, hi = newcombe(x1, n1, x0, n0)
    print(
        f'{lab:48} TS -2 {x1}/{n1} vs TS +2 {x0}/{n0}: RD {d * 100:+.0f} pts, Newcombe 95% CI [{lo * 100:+.0f}, {hi * 100:+.0f}]'
    )
