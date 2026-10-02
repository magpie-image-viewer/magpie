import sys

sys.path.insert(0, '.')
import pandas as pd, numpy as np, warnings

warnings.filterwarnings('ignore')
from st import *

T = pd.read_pickle('tk14.pkl')
T = T[T.takeoff != '11'].copy()
T['y'] = T.P.fillna(False).astype(bool).astype(int)
T['m'] = T.ad == -2
print('by pos in block:')
print(T.groupby(['pos', 'ad']).y.agg(['sum', 'size']).unstack())
print('by session:')
print(T.groupby(['sess', 'ad']).y.agg(['sum', 'size']).unstack())
T['third'] = pd.cut(T.tmin, [-1, 7.5, 15, 23], labels=['0-7.5', '7.5-15', '15-23'])
print(T.groupby(['third', 'ad']).y.agg(['sum', 'size']).unstack())
# first block of session / first block after long pause
for c in ['zh', 'dof', 'vmax', 'turn', 't_last', 'on_share', 'nfly', 'n_near']:
    a = T[T.y == 1][c]
    b = T[T.y == 0][c]
    print(
        f'{c:9s} stall med {a.median():8.1f}  nostall {b.median():8.1f} | by arm -2 {T[T.m][c].median():8.1f} +2 {T[~T.m][c].median():8.1f}'
    )
# path: stall concordance across the 3 flights of each path? paths flown 2-4 times
P = T.groupby('path').y.agg(['sum', 'size'])
print('path stall counts distribution:')
print(pd.crosstab(P['size'], P['sum']))
# permutation test of path clustering: variance of path sums vs shuffled
rng = np.random.default_rng(7)
obs = P['sum'].var()
y = T.y.values
paths = T.path.values
cnt = 0
for i in range(20000):
    yy = rng.permutation(y)
    cnt += pd.Series(yy).groupby(paths).sum().var() >= obs
print('path clustering perm p', cnt / 20000)
# block 0 details
print(T[T.gblk == 0][['takeoff', 'P_len', 'P_t0', 'P_dur', 'P_mean', 'P_min', 'zh', 'vmax', 't_first', 't_last']])
print(
    T[T.y == 1][['takeoff', 'ad', 'gblk', 'pos', 'P_len', 'P_t0', 'P_mean', 'P_min', 'P_exif', 'P_files']].to_string()
)
