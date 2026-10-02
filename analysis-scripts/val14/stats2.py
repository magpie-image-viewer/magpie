import sys, itertools

sys.path.insert(0, '.')
import pandas as pd, numpy as np, warnings

warnings.filterwarnings('ignore')
from st import *

T = pd.read_pickle('tk14.pkl')
T = T[T.takeoff != '11'].copy()
for c in ['P', 'floor', 'anyedge']:
    T[c] = T[c].fillna(False).astype(bool)
T['m'] = T.ad == -2
col = sys.argv[1] if len(sys.argv) > 1 else 'P'
T['y'] = T[col].astype(int)
# block table
B = T.groupby('gblk').agg(
    ad=('ad', 'first'), n=('y', 'size'), k=('y', 'sum'), sess=('sess', 'first'), bp=('bpair', 'first')
)
print(B.T.to_string())
# block permutation, 9 vs 9, statistic = pooled rate diff and mean-of-block-rate diff
obs1 = T[T.m].y.mean() - T[~T.m].y.mean()
blks = B.index.values
lab = (B.ad == -2).values


def stat(sel):
    a = B[sel]
    b = B[~sel]
    return a.k.sum() / a.n.sum() - b.k.sum() / b.n.sum(), (a.k / a.n).mean() - (b.k / b.n).mean()


o = stat(lab)
c1 = c2 = N = 0
for comb_ in itertools.combinations(range(18), 9):
    s = np.zeros(18, bool)
    s[list(comb_)] = True
    x = stat(s)
    N += 1
    c1 += abs(x[0]) >= abs(o[0]) - 1e-12
    c2 += abs(x[1]) >= abs(o[1]) - 1e-12
print(
    f'{col}: obs pooled RD {o[0]:.3f}, block-mean RD {o[1]:.3f}; block perm p pooled {c1 / N:.3f}, block-mean {c2 / N:.3f} (N={N})'
)


# ANOVA ICC across blocks within arm
def icc(D):
    g = D.groupby('gblk').y
    k = g.ngroups
    n = len(D)
    ni = g.size().values
    msb = sum(ni * (g.mean().values - D.y.mean()) ** 2) / (k - 1)
    msw = sum(((D.y - g.transform('mean')) ** 2)) / (n - k)
    n0 = (n - sum(ni**2) / n) / (k - 1)
    return (msb - msw) / (msb + (n0 - 1) * msw)


D = T.copy()
D['y'] = D.y - D.groupby('m').y.transform('mean') + D.y.mean()  # arm-centred
print('ICC (arm-centred) %.3f' % icc(D), ' -2 only %.3f' % icc(T[T.m]), ' +2 only %.3f' % icc(T[~T.m]))
# matched pairs
M = T.pivot_table(index=['sess', 'bpair', 'path'], columns='ad', values='y').dropna()
M = M.reset_index()
print('matched pairs', len(M), 'block pairs', M.groupby(['sess', 'bpair']).ngroups)
b = int(((M[-2] == 1) & (M[2] == 0)).sum())
c = int(((M[-2] == 0) & (M[2] == 1)).sum())
print(
    f'-2 {int(M[-2].sum())}/{len(M)} +2 {int(M[2].sum())}/{len(M)} discordant {b} vs {c} McNemar exact p {binom2(b, b + c):.4f}'
)
# cluster sign flip over block pairs (difference of means)
C = M.groupby(['sess', 'bpair']).apply(lambda x: (x[-2] - x[2]).mean())
print(C.round(2).to_dict())
vals = C.values
cnt = 0
for sg in itertools.product([1, -1], repeat=len(vals)):
    cnt += abs(np.mean(vals * np.array(sg))) >= abs(vals.mean()) - 1e-12
print('cluster sign-flip p %.3f (n clusters %d, min p %.4f)' % (cnt / 2 ** len(vals), len(vals), 2 / 2 ** len(vals)))
# cluster-level t via jackknife-ish: t-test on 7 cluster diffs
print(
    'cluster mean diff %.3f sd %.3f t %.2f'
    % (vals.mean(), vals.std(ddof=1), vals.mean() / (vals.std(ddof=1) / np.sqrt(len(vals))))
)
# paired pooled permutation with pair swaps restricted within cluster? -> equivalent to McNemar. Leave-one-cluster-out McNemar
for key, x in M.groupby(['sess', 'bpair']):
    R = M.drop(x.index)
    b = int(((R[-2] == 1) & (R[2] == 0)).sum())
    c = int(((R[-2] == 0) & (R[2] == 1)).sum())
    print(' drop cluster', key, 'discordant', b, c, 'p %.3f' % binom2(b, b + c))
