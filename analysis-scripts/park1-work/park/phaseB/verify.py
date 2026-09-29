"""Independent re-derivation of the phase-B primary (does not use common.burst_table): reads the raw CSVs directly,
rebuilds the sample and per-burst shares, and computes the EXACT two-sided permutation p by full enumeration of all
C(n, n_TS+2) label splits. Must reproduce primary.txt. Usage: python3 verify.py > verify.txt"""
import os as _os, sys as _sys
_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import itertools
import numpy as np, pandas as pd

W = f'{PATHS.RAWS}/park1-work/'
key = pd.read_csv(W + 'park/blind_key.csv', dtype={'id': str})
b1 = pd.concat([pd.read_csv(W + f'park_blind/ratings_bursts_R{r}.csv', dtype={'id': str}) for r in range(1, 5)])
b1 = b1.merge(key[['id', 'B', 'set']], on='id')          # each burst appears once across the 4 main files
assert b1.id.is_unique and len(b1) == 238
tk = b1[b1.takeoff == 'yes'].sort_values('B').B.iloc[:2].tolist()
smp = b1[b1.set.isin(['TS-2 AD+2', 'TS+2 AD+2']) & (b1.takeoff == 'yes') & (b1.af_on_bird_pre == 'yes') & b1.t0.notna() &
         ~b1.B.isin(tk)]
s2 = pd.concat([pd.read_csv(W + f'park_blind/stage2/stage2_ratings_S{s}.csv', dtype={'id': str}) for s in range(1, 5)])
s2 = s2[s2.kind == 'frame'].merge(smp[['id', 't0', 'set', 'B']], on='id')
s2 = s2[(s2.frame >= s2.t0) & (s2.frame <= s2.t0 + 14) & s2.rating.isin(['sharp', 'soft'])]
per = s2.groupby(['id', 'rater']).agg(n=('rating', 'size'), sh=('rating', lambda v: (v == 'sharp').mean()),
                                      set=('set', 'first'), B=('B', 'first')).reset_index()
bur = per.groupby('id').agg(n=('n', 'mean'), sh=('sh', 'mean'), set=('set', 'first'), B=('B', 'first'))
bur = bur[bur.n >= 5]
print('first two takeoffs (B):', tk)
print('n per arm:', bur.groupby('set').size().to_dict(), 'means:', bur.groupby('set').sh.mean().round(4).to_dict())
y = bur.sh.values
g = (bur.set == 'TS+2 AD+2').values.astype(int)
obs = y[g == 1].mean() - y[g == 0].mean()
n, k = len(y), g.sum()
tot = y.sum()
cnt = allc = 0
for c in itertools.combinations(range(n), k):
    s1 = y[list(c)].sum()
    d = s1 / k - (tot - s1) / (n - k)
    allc += 1
    cnt += abs(d) >= abs(obs) - 1e-12
print(f'diff {obs:+.4f}; exact two-sided permutation p {cnt / allc:.4f} over {allc} splits')
print('per-burst B:share', {int(B): round(v, 3) for B, v in zip(bur.B, bur.sh)})
