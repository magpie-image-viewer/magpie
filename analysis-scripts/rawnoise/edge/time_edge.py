# THROWAWAY spike code (RAW edge width, 2026-10-07). Not runtime.
"""Timing per AF box and variant: perf_counter, one thread, warm, median of 30 repeats, on the first 6 rows of the 854 table.
ms beyond the shared decode (rawdetail_v2.prepare, timed separately): L = half-resolution luminance, e0 / e1 grey + library
measure (denoise.window decode listed separately), e2, e3. Usage: time_edge.py. Prints the table."""

import csv
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (HERE, os.path.join(HERE, '..', 'v3n'), os.path.join(HERE, '..'), os.path.join(HERE, '..', '..', '..')):
    sys.path.insert(0, p)
import edge as E  # noqa: E402
import rawdetail_v2 as R  # noqa: E402

RN = os.path.join(os.environ.get('MAGPIE_SCRATCH', '.'), 'rawnoise')
N = 30


def med(f):
    t = []
    for _ in range(N):
        t0 = time.perf_counter()
        f()
        t.append(1e3 * (time.perf_counter() - t0))
    return float(np.median(t))


def main():
    from field import denoise

    src = list(csv.DictReader(open(os.path.join(RN, 'merged854', 'merged_v2.csv'))))[:6]
    rows = []
    for r in src:
        path, box = r['path'], tuple(int(float(r[k])) for k in ('x0', 'y0', 'x1', 'y1'))
        b = E.prepare_edge(path, box)
        reg, _ = E.region_of(b, box)
        wd = denoise.window(path, reg)
        o = dict(
            decode_v2=med(lambda: R.prepare(path, box)),
            L=med(lambda: E.prepare_edge(path, box)) - med(lambda: R.prepare(path, box)),
            e0_decode=med(lambda: denoise.window(path, reg)),
            e0=med(lambda: E.e01_measure(path, b, box, False, wd)),
            e1=med(lambda: E.e01_measure(path, b, box, True, wd)),
            e2=med(lambda: E.e2_points(b)),
            e3=med(lambda: E.e3_measure(b)),
        )
        rows.append(o)
        print(os.path.basename(path), 'ISO', b['iso'], {k: round(v, 1) for k, v in o.items()}, flush=True)
    print('median over boxes (ms):', {k: round(float(np.median([o[k] for o in rows])), 1) for k in rows[0]})


if __name__ == '__main__':
    main()
