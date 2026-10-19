#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-21). Sharpness bias, pass 1: frames of an af_field table on their camera AF box.
"""Pass 1 of the sharpness-bias study for frames outside the pair sets (the owner's crow burst R52_0491-0517, the near-miss
grades N, the local part of the 854 set G, the reference stack 9641-9670, the local park frames). The bursts are the af_field
table's own (field/burst.py group, column burst), so the burst context is the runtime's. Every frame is read exactly as
2026-10-20-pp-score-af.py reads a pair frame (the merged14 inputs on the frame's single camera AF box, the window .npz for the
class map), and this pass adds what pass 2 needs to re-read the box terms on the class sets: the embedded JPEG grey of the same
region (jg_<npz>, for frames on the JPEG box below sn_ref 1.70) and the EXIF row the Diffraction Correction reads.

Labels: none read here.
usage: sb-score.py --frames af/frames.csv --out scores_sb.json --npz DIR --dir NAME=PATH ... [--workers 8] [--only SUBSTRING]"""

import argparse
import importlib.util
import json
import os
import sys
import time
from multiprocessing import Pool

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
os.environ.setdefault('MAGPIE_REPO', REPO)
sys.path.insert(0, REPO)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


AF = _load('ppscoreaf', os.path.join(HERE, '2026-10-20-pp-score-af.py'))
PS = AF.PS
TAG = 'sb1'
ROW_KEYS = ('iso', 'fnum', 'fl', 'fd_mm', 'sensor_diag', 'img_w', 'img_h', 'exp_s', 'Model')


def save_jpeg_grey(path, npz_dir, fn):
    """the embedded JPEG grey of the region the RAW Box grey covers (z['Rd'], JPEG px), next to the window .npz"""
    from field import pairscore, tjdec

    z = np.load(os.path.join(npz_dir, fn))
    row, jpg, _box, _crop = pairscore.frame_row(path)
    jg = tjdec.decode_gray(jpg, tuple(int(v) for v in z['Rd']))
    np.savez_compressed(os.path.join(npz_dir, 'jg_' + fn), jgrey=np.ascontiguousarray(jg, dtype=np.uint8))
    return {k: row.get(k) for k in ROW_KEYS}


def one_burst(job):
    key, paths, npz_dir = job
    PS.NPZ_DIR = npz_dir
    t0 = time.perf_counter()
    try:
        recs = AF.score_burst_af(paths)
    except Exception as e:
        return key, None, repr(e)
    for p, r in zip(paths, recs):
        if r.get('npz'):
            try:
                r['row'] = save_jpeg_grey(p, npz_dir, r['npz'])
            except Exception as e:
                r['jg_error'] = repr(e)
    return key, recs, f'{time.perf_counter() - t0:.0f} s'


def main():
    import pandas as pd

    ap = argparse.ArgumentParser()
    ap.add_argument('--frames', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--npz', required=True)
    ap.add_argument('--workers', type=int, default=8)
    ap.add_argument('--only', default=None)
    ap.add_argument('--dir', action='append', default=[], help='NAME=PATH: the folder of the table column dir')
    a = ap.parse_args()
    dirs = dict(s.split('=', 1) for s in a.dir)
    os.makedirs(a.npz, exist_ok=True)
    f = pd.read_csv(a.frames, low_memory=False)
    f = f[f['file'].astype(str).str.upper().str.endswith('.CR3')]
    cache = json.load(open(a.out)) if os.path.isfile(a.out) else {}
    jobs, meta = [], {}
    for (d, b), g in f.groupby(['dir', 'burst'], sort=False):
        g = g.sort_values('file')
        key = f'SB|{d}|b{int(b)}'
        if a.only and a.only not in key:
            continue
        if key in cache and cache[key].get('v') == TAG:
            continue
        paths = [os.path.join(dirs.get(str(d), str(d)), str(n)) for n in g['file']]
        meta[key] = dict(
            iso=float(g['iso'].iloc[0]) if 'iso' in g else None, names=list(g['file'].astype(str)), paths=paths
        )
        jobs.append((key, paths, a.npz))
    print(f'{len(jobs)} bursts, {sum(len(j[1]) for j in jobs)} frames', flush=True)

    def save():
        with open(a.out + '.new', 'w', encoding='utf-8') as fo:
            json.dump(cache, fo)
        os.replace(a.out + '.new', a.out)

    t0 = time.perf_counter()
    with Pool(a.workers) as pool:
        for i, (key, recs, msg) in enumerate(pool.imap_unordered(one_burst, jobs)):
            if recs is None:
                print('failed', key, msg, flush=True)
                continue
            m = meta[key]
            cache[key] = dict(v=TAG, iso=m['iso'], names=m['names'], paths=m['paths'], frames=recs)
            nbox = sum(r.get('raw') is not None for r in recs)
            print(f'{i + 1}/{len(jobs)} {key}: {len(recs)} frames, {nbox} on an AF box, {msg}', flush=True)
            if (i + 1) % 10 == 0:
                save()
    save()
    print(f'done {time.perf_counter() - t0:.0f} s', flush=True)


if __name__ == '__main__':
    main()
