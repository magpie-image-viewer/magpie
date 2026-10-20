#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-22). Low-ISO pair set result, exploratory add-on: Green Detail and Burst Octaves.
"""Green Detail (gd_z) and Burst Octaves (bl_rel) of every frame of the low-ISO pair set items, on the item's pinned Pair Rating
crop with the item's registration, exactly as the Pair Rating page computes them (field/pairscore.score_burst, its GD / BO part:
the frame's own noise line from framenoise.measure_file, the burst median where a frame has none; regdetail.region_gd on the
registered crop; bandladder.burst_scores over the frames of the burst with the pooled noise line). The Fusion part is not rerun.

Label free: no picks are read. The crop and the per-frame shift come from the builder's score cache (the same crop and shift the
page wrote into picks.csv; checked equal on the rows read for the census).

usage: lr-gdbo.py --set SET.json --cache t1_scores.json --cache t2_scores.json --out gdbo.json [--part K/N]"""

import argparse
import json
import math
import os
import sys
import time

import numpy as np

REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)
sys.path.insert(0, REPO)


def score_item(paths, crop, reg):
    """per frame (gd_z, bl_rel) of one burst on its crop; reg per frame (dy, dx) in half sensor px (pairs.Burst.reg)"""
    from field import bandladder, framenoise, rawcrop, regdetail

    x0, y0, side = (int(v) for v in crop.split(','))
    own = []
    for p in paths:
        try:
            r = framenoise.measure_file(p, rawcrop.info(p))
            own.append((float(r['a']), float(r['b_g'])) if r['status'] == 0 and math.isfinite(r['a']) else None)
        except Exception:
            own.append(None)
    got = [v for v in own if v]
    fill = (float(np.median([v[0] for v in got])), float(np.median([v[1] for v in got]))) if got else None
    noise = [v or fill for v in own]
    gd, bl = [None] * len(paths), [None] * len(paths)
    for k, p in enumerate(paths):
        if noise[k] is None or reg[k] is None:
            continue
        dy, dx = reg[k]
        sx, sy = x0 + 2 * int(dx), y0 + 2 * int(dy)
        try:
            g = regdetail.region_gd(p, rawcrop.info(p), noise[k], sx, sy, side=side)
        except Exception:
            g = None
        if g:
            v = g.get('gd_z')
            gd[k] = float(v) if v is not None and math.isfinite(float(v)) else None
            if g.get('bl'):
                b = g['bl']
                bl[k] = (np.asarray(b['E'], float), np.asarray(b['mloc'], float), np.asarray(b['m'], float), noise[k])
    rel = [None] * len(paths)
    have = [k for k in range(len(paths)) if bl[k] is not None]
    if have:
        ab = bandladder.pool_noise(
            np.array([bl[k][3][0] for k in have], float), np.array([bl[k][3][1] for k in have], float)
        )
        if ab is not None and len(have) >= bandladder.MIN_BURST:
            _x, r = bandladder.burst_scores(
                np.array([bl[k][0] for k in have]),
                np.array([bl[k][1] for k in have]),
                np.array([bl[k][2] for k in have]),
                ab[0],
                ab[1],
            )
            for k, v in zip(have, r):
                rel[k] = float(v) if v is not None and math.isfinite(float(v)) else None
    return gd, rel


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--set', required=True)
    ap.add_argument('--cache', action='append', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--part', default='0/1')
    a = ap.parse_args()
    k_part, n_part = (int(x) for x in a.part.split('/'))
    items = json.load(open(a.set))['bursts']
    by_paths = {}
    for c in a.cache:
        for e in json.load(open(c)).values():
            by_paths[tuple(os.path.realpath(p) for p in e['paths'])] = e
    out = json.load(open(a.out)) if os.path.isfile(a.out) else {}
    for n, it in enumerate(items):
        if n % n_part != k_part or it['id'] in out:
            continue
        paths = [f['path'] for f in it['frames']]
        e = by_paths[tuple(os.path.realpath(p) for p in paths)]
        t0 = time.perf_counter()
        gd, bl = score_item(paths, e['crop'], e['reg'])
        out[it['id']] = dict(names=[os.path.basename(p) for p in paths], gd_z=gd, bl_rel=bl)
        print(f'{it["id"]}: {len(paths)} frames, {time.perf_counter() - t0:.1f} s', flush=True)
        with open(a.out + '.new', 'w') as f:
            json.dump(out, f)
        os.replace(a.out + '.new', a.out)


if __name__ == '__main__':
    main()
