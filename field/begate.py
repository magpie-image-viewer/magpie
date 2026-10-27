# SPDX-License-Identifier: GPL-3.0-or-later
"""Box Edges gate maps (merged34, owner 2026-10-27: "we need to fix the dark boxes regardless"): the per-sample range floor that
the two-pass Box Edges of the RAW Box reads (cppbox.measure_u8_2p range_floor, sharplib sharp_measure_tiles_nf).

The library admits a pixel as a Box Edges candidate when its local range (11 x 11 max - min on the 2 x 2 binned grey) is at least
40 grey levels. On dark content the Scoring Tone's gain lifts correlated noise (demosaic and Box Shrink leave it correlated over
1-1.5 px) past that floor, so Box Edges reads a constant, sharp-looking value on every frame of a focus sweep
(notes/eagle/2026-10-27-lowiso-stacks.md section 2.5). Two maps raise the floor where the contrast is noise:

- 'nrf', the Noise Range Floor: at each binned sample, rawcrop.NRF_K times the noise sd the frame's own noise line leaves in the
  binned scoring grey at the sample's grey level (rawcrop.noise_range_floor, measured on synthetic flat patches through the box's
  own steps).
- 'coh', the Coherent Contrast gate (eagle's proposal 1, notes/eagle/2026-10-27-lowiso-algos.md section 5): the two green planes
  G1 and G2 of the RAW window carry independent noise, so the window mean of the product of their gradients (the cross energy)
  has mean 0 under noise alone. A sample whose cross energy is below COH_Z standard deviations of that null gets an
  unreachable floor (BIG). The null sd comes from the frame's noise line at the local level of each plane.

MODE (MAGPIE_BE_GATE, a study switch) picks 'nrf' (shipped), 'coh', 'both' (the larger floor of the two) or 'off' (the fixed
40-level floor alone); a mode other than MODE_SHIPPED puts a suffix on rawgate.GATE_V and af_field.CACHE_V (tag())."""

import os

import numpy as np

MODE_SHIPPED = 'nrf'
MODES = ('nrf', 'coh', 'both', 'off')
COH_SIGMA = 1.0  # plane px: sigma of the Gaussian derivative of the cross energy (2 sensor px, the Box Edges band)
COH_WIN = 11  # plane px: side of the window mean of the cross energy (the library's 11 x 11 half-res range window)
COH_Z = 3.0  # null sd: a sample is coherent when its window cross energy reaches COH_Z sd of the independent-noise null (one-sided p 0.0013)
BIG = 1.0e9  # grey levels: an unreachable range floor (finite, as the library requires)


def _mode():
    """MODE from MAGPIE_BE_GATE: unset, empty or unknown is MODE_SHIPPED"""
    v = os.environ.get('MAGPIE_BE_GATE', '').strip().lower()
    return v if v in MODES else MODE_SHIPPED


MODE = _mode()


def tag():
    """'' for the shipped mode, else '+be<mode>' (the suffix of rawgate.GATE_V and af_field.CACHE_V)"""
    return '' if MODE == MODE_SHIPPED else f'+be{MODE}'


def half_shape(img):
    """(rows, cols) of the half grid of the 2-D image img, as the library requires: ((h + 1) // 2, (w + 1) // 2)"""
    return (img.shape[0] + 1) // 2, (img.shape[1] + 1) // 2


def lut_map(img, lut):
    """float32 half-grid map of the uint8 grey img: lut (256 grey levels, rawcrop.noise_range_floor) read at the rounded mean of
    each 2 x 2 cell (an odd last row or column is a 1-pixel cell). The cells start at image pixel (0, 0); the library reads the
    map at (crop origin + 2 hx) >> 1, so when the analysed crop starts on an odd pixel the floor comes from a cell offset by
    one pixel (negligible for a floor)"""
    h, w = img.shape
    hh, hw = half_shape(img)
    p = np.zeros((2 * hh, 2 * hw), np.float32)
    p[:h, :w] = img
    if h % 2:
        p[h, :w] = img[h - 1]
    if w % 2:
        p[:, w] = p[:, w - 1]
    m = p.reshape(hh, 2, hw, 2).mean((1, 3))
    return np.asarray(lut, np.float32)[np.clip(np.rint(m), 0, 255).astype(np.intp)]


def _sep(a, kx, ky):
    """a filtered by the 1-D kernels kx (along columns, axis 1) and ky (along rows, axis 0) of the same odd length, reflect
    padding, same size"""
    r = len(kx) // 2
    H, W = a.shape
    p = np.pad(a, r, mode='reflect')
    t = sum(kx[i] * p[:, i : i + W] for i in range(len(kx)))
    return sum(ky[i] * t[i : i + H, :] for i in range(len(ky)))


def _gauss(sigma):
    """(g, dg): the normalised Gaussian of sigma and its derivative, radius ceil(3 sigma)"""
    r = int(np.ceil(3 * sigma))
    t = np.arange(-r, r + 1, dtype=np.float64)
    g = np.exp(-0.5 * t * t / (sigma * sigma))
    g /= g.sum()
    return g, -t / (sigma * sigma) * g


def _boxmean(a, k):
    """the k x k window mean of a (edges replicated), same size"""
    r = k // 2
    p = np.pad(a, ((r + 1, r), (r + 1, r)), mode='edge')
    c = p.cumsum(0).cumsum(1)
    s = c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]
    return s / float(k * k)


def _cross(g1, g2):
    """the window cross energy of two planes: mean over COH_WIN of (d/dx G1)(d/dx G2) + (d/dy G1)(d/dy G2), derivatives of a
    Gaussian of COH_SIGMA"""
    g, dg = _gauss(COH_SIGMA)
    c = _sep(g1, dg, g) * _sep(g2, dg, g) + _sep(g1, g, dg) * _sep(g2, g, dg)
    return _boxmean(c, COH_WIN)


_UNIT = []


def unit_sd():
    """the sd of _cross over two independent unit white noise fields (a constant of COH_SIGMA and COH_WIN, computed once with a
    fixed seed on 512 x 512 fields)"""
    if not _UNIT:
        rng = np.random.default_rng(20261027)
        a, b = rng.standard_normal((2, 512, 512))
        _UNIT.append(float(_cross(a, b)[32:-32, 32:-32].std()))
    return _UNIT[0]


def coherent_map(mosaic, origin, ph, black, obv, a, grey_origin, shape):
    """float32 half-grid map (shape: half_shape of the grey image): 0 where the G1 x G2 cross energy is coherent, BIG elsewhere.
    mosaic: the full (unshrunk) decode of a window whose pixel (0, 0) is the sensor pixel origin (x, y); ph: the CFA phase;
    black, obv: the 4 black levels and Dark Strip read variances (R, G1, G2, B); a: the frame's shot-noise slope (DN^2 per DN);
    grey_origin: the sensor pixel (x, y) of the grey image's pixel (0, 0). A half-grid cell outside the window is BIG"""
    from field import rawfeat

    offs = rawfeat.plane_offsets(ph, origin)
    (r1, c1), (r2, c2) = offs[1], offs[2]
    H2, W2 = mosaic.shape[0] // 2, mosaic.shape[1] // 2
    g1 = mosaic[r1 : r1 + 2 * H2 : 2, c1 : c1 + 2 * W2 : 2][:H2, :W2].astype(np.float64) - float(black[1])
    g2 = mosaic[r2 : r2 + 2 * H2 : 2, c2 : c2 + 2 * W2 : 2][:H2, :W2].astype(np.float64) - float(black[2])
    hh, hw = min(g1.shape[0], g2.shape[0]), min(g1.shape[1], g2.shape[1])
    g1, g2 = g1[:hh, :hw], g2[:hh, :hw]
    ce = _cross(g1, g2)
    m1, m2 = _boxmean(g1, COH_WIN), _boxmean(g2, COH_WIN)
    v1 = np.maximum(float(a) * np.maximum(m1, 0.0) + float(obv[1]), 1e-9)  # DN^2 per G1 sample at the local level
    v2 = np.maximum(float(a) * np.maximum(m2, 0.0) + float(obv[2]), 1e-9)
    z = ce / (np.sqrt(v1 * v2) * unit_sd())
    ok = z >= COH_Z
    out = np.full(shape, BIG, np.float32)
    ys = (grey_origin[1] + 2 * np.arange(shape[0]) - origin[1] - r1) // 2  # G1 plane row of each half-grid row
    xs = (grey_origin[0] + 2 * np.arange(shape[1]) - origin[0] - c1) // 2
    iy, ix = (ys >= 0) & (ys < hh), (xs >= 0) & (xs < hw)
    if iy.any() and ix.any():
        sub = ok[np.ix_(ys[iy], xs[ix])]
        out[np.ix_(iy, ix)] = np.where(sub, 0.0, BIG).astype(np.float32)
    return out
