#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Edge / texture push-pull: test vectors for a sharplib port of the class map.
"""Writes deterministic test vectors for a C++ port of 2026-10-20-pp-lib.py (the spec is section 7 of
notes/eagle/2026-10-20-edge-texture-pushpull.md): for each case a raw uint16 mosaic (little endian, row-major), its parameters,
and the expected outputs of class_map / readings, as JSON. The mosaics come from numpy's PCG64 generator, so a port reads the
.u16 files instead of regenerating them.

Cases (RGGB, black 2048, white 18431, 384 x 384 sensor px, window origin (0, 0)):
  noise100     flat field 1500 DN, ISO 100 noise line (a 0.26, b 19): every tile FLAT
  noise25600   flat field 1500 DN, ISO 25600 line (a 67.3, b 31000): every tile FLAT (one or two false TEXTURE allowed: z >= 3)
  bird100_s1   the synthetic bird on sky (pp-lib synth_frame, n 384), focus blur 1.0 px, background 7 px, ISO 100
  bird6400_s2  the same scene, focus blur 2.0 px, ISO 6400 (a 16.8, b 1970)
Expected per case: cls (per tile, row-major, CLASSES order), counts, z / zp / y / y_lo (per tile), s_ref, s_def, the edge,
texture, defocus and push-pull family readings (y, se, x), Detail SNR (tdmT, tdfT, tdmF, tdfF), cutoffs (cutT, cutF, cutW), and
null_V of the three scales for a 16 x 16 tile. Tolerances for a port: classes identical; doubles to 1e-9 relative (the sums in
numpy's order, as the RAW Edge Width port).

usage: pp-vectors.py OUTDIR"""

import importlib.util
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


PP = _load('pplib', os.path.join(HERE, '2026-10-20-pp-lib.py'))


def clean(v):
    if isinstance(v, dict):
        return {k: clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, np.ndarray)):
        return [clean(x) for x in v]
    if isinstance(v, (np.floating, float)):
        return None if not math.isfinite(float(v)) else float(v)
    if isinstance(v, (np.integer, int)):
        return int(v)
    return v


def main():
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    n, black, white = 384, 2048.0, 18431.0
    cases = {
        'noise100': (np.full((n, n), 1500.0), 0.26, 19.0),
        'noise25600': (np.full((n, n), 1500.0), 67.3, 31000.0),
        'bird100_s1': (PP.synth_frame(n=n, s_focus=1.0, seed=3)[0], 0.26, 19.0),
        'bird6400_s2': (PP.synth_frame(n=n, s_focus=2.0, seed=3)[0], 16.8, 1970.0),
    }
    index = {}
    for name, (scene, a, b) in cases.items():
        win = PP.mosaic(scene, a, b, black=black, seed=11)
        win.astype('<u2').tofile(os.path.join(out, name + '.u16'))
        r = PP.readings(win, PP.RGGB, (0, 0), [black] * 4, white, a, [b] * 4, b)
        cm = r['cm']
        exp = dict(
            shape=list(win.shape), cfa='RGGB', black=[black] * 4, white=white, a=a, obv=[b] * 4, b_g=b,
            cls=cm['cls'], counts=r['counts'], z=cm['z'], zp=cm['zp'], y=cm['y'], y_lo=cm['y_lo'], s_ref=cm['s_ref'],
            s_def=cm['s_def'], edge=r['edge'], texture=r['tex'], defocus=r['dfc'], pushpull=r['pp'],
            tdmT=r['tdmT'], tdfT=r['tdfT'], tdmF=r['tdmF'], tdfF=r['tdfF'], cutT=r['cutT'], cutF=r['cutF'], cutW=r['cutW'],
        )  # fmt: skip
        with open(os.path.join(out, name + '.json'), 'w', encoding='utf-8') as f:
            json.dump(clean(exp), f)
        index[name] = dict(counts=r['counts'], pushpull=clean(r['pp']))
        print(
            name,
            r['counts'],
            {k: (None if v is None else round(v, 4)) for k, v in (r['pp'] or {}).items() if k in ('y', 'se')},
        )
    off = {'G1': (0.0, 0.0), 'G2': (0.5, -0.5)}
    index['null_V_16x16'] = {str(s): PP.null_V(s, off['G1'], off['G2'], 16, 16) for s in (0.6, 1.5, 3.0)}
    with open(os.path.join(out, 'index.json'), 'w', encoding='utf-8') as f:
        json.dump(clean(index), f, indent=1)
    print('null_V 16x16:', index['null_V_16x16'])


if __name__ == '__main__':
    main()
