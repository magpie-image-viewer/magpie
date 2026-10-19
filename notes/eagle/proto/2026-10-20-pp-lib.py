#!/usr/bin/env python3
# PROTOTYPE, not runtime code (eagle, 2026-10-20). Edge / texture push-pull: tile class map and class-masked readings.
"""Tile classes of a RAW target and the readings re-read on each class (notes/eagle/2026-10-20-edge-texture-pushpull.md).

Observation model (per green plane, DN above black, G1-grid coordinates in half px = one Bayer-plane sample):
    G1(x) = (h * scene)(x) + n1(x),  G2(x) = (h * scene)(x + d) + n2(x),  d = (0.5, -0.5) plane px on RGGB
    var n = a m + b  (a: the frame's shot slope, Frame Noise; b: the Dark Strip read variance of the plane), n1, n2 independent.
The blur h is what we want; the scene is unknown and differs from tile to tile (sky, outline, plumage, bokeh).

Per 16 x 16 plane-px tile (32 sensor px, the RAW Edge Width jackknife block) the class map reads, all from G1 x G2 products
(green-pair rule, KNOWLEDGE section 0: noise-unbiased, so every rule below is a ratio to a noise SD and works at any ISO):
  E_k    the cross-gradient energy sum_tile grad_k G1 . grad_k G2 at the three RAW Edge Width scales (k = f, m, c: Gaussian
         derivative sigma 0.6, 1.5, 3.0 half px), G2 sampled at the G1 positions (rawedge.gradient). E[E_k] holds signal only.
  SD_k   its noise-only SD: sqrt(var1 var2 V_k), var_i = a m_i + b_i at the tile's own level, V_k the lag sum of the gradient
         kernels' autocorrelations over the tile (derived below, checked on pure noise: z sd 1.0)
  z_k    E_k / SD_k, the detection SNR of shared structure at scale k
  core   the confirmed RAW Edge Width core px in the tile (rawedge.edge_mask: per-plane gradient z, direction agreement,
         FDR-chosen threshold; 0 core px on pure noise at ISO 100-25600, KNOWLEDGE 5c) and the orientation coherence R of
         their gradients (mean resultant length of the doubled angle: 1 = one direction, 0 = isotropic)
  y, p   log2 of the Gaussian-equivalent blur (sensor px) and the profile exponent from the energies pooled over the tile's
         guided neighbourhood (pool_neighbours: up to 5 x 5 tiles of the same kind and level) through the RAW Edge Width step
         table with the p guard (rawedge.solve); y_lo the same with E_f raised by 2 SD_f: the sharpest blur the tile's
         neighbourhood is compatible with
Classes:
  FLAT       nothing shared is detected: max_k z_k < Z_DET and no core px (sky, a blank wall; signal = noise)
  DEFOCUS    detected at the mid scale (z_m >= Z_DET: the structure is in the tile, not only in the coarse kernel's reach),
             and even the sharpest compatible blur is wide: 2^y_lo >= S_DEF = max(S_ABS, K_REL s_ref), or, for an edge tile, the
             mid / coarse step bound (step_bound_mc) >= S_DEF; s_ref the target's reference width (25th percentile of 2^y over
             tiles with pooled z_f >= Z_REF); bokeh, out-of-focus branches
  COARSE     detected only at the coarse scale (z_f, z_m < Z_DET) and not proven wide: too noisy to say (excluded, no vote)
  EDGE       detected, not DEFOCUS, core >= N_EDGE px with coherence R >= R_EDGE: one outline
  TEXTURE    detected at the fine or mid scale (z_f or z_m >= Z_DET), not DEFOCUS, not EDGE: plumage, bark, grass
  SAT        a tile with more than half its px in the saturation exclusion of RAW Edge Width
  OUTSIDE    the tile lies outside the ROI mask (covered < TILE_COVER)

Readings on the classes (family readings):
  edge     RAW Edge Width (rawedge.edge_mask + band sums + step table + jackknife) inside the EDGE tiles -> y_E, se_E, x_Ee
  texture  the same three-scale solve on the summed tile energies of the TEXTURE tiles, tile jackknife -> y_T, se_T; the Detail
           SNR (Empty Target band sums, emptytarget.measure with the TEXTURE mask) -> tdfT, tdmT; the cross-spectrum cutoff
           (cut_i, the sharplib Spectral Cutoff definition) on the TEXTURE mask -> cutT, and on EDGE + TEXTURE -> cutF
  defocus  the same solve on the DEFOCUS tiles -> y_D, se_D (the "not in focus here" vote)
Push-pull (one blur on the RAW Edge Width scale, log2 sensor px):
  w_E = 1 / se_E^2, w_T = 1 / se_T^2 (0 for a family with fewer than MIN_TILES tiles or no solve)
  y_PP = (w_E y_E + w_T (y_T - DELTA_T)) / (w_E + w_T),  se_PP = (w_E + w_T)^-1/2
  vote: if w_E + w_T = 0 or se_PP > SE_MAX, and the DEFOCUS family reads, y_PP = y_D, se_PP = se_D (state 'defocus')
  ROI mask: DEFOCUS tiles inside the mask join with weight w_D when they hold most of the information (w_D > w_E + w_T)
  x_PP = minus the posterior mean of y_PP under the RAW Edge Width prior N(MU0, TAU0^2) (as x_E)

Units: plane px (half px) for geometry, sensor px for blur widths, DN above black, cycles per sensor px. numpy only.
usage: pp-lib.py   (runs the synthetic self-test)"""

import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get('MAGPIE_REPO') or os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, REPO)
from field import emptytarget, rawedge  # noqa: E402

TILE = rawedge.BLOCK  # 16 plane px = 32 sensor px
Z_DET = 3.0  # detection SNR of a scale (one-sided; 0.13 % false per tile and scale under noise alone)
Z_REF = 5.0  # fine-scale SNR of the tiles that set the reference width
S_ABS = 3.0  # sensor px: a tile at least this wide (sharpest compatible) can be DEFOCUS
K_REL = 2.0  # ... and at least K_REL times the target's reference width
N_EDGE = 8  # core px of an EDGE tile (half a tile side)
R_EDGE = 0.6  # orientation coherence of an EDGE tile
R_POOL = 2  # tiles: the blur evidence of a tile is pooled over its (2 R_POOL + 1)^2 guided neighbourhood
M_GUIDE = (
    0.4  # |ln m_u - ln m_t| up to which a neighbour u counts (level guide: a dark bird does not pool with bright sky)
)
MIN_TILES = 4  # tiles of a family reading (the jackknife needs blocks)
SE_MAX = 0.5  # log2: a push-pull reading less certain than this gives way to the defocus vote
DELTA_T = 0.0  # texture-to-edge offset of y (log2); measured label-free in the note, section 5
CLASSES = ('outside', 'flat', 'defocus', 'coarse', 'edge', 'texture', 'sat')
OUTSIDE, FLAT, DEFOCUS, COARSE, EDGE, TEXTURE, SAT = range(7)
COLOURS = {  # overlay tints (RGB)
    OUTSIDE: (0, 0, 0),
    FLAT: (70, 130, 255),
    DEFOCUS: (255, 150, 0),
    COARSE: (150, 150, 150),
    EDGE: (255, 40, 40),
    TEXTURE: (40, 220, 60),
    SAT: (255, 0, 255),
}


# ---------------------------------------------------------------------------------------------------------------------
# noise-only variance of a tile's cross-gradient energy (derived; checked numerically in selftest_null)
# ---------------------------------------------------------------------------------------------------------------------
def _xcorr(u, v):
    """c(l) = sum_t u(t) v(t + l) for l = -(n-1) .. (n-1), both 1-D of length n"""
    n = len(u)
    return np.array([np.sum(u[max(0, -l) : n - max(0, l)] * v[max(0, l) : n - max(0, -l)]) for l in range(-n + 1, n)])


_V_CACHE = {}


def null_V(sigma, off_g1, off_g2, h, w):
    """V such that Var(sum over an h x w tile of grad G1 . grad G2) = var1 var2 V under white noise.

    grad_x G = (g_y (x) d_x) * G, grad_y G = (d_y (x) g_x) * G (rawedge.gradient: separable Gaussian g and derivative d, each
    plane with its own sub-pixel shift). With n1, n2 independent white noise of unit variance and Q = gx1 gx2 + gy1 gy2,
      Cov(Q_i, Q_j) = Rx1 Rx2 + Ry1 Ry2 + Rxy1 Rxy2 + Ryx1 Ryx2,  evaluated at the lag l = j - i,
    R_ab(l) = sum_t h_a(t) h_b(t + l) the kernel cross-correlations, separable into 1-D factors. The tile sum has variance
    sum_l count(l) Cov(l), count(l) = (h - |ly|)(w - |lx|) the pairs of tile px at lag l."""
    key = (sigma, off_g1, off_g2, h, w)
    if key in _V_CACHE:
        return _V_CACHE[key]
    facs = []
    for oy, ox in (off_g1, off_g2):
        _ty, gy, dy = rawedge.kernels(sigma, -oy)
        _tx, gx, dx = rawedge.kernels(sigma, -ox)
        facs.append(
            dict(
                gg_y=_xcorr(gy, gy), dd_y=_xcorr(dy, dy), gd_y=_xcorr(gy, dy), dg_y=_xcorr(dy, gy),
                gg_x=_xcorr(gx, gx), dd_x=_xcorr(dx, dx), gd_x=_xcorr(gx, dx), dg_x=_xcorr(dx, gx),
            )
        )  # fmt: skip
    A, B = facs
    n = len(A['gg_y'])
    r = n // 2
    lag = np.arange(-r, r + 1)
    Rx = lambda F: np.outer(F['gg_y'], F['dd_x'])  # noqa: E731  gx = g_y (x) d_x
    Ry = lambda F: np.outer(F['dd_y'], F['gg_x'])  # noqa: E731  gy = d_y (x) g_x
    Rxy = lambda F: np.outer(F['gd_y'], F['dg_x'])  # noqa: E731  E[gx_i gy_j]
    Ryx = lambda F: np.outer(F['dg_y'], F['gd_x'])  # noqa: E731  E[gy_i gx_j]
    cov = Rx(A) * Rx(B) + Ry(A) * Ry(B) + Rxy(A) * Rxy(B) + Ryx(A) * Ryx(B)
    cy = np.maximum(h - np.abs(lag), 0)[:, None]
    cx = np.maximum(w - np.abs(lag), 0)[None, :]
    V = float(np.sum(cov * cy * cx))
    _V_CACHE[key] = V
    return V


# ---------------------------------------------------------------------------------------------------------------------
# tile helpers
# ---------------------------------------------------------------------------------------------------------------------
def tile_grid(shape):
    """(i0, i1, j0, j1) of the TILE x TILE tiles of a plane image, row-major, the rawedge block grid (from 0)"""
    H, W = shape
    return [(i0, min(i0 + TILE, H), j0, min(j0 + TILE, W)) for i0 in range(0, H, TILE) for j0 in range(0, W, TILE)]


def tile_sum(img, grid):
    return np.array([img[i0:i1, j0:j1].sum() for i0, i1, j0, j1 in grid])


def tile_mean(img, grid):
    return np.array([img[i0:i1, j0:j1].mean() for i0, i1, j0, j1 in grid])


def paint(grid, values, shape, dtype=float):
    """a plane image with every tile's px set to its value"""
    out = np.zeros(shape, dtype)
    for (i0, i1, j0, j1), v in zip(grid, values):
        out[i0:i1, j0:j1] = v
    return out


def solve_bound(E, SD):
    """(y, p, y_lo): rawedge.solve of the energies, and y_lo = the solve with E_f + 2 SD_f (the sharpest blur compatible with
    the tile at about 2 SD); None where the energies are out of order"""
    r = rawedge.solve(E)
    up = rawedge.solve((E[0] + 2.0 * SD[0], E[1], E[2]))
    return (r[0] if r else None), (r[1] if r else None), (up[0] if up else None)


def step_bound_mc(E, SD):
    """the sharpest blur (sensor px) a step edge is compatible with from the mid and coarse scales alone (the fine scale is
    too noisy to bound a wide blur at high ISO). For a Gaussian-blurred step E(sigma) = A (s^2 + sigma^2)^(-1/2) (the RAW Edge
    Width model, p = 1/2), so q = (E_m / E_c)^2 = (s^2 + sc^2) / (s^2 + sm^2) and s^2 = (sc^2 - q sm^2) / (q - 1) (half px).
    The bound takes E_m + 2 SD_m and E_c - 2 SD_c (the largest ratio, the sharpest step). A line (p 3/2) or texture (p >= 1)
    has a larger ratio at the same blur, so it reads sharper: the bound never makes such a tile wider than it is. A smooth
    shading ramp (p near 0) reads wide: it has no edge to measure either. -> sensor px (0 when the ratio is that of a sharp
    step, inf when no bound)"""
    sm, sc = rawedge.SCALES[1], rawedge.SCALES[2]
    lo_c = E[2] - 2.0 * SD[2]
    if lo_c <= 0:
        return 0.0
    q = ((E[1] + 2.0 * SD[1]) / lo_c) ** 2
    if q >= (sc / sm) ** 2:
        return 0.0
    if q <= 1.0:
        return math.inf
    return 2.0 * math.sqrt(max((sc**2 - q * sm**2) / (q - 1.0), 0.0))


def pool_neighbours(grid, shape, E, SD, ok, edgy, m):
    """guided neighbourhood pooling of the tile energies: for tile t, the sum of E and of SD^2 over the tiles u within R_POOL
    tiles (Chebyshev) that are detected (ok), of the same kind (edgy or not: an outline pools along the outline, plumage with
    plumage) and of a similar level (|ln m_u - ln m_t| <= M_GUIDE). Independent tiles add their evidence, so a contiguous
    defocused background or plumage area reads its blur at up to (2 R_POOL + 1) = 5 times the tile SNR, without mixing across a
    brightness boundary. A tile that is not ok keeps its own sums. -> (E_pooled, SD_pooled), both (n, 3)"""
    H, W = shape
    ny, nx = (H + TILE - 1) // TILE, (W + TILE - 1) // TILE
    lm = np.log(np.maximum(m, 1.0))
    Ep, V = E.copy(), SD**2
    Vp = V.copy()
    for t in range(len(grid)):
        if not ok[t]:
            continue
        r, c = divmod(t, nx)
        acc, var = np.zeros(3), np.zeros(3)
        for rr in range(max(r - R_POOL, 0), min(r + R_POOL + 1, ny)):
            for cc in range(max(c - R_POOL, 0), min(c + R_POOL + 1, nx)):
                u = rr * nx + cc
                if ok[u] and edgy[u] == edgy[t] and abs(lm[u] - lm[t]) <= M_GUIDE:
                    acc += E[u]
                    var += V[u]
        Ep[t], Vp[t] = acc, var
    return Ep, np.sqrt(Vp)


# ---------------------------------------------------------------------------------------------------------------------
# the class map
# ---------------------------------------------------------------------------------------------------------------------
def class_map(win, ph, origin, black, white, a, obv, roi=None):
    """the tile class map of a mosaic window and everything the family readings need.

    win: uint16 mosaic window (sensor px rows, cols); ph: the 2 x 2 CFA phase (rawcrop.info()['ph']); origin: the window's (x, y)
    on the sensor; black: R, G1, G2, B black levels; white: the white level; a: the frame's shot slope (DN^2 per DN); obv: the
    Dark Strip read variances R, G1, G2, B; roi: optional bool image on the green-plane grid (rows // 2, cols // 2) of a mask ROI.
    -> dict(grid, cls (per tile), z (n, 3), E (n, 3), SD (n, 3), y, y_lo, p, core (per tile), coh, m, s_ref, s_def, planes,
    off, maps (the three cross-energy maps), mk (rawedge.edge_mask of the whole zone), zone, excl, bd, shape)"""
    planes, off = rawedge.planes_of(win, ph, origin, black)
    shape = planes['G1'].shape
    bd = {nm: float(obv[q]) for q, nm in enumerate(rawedge.NAMES)}
    wmb = {nm: float(white) - float(black[q]) for q, nm in enumerate(rawedge.NAMES)}
    excl = rawedge.sat_mask(planes, wmb, a, bd)
    roi_p = None if roi is None else np.asarray(roi, bool)[: shape[0], : shape[1]]
    mk = rawedge.edge_mask(
        planes, a, bd, off, excl, None
    )  # the edge core of the whole zone (the ROI cut comes per tile)
    grads = [rawedge.gradient(planes['G1'], 'G1', sg, off)[:2] + rawedge.gradient(planes['G2'], 'G2', sg, off)[:2]
             for sg in rawedge.SCALES]  # fmt: skip
    maps = [g1y * g2y + g1x * g2x for g1y, g1x, g2y, g2x in grads]  # = rawedge.cross_energy_maps (band None)
    zone = np.zeros(shape, bool)
    zone[rawedge.ZONE_MARGIN : -rawedge.ZONE_MARGIN, rawedge.ZONE_MARGIN : -rawedge.ZONE_MARGIN] = True
    grid = tile_grid(shape)
    n = len(grid)
    in_zone = tile_mean(zone.astype(float), grid) >= 0.5
    in_roi = np.ones(n, bool) if roi_p is None else tile_mean(roi_p.astype(float), grid) >= rawedge.TILE_COVER
    sat_share = tile_mean(excl.astype(float), grid)
    m1 = np.maximum(tile_mean(planes['G1'], grid), 0.0)
    m2 = np.maximum(tile_mean(planes['G2'], grid), 0.0)
    var1, var2 = a * m1 + bd['G1'], a * m2 + bd['G2']
    E = np.stack([tile_sum(mp, grid) for mp in maps], axis=1)
    # ramp-free energies for the class decisions: a smooth brightness ramp (sky gradient, vignetting, shading) has the same
    # gradient at every scale, so it lifts every E_k by N |mean gradient|^2 and carries no blur information. Removing the
    # tile-mean gradient product, E'_k = E_k - N <grad G1> . <grad G2>, leaves a ramp at 0 (noise-unbiased: the means of
    # independent noise are independent). The family readings keep E (the shipped RAW Edge Width energies).
    area = np.array([(i1 - i0) * (j1 - j0) for i0, i1, j0, j1 in grid], float)
    Er = np.zeros_like(E)
    for k, (g1y, g1x, g2y, g2x) in enumerate(grads):
        Er[:, k] = (
            E[:, k] - (tile_sum(g1y, grid) * tile_sum(g2y, grid) + tile_sum(g1x, grid) * tile_sum(g2x, grid)) / area
        )
    SD = np.zeros((n, 3))
    for t, (i0, i1, j0, j1) in enumerate(grid):
        for k, sig in enumerate(rawedge.SCALES):
            SD[t, k] = math.sqrt(var1[t] * var2[t] * null_V(sig, off['G1'], off['G2'], i1 - i0, j1 - j0))
    z = Er / np.maximum(SD, 1e-12)  # detection SNR of the ramp-free shared structure
    # edge core per tile and the orientation coherence of its gradients (doubled angle: a step and its mirror agree)
    core_img = mk['core'] if mk['core'] is not None else np.zeros(shape, bool)
    g1y, g1x, g2y, g2x = mk['grad']
    th2 = 2.0 * np.arctan2(g1y + g2y, g1x + g2x)
    cos2, sin2 = np.where(core_img, np.cos(th2), 0.0), np.where(core_img, np.sin(th2), 0.0)
    core = tile_sum(core_img.astype(float), grid)
    coh = np.hypot(tile_sum(cos2, grid), tile_sum(sin2, grid)) / np.maximum(core, 1.0)
    detected = (z.max(axis=1) >= Z_DET) | (core >= 1)
    usable = in_zone & in_roi & (sat_share <= 0.5)
    edgy = (core >= N_EDGE) & (coh >= R_EDGE)  # one dominant orientation through the tile (an outline or a branch edge)
    # blur evidence of each tile from its guided neighbourhood (pooled energies; see pool_neighbours)
    Ep, SDp = pool_neighbours(grid, shape, E, SD, usable & detected, edgy, 0.5 * (m1 + m2))  # blur: the full energies
    y = np.full(n, np.nan)
    y_lo = np.full(n, np.nan)
    p = np.full(n, np.nan)
    for t in range(n):
        yt, pt, lo = solve_bound(Ep[t], SDp[t])
        y[t] = np.nan if yt is None else yt
        p[t] = np.nan if pt is None else pt
        y_lo[t] = np.nan if lo is None else lo
    zp = Ep / np.maximum(SDp, 1e-12)
    s_lo_step = np.array(
        [step_bound_mc(Ep[t], SDp[t]) for t in range(n)]
    )  # edge tiles: mid / coarse bound, step profile
    ref = usable & detected & (zp[:, 0] >= Z_REF) & np.isfinite(y)
    s_ref = float(2.0 ** np.percentile(y[ref], 25)) if ref.sum() >= 3 else None
    s_def = max(S_ABS, K_REL * s_ref) if s_ref else S_ABS
    cls = np.full(n, FLAT)
    for t in range(n):
        if not (in_zone[t] and in_roi[t]):
            cls[t] = OUTSIDE
        elif sat_share[t] > 0.5:
            cls[t] = SAT
        elif not detected[t]:
            cls[t] = FLAT
        elif z[t, 1] >= Z_DET and (
            (np.isfinite(y_lo[t]) and 2.0 ** y_lo[t] >= s_def) or (edgy[t] and s_lo_step[t] >= s_def)
        ):
            cls[t] = DEFOCUS
        elif edgy[t]:
            cls[t] = EDGE
        elif z[t, 0] >= Z_DET or z[t, 1] >= Z_DET:
            cls[t] = TEXTURE
        else:
            cls[t] = COARSE
    return dict(
        grid=grid, cls=cls, z=z, zp=zp, s_lo_step=s_lo_step, E=E, Er=Er, SD=SD, y=y, y_lo=y_lo, p=p, core=core, coh=coh, m=0.5 * (m1 + m2), s_ref=s_ref,
        s_def=s_def, planes=planes, off=off, maps=maps, mk=mk, zone=zone, excl=excl, bd=bd, shape=shape, roi=roi_p,
    )  # fmt: skip


# ---------------------------------------------------------------------------------------------------------------------
# family readings
# ---------------------------------------------------------------------------------------------------------------------
def class_mask(cm, classes):
    """bool plane image of the tiles whose class is in `classes`"""
    sel = np.isin(cm['cls'], list(classes))
    return paint(cm['grid'], sel, cm['shape'], bool)


def edge_family(cm, a):
    """RAW Edge Width read inside the EDGE tiles: the confirmed core is re-chosen on the masked zone (rawedge.edge_mask with
    the mask), its band summed per 16 px block, solved and jackknifed as the shipped reading. -> dict(y, se, p, x, n_blocks,
    state) or None"""
    msk = class_mask(cm, (EDGE,))
    if msk.sum() < MIN_TILES * TILE * TILE:
        return None
    mk = rawedge.edge_mask(cm['planes'], a, cm['bd'], cm['off'], cm['excl'], msk)
    if mk['state'] == 'none' or mk['band'] is None:
        return None
    B = rawedge.band_sums(cm['maps'], mk['band'])
    if B.shape[0] < rawedge.MIN_BLOCKS:
        return None
    est = rawedge.estimate_from_blocks(B)
    if est is None:
        return dict(y=None, se=None, p=None, x=None, n_blocks=int(B.shape[0]), state='lowsnr')
    y, se, p = est
    return dict(y=y, se=se, p=p, x=-rawedge.shrunk(y, se), n_blocks=int(B.shape[0]), state=mk['state'])


def tile_family(cm, cls):
    """the three-scale solve on the summed energies of the tiles of class cls, tile jackknife -> dict(y, se, p, x, n_tiles) or
    None (fewer than MIN_TILES tiles, or the summed energies out of order)"""
    sel = cm['cls'] == cls
    if sel.sum() < MIN_TILES:
        return None
    est = rawedge.estimate_from_blocks(cm['E'][sel])
    if est is None:
        return None
    y, se, p = est
    return dict(y=y, se=se, p=p, x=-rawedge.shrunk(y, se), n_tiles=int(sel.sum()))


def masked_cutoff(win, ph, origin, black, mask, nb=40, zmin=3.0, k0=2):
    """the Spectral Cutoff cut_i (cycles per sensor px) of the window inside a plane mask: Empty Target's masked window (Tukey
    0.25 times the mask blurred by a 4 x 4 box, weighted plane fit), the phase-corrected G1 x G2 cross spectrum on the half plane
    fx > 0 without the axis lines, 40 radial bins, z = sum Re X / sqrt(sum Im X^2), the z = 3 crossing of the first run from bin 2
    interpolated (as include/sharp/rawcutoff.h). -> (cut_i, z_low) or (nan, nan) when the mask is under 32 x 32 plane px"""
    from field import rawfeat

    offs = rawfeat.plane_offsets(ph, origin)
    H2, W2 = win.shape[0] // 2, win.shape[1] // 2
    (r1, c1), (r2, c2) = offs[1], offs[2]
    G1 = np.asarray(win[r1 : 2 * H2 : 2, c1 : 2 * W2 : 2], float) - float(black[1])
    G2 = np.asarray(win[r2 : 2 * H2 : 2, c2 : 2 * W2 : 2], float) - float(black[2])
    mk = np.zeros((H2, W2), bool)
    mk[: mask.shape[0], : mask.shape[1]] = mask[:H2, :W2]
    if mk.sum() < emptytarget.MIN_PLANE**2:
        return math.nan, math.nan
    w2 = np.outer(emptytarget._tukey(H2, 0.25), emptytarget._tukey(W2, 0.25)) * emptytarget._box_blur(mk, 4)
    d1, _ = emptytarget._detrend_w(G1, w2)
    d2, _ = emptytarget._detrend_w(G2, w2)
    F1, F2 = np.fft.fft2(d1 * w2), np.fft.fft2(d2 * w2)
    fy = np.fft.fftfreq(H2)[:, None] * np.ones((1, W2))
    fx = np.fft.fftfreq(W2)[None, :] * np.ones((H2, 1))
    dy, dx = (r2 - r1) / 2.0, (c2 - c1) / 2.0
    X = F1 * np.conj(F2) * np.exp(-2j * np.pi * (fy * dy + fx * dx))
    keep = (fx > 0) & (fy != 0)
    f = np.hypot(fy[keep], fx[keep]) / 2.0
    Xk = X[keep]
    k = np.floor(f / (0.25 / nb)).astype(int)
    ok = k < nb
    S = np.bincount(k[ok], weights=Xk.real[ok], minlength=nb)
    Vv = np.bincount(k[ok], weights=Xk.imag[ok] ** 2, minlength=nb)
    z = S / np.sqrt(np.maximum(Vv, 1e-30))
    fc = (np.arange(nb) + 0.5) * 0.25 / nb
    z_low = float(np.mean(z[k0 : k0 + 4]))
    j = k0
    while j < nb and z[j] >= zmin:
        j += 1
    if j == k0:
        return fc[k0] / 2, z_low
    if j == nb:
        return 0.25, z_low
    t = (z[j - 1] - zmin) / max(z[j - 1] - z[j], 1e-12)
    return float(fc[j - 1] + t * 0.25 / nb), z_low


def detail_snr_masked(win, ph, origin, black, mask, a, b_g):
    """(tdm, tdf) of the Empty Target reading inside a plane mask (the merged14 Detail SNR terms, emptytarget.detail_snr)"""
    H2, W2 = win.shape[0] // 2, win.shape[1] // 2
    mk = np.zeros((H2, W2), bool)
    mk[: mask.shape[0], : mask.shape[1]] = mask[:H2, :W2]
    td = emptytarget.measure(win, ph, origin, black, mask=mk)
    if td is None:
        return math.nan, math.nan
    return emptytarget.detail_snr(td, a, b_g)


def push_pull(fe, ft, fd, roi=False):
    """the push-pull blur from the family readings (dicts with y, se, or None): inverse-variance weights, so the family with the
    smaller standard error takes over smoothly; the defocus family votes when neither in-focus family is usable. With a mask ROI
    (roi True) the DEFOCUS tiles are part of the target and join when they carry more information than both in-focus families.
    -> dict(y, se, x, alpha_E (edge share of the weight), state)"""
    w = {}
    if fe and fe.get('y') is not None:
        w['E'] = (1.0 / fe['se'] ** 2, fe['y'])
    if ft and ft.get('y') is not None:
        w['T'] = (1.0 / ft['se'] ** 2, ft['y'] - DELTA_T)
    wd = (1.0 / fd['se'] ** 2, fd['y']) if fd and fd.get('y') is not None else None
    W = sum(v[0] for v in w.values())
    state = 'focus'
    if roi and wd and wd[0] > W:
        w['D'] = wd
        W += wd[0]
        state = 'roi-defocus'
    if W > 0 and (1.0 / math.sqrt(W) <= SE_MAX or wd is None):
        y = sum(v[0] * v[1] for v in w.values()) / W
        se = 1.0 / math.sqrt(W)
    elif wd is not None:
        y, se, state = wd[1], 1.0 / math.sqrt(wd[0]), 'defocus'
    else:
        return dict(y=None, se=None, x=None, alpha_E=None, state='none')
    aE = (w['E'][0] / W) if ('E' in w and W > 0 and state != 'defocus') else 0.0
    return dict(y=y, se=se, x=-rawedge.shrunk(y, se), alpha_E=aE, state=state)


def readings(win, ph, origin, black, white, a, obv, b_g, roi=None):
    """the class map and every class-masked reading of one window -> dict (see the module docstring)"""
    cm = class_map(win, ph, origin, black, white, a, obv, roi)
    fe = edge_family(cm, a)
    ft = tile_family(cm, TEXTURE)
    fd = tile_family(cm, DEFOCUS)
    pp = push_pull(fe, ft, fd, roi is not None)
    tex = class_mask(cm, (TEXTURE,))
    foc = class_mask(cm, (EDGE, TEXTURE))
    tdmT, tdfT = detail_snr_masked(win, ph, origin, black, tex, a, b_g)
    tdmF, tdfF = detail_snr_masked(win, ph, origin, black, foc, a, b_g)
    cutT, _ = masked_cutoff(win, ph, origin, black, tex)
    cutF, _ = masked_cutoff(win, ph, origin, black, foc)
    cutW, _ = masked_cutoff(win, ph, origin, black, np.ones(cm['shape'], bool))  # the whole window (reference)
    counts = {c: int(np.sum(cm['cls'] == i)) for i, c in enumerate(CLASSES)}
    return dict(cm=cm, edge=fe, tex=ft, dfc=fd, pp=pp, tdmT=tdmT, tdfT=tdfT, tdmF=tdmF, tdfF=tdfF, cutT=cutT, cutF=cutF, cutW=cutW,
                counts=counts, s_ref=cm['s_ref'], s_def=cm['s_def'])  # fmt: skip


def summary(r):
    """the scalar readings of readings() as a flat dict of floats (NaN when missing), for caches"""

    def g(d, k):
        v = (d or {}).get(k)
        return float(v) if v is not None and math.isfinite(float(v)) else math.nan

    out = dict(
        yE=g(r['edge'], 'y'), seE=g(r['edge'], 'se'), xEe=g(r['edge'], 'x'),
        yT=g(r['tex'], 'y'), seT=g(r['tex'], 'se'), xT=g(r['tex'], 'x'),
        yD=g(r['dfc'], 'y'), seD=g(r['dfc'], 'se'),
        yPP=g(r['pp'], 'y'), sePP=g(r['pp'], 'se'), xPP=g(r['pp'], 'x'), aE=g(r['pp'], 'alpha_E'),
        tdmT=r['tdmT'], tdfT=r['tdfT'], tdmF=r['tdmF'], tdfF=r['tdfF'], cutT=r['cutT'], cutF=r['cutF'], cutW=r['cutW'],
        s_ref=r['s_ref'] if r['s_ref'] else math.nan, s_def=r['s_def'],
    )  # fmt: skip
    out['pp_state'] = r['pp']['state']
    out.update({'n_' + k: v for k, v in r['counts'].items()})
    return out


# ---------------------------------------------------------------------------------------------------------------------
# synthetic self-test
# ---------------------------------------------------------------------------------------------------------------------
RGGB = np.array([[0, 1], [1, 2]])


def gauss_blur(img, s):
    """Gaussian blur of sigma s sensor px (FFT, periodic: the test scene keeps its content away from the border)"""
    if s <= 0:
        return img
    fy = np.fft.fftfreq(img.shape[0])[:, None]
    fx = np.fft.fftfreq(img.shape[1])[None, :]
    return np.real(np.fft.ifft2(np.fft.fft2(img) * np.exp(-2 * (np.pi * s) ** 2 * (fy**2 + fx**2))))


def power_texture(shape, beta, rng):
    """zero-mean isotropic random texture with power spectrum ~ f^-beta, unit sd"""
    fy = np.fft.fftfreq(shape[0])[:, None]
    fx = np.fft.fftfreq(shape[1])[None, :]
    f = np.hypot(fy, fx)
    f[0, 0] = 1.0
    amp = f ** (-beta / 2.0)
    amp[0, 0] = 0.0
    t = np.real(np.fft.ifft2(amp * np.exp(2j * np.pi * rng.random(shape))))
    return t / t.std()


def synth_frame(n=640, s_focus=1.0, s_bg=7.0, sky=3000.0, bird=500.0, seed=0):
    """a test target (sensor px, DN above black): bright smooth sky on the right, a dark textured bird disc with a sharp outline
    (blur s_focus), a defocused textured background on the left (blur s_bg) and a defocused branch (bar, blur s_bg) across the
    sky. Returns (scene, truth) with truth an image of the true classes per sensor px (FLAT, EDGE, TEXTURE, DEFOCUS)."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:n, 0:n].astype(float)
    bg_mask = xx < 0.28 * n
    branch = (np.abs((yy - 0.18 * n) - 0.25 * (xx - 0.5 * n)) < 10) & ~bg_mask  # a 20 px bar across the sky
    leaves = sky * (0.55 + 0.12 * power_texture((n, n), 2.0, rng))  # leafy background, then defocused
    behind = np.where(bg_mask, leaves, sky) + np.where(branch, -0.55 * sky, 0.0)
    behind = gauss_blur(behind, s_bg)  # everything behind the bird is out of focus by s_bg
    disc = (yy - 0.62 * n) ** 2 + (xx - 0.55 * n) ** 2 < (0.24 * n) ** 2
    plumage = bird * (1.0 + 0.25 * power_texture((n, n), 2.0, rng))
    # occlusion: the in-focus bird over the defocused layer, both through the focus blur s_focus
    scene = gauss_blur(np.where(disc, plumage, 0.0), s_focus) + gauss_blur(np.where(disc, 0.0, 1.0) * behind, s_focus)
    # truth per sensor px; the defocused layers reach 2 s_bg into the sky (their blurred tails are defocused content too)
    truth = np.full((n, n), FLAT)
    truth[xx < 0.28 * n + 2 * s_bg] = DEFOCUS
    truth[np.abs((yy - 0.18 * n) - 0.25 * (xx - 0.5 * n)) < 10 + 2 * s_bg] = DEFOCUS
    truth[disc] = TEXTURE
    ring = np.abs(np.hypot(yy - 0.62 * n, xx - 0.55 * n) - 0.24 * n) < 4
    truth[ring] = EDGE
    return np.maximum(scene, 1.0), truth


def mosaic(scene, a, b, black=2048.0, seed=1):
    """an RGGB mosaic (uint16) of a grey scene with Poisson-Gaussian noise var = a m + b per photosite"""
    rng = np.random.default_rng(seed)
    v = scene + rng.standard_normal(scene.shape) * np.sqrt(a * np.maximum(scene, 0) + b)
    return np.clip(np.round(v + black), 0, 65535).astype(np.uint16)


def selftest_null():
    """pure noise: z per scale should have mean 0, sd 1 (checks null_V), and every tile is FLAT"""
    print('null check (white noise mosaic, 512 px, ISO 100 / 6400 / 25600 lines):')
    for iso, (a, b) in ((100, (0.26, 19.0)), (6400, (16.8, 1970.0)), (25600, (67.3, 31000.0))):
        win = mosaic(np.full((512, 512), 1500.0), a, b, seed=iso)
        cm = class_map(win, RGGB, (0, 0), [2048.0] * 4, 16383.0 + 2048, a, [b] * 4)
        use = cm['cls'] != OUTSIDE
        z = cm['z'][use]
        print(
            f'  ISO {iso:5d}: z mean {np.round(z.mean(0), 3)}  sd {np.round(z.std(0), 3)}  tiles {use.sum()}  '
            + 'classes '
            + ', '.join(
                f'{c} {int(np.sum(cm["cls"][use] == i))}' for i, c in enumerate(CLASSES) if np.any(cm['cls'][use] == i)
            )
        )


def selftest_scene():
    """the bird-on-sky scene: class agreement with the truth and the family readings against the whole-window RAW Edge Width"""
    print('synthetic bird on sky with a defocused branch and background (sensor px; truth s_focus, s_bg):')
    print(
        '  ISO   s_true  whole x_E s   edge s [se]     texture s [se]   push-pull s [se] aE   defocus s   cls agree (E/T/F/D)'
    )
    for iso, (a, b) in ((100, (0.26, 19.0)), (1600, (4.2, 153.0)), (6400, (16.8, 1970.0)), (12800, (33.7, 7807.0))):
        for s_true in (1.0, 2.0):
            scene, truth = synth_frame(s_focus=s_true, seed=3)
            win = mosaic(scene, a, b, seed=11)
            blk, wht = [2048.0] * 4, 16383.0 + 2048
            whole = rawedge.read_numpy(win, RGGB, (0, 0), a, [b] * 4, blk, wht)
            r = readings(win, RGGB, (0, 0), blk, wht, a, [b] * 4, b)
            cm = r['cm']
            # truth per tile: EDGE if the outline crosses it, else the majority class of its px (plane tile = 2x sensor px)
            agree = {}
            hits = {c: [] for c in (EDGE, TEXTURE, FLAT, DEFOCUS)}
            for (i0, i1, j0, j1), k in zip(cm['grid'], cm['cls']):
                if k == OUTSIDE:
                    continue
                tv = truth[2 * i0 : 2 * i1, 2 * j0 : 2 * j1]
                vals, cnt = np.unique(tv, return_counts=True)
                maj = EDGE if np.mean(tv == EDGE) > 0.05 else vals[np.argmax(cnt)]
                hits[maj].append(k == maj)
            for c in hits:
                agree[c] = f'{np.mean(hits[c]):.2f}' if hits[c] else '-'

            def fs(d):
                return f'{2 ** d["y"]:5.2f} [{d["se"]:.2f}]' if d and d.get('y') is not None else '   -        '

            ws = f'{whole["s_hat"]:5.2f}' if whole['s_hat'] else '  -  '
            print(
                f'  {iso:5d} {s_true:5.1f}   {ws}        {fs(r["edge"])}    {fs(r["tex"])}     {fs(r["pp"])} '
                f'{(r["pp"]["alpha_E"] or 0):.2f}  {fs(r["dfc"])}  {agree[EDGE]}/{agree[TEXTURE]}/{agree[FLAT]}/{agree[DEFOCUS]}'
            )


if __name__ == '__main__':
    selftest_null()
    selftest_scene()
