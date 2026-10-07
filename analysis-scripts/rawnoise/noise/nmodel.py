# THROWAWAY spike code (per-frame noise model validation, 2026-10-07). Not runtime. numpy only.
"""The estimator of notes/eagle/noise_model_proto.py (design 2.2), copied unchanged except for the marked lines:
`estimate` gains `axial` (skip the R / B / G1 axial passes) and `one_dir` (only the G1 - G2 quincunx direction, the
runtime form of design 2.5) and returns the tile and bin statistics it used. The numbers are those of the prototype."""

import math
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, REPO)

TILE = 32  # tile side in plane px (64 sensor px), as the v2 spike
N_BINS = 16  # log-spaced mean bins
MIN_PER_BIN = 8  # tiles a bin needs
Q = 0.25  # lower quantile of the tile variances per bin
M_MIN = 20.0  # DN: tiles darker than this carry almost no information on a
CLIP_FRAC = 0.6  # tiles with a mean above this share of (white - black) are dropped (nonlinearity near the top)
QUINC = 1.25  # var(D) / s^2 for white noise (1 + 4 x 1/16)
BAND_ROWS = 1024  # sensor rows read for the estimate (the runtime reads up to 1024 rows above the AF window)


# ---------------------------------------------------------------------------------------------------------------------
# Bayer planes
# ---------------------------------------------------------------------------------------------------------------------
def plane_offsets(ph, x0=0, y0=0):
    """(row, col) offsets inside the 2 x 2 cell of the R, G1, G2, B planes of a mosaic whose first pixel is sensor
    (x0, y0). ph[y % 2][x % 2]: 0 R, 1 G, 2 B (field/rawcrop convention). G1 = the green on the red row."""
    ph = np.asarray(ph).reshape(2, 2)
    cells = {(r, c): int(ph[(y0 + r) % 2, (x0 + c) % 2]) for r in range(2) for c in range(2)}
    red = [k for k, v in cells.items() if v == 0][0]
    blue = [k for k, v in cells.items() if v == 2][0]
    greens = [k for k, v in cells.items() if v in (1, 3)]
    g1 = [g for g in greens if g[0] == red[0]][0]
    g2 = [g for g in greens if g != g1][0]
    return [red, g1, g2, blue]


def split_planes(mosaic, offs, black):
    """four float64 planes (R, G1, G2, B), black subtracted, all cut to the same shape"""
    h, w = mosaic.shape[0] // 2, mosaic.shape[1] // 2
    out = []
    for (r, c), bk in zip(offs, black):
        out.append(mosaic[r::2, c::2][:h, :w].astype(np.float64) - float(bk))
    return out


# ---------------------------------------------------------------------------------------------------------------------
# read noise b from the Dark Strip
# ---------------------------------------------------------------------------------------------------------------------
def dark_strip_noise(strip, offs):
    """per plane (R, G1, G2, B): b = variance with the column means removed (as rawfeat.ob_variances), and b_row = the
    variance of the row means that pixel noise does not explain (row banding), both in DN^2 per pixel."""
    b, b_row = [], []
    for r, c in offs:
        p = strip[r::2, c::2].astype(np.float64)
        p = p - p.mean(0, keepdims=True)  # column offsets (fixed column pattern) are not temporal noise here
        b.append(float(p.var()))
        ncol = p.shape[1]
        row_means = p.mean(1)
        # a row mean of ncol independent pixels has variance b / ncol; anything above that is common to the row
        b_row.append(max(float(row_means.var()) - b[-1] / ncol, 0.0))
    return b, b_row


# ---------------------------------------------------------------------------------------------------------------------
# residuals
# ---------------------------------------------------------------------------------------------------------------------
def quincunx_residual(ga, gb, off_a, off_b):
    """D = ga - mean of the 4 gb samples at +-1 sensor px diagonally, on the interior of the plane grid.

    ga, gb: green planes; off_a, off_b: their (row, col) offsets in the 2 x 2 cell. A ga sample at plane (i, j) sits
    at sensor (2i + ra, 2j + ca); its diagonal neighbours at sensor rows 2i + ra +- 1 belong to gb plane rows
    (ra +- 1 - rb) / 2 + i, and likewise for columns. Returns (D, ga interior), both (h - 2) x (w - 2)."""
    (ra, ca), (rb, cb) = off_a, off_b
    di = [(ra - 1 - rb) // 2, (ra + 1 - rb) // 2]  # integer plane-row shifts of the two neighbour rows
    dj = [(ca - 1 - cb) // 2, (ca + 1 - cb) // 2]
    h, w = ga.shape
    acc = np.zeros((h - 2, w - 2))
    for a in di:
        for b in dj:
            acc += gb[1 + a : h - 1 + a, 1 + b : w - 1 + b]
    return ga[1:-1, 1:-1] - acc / 4.0, ga[1:-1, 1:-1]


def axial_residual(p):
    """D = p - mean of its 4 axial neighbours in the same plane (2 sensor px away). var(D) = 1.25 s^2 for white noise."""
    h, w = p.shape
    nb = p[0 : h - 2, 1 : w - 1] + p[2:h, 1 : w - 1] + p[1 : h - 1, 0 : w - 2] + p[1 : h - 1, 2:w]
    return p[1:-1, 1:-1] - nb / 4.0, p[1:-1, 1:-1]


def tiles(a, t=TILE):
    """non-overlapping t x t blocks as (n, t, t)"""
    h, w = a.shape
    a = a[: h - h % t, : w - w % t]
    return a.reshape(a.shape[0] // t, t, a.shape[1] // t, t).swapaxes(1, 2).reshape(-1, t, t)


def tile_stats(d, ref, ok_mask=None, t=TILE):
    """per tile: mean of ref (signal, DN), var(d) / QUINC (noise variance, DN^2), and whether the tile is usable"""
    D, R = tiles(d, t), tiles(ref, t)
    m = R.mean((1, 2))
    v = D.var((1, 2)) / QUINC
    ok = np.ones(len(m), bool) if ok_mask is None else tiles(ok_mask.astype(np.float64), t).min((1, 2)) > 0.5
    return m, v, ok


# ---------------------------------------------------------------------------------------------------------------------
# quantile correction, by simulation of pure white noise through the same residual and tile size
# ---------------------------------------------------------------------------------------------------------------------
_QCACHE = {}


def noise_quantiles(q, kind='quinc', n_tiles=4000, seed=1):
    """quantile q of var(D)/1.25 over tiles of unit-variance white noise, for the quincunx or the axial residual"""
    key = (q, kind)
    if key in _QCACHE:
        return _QCACHE[key]
    rng = np.random.default_rng(seed)
    side = TILE * 20 + 2
    vals = []
    while len(vals) < n_tiles:
        if kind == 'quinc':
            ga, gb = rng.standard_normal((side, side)), rng.standard_normal((side, side))
            d, _ = quincunx_residual(ga, gb, (0, 1), (1, 0))
        else:
            d, _ = axial_residual(rng.standard_normal((side, side)))
        vals.extend(tiles(d).var((1, 2)) / QUINC)
    v = float(np.quantile(np.asarray(vals[:n_tiles]), q))
    _QCACHE[key] = v
    return v


# ---------------------------------------------------------------------------------------------------------------------
# the fit
# ---------------------------------------------------------------------------------------------------------------------
def binned_quantiles(m, v, kind='quinc', m_hi=None):
    """per log-spaced mean bin with >= MIN_PER_BIN tiles: (median m, corrected q25 of v, n tiles, q10/q25 ratio over
    the pure-noise ratio). Returns arrays."""
    sel = m > M_MIN
    if m_hi is not None:
        sel &= m < m_hi
    m, v = m[sel], v[sel]
    if len(m) < MIN_PER_BIN:
        return (np.zeros(0),) * 4
    edges = np.geomspace(m.min(), m.max() * 1.0001, N_BINS + 1)
    k = np.clip(np.searchsorted(edges, m, side='right') - 1, 0, N_BINS - 1)
    qc = noise_quantiles(Q, kind)
    r_noise = noise_quantiles(0.10, kind) / qc
    out = []
    for j in range(N_BINS):
        s = k == j
        if s.sum() < MIN_PER_BIN:
            continue
        q25 = float(np.quantile(v[s], Q))
        q10 = float(np.quantile(v[s], 0.10))
        out.append((float(np.median(m[s])), q25 / qc, int(s.sum()), (q10 / max(q25, 1e-12)) / r_noise))
    if not out:
        return (np.zeros(0),) * 4
    return tuple(np.array(c) for c in zip(*out))


def fit_slope(mb, qb, nb, b, quadratic=False):
    """weighted least squares of (qb - b) = a mb (+ c mb^2). Weight per bin n / q^2 (the variance of a quantile of a
    variance scales as q^2 / n). Returns (a, se_a, c or nan)."""
    if len(mb) < 2:
        return float('nan'), float('nan'), float('nan')
    w = nb / np.maximum(qb, 1e-9) ** 2
    y = qb - b
    X = np.stack([mb, mb**2], 1) if quadratic and len(mb) >= 4 else mb[:, None]
    XtW = X.T * w
    A = XtW @ X
    coef = np.linalg.solve(A, XtW @ y)
    resid = y - X @ coef
    dof = max(len(mb) - X.shape[1], 1)
    s2 = float((w * resid**2).sum() / dof)
    se = float(np.sqrt(s2 * np.linalg.inv(A)[0, 0]))
    return float(coef[0]), se, float(coef[1]) if X.shape[1] == 2 else float('nan')


def clip_mask(raw_plane_dn, white):
    """True where a pixel is not clipped. A pixel at the band's maximum code is clipped when that code holds a pile-up
    (> 0.05 % of the samples) and lies above half the white level; plus anything at or above white."""
    mx = int(raw_plane_dn.max())
    ok = raw_plane_dn < white
    if mx >= 0.5 * white and (raw_plane_dn == mx).mean() > 5e-4:
        ok &= raw_plane_dn < mx - 1
    return ok


def estimate(
    mosaic, ph, x0, y0, black, white, strip, strip_x0, exclude=None, axial=True, one_dir=False, b_override=None
):
    """noise model of one frame from a band of its mosaic.

    mosaic: uint16 sensor rows (all lit columns or a part), first pixel at sensor (x0, y0); strip: the Dark Strip
    columns of the same rows, first pixel at sensor (strip_x0, y0); black: (R, G1, G2, B) DN; white: DN.
    exclude: (x0, y0, x1, y1) plane-px rectangle left out (the AF window +- 64 sensor px in the runtime)."""
    t0 = time.perf_counter()
    offs = plane_offsets(ph, x0, y0)
    b, b_row = dark_strip_noise(strip, plane_offsets(ph, strip_x0, y0))
    if b_override is not None:  # SPIKE: the runtime's own Dark Strip variances (rawfeat.ob_variances)
        b = list(b_override)
    raw_planes = split_planes(mosaic, offs, (0, 0, 0, 0))
    planes = [p - bk for p, bk in zip(raw_planes, black)]
    oks = [clip_mask(p, white) for p in raw_planes]
    R, G1, G2, B = planes
    m_hi = CLIP_FRAC * (white - black[1])

    # greens: both directions of the quincunx residual
    ms, vs = [], []
    dirs = ((G1, G2, offs[1], offs[2], 1, 2), (G2, G1, offs[2], offs[1], 2, 1))
    for ga, gb, oa, ob_, ka, kb in dirs[:1] if one_dir else dirs:
        d, ref = quincunx_residual(ga, gb, oa, ob_)
        ok = oks[ka][1:-1, 1:-1] & oks[kb][1:-1, 1:-1]
        m, v, okt = tile_stats(d, ref, ok)
        if exclude is not None:
            n_j = d.shape[1] // TILE
            ti, tj = np.divmod(np.arange(len(m)), n_j)
            ex0, ey0, ex1, ey1 = exclude
            hit = (
                ((tj + 1) * TILE + 1 > ex0)
                & (tj * TILE + 1 < ex1)
                & ((ti + 1) * TILE + 1 > ey0)
                & (ti * TILE + 1 < ey1)
            )
            okt &= ~hit
        ms.append(m[okt])
        vs.append(v[okt])
    m, v = np.concatenate(ms), np.concatenate(vs)
    bG = 0.5 * (b[1] + b[2])
    mb, qb, nb, contam = binned_quantiles(m, v, 'quinc', m_hi)
    a, se, _ = fit_slope(mb, qb, nb, bG)
    a2, se2, c2 = fit_slope(mb, qb, nb, bG, quadratic=True)

    # red and blue: same-plane axial residual, as a check of "one a for all planes"
    a_rb = []  # R, B and (as the reference of the same residual) G1: a per plane from the axial residual
    for k, P in ((0, R), (3, B), (1, G1)) if axial else ():  # SPIKE: skipped when axial is False
        d, ref = axial_residual(P)
        mm, vv, okt = tile_stats(d, ref, oks[k][1:-1, 1:-1])
        mbk, qbk, nbk, _ = binned_quantiles(mm[okt], vv[okt], 'axial', m_hi)
        a_rb.append(fit_slope(mbk, qbk, nbk, b[k])[0])

    if not axial:
        a_rb = [float('nan')] * 3
    return dict(
        a=a,
        a_se=se,
        a_quad=a2,
        c_quad=c2,
        a_R=a_rb[0],
        a_B=a_rb[1],
        a_G1ax=a_rb[2],
        # per-plane gain relative to green, from the same residual on both (texture leakage of the axial residual
        # largely cancels in the ratio): a_k = a * g_k
        g_R=a_rb[0] / a_rb[2],
        g_B=a_rb[1] / a_rb[2],
        b=b,
        b_row=b_row,
        n_tiles=int(len(m)),
        n_bins=int(len(mb)),
        m_range=(float(mb.min()), float(mb.max())) if len(mb) else (float('nan'),) * 2,
        contam=float(np.median(contam)) if len(contam) else float('nan'),
        ms=1e3 * (time.perf_counter() - t0),
        m_med_tiles=float(np.median(m)) if len(m) else float('nan'),
    )
