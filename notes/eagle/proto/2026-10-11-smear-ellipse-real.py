# PROTOTYPE, not runtime code.
"""Smear Ellipse on real AF windows: burst 705 (2026-10-10 card, R52_2152 to R52_2158) and any frames listed.

Reads the CR3 read-only through the runtime's own RAW path (field.rawgate._noise_read: one decode of the AF window,
the Dark Strip, the frame's own noise slope a), cuts the G1 and G2 planes (field.rawedge.planes_of), mirror-pads them
(the prototype's filters are periodic FFTs) and runs smear_ellipse from 2026-10-11-smear-ellipse.py.

Usage: .venv/bin/python notes/eagle/proto/2026-10-11-smear-ellipse-real.py <frames.json> <raw dir> [file ...]
frames.json: a dict of viewer rows (needs 'file' and 'af_boxes'), e.g. the motionfuse spike's f705.json.
"""

import importlib.util
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
sys.path.insert(0, REPO)

spec = importlib.util.spec_from_file_location('se', os.path.join(HERE, '2026-10-11-smear-ellipse.py'))
se = importlib.util.module_from_spec(spec)
spec.loader.exec_module(se)

from field import rawedge, rawgate  # noqa: E402

PAD = 32  # half px mirror padding; the estimator's MARGIN grows by it so padded pixels never enter the band


def planes_for(path, row):
    rd = rawgate._noise_read(path, row)
    inf, est, obv, win = rd['inf'], rd['est'], rd['obv'], rd['win']
    sx0, sy0, _, _ = rd['window']
    planes, off = rawedge.planes_of(win, inf['ph'], (sx0, sy0), inf['black'])
    shift = (off['G2'][0] - off['G1'][0], off['G2'][1] - off['G1'][1])  # G2 sample position relative to G1, half px
    b = 0.5 * (float(obv['G1']) + float(obv['G2'])) if isinstance(obv, dict) else float(np.mean(obv[1:3]))
    return planes['G1'], planes['G2'], float(est['a']), b, shift


def main():
    rows = json.load(open(sys.argv[1]))
    rows = rows if isinstance(rows, list) else rows.get('frames') or list(rows.values())
    raw_dir = sys.argv[2]
    only = set(sys.argv[3:])
    se.MARGIN = 16 + PAD
    se.model_shape()  # build the calibration table with the default margin first
    for row in rows:
        if only and row['file'] not in only:
            continue
        path = os.path.join(raw_dir, row['file'])
        try:
            G1, G2, a, b, shift = planes_for(path, row)
        except Exception as e:  # noqa: BLE001
            print(row['file'], 'no RAW window:', e)
            continue
        se.G2_SHIFT = shift
        G1p, G2p = (np.pad(P, PAD, mode='reflect') for P in (G1, G2))
        r = se.smear_ellipse(G1p, G2p, a, b)
        head = (
            f"{row['file']} iso {row.get('iso')} exp 1/{1 / row['exp_s']:.0f} f {row.get('fl')} mm "
            f"p {row.get('mg_p', row.get('fa_p'))!s:.5} blur_px {row.get('blur_px')} la/lc {row.get('blur_la')}/"
            f"{row.get('blur_lc')} | plane {G1.shape} a {a:.2f} b {b:.0f} G2 shift {shift}"
        )
        if r is None:
            print(head, '| no reading')
            continue
        print(
            head,
            f"\n    L {r['L']:5.1f} L_db {r['L_db']:5.1f} z_R {r['z_R']:5.1f} dir {r['u']:5.1f} deg  s_minor "
            f"{r['s_minor']:4.2f} s_major {r['s_major']:5.2f} s_pooled {r['s_pooled']:4.2f} core {r['n_core']} "
            f"bins {r['n_bins']}\n    s_k {np.array2string(np.sqrt(r['s2']), precision=2)}",
        )


if __name__ == '__main__':
    main()
