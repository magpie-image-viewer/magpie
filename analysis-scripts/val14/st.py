from math import comb
import numpy as np


def fisher(a, na, b, nb):
    K = a + b
    N = na + nb
    p = lambda x: comb(na, x) * comb(nb, K - x) / comb(N, K)
    p0 = p(a)
    return min(1, sum(p(x) for x in range(max(0, K - nb), min(K, na) + 1) if p(x) <= p0 * (1 + 1e-9)))


def binom2(k, n):  # exact two-sided sign test, p=.5
    p0 = comb(n, k) / 2**n
    return min(1, sum(comb(n, x) / 2**n for x in range(n + 1) if comb(n, x) / 2**n <= p0 * (1 + 1e-9)))
