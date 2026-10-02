import sys

sys.path.insert(0, '.')
import numpy as np
from st import fisher, binom2
from math import erf, sqrt

rng = np.random.default_rng(11)


def tcrit(df):  # two-sided .05
    tab = {
        4: 2.776,
        6: 2.447,
        8: 2.306,
        10: 2.228,
        12: 2.179,
        14: 2.145,
        16: 2.120,
        18: 2.101,
        20: 2.086,
        24: 2.064,
        30: 2.042,
        40: 2.021,
        60: 2.0,
    }
    k = min(tab, key=lambda x: abs(x - df))
    return tab[k]


def sim_block(p1, p2, rho, npairs, bs=5, R=2000):
    hit = 0
    for _ in range(R):
        d = []
        for k in range(npairs):
            r = []
            for p in (p1, p2):
                if rho > 0:
                    s = (1 - rho) / rho
                    q = rng.beta(p * s, (1 - p) * s)
                else:
                    q = p
                r.append(rng.binomial(bs, q) / bs)
            d.append(r[0] - r[1])
        d = np.array(d)
        sd = d.std(ddof=1)
        if sd == 0:
            hit += d.mean() != 0
            continue
        t = d.mean() / (sd / np.sqrt(npairs))
        hit += abs(t) > tcrit(npairs - 1)
    return hit / R


def sim_indep(p1, p2, n, R=2000):
    # matched pairs, independent outcomes: McNemar exact
    hit = 0
    for _ in range(R):
        a = rng.random(n) < p1
        b = rng.random(n) < p2
        x = int((a & ~b).sum())
        y = int((~a & b).sum())
        hit += (x + y > 0) and binom2(x, x + y) < 0.05
    return hit / R


for p1, p2 in [(0.32, 0.16), (0.30, 0.18), (0.25, 0.15)]:
    print(f'\np-2={p1} p+2={p2}')
    for n in [45, 90, 110, 150, 200, 250]:
        print(f'  indep McNemar pairs n={n}: power {sim_indep(p1, p2, n):.2f}')
    for rho in [0.07, 0.14]:
        for npairs in [9, 18, 22, 30, 40]:
            print(
                f'  block rho={rho} blockpairs={npairs} ({npairs * 5}/arm): power {sim_block(p1, p2, rho, npairs, R=1500):.2f}'
            )
