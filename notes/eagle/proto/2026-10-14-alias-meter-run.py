# PROTOTYPE, not runtime code. eagle, 2026-10-14. numpy only.
"""Alias Meter on the Pair Rating set: per-frame readings on the pair crop (registered, as field/pairs.py cut it) and on
the AF box, written to OUT/frames.csv. The estimator is 2026-10-14-alias-meter.py (same folder).

  source <magpie-data>/agent-env.sh
  $MAGPIE_PY notes/eagle/proto/2026-10-14-alias-meter-run.py [--limit N] [--jobs 8] [--out DIR]

Inputs (read only): <magpie-data>/pair-sets/rate-2026-10.json, _scratch/pair-check/picks-4.csv (the user's picks: crop
and registration per frame), _scratch/r1-weights/frames_u.csv (pair-scale u per frame), _scratch/r1-weights/af/frames.csv
(AF box per frame, af_field.py of merged11). RAW files are only read (crxfast decode of windows).

Crop: the burst's current crop "x,y,480" (sensor px of the reference frame's crop) and the frame's registration (dy, dx)
in half px, so the frame's crop starts at (x + 2 dx, y + 2 dy) sensor px. A margin of 32 sensor px is decoded around it
and cut off after filtering.
"""

import argparse
import csv
import importlib.util
import json
import math
import os
import sys
from multiprocessing import Pool

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, REPO)
DATA = os.path.join(os.path.dirname(REPO), 'magpie-data')
SET = os.path.join(DATA, 'pair-sets', 'rate-2026-10.json')
PICKS = os.path.join(DATA, '_scratch', 'pair-check', 'picks-4.csv')
FRAMES_U = os.path.join(DATA, '_scratch', 'r1-weights', 'frames_u.csv')
AF = os.path.join(DATA, '_scratch', 'r1-weights', 'af', 'frames.csv')
TRUSTED = ('pr3-png', 'pr4-png', 'pr5-png', 'pr6-png')
MARGIN = 32  # sensor px decoded around a region

_spec = importlib.util.spec_from_file_location(
    'am', os.path.join(os.path.dirname(__file__), '2026-10-14-alias-meter.py')
)
am = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(am)


def burst_key(item):
    p0 = item['frames'][0]['path']
    return f'{os.path.basename(os.path.dirname(p0))}/{os.path.basename(p0)}+{len(item["frames"])}'


def crops_of_picks():
    """(burst key, frame name) -> (x0, y0, size) sensor px of the frame's crop, from the burst's current crop and the
    frame's last registration with that crop"""
    rows = list(csv.DictReader(open(PICKS, newline='')))
    by = {}
    for r in rows:
        if r['pipeline'] in TRUSTED and r['pick'] in ('L', 'R', 'T'):
            by.setdefault(r['burst'], []).append(r)
    out = {}
    for key, rs in by.items():
        crop, part = rs[-1]['crop'], rs[-1]['part']
        x, y, s = (int(v) for v in crop.split(','))
        for r in rs:
            if r['crop'] != crop:
                continue
            ra, rb = r['reg'].split('/')
            for nm, rg in ((r['a'], ra), (r['b'], rb)):
                if nm.startswith('anchor:'):
                    continue
                dy, dx = (int(v) for v in rg.split(','))
                out[(key, nm)] = (x + 2 * dx, y + 2 * dy, s, part)
    return out


def region_reading(path, inf, ab, x0, y0, size):
    """readings of one sensor region [x0, x0 + size)^2 (even origin)"""
    from field import rawcrop, rawedge

    x0, y0 = int(x0) & ~1, int(y0) & ~1
    wx, wy = x0 - MARGIN, y0 - MARGIN
    S = size + 2 * MARGIN
    win = rawcrop.sensor(path, wx, wy, wx + S, wy + S)
    pl, off = rawedge.planes_of(win, inf['ph'], (wx, wy), inf['black'])
    G1, G2 = pl['G1'], pl['G2']
    o2 = off['G2']
    wmb = inf['white'] - max(inf['black'])
    M = am.alias_maps(G1, G2, o2, ab[0], ab[1], white_mb=wmb, margin=MARGIN // 2)
    r = am.readings(M)
    if r is None:
        return {}
    r['mean_m'] = float(M['m'].mean())
    r['gain'] = float(M['gain'])
    return r


def job(t):
    from field import framenoise, rawcrop

    out = dict(t['row'])
    try:
        inf = rawcrop.info(t['path'])
        nz = framenoise.measure_file(t['path'], inf)
        ab = (float(nz['a']), float(nz['b_g']))
        out.update(iso=inf['iso'], a=ab[0], b=ab[1])
        if t.get('crop'):
            x, y, s, part = t['crop']
            r = region_reading(t['path'], inf, ab, x, y, s)
            out.update({f'c_{k}': v for k, v in r.items()}, part=part)
        if t.get('box'):
            cx, cy, w, h = t['box']
            cl, ct, _cw, _ch = inf['crop']
            side = int(max(256, min(768, max(w, h))))
            x0 = cl + cx - side / 2
            y0 = ct + cy - side / 2
            r = region_reading(t['path'], inf, ab, x0, y0, side)
            out.update({f'b_{k}': v for k, v in r.items()})
    except Exception as e:  # report and continue
        out['err'] = f'{type(e).__name__}: {e}'
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--jobs', type=int, default=8)
    ap.add_argument('--out', default=os.path.join(DATA, '_scratch', 'alias-meter'))
    a = ap.parse_args()
    S = json.load(open(SET))['bursts']
    U = list(csv.DictReader(open(FRAMES_U)))
    crops = crops_of_picks()
    afrows = {(r['dir'], r['file']): r for r in csv.DictReader(open(AF))}
    tasks = []
    for r in U:
        it = S[int(r['item']) - 1]
        key = burst_key(it)
        path = next(f['path'] for f in it['frames'] if os.path.basename(f['path']) == r['frame'])
        d = os.path.basename(os.path.dirname(path))
        ar = afrows.get((d, r['frame']))
        box = None
        if ar and ar.get('box_cx'):
            try:
                box = tuple(float(ar[k]) for k in ('box_cx', 'box_cy', 'box_w', 'box_h'))
            except ValueError:
                box = None
        row = dict(r, burst=key, path=path)
        tasks.append(dict(row=row, path=path, crop=crops.get((key, r['frame'])), box=box))
    if a.limit:
        tasks = tasks[: a.limit]
    os.makedirs(a.out, exist_ok=True)
    with Pool(a.jobs) as p:
        res = []
        for k, o in enumerate(p.imap(job, tasks, chunksize=2)):
            res.append(o)
            if k % 25 == 0:
                print(k, o.get('frame'), o.get('c_A2'), o.get('err', ''), flush=True)
    cols = []
    for o in res:
        for k in o:
            if k not in cols:
                cols.append(k)
    fn = os.path.join(a.out, 'frames.csv' if not a.limit else 'frames_sample.csv')
    with open(fn, 'w', newline='') as f:
        w = csv.DictWriter(f, cols)
        w.writeheader()
        w.writerows(res)
    print('wrote', fn, len(res))


if __name__ == '__main__':
    main()
