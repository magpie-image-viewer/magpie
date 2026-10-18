# PROTOTYPE, not runtime code (eagle 2026-10-19). Paths: MAGPIE_SCRATCH holds eagle-roi/ (this run) and eagle-plevel/ (validate.py score
# cache hcp_scores.json and the stack geometry ugeo.json of 2026-10-18); MAGPIE_REPO is the magpie checkout or worktree.
import os as _os
import sys, math
import numpy as np, pandas as pd

S = _os.environ['MAGPIE_SCRATCH'] + '/eagle-roi/'
N = pd.read_csv(_os.environ['MAGPIE_SCRATCH'] + '/eagle-plevel/N.csv')
N['dir'] = N['path'].str.split('/').str[-2]
N['file'] = N['path'].str.split('/').str[-1]
O = pd.concat([pd.read_csv(S + f'ana/{n}_us.csv').assign(set=n) for n in ('park1', 'park30sep')])
t = pd.concat(
    [
        pd.read_csv(S + f'af-{n}/frames.csv', usecols=['dir', 'file', 'time'], low_memory=False)
        for n in ('park1', 'park30sep')
    ]
)
O = O.merge(t, on=['dir', 'file'], how='left')
M = N.merge(O, on=['dir', 'file'], how='inner')
print('N', len(N), 'matched', len(M), 'capture dates', sorted(set(str(x)[:10] for x in M['time']))[:6])
M.to_csv(S + 'ana/N_us.csv', index=False)
beta, dpix = 0.25, 0.9
M['e0'] = M.us - beta * M.ln - np.log2(np.hypot(dpix, M.airy))
for g, h in M.groupby('grade'):
    print(
        f'{g:7s} n {len(h):3d} e0 q10 {h.e0.quantile(0.1):+.2f} q25 {h.e0.quantile(0.25):+.2f} median {h.e0.median():+.2f} q75 {h.e0.quantile(0.75):+.2f}'
    )
pos = M[M.grade == 'sharp'].e0.values
neg = M[M.grade != 'sharp'].e0.values
print('AUC sharp vs slight/soft, e0(u_s):', round(np.mean([(a < b) + 0.5 * (a == b) for a in pos for b in neg]), 3))
pos = M[M.grade == 'sharp'].uf.values
neg = M[M.grade != 'sharp'].uf.values
print('AUC, u_full (shipped u_hat):', round(np.mean([(a < b) + 0.5 * (a == b) for a in pos for b in neg]), 3))
print('bursts', M.burst_x.nunique() if 'burst_x' in M else M['burst'].nunique())
