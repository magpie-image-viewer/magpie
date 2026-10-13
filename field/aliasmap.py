# SPDX-License-Identifier: GPL-3.0-or-later
"""Alias Map: where the RAW mosaic certainly resolves beyond the green-plane Nyquist limit (display only).

The two green planes G1 and G2 of a Bayer mosaic each sample the scene on a lattice of period 2 sensor px, so each has a
Nyquist limit of 0.25 cycles per sensor px per axis. G2 is resampled onto the G1 positions by a separable half-px shift
(a Lanczos-windowed sinc, band-limited to that limit). Content beyond the limit on exactly one axis folds into both planes
with opposite sign, content inside the limit (and in the corners, beyond it on both axes) agrees:

    G1 = B + A + n1,   G2s = B - A + n2s,   D = G1 - G2s = 2 A + (n1 - n2s)

so the noise-free excess of D is the power of detail the pixel grid cannot place (moire, aliasing): the sensor resolves
more than it samples there. The lens delivered that detail, so the area is "resolving at the sensor limit": a rating aid,
not a score. Noise is independent per sample with variance a m + b (a: the frame's Frame Noise slope, b: the green read
variance of the Dark Strip, m: signal above black), which gives the variance of every D px; the G1/G2 gain and offset
mismatch is removed by a regression of D on the local mean of S = G1 + G2s and by taking out the local 7 x 7 mean of D.

A tile is "certain" when its noise-normalised alias power is above zero at z >= Z_MIN: z = (mean D^2 - mean var_D) / se,
with se the standard error of the tile's sum of D^2 under the noise model alone. D is not white (the half-px
interpolator correlates neighbouring samples): its noise has the autocovariance C(k) = v (delta(k) + r(kx) r(ky)), r the
autocorrelation of the shift taps, so the sum over a tile has variance 2 S sum(v^2) with S = sum_k C(k)^2 / v^2 =
1 + 2 gs + (sum r^2)^2 and gs the variance gain of the interpolator (noise_gains). The test is one-sided and per tile (no
correction for the number of tiles; at z >= 3 a noise-only tile passes with probability about 0.1 %). The noise model
fits less well on bright flat areas of soft high-ISO frames (the false rate of a tile reaches 2.6 % in the brightest
fifth), so a certain tile is drawn only with at least MIN_NEIGHBOURS certain tiles among its 8 neighbours: isolated
specks are dropped, the contiguous bands of real detail stay (false rate in every luminance fifth <= 0.3 % on
ISO >= 6400 frames of D >= 4.5 px, notes/2026-10-14-alias-certificate.md section 5).

Derived and checked on synthetic data in notes/2026-10-14-alias-meter-spike.md (the prototype of this module is
notes/eagle/proto/2026-10-14-alias-meter.py; the Alias Meter as a rating input was killed there, this is its display
use). Display only: nothing here touches a level, a score or a cached value. numpy only.
"""

import math

import numpy as np

from field import rawedge

TILE = 16  # tile side (green-plane px; 32 sensor px)
Z_MIN = 3.0  # a tile is certain when its alias power is above the noise model by this many standard errors
MARGIN = 10  # plane px cut off every side of the maps (the interpolator and the 7 x 7 mean reach this far)
SHIFT_TAPS = 8  # half-width of the Lanczos window of the half-px shift
MIN_NEIGHBOURS = 2  # a certain tile is drawn only with at least this many certain tiles among its 8 neighbours
MIN_OK = 0.5  # share of the tile's px that must be free of saturation


def half_shift_taps(s, n=SHIFT_TAPS):
    """taps h[m] (m = -n+1 .. n) of a Lanczos-windowed sinc that samples a plane at index i + s, s = +-0.5 plane px:
    out[i] = sum_m P[i + m] h[m]. Returns (m, h); the taps sum to 1 so the DC level is kept"""
    m = np.arange(-n + 1, n + 1, dtype=float)
    x = s - m  # distance of the wanted point to sample i + m
    h = np.sinc(x) * np.sinc(x / n)
    return m.astype(int), h / h.sum()


def shift_axis(P, s, axis):
    """P sampled at index + s plane px along one axis (reflect padding at the borders)"""
    m, h = half_shift_taps(s)
    pad = [(0, 0), (0, 0)]
    pad[axis] = (-m[0], m[-1])
    Q = np.pad(P, pad, mode='reflect')
    L = P.shape[axis]
    out = np.zeros(P.shape, float)
    for mi, hi in zip(m, h):
        sl = [slice(None), slice(None)]
        sl[axis] = slice(mi - m[0], mi - m[0] + L)
        out += hi * Q[tuple(sl)]
    return out


def g2_on_g1(G2, off):
    """G2 resampled onto the G1 positions. off: (row, col) offset of the G2 grid relative to G1 in plane px (each +-0.5,
    rawedge.planes_of gives it as offsets['G2']): G1 sample (i, j) sits at G2 index (i - off_r, j - off_c)"""
    return shift_axis(shift_axis(G2, -off[0], 0), -off[1], 1)


def noise_gains():
    """(gs, S): gs the variance gain of white noise through the 2-D half-px shift, (sum h^2)^2, and S = 1 + 2 gs +
    (sum r^2)^2 with r the autocorrelation of the taps, the sum over the squared autocovariance of D's noise in units
    of v^2 (see the module docstring)"""
    _, h = half_shift_taps(0.5)
    r = np.correlate(h, h, 'full')
    gs = float((h**2).sum() ** 2)
    return gs, 1.0 + 2.0 * gs + float((r**2).sum() ** 2)


def box_mean(x, r):
    """(2r+1)^2 box mean with reflect padding"""
    k = 2 * r + 1
    p = np.pad(x, r, mode='reflect')
    c = np.pad(np.cumsum(np.cumsum(p, 0), 1), ((1, 0), (1, 0)))
    return (c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]) / (k * k)


def alias_maps(G1, G2, off, a, b, white_mb=None, margin=MARGIN):
    """per-px maps of the two green planes on their common interior. G1, G2: black-subtracted planes (DN), the same index
    grid; off: G2 offset in plane px; a, b: the noise model (DN^2 per DN, DN^2); white_mb: white minus black (DN) for the
    saturation mask, or None. Returns dict(D (cleaned difference), varD (its noise variance), ok (no saturation near)),
    cropped by margin plane px on each side"""
    G2s = g2_on_g1(G2, off)
    D = G1 - G2s
    S = G1 + G2s
    gs, _ = noise_gains()
    v = a * np.maximum(box_mean(S / 2, 2), 0.0) + b  # per-plane noise variance, DN^2
    varD = v * (1 + gs)
    # green imbalance leaks the baseband into D: regress D on the local mean of S (two numbers over the region), then
    # take out the local 7 x 7 mean (a slowly varying mismatch); the mean removal takes 1/49 of the white-noise variance
    Lm = box_mean(S, 3)
    sl = (slice(margin, -margin), slice(margin, -margin))
    X = np.stack([np.ones(Lm[sl].size), Lm[sl].ravel()], 1)
    coef, *_ = np.linalg.lstsq(X, D[sl].ravel(), rcond=None)
    Dc = D - coef[0] - coef[1] * Lm
    Dc = Dc - box_mean(Dc, 3)
    varD = varD * (1 - 2 / 49 + 1 / 49)
    ok = np.ones(D.shape, bool)
    if white_mb is not None:
        sat = (G1 > 0.9 * white_mb) | (G2 > 0.9 * white_mb)
        ok = box_mean(sat.astype(float), 4) == 0
    return dict(D=Dc[sl], varD=varD[sl], ok=ok[sl])


def tile_z(M, T=TILE):
    """the alias z of every T x T tile of the maps of alias_maps: (mean D^2 - mean var_D) / se, tiles with under MIN_OK
    clean px give NaN. Returns a (tiles_y, tiles_x) array"""
    gs, S = noise_gains()
    ok = M['ok']
    ny, nx = M['D'].shape[0] // T, M['D'].shape[1] // T

    def ts(x):
        return np.where(ok, x, 0.0)[: ny * T, : nx * T].reshape(ny, T, nx, T).sum((1, 3))

    n = ts(np.ones(ok.shape))
    excess = ts(M['D'] ** 2 - M['varD'])
    # the sum of D^2 over a tile has variance 2 S sum(v^2) under the noise model alone (S: noise_gains; v: the variance
    # of one plane sample, var_D / (1 + gs))
    se = np.sqrt(2.0 * S * ts((M['varD'] / (1 + gs)) ** 2))
    with np.errstate(invalid='ignore', divide='ignore'):
        z = excess / se
    z = np.where(n >= MIN_OK * T * T, z, np.nan)
    return z


def neighbour_count(mask):
    """the number of True tiles among the 8 neighbours of every tile of a boolean mask (tiles_y, tiles_x); the mask edge
    counts as False. Returns an int array of the mask's shape"""
    p = np.pad(mask.astype(np.int16), 1)
    ny, nx = mask.shape
    return sum(p[1 + dy : 1 + dy + ny, 1 + dx : 1 + dx + nx] for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dy or dx)


def tiles(mosaic, ph, origin, black, a, obv, white, z_min=Z_MIN, T=TILE):
    """the certain-alias tile mask of a mosaic window (certain tiles with under MIN_NEIGHBOURS certain neighbours are
    dropped). mosaic: sensor window (rows, cols) of the CR3; ph: its CFA phase (rawcrop.info()['ph']); origin: the window's (x, y) on the sensor; black: black levels in plane order R, G1, G2, B;
    a: the frame's shot slope; obv: the plane read variances (R, G1, G2, B, ...) of rawgate._noise_read; white: the white
    level. Returns dict(mask (tiles_y, tiles_x) bool, z (tiles_y, tiles_x), x0, y0 (sensor px of the first tile's corner),
    side (tile side in sensor px), share (drawn tiles over tiles with a reading)), or None when the window is under 3
    tiles a side"""
    planes, offs = rawedge.planes_of(mosaic, ph, origin, black)
    if min(planes['G1'].shape) < 2 * MARGIN + 3 * T:
        return None
    a = float(a) if math.isfinite(float(a)) and float(a) > 0 else 0.0
    b = 0.5 * (float(obv[1]) + float(obv[2]))
    M = alias_maps(planes['G1'], planes['G2'], offs['G2'], a, b, float(white) - 0.5 * (black[1] + black[2]))
    z = tile_z(M, T)
    mask = np.nan_to_num(z, nan=-1.0) >= z_min
    mask &= neighbour_count(mask) >= MIN_NEIGHBOURS  # drop the isolated certain tiles
    from field import rawfeat_cpp

    r1, c1 = rawfeat_cpp.plane_offsets(ph, origin)[1]  # sensor offset of the window's first G1 sample
    valid = np.isfinite(z)
    return dict(
        mask=mask,
        z=z,
        x0=int(origin[0]) + int(c1) + 2 * MARGIN,
        y0=int(origin[1]) + int(r1) + 2 * MARGIN,
        side=2 * T,
        share=float(mask.sum()) / max(1, int(valid.sum())),
    )
