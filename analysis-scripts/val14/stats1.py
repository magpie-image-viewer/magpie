import sys, itertools

sys.path.insert(0, '.')
import pandas as pd, numpy as np
from st import *

T = pd.read_pickle('tk14.pkl')
T = T[T.takeoff != '11'].copy()
for c in ['P', 'floor', 'anyedge', 'skip']:
    T[c] = T[c].fillna(False).astype(bool)
T['m'] = T.ad == -2


def tab(col, D=T):
    a = D[D.m][col].sum()
    na = D.m.sum()
    b = D[~D.m][col].sum()
    nb = (~D.m).sum()
    return a, na, b, nb, fisher(a, na, b, nb)


print('n per arm', T.m.sum(), (~T.m).sum())
for c in ['P', 'floor', 'anyedge', 'skip']:
    print(c, tab(c))
# threshold curves
print('\nrun-length threshold (P rule):')
for L in range(2, 11):
    T['x'] = T.P_len.fillna(0) >= L
    print(L, tab('x')[:4], round(tab('x')[4], 3))
print('\nrun-length threshold (floor rule):')
for L in range(3, 9):
    T['x'] = T.floor_len.fillna(0) >= L
    print(L, tab('x')[:4], round(tab('x')[4], 3))
# length distributions
print(pd.crosstab(T.P_len.fillna(0).astype(int), T.ad))
