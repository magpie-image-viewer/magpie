#!/usr/bin/env python3
"""Dump the per-edge-point widths of analysis-scripts/fieldlib/sharp2.focus for the cached screen crops at each noise level,
so that any summary statistic (median, low percentiles, strongest edges, width at a fixed edge length)
can be evaluated offline.

usage: python3 analysis-scripts/sharp2/evalpts.py --out FILE.pkl [--split dev|test|all]
                                                  [--levels 0,3200,6400,12800,100000,112800] [-j N] [--kw JSON]
Output: list of dicts (id, level, w float16 array, a float16 array, per_fit, side, sn, n, cov) pickled.
Noise injection: evalset.noisy (identical fields to evalset.py).
Level >= 200000: 'clutter' stress (defocused background in the box): everything outside the central
half-width x half-height rectangle of the box (25 % of the box area) is replaced by the crop blurred with a
Gaussian of sigma CLUT_S px (soft mask, sigma 2 px), then noise of ISO level - 200000 is added. The
in-focus label (focus error at the box centre) stays valid: part of the box is still sharp, which is the
field question 'is any part of the bird in the AF box sharp'.
"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import argparse, json, os, pickle, sys, time
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, PATHS.REPO)
sys.path.insert(0, f'{PATHS.REPO}/analysis-scripts/fieldlib')  # research modules (sharp2, validate_screen)
import evalset as E  # noqa: E402
import sharp2 as S2  # noqa: E402

KW = {}
CLUT_S = 4.0


def clutter(y8, cbox):
    y = y8.astype(np.float32)
    x0, y0, x1, y1 = cbox
    cx, cy, hw, hh = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 4, (y1 - y0) / 4
    m = np.zeros(y.shape, np.float32)
    m[max(0, int(round(cy - hh))) : int(round(cy + hh)), max(0, int(round(cx - hw))) : int(round(cx + hw))] = 1
    m = S2.gblur(m, 2.0)
    return m * y + (1 - m) * S2.gblur(y, CLUT_S)


def stressed(y8, cbox, L, sid):
    if L < 200000:
        return E.noisy(y8, L, sid)
    y = clutter(y8, cbox)
    L -= 200000
    if not L:
        return np.round(y)
    return np.clip(np.round(y + E.noise_field(y8.shape, L, sid * 100003 + L)), 0, 255).astype(np.float32)


def _init(kw):
    KW.update(kw)


def work(a):
    sid, cbox, levels = a
    y8 = np.load(os.path.join(E.CACHE, 'crops', f'{sid}.npy'))
    out = []
    for L in levels:
        o = S2.focus(stressed(y8, cbox, L, sid), cbox, return_points=True, **KW)
        out.append(
            dict(
                id=sid,
                level=L,
                w=o.get('_w', np.zeros(0)).astype(np.float16),
                a=o.get('_a', np.zeros(0)).astype(np.float16),
                per_fit=o.get('_per_fit', np.nan),
                side=o.get('_side', np.nan),
                sn=o['sn'],
                n=o['n'],
                cov=o['cov'],
            )
        )
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--split', default='dev')
    ap.add_argument('--levels', default='0,3200,6400,12800,100000,112800')
    ap.add_argument('-j', type=int, default=max(1, os.cpu_count() - 2))
    ap.add_argument('--kw', default='{}')
    ap.add_argument('--limit', type=int, default=0)
    a = ap.parse_args()
    t = pd.read_pickle(os.path.join(E.CACHE, 'set.pkl'))
    if a.split != 'all':
        t = t[t.split == a.split]
    if a.limit:
        t = t.sample(a.limit, random_state=0)
    levels = [int(v) for v in a.levels.split(',')]
    res, t0 = [], time.time()
    with ProcessPoolExecutor(a.j, initializer=_init, initargs=(json.loads(a.kw),)) as ex:
        for k, r in enumerate(ex.map(work, [(r.id, r.cbox, levels) for r in t.itertuples()], chunksize=4)):
            res += r
            if (k + 1) % 500 == 0:
                print(f'{k + 1}/{len(t)} {time.time() - t0:.0f} s', flush=True)
    pickle.dump(res, open(a.out, 'wb'))
    print(f'done {len(t)} stills x {len(levels)} levels in {time.time() - t0:.0f} s -> {a.out}')


if __name__ == '__main__':
    main()
