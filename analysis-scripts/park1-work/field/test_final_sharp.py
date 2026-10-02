import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, time

sys.path.insert(0, f'{PATHS.REPO}/field')
import numpy as np, pandas as pd
from concurrent.futures import ProcessPoolExecutor
import importlib, sharp
from auc_dev import auc


def f(a):
    i, box = a
    g = np.load(f'crops/{i}.npy')
    t0 = time.perf_counter()
    r = sharp.measures(g, box)
    r['t'] = time.perf_counter() - t0
    return r


if __name__ == '__main__':
    s = pd.read_pickle('crops_meta.pkl')
    with ProcessPoolExecutor(12) as ex:
        F = pd.DataFrame(list(ex.map(f, list(zip(s.index, s.cbox)), chunksize=8)), index=s.index)
    s = s.drop(columns=[c for c in F.columns if c in s.columns]).join(F)
    a = s.err_box_dof.abs()
    print('time ms median/p90', F.t.median() * 1000, F.t.quantile(0.9) * 1000)
    for c in ['box_es25', 'box_es40', 'box_es60', 'ring_es40', 'box_lapn', 'ring_lapn']:
        print(
            f'{c:10s}',
            '  '.join(
                f"{b} {auc(s[c][(s.batch == b) & (a <= 1)], s[c][(s.batch == b) & (a > 2)]):.3f} nan {s[c][s.batch == b].isna().mean():.3f}"
                for b in ('batch12', 'batch14')
            ),
        )
    s.to_pickle('crops_feats3.pkl')
