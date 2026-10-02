from math import comb


def fisher_exact(t):
    (a, b), (c, d) = t
    n = a + b + c + d
    r1 = a + b
    c1 = a + c
    P = lambda x: comb(c1, x) * comb(n - c1, r1 - x) / comb(n, r1)
    p0 = P(a)
    return None, sum(P(x) for x in range(max(0, r1 - (n - c1)), min(r1, c1) + 1) if P(x) <= p0 * (1 + 1e-9))
