#!/usr/bin/env python3
"""Equivalence check of the cpp box backend against the C++ library itself.

For every frame of the evaluation manifest (r52-sharplib tools/make_manifest.py, 837 single-box frames)
this runs the viewer's cpp path, field/boxbackend.analyse(path, name='cpp') with the detector off
(R52_SUBJECT=0), i.e. fastframe's JPEG decode of the region + field/boxbackend.cpp_box_measure +
field/cppmodel, and compares the row with

  lib   the library measuring the same frame on its own (python/sharplib.measure_cr3: its own CR3 reader
        and JPEG decoder, float32 features in memory; exact comparison),
  cli   a CSV of the library's command-line tool (sharp_cli --out cli.csv frames.csv), printed with 5
        significant digits (comparison within that precision), e.g. A2's g4f_avx512.csv,

and checks that the AF box of the row equals the manifest's, that the band of field/cppmodel.classify
equals the library's own band (and its p within 2 float32 ulp: Python's exp and the C library's expf
may round differently), and that the stored fa_band (box only) equals it too.

  python3 analysis-scripts/viewer/cpp_equiv.py --manifest $W/frames.csv --cli $W/step2/cli.csv \
      [--out $W/step2/cpp_rows.csv] [-j 5]

Exit status 0 when every frame agrees. Writes the viewer rows (lib_* columns) to --out for
analysis-scripts/focus_abs/cpp_model.py --box.
"""
import os as _os, sys as _sys
_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _r52paths as R52P  # path roots from R52_* environment variables
import argparse, math, os, sys
from multiprocessing import Pool

os.environ['R52_SUBJECT'] = '0'
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

import numpy as np
import pandas as pd

from field import boxbackend, cppmodel

FEAT = [c for c in cppmodel.LIB_COLS if c != 'ms']


def _sharplib():
    sys.path.insert(0, os.path.join(os.path.dirname(ROOT), 'r52-sharplib', 'python'))
    import sharplib
    sharplib.load()
    return sharplib


def _init():
    boxbackend.worker_init('cpp')


def _one(a):
    path, box, iso = a
    row = boxbackend.analyse(path, None, 'cpp')
    sl = _sharplib()
    try:
        f = sl.measure_cr3(path, box, iso if iso == iso else 0.0).as_dict()
    except Exception as e:
        f = {'error': str(e)}
    keep = {k: row.get(k) for k in ('path', 'box_backend', 'af_mode', 'af_boxes', 'iso', 'fa_p', 'fa_band', 'error')}
    keep.update({k: row.get(k) for k in row if k.startswith(('lib_', 'fa_'))})
    return keep, f


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    W = f'{R52P.DATA}/sharplib_work'
    ap.add_argument('--manifest', default=f'{W}/frames.csv')
    ap.add_argument('--cli', default=f'{W}/step2/cli_907d3f1.csv')
    ap.add_argument('--out', default=f'{W}/step2/cpp_rows.csv')
    ap.add_argument('-j', type=int, default=5)
    ap.add_argument('--limit', type=int, default=0)
    a = ap.parse_args()

    info = boxbackend.resolve('cpp')
    print(boxbackend.describe(info))
    if info['name'] != 'cpp':
        sys.exit('the cpp backend is not available')
    man = pd.read_csv(a.manifest)
    if a.limit:
        man = man.head(a.limit)
    boxes = [tuple(int(v) for v in s.split(',')) for s in man.af_box]
    jobs = list(zip(man.path, boxes, man.iso.astype(float)))
    with Pool(a.j, initializer=_init) as pool:
        res = pool.map(_one, jobs, chunksize=4)
    rows = pd.DataFrame([r for r, _ in res])
    rows.to_csv(a.out, index=False)
    print(f'{len(rows)} frames, viewer rows written to {a.out}')

    bad = {}

    def fail(what, path):
        bad.setdefault(what, []).append(path)

    cli = pd.read_csv(a.cli).set_index('path') if a.cli and os.path.exists(a.cli) else None
    band_ct = {}
    p_exact, p_ulp = 0, []
    maxrel = {k: 0.0 for k in FEAT}
    for (r, f), box in zip(res, boxes):
        p = r['path']
        if r.get('box_backend') != 'cpp':
            fail('row not from cpp', p)
            continue
        if r.get('af_boxes') != '%d,%d,%d,%d' % box:
            fail('AF box differs from the manifest', p)
        if 'error' in f:
            if not math.isnan(float(r.get('lib_es_c50', np.nan))):
                fail('library failed, viewer measured', p)
            continue
        for k in FEAT:                                  # in-memory library features: exact (float32 -> float)
            x, y = r.get('lib_' + k), f[k]
            if not ((x == y) or (isinstance(x, float) and isinstance(y, float) and math.isnan(x) and math.isnan(y))):
                fail(f'lib_{k} differs from the library', p)
        pc, bc = cppmodel.classify(f)
        lib_band = f['band_name']
        band_ct[lib_band] = band_ct.get(lib_band, 0) + 1
        if bc != lib_band:
            fail('cppmodel.classify band != library band', p)
        if not (pc == f['p_sharp'] or (math.isnan(pc) and math.isnan(f['p_sharp']))):
            ulp = abs(pc - f['p_sharp']) / float(np.spacing(np.float32(f['p_sharp'])))
            p_ulp.append(ulp)
            if not ulp <= 2:                            # expf of the C library vs Python's exp, rounded
                fail('cppmodel.classify p != library p (more than 2 ulp)', p)
        else:
            p_exact += 1
        if r['fa_band'] != lib_band:
            fail('row fa_band != library band', p)
        if cli is not None and p in cli.index:
            c = cli.loc[p]
            if c['band'] != lib_band:
                fail('CLI band != library band', p)
            for k in FEAT:
                x, y = float(r['lib_' + k]), float(c[k])
                if math.isnan(x) and math.isnan(y):
                    continue
                rel = abs(x - y) / max(abs(y), 1e-3)
                maxrel[k] = max(maxrel[k], rel)
                if not rel <= 6e-5:                     # %.5g: half a unit in the 5th digit
                    fail(f'lib_{k} differs from the CLI CSV', p)
    print(f'p of cppmodel.classify: {p_exact} frames bit-identical to the library, {len(p_ulp)} differ'
          + (f' by at most {max(p_ulp):.0f} ulp (float32)' if p_ulp else ''))
    print('library bands:', ', '.join(f'{k} {v}' for k, v in sorted(band_ct.items())))
    if cli is not None:
        print('max relative difference to the CLI CSV:', ', '.join(f'{k} {v:.1e}' for k, v in maxrel.items()))
    if bad:
        for k, v in bad.items():
            print(f'FAIL {k}: {len(v)} frames, e.g. {v[0]}')
        sys.exit(1)
    print(f'OK: all {len(res)} frames equal the library (features exact, bands identical, p within 2 ulp)'
          + (' and the CLI CSV within its printed precision' if cli is not None else ''))


if __name__ == '__main__':
    main()
