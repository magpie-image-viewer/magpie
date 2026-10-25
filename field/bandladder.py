# SPDX-License-Identifier: GPL-3.0-or-later
"""Burst Octaves (formerly Band Ladder; ids, columns and names in the code keep the old name) (`band_ladder`, columns `bl_*`), Region-Balanced since BL_V rb1 (RB: the octave-log sum of each of 2 x 2 tiles of
TILE_PL plane px that exactly tile the zone, averaged; notes/eagle/2026-10-17-bl-rb-port-spec.md, docs/viewer/ALGORITHMS.md). The
text below describes the zone reading it is built from; tile_features and rb_x are the RB version. A burst-relative blur reading from the five spatial-frequency octaves of the
two green planes, for the extreme-noise regime where the single in-band Green Detail loses the signal. Design: notes/eagle/
2026-10-14-extreme-noise-readings.md (4.3, 4.5); spike and results: analysis-scripts/bandladder/, notes/2026-10-14-extreme-
iso-dpraw-bandladder.md. Since merged11v its bl_term enters the Fusion logit of registered bursts (W_TERM, ramped in above GATE_LN0), so it moves the burst-centred advisory there; neither mg_p nor mg_rank reads it since merged30.

Zone features (zone_features, one frame): S = G1 + G2s (G2 moved onto the G1 positions by a half plane-px Fourier shift),
the row and column means of S removed (pattern noise), six Gaussian levels of S (sigma 0.5, 1, 2, 4, 8, 16 plane px, by
FFT), five difference-of-Gaussian octaves band_k = level_k - level_k+1. E_k = mean(band_k^2) over the zone (DN^2); mloc =
zone mean of max(5 x 5 box mean of S / 2, 0) and m = zone mean of S / 2 (the signal above black, DN). The zone is the middle
ZONE_PL x ZONE_PL plane px of a window with MARGIN_PL plane px around it (4 x the coarsest sigma, so the filter reach lies
outside the zone). In the runtime the window is the Green Detail crop with its margin (CROP + 2 MARGIN of field/regdetail.py =
272 plane px), so the zone is the middle 288 sensor px of the registered crop and costs no extra decode.

Reading (octave_x, burst_scores): per octave P_k = (E_k - g_k v) / m^2 with v = 2 (a mloc + b) the noise variance of S (the
frame's, or the burst's pooled noise line) and g_k the white-noise gain of band k; x_k = ln(max(P_k, 2 sd_k)), sd_k = relsd_k
g_k v / m^2 the noise-only sd of P_k. bl_x = sum of the five x_k (relative-contrast log units; the unweighted sum of the five
burst-relative octaves of the spike differs from it by a constant per burst), bl_rel = bl_x minus its median over the burst.
The noise line (a, b) is pooled per burst: the median of the frames' a and of their b.

G_CAL and RELSD_CAL below were made once offline (not at startup) with analysis-scripts/bandladder/bl_lib.calibrate(
draws=300, seed=1) for the 288 px zone: white noise of unit variance on every green sample through zone_features; G_CAL =
mean(E_k) / 2, RELSD_CAL = sd(E_k) / mean(E_k). A change of the filter, the zone or the margin needs a new calibration and a
BL_V bump. Since rb1 the runtime uses the numpy tile_features / window_tile_features only: sharplib's sharp_raw_mosaic_band_ladder (field/rgdlib.py
band_ladder) returns zone means, not per-tile values, so it is not called (follow-up: a per-tile export). zone_features and octave_x stay as the bl1
reference. The tiles: ZONE_PL / TILE_PL per side, TILE_PL = 72 gives 2 x 2; the noise floor of a tile uses RELSD_CAL x (ZONE_PL / TILE_PL).
"""

import math
import os

import numpy as np

BL_V = 'rb1'  # version of the Burst Octaves reading (per-tile E_jk, mloc_j, m_j, the calibration and the formulas); bumps with RGD_V in the cache (bl1: one zone mean per frame)
SIGMAS = (0.5, 1.0, 2.0, 4.0, 8.0, 16.0)  # plane px; octave k = G(SIGMAS[k]) - G(SIGMAS[k + 1]), k = 0..4
NOCT = 5  # octaves
MARGIN_PL = 64  # plane px of window margin around the zone (4 x the coarsest sigma)
ZONE_PL = 144  # plane px of the zone side (288 sensor px)
WIN_PL = ZONE_PL + 2 * MARGIN_PL  # plane px of the window side (272)
MLOC = 5  # side of the local-mean box for the signal level, plane px
TILE_PL = 72  # side of one RB tile, plane px; the NT x NT tiles cover the zone exactly (no offset, gap, overlap or leftover strip)
assert ZONE_PL % TILE_PL == 0, 'TILE_PL must divide ZONE_PL exactly'
NT = ZONE_PL // TILE_PL  # tiles per zone side (2)
M_MIN = 1.0  # DN: a tile whose mean level m_j is not above this is left out of the RB mean (a black tile)
MIN_BURST = 2  # frames with a reading a burst needs for a burst-relative value (as regdetail.MIN_REG)
W_TERM = 5.27  # logit per unit of bl_term at full gate. Offset-logistic pair fit on the user's Pair Rating picks (the pair set of 2026-10-15, not the handoff set P: 1219 pairs, 39 bursts, ISO 400..12800; high-ISO series S00-S06: 340 picks, 7 series, ISO 6400..51200; S07's picks left out, they were made on another part), Green Detail kept at 2.19, ramp gate fitted by log likelihood on the same rows: W 5.27, ramp 0.60 .. 0.85 (notes/2026-10-15-bl-weight-fit.md; analysis-scripts/hiiso_rank/04_fit_bl_weight.py)
GATE_LN0 = 0.60  # Ln at which the weight starts: Ln = log2(sn_ref / s0), the Fusion Score's noise level (merged.noise_term, without its clip; fitted on rb_sn, read on sn_ref since merged12n, where it only labels the gate: the merged12 score uses bl ungated); sn_ref 3.18
GATE_LNW = 0.25  # Ln width of the ramp: the weight is W_TERM from Ln 0.85 (sn_ref 3.78) up; below Ln 0.60 it is exactly 0.0, so the score is the one without the term
TERM_SCALE = 5.0  # bl_term = clip(bl_rel / TERM_SCALE, TERM_MIN, TERM_MAX): bl_rel sums five octave logs, so / 5 is the mean octave log
TERM_MIN, TERM_MAX = (
    -0.6,
    0.5,
)  # clip of bl_term; on set P its 1st-99th percentile is -0.51..+0.40 and the extremes -0.86 / +0.63
G_CAL = (
    0.22213424138402393,
    0.03533192068174547,
    0.008727782280341729,
    0.0021170770514368736,
    0.0004933327275076476,
)  # white-noise gain of the octaves, calibrated on the 288 px zone (see the module docstring)
RELSD_CAL = (
    0.010341537025343206,
    0.01952055235243108,
    0.03885451215524642,
    0.07707653035132517,
    0.15688028255195618,
)  # noise-only relative sd of E_k on the 288 px zone


def enabled():
    """True unless MAGPIE_BL is 0: the reading and its columns are off (the pass stores no features)"""
    return os.environ.get('MAGPIE_BL', '1') != '0'


def _kernel(sigma):
    """1D Gaussian taps, radius ceil(4 sigma), normalised"""
    r = int(math.ceil(4 * sigma))
    x = np.arange(-r, r + 1)
    k = np.exp(-(x**2) / (2.0 * sigma**2))
    return k / k.sum()


_RESP = {}


def _resp(n):
    """the six real 1D frequency responses (fft length n) of the kernels: the kernel sits with its centre at index 0, so the
    filtering has no shift (circular convolution, exact in the zone because the margin exceeds every kernel radius)"""
    if n not in _RESP:
        out = []
        for s in SIGMAS:
            k = _kernel(s)
            r = len(k) // 2
            pad = np.zeros(n)
            pad[: r + 1] = k[r:]
            pad[n - r :] = k[:r]
            out.append(np.fft.fft(pad).real)
        _RESP[n] = out
    return _RESP[n]


def _s_plane(g1, g2, delta):
    """S = G1 + G2s (float64, shape of g1): G2 moved onto the G1 positions by the Fourier shift exp(-2 pi i u . delta), delta =
    (rows, cols) offset of a G2 sample from the G1 sample of the same index, in plane px; the row and column means of S are
    removed, the overall mean is kept"""
    n0, n1 = g1.shape
    u0 = np.fft.fftfreq(n0)[:, None]
    u1 = np.fft.rfftfreq(n1)[None, :]
    ph = np.exp(-2j * math.pi * (u0 * delta[0] + u1 * delta[1]))
    s = np.fft.irfft2(np.fft.rfft2(g1) + np.fft.rfft2(g2) * ph, s=g1.shape)
    mu = s.mean()
    return s - s.mean(axis=1, keepdims=True) - s.mean(axis=0, keepdims=True) + 2.0 * mu


def _box_mean(a, w):
    """w x w box mean of a (valid part), by cumulative sums"""
    c = np.cumsum(np.cumsum(np.pad(a, ((1, 0), (1, 0))), 0), 1)
    return (c[w:, w:] - c[:-w, w:] - c[w:, :-w] + c[:-w, :-w]) / (w * w)


def zone_features(g1, g2, delta, zone_pl=ZONE_PL):
    """band features of the zone of zone_pl x zone_pl plane px in the middle of the windows g1, g2 (black-subtracted float64
    green planes, side zone_pl + 2 MARGIN_PL); delta as _s_plane. Returns dict(E (5 octave mean squares, DN^2), mloc, m (DN))"""
    s = _s_plane(g1, g2, delta)
    n0, n1 = s.shape
    r0, r1 = _resp(n0), _resp(n1)
    sh = np.fft.rfft2(s)
    cut = slice(MARGIN_PL, MARGIN_PL + zone_pl)
    lv = [
        np.fft.irfft2(sh * (r0[i][:, None] * r1[i][None, : n1 // 2 + 1]), s=s.shape)[cut, cut]
        for i in range(len(SIGMAS))
    ]
    E = np.array([np.mean((lv[k] - lv[k + 1]) ** 2) for k in range(NOCT)])
    sz = s[cut, cut]
    ml = _box_mean(sz / 2.0, MLOC)
    return dict(E=E, mloc=float(np.mean(np.maximum(ml, 0.0))), m=float(sz.mean() / 2.0))


def window_features(sub, offs, black):
    """band features of a decoded mosaic window. sub: the uint16 Bayer mosaic (2 WIN_PL sensor px square, the Green Detail crop
    with its margin); offs: rawfeat_cpp.plane_offsets(ph, origin of sub), the (row, col) sensor offsets of R, G1, G2, B; black:
    the black levels in plane order R, G1, G2, B (DN). Returns zone_features' dict, or None when the window is too small"""
    n = WIN_PL
    if sub.shape[0] < 2 * n or sub.shape[1] < 2 * n:
        return None
    (r1, c1), (r2, c2) = offs[1], offs[2]
    g1 = sub[r1 : r1 + 2 * n : 2, c1 : c1 + 2 * n : 2].astype(np.float64) - float(black[1])
    g2 = sub[r2 : r2 + 2 * n : 2, c2 : c2 + 2 * n : 2].astype(np.float64) - float(black[2])
    if g1.shape != (n, n) or g2.shape != (n, n):
        return None
    return zone_features(g1, g2, ((r2 - r1) / 2.0, (c2 - c1) / 2.0))


def tile_features(g1, g2, delta, tile_pl=TILE_PL):
    """RB tile features of the zone in the middle of the windows g1, g2 (black-subtracted float64 green planes, WIN_PL x WIN_PL;
    delta as _s_plane): the zone is cut into (ZONE_PL / tile_pl)^2 tiles of tile_pl x tile_pl plane px, row-major. Per tile the
    octave mean squares E_jk, mloc_j (mean of max(5 x 5 box mean of S / 2, 0), the box centred on each pixel and reaching into the
    window pixels outside the tile) and m_j (mean of S / 2). Returns dict(E (nt * nt, 5) DN^2, mloc (nt * nt,), m (nt * nt,) DN)"""
    assert ZONE_PL % tile_pl == 0, 'tile_pl must divide ZONE_PL exactly'
    nt = ZONE_PL // tile_pl
    s = _s_plane(g1, g2, delta)
    n0, n1 = s.shape
    r0, r1 = _resp(n0), _resp(n1)
    sh = np.fft.rfft2(s)
    cut = slice(MARGIN_PL, MARGIN_PL + ZONE_PL)
    lv = [
        np.fft.irfft2(sh * (r0[i][:, None] * r1[i][None, : n1 // 2 + 1]), s=s.shape)[cut, cut]
        for i in range(len(SIGMAS))
    ]

    def tile_mean(a):  # (ZONE_PL, ZONE_PL) -> (nt * nt,), row-major tiles
        return a.reshape(nt, tile_pl, nt, tile_pl).mean(axis=(1, 3)).reshape(-1)

    E = np.stack([tile_mean((lv[k] - lv[k + 1]) ** 2) for k in range(NOCT)], axis=1)
    h = MLOC // 2  # the 5 x 5 box map covers window pixels h .. n - h - 1
    lo, hi = MARGIN_PL - h, MARGIN_PL + ZONE_PL - h
    ml = np.maximum(_box_mean(s / 2.0, MLOC), 0.0)[lo:hi, lo:hi]
    return dict(E=E, mloc=tile_mean(ml), m=tile_mean(s[cut, cut] / 2.0))


def window_tile_features(sub, offs, black):
    """tile_features of a decoded mosaic window (window_features' inputs); None when the window is too small"""
    n = WIN_PL
    if sub.shape[0] < 2 * n or sub.shape[1] < 2 * n:
        return None
    (r1, c1), (r2, c2) = offs[1], offs[2]
    g1 = sub[r1 : r1 + 2 * n : 2, c1 : c1 + 2 * n : 2].astype(np.float64) - float(black[1])
    g2 = sub[r2 : r2 + 2 * n : 2, c2 : c2 + 2 * n : 2].astype(np.float64) - float(black[2])
    if g1.shape != (n, n) or g2.shape != (n, n):
        return None
    return tile_features(g1, g2, ((r2 - r1) / 2.0, (c2 - c1) / 2.0))


def tile_x(E, mloc, m, a, b, tile_pl=TILE_PL):
    """the per-tile reading rb_x averages: same inputs (E: (n, nt * nt, 5); mloc, m: (n, nt * nt); a, b: scalars or (n,)) ->
    (x (n, nt * nt), the sum over the octaves of x_k = ln(max(P, 2 sd, 1e-12)) of each tile, row-major tiles), and use (n, nt * nt),
    the tiles whose m_j is above M_MIN (a black tile is left out of the RB mean)"""
    E = np.asarray(E, float)
    mloc, m = np.asarray(mloc, float), np.asarray(m, float)
    g = np.asarray(G_CAL, float)
    relsd = np.asarray(RELSD_CAL, float) * (ZONE_PL / tile_pl)
    v = 2.0 * (np.asarray(a, float).reshape(-1, 1) * mloc + np.asarray(b, float).reshape(-1, 1))  # (n, nt * nt)
    noise = g[None, None, :] * v[:, :, None]
    m2 = (np.maximum(m, 1e-6) ** 2)[:, :, None]
    P = (E - noise) / m2
    sd = noise * relsd[None, None, :] / m2
    x = np.log(np.maximum(np.maximum(P, 2.0 * sd), 1e-12)).sum(axis=2)
    return x, m > M_MIN


def rb_x(E, mloc, m, a, b, tile_pl=TILE_PL):
    """Region-Balanced reading of frames from their tile features. E: (n, nt * nt, 5); mloc, m: (n, nt * nt); a, b: scalars or (n,)
    noise line. Per tile and octave v = 2 (a mloc + b), P = (E - G_CAL v) / m^2, sd = RELSD_CAL (ZONE_PL / tile_pl) G_CAL v / m^2,
    x = ln(max(P, 2 sd, 1e-12)); RB = mean over the tiles with m > M_MIN of the sum over the octaves of x (tile_x); NaN for a
    frame with no such tile -> (n,)"""
    x, use = tile_x(E, mloc, m, a, b, tile_pl)
    cnt = use.sum(axis=1)
    out = np.where(use, x, 0.0).sum(axis=1) / np.maximum(cnt, 1)
    return np.where(cnt > 0, out, np.nan)


def octave_x(E, mloc, m, a, b, g=G_CAL, relsd=RELSD_CAL):
    """per-octave log reading x_k = ln(max(P_k, 2 sd_k)) in relative-contrast units. E: (n, 5) stored mean squares; mloc, m:
    (n,) zone signal levels (DN above black); a, b: scalars or (n,) noise line (DN, DN^2); g, relsd: the calibration (5,)
    -> x (n, 5)"""
    g, relsd = np.asarray(g, float), np.asarray(relsd, float)
    v = 2.0 * (
        np.asarray(a, float) * np.asarray(mloc, float) + np.asarray(b, float)
    )  # noise variance of S per sample, DN^2
    noise = g[None, :] * np.atleast_1d(v)[:, None]
    m2 = (np.asarray(m, float) ** 2)[:, None]
    P = (np.asarray(E, float) - noise) / m2
    sd = noise * relsd[None, :] / m2
    return np.log(np.maximum(np.maximum(P, 2.0 * sd), 1e-12))


def burst_term(bl_rel):
    """bl_term per frame: bl_rel / TERM_SCALE clipped to [TERM_MIN, TERM_MAX]; 0 where bl_rel is NaN (no reading, no term)
    -> numpy array"""
    r = np.asarray(bl_rel, float) / TERM_SCALE
    return np.where(np.isfinite(r), np.clip(r, TERM_MIN, TERM_MAX), 0.0)


def noise_level(sn_ref):
    """Ln = log2(sn_ref / s0) of a frame: the Fusion Score's noise level (field/merged.py noise_term, merged12n) without its clip to
    [lo, hi], so a frame above the Noise Ceiling keeps its place on the gate; sn_ref: the Reference-Exposure Noise of the frame
    (the row's rb_sn_ref, field/rawgate.py sn_ref_of). NaN when sn_ref is missing or not above 0"""
    from field import merged

    try:
        v = float(sn_ref)
    except (TypeError, ValueError):
        return math.nan
    return math.log2(v / merged.MAIN['s0']) if math.isfinite(v) and v > 0 else math.nan


def weight_at(ln):
    """the Burst Octaves weight at noise level ln (scalar or array): 0.0 below GATE_LN0, a linear ramp of width GATE_LNW up to
    W_TERM, W_TERM above. NaN ln (no noise reading) gets 0.0, so such a frame keeps the score without the term -> float or
    numpy array"""
    ln = np.asarray(ln, float)
    w = W_TERM * np.clip((np.where(np.isfinite(ln), ln, -np.inf) - GATE_LN0) / GATE_LNW, 0.0, 1.0)
    return float(w) if w.ndim == 0 else w


def pool_noise(a, b):
    """the burst's pooled noise line: (median a, median b) over the frames with a usable line (finite, a >= 0, a 1000 + b > 0,
    the rule of regdetail.pass_jobs); None when no frame has one"""
    a, b = np.asarray(a, float), np.asarray(b, float)
    use = np.isfinite(a) & np.isfinite(b) & (a >= 0) & (a * 1000 + b > 0)
    if not use.any():
        return None
    return float(np.median(a[use])), float(np.median(b[use]))


def burst_scores(E, mloc, m, a, b):
    """Burst Octaves (RB) of one burst. E: (n, NT * NT, 5) tile octave mean squares of the frames with a reading; mloc, m: (n, NT * NT); a, b:
    the burst's pooled noise line (scalars, pool_noise). Returns (bl_x (n,) = rb_x, bl_rel (n,) = bl_x minus its median over the frames
    with a reading). A frame whose features are not finite, or with no tile above M_MIN, gets NaN; the median is over the finite ones"""
    nt2 = NT * NT
    E, mloc, m = np.asarray(E, float).reshape(-1, nt2, NOCT), np.asarray(mloc, float), np.asarray(m, float)
    mloc, m = mloc.reshape(-1, nt2), m.reshape(-1, nt2)
    x = np.full(len(E), np.nan)
    use = np.isfinite(E).all(axis=(1, 2)) & np.isfinite(mloc).all(axis=1) & np.isfinite(m).all(axis=1)
    if use.any():
        x[use] = rb_x(E[use], mloc[use], m[use], a, b)
    fin = np.isfinite(x)
    rel = np.full(len(E), np.nan)
    if fin.sum() >= MIN_BURST:
        rel[fin] = x[fin] - np.median(x[fin])
    return x, rel


def _check(lib, seed=3):
    """compare this module with the spike's bl_lib module `lib` on a synthetic window with a smooth gradient, pattern rows,
    some texture and noise: the constants (G_CAL, RELSD_CAL against lib's calibration are not recomputed here), zone_features
    (E, mloc, m to 1e-9 relative) and octave_x against lib.octave_x. Returns the largest relative difference; raises
    AssertionError above 1e-9. Never run at import (the spike module is not part of the runtime)"""
    rng = np.random.default_rng(seed)
    n = WIN_PL
    yy, xx = np.mgrid[0:n, 0:n]
    base = 300.0 + 0.5 * xx + 0.3 * yy + 40.0 * np.sin(xx / 9.0) * np.cos(yy / 13.0)
    g1 = base + 8.0 * rng.standard_normal((n, n)) + 3.0 * rng.standard_normal((n, 1))
    g2 = base + 8.0 * rng.standard_normal((n, n)) + 3.0 * rng.standard_normal((n, 1))
    delta = (0.5, -0.5)
    f, r = zone_features(g1, g2, delta), lib.zone_features(g1, g2, delta, ZONE_PL)
    worst = 0.0
    for a, b in ((f['E'], r['E']), (f['mloc'], r['mloc']), (f['m'], r['m'])):
        worst = max(worst, float(np.max(np.abs(np.asarray(a) - np.asarray(b)) / np.abs(b))))
    E = np.vstack([f['E'], f['E'] * 1.3, f['E'] * 0.7])
    mloc, m = np.array([f['mloc']] * 3), np.array([f['m'], f['m'] * 1.1, f['m'] * 0.9])
    x = octave_x(E, mloc, m, 0.4, 20.0)
    xr = lib.octave_x(E, mloc, m, 0.4, 20.0, np.array(G_CAL), np.array(RELSD_CAL))[0]
    worst = max(worst, float(np.max(np.abs(x - xr) / np.abs(xr))))
    assert worst < 1e-9, 'bandladder differs from bl_lib by %g relative' % worst
    return worst
