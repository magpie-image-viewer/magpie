"""Beta-binomial (block = cluster) LRT for arm effect, grid MLE; Bayesian hierarchical posterior of RD."""

import sys

sys.path.insert(0, '.')
import pandas as pd, numpy as np
from math import lgamma

T = pd.read_pickle('tk14.pkl')
T = T[T.takeoff != '11'].copy()
col = sys.argv[1] if len(sys.argv) > 1 else 'P'
T['y'] = T[col].fillna(False).astype(bool).astype(int)
B = T.groupby('gblk').agg(ad=('ad', 'first'), n=('y', 'size'), k=('y', 'sum'))
from scipy_free import *

k1 = B[B.ad == -2].k.values
n1 = B[B.ad == -2].n.values
k2 = B[B.ad == 2].k.values
n2 = B[B.ad == 2].n.values
ps = np.linspace(0.01, 0.8, 159)
rs = np.concatenate([[0], np.linspace(0.005, 0.6, 120)])
best1 = (
    max((bbll(k1, n1, p1, r) + bbll(k2, n2, p2, r), p1, p2, r) for r in rs for p1 in ps for p2 in ps[::1] if True)
    if False
    else None
)
# faster: for each rho, optimise p1,p2 separately
L1 = -1e9
arg1 = None
L0 = -1e9
arg0 = None
for r in rs:
    a = max((bbll(k1, n1, p, r), p) for p in ps)
    b = max((bbll(k2, n2, p, r), p) for p in ps)
    if a[0] + b[0] > L1:
        L1 = a[0] + b[0]
        arg1 = (a[1], b[1], r)
    c = max((bbll(k1, n1, p, r) + bbll(k2, n2, p, r), p) for p in ps)
    if c[0] > L0:
        L0 = c[0]
        arg0 = (c[1], r)
from math import erf, sqrt

lr = 2 * (L1 - L0)
p = 1 - erf(sqrt(lr / 2))  # chi2 1df survival
print(
    f'{col}: BB MLE p-2 {arg1[0]:.3f} p+2 {arg1[1]:.3f} rho {arg1[2]:.3f}; null p {arg0[0]:.3f} rho {arg0[1]:.3f}; LR {lr:.2f} p {p:.3f}'
)
# profile: LRT at fixed rho values
for r in [0, 0.05, 0.1, 0.2]:
    a = max((bbll(k1, n1, p, r), p) for p in ps)
    b = max((bbll(k2, n2, p, r), p) for p in ps)
    c = max((bbll(k1, n1, p, r) + bbll(k2, n2, p, r), p) for p in ps)
    lr = 2 * (a[0] + b[0] - c[0])
    print(f'  rho={r}: LR {lr:.2f} p {1 - erf(sqrt(lr / 2)):.3f}')
# Bayesian: flat priors on p1,p2 in grid, rho prior uniform on [0,0.5]; posterior of RD and P(p-2>p+2)
G = np.linspace(0.005, 0.8, 80)
R = np.linspace(0, 0.5, 26)
post = np.zeros((80, 80))
for r in R:
    l1 = np.array([bbll(k1, n1, p, r) for p in G])
    l2 = np.array([bbll(k2, n2, p, r) for p in G])
    post += np.exp(l1[:, None] + l2[None, :] - 50)
post /= post.sum()
RD = G[:, None] - G[None, :]
print(
    '  Bayes (flat, rho~U[0,.5]) P(p-2>p+2)=%.3f' % post[RD > 0].sum(),
    ' RD median %.3f' % np.interp(0.5, np.cumsum(post.ravel()[np.argsort(RD.ravel())]), np.sort(RD.ravel())),
    ' 95%% CrI [%.3f, %.3f]'
    % tuple(np.interp([0.025, 0.975], np.cumsum(post.ravel()[np.argsort(RD.ravel())]), np.sort(RD.ravel()))),
)
