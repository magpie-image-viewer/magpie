#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Spectral-cutoff research: the real defocus MTF from the card sweeps.
"""Within one sweep the content is fixed (static framing, registered crop), so the ratio of a defocused frame's cross
spectrum to the in-focus frame's, R(f) = S_D(f) / S_0(f), is the squared defocus MTF |B_D(f)|^2 times the ratio of the two
floors (equal). Here per low-ISO sweep (ISO <= 400: noise far below the signal) and per bin with S_0 z >= 20; then the
median R over sweeps per AGENT-derived D bin, against the disc |2 J1(pi D f) / (pi D f)|^2 and a Gaussian of the same
second moment (sigma = D / 4).

usage: cutoff-realmtf.py --readings readings.json"""

import argparse
import importlib.util
import json
import os
from collections import defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('cl', os.path.join(HERE, '2026-10-20-cutoff-lib.py'))
CL = importlib.util.module_from_spec(spec)
spec.loader.exec_module(CL)
FC = (np.arange(40) + 0.5) * 0.25 / 40


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--readings', required=True)
    ap.add_argument('--iso-max', type=float, default=400)
    a = ap.parse_args()
    rows = json.load(open(a.readings))
    st = defaultdict(list)
    for r in rows:
        if r['kind'] == 'sweep' and r['iso'] <= a.iso_max and r['D'] is not None:
            st[r['stack']].append(r)
    bins = ((2.5, 4.5), (4.5, 7.5), (7.5, 11), (11, 16), (16, 24), (24, 36))
    acc = defaultdict(list)
    for k, v in st.items():
        ref = min(v, key=lambda r: r['D'])
        S0, V0 = np.array(ref['S']), np.array(ref['V'])
        ok = S0 / np.sqrt(V0) >= 20
        for r in v:
            for lo, hi in bins:
                if lo <= r['D'] < hi:
                    R = np.where(ok, np.array(r['S']) / S0, np.nan)
                    acc[(lo, hi)].append((r['D'] - ref['D'], R))
    show = [4, 8, 12, 16, 20, 24, 28, 32, 36]
    print(
        f'{len(st)} sweeps at ISO <= {a.iso_max:g}; median R(f) = S_D / S_0 (same content), and the models at the bin median D\n'
    )
    print('| D bin (n) | row | ' + ' | '.join(f'{FC[i]:.3f}' for i in show) + ' |')
    print('|---|---|' + '---|' * len(show))
    for (lo, hi), lst in sorted(acc.items()):
        D = np.median([x[0] for x in lst])
        R = np.nanmedian(np.array([x[1] for x in lst]), axis=0)
        disc = CL.disc_mtf(FC, D) ** 2
        gau = np.exp(-4 * (np.pi * D / 4 * FC) ** 2)
        print(f'| {lo:g}-{hi:g} ({len(lst)}) | measured | ' + ' | '.join(f'{R[i]:.3f}' for i in show) + ' |')
        print(f'| D {D:.1f} | disc | ' + ' | '.join(f'{disc[i]:.3f}' for i in show) + ' |')
        print('| | Gaussian D/4 | ' + ' | '.join(f'{gau[i]:.3f}' for i in show) + ' |')
        # the D that fits best per model, least squares in log R over the bins with R > 1e-3
        m = np.isfinite(R) & (R > 1e-3)
        best = {}
        for name, fn in (
            ('disc', lambda d: CL.disc_mtf(FC, d) ** 2),
            ('gauss', lambda d: np.exp(-4 * (np.pi * d / 4 * FC) ** 2)),
        ):
            grid = np.arange(0.5, 60, 0.25)
            err = [np.nanmean((np.log(np.maximum(fn(d)[m], 1e-6)) - np.log(R[m])) ** 2) for d in grid]
            best[name] = (grid[int(np.argmin(err))], min(err))
        print(
            f'| | best D: disc {best["disc"][0]:.1f} (mse {best["disc"][1]:.2f}), Gaussian {best["gauss"][0]:.1f} (mse {best["gauss"][1]:.2f}) | |'
        )


if __name__ == '__main__':
    main()
