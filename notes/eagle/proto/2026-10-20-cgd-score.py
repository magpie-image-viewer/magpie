#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Cutoff vs Green Detail / Burst Octaves: score the pair crops once.
"""Score every frame of the owner's Pair Rating crops exactly as 2026-10-19-m14-score.py does (the merged14 inputs, the Empty
Target reading td, Green Detail gd_z, Burst Octaves bl_rel, the 20-bin m14 cross spectrum) and add the G1 x G2 cutoff of the
cutoff research (2026-10-20-cutoff-lib.py), on the same mosaic window:

  xs['cut']   per radial bin (40 bins to 0.25 cycles per sensor px) S = sum Re X, V = sum Im X^2, n, on the HALF plane
              fx > 0 (the m14 spectrum summed both Hermitian halves, so its z was sqrt(2) high), axis lines left out;
              and f_run = the first-run cutoff (z = S / sqrt(V) >= 3 from bin 2, cutoff_lib.cutoff_run), cycles per sensor px.

z needs no noise model: for a fixed scene Var Re X = E Im X^2 (cutoff research, section 2; null z sd 1.075 checked).

`--bench` times the cutoff alone (plane split, detrend, Tukey window, two FFTs, phase correction, radial bins, first run) on
one core for a 490 px AF box and 160-300 px eye ROIs (sensor px), on random mosaics: the decode is the existing pass.

Labels: none read here (the frame lists of the pick copies only).

usage: cgd-score.py <m14-score.py arguments>   |   cgd-score.py --bench"""

import importlib.util
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, fn):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, fn))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


CL = _load('cutoff_lib', '2026-10-20-cutoff-lib.py')


def green_planes(win, ph, origin, black):
    """G1, G2 (DN above black, same shape) and the (dy, dx) of G2 against G1 in plane px, from a mosaic window; plane
    positions from the file's CFA phase (rawfeat.plane_offsets), never a body table"""
    from field import rawfeat

    offs = rawfeat.plane_offsets(ph, origin)
    (r1, c1), (r2, c2) = offs[1], offs[2]
    g1 = win[r1::2, c1::2].astype(float) - float(black[1])
    g2 = win[r2::2, c2::2].astype(float) - float(black[2])
    h, w = min(g1.shape[0], g2.shape[0]), min(g1.shape[1], g2.shape[1])
    return g1[:h, :w], g2[:h, :w], ((r2 - r1) / 2.0, (c2 - c1) / 2.0)


def cutoff_reading(g1, g2, d12):
    """the 40-bin half-plane radial cross spectrum and its first-run cutoff (cycles per sensor px)"""
    rp = CL.radial(CL.cross_spectrum(g1, g2, d12), nb=40)
    return dict(S=rp['S'].tolist(), V=rp['V'].tolist(), n=rp['n'].tolist(), f_run=float(CL.cutoff_run(rp)))


def bench():
    """median wall time of the cutoff on one core for several window sides (sensor px)"""
    rng = np.random.default_rng(0)
    print('side_sensor_px plane_px median_ms p90_ms (one core; cutoff only, decode excluded)')
    for side in (490, 300, 240, 160):
        mos = rng.normal(2000.0, 30.0, size=(side, side))
        ts = []
        for _ in range(40):
            t0 = time.perf_counter()
            g1, g2 = mos[0::2, 1::2], mos[1::2, 0::2]
            cutoff_reading(g1, g2, (0.5, -0.5))
            ts.append(1e3 * (time.perf_counter() - t0))
        ts = np.array(ts[5:])
        print(f'{side} {side // 2} {np.median(ts):.2f} {np.percentile(ts, 90):.2f}')


def main():
    if '--bench' in sys.argv:
        bench()
        return
    S = _load('m14score', '2026-10-19-m14-score.py')
    orig = S.cross_spectrum

    def with_cut(win, ph, origin, black):
        out = orig(win, ph, origin, black)
        if out is not None:
            g1, g2, d12 = green_planes(win, ph, origin, black)
            out['cut'] = cutoff_reading(g1, g2, d12)
        return out

    S.cross_spectrum = with_cut
    S.main()


if __name__ == '__main__':
    main()
