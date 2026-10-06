# THROWAWAY spike code (RAW v3n, 2026-10-06). Not runtime.
"""Row-offset check: per frame of the 854 study table (every 20th), the gain of the left dark strip's row offsets in the area
to its right (v3n.row_gain, from the masked top rows), with the variance of the strip's row offsets (high-passed) and of the
right region's. Usage: check_rows.py [step]. Prints one line per frame and the mean gain per ISO band."""

import csv
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..'))
sys.path.insert(0, os.path.join(HERE, '..', '..', '..'))
import v3n as V  # noqa: E402
from field import rawcrop  # noqa: E402

RN = os.path.join(os.environ.get('MAGPIE_SCRATCH', '.'), 'rawnoise')


def main():
    step = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    rows = list(csv.DictReader(open(os.path.join(RN, 'merged854', 'merged_v2.csv'))))[::step]
    bands = {}
    for r in rows:
        p = r['path']
        inf = rawcrop.info(p, measure=False)
        tm, lm = inf['ob_extra']['margins']
        y0, y1 = V.TOP_ROW0, (tm - 2) & ~1
        left = rawcrop.sensor(p, 8, y0, lm - 10, y1)
        right = rawcrop.sensor(p, 400, y0, 400 + V.TOP_RIGHT_W, y1)
        g = V.row_gain(left, right)
        xl = V._hp_profile(left.astype(np.float64).mean(1))
        xr = V._hp_profile(right.astype(np.float64).mean(1))
        iso = int(float(r['iso']))
        band = '<1600' if iso < 1600 else ('1600-5000' if iso < 6400 else '>=6400')
        bands.setdefault(band, []).append(g)
        print(iso, 'rows', y1 - y0, 'gain %.2f  var strip %.2f right %.2f' % (g, xl.var(), xr.var()))
    for k, v in bands.items():
        print(k, 'n', len(v), 'mean gain %.2f  min %.2f max %.2f' % (np.mean(v), min(v), max(v)))


if __name__ == '__main__':
    main()
