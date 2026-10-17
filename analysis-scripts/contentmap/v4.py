# THROWAWAY spike (Content Map, round 2, 2026-10-17). Not runtime.
"""Variant V4: ONE Hann window over the whole window (as the runtime RAW Detail), multiplied by the content map.

The content flags of the map tiles (cmap.content, 64 sensor px tiles, grid anchored at the box origin) are upsampled to
sensor px, padded with the edge value over the window margin, averaged to 8 px cells, blurred with a Gaussian of
sigma = SIGMA px and floored at 0; the weight is 1 inside content, about 0 deep in sky, and smooth across the tile edges.
The cross spectrum is the runtime's (field/rawfeat.lum_features): G1+G2 against R+B, one FFT of the full window, same bands.
Differences, stated: the plane means are the weight-squared means (a flat sky level would otherwise leak through the
window); the noise variance per cell uses those means and sum(w^2) of the combined window, as lum_from_sums.
With weight 1 and plain means the function reproduces rawfeat.lum_features (self_test).
"""

import math

import numpy as np

import cmap
from field import rawfeat

SIGMA = 32.0  # sensor px, Gaussian blur of the upsampled content flags
CELL = 8  # sensor px, resolution at which the blur is done


def weight_map(ex, a, shape, sigma=SIGMA):
    """the content weight (float32, shape H x W sensor px of the window), or None when the box has no map grid"""
    c, _ = cmap.content(ex, a)
    if c is None:
        return None
    H, W = shape
    T = 2 * cmap.CMAP_TILE
    up = np.repeat(np.repeat(c.astype(np.float64), T, 0), T, 1)  # box grid, sensor px
    y0, x0 = ex['y0'], ex['x0']
    full = np.pad(up, ((y0, max(0, H - y0 - up.shape[0])), (x0, max(0, W - x0 - up.shape[1]))), mode='edge')[:H, :W]
    h8, w8 = H // CELL, W // CELL
    coarse = full[: h8 * CELL, : w8 * CELL].reshape(h8, CELL, w8, CELL).mean((1, 3))
    sm = cmap.blur(coarse, sigma / CELL)
    out = np.repeat(np.repeat(sm, CELL, 0), CELL, 1)
    out = np.pad(out, ((0, H - out.shape[0]), (0, W - out.shape[1])), mode='edge')
    return np.maximum(out, 0.0).astype(np.float32)


def sums_weighted(win, ph, black, obv, origin, wt=None, wmean=True):
    """band sums of the windowed cross spectrum with Hann x wt (wt None = 1): dict as rawfeat.lum_features' sums"""
    img = np.asarray(win)
    H, W = img.shape
    H -= H % 2
    W -= W % 2
    img = img[:H, :W]
    offs = rawfeat.plane_offsets(ph, origin)
    blk = np.broadcast_to(np.asarray(black, np.float32), (4,))
    w = np.outer(np.hanning(H), np.hanning(W)).astype(np.float32)
    if wt is not None:
        w = w * wt[:H, :W]
    w2s = float((w**2).sum())
    if w2s <= 0:
        return None
    g = np.zeros((H, W), np.float32)
    rb = np.zeros((H, W), np.float32)
    means = []
    for k, (r, c) in enumerate(offs):
        p = img[r::2, c::2].astype(np.float32) - blk[k]
        wp2 = w[r::2, c::2] ** 2
        m = float((wp2 * p).sum() / max(float(wp2.sum()), 1e-12)) if wmean else float(p.mean())
        means.append(m)
        (g if k in (1, 2) else rb)[r::2, c::2] = p - m
    Fg = np.fft.rfft2(g * w)
    Frb = np.fft.rfft2(rb * w)
    idx, wtb, sel = rawfeat._bins(H, W)
    cross = (Fg.real * Frb.real + Fg.imag * Frb.imag)[sel]
    nb = len(rawfeat.EDGES) - 1
    x = np.bincount(idx, weights=cross * wtb, minlength=nb)
    n = np.bincount(idx, weights=wtb, minlength=nb)
    return dict(
        S_B2=float(x[list(rawfeat.B2)].sum()),
        S_REF=float(x[list(rawfeat.REF)].sum()),
        n_B2=float(n[list(rawfeat.B2)].sum()),
        n_REF=float(n[list(rawfeat.REF)].sum()),
        mean=means,
        ob=[float(v) for v in obv],
        w2=4 * w2s / 4,
    )


def lum_v4(ex, a, shift=0.0):
    """V4 features for one extract (needs ex['win']): dict lum_r2post, lum_z2_log10, ...; NaN features when there is no
    map grid, no content, or no usable a. 'wsum' = share of the plain Hann energy that the weight keeps"""
    nan = dict(
        lum_r2post=float('nan'),
        lum_z2_log10=float('nan'),
        z_B2=float('nan'),
        z_REF=float('nan'),
        r2=float('nan'),
        wsum=0.0,
    )
    if ex is None or ex.get('win') is None or ex.get('pm') is None or not (math.isfinite(a) and a > 0):
        return nan
    win = ex['win']
    origin = (ex['window'][0], ex['window'][1])
    obv = ex.get('obv') or ex['tiles'][0]['ob']
    wt = weight_map(ex, a, win.shape)
    s = sums_weighted(win, tuple(ex['ph']), ex['black'], obv, origin, wt)
    if s is None:
        return nan
    out = rawfeat.lum_from_sums(s, a, shift)
    h, w = win.shape
    out['wsum'] = float(
        ((np.outer(np.hanning(h - h % 2), np.hanning(w - w % 2)) * wt[: h - h % 2, : w - w % 2]) ** 2).sum()
        / (np.outer(np.hanning(h - h % 2), np.hanning(w - w % 2)) ** 2).sum()
    )
    return out


def self_test(ex):
    """max relative difference of S_B2, S_REF between sums_weighted (weight 1, plain means) and rawfeat.lum_features"""
    win = ex['win']
    origin = (ex['window'][0], ex['window'][1])
    obv = ex.get('obv') or ex['tiles'][0]['ob']
    s = sums_weighted(win, tuple(ex['ph']), ex['black'], obv, origin, None, wmean=False)
    f = rawfeat.lum_features(win, tuple(ex['ph']), ex['black'], obv, 1.0, origin=origin)
    return max(abs(s[k] - f[k]) / max(abs(f[k]), 1e-9) for k in ('S_B2', 'S_REF')), s['w2'] / f['w2']
