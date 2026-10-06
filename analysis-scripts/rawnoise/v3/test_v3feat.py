# THROWAWAY spike code (RAW scorer v3, 2026-10-06): synthetic check of v3feat: a blurred disc edge on a flat background
# with shot + read noise must give the known 10-90 % width (2.563 sd of the Gaussian blur, in plane px; x2 sensor px),
# a flat sky must give flat_share near 1, a textured field near 0. Usage: test_v3feat.py
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import v3feat as V


def disc(n, rad, blur, lo, hi, a, b, rng):
    y, x = np.mgrid[0:n, 0:n].astype(np.float64)
    r = np.hypot(y - n / 2, x - n / 2)
    t = (rad - r) / (blur * np.sqrt(2))
    from math import erf

    prof = 0.5 * (1 + np.vectorize(erf)(t))
    m = lo + (hi - lo) * prof
    g1 = m + rng.normal(0, np.sqrt(a * m + b), m.shape)
    g2 = m + rng.normal(0, np.sqrt(a * m + b), m.shape)
    return g1.astype(np.float32), g2.astype(np.float32)


def main():
    rng = np.random.default_rng(1)
    a, b = 30.0, 8000.0
    for lo, hi in ((200.0, 1500.0), (200.0, 900.0), (200.0, 700.0)):
        for blur in (0.7, 1.2, 2.0, 3.0):
            ws, ns = [], []
            for _ in range(5):
                g1, g2 = disc(160, 50, blur, lo, hi, a, b, rng)
                e = V.edge_measure(g1, g2, a, b, b)
                ws.append(e['ed_w_med'])
                ns.append(e['ed_n_fit'])
            print(
                f'contrast {hi - lo:.0f} blur sd {blur:.1f} plane px: expected width {2 * 2.563 * blur:.1f} sensor px, '
                f'measured median {np.nanmedian(ws):.1f} (n_fit {np.mean(ns):.0f})'
            )
    g1 = (500 + rng.normal(0, np.sqrt(a * 500 + b), (128, 128))).astype(np.float32)
    g2 = (500 + rng.normal(0, np.sqrt(a * 500 + b), (128, 128))).astype(np.float32)
    print(
        'flat sky flat_share', V.flatness(g1, g2)['flat_share'], 'edges', V.edge_measure(g1, g2, a, b, b)['ed_n_cand']
    )
    tex = rng.normal(0, 150, (128, 128))
    tex = (tex + np.roll(tex, 1, 0) + np.roll(tex, 1, 1)) / 3
    s1 = (500 + tex + rng.normal(0, np.sqrt(a * 500 + b), (128, 128))).astype(np.float32)
    s2 = (500 + tex + rng.normal(0, np.sqrt(a * 500 + b), (128, 128))).astype(np.float32)
    print('textured flat_share', V.flatness(s1, s2)['flat_share'])


if __name__ == '__main__':
    main()
