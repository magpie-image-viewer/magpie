"""Robustness of the primary stall contrast: session-stratified MH, leave-one-block-out, drop first block of each
session, distance (z_head) and time, logistic regression stall ~ AD + session + z_head. usage: python3 robust14.py"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import pickle, collections, numpy as np, sys, itertools

sys.path.insert(0, f'{PATHS.SCRATCH}/val13')
from fisher import fisher_exact

SP = f'{PATHS.SCRATCH}/opus14'
D = pickle.load(open(f'{SP}/sec14.pkl', 'rb'))
rng = np.random.default_rng(143)


def rate(L, v='P'):
    a = [o[v] for o in L if o['ad'] == -2]
    b = [o[v] for o in L if o['ad'] == 2]
    return sum(a), len(a), sum(b), len(b)


def mh(L, key, v='P'):
    num = den = 0
    nn = dd = 0
    for s in set(key(o) for o in L):
        k1, n1, k2, n2 = rate([o for o in L if key(o) == s], v)
        if n1 and n2:
            w = n1 * n2 / (n1 + n2)
            num += w * (k2 / n2 - k1 / n1)
            den += w
            # MH odds ratio pieces
            N = n1 + n2
            nn += k1 * (n2 - k2) / N
            dd += k2 * (n1 - k1) / N
    return num / den, (dd / nn if nn else np.nan)


for v in ('P', 'S_floor'):
    rd, orr = mh(D, lambda o: o['sess'], v)
    bs = []
    for _ in range(3000):
        L = [D[i] for i in rng.integers(0, len(D), len(D))]
        try:
            bs.append(mh(L, lambda o: o['sess'], v)[0])
        except ZeroDivisionError:
            pass
    print(
        f"{v}: session-stratified MH RD {rd * 100:+.1f} pts [{np.percentile(bs, 2.5) * 100:+.1f}, {np.percentile(bs, 97.5) * 100:+.1f}], MH OR(+2 vs -2) {orr:.2f}"
    )
print('\nleave-one-block-out (P):')
for g in sorted(set(o['gblock'] for o in D)):
    L = [o for o in D if o['gblock'] != g]
    k1, n1, k2, n2 = rate(L)
    print(
        f"  drop block {g:2d} (AD {[o['ad'] for o in D if o['gblock'] == g][0]:+d}): -2 {k1}/{n1}  +2 {k2}/{n2}  RD {(k2 / n2 - k1 / n1) * 100:+.1f}  Fisher p {fisher_exact([[k1, n1 - k1], [k2, n2 - k2]])[1]:.3f}"
    )
L = [o for o in D if o['block'] != 0]
k1, n1, k2, n2 = rate(L)
print(
    f"drop first block of each session: -2 {k1}/{n1}  +2 {k2}/{n2}  RD {(k2 / n2 - k1 / n1) * 100:+.1f}  Fisher p {fisher_exact([[k1, n1 - k1], [k2, n2 - k2]])[1]:.3f}"
)
L = [o for o in D if o['gblock'] != 0]
k1, n1, k2, n2 = rate(L)
print(
    f"drop block 0 only:                -2 {k1}/{n1}  +2 {k2}/{n2}  RD {(k2 / n2 - k1 / n1) * 100:+.1f}  Fisher p {fisher_exact([[k1, n1 - k1], [k2, n2 - k2]])[1]:.3f}"
)
# stall vs z_head and time
zh = np.array([o['zh'] for o in D])
y = np.array([o['P'] for o in D], float)
ad = np.array([o['ad'] for o in D])
tm = np.array([o['tmin'] for o in D])
ses = np.array([o['sess'] for o in D])
print('\nstall rate by z_head tercile (both arms):')
q = np.quantile(zh, [1 / 3, 2 / 3])
for i, (lo, hi) in enumerate(((0, q[0]), (q[0], q[1]), (q[1], 9e9))):
    m = (zh >= lo) & (zh < hi)
    print(
        f"  {lo:5.0f}-{min(hi, 9999):5.0f} mm: all {y[m].mean():.2f} (n {m.sum()})  -2 {y[m & (ad == -2)].sum():.0f}/{(m & (ad == -2)).sum()}  +2 {y[m & (ad == 2)].sum():.0f}/{(m & (ad == 2)).sum()}"
    )
print('stall rate by time quarter:')
for i in range(4):
    m = (tm >= i * 5.6) & (tm < (i + 1) * 5.6 + (i == 3))
    print(
        f"  {i * 5.6:4.1f}-{(i + 1) * 5.6:4.1f} min: -2 {y[m & (ad == -2)].sum():.0f}/{(m & (ad == -2)).sum()}  +2 {y[m & (ad == 2)].sum():.0f}/{(m & (ad == 2)).sum()}  mean z_head -2 {np.median(zh[m & (ad == -2)]) if (m & (ad == -2)).any() else np.nan:.0f} +2 {np.median(zh[m & (ad == 2)]) if (m & (ad == 2)).any() else np.nan:.0f}"
    )


# logistic regression (Newton) stall ~ AD(+2) + session + z_head/100 + tmin/10; bootstrap CI
def logit(X, y, it=50):
    b = np.zeros(X.shape[1])
    for _ in range(it):
        p = 1 / (1 + np.exp(-X @ b))
        W = p * (1 - p) + 1e-9
        H = X.T @ (X * W[:, None]) + 1e-6 * np.eye(X.shape[1])
        b += np.linalg.solve(H, X.T @ (y - p))
    return b


for nm, X in (
    ('AD + session + z_head', np.c_[np.ones(len(y)), ad == 2, ses, (zh - 890) / 100]),
    ('AD + time + z_head', np.c_[np.ones(len(y)), ad == 2, tm / 10, (zh - 890) / 100]),
):
    X = X.astype(float)
    b = logit(X, y)
    bs = [logit(X[j], y[j])[1] for j in (rng.integers(0, len(y), len(y)) for _ in range(2000))]
    print(
        f"logit {nm}: AD(+2) log-OR {b[1]:+.2f} [{np.percentile(bs, 2.5):+.2f}, {np.percentile(bs, 97.5):+.2f}]  OR {np.exp(b[1]):.2f}; other coefs {np.round(b[2:], 2)}"
    )
