import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, os

sys.path.insert(0, PATHS.REPO)
sys.path.insert(0, f'{PATHS.REPO}/field')
import numpy as np, pandas as pd
from concurrent.futures import ProcessPoolExecutor
from core.af_bird import read_cr3
import tjdec

SSD = PATHS.DATA
OUT = 'crops'


def one(a):
    i, batch, f, box = a
    jpg = (
        read_cr3(os.path.join(SSD, batch, f))[1]
        if not f.endswith('JPG')
        else open(os.path.join(SSD, batch, f), 'rb').read()
    )
    x0, y0, x1, y1 = map(float, box.split(','))
    m = min(0.5 * max(x1 - x0, y1 - y0), 400) + 12
    R = tuple(int(round(v)) for v in (max(0, x0 - m), max(0, y0 - m), x1 + m, y1 + m))
    g = tjdec.decode_gray(jpg, R)
    np.save(f'{OUT}/{i}.npy', g)
    return (x0 - R[0], y0 - R[1], x1 - R[0], y1 - R[1])


if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    ds = [pd.read_pickle(p) for p in ('dev_b12_joined.pkl', 'dev_b14_joined.pkl')]
    d = pd.concat(ds)
    d['abin'] = pd.cut(d.err_box_dof.abs(), [0, 0.5, 1, 1.5, 2, 3, 5, 100])
    rng = np.random.default_rng(1)
    s = d.groupby(['batch', 'abin'], observed=True, group_keys=False).apply(
        lambda g: g.sample(min(len(g), 110), random_state=1)
    )
    s = s.reset_index(drop=True)
    with ProcessPoolExecutor(12) as ex:
        boxes = list(ex.map(one, [(i, r.batch, r.file, r.af_boxes) for i, r in s.iterrows()], chunksize=4))
    s['cbox'] = boxes
    s.to_pickle('crops_meta.pkl')
    print(len(s), s.groupby(['batch', 'abin'], observed=True).size())
