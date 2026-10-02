"""Box-switch (head<->body) rate per box-on second by setting, per takeoff, within batch; bootstrap over takeoffs."""

import sys

sys.path.insert(0, '.')
from vlib import *

FL = pd.read_pickle('fl.pkl')
rows = []
for tk, h in FL.groupby('tk'):
    o = h.on.values
    rel = h.af_box_rel.values
    sw = sum(
        o[k] and o[k - 1] and np.isfinite(rel[k]) and np.isfinite(rel[k - 1]) and ((rel[k] < 0.8) != (rel[k - 1] < 0.8))
        for k in range(1, len(h))
    )
    pairs = sum(o[k] and o[k - 1] for k in range(1, len(h)))
    rows.append(
        dict(
            tk=tk,
            batch=h.batch.iloc[0],
            ad=h.AFAccelDecelTracking.iloc[0],
            ts=h.AFTrackingSensitivity.iloc[0],
            sw=sw,
            pairs=pairs,
            head_share=np.nanmean(rel[o] < 0.8) if o.any() else np.nan,
        )
    )
T = pd.DataFrame(rows)
T = T[T.pairs >= 10]
T['rate'] = T.sw / (T.pairs / 30)
rng = np.random.default_rng(3)
for b, col in (('batch7', 'ts'), ('batch15', 'ts'), ('batch13', 'ad'), ('batch14', 'ad'), ('batch7', 'ad')):
    g = T[T.batch == b]
    A = g[g[col] == -2]
    B = g[g[col] == 2]
    if len(A) < 3 or len(B) < 3:
        continue
    for m in ('rate', 'head_share'):
        bs = [
            B[m].values[rng.integers(0, len(B), len(B))].mean() - A[m].values[rng.integers(0, len(A), len(A))].mean()
            for _ in range(3000)
        ]
        print(
            f'{b} {col}: {m:10} -2 {A[m].mean():.2f} (n {len(A)})  +2 {B[m].mean():.2f} (n {len(B)})  diff {B[m].mean() - A[m].mean():+.2f} {np.round(np.quantile(bs, [0.025, 0.975]), 2)}'
        )
