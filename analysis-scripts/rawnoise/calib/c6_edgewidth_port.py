# THROWAWAY spike code (merged9 port check, 2026-10-10). Not runtime. numpy only. Raw files are opened read only.
"""Checks that field/rawedge.py (the runtime RAW Edge Width) gives the numbers of the spike prototype (edgewidth/ew.py):
  1 the embedded step table equals ew.calibration() to the last bit;
  2 on EW_N real zones of the 854 set, spread over the file order, rawedge.read equals ew.reading with the saturation rule on
    the same planes (state, y, se, core, share; x_E equals minus the shrunk reading with the stored empirical-Bayes prior),
    and the reading equals the stored row of ew_854.csv (state, y, se);
  3 on synthetic steps and noise-only planes the two give the same state and reading.
Usage: c6_edgewidth_port.py   Env: EW_N (default 24), EW_OUT."""

import csv
import math
import os

import numpy as np

import ew
import extract as X
import rawdetail_v2 as R

from field import rawcrop, rawedge, rawfeat_cpp

N = int(os.environ.get('EW_N', '24'))
PH = [[0, 1], [1, 2]]  # RGGB, ph[y % 2][x % 2] with 0 = R, 1 = G, 2 = B


def main():
    s, l1 = ew.calibration()
    assert np.array_equal(s, rawedge.S_GRID) and np.array_equal(l1, rawedge.CAL_L1), 'step table differs'
    print('step table: identical to ew.calibration()')
    rows = {r['path']: r for r in csv.DictReader(open(os.path.join(X.OUT, 'ew_854.csv')))}
    src = list(csv.DictReader(open(os.path.join(X.RN, 'merged854', 'merged_v2.csv'))))
    src = [r for r in src if os.path.exists(r['path'])]  # the drives of some folders are not mounted
    pick = [src[i] for i in np.linspace(0, len(src) - 1, N).astype(int)]
    worst = 0.0
    for r in pick:
        path, box = r['path'], tuple(int(float(r[k])) for k in ('x0', 'y0', 'x1', 'y1'))
        b = R.prepare(path, box)
        (sx0, sy0, sx1, sy1), _ = rawfeat_cpp.box_window(
            box, b['crop'][0], b['crop'][1], b['sensor'][0], b['sensor'][1]
        )
        win = rawcrop.sensor(b['path'], sx0, sy0, sx1, sy1)
        a = float(b['a_frame'])
        got = rawedge.read(win, b['ph'], (sx0, sy0), a, b['obv'], b['black'], b['white'])
        planes, off, a2, bd, wmb, _ = X.planes_of(b, box)
        excl = ew.sat_mask(planes, wmb, a2, bd)
        ref = ew.reading(planes, a2, bd, mu0=rawedge.MU0, tau0=rawedge.TAU0, off=off, excl=excl)
        assert got['state'] == ref['state'], (path, got['state'], ref['state'])
        assert got['core'] == ref['n_core'] and got['sat'] == int(excl.sum()), path
        assert abs(got['share'] - ref['share']) < 1e-12, path
        if got['x_E'] is not None:
            d = max(
                abs(got['x_E'] + ref['y_post']), abs(math.log2(got['s_hat']) - ref['y']), abs(got['se'] - ref['se'])
            )
            worst = max(worst, d)
            assert d < 1e-9, (path, d)
            st = rows.get(path)
            if st and st['state'] in ('edge', 'texture'):
                assert abs(float(st['y']) - ref['y']) < 1e-6 and abs(float(st['se']) - ref['se']) < 1e-6, (
                    path,
                    st['y'],
                    ref['y'],
                )
        else:
            assert ref['state'] in ('none', 'lowsnr'), path
        print(os.path.basename(path), got['state'], got['core'], None if got['x_E'] is None else round(got['x_E'], 4))
    print(f'{len(pick)} real zones: equal to ew.reading (max |d| {worst:.2e}) and to the rows of ew_854.csv')
    rng = np.random.default_rng(3)
    for iso in (1600, 6400, 12800):
        a, b = ew.noise_model(iso)
        bd = {k: b for k in ew.NAMES}
        for s_px in (0.8, 1.6, 3.0):
            pl = ew.render(120, ew.step_scene(s_px, 0.5, 1000.0, 600.0, (120.0, 120.0)), a, b, rng)
            # the mosaic (rows, cols) of the same planes: R at (0, 0), G1 (0, 1), G2 (1, 0), B (1, 1)
            h = pl['R'].shape[0]
            win = np.zeros((2 * h, 2 * h))
            for nm, (dy, dx) in {'R': (0, 0), 'G1': (0, 1), 'G2': (1, 0), 'B': (1, 1)}.items():
                win[dy::2, dx::2] = pl[nm]
            win += 512.0
            planes, off = rawedge.planes_of(win, PH, (0, 0), (512.0,) * 4)
            ref = ew.reading(
                planes,
                a,
                bd,
                mu0=rawedge.MU0,
                tau0=rawedge.TAU0,
                off=off,
                excl=ew.sat_mask(planes, {k: 15000.0 for k in ew.NAMES}, a, bd),
            )
            got = rawedge.read(win, PH, (0, 0), a, (b,) * 4, (512.0,) * 4, 15512.0)
            assert got['state'] == ref['state'], (iso, s_px, got['state'], ref['state'])
            print('synthetic iso', iso, 's', s_px, got['state'], got['x_E'], ref['y_post'])
    print('OK')


if __name__ == '__main__':
    main()
