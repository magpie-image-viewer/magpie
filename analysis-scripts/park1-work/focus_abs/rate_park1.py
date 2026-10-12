#!/usr/bin/env python3
"""Re-rate every park1 frame with field/focus_abs.py (absolute, noise-robust focus
of the bird in the AF box; no burst reference).

Single-box frames are measured on their AF box; multi-point frames (camera lost
the subject) get band 'lost'. Rows are appended to park1_focus_abs.csv as they
finish, so a restart resumes where it stopped. Progress goes to stdout every 200
frames (run with nohup; tail the log).
"""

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
VIEW = PATHS.SCRATCH
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'park1_focus_abs.csv')
META = ['dir', 'file', 'burst', 'iso', 'af_mode', 'box_kind', 'box_speed', 'af_boxes', 'es', 'es_rel', 'verdict']
FA = ['fa_tile75', 'fa_tiles', 'fa_sn', 'fa_hf', 'fa_p', 'fa_band']


def job(f):
    row = {k: f.get(k) for k in META}
    if f.get('af_mode') != 'single' or not f.get('af_boxes'):
        return dict(row, **{k: '' for k in FA[:-1]}, fa_band='lost')
    try:
        head, jpg = af_bird.read_cr3(os.path.join(RAW, f['dir'], f['file']))
        W, H, _ = tjdec.header(jpg)
        b = [float(v) for v in f['af_boxes'].split(',')]
        R, bb = sharp.region(b, W, H)
        y = tjdec.decode_gray(jpg, R)
        m = focus_abs.measure(y, (bb[0] - R[0], bb[1] - R[1], bb[2] - R[0], bb[3] - R[1]), f['iso'])
    except Exception as e:
        return dict(row, **{k: '' for k in FA[:-1]}, fa_band='error:' + type(e).__name__)
    return dict(row, **m)


def main():
    frames = []
    for d, fn in (('100EOSR5', 'f100.json'), ('101EOSR5', 'f101.json')):
        for f in json.load(open(os.path.join(VIEW, fn)))['frames']:
            frames.append(dict(f, dir=d))
    done = set()
    if os.path.exists(OUT):
        with open(OUT, newline='') as fh:
            done = {(r['dir'], r['file']) for r in csv.DictReader(fh)}
    todo = [f for f in frames if (f['dir'], f['file']) not in done]
    print(f'{len(frames)} frames, {len(done)} already done, {len(todo)} to go', flush=True)
    new = not os.path.exists(OUT)
    t0 = time.time()
    with open(OUT, 'a', newline='') as fh, ProcessPoolExecutor(max(1, os.cpu_count() - 2)) as ex:
        w = csv.DictWriter(fh, fieldnames=META + FA)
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
