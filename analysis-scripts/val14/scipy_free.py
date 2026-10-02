import numpy as np
from math import lgamma


def lbeta(a, b):
    return lgamma(a) + lgamma(b) - lgamma(a + b)


def bbll(k, n, p, rho):
    if rho <= 1e-6:
        return float(np.sum(k * np.log(p) + (n - k) * np.log(1 - p)))
    s = (1 - rho) / rho
    a = p * s
    b = (1 - p) * s
    return float(sum(lbeta(ki + a, ni - ki + b) - lbeta(a, b) for ki, ni in zip(k, n)))
