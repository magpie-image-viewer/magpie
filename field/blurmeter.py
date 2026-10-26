# SPDX-License-Identifier: GPL-3.0-or-later
"""Blur Meter *(proposed)*: how much motion blur the subject of a frame has, as a length in full-resolution px, a
direction and a level (none / slight / visible / heavy), next to the AF level.

A linear smear of length L along a direction u makes the image smooth over about L px along u and only over the
lens and sensor blur across it. Along a direction the variance of the pixel increments D(d) at lag d grows like d^2
(log-log slope 2) while d is inside the smooth range and like d (slope 1: the edges dominate) beyond it, so the lag c
where the slope falls through SLOPE_X marks the smooth length. Over four directions (0, 45, 90, 135 deg, integer
steps) c(theta)^2 = m + b cos 2 theta + c sin 2 theta is fitted by least squares. With R = hypot(b, c) the smooth
length along the blur direction is La^2 = m + R, across it Lc^2 = m - R, and the direction u is half the phase. The
motion length is the anisotropic excess La - Lc: a smear has La >> Lc, an isotropically defocused or smooth tile has
La ~ Lc and reads ~ 0. Lc alone says how soft the tile is, whatever the cause. A tile whose four crossovers do not fit
the ellipse (relative misfit above FIT_TOL) is dropped: it holds a mix of directions, not one smear.

The measure is made per tile on the region; the tile side follows the region (tile_for: a third of its short side, from
TILE_MIN to TILE px, so a 2 % eye box still gets tiles); a tile counts when it lies in the region, holds EDGE_MIN
pixels of strong gradient (smooth shading and sky have no edges and would read as blur) and has a noise-subtracted
increment variance above D_MIN. At most MAX_TILES tiles, the ones with most edge pixels, are measured: that bounds the
cost. The frame's value is the median over the rated tiles (TOP_Q) of the excess. The region is cut out and binned
to a working scale of at most WORK_MAX px (work_scale), so the cost does not grow with the box. Lags up to LAG_FULL
steps are measured at the working resolution, longer ones on the 2x-binned tile. CAL turns the excess into full-res px
(calibrated on synthetic line-PSF smears, L = 32; the same CAL holds for every tile size, but a small tile has a higher
floor: a sharp frame reads about 5 to 11 px on a 48 px tile). A tile cannot see a smear longer than the lags it holds:
MAX_PX gives the longest L each tile size still reads (about 55 px at 48, 75 at 96, 85 at 192) and the page shows a
value at that limit as "at least N px" (blur_max).

The default pass calls rate_crop on the crop it has decoded already (field/fastframe.py), so the meter adds no decode:
the AF box of a single-box frame, the union box of the in-focus points of a multi-box frame. When the box gives fewer
than MIN_TILES tiles, the whole crop (box and its ring) is rated too and the one with more tiles wins (blur_region).
Known limit: a large, heavily defocused subject or
a long straight sharp edge can still give an anisotropic crossover and read as motion. A smear cannot be longer than
the image moves during the exposure, so row_cols caps the value at exp_s x V_MAX (V_MAX: the p99.9 of the AF-box
speed over steady steps of several cards). blur_meas keeps the raw measurement, blur_px and blur_lvl the capped one.

Display only: nothing here changes an AF level or a focus value. The result is cached with the frame row (CACHE_V)."""

import time

import numpy as np

from . import cppbox

native_blur = (
    True  # rate_region reads through libsharp's sharp_blur_region when the library has it (False: the numpy code below)
)
ENABLED = True  # the viewer sets it from its Motion switch (off by default there); the field tool always rates
TILE = 192  # largest tile side, full-res px
TILE_MIN = 48  # smallest tile side: a smaller tile holds too few edge pixels and lags
MAX_PX = (
    (48, 55.0),
    (96, 75.0),
    (192, 85.0),
)  # (tile side, longest smear length that tile still reads, px): synthetic line PSF, tilecal.py
KS = (1, 2, 3, 4, 5, 6, 8, 10, 12, 16, 20, 24, 32, 40, 48, 64)  # lags in steps; above LAG_FULL on the binned tile
LAG_FULL = 8  # longest lag measured at full resolution
STEPS = ((1, 0), (1, 1), (0, 1), (-1, 1))  # (dx, dy) of one step per direction
SLOPE_X = 1.5  # log-log slope of D that marks the end of the smooth range
GATE_G = 4.0  # gradient (grey levels per px of the 2x-binned crop) of a strong edge pixel
EDGE_MIN_FLOOR = 24  # strong edge pixels a small tile needs at least
EDGE_MIN = 150  # strong edge pixels a tile needs
NOISE_K = 3.0  # an increment variance counts as signal from NOISE_K times the noise floor on
D_MIN = 8.0  # grey^2: a tile whose largest noise-subtracted increment variance at lag 4 is below it is flat
MIN_FRAC = 0.2  # share of a tile that must lie in the region
FIT_TOL = 0.3  # largest relative misfit of the four crossovers to the ellipse for a tile to count
MIN_TILES = 3  # tiles a frame value needs to name a level (the page shows fewer as unsure)
MAX_TILES = 12  # tiles measured per frame
TOP_Q = 0.5  # tile quantile that is the frame's value (the median: one spurious tile cannot set it)
CAL = {
    1: 7.2,
    2: 5.5,
    4: 5.5,
}  # per working scale: full-res px of smear per px of anisotropic excess (synthetic line PSF, L = 32; scale 4 not measured, as 2)
WORK_MAX = 700  # longest side of the rated region at the working scale, px
LEVELS = (
    (15.0, 'none'),
    (30.0, 'slight'),
    (60.0, 'visible'),
)  # blur_px upper limits: none < 15, slight < 30, visible < 60, heavy from 60 on
LEVEL_NAMES = ('none', 'slight', 'visible', 'heavy')
PAD = 8  # px by which the mask is dilated
V_MAX = 30000.0  # px/s: the fastest plausible image speed (subject plus camera, full-res), the p99.9 (29,165) of 9,613 steady AF-box steps of four shoots; the rook sets a floor


def level(px):
    """level name of a blur length in full-res px: none, slight, visible, heavy; '' for NaN / None"""
    if px is None or not np.isfinite(px):
        return ''
    for hi, name in LEVELS:
        if px < hi:
            return name
    return LEVEL_NAMES[-1]


def _bin2(a):
    """2x2 box mean over the last two axes of a, an odd edge dropped"""
    h, w = a.shape[-2] // 2 * 2, a.shape[-1] // 2 * 2
    a = a[..., :h, :w]
    return 0.25 * (a[..., 0::2, 0::2] + a[..., 1::2, 0::2] + a[..., 0::2, 1::2] + a[..., 1::2, 1::2])


def _dilate(m, r):
    """binary dilation by a (2r+1) square, separable, via cumulative sums"""
    if r <= 0:
        return m
    k = 2 * r + 1
    c = np.pad(np.pad(m.astype(np.int32), ((r, r), (r, r))).cumsum(1), ((0, 0), (1, 0)))
    a = c[:, k:] - c[:, :-k]
    c = np.pad(a.cumsum(0), ((1, 0), (0, 0)))
    return (c[k:] - c[:-k]) > 0


def _tile_sums(a, t):
    h, w = a.shape[0] // t * t, a.shape[1] // t * t
    return a[:h, :w].reshape(h // t, t, w // t, t).sum((1, 3))


def _crossover(d, lags, lo=0):
    """lag of the first downward crossing of SLOPE_X by the log-log slope of d(lag), linear between segment
    mid-lags, from lag index lo on (the shorter lags are in the noise: the smooth range is at least as long);
    lags[0] when the curve starts below it, lags[-1] when it never crosses"""
    base_lag = float(lags[0])
    if (d[lo:] <= 1e-3).all():
        return base_lag
    d = np.maximum(d[lo:], 1e-3)
    lags = lags[lo:]
    if len(lags) < 3:
        return float(lags[0])
    s = np.diff(np.log(d)) / np.diff(np.log(lags))
    if s[0] < SLOPE_X:
        return float(lags[0])
    low = s < SLOPE_X
    if not low.any():
        return float(lags[-1])
    k = int(np.argmax(low))
    m0, m1 = np.sqrt(lags[k - 1] * lags[k]), np.sqrt(lags[k] * lags[k + 1])
    f = (s[k - 1] - SLOPE_X) / max(s[k - 1] - s[k], 1e-6)
    return float(np.exp(np.log(m0) + f * (np.log(m1) - np.log(m0))))


def _fit(c, A):
    """(La, Lc, u deg) of c(theta)^2 = Lc^2 + (La^2 - Lc^2) cos^2(theta - u) from the crossovers c of the four directions:
    La the smooth length along the blur direction u, Lc across it (both in steps of the tile's grid; the model's
    c^2 = m + R cos 2(theta - u) gives La^2 = m + R, Lc^2 = m - R)"""
    sol = np.linalg.lstsq(A, c**2, rcond=None)[0]
    R = np.hypot(sol[1], sol[2])
    u = float(np.degrees(0.5 * np.arctan2(sol[2], sol[1])) % 180)
    c2 = c**2
    res = abs(c2[0] + c2[2] - c2[1] - c2[3]) / max(c2.sum(), 1e-6)  # the one degree of freedom the model leaves
    return float(np.sqrt(max(sol[0] + R, 0.0))), float(np.sqrt(max(sol[0] - R, 0.0))), u, float(res)


def _incr(S, Wt, ox, oy, t):
    """mean over each of the stacked tiles S (n, t, t) of the squared increment S(x + o) - S(x), weighted by Wt at x,
    over the pixels where both ends lie in the tile -> (n,)"""
    xa, xb = max(0, -ox), t - max(0, ox)
    ya, yb = max(0, -oy), t - max(0, oy)
    d = S[:, ya + oy : yb + oy, xa + ox : xb + ox] - S[:, ya:yb, xa:xb]
    w = Wt[:, ya:yb, xa:xb]
    return (d * d * w).sum((1, 2)) / np.maximum(w.sum((1, 2)), 1e-6)


def work_scale(w, h):
    """binning factor 1, 2 or 4 that brings the longest side of a w x h region to WORK_MAX px or less (4 at most)"""
    s = 1
    while max(w, h) / s > WORK_MAX and s < 4:
        s *= 2
    return s


def bin_to(a, s):
    """a (grey or bool-as-float) binned s times 2x2 (s = 1, 2 or 4)"""
    while s > 1:
        a = _bin2(a)
        s //= 2
    return a


def motion_of(la, lc):
    """the motion length of a tile from its smooth lengths along (la) and across (lc) the blur direction: the
    anisotropic excess la - lc. A defocused or smooth tile has la ~ lc and reads ~ 0; a smear has la >> lc"""
    return np.maximum(la - lc, 0.0)


def rate(gray, mask=None, scale=1, tile=None, detail=False, min_frac=MIN_FRAC):
    """the blur of the subject in gray, a grey crop around it (uint8 or float) at the working scale (full resolution
    binned scale times 2x2 steps; the lags and tiles are in its pixels); mask: bool array of the subject on the same
    grid (None or empty: the whole crop). The region is the mask dilated by PAD px. Tiles that lie to MIN_FRAC in the
    region, hold EDGE_MIN strong edge pixels and are not flat are rated (module docstring).
    -> dict(blur_px, blur_dir, blur_lvl, blur_la, blur_lc, tiles, tile_la, tile_lc, tile_u, ms): blur_px the motion
    length in full-res px (CAL[scale] times the anisotropic excess la - lc of the tile at the TOP_Q quantile of that
    excess, times scale), blur_dir its direction in deg (0 = along x, 90 = along y, y down; mod 180), blur_lvl the
    level, blur_la and blur_lc the smooth lengths along and across the blur direction in full-res px (uncorrected
    crossovers; lc is the median over the tiles: how soft the subject is, whatever the cause), tiles how many tiles
    were rated and tile_* their values in working px; NaN / NaN / '' when none was. detail=True adds 'detail', one
    dict per candidate tile (a tile with enough strong edge pixels, rated or not) for the page's Motion overlay:
    rect (x, y, w, h in full-res px of the input), status ('kept', 'flat', 'misfit', 'cap': dropped because more than
    MAX_TILES candidates), and for a kept tile len (the motion length, full-res px, CAL applied), la, lc (smooth
    lengths, full-res px), dir (deg) and median (the tile that sets the frame value); 'grid' is how many tiles
    the region holds, 'edge_poor' how many of them had too few edge pixels. min_frac: the share of a tile that must lie in the
    region (default MIN_FRAC; the page's subject view passes 0.5: a tile counts when most of it is inside the mask).
    It changes no number"""
    t0 = time.perf_counter()
    y = np.asarray(gray, np.float32)
    nan = float('nan')
    out = dict(
        blur_px=nan,
        blur_dir=nan,
        blur_lvl='',
        blur_la=nan,
        blur_lc=nan,
        tiles=0,
        tile=0,
        scale=scale,
        tile_la=[],
        tile_lc=[],
        tile_u=[],
    )
    H, W = y.shape
    t = int(tile or TILE) // 8 * 8
    ks = [
        k for k in KS if k <= max(LAG_FULL, t // 3)
    ]  # a lag has to stay a third of the tile at most: enough pixel pairs
    edge_min = max(EDGE_MIN_FLOOR, int(round(EDGE_MIN * (t / TILE) ** 2)))
    out['tile'] = t * scale
    ny, nx = H // t, W // t
    if ny < 1 or nx < 1:  # smaller than a tile: no rating
        out['ms'] = 1e3 * (time.perf_counter() - t0)
        return out
    if mask is not None and np.asarray(mask).any():
        reg = _dilate(np.asarray(mask, bool), PAD)
    else:
        reg = np.ones((H, W), bool)
    # tile grid centred on the crop: the strip left over is split between both sides
    oy0, ox0 = (H - ny * t) // 2, (W - nx * t) // 2
    y = y[oy0 : oy0 + ny * t, ox0 : ox0 + nx * t]
    w = reg[oy0 : oy0 + ny * t, ox0 : ox0 + nx * t].astype(np.float32)
    wt = _tile_sums(w, t)
    # strong-edge pixels per tile, on the 2x-binned crop
    yb = _bin2(y)
    gx = np.zeros_like(yb)
    gy = np.zeros_like(yb)
    gx[:, 1:-1] = 0.5 * (yb[:, 2:] - yb[:, :-2])
    gy[1:-1] = 0.5 * (yb[2:] - yb[:-2])
    ne = _tile_sums(((gx * gx + gy * gy) >= GATE_G**2) * (_bin2(w) > 0.5), t // 2)
    ok = (wt >= min_frac * t * t) & (ne >= edge_min)
    if not ok.any():
        out['ms'] = 1e3 * (time.perf_counter() - t0)
        return out
    ty, tx = np.nonzero(ok)
    capped = []
    if len(ty) > MAX_TILES:
        order = np.argsort(-ne[ty, tx], kind='stable')
        capped = [(int(ty[j]), int(tx[j])) for j in order[MAX_TILES:]]
        keep = order[:MAX_TILES]
        ty, tx = ty[keep], tx[keep]
    n = len(ty)
    S = np.stack([y[a * t : (a + 1) * t, b * t : (b + 1) * t] for a, b in zip(ty, tx)])
    Wt = np.stack([w[a * t : (a + 1) * t, b * t : (b + 1) * t] for a, b in zip(ty, tx)])
    # noise floor nz of the lag-1 increment variance (2 sigma^2) per tile: lower quartile of the squared x-differences
    # inside the region over the Gaussian value of that quartile (0.1015); D the increment variances per tile,
    # direction and lag. The compiled kernel (field/native/boxkern.c) gives the same bits as the numpy code below
    from . import fastbox

    nzD = fastbox.blur_incr(S, Wt, STEPS, ks, LAG_FULL)
    if nzD is not None:
        nz, D = nzD
    else:
        Sb, Wb = _bin2(S), (_bin2(Wt) > 0.5).astype(np.float32)
        dx2 = np.where(Wt[:, :, :-1] > 0, (S[:, :, 1:] - S[:, :, :-1]) ** 2, np.nan).reshape(n, -1)
        with np.errstate(all='ignore'):
            nz = np.nan_to_num(np.nanpercentile(dx2, 25, axis=1) / 0.1015)
        D = np.zeros((n, len(STEPS), len(ks)), np.float32)
        for ia, (sx, sy) in enumerate(STEPS):
            for il, k in enumerate(ks):
                if k <= LAG_FULL:
                    D[:, ia, il] = _incr(S, Wt, sx * k, sy * k, t)
                else:
                    D[:, ia, il] = _incr(Sb, Wb, sx * k // 2, sy * k // 2, t // 2)
    Draw = D
    D = np.maximum(D - nz[:, None, None], 0.0)
    th = np.arange(len(STEPS)) * np.pi / len(STEPS)
    A = np.stack([np.ones(len(STEPS)), np.cos(2 * th), np.sin(2 * th)], 1)
    dist = np.array([np.array(ks, float) * np.hypot(*st) for st in STEPS])  # px, per direction and lag
    i4 = ks.index(4)
    La, Lc, Us, Cs, Ix = [], [], [], [], []
    why = {}  # candidate index -> 'flat' / 'misfit'
    med = None
    for i in range(n):
        if D[i, :, i4].max() < D_MIN:
            why[i] = 'flat'
            continue
        # first lag whose increment variance stands NOISE_K times above the noise floor, per direction
        lo = [
            int(np.argmax(Draw[i, a] >= NOISE_K * nz[i])) if (Draw[i, a] >= NOISE_K * nz[i]).any() else 0
            for a in range(len(STEPS))
        ]
        any_quad = False
        for a in range(len(STEPS)):
            da = np.maximum(D[i, a, lo[a] :], 1e-3)
            la_lags = dist[a, lo[a] :]
            if len(la_lags) >= 2:
                sl = np.diff(np.log(da)) / np.diff(np.log(la_lags))
                if (sl >= SLOPE_X).any():
                    any_quad = True
        c = np.array([_crossover(D[i, a], dist[a], lo[a]) for a in range(len(STEPS))])
        la, lc, u, res = _fit(c, A)
        if res > FIT_TOL:  # the four crossovers do not follow one ellipse: one is spurious, the tile is not trusted
            why[i] = 'misfit'
            continue
        # Drop stationary knife edges and straight lines:
        # A straight 1D edge has subpixel transverse crossover (lc <= 1.05 working px) and minimal longitudinal lag
        # (la <= 2.2 working px). Discrete quantization between lag 1 and lag 2 creates a spurious 1-px excess.
        if lc <= 1.05 and la <= 2.2:
            why[i] = 'line'
            continue
        # Structure tensor coherence: 1D straight lines have rank-1 gradient coherence (C > 0.85) with subpixel
        # transverse width (lc <= 1.20) or lack of quadratic growth (any_quad is False for C > 0.70).
        tile_arr = S[i]
        tgx = 0.5 * (tile_arr[:, 2:] - tile_arr[:, :-2])
        tgy = 0.5 * (tile_arr[2:, :] - tile_arr[:-2, :])
        tgx = tgx[1:-1, :]
        tgy = tgy[:, 1:-1]
        jxx = float(np.mean(tgx * tgx))
        jyy = float(np.mean(tgy * tgy))
        jxy = float(np.mean(tgx * tgy))
        diff = np.sqrt(max(0.0, (jxx - jyy) ** 2 + 4.0 * jxy * jxy))
        tr = jxx + jyy
        coherence = diff / max(tr, 1e-6)
        if coherence > 0.85 and lc <= 1.20:
            why[i] = 'line'
            continue
        if coherence > 0.70 and not any_quad:
            why[i] = 'line'
            continue
        Ix.append(i)
        Cs.append(c)
        La.append(la)
        Lc.append(lc)
        Us.append(u)
    out['tiles'] = len(La)
    if len(La) >= MIN_TILES:
        La, Lc, Us = np.array(La), np.array(Lc), np.array(Us)
        M = motion_of(La, Lc)
        o = np.argsort(M)
        i = o[min(len(o) - 1, int(np.ceil(TOP_Q * len(o))) - 1)]
        med = int(i)
        out['blur_px'] = float(CAL[scale] * M[i] * scale)
        out['blur_dir'] = float(Us[i])
        out['blur_lvl'] = level(out['blur_px'])
        out['blur_la'] = float(La[i] * scale)
        out['blur_lc'] = float(np.median(Lc) * scale)
        out['tile_la'], out['tile_lc'], out['tile_u'] = La.tolist(), Lc.tolist(), Us.tolist()
        out['tile_c'] = np.array(Cs).tolist()
    elif La:
        La, Lc, Us = np.array(La), np.array(Lc), np.array(Us)
        M = motion_of(La, Lc)
        out['tile_la'], out['tile_lc'], out['tile_u'] = La.tolist(), Lc.tolist(), Us.tolist()
        out['tile_c'] = np.array(Cs).tolist()
    if detail:
        det = []
        for i in range(n):
            a, b = int(ty[i]), int(tx[i])
            d = dict(
                rect=[(ox0 + b * t) * scale, (oy0 + a * t) * scale, t * scale, t * scale], status=why.get(i, 'kept')
            )
            if i in Ix:
                j = Ix.index(i)
                d.update(
                    len=float(CAL[scale] * M[j] * scale),
                    la=float(La[j] * scale),
                    lc=float(Lc[j] * scale),
                    dir=float(Us[j]),
                    median=j == med,
                )
            det.append(d)
        det += [
            dict(rect=[(ox0 + b * t) * scale, (oy0 + a * t) * scale, t * scale, t * scale], status='cap')
            for a, b in capped
        ]
        out['detail'] = det
        out['grid'] = int(ny * nx)
        out['edge_poor'] = int(ny * nx - n - len(capped))
    out['ms'] = 1e3 * (time.perf_counter() - t0)
    return out


def tile_for(w, h):
    """tile side for a region of w x h px (at the working scale): a third of its short side, between TILE_MIN and TILE,
    a multiple of 8. A small AF box so gets tiles of its own size instead of none"""
    return int(min(TILE, max(TILE_MIN, min(w, h) // 3)) // 8 * 8)


def max_px(tile):
    """the longest smear length in full-res px that a tile of this side (full-res px) still reads: the median reading
    of synthetic line-PSF smears (tilecal.py) stops rising there, so a reading at or above it means "at least"."""
    xs, ys = zip(*MAX_PX)
    return float(np.interp(tile, xs, ys))


STATUS_NAMES = ('kept', 'flat', 'misfit', 'line')  # sharp_blur_tile.status


def native_params():
    """the sharp_blur_params of this module's constants (the library holds none of its own)"""
    p = cppbox.SharpBlurParams()
    p.n_ks = len(KS)
    for i, k in enumerate(KS):
        p.ks[i] = k
    p.lag_full, p.tile_min, p.tile_max, p.work_max, p.pad = LAG_FULL, TILE_MIN, TILE, WORK_MAX, PAD
    p.edge_min_floor, p.edge_min, p.min_tiles, p.max_tiles = EDGE_MIN_FLOOR, EDGE_MIN, MIN_TILES, MAX_TILES
    p.slope_x, p.gate_g, p.noise_k, p.d_min, p.fit_tol, p.top_q = SLOPE_X, GATE_G, NOISE_K, D_MIN, FIT_TOL, TOP_Q
    for i, sc in enumerate((1, 2, 4)):
        p.cal[i] = CAL[sc]
    return p


def _rate_native(g, mask, detail, min_frac):
    """rate_region on the library: the same dict as rate() returns, or None when the library lacks the export or fails
    (the caller uses the numpy code). Values equal the numpy ones to float rounding (the library sums rows in float and
    the rows in double)"""
    t0 = time.perf_counter()
    if g.dtype != np.uint8:
        g = np.asarray(g, np.float32)
    r = cppbox.blur_region(g, mask, min_frac, native_params())
    if r is None:
        return None
    nan = float('nan')
    sc, t = r.scale, r.tile // r.scale
    out = dict(
        blur_px=r.blur_px,
        blur_dir=r.blur_dir,
        blur_lvl='',
        blur_la=r.blur_la,
        blur_lc=r.blur_lc,
        tiles=r.tiles,
        tile=r.tile,
        scale=sc,
        tile_la=[],
        tile_lc=[],
        tile_u=[],
    )
    kept = [r.cand[i] for i in range(r.n_cand) if r.cand[i].status == 0]
    if kept:
        out['tile_la'] = [c.la for c in kept]
        out['tile_lc'] = [c.lc for c in kept]
        out['tile_u'] = [c.u for c in kept]
        out['tile_c'] = [list(c.c) for c in kept]
    if r.tiles >= MIN_TILES:
        out['blur_lvl'] = level(out['blur_px'])
    if detail and r.n_cand:
        det = []
        j = 0
        for i in range(r.n_cand):
            c = r.cand[i]
            d = dict(
                rect=[(r.ox0 + c.tx * t) * sc, (r.oy0 + c.ty * t) * sc, t * sc, t * sc], status=STATUS_NAMES[c.status]
            )
            if c.status == 0:
                d.update(
                    len=float(CAL[sc] * max(c.la - c.lc, 0.0) * sc),
                    la=float(c.la * sc),
                    lc=float(c.lc * sc),
                    dir=float(c.u),
                    median=i == r.median,
                )
                j += 1
            det.append(d)
        for i in range(min(r.n_capped, cppbox.BLUR_MAX_CAPPED)):
            a, b = r.capped[i][0], r.capped[i][1]
            det.append(dict(rect=[(r.ox0 + b * t) * sc, (r.oy0 + a * t) * sc, t * sc, t * sc], status='cap'))
        out['detail'] = det
        out['grid'] = r.grid
        out['edge_poor'] = r.edge_poor
    out['ms'] = 1e3 * (time.perf_counter() - t0)
    return out


def rate_region(g, detail=False, mask=None, min_frac=MIN_FRAC):
    """rate() on a full-resolution grey region g (a box, or a box with its ring): binned to the working scale (work_scale:
    the longest side at most WORK_MAX px, so the cost does not grow with the region), tile from tile_for. mask: bool array
    of the subject on g's grid (None: no mask, the edge gate keeps the tiles of plain background out); it is binned the same
    way (a binned cell is set when most of its pixels are). min_frac: see rate -> rate()'s dict (detail: see rate).
    native_blur: the whole call runs in libsharp (sharp_blur_region) when it has it"""
    if native_blur and cppbox.has_blur is not None:
        r = _rate_native(g, mask, detail, min_frac)
        if r is not None:
            return r
    s = work_scale(g.shape[1], g.shape[0])
    gb = bin_to(g.astype(np.float32), s)
    mb = None if mask is None else bin_to(np.asarray(mask, np.float32), s) > 0.5
    return rate(gb, mb, s, tile=tile_for(gb.shape[1], gb.shape[0]), detail=detail, min_frac=min_frac)


def rate_crop(crop, box, ring=True, detail=False):
    """the Blur Meter of a frame from the full-resolution grey crop the default pass decodes around the frame's box
    (the box plus its ring margin), box (x0, y0, x1, y1) the box in crop pixels. The box is rated first; a box that
    gives fewer than MIN_TILES tiles (a small one: an eye box) is rated again with its ring, the whole crop, when
    that gives more -> rate()'s dict, 'region' 'box' or 'ring'. Nothing is decoded here. detail=True: rate()'s 'detail' rects
    are in crop pixels and 'origin' is the rated region's origin there"""
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    r = rate_region(crop[max(0, y0) : y1, max(0, x0) : x1], detail)
    r['region'] = 'box'
    r['origin'] = (max(0, x0), max(0, y0))
    if ring and r['tiles'] < MIN_TILES and crop.shape[0] * crop.shape[1] > (x1 - x0) * (y1 - y0):
        r2 = rate_region(crop, detail)
        if r2['tiles'] > r['tiles']:
            r2['ms'] += r['ms']
            r2['region'] = 'ring'
            r2['origin'] = (0, 0)
            return r2
        r['ms'] += r2['ms']
    return r


SMEAR_PX = 30.0  # px: the smear rule's threshold (merged.motion_smear: blur_px >= 30 caps the level); the meter is skipped below it


def fast_cols(exp_s):
    """the frame-row columns of a frame the Blur Meter skips, or None when it must rate: an exposure so short that the image
    cannot move SMEAR_PX in it (exp_s x V_MAX < SMEAR_PX, faster than 1/1000 s) can never reach the smear rule, since row_cols
    caps blur_px at exp_s x V_MAX. The skipped row has no length and no level (blur_px NaN, blur_lvl '', blur_tiles 0) and
    blur_cap, the longest smear the exposure allows"""
    try:
        cap = float(exp_s) * V_MAX
    except (TypeError, ValueError):
        return None
    if not (cap > 0 and cap < SMEAR_PX):
        return None
    nan = float('nan')
    return dict(
        blur_px=nan,
        blur_dir=nan,
        blur_lvl='',
        blur_la=nan,
        blur_lc=nan,
        blur_tiles=0,
        blur_max=nan,
        blur_region='',
        blur_meas=nan,
        blur_cap=round(cap, 1),
    )


def row_cols(r, exp_s=None):
    """the frame-row columns of a rate() result r: blur_px, blur_dir, blur_lvl, blur_la, blur_lc (the page's and the CSV's
    names; px rounded to 0.1, the level '' when nothing was rated) and blur_tiles, the number of tiles rated. exp_s is the
    exposure time in s: blur_meas is the measured length, blur_cap = exp_s x V_MAX the longest smear the exposure allows
    (NaN without an exposure), and blur_px is the smaller of the two, with blur_lvl taken from it."""
    out = {
        k: (round(r[k], 1) if isinstance(r[k], float) else r[k])
        for k in ('blur_px', 'blur_dir', 'blur_lvl', 'blur_la', 'blur_lc')
    }
    out['blur_tiles'] = r['tiles']
    out['blur_max'] = round(max_px(r['tile']), 0) if r['tiles'] else float('nan')
    out['blur_region'] = r.get('region', '') if r['tiles'] else ''
    try:
        cap = float(exp_s) * V_MAX
    except (TypeError, ValueError):
        cap = float('nan')
    if not cap > 0:
        cap = float('nan')
    meas = out['blur_px']
    out['blur_meas'] = meas
    out['blur_cap'] = round(cap, 1) if np.isfinite(cap) else cap
    if np.isfinite(meas) and np.isfinite(cap) and meas > cap:
        out['blur_px'] = round(cap, 1)
        out['blur_lvl'] = level(cap)
    return out
