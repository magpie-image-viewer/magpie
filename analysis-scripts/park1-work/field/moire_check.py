import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys

sys.path.insert(0, f'{PATHS.REPO}/field')
import numpy as np, pandas as pd
from concurrent.futures import ProcessPoolExecutor
import sharp
from auc_dev import auc


def box3(a):
    p = np.pad(a, 1, mode='edge')
    return sum(p[i : i + a.shape[0], j : j + a.shape[1]] for i in range(3) for j in range(3)) / 9


def grid_energy(g, b):
    """share of fine-scale energy at the pixel-grid period: energy removed by a 3x3 box blur
    relative to the total detail energy (1 - var(blur residual)...)"""
    x0, y0, x1, y1 = (int(v) for v in b)
    y = g[y0:y1, x0:x1].astype(np.float32)
    r = y - box3(y)
    return float((r[2:-2, 2:-2] ** 2).mean())


def one(a):
    i, box = a
    g = np.load(f'crops/{i}.npy').astype(np.float32)
    m0 = sharp.measures(g, box)
    m1 = sharp.measures(box3(g), box)
    gb = sharp._bin2(g)
    m2 = sharp.measures(gb, tuple(v / 2 for v in box))
    return dict(
        es=m0['box_es40'],
        es_blur3=m1['box_es40'],
        es_bin2=m2['box_es40'],
        es60=m0['box_es60'],
        es60_blur3=m1['box_es60'],
        lapn=m0['box_lapn'],
        lapn_blur3=m1['box_lapn'],
        hf_resid=grid_energy(g, box),
    )


if __name__ == '__main__':
    s = pd.read_pickle('crops_meta.pkl')
    with ProcessPoolExecutor(8) as ex:
        F = pd.DataFrame(list(ex.map(one, list(zip(s.index, s.cbox)), chunksize=8)), index=s.index)
    s = s.join(F, rsuffix='_m')
    a = s.err_box_dof.abs()
    for c in F.columns:
        print(
            f'{c:11s}',
            '  '.join(
                f"{b} AUC {auc(s[c][(s.batch == b) & (a <= 1)], s[c][(s.batch == b) & (a > 2)]):.3f}"
                for b in ('batch12', 'batch14')
            ),
        )
    s['abin'] = pd.cut(a, [0, 0.5, 1, 2, 3, 100]).astype(str)
    print(s.groupby('abin')[['es', 'es_blur3', 'es_bin2', 'lapn', 'lapn_blur3', 'hf_resid']].median().round(3))
    print('rank corr es vs es_blur3', s[['es', 'es_blur3']].corr('spearman').iloc[0, 1].round(3))
