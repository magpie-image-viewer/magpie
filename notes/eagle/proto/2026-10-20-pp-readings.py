#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Edge / texture push-pull, pass 2: the class map and class-masked readings.
"""Pass 2 of the push-pull evaluation: for every cached frame of pass 1 (2026-10-20-pp-score.py) with a saved window, the tile
class map and the class-masked readings of 2026-10-20-pp-lib.py (summary()), plus a parity reading: the RAW Edge Width of the
whole window by rawedge.read_numpy with the same slope (must equal the cached x_E where the runtime read one), and the library
Box Edges readings of the RAW Box grey on the class sets (box_readings).

Noise inputs: the shot slope a is the window's own Frame Noise estimate (as the runtime's RAW Edge Width), else the frame's noise
line of the cache; b_g (the green read variance for the Detail SNR) is the cache's noise line, as the harness's Detail SNR.

Labels: none read here.
usage: pp-readings.py --scores scores.json --npz DIR --out pp.json [--workers 8] [--only CK_SUBSTRING]"""

import argparse
import importlib.util
import json
import math
import os
import sys
import time
from multiprocessing import Pool

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, REPO)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


PP = _load('pplib', os.path.join(HERE, '2026-10-20-pp-lib.py'))
NPZ = None
TILE_COVER_BOX = 0.5  # a 160 px box-edge tile counts for a class set when the set covers at least this share of it


def grey_mask(cm, z, classes):
    """bool image on the RAW Box grey (z['grey'], region z['Rd'] in JPEG px) of the class-map tiles in `classes`, cut to the
    measured box: plane px (i, j) of the window sits at sensor (origin + 2 (j, i)), JPEG = sensor - crop offset"""
    g = z['grey']
    Rd, (ox, oy), (cl, ct) = z['Rd'], z['origin'], z['crop']
    M = np.zeros(g.shape, bool)
    sel = np.isin(cm['cls'], list(classes))
    for (i0, i1, j0, j1), on in zip(cm['grid'], sel):
        if on:
            x0, x1 = int(ox + 2 * j0 - cl - Rd[0]), int(ox + 2 * j1 - cl - Rd[0])
            y0, y1 = int(oy + 2 * i0 - ct - Rd[1]), int(oy + 2 * i1 - ct - Rd[1])
            M[max(y0, 0) : max(y1, 0), max(x0, 0) : max(x1, 0)] = True
    b = z['box'] - np.r_[Rd[:2], Rd[:2]]
    inside = np.zeros(g.shape, bool)
    inside[max(b[1], 0) : b[3], max(b[0], 0) : b[2]] = True
    return M & inside, inside, tuple(int(v) for v in b)


def box_readings(cm, z, iso):
    """the library Box Edges readings of the RAW Box grey restricted to class sets: t75_* the 75 % quantile of the qualified
    160 px tile values (the es_q75 behind fa_tile75, before the Diffraction Correction) over the tiles a set covers by at least
    TILE_COVER_BOX (heatbox edge_map: the scored kernel's own tiles), and n50_* the edge steepness es_n50 of the subject-mode
    call (sharp_mask, no occluder rejection) with the set as the mask. Sets: full (the whole box: the control, same code
    path), foc (EDGE + TEXTURE), edge (EDGE)"""
    from field import heatlib_box, subject_cpu

    out = {}
    g = np.ascontiguousarray(z['grey'], np.uint8)
    if z['box'][0] < 0:
        return out
    sets = dict(full=None, foc=(PP.EDGE, PP.TEXTURE), edge=(PP.EDGE,))
    masks = {}
    for nm, cls in sets.items():
        if cls is None:
            _m, inside, b = grey_mask(cm, z, ())
            masks[nm] = inside
        else:
            masks[nm], _inside, b = grey_mask(cm, z, cls)
    try:
        h = heatlib_box.edge_map(g, b, float(iso))
        t = h['tiles']
        out['t75_scored'] = float(h['scored']['es_q75'])
        for nm, M in masks.items():
            vals = []
            for tt in t:
                if tt['qualified'] != 1:
                    continue
                cov = (
                    M[tt['y0'] : tt['y1'], tt['x0'] : tt['x1']].mean()
                    if tt['y1'] > tt['y0'] and tt['x1'] > tt['x0']
                    else 0.0
                )
                if cov >= TILE_COVER_BOX:
                    vals.append(float(tt['value']))
            out['t75_' + nm] = float(np.percentile(vals, 75)) if vals else math.nan
            out['nt_' + nm] = len(vals)
    except Exception as e:
        out['t75_error'] = repr(e)
    for nm, M in masks.items():
        try:
            if M.sum() < 32 * 32:
                out['n50_' + nm] = math.nan
                continue
            sm = subject_cpu.mask_features(g, (0, 0), (0, 0, g.shape[1], g.shape[0], M), float(iso), reject=False)
            v = sm.get('sm_es_n50_all')
            out['n50_' + nm] = float(v) if v is not None and math.isfinite(float(v)) else math.nan
        except Exception as e:
            out['n50_error'] = repr(e)
    return out


def one(job):
    """the summary of one frame: job = (ck, k, npz file, noise line (a, b_g) or None, npz folder, ISO)"""
    from field import rawedge

    ck, k, fn, noise, npz_dir, iso = job
    try:
        z = np.load(os.path.join(npz_dir, fn))
        a = float(z['a_own'])
        if not (math.isfinite(a) and a > 0) and noise:
            a = float(noise[0])
        b_g = float(noise[1]) if noise and noise[1] is not None else float(z['obv'][1])
        win, ph, org = z['win'], z['ph'], tuple(int(round(float(v))) for v in z['origin'])
        blk, wht, obv = [float(v) for v in z['black']], float(z['white']), [float(v) for v in z['obv']]
        t0 = time.perf_counter()
        r = PP.readings(win, ph, org, blk, wht, a, obv, b_g)
        out = PP.summary(r)
        if 'grey' in z.files:
            out.update(box_readings(r['cm'], z, iso if iso else float(z['iso'])))
        whole = rawedge.read_numpy(win, ph, org, a, obv, blk, wht)
        out['x_E_whole'] = whole['x_E'] if whole['x_E'] is not None else math.nan
        out['a_used'] = a
        out['ms'] = 1e3 * (time.perf_counter() - t0)
        return ck, k, out
    except Exception as e:
        return ck, k, dict(error=repr(e))


def main():
    global NPZ
    ap = argparse.ArgumentParser()
    ap.add_argument('--scores', required=True)
    ap.add_argument('--npz', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--workers', type=int, default=8)
    ap.add_argument('--only', default=None)
    a = ap.parse_args()
    NPZ = a.npz
    cache = json.load(open(a.scores))
    jobs = []
    for ck, e in cache.items():
        if a.only and a.only not in ck:
            continue
        for k, fr in enumerate(e['frames']):
            if fr.get('npz') and fr.get('raw') is not None:
                jobs.append((ck, k, fr['npz'], fr.get('noise'), NPZ, (fr.get('exif') or {}).get('iso') or e.get('iso')))
    print(f'{len(jobs)} frames', flush=True)
    out = {ck: [None] * len(e['frames']) for ck, e in cache.items()}
    t0 = time.perf_counter()
    with Pool(a.workers) as pool:
        for i, (ck, k, r) in enumerate(pool.imap_unordered(one, jobs, chunksize=4)):
            out[ck][k] = r
            if (i + 1) % 200 == 0:
                print(f'{i + 1} frames, {time.perf_counter() - t0:.0f} s', flush=True)
    with open(a.out, 'w', encoding='utf-8') as f:
        json.dump(out, f)
    print('done', flush=True)


if __name__ == '__main__':
    main()
