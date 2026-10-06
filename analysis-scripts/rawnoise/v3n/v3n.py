# THROWAWAY spike code (RAW v3n, 2026-10-06). Not runtime: nothing under field/, the viewer or sharplib imports it.
# Raw files are opened read only. Numpy only.
"""RAW v3n: RAW Detail v1's four-plane cross spectrum with the RAW Detail v2 noise model, a pattern-noise fix and a floor
under the reference band, as five numpy variants of one function.

The window, the planes, the radial bins (EDGES, REF, B2) and the cross spectrum G x (R + B) are those of
field/rawfeat.lum_features (n0 reproduces it). The variants add one fix each:

  n0  v1 as shipped: noise = (NOISE_A(ISO) mean + read variance) w24, z without a Hann correction.
  n1  n0 with the v2 noise model: per-frame gain a (rawdetail_v2.prepare: quincunx G1 residual on 64 px tiles outside the
      box), high-band factor nf on the B2 noise, and z divided by the Hann cell-correlation factor (HANN, white-noise
      calibration of this module, calibrate_v3n.py). The axis lines are kept.
  n2  n1 with the row and column offsets of the sensor removed from the mosaic before the spectrum: per-row offsets
      measured on the masked dark strip at the left of the window rows (bundle['strip']), times the row gain (the part of a
      strip offset that is also in the area to its right: regression slope measured on the masked top rows of the frame,
      0.2-0.4 on the R5 II); per-column offsets measured on the masked top rows (decoded here, Wiener weight) or, when a body
      has too few top rows, estimated from the window itself (robust median of its horizontal high-pass).
  n3  n2 with a floor under the reference power: r2 = log10(max(S_B2, 1e-3 S_REF') / S_REF'), S_REF' = max(S_REF,
      K_FLOOR x sd_REF), sd_REF the Hann-corrected noise sd of S_REF. A window without significant reference signal
      reads as "no detail" and not as a ratio of two noise sums.
  n4  n3 as the best-subtile form: r2 per SUB x SUB subtile (hop SUB / 2, tiling the zone, see zone_starts) with its own floor, the SUB_Q quantile over the subtiles whose
      reference z is at least SUB_Z, shrunk like a window; no significant subtile reads as the prior.

Every constant below is frozen before any label is looked at. Entry points: prepare_v3n(path, box) (decode once),
compute_v3n(b, variants) (numpy), reading(path, box) (score of the chosen variant), cellmap(path, box) (per-cell map).
"""

import math
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
sys.path.insert(0, os.path.join(HERE, '..', '..', '..'))

from field import rawfeat as RF  # noqa: E402

PRIOR_R, PRIOR_VAR, Z_FLOOR = RF.PRIOR_R, RF.PRIOR_VAR, RF.Z_FLOOR  # shrink of v1
REF, B2 = list(RF.REF), list(RF.B2)  # v1 radial bins
K_FLOOR = 3.0  # n3: floor of the reference power in noise sd (a priori, as the v2 detection threshold Z_DET)
SUB, SUB_Z, SUB_Q = 128, 3.0, 0.75  # n4: subtile size (sensor px), reference z a subtile needs, quantile (as fa_tile75)
MAP_TILE = 64  # cellmap: tile size (sensor px), hop MAP_TILE / 2
CHOSEN = 'n1'  # the variant reading() and cellmap() use: the choice rule's pick (see the note); n4 is the one that covers J-picked tiles
TOP_ROW0 = (
    20  # first top row used for column offsets (the first rows of the sensor are biased, rawfeat OB_BAND_TOP = 16)
)
TOP_MIN = 24  # fewest top rows (after TOP_ROW0) that measure column offsets and the row gain; fewer: the window estimate, ROW_G_DEFAULT
TOP_RIGHT_W = 2000  # columns of the area right of the dark strip whose top-row means measure the row gain
ROW_G_DEFAULT = 0.3  # row gain without top rows: the R5 II value (0.2-0.4 over ISO 800-12800, check_rows.py)
HP_N = 8  # same-parity neighbours on each side that define the high-pass of an offset profile
# Hann cell-correlation factor of this cross spectrum: sd of the band sum on white noise over sqrt(vpb n), calibrate_v3n.py
# (300 sims per size, 64-384 px: 1.84-2.05, mean 1.94, no trend with size or band). One value, frozen.
HANN_F = 1.94


def hann_factor(band, h, w):
    """Hann factor of the band ('ref' or 'b2') for an h x w sensor-px window: HANN_F (no size or band trend was found)"""
    return HANN_F


# ---- planes ---------------------------------------------------------------------------------------------------------
def planes_of(win, offs, black):
    """four planes (R, G1, G2, B), black subtracted, float32, of an even-cropped mosaic and their means"""
    img = np.asarray(win)
    H, W = img.shape
    H -= H % 2
    W -= W % 2
    blk = np.broadcast_to(np.asarray(black, np.float32), (4,))
    pl = [img[:H, :W][r::2, c::2].astype(np.float32) - blk[k] for k, (r, c) in enumerate(offs)]
    return pl, [float(p.mean()) for p in pl]


def _hann(H, W):
    return np.outer(np.hanning(H), np.hanning(W)).astype(np.float32)


def band_sums(pl, offs, means, hann=None):
    """cross-spectrum G x (R + B) of mean-removed planes on the full-resolution grid -> (x per v1 bin, n per v1 bin, w24, H, W);
    the code of rawfeat.lum_features, kept for any plane arrays (one window)"""
    H, W = 2 * pl[0].shape[0], 2 * pl[0].shape[1]
    win = _hann(H, W) if hann is None else hann
    g = np.zeros((H, W), np.float32)
    rb = np.zeros((H, W), np.float32)
    for k, (r, c) in enumerate(offs):
        (g if k in (1, 2) else rb)[r::2, c::2] = pl[k] - means[k]
    Fg = np.fft.rfft2(g * win)
    Frb = np.fft.rfft2(rb * win)
    idx, wt, sel = RF._bins(H, W)
    cross = (Fg.real * Frb.real + Fg.imag * Frb.imag)[sel]
    nb = len(RF.EDGES) - 1
    x = np.bincount(idx, weights=cross * wt, minlength=nb)
    n = np.bincount(idx, weights=wt, minlength=nb)
    return x, n, float((win**2).sum()) / 4, H, W


def noise_vpb(means, var, a, w24):
    """noise variance of the cross-spectrum per cell: (G1 + G2 noise) x (R + B noise); per-plane variance (a mean + var) w24"""
    nR, nG1, nG2, nB = ((a * max(m, 0.0) + v) * w24 for m, v in zip(means, var))
    return (nG1 + nG2) * (nR + nB)


# ---- pattern noise ----------------------------------------------------------------------------------------------------
def _hp_profile(x, n_nb=HP_N):
    """x minus the mean of its 2 n_nb same-parity neighbours (stride 2) along the axis: the fine-scale part of an offset
    profile (the slow trends of the black level are not pattern noise at the spectrum's bands)"""
    n = len(x)
    out = np.empty(n)
    for par in (0, 1):
        v = x[par::2]
        m = len(v)
        c = np.concatenate([[0.0], np.cumsum(v)])
        i = np.arange(m)
        lo = np.maximum(i - n_nb, 0)
        hi = np.minimum(i + n_nb + 1, m)
        s = c[hi] - c[lo] - v
        cnt = (hi - lo - 1).astype(float)
        out[par::2] = v - np.where(cnt > 0, s / np.maximum(cnt, 1), 0.0)
    return out


def _shrink(o, nv):
    """Wiener weight of a measured offset profile o (high-passed) whose estimate noise variance is nv: 1 - nv / var(o),
    clipped to [0, 1]"""
    v = float(np.var(o))
    return 0.0 if v <= nv else min(1.0, 1.0 - nv / v)


def row_gain(left_top, right_top):
    """how much of a row offset of the left dark strip is also in the area to its right: the regression slope of the
    high-passed row means of the right region on those of the strip, over the masked top rows (both measured on the same
    rows), clipped to [0, 1]. Measured on the R5 II this is 0.2-0.4 (corr 0.4-0.6): the strip has offsets of its own and noise.
    The slope is the weight of the strip offset in the window rows: it includes the attenuation by the strip's noise."""
    x = _hp_profile(np.asarray(left_top, np.float64).mean(1))
    y = _hp_profile(np.asarray(right_top, np.float64).mean(1))
    v = float(np.var(x))
    if v <= 0:
        return 0.0
    return float(min(1.0, max(0.0, np.cov(x, y)[0, 1] / v)))


def row_offsets(strip, srow0, nrows, g):
    """per-row offsets of the window rows from the masked dark strip (all its columns, both colours of a row), times the gain g
    -> offsets of the nrows window rows; the offset is the row mean minus the mean of its same-parity neighbours"""
    x = np.asarray(strip, np.float64).mean(1)
    return g * _hp_profile(x)[srow0 : srow0 + nrows]


def col_offsets_top(top, var_bar):
    """per-column offsets of the window columns from the masked top rows (all their rows) -> (offsets, weight, var, nv)"""
    s = np.asarray(top, np.float64)
    x = s.mean(0)
    o = _hp_profile(x)
    nv = var_bar / s.shape[0] * (1.0 + 1.0 / (2 * HP_N))
    g = _shrink(o, nv)
    return g * o, g, float(np.var(o)), nv


def col_offsets_window(win, var_bar):
    """per-column offsets estimated from the window itself (a body without enough masked top rows): the median over the rows
    of the horizontal high-pass (pixel minus the mean of its same-colour neighbours at +-2 columns), shrunk by its Wiener
    weight with the median's noise variance 1.57 x 1.5 var_bar / rows. A feature that is constant along the rows (a vertical
    stick) is read as offset and removed: the strip-based path is the one to use where a strip exists."""
    s = np.asarray(win, np.float64)
    h, w = s.shape
    hp = np.zeros_like(s)
    hp[:, 2:-2] = s[:, 2:-2] - 0.5 * (s[:, :-4] + s[:, 4:])
    x = np.median(hp, 0)
    nv = 1.57 * 1.5 * var_bar / h
    g = _shrink(x[2:-2], nv)
    return g * x, g, float(np.var(x[2:-2])), nv


def pattern_correct(b, top=None):
    """mosaic of the window with the row and column offsets removed -> (float32 mosaic, info dict). b: prepared bundle
    (win, strip, strip_origin, origin, obv), top: dict from read_top (cols: masked top rows over the window columns, left and
    right: top rows of the left strip and of the area to its right, for the row gain) or None. Rows: the left strip's
    offsets times the measured gain (ROW_G_DEFAULT without top rows). Columns: the top rows' offsets (Wiener weight), or the
    window's own estimate on a body without top rows."""
    win = np.asarray(b['win'], np.float32)
    H, W = win.shape
    var_bar = float(np.mean(b['obv']))
    info = dict(row_g=float('nan'), col_g=float('nan'), col_src='none')
    out = win.copy()
    strip = b.get('strip')
    top = top or {}
    if strip is not None:
        oy0 = b['strip_origin'][1]
        sy0 = b['origin'][1]
        g = row_gain(top['left'], top['right']) if top.get('left') is not None else ROW_G_DEFAULT
        info.update(row_g=g, row_src='top' if top.get('left') is not None else 'default')
        out -= row_offsets(strip, sy0 - oy0, H, g)[:, None].astype(np.float32)
    if top.get('cols') is not None:
        o, g, v, nv = col_offsets_top(top['cols'][:, :W], var_bar)
        info.update(col_src='top', col_g=g)
    else:
        o, g, v, nv = col_offsets_window(out, var_bar)
        info.update(col_src='window', col_g=g)
    out -= o[None, :W].astype(np.float32)
    return out, info


# ---- variants ---------------------------------------------------------------------------------------------------------
def _post(rhat_in, v):
    """shrink of r2 toward PRIOR_R by its variance v (as v1)"""
    rhat = rhat_in if np.isfinite(rhat_in) else -3.0
    return float((rhat / v + PRIOR_R / PRIOR_VAR) / (1 / v + 1 / PRIOR_VAR))


def window_read(x, n, vpb, fac_ref=1.0, fac_b2=1.0, nf=1.0, k_floor=None):
    """r2, the posterior and the z of one window from its v1-bin sums. fac_*: Hann factors (z / fac), nf: B2 noise factor
    (sd x nf), k_floor: None (v1) or the floor of S_REF in noise sd -> dict"""
    s2, sr = float(x[B2].sum()), float(x[REF].sum())
    sdb = math.sqrt(max(vpb * n[B2].sum(), 1e-9)) * fac_b2 * nf
    sdr = math.sqrt(max(vpb * n[REF].sum(), 1e-9)) * fac_ref
    z2, zr = s2 / sdb, sr / sdr
    if k_floor is None:
        r2 = float(np.log10(max(s2, 1e-3 * abs(sr)) / sr)) if sr > 0 else float('nan')
        srf = sr
    else:
        srf = max(sr, k_floor * sdr)
        r2 = float(np.log10(max(s2, 1e-3 * srf) / srf))
    zrv = zr if k_floor is None else srf / sdr
    v = (1 / max(z2, Z_FLOOR) ** 2 + 1 / max(zrv, Z_FLOOR) ** 2) / np.log(10) ** 2
    return dict(r2=r2, post=_post(r2, v), z2=z2, zr=zr, s2=s2, sr=sr, z2log=float(np.log10(max(z2, Z_FLOOR))))


def tile_reads(mos, offs, black, var, a, size, hop, fac, nf, k_floor, starts=None):
    """reads of every size x size tile (hop, even) of the mosaic mos (the window, float, black not yet removed) with its
    own plane means and Hann window, batched -> dict of arrays (ti, tj of the tile origin in sensor px, r2, post, z2, zr).
    starts: None for the regular grid from the window corner; or a list of (row, col) tile origins in the window (even
    numbers, so the Bayer phase of offs holds), used by the n4 subtiles that tile the zone (zone_starts)"""
    from numpy.lib.stride_tricks import sliding_window_view as swv

    H, W = mos.shape
    H -= H % 2
    W -= W % 2
    if min(H, W) < size:
        size = min(H, W) & ~1
    if starts is None:
        V = swv(mos[:H, :W], (size, size))[::hop, ::hop]
        ni, nj = V.shape[:2]
        V = V.reshape(-1, size, size)
    else:
        V = np.stack([mos[i : i + size, j : j + size] for i, j in starts])
        ni, nj = 1, len(starts)
    nt = len(V)
    blk = np.broadcast_to(np.asarray(black, np.float32), (4,))
    win = _hann(size, size)
    g = np.zeros((nt, size, size), np.float32)
    rb = np.zeros((nt, size, size), np.float32)
    means = np.zeros((nt, 4))
    for k, (r, c) in enumerate(offs):
        p = V[:, r::2, c::2].astype(np.float32) - blk[k]
        m = p.mean((1, 2))
        means[:, k] = m
        (g if k in (1, 2) else rb)[:, r::2, c::2] = p - m[:, None, None]
    Fg = np.fft.rfft2(g * win)
    Frb = np.fft.rfft2(rb * win)
    idx, wt, sel = RF._bins(size, size)
    cross = (Fg.real * Frb.real + Fg.imag * Frb.imag)[:, sel] * wt
    nb = len(RF.EDGES) - 1
    n = np.bincount(idx, weights=wt, minlength=nb)
    X = np.stack([np.bincount(idx, weights=c, minlength=nb) for c in cross])
    w24 = float((win**2).sum()) / 4
    fr, fb = hann_factor('ref', size, size), hann_factor('b2', size, size)
    if not fac:
        fr = fb = 1.0
    outs = []
    for i in range(nt):
        vpb = noise_vpb(means[i], var, a, w24)
        outs.append(window_read(X[i], n, vpb, fr, fb, nf, k_floor))
    if starts is None:
        ti, tj = np.divmod(np.arange(nt), nj)
        ti, tj = ti * hop, tj * hop
    else:
        ti, tj = np.array([i for i, _ in starts]), np.array([j for _, j in starts])
    o = {k: np.array([r[k] for r in outs]) for k in ('r2', 'post', 'z2', 'zr', 'sr', 's2')}
    o.update(ti=ti, tj=tj, size=size, ni=ni, nj=nj)
    return o


def _axis_starts(z0, n, size, hop):
    """tile origins along one axis for a zone of n px that starts at window px z0: from the zone start (rounded down to even,
    the Bayer phase) in steps of hop, plus one tile flush with the zone end when the steps leave a strip, so every zone px
    lies in at least one tile and no tile reaches beyond the zone (at most the one px of the even rounding)"""
    s0 = z0 & ~1
    out = list(range(s0, z0 + n - size + 1, hop))
    last = (z0 + n - size) & ~1
    if not out or out[-1] < last:
        out.append(max(last, s0))
    return out


def zone_starts(b, size=None, hop=None):
    """origins (row, col in the window, sensor px) of the n4 subtiles of the prepared window b and their size. RULE: the subtiles
    tile the ZONE, the box b['box'] (embedded-JPEG px, plus the decoder crop = sensor px), not the window: SUB px tiles at hop
    SUB / 2 from the zone's top-left corner (a zone of 256 px: starts 0, 64, 128), a last tile flush with the far edge when
    the steps do not reach it, a single tile of the zone's size when the zone is smaller than SUB. The window (zone plus
    margin) is only the context for the pattern removal, the noise terms and the plane means; the margin is never measured.
    Reference tiles and items use the same rule at any box size"""
    size = SUB if size is None else size
    hop = size // 2 if hop is None else hop
    box, crop, origin = b['box'], b['crop'], b['origin']
    zx0, zy0 = box[0] + crop[0] - origin[0], box[1] + crop[1] - origin[1]
    nx, ny = box[2] - box[0], box[3] - box[1]
    sx, sy = min(size, nx & ~1), min(size, ny & ~1)
    size = min(sx, sy)
    xs, ys = _axis_starts(zx0, nx, size, hop), _axis_starts(zy0, ny, size, hop)
    return [(i, j) for i in ys for j in xs], size


def n4_reads(b, mos, offs, a, nf):
    """tile_reads of the n4 subtiles of the window b (zone_starts) on the pattern-corrected mosaic mos"""
    starts, size = zone_starts(b)
    return tile_reads(mos, offs, b['black'], list(b['obv']), a, size, size // 2, True, nf, K_FLOOR, starts=starts)


def subtile_read(rd, quantile=SUB_Q, zsel=SUB_Z):
    """n4 from tile_reads output of the SUB tiles: the quantile of r2 over the subtiles with zr >= zsel, shrunk by the pooled
    variance of the selected subtiles' z; no selected subtile: the prior -> (post, number selected)"""
    sel = rd['zr'] >= zsel
    ns = int(sel.sum())
    if ns == 0:
        return PRIOR_R, 0
    r2q = float(np.quantile(rd['r2'][sel], quantile))
    z2 = max(float(rd['z2'][sel].sum()) / math.sqrt(ns), Z_FLOOR)  # pooled z of independent subtiles
    zr = max(float(rd['zr'][sel].sum()) / math.sqrt(ns), Z_FLOOR)
    v = (1 / z2**2 + 1 / zr**2) / np.log(10) ** 2
    return _post(r2q, v), ns


def noise_params(b, variant):
    """(a, nf, hann flag) of a variant for the bundle: n0 the NOISE_A table, n1.. the frame's measured gain a_frame (the table when
    it is missing) and nf (rawdetail_v2.NF_DEFAULT when missing)"""
    import rawdetail_v2 as R

    if variant == 'n0':
        return RF.noise_a(b['iso']), 1.0, False
    a = b.get('a_frame', float('nan'))
    if a is None or not np.isfinite(a):
        a = RF.noise_a(b['iso'])
    nf = R.noise_nf(b.get('nf_frame', float('nan')))
    return a, nf, True


def compute_v3n(b, variants=('n0', 'n1', 'n2', 'n3', 'n4'), top=None):
    """all variants of the prepared window b (rawdetail_v2.prepare bundle) -> {variant: dict(post, r2, z2log, zr, z2, ...)},
    plus the pattern info under 'info'. top: masked top rows over the window columns (read_top) or None"""
    import rawdetail_v2 as R

    win, ph = b['win'], b['ph']
    origin = b.get('origin', (0, 0))
    offs = R.plane_offsets(ph, origin)
    obv = list(b['obv'])
    out = {}
    cache = {}
    for v in variants:
        a, nf, fac = noise_params(b, v)
        if v in ('n2', 'n3', 'n4'):
            if 'pc' not in cache:
                cache['pc'] = pattern_correct(b, top)
            mos, info = cache['pc']
            out['info'] = info
        else:
            mos = win
        pl, means = planes_of(mos, offs, b['black'])
        x, n, w24, H, W = band_sums(pl, offs, means)
        vpb = noise_vpb(means, obv, a, w24)
        fr, fb = (hann_factor('ref', H, W), hann_factor('b2', H, W)) if fac else (1.0, 1.0)
        kf = K_FLOOR if v in ('n3', 'n4') else None
        r = window_read(x, n, vpb, fr, fb, nf if fac else 1.0, kf)
        r.update(a_used=a, nf_used=nf if fac else 1.0)
        if v == 'n4':
            rd = n4_reads(b, mos, offs, a, nf)
            r['post4'], r['n_sub_sel'], r['n_sub'] = (*subtile_read(rd), len(rd['r2']))
            r['post_window'] = r['post']
            r['post'] = r['post4']
        out[v] = r
    return out


# ---- decode -----------------------------------------------------------------------------------------------------------
def read_top(path, b):
    """the masked top rows (TOP_ROW0 up to the decoder's top margin minus 2) -> dict(cols, left, right) or None when the body has
    fewer than TOP_MIN of them. cols: over the window columns (column offsets); left: over the dark strip's columns, right:
    TOP_RIGHT_W columns of the area to its right (their row means give the row gain)"""
    from field import rawcrop

    inf = rawcrop.info(path, measure=False)
    tm = inf['ob_extra']['margins'][0]
    y0, y1 = TOP_ROW0, (int(tm) - 2) & ~1
    if y1 - y0 < TOP_MIN:
        return None
    sx0, sx1 = b['origin'][0], b['origin'][0] + b['win'].shape[1]
    o0, o1 = b['strip_origin'][0], b['strip_origin'][0] + b['strip'].shape[1]
    W = inf['sensor'][0]
    c0 = (o1 + 64) & ~1
    c1 = min(W, c0 + TOP_RIGHT_W) & ~1
    f = lambda x0, x1: np.ascontiguousarray(rawcrop.sensor(path, x0, y0, x1, y1))
    return dict(cols=f(sx0, sx1), left=f(o0, o1), right=f(c0, c1))


def prepare_v3n(path, box):
    """rawdetail_v2.prepare plus the masked top rows -> bundle with b['top']"""
    import rawdetail_v2 as R

    b = R.prepare(path, box)
    t0 = time.perf_counter()
    b['top'] = read_top(path, b)
    b['ms_top'] = 1e3 * (time.perf_counter() - t0)
    return b


def reading(path, box, variant=CHOSEN):
    """score of a variant (default CHOSEN) for the AF-box-like rectangle box (x0, y0, x1, y1 in embedded-JPEG px) of a CR3:
    the posterior log10 ratio of fine to coarse detail power (larger = sharper); NaN when it cannot be read"""
    b = prepare_v3n(path, box)
    return compute_v3n(b, (variant,), b['top'])[variant]['post']


def cellmap_bundle(b, variant=CHOSEN, top=None):
    """per-cell detail map of a variant over the window of the prepared bundle b: the 2-D array of the reading (posterior
    r2) of each MAP_TILE x MAP_TILE sensor-px tile at hop MAP_TILE / 2 of the window (the box plus its margin). Cell (i, j)
    starts at window px (i hop, j hop); with the window origin sensor px b['origin']. top: masked top rows (read_top) or None"""
    import rawdetail_v2 as R

    a, nf, fac = noise_params(b, variant)
    mos = b['win']
    if variant in ('n2', 'n3', 'n4'):
        mos, _ = pattern_correct(b, top)
    offs = R.plane_offsets(b['ph'], b['origin'])
    kf = K_FLOOR if variant in ('n3', 'n4') else None
    rd = tile_reads(mos, offs, b['black'], list(b['obv']), a, MAP_TILE, MAP_TILE // 2, fac, nf if fac else 1.0, kf)
    return rd['post'].reshape(rd['ni'], rd['nj'])


def cellmap(path, box, variant=CHOSEN):
    """per-cell detail map of a variant (default CHOSEN) over box (see cellmap_bundle)"""
    b = prepare_v3n(path, box)
    return cellmap_bundle(b, variant, b['top'])
