"""Wobble vs settings within session: per-takeoff (F1+F2) episodes per box-on s and any-episode share; bootstrap over takeoffs;
old-page episodes EXIF class at lag -2."""

import sys

sys.path.insert(0, '.')
from vlib import *

E = pd.read_pickle('ep.pkl')
FL = pd.read_pickle('fl.pkl')
C = pd.read_pickle('epclass.pkl')
T = FL.groupby('tk').agg(
    batch=('batch', 'first'),
    ad=('AFAccelDecelTracking', 'first'),
    ts=('AFTrackingSensitivity', 'first'),
    on_s=('on', lambda x: x.sum() / 30),
    sc=('scen', lambda x: x.mode().iloc[0]),
)
T['n_ep'] = E.groupby('tk').size().reindex(T.index).fillna(0)
T['rate'] = T.n_ep / T.on_s.clip(lower=1 / 30)
T['any'] = T.n_ep > 0
rng = np.random.default_rng(1)
for b, col in (('batch13', 'ad'), ('batch14', 'ad'), ('batch15', 'ts')):
    g = T[(T.batch == b) & (T.on_s >= 0.3)]
    A = g[g[col] == -2]
    B = g[g[col] == 2]
    for m in ('rate', 'any'):
        d = B[m].mean() - A[m].mean()
        bs = [
            B[m].values[rng.integers(0, len(B), len(B))].mean() - A[m].values[rng.integers(0, len(A), len(A))].mean()
            for _ in range(3000)
        ]
        lo, hi = np.quantile(bs, [0.025, 0.975])
        print(
            f'{b} {col} +2 - -2 ({len(B)}/{len(A)}): {m:4} -2 {A[m].mean():.2f} +2 {B[m].mean():.2f} diff {d:+.2f} [{lo:+.2f}, {hi:+.2f}]  MDE~{2.8 * (hi - lo) / 3.92:.2f}'
        )
print(
    '\nold-page episodes, EXIF class at lag -2:',
    C[~C.batch.isin(SIM2)][['batch', 'kind', 'ex-2', 'pr', 'amp']].to_string(index=False),
)
