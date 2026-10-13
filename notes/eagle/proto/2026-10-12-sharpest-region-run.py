# PROTOTYPE, not runtime code. eagle, 2026-10-12. numpy only. Read only on every CR3.
"""Sharpest Region on real frames: full decode of the whole JPEG area, the block map, the region, timing.

Usage: py.sh 2026-10-12-sharpest-region-run.py LIST.tsv OUT.jsonl JOBS
  LIST.tsv: path <TAB> af_boxes <TAB> raw_a_used (fallback a when the frame's own Frame Noise fails) per line.
Per frame one JSON line: path, iso, a, a_src, tile maps (log2 s and se of all blocks, per tile), tile states, the region
(whole frame), the region restricted to the AF box grown by one tile on every side ("box region"), the AF box in tile
units, timings. Units: log2 s in sensor px; tile = 128 half px = 256 sensor px; tile (ty, tx) covers JPEG px
[256 tx, 256 tx + 256) x [256 ty, 256 ty + 256) (the window starts at the JPEG crop origin, rounded down to even)."""

import importlib.util
import json
import math
import os
import sys
import time
from multiprocessing import Pool

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', '..'))
spec = importlib.util.spec_from_file_location('sr', os.path.join(HERE, '2026-10-12-sharpest-region.py'))
SR = importlib.util.module_from_spec(spec)
spec.loader.exec_module(SR)
from field import rawcrop, rawedge as RE, rawgate  # noqa: E402

TILE_PX = 2 * SR.TILE_B * SR.BLOCK  # 256 sensor px


def restricted(EM, keep):
    """pick_region on a copy of the map with the tiles outside `keep` (bool tile mask) switched off"""
    em = dict(EM)
    em['tstate'] = np.where(keep, EM['tstate'], 0)
    return SR.pick_region(em)


def one(job):
    path, boxes, a_fb = job
    t0 = time.perf_counter()
    try:
        rd = rawgate._noise_read(path, dict(af_boxes=boxes, af_mode='single'))
    except Exception as e:  # noqa: BLE001
        return dict(path=path, err=f'noise: {e}')
    inf, obv, est = rd['inf'], rd['obv'], rd['est']
    a = float(est.get('a', math.nan)) if isinstance(est, dict) else math.nan
    a_src = 'frame'
    if not (math.isfinite(a) and a > 0):
        a, a_src = float(a_fb), 'table'
    cl, ct, cw, ch = inf['crop']
    x0, y0 = cl & ~1, ct & ~1
    t1 = time.perf_counter()
    win = rawcrop.sensor(path, x0, y0, x0 + (cw & ~1), y0 + (ch & ~1))
    t2 = time.perf_counter()
    planes, off = RE.planes_of(win, inf['ph'], (x0, y0), inf['black'])
    del win
    bd = {nm: float(obv[q]) for q, nm in enumerate(RE.NAMES)}
    wmb = {nm: float(inf['white']) - float(inf['black'][q]) for q, nm in enumerate(RE.NAMES)}
    EM = SR.block_energies(planes, a, bd, off, wmb)
    t3 = time.perf_counter()
    Y, SE = SR.tile_map(EM, None)
    reg = SR.pick_region(EM)
    bx = [int(v) for v in boxes.split(';')[0].split(',')]
    # AF box in tile units (JPEG px -> tile), grown by one tile
    nty, ntx = EM['tstate'].shape
    tb = (bx[0] // TILE_PX, bx[1] // TILE_PX, bx[2] // TILE_PX, bx[3] // TILE_PX)
    keep = np.zeros((nty, ntx), bool)
    keep[max(tb[1] - 1, 0) : tb[3] + 2, max(tb[0] - 1, 0) : tb[2] + 2] = True
    breg = restricted(EM, keep)
    t4 = time.perf_counter()
    return dict(
        path=path,
        iso=inf['iso'],
        a=a,
        a_src=a_src,
        af_tiles=tb,
        Y=np.where(np.isfinite(Y), np.round(Y, 4), None).tolist(),
        SE=np.where(np.isfinite(SE), np.round(SE, 4), None).tolist(),
        tstate=EM['tstate'].tolist(),
        region=reg,
        box_region=breg,
        ms=dict(noise=1e3 * (t1 - t0), decode=1e3 * (t2 - t1), map=1e3 * (t3 - t2), pick=1e3 * (t4 - t3)),
    )


def main():
    lst, out, jobs = sys.argv[1], sys.argv[2], int(sys.argv[3])
    done = set()
    if os.path.exists(out):
        done = {json.loads(l)['path'] for l in open(out)}
    work = []
    for line in open(lst):
        p, bx, a = line.rstrip('\n').split('\t')
        if p not in done:
            work.append((p, bx, float(a) if a else math.nan))
    with Pool(jobs, maxtasksperchild=20) as pool, open(out, 'a') as f:
        for r in pool.imap_unordered(one, work):
            f.write(json.dumps(r, default=lambda o: o if not isinstance(o, tuple) else list(o)) + '\n')
            f.flush()


if __name__ == '__main__':
    main()
