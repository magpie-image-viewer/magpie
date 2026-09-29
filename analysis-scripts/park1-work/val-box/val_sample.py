"""Seeded blind-sample draw for the validator's second rating (rule: PLAN.md). Writes pid, sheet, slot only."""
import os as _os, sys as _sys
_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import numpy as np, pandas as pd
EYE = f'{PATHS.RAWS}/park1-work/box/eye/'
OUT = f'{PATHS.RAWS}/park1-work/val-box/'
rng = np.random.default_rng(5150924)
k3 = pd.read_csv(EYE + 'key_S3.csv', usecols=['pid'])          # key order = sheet order
k3['sheet'] = k3.index // 4 + 1; k3['slot'] = k3.index % 4
s3 = k3.sort_values('pid').reset_index(drop=True)
pick3 = s3.iloc[np.sort(rng.choice(len(s3), 29, replace=False))]
k1 = pd.read_csv(EYE + 'key_S1.csv', usecols=['pid', 'kind'])
k1['sheet'] = k1.index // 8 + 1; k1['slot'] = k1.index % 8
s1 = k1[k1.kind == 'head'].sort_values('pid').reset_index(drop=True)
pick1 = s1.iloc[np.sort(rng.choice(len(s1), 16, replace=False))]
pick3[['pid', 'sheet', 'slot']].to_csv(OUT + 'sample_S3.csv', index=False)
pick1[['pid', 'sheet', 'slot']].to_csv(OUT + 'sample_S1.csv', index=False)
print(len(s3), len(pick3), len(s1), len(pick1))
