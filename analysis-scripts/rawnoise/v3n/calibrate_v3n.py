# THROWAWAY spike code (RAW v3n, 2026-10-06). Not runtime.
"""Hann factors of the v1 four-plane cross spectrum: white noise of the same variance in the four planes, no signal, windows
of several sizes. The cross spectrum's noise variance per cell is vpb (v3n.noise_vpb) when the cells are independent; the Hann
window correlates neighbouring cells, so the sum of a band has a larger sd than sqrt(vpb n). HANN[band, size] = sd of the band
sum over sims / sqrt(vpb n). Usage: calibrate_v3n.py [sims]. Prints the HANN dict to paste into v3n.py (frozen there)."""

import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..'))
sys.path.insert(0, os.path.join(HERE, '..', '..', '..'))
import v3n as V  # noqa: E402

OFFS = ((0, 0), (0, 1), (1, 0), (1, 1))  # R, G1, G2, B; the geometry does not matter for white noise
SIZES = ((64, 64), (128, 128), (192, 192), (256, 256), (192, 320), (384, 384))


def main():
    ns = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    rng = np.random.default_rng(12345)
    out = {}
    for h, w in SIZES:
        xr, xb = [], []
        for _ in range(ns):
            img = rng.normal(0.0, 5.0, (h, w)).astype(np.float32)
            pl, means = V.planes_of(img, OFFS, 0.0)
            x, n, w24, H, W = V.band_sums(pl, OFFS, means)
            vpb = V.noise_vpb([0, 0, 0, 0], [25.0] * 4, 0.0, w24)
            xr.append(x[V.REF].sum() / np.sqrt(vpb * n[V.REF].sum()))
            xb.append(x[V.B2].sum() / np.sqrt(vpb * n[V.B2].sum()))
        s = int(round(np.sqrt(h * w)))
        out[('ref', s, h, w)] = float(np.std(xr))
        out[('b2', s, h, w)] = float(np.std(xb))
        print(
            h,
            w,
            'ref %.3f (mean %.3f)  b2 %.3f (mean %.3f)' % (np.std(xr), np.mean(xr), np.std(xb), np.mean(xb)),
            flush=True,
        )
    print('HANN =', {(k[0], k[1]): round(v, 3) for k, v in out.items() if k[2] == k[3]})


if __name__ == '__main__':
    main()
