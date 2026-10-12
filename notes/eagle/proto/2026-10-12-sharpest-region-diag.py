# PROTOTYPE, not runtime code. eagle, 2026-10-12. numpy only. Read only on every CR3.
"""Why real frames read at the step-table floor (s 0.4 sensor px): the energy ratios of the region and the shared-noise
test of the green pair.

For one frame: the pooled L1 = ln(E_f / E_m), L2 = ln(E_m / E_c) of the sharpest region (against the step table range
0.054-0.844 and the profile slope), and on flat tiles (no edge core) the mean of the G1 x G2 cross product at each scale
divided by its standard error over blocks (z): independent noise gives z about 0; noise shared by G1 and G2 (row-pair
pattern, compression) gives z > 0 at the fine scale, which inflates E_f on every edge band too.
Usage: py.sh 2026-10-12-sharpest-region-diag.py PATH AF_BOXES"""

import importlib.util
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', '..'))
spec = importlib.util.spec_from_file_location('sr', os.path.join(HERE, '2026-10-12-sharpest-region.py'))
SR = importlib.util.module_from_spec(spec)
spec.loader.exec_module(SR)
from field import rawcrop, rawedge as RE, rawgate  # noqa: E402


def load(path, boxes, rows=(2000, 3200)):
    rd = rawgate._noise_read(path, dict(af_boxes=boxes, af_mode='single'))
    inf, obv, est = rd['inf'], rd['obv'], rd['est']
    cl, ct, cw, ch = inf['crop']
    x0, y0 = cl & ~1, (ct + rows[0]) & ~1
    win = rawcrop.sensor(path, x0, y0, x0 + (cw & ~1), y0 + (rows[1] - rows[0]))
    planes, off = RE.planes_of(win, inf['ph'], (x0, y0), inf['black'])
    bd = {nm: float(obv[q]) for q, nm in enumerate(RE.NAMES)}
    return planes, off, float(est['a']), bd, inf


def main():
    path, boxes = sys.argv[1], sys.argv[2]
    P, off, a, bd, inf = load(path, boxes)
    EM = SR.block_energies(P, a, bd, off)
    reg = SR.pick_region(EM)
    B = SR.region_blocks(EM, reg['tiles']) if reg else np.zeros((0, 3))
    E = B.sum(axis=0)
    print(f'{os.path.basename(path)} ISO {inf["iso"]} a {a:.2f}')
    if len(B):
        print(
            f'  region tiles {reg["tiles"]}: L1 {math.log(E[0] / E[1]):.3f} (table 0.054-0.844), L2 {math.log(E[1] / E[2]):.3f}'
        )
    # all tiles: L1, L2 distribution
    nty, ntx = EM['tstate'].shape
    L = []
    for ty in range(nty):
        for tx in range(ntx):
            b = SR.tile_blocks(EM, ty, tx).sum(axis=0)
            if b.size and b[2] > 0 and b[1] > b[2] and b[0] > 0:
                L.append((math.log(b[0] / b[1]), math.log(b[1] / b[2])))
    L = np.array(L)
    if len(L):
        print(
            f'  tiles with a reading {len(L)}: L1 q10/50/90 {np.percentile(L[:, 0], [10, 50, 90]).round(3)}, '
            f'L2 q10/50/90 {np.percentile(L[:, 1], [10, 50, 90]).round(3)}'
        )
    # shared noise: cross products on tiles without an edge core, per scale, z over 16 x 16 blocks
    G1, G2 = P['G1'], P['G2']
    flat_t = EM['tstate'] == 0
    S = SR.TILE_B * SR.BLOCK
    for s_i, sig in enumerate(RE.SCALES):
        ay, ax, _ = RE.gradient(G1, 'G1', sig, off)
        by, bx, _ = RE.gradient(G2, 'G2', sig, off)
        m = ay * by + ax * bx
        m11 = ay * ay + ax * ax
        vals, auto = [], []
        for ty in range(nty):
            for tx in range(ntx):
                if not flat_t[ty, tx]:
                    continue
                for i0 in range(ty * S, min((ty + 1) * S, m.shape[0] - SR.BLOCK), SR.BLOCK):
                    for j0 in range(tx * S, min((tx + 1) * S, m.shape[1] - SR.BLOCK), SR.BLOCK):
                        vals.append(m[i0 : i0 + SR.BLOCK, j0 : j0 + SR.BLOCK].mean())
                        auto.append(m11[i0 : i0 + SR.BLOCK, j0 : j0 + SR.BLOCK].mean())
        v = np.array(vals)
        if len(v) > 4:
            z = v.mean() / (v.std() / math.sqrt(len(v)))
            print(
                f'  flat blocks {len(v)}, scale {sig}: cross mean {v.mean():.3g} (z {z:+.1f}), cross / auto {v.mean() / np.mean(auto):+.4f}'
            )
        # y-only and x-only components separately (row pattern shows in y-gradients... or x)
        vy = (ay * by)[: (m.shape[0] // 16) * 16, : (m.shape[1] // 16) * 16]
        vx = (ax * bx)[: (m.shape[0] // 16) * 16, : (m.shape[1] // 16) * 16]
        print(
            f'    whole strip: y-part cross/auto {vy.mean() / np.mean(ay * ay):+.4f}, x-part {vx.mean() / np.mean(ax * ax):+.4f}'
        )


if __name__ == '__main__':
    main()
