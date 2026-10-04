# THROWAWAY prototype (Blur Meter round 3): not part of the runtime.
"""Calibration of the Blur Meter by tile size: sharp crops smeared with a line PSF of known length.

usage: tilecal.py <ring-npz-dir> [--n N] [--seed S] [--tiles 48,64,96,128,192] [--ls 8,12,16,24,32,48,64]

For each tile size T and smear length L it prints how many of the N sharp frames (1/2000 s or faster, band sharp, single box,
crop at most 700 px a side so the working scale is 1) were rated, and the median / p10 / p90 of the raw anisotropic excess
(la - lc, no CAL) in px and of that excess times CAL[1] over L: where the ratio leaves 1 the tile cannot measure that L any more
(the saturation of the badge). L = 0 is the unsmeared frame (the noise floor: what a sharp frame reads)."""

import glob
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
import cv2
import numpy as np

from field import blurmeter as bm

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evalset import line_psf, shutter  # noqa: E402


def arg(name, default):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def main():
    d = sys.argv[1]
    n = int(arg('--n', 40))
    rng = np.random.default_rng(int(arg('--seed', 0)))
    tiles = [int(v) for v in arg('--tiles', '48,64,96,128,192').split(',')]
    ls = [int(v) for v in arg('--ls', '8,12,16,24,32,48,64').split(',')]
    cand = []
    for f in sorted(glob.glob(os.path.join(d, '*.npz'))):
        z = np.load(f)
        m = [str(v) for v in z['meta']]
        if str(z['mode']) == 'single' and shutter(m[1]) <= 1 / 2000 and m[3] == 'sharp' and max(z['g'].shape) <= 700:
            cand.append(f)
    rng.shuffle(cand)
    gs = [np.load(f)['g'].astype(np.float32) for f in cand[:n]]
    print('%d sharp single-box frames with a crop of at most 700 px' % len(gs))
    print('tile   L  rated/frames  excess px median (p10 p90)  CAL1*excess/L median')
    for t in tiles:
        for L in [0] + ls:
            ex, n_ok = [], 0
            for g in gs:
                th = float(rng.uniform(0, 180))
                gb = g if L == 0 else cv2.filter2D(g, -1, line_psf(L, th), borderType=cv2.BORDER_REFLECT)
                r = bm.rate(gb, None, 1, tile=t)
                if r['tiles']:
                    n_ok += 1
                    la, lc = np.array(r['tile_la']), np.array(r['tile_lc'])
                    ex.append(float(np.median(bm.motion_of(la, lc))))
            if not ex:
                print('%4d %3d  %2d/%d  no tile' % (t, L, n_ok, len(gs)))
                continue
            ex = np.array(ex)
            q = np.percentile(ex, [10, 90])
            ratio = bm.CAL[1] * np.median(ex) / L if L else float('nan')
            print(
                '%4d %3d  %2d/%d  %6.2f (%5.2f %5.2f)  %s'
                % (t, L, n_ok, len(gs), np.median(ex), q[0], q[1], '%.2f' % ratio if L else '-')
            )


if __name__ == '__main__':
    main()
