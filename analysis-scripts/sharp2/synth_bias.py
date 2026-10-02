#!/usr/bin/env python3
"""Synthetic check of width bias under real noise: a disc (all edge orientations) blurred to a known
10-90 % width, contrast A grey levels on grey 90, plus park1 noise tiles (ISO 1600..12800).
usage: python3 analysis-scripts/sharp2/synth_bias.py [--cands REGEX]
Prints the median measured width over 12 noise draws per cell."""

import argparse, math, os, re, sys
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cands as C, evalset as E  # noqa: E402

N = 400


def disc(w, A):
    yy, xx = np.mgrid[:N, :N] - N / 2 + 0.5
    r = np.sqrt(xx * xx + yy * yy)
    b = max(w / C.K, 1e-3)
    erf = np.vectorize(math.erf)
    prof = 0.5 * (1 + erf((110 - r) / (b * math.sqrt(2))))
    return (90 + A * prof).astype(np.float32)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cands', default='.')
    a = ap.parse_args()
    grid = [c for c in E.grid('r2') if re.search(a.cands, c[0])]
    box = (80, 80, 320, 320)
    for A in (80, 30, 15):
        for L in (0, 1600, 6400, 12800):
            line = {}
            for w in (2.5, 4, 6, 9, 14, 20):
                base = disc(w, A)
                for name, fn, kw in grid:
                    vals = []
                    for k in range(12 if L else 1):
                        y = base + (E.noise_field(base.shape, L, 1000 * k + int(w * 10)) if L else 0)
                        o = fn(np.round(y), box, **kw)
                        vals.append(o['w'] if name != 'old' else C.K / (o['box_es60'] * math.sqrt(2 * math.pi)))
                    line.setdefault(name, []).append(np.nanmedian(vals) if np.isfinite(vals).any() else np.nan)
            for name, v in line.items():
                print(
                    f'A={A:3d} ISO={L:5d} {name:30s} '
                    + ' '.join(f'{w}:{x:5.1f}' for w, x in zip((2.5, 4, 6, 9, 14, 20), v)),
                    flush=True,
                )


if __name__ == '__main__':
    main()
