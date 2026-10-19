#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Spectral-cutoff research: tile jackknife SE of the cutoff (question 3).
"""Per frame: the radial G1 x G2 cross spectrum of each of the four quadrants of the crop (120 plane px each), the cutoff of
the leave-one-quadrant-out sums (three quadrants), and the jackknife SE of x_cut = log2(1.22 / f_cut):
SE^2 = (n - 1) / n sum (x_i - mean x)^2, n = 4. The SE carries noise AND content heterogeneity across the crop; it cannot
carry a bias shared by all tiles (the scene's overall spectrum).

usage: cutoff-jackknife.py --frames DIR --out jk.json"""

import argparse
import importlib.util
import json
import math
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('cl', os.path.join(HERE, '2026-10-20-cutoff-lib.py'))
CL = importlib.util.module_from_spec(spec)
spec.loader.exec_module(CL)


def jk_frame(g1, g2, d12):
    h, w = g1.shape
    parts = []
    for y0 in (0, h // 2):
        for x0 in (0, w // 2):
            a1, a2 = g1[y0 : y0 + h // 2, x0 : x0 + w // 2], g2[y0 : y0 + h // 2, x0 : x0 + w // 2]
            parts.append(CL.radial(CL.cross_spectrum(a1, a2, d12), nb=40))
    xs = []
    for k in range(4):
        rp = dict(parts[0])
        rp['S'] = sum(p['S'] for i, p in enumerate(parts) if i != k)
        rp['V'] = sum(p['V'] for i, p in enumerate(parts) if i != k)
        xs.append(math.log2(1.22 / CL.cutoff_run(rp)))
    xs = np.array(xs)
    return float(math.sqrt(3 / 4 * ((xs - xs.mean()) ** 2).sum())), xs.tolist()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--frames', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    out = {}
    for fn in sorted(os.listdir(a.frames)):
        if not fn.endswith('.npz'):
            continue
        z = np.load(os.path.join(a.frames, fn))
        job = json.loads(str(z['job']))
        rec = [r for r in json.loads(str(z['rec'])) if r['ok']]
        for k, r in enumerate(rec):
            se, xs = jk_frame(z['g1'][k].astype(float), z['g2'][k].astype(float), tuple(r['d12']))
            out[job['id'] + '|' + r['name']] = dict(se=se, xs=xs)
    json.dump(out, open(a.out, 'w'))
    print(len(out), 'frames')


if __name__ == '__main__':
    main()
