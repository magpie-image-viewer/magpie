#!/usr/bin/env python3
"""Add focus_abs.outline_blur (fa_ob, fa_obn) to every single-box park1 frame, for the
f4 -> f5 viewer cache migration (migrate_cache_f5.py). Same region and box as
rate_park1.py. Appends to park1_ob.csv as frames finish, so a restart resumes."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import os, sys, json, time, csv
import numpy as np
from concurrent.futures import ProcessPoolExecutor, as_completed

sys.path.insert(0, PATHS.REPO)
from core import af_bird
from field import tjdec, sharp, focus_abs

RAW = f'{PATHS.RAWS}/shoots/park1'
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'park1_ob.csv')


def job(f):
    row = dict(dir=f['dir'], file=f['file'])
    try:
        head, jpg = af_bird.read_cr3(os.path.join(RAW, f['dir'], f['file']))
        W, H, _ = tjdec.header(jpg)
        b = [float(v) for v in f['af_boxes'].split(',')]
        R, bb = sharp.region(b, W, H)
        y = tjdec.decode_gray(jpg, R).astype(np.float32)
        box = (bb[0] - R[0], bb[1] - R[1], bb[2] - R[0], bb[3] - R[1])
        x0, y0, x1, y1 = (int(round(v)) for v in box)
        x0, y0, x1, y1 = max(2, x0), max(2, y0), min(y.shape[1] - 2, x1), min(y.shape[0] - 2, y1)
        if x1 - x0 < 32 or y1 - y0 < 32:
            return dict(row, fa_ob='', fa_obn=0)
        ob, n = focus_abs.outline_blur(y, (x0, y0, x1, y1), focus_abs.noise_sigma(y))
        return dict(row, fa_ob=ob, fa_obn=n)
    except Exception as e:
        return dict(row, fa_ob='', fa_obn='error:' + type(e).__name__)


def main():
    import pandas as pd

    fa = pd.read_csv(os.path.join(HERE, 'park1_focus_abs.csv'))
    fa = fa[fa.fa_band != 'lost']
    frames = fa[['dir', 'file', 'af_boxes']].to_dict('records')
    done = set()
    if os.path.exists(OUT):
        with open(OUT, newline='') as fh:
            done = {(r['dir'], r['file']) for r in csv.DictReader(fh)}
    todo = [f for f in frames if (f['dir'], f['file']) not in done and isinstance(f['af_boxes'], str)]
    print(f'{len(frames)} frames, {len(done)} done, {len(todo)} to go', flush=True)
    new = not os.path.exists(OUT)
    t0 = time.time()
    with open(OUT, 'a', newline='') as fh, ProcessPoolExecutor(max(1, os.cpu_count() - 2)) as ex:
        w = csv.DictWriter(fh, fieldnames=['dir', 'file', 'fa_ob', 'fa_obn'])
        if new:
            w.writeheader()
        futs = [ex.submit(job, f) for f in todo]
        for n, fu in enumerate(as_completed(futs), 1):
            w.writerow(fu.result())
            if n % 200 == 0 or n == len(todo):
                fh.flush()
                el = time.time() - t0
                print(f'{n}/{len(todo)}  {el / 60:.1f} min  eta {el / n * (len(todo) - n) / 60:.1f} min', flush=True)
    print('DONE', flush=True)


if __name__ == '__main__':
    main()
