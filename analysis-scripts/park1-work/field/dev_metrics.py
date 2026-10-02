import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, os, time

sys.path.insert(0, PATHS.REPO)
sys.path.insert(0, f'{PATHS.REPO}/field')
import numpy as np, pandas as pd
from concurrent.futures import ProcessPoolExecutor
from core.af_bird import read_cr3
import tjdec, sharp

SSD = PATHS.DATA


def one(args):
    batch, f, boxes = args
    p = os.path.join(SSD, batch, f)
    try:
        if f.lower().endswith('.jpg'):
            jpg = open(p, 'rb').read()
        else:
            jpg = read_cr3(p)[1]
        bs = [tuple(map(float, b.split(','))) for b in boxes.split(';')]
        if len(bs) != 1:
            return dict(batch=batch, file=f, err='multi')
        x0, y0, x1, y1 = bs[0]
        m = min(0.5 * max(x1 - x0, y1 - y0), 400) + 2
        W, H, _ = tjdec.header(jpg)
        R = (max(0, x0 - m), max(0, y0 - m), min(W, x1 + m), min(H, y1 + m))
        R = tuple(int(round(v)) for v in R)
        t0 = time.perf_counter()
        y = tjdec.decode_gray(jpg, R)
        tdec = time.perf_counter() - t0
        t1 = time.perf_counter()
        r = sharp.measures(y, (x0 - R[0], y0 - R[1], x1 - R[0], y1 - R[1]))
        r['t_meas'] = time.perf_counter() - t1
        t2 = time.perf_counter()
        r.update(sharp.edge_sharp(y, (x0 - R[0], y0 - R[1], x1 - R[0], y1 - R[1])))
        r['t_es'] = time.perf_counter() - t2
        r.update(batch=batch, file=f, t_dec=tdec, npx=y.size)
        return r
    except Exception as e:
        return dict(batch=batch, file=f, err=str(e))


if __name__ == '__main__':
    out = sys.argv[1]
    batches = sys.argv[2:]
    todo = []
    for b in batches:
        fn = f'{PATHS.REPO}/cr3/{b}/bird_edgefix_frames.csv'
        if not os.path.exists(fn):
            fn = f'{PATHS.REPO}/cr3/{b}/bird_frames.csv'
        d = pd.read_csv(fn, low_memory=False)
        d = d[d.af_boxes.notna()]
        todo += [(b, f, bx) for f, bx in zip(d.file, d.af_boxes)]
    t0 = time.time()
    with ProcessPoolExecutor(int(os.environ.get('NJ', 12))) as ex:
        rows = list(ex.map(one, todo, chunksize=8))
    print(len(rows), 'frames', time.time() - t0, 's', file=sys.stderr)
    pd.DataFrame(rows).to_csv(out, index=False)
