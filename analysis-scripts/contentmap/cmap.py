# THROWAWAY spike (Content Map, 2026-10-17). Not runtime. numpy only; reuses field/ functions.
"""Content Map and content-tile RAW Detail, after notes/eagle/2026-10-17-noedge-sky-box.md and its prototype
notes/eagle/proto/2026-10-17-content-restricted.py, rewritten so that it is cheap to run on 1500 frames.

Differences from the prototype (stated, not hidden):
  * The Content Map grid is anchored at the top-left corner of the target box (the prototype anchored it at the window
    corner), so one 128 sensor px RAW Detail tile is exactly 2 x 2 map tiles. Box sizes that are not a multiple of 64
    sensor px lose the remainder on the right and bottom (same for the RAW Detail tiles, multiples of 128).
  * The map is stored as a-independent ingredients (per map tile: mean band-pass product, mean local signal), because
    the noise slope a of a frame comes from the folder chain (field/framenoise.py) after all frames are read. The
    signal-to-noise ratio of a tile is then pm / ((a * mm + b) * DoG gain), exactly the prototype's value.
  * The Gaussian blur is a sum of shifted slices (edge padded, identical result to the prototype's convolution).
  * RAW Detail tiles use the same library call as the runtime (rawfeat_cpp.lum_features) on each 128 px tile.
Units: sensor px for windows and tiles; half px (one Bayer plane sample) inside the map; DN above black.
"""

import math

import numpy as np

from field import rawfeat, rawfeat_cpp

TILE = 128  # sensor px, RAW Detail tile (own Hann window)
CMAP_TILE = 32  # half px = 64 sensor px, Content Map tile
DOG = (1.5, 6.0)  # half px, Gaussian sigmas of the band-pass (about 0.01-0.05 cycles per sensor px)
CONTENT_SNR = 1.0  # band signal power at least equal to the band noise power
TILE_CONTENT_MIN = 0.5  # a RAW Detail tile counts when at least half of it is content
KAPPA = 1.94  # variant B: the Hann cell-correlation factor of the band-sum noise (eagle, section 3.2)
Z_REF_MIN = 5.0  # variant B: coarse band detected at 5 sigma, else the reading is 'nodetail' (soft)
S_MIN = 0.15  # coverage rule: content share of the box below this withholds the level
A_MIN = 4  # coverage rule: content area in map tiles below this withholds the level


def gauss_kernel(sigma):
    r = int(math.ceil(4 * sigma))
    x = np.arange(-r, r + 1, dtype=np.float64)
    k = np.exp(-0.5 * (x / sigma) ** 2)
    return k / k.sum()


def blur(img, sigma):
    """separable Gaussian blur, edge padded, as a sum of shifted slices (cheap for sigma <= 6)"""
    k = gauss_kernel(sigma)
    r = len(k) // 2
    p = np.pad(img, r, mode='edge')
    h, w = img.shape
    t = np.zeros((h + 2 * r, w))
    for i, kv in enumerate(k):
        t += kv * p[:, i : i + w]
    out = np.zeros((h, w))
    for i, kv in enumerate(k):
        out += kv * t[i : i + h]
    return out


_gain = []


def dog_noise_gain():
    """sum of the squared 2-D band-pass kernel: the variance gain of white noise through it"""
    if not _gain:
        n = 64
        d = np.zeros((2 * n + 1, 2 * n + 1))
        d[n, n] = 1.0
        k = blur(d, DOG[0]) - blur(d, DOG[1])
        _gain.append(float((k**2).sum()))
    return _gain[0]


def planes(win, ph, black, origin):
    """R, G1, G2, B planes of a mosaic (float64, DN above black) for the black levels (R, G1, G2, B)"""
    offs = rawfeat.plane_offsets(ph, origin)
    return [win[r::2, c::2].astype(np.float64) - black[k] for k, (r, c) in enumerate(offs)]


def map_ingredients(g1, g2, y0, x0, ny, nx):
    """per map tile of the grid anchored at half px (y0, x0), ny x nx tiles: (pm, mm), the mean of bp(G1) x bp(G2) (the
    band signal power, noise terms of G1 and G2 independent) and the mean local signal (DN, clipped at 0) of the tile"""
    bp1 = blur(g1, DOG[0]) - blur(g1, DOG[1])
    bp2 = blur(g2, DOG[0]) - blur(g2, DOG[1])
    prod = bp1 * bp2
    m = np.maximum(0.5 * (blur(g1, DOG[1]) + blur(g2, DOG[1])), 0.0)
    T = CMAP_TILE
    sl = np.s_[y0 : y0 + ny * T, x0 : x0 + nx * T]
    pm = prod[sl].reshape(ny, T, nx, T).mean((1, 3))
    mm = m[sl].reshape(ny, T, nx, T).mean((1, 3))
    return pm, mm


def snr_map(pm, mm, a, b):
    """the content signal-to-noise ratio per map tile for the noise slope a and the green read-noise variance b"""
    return pm / ((a * mm + b) * dog_noise_gain())


def tile_sums(win, ph, black, obv, origin, y, x):
    """the a-independent RAW Detail sums of the TILE x TILE sensor px tile at window offset (y, x)"""
    f = rawfeat_cpp.lum_features(
        win[y : y + TILE, x : x + TILE], ph, black, obv, 1.0, origin=(origin[0] + x, origin[1] + y), threads=1
    )
    return {k: f[k] for k in ('S_B2', 'S_REF', 'n_B2', 'n_REF', 'mean', 'ob', 'w2')}


def box_geometry(win_shape, box_in_win):
    """(y0, x0 in sensor px, even; ny, nx map tiles) of the box grid inside the window"""
    bx0, by0, bx1, by1 = box_in_win
    bx0, by0 = (max(0, bx0) + 1) & ~1, (max(0, by0) + 1) & ~1
    bx1, by1 = min(win_shape[1], bx1), min(win_shape[0], by1)
    return by0, bx0, max(0, (by1 - by0) // (2 * CMAP_TILE)), max(0, (bx1 - bx0) // (2 * CMAP_TILE))


def extract(win, ph, black, obv, origin, box_in_win):
    """everything of one window that does not depend on the noise slope a: the map ingredients (pm, mm), the grid
    geometry, and the RAW Detail sums of every TILE x TILE tile of the box grid (row-major over the RAW tiles; a RAW tile
    (i, j) covers map tiles 2i..2i+1, 2j..2j+1). Returns dict(y0, x0, ny, nx, pm, mm, b, tiles, ti, tj)"""
    y0, x0, ny, nx = box_geometry(win.shape, box_in_win)
    out = dict(y0=y0, x0=x0, ny=ny, nx=nx, b=float(np.mean([obv[1], obv[2]])), tiles=[], ti=[], tj=[], pm=None, mm=None)
    if ny < 1 or nx < 1:
        return out
    _, g1, g2, _ = planes(win, ph, black, origin)
    out['pm'], out['mm'] = map_ingredients(g1, g2, y0 // 2, x0 // 2, ny, nx)
    for i in range(ny // 2):
        for j in range(nx // 2):
            out['tiles'].append(tile_sums(win, ph, black, obv, origin, y0 + i * TILE, x0 + j * TILE))
            out['ti'].append(i)
            out['tj'].append(j)
    return out


def content(ex, a):
    """(content flags per map tile, snr per map tile) of an extract() result for the slope a; None when no grid"""
    if ex['pm'] is None:
        return None, None
    snr = snr_map(ex['pm'], ex['mm'], a, ex['b'])
    return snr >= CONTENT_SNR, snr


def coverage(ex, a):
    """(share, area): content map tiles over all map tiles of the box grid, and their count; (0.0, 0) without a grid"""
    c, _ = content(ex, a)
    if c is None:
        return 0.0, 0
    return float(c.mean()), int(c.sum())


def kept_tiles(ex, a):
    """indexes of the RAW Detail tiles that are at least TILE_CONTENT_MIN content"""
    c, _ = content(ex, a)
    keep = []
    for k, (i, j) in enumerate(zip(ex['ti'], ex['tj'])):
        if c[2 * i : 2 * i + 2, 2 * j : 2 * j + 2].mean() >= TILE_CONTENT_MIN:
            keep.append(k)
    return keep


def vpb_of(s, a):
    """noise variance of the cross spectrum per cell of one tile (as rawfeat.lum_from_sums)"""
    nR, nG1, nG2, nB = ((a * max(m, 0.0) + v) * s['w2'] / 4 for m, v in zip(s['mean'], s['ob']))
    return (nG1 + nG2) * (nR + nB)


def lum_of_tiles(sums_list, a, shift=0.0, kappa=1.0, gate=False):
    """lum_r2post, lum_z2_log10, z_B2, z_REF, r2 from the sums of the chosen tiles: the band sums and their noise
    variances add over the tiles, then as rawfeat.lum_from_sums. kappa divides z (variant B); gate: z_REF below
    Z_REF_MIN reads as no coarse band (r2 NaN: the soft side of the posterior). No tile or no usable a: NaN features."""
    nan = float('nan')
    out = dict(lum_r2post=nan, lum_z2_log10=nan, z_B2=nan, z_REF=nan, r2=nan)
    if not sums_list or not (np.isfinite(a) and a > 0):
        return out
    s2 = sum(s['S_B2'] for s in sums_list)
    sr = sum(s['S_REF'] for s in sums_list)
    v2 = sum(vpb_of(s, a) * s['n_B2'] for s in sums_list)
    vr = sum(vpb_of(s, a) * s['n_REF'] for s in sums_list)
    z2 = float(s2 / np.sqrt(max(v2, 1e-9))) / kappa
    zr = float(sr / np.sqrt(max(vr, 1e-9))) / kappa
    r2 = float(np.log10(max(s2, 1e-3 * abs(sr)) / sr)) if sr > 0 else nan
    if gate and zr < Z_REF_MIN:
        r2 = nan
    return dict(
        lum_r2post=rawfeat.posterior(r2, z2, zr, shift),
        lum_z2_log10=float(np.log10(max(z2, rawfeat.Z_FLOOR))),
        z_B2=z2,
        z_REF=zr,
        r2=r2,
    )
