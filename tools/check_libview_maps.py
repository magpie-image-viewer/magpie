#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the library view's Band Detail and Texture Map computations (field/libview.py) on synthetic images.

usage: python3 tools/check_libview_maps.py

No sharpness library and no raw file is needed: the debug dict the maps read is built here from a synthetic crop.
Checks: the Gaussian blur keeps the mean and matches a known variance drop; the maps have the expected shape; a
grain-only image gives an almost empty map (almost every block is marked "grain dominates"); a sharp step edge
gives energy in the blocks it crosses and marks them as detail. Exit status 1 when a check fails.
"""

import os, sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from field import libview as lv

fails = []


def check(name, ok, info=''):
    print(('ok   ' if ok else 'FAIL ') + name + (' ' + info if info else ''))
    if not ok:
        fails.append(name)


def make_dbg(crop, grain_sigma=6.0):
    """the debug dict for a crop: the grain energies are what the same operators give on the (grain-only) reference
    noise image of the same sigma, as the library measures them in flat blocks"""
    rng = np.random.default_rng(7)
    ref = (128 + grain_sigma * rng.standard_normal((512, 512))).astype(np.float32)
    dog = lv.gauss_blur(ref, 0.5) - lv.gauss_blur(ref, 1.0)
    b2 = lv.gauss_blur(ref, 1.0) - lv.gauss_blur(ref, 2.0)
    rb = lv.bin2(ref)
    b3 = lv.gauss_blur(rb, 1.0) - lv.gauss_blur(rb, 2.0)
    h, w = crop.shape
    return dict(
        crop=crop,
        grain_sigma=np.full((h // 2, w // 2), grain_sigma, np.float32),
        noise_ref=grain_sigma,
        grain_energy=[0.0, float((dog * dog).mean()), 0.0, 0.0, 0.0],
        tex_grain=[float((b2 * b2).mean()), float((b3 * b3).mean()), 1.0],
        box=[32, 32, 32 + 192, 32 + 192],
        x0=0,
        y0=0,
    )


# Gaussian blur: keeps a constant, and cuts the variance of white noise by the known factor 1 / (4 pi sigma^2)
c = lv.gauss_blur(np.full((40, 40), 5.0, np.float32), 1.5)
check('gauss_blur keeps a constant image', np.allclose(c, 5.0, atol=1e-4))
n = np.random.default_rng(1).standard_normal((600, 600)).astype(np.float32)
ratio = float(lv.gauss_blur(n, 2.0).var()) / float(n.var())
check('gauss_blur variance drop matches 1/(4 pi s^2)', abs(ratio - 1 / (4 * np.pi * 4.0)) < 0.004, 'ratio %.4f' % ratio)

# grain only: 256 x 256 crop, AF box 192 px inside it
rng = np.random.default_rng(3)
grain = (128 + 6.0 * rng.standard_normal((256, 256))).astype(np.float32)
dbg = make_dbg(grain)
bm = lv.band_detail_map(dbg)
# the blocks tile the crop from the AF box's corner: (256 - 32) / 16 = 14
check(
    'band map shape (14 x 14 blocks of 16 px)',
    bm is not None and bm['excess'].shape == (14, 14),
    str(None if bm is None else bm['excess'].shape),
)
det = (lv.detail_index(bm, lv.GRAIN_K['band']) > 1).mean()
check('band map of grain only is almost empty', det <= 0.05, 'detail blocks %.1f %%' % (100 * det))
tm = lv.texture_map(dbg)
check(
    'texture maps shape (7 x 7 blocks of 32 px)',
    tm is not None and tm['tex2']['excess'].shape == (7, 7) and tm['tex3']['excess'].shape == (7, 7),
    str(None if tm is None else tm['tex2']['excess'].shape),
)
for k in ('tex2', 'tex3'):
    det = (lv.detail_index(tm[k], lv.GRAIN_K[k]) > 1).mean()
    check(k + ' map of grain only is almost empty', det <= 0.1, 'detail blocks %.1f %%' % (100 * det))

# a sharp step edge in the middle of the box, on the same grain
edge = grain.copy()
edge[:, 128:] += 80.0
dbg = make_dbg(edge)
bm = lv.band_detail_map(dbg)
ce = (128 - bm['x0']) // 16  # the edge lies on the boundary of blocks ce - 1 and ce
col = np.maximum(bm['energy'][:, ce - 1], bm['energy'][:, ce])
far = bm['energy'][:, 1]
check(
    'band energy on a step edge is well above the grain',
    float(col.mean()) > 2.5 * float(far.mean()),
    'edge %.1f, away %.1f' % (col.mean(), far.mean()),
)
idx = lv.detail_index(bm, lv.GRAIN_K['band'])
check(
    'the edge blocks are marked as detail, the flat ones as grain',
    bool(((idx[:, ce - 1] > 1) | (idx[:, ce] > 1)).all()) and float((idx[:, 1] > 1).mean()) <= 0.25,
)
tm = lv.texture_map(dbg)
for k in ('tex2', 'tex3'):
    ce = (128 - tm[k]['x0']) // 32
    col = np.maximum(tm[k]['energy'][:, ce - 1], tm[k]['energy'][:, ce])
    far = tm[k]['energy'][:, 0]
    check(
        k + ' energy on a step edge is above the grain',
        float(col.mean()) > 5 * float(far.mean()),
        'edge %.1f, away %.1f' % (col.mean(), far.mean()),
    )

# unmeasured grain: no map, and the layer PNG is fully clear
dbg = make_dbg(grain)
dbg['noise_ref'] = float('nan')
check('no map when the grain is not measured', lv.band_detail_map(dbg) is None and lv.texture_map(dbg) is None)

print('%d check(s) failed' % len(fails) if fails else 'all checks passed')
sys.exit(1 if fails else 0)
