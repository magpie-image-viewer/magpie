"""Last 0.1 s before takeoff: late (last 3 steps before t0) minus early (earlier pre steps) mean |step| in DOF (pre-ref DOF),
TO vs NT pseudo-t0 (200 draws per NT burst from the TO t0 distribution, t0 >= 5 so that early has >= 1 step). Run bootstrap.
Usage: python3 val_did.py > val_did.txt"""

import warnings

warnings.filterwarnings('ignore')
import numpy as np, pandas as pd
from val_load import V
from val_stats import boot_runs

f = pd.read_pickle(V + 'val_frames.pkl')
rng = np.random.default_rng(41)


def ld(L, t0, N, fl):
    pre = L[L.j < t0]
    if len(pre) < 5:
        return None
    ref = pre.fd2.median()
    dref = 2 * N * 0.03 * ref**2 / fl**2
    jj = pre.j.values
    x = pre.fd2.values / dref
    sg = pre.seg.values
    st = np.abs(np.diff(x))
    ok = (np.diff(jj) == 1) & (sg[1:] == sg[:-1])
    jend = jj[1:]
    late = st[ok & (jend >= t0 - 3)]
    early = st[ok & (jend < t0 - 3)]
    if len(late) == 0 or len(early) == 0:
        return None
    return late.mean() - early.mean()


rows = []
t0s = []
for B, d in f[f.cls == 'TO'].groupby('B'):
    L = d[d.fd2.notna()].sort_values('j')
    t0 = int(d.t0.iloc[0])
    v = ld(L, t0, d.fnum.median(), d.fl.median())
    if v is not None:
        rows.append(dict(B=B, run=d.run.iloc[0], g=1, v=v))
        t0s.append(t0)
for B, d in f[f.cls == 'NT'].groupby('B'):
    L = d[d.fd2.notna()].sort_values('j')
    vs = [ld(L, int(t), d.fnum.median(), d.fl.median()) for t in rng.choice(t0s, 200)]
    vs = [v for v in vs if v is not None]
    if vs:
        rows.append(dict(B=B, run=d.run.iloc[0], g=0, v=np.mean(vs)))
X = pd.DataFrame(rows)
rb = X.groupby('run').g.nunique()
X = X[X.run.isin(rb[rb == 2].index)]
fn = lambda z: z[z.g == 1].v.mean() - z[z.g == 0].v.mean()
lo, hi, _ = boot_runs(X, fn, 3000)
print(
    f'TO {int(X.g.sum())} bursts: late-early {X[X.g == 1].v.mean():+.3f}; NT {int((1 - X.g).sum())}: {X[X.g == 0].v.mean():+.3f}; '
    f'DiD {fn(X):+.3f} [{lo:+.3f},{hi:+.3f}]'
)
