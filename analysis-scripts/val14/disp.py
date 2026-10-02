import sys

sys.path.insert(0, '.')
import pandas as pd, numpy as np

T = pd.read_pickle('tk14.pkl')
T = T[T.takeoff != '11'].copy()
rng = np.random.default_rng(9)
for col in ['P', 'floor']:
    T['y'] = T[col].fillna(False).astype(bool).astype(int)
    for cellby in [['ad'], ['ad', 'sess']]:
        T['cell'] = T[cellby].astype(str).agg('_'.join, axis=1)

        def stat(y):
            D = T.assign(y=y)
            pc = D.groupby('cell').y.transform('mean')
            g = D.groupby('gblk')
            k = g.y.sum()
            n = g.y.size()
            p = g.apply(lambda x: pc[x.index].mean())
            v = n * p * (1 - p)
            m = v > 0
            return (((k - n * p) ** 2)[m] / v[m]).sum()

        obs = stat(T.y.values)
        cnt = 0
        R = 4000
        y = T.y.values.copy()
        cells = T.cell.values
        for _ in range(R):
            yy = y.copy()
            for c in np.unique(cells):
                i = np.where(cells == c)[0]
                yy[i] = rng.permutation(yy[i])
            cnt += stat(yy) >= obs
        print(col, 'cells by', cellby, 'block dispersion chi2 %.1f (18 blocks) perm p %.3f' % (obs, cnt / R))
