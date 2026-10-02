"""Pre-takeoff vs perched-only, and post-takeoff departure (own re-derivation).
TO bursts: t0 from the main stage-1 rater; pre = lens frames j < t0 (needs >= 3), ref = their median; post window = j in
[t0, t0+14], offsets from the pre ref. NT bursts: pseudo-t0 drawn (200x per burst, seed 31) from the empirical t0
distribution of the TO bursts entering the comparison; same windows. Per burst: pre share |o| >= 1 / >= 0.5, pre SD,
post share |o| >= 1 / >= 2. NT values = mean over the pseudo draws. TO - NT: CI by run bootstrap, p by permutation of
the TO/NT label within run and within run x scene. Also box_on_bird split of post frames.
Usage: python3 val_prepost.py > val_prepost.txt"""

import warnings

warnings.filterwarnings('ignore')
import numpy as np, pandas as pd
from val_load import V
from val_stats import boot_runs, perm_within

f = pd.read_pickle(V + 'val_frames.pkl')
rng = np.random.default_rng(31)


def windows(L, t0, N, fl):
    pre = L[L.j < t0]
    if len(pre) < 3:
        return None
    ref = pre.fd2.median()
    dref = 2 * N * 0.03 * ref**2 / fl**2
    op = (pre.fd2.values - ref) / dref
    post = L[(L.j >= t0) & (L.j <= t0 + 14)]
    oq = (post.fd2.values - ref) / dref
    return dict(
        pre1=np.mean(np.abs(op) >= 1),
        pre05=np.mean(np.abs(op) >= 0.5),
        presd=np.std(op, ddof=1),
        post1=np.mean(np.abs(oq) >= 1) if len(oq) else np.nan,
        post2=np.mean(np.abs(oq) >= 2) if len(oq) else np.nan,
        npost=len(oq),
    )


rows = []
TO = f[f.cls == 'TO']
t0s = []
for B, d in TO.groupby('B'):
    L = d[d.fd2.notna()].sort_values('j')
    t0 = int(d.t0.iloc[0])
    w = windows(L, t0, d.fnum.median(), d.fl.median())
    if w is None:
        continue
    t0s.append(t0)
    w.update(B=B, grp='TO', run=d.run.iloc[0], scene=d.scene.iloc[0], t0=t0)
    rows.append(w)
t0s = np.array(t0s)
for B, d in f[f.cls == 'NT'].groupby('B'):
    L = d[d.fd2.notna()].sort_values('j')
    N, fl = d.fnum.median(), d.fl.median()
    acc = []
    for t0 in rng.choice(t0s, 200):
        w = windows(L, int(t0), N, fl)
        if w is not None:
            acc.append(w)
    if not acc:
        continue
    a = pd.DataFrame(acc).mean().to_dict()
    a.update(B=B, grp='NT', run=d.run.iloc[0], scene=d.scene.iloc[0], t0=np.nan)
    rows.append(a)
X = pd.DataFrame(rows)
X['is_to'] = (X.grp == 'TO').astype(int)
runs_both = X.groupby('run').is_to.nunique()
X = X[X.run.isin(runs_both[runs_both == 2].index)].copy()
X['rs'] = X.run.astype(str) + X.scene.astype(str)
print(
    f'TO bursts {int(X.is_to.sum())}, NT bursts {int((1 - X.is_to).sum())}, runs holding both {X.run.nunique()}; t0 median {np.median(t0s)}'
)
for col in ('pre1', 'pre05', 'presd', 'post1', 'post2'):
    x = X[X[col].notna()]
    fn = lambda z: z[z.is_to == 1][col].mean() - z[z.is_to == 0][col].mean()
    st = lambda z, L: z[col].values[L == 1].mean() - z[col].values[L == 0].mean()
    lo, hi, _ = boot_runs(x, fn, 3000)
    _, p1 = perm_within(x, 'is_to', st, 'run', 4000)
    _, p2 = perm_within(x, 'is_to', st, 'rs', 4000)
    print(
        f'  {col:6s} TO {x[x.is_to == 1][col].mean():.3f} NT {x[x.is_to == 0][col].mean():.3f}  diff {fn(x):+.3f} [{lo:+.3f},{hi:+.3f}]  '
        f'p within run {p1:.3f}  within run x scene {p2:.3f}'
    )
for sc in ('ground', 'foliage'):
    x = X[X.scene == sc]
    print(
        f'  scene {sc}: pre1 TO {x[x.is_to == 1].pre1.mean():.3f} (n {int(x.is_to.sum())}) NT {x[x.is_to == 0].pre1.mean():.3f} '
        f'(n {int((1 - x.is_to).sum())}); post1 TO {x[x.is_to == 1].post1.mean():.3f} NT {x[x.is_to == 0].post1.mean():.3f}'
    )
# box_on_bird split of TO post frames
rows = []
for B, d in TO.groupby('B'):
    L = d[d.fd2.notna()].sort_values('j')
    t0 = int(d.t0.iloc[0])
    pre = L[L.j < t0]
    if len(pre) < 3:
        continue
    ref = pre.fd2.median()
    dref = 2 * d.fnum.median() * 0.03 * ref**2 / d.fl.median() ** 2
    post = L[(L.j >= t0) & (L.j <= t0 + 14)].copy()
    post['off1'] = np.abs((post.fd2 - ref) / dref) >= 1
    post['k'] = post.j - t0
    rows.append(post[['B', 'run', 'k', 'off1', 'box_on_bird']])
P = pd.concat(rows)
print(
    '\npost frames by box_on_bird:', P.groupby(P.box_on_bird.fillna('NA')).off1.agg(['size', 'mean']).round(3).to_dict()
)
print('post profile off1 by k:', P.groupby('k').off1.mean().round(2).to_dict())
print('box on bird share by k:', P.groupby('k').box_on_bird.apply(lambda v: np.mean(v == 'yes')).round(2).to_dict())
# per-burst: bursts where box stays on bird for all rated post frames vs not
g = P.groupby('B').agg(bob=('box_on_bird', lambda v: np.mean(v == 'yes')), off=('off1', 'mean'), run=('run', 'first'))
print('burst-level Spearman(bob share, off1 share): %.2f (n %d)' % (g[['bob', 'off']].rank().corr().iloc[0, 1], len(g)))

# --- is 'lens goes where the box goes' more than time since takeoff? stratify by k and within burst
P2 = P[P.box_on_bird.isin(['yes', 'no'])].copy()
P2['no'] = (P2.box_on_bird == 'no').astype(int)
num = den = 0
for k, x in P2.groupby('k'):
    if x.no.nunique() == 2:
        w = len(x)
        num += w * (x[x.no == 1].off1.mean() - x[x.no == 0].off1.mean())
        den += w
print(f'\nk-stratified (no - yes) off1: {num / den:+.3f}')
wb = []
for B, x in P2.groupby('B'):
    if x.no.nunique() == 2:
        wb.append(dict(B=B, run=x.run.iloc[0], d=x[x.no == 1].off1.mean() - x[x.no == 0].off1.mean(), n=len(x)))
wb = pd.DataFrame(wb)
lo, hi, _ = boot_runs(wb, lambda z: z.d.mean(), 3000)
print(
    f'within-burst (no - yes) off1, bursts with both: {wb.d.mean():+.3f} [{lo:+.3f},{hi:+.3f}] (n {len(wb)} bursts, {wb.run.nunique()} runs)'
)
# within burst and k>=3 only
wb2 = []
for B, x in P2[P2.k >= 3].groupby('B'):
    if x.no.nunique() == 2:
        wb2.append(dict(B=B, run=x.run.iloc[0], d=x[x.no == 1].off1.mean() - x[x.no == 0].off1.mean()))
wb2 = pd.DataFrame(wb2)
lo, hi, _ = boot_runs(wb2, lambda z: z.d.mean(), 3000)
print(f'within-burst, k >= 3: {wb2.d.mean():+.3f} [{lo:+.3f},{hi:+.3f}] (n {len(wb2)})')
