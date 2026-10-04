# SPDX-License-Identifier: GPL-3.0-or-later
"""Blur Meter *(proposed)*: how much motion blur the subject of a frame has, as a length in full-resolution px, a
direction and a level (none / slight / visible / heavy), next to the AF band.

A linear smear of length L along a direction u makes the image smooth over about L px along u and only over the
lens and sensor blur w0 across it. Along a direction the variance of the pixel increments D(d) at lag d grows like d^2
(log-log slope 2) while d is inside the smooth range and like d (slope 1: the edges dominate) beyond it, so the lag c
where the slope falls through SLOPE_X marks the smooth length. c(theta)^2 = w0^2 + L^2 cos^2(theta - u) over four
directions (0, 45, 90, 135 deg, integer steps) is fitted by least squares: L from its cos 2 theta amplitude, u from
its phase. Natural anisotropy (one long edge) moves the level of D, not its slope, so it is not read as blur; a sharp
scene has c ~ 1 step in every direction, an isotropically defocused one a large c in every direction (cos 2 theta
amplitude 0, so L ~ 0).

The measure is made per tile of TILE px on the subject region (the mask, else the whole crop); a tile counts when it
lies in the region, holds EDGE_MIN pixels of strong gradient (smooth shading and sky have no edges and would read as
blur) and has a noise-subtracted increment variance above D_MIN. At most MAX_TILES tiles, the ones with most edge
pixels, are measured: that bounds the cost. The frame's value is the tile at the TOP_Q quantile of L: the subject's
blurred parts (a wing, a head) cover a few tiles only, and the body of a moving subject can be sharp when the camera
panned. Lags up to LAG_FULL steps are measured at full resolution (a binned image has a smooth range of its own that
would hide a short smear), longer ones on the 2x-binned tile.

Display only: nothing here changes an AF band or a focus value, and nothing is cached by this module."""

import time

import numpy as np

from . import subject_cpu, tjdec

TILE = 192  # tile side, full-res px
KS = (1, 2, 3, 4, 5, 6, 8, 10, 12, 16, 20, 24, 32, 40, 48, 64)  # lags in steps; above LAG_FULL on the binned tile
LAG_FULL = 8  # longest lag measured at full resolution
STEPS = ((1, 0), (1, 1), (0, 1), (-1, 1))  # (dx, dy) of one step per direction
SLOPE_X = 1.5  # log-log slope of D that marks the end of the smooth range
GATE_G = 4.0  # gradient (grey levels per px of the 2x-binned crop) of a strong edge pixel
EDGE_MIN = 150  # strong edge pixels a tile needs
D_MIN = 8.0  # grey^2: a tile whose largest noise-subtracted increment variance at lag 4 is below it is flat
MIN_FRAC = 0.2  # share of a tile that must lie in the region
MAX_TILES = 12  # tiles measured per frame
TOP_Q = 0.9  # tile quantile that is the frame's value
CAL = 2.3  # the crossover reads about 1/2.3 of the true smear length on synthetic line-PSF blur (notes)
LEVELS = ((8.0, 'none'), (20.0, 'slight'), (50.0, 'visible'))  # blur_px upper limits; heavy above the last
LEVEL_NAMES = ('none', 'slight', 'visible', 'heavy')
PAD = 8  # px by which the mask is dilated
CROP_PAD = 48  # margin around the subject box of the decoded crop, px
CROP_MAX = 1400  # longest side of the decoded crop (centred on the box), px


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


def _crossover(d, lags):
    """lag of the first downward crossing of SLOPE_X by the log-log slope of d(lag), linear between segment
    mid-lags; lags[0] when the curve starts below it, lags[-1] when it never crosses"""
    d = np.maximum(d, 1e-3)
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
    """(L, u deg) of c(theta)^2 = w0^2 + L^2 cos^2(theta - u) from the crossovers c of the four directions"""
    sol = np.linalg.lstsq(A, c**2, rcond=None)[0]
    R = np.hypot(sol[1], sol[2])
    return float(np.sqrt(max(2 * R, 0.0))), float(np.degrees(0.5 * np.arctan2(sol[2], sol[1])) % 180)


def _incr(S, Wt, ox, oy, t):
    """mean over each of the stacked tiles S (n, t, t) of the squared increment S(x + o) - S(x), weighted by Wt at x,
    over the pixels where both ends lie in the tile -> (n,)"""
    xa, xb = max(0, -ox), t - max(0, ox)
    ya, yb = max(0, -oy), t - max(0, oy)
    d = S[:, ya + oy : yb + oy, xa + ox : xb + ox] - S[:, ya:yb, xa:xb]
    w = Wt[:, ya:yb, xa:xb]
    return (d * d * w).sum((1, 2)) / np.maximum(w.sum((1, 2)), 1e-6)


def rate(gray, mask=None):
    """the blur of the subject in gray, the full-resolution grey crop around it (uint8 or float); mask: bool array of
    the subject on the same grid (None or empty: the whole crop). The region is the mask dilated by PAD px. Tiles
    that lie to MIN_FRAC in the region, hold EDGE_MIN strong edge pixels and are not flat are rated (module docstring).
    -> dict(blur_px, blur_dir, blur_lvl, raw_px, tiles, tile_L, tile_u, ms): blur_px the CAL-corrected length in
    full-res px at the TOP_Q quantile of the tiles' L (raw_px: before CAL), blur_dir its direction in deg (0 = along
    x, 90 = along y, y down; mod 180), blur_lvl the level, tiles how many were rated; NaN / NaN / '' when none was"""
    t0 = time.perf_counter()
    y = np.asarray(gray, np.float32)
    out = dict(
        blur_px=float('nan'), blur_dir=float('nan'), blur_lvl='', raw_px=float('nan'), tiles=0, tile_L=[], tile_u=[]
    )
    H, W = y.shape
    t = TILE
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
    ok = (wt >= MIN_FRAC * t * t) & (ne >= EDGE_MIN)
    if not ok.any():
        out['ms'] = 1e3 * (time.perf_counter() - t0)
        return out
    ty, tx = np.nonzero(ok)
    if len(ty) > MAX_TILES:
        keep = np.argsort(-ne[ty, tx], kind='stable')[:MAX_TILES]
        ty, tx = ty[keep], tx[keep]
    n = len(ty)
    S = np.stack([y[a * t : (a + 1) * t, b * t : (b + 1) * t] for a, b in zip(ty, tx)])
    Wt = np.stack([w[a * t : (a + 1) * t, b * t : (b + 1) * t] for a, b in zip(ty, tx)])
    Sb, Wb = _bin2(S), (_bin2(Wt) > 0.5).astype(np.float32)
    # noise floor of the lag-1 increment variance (2 sigma^2) per tile: lower quartile of the squared x-differences
    # inside the region over the Gaussian value of that quartile (0.1015)
    dx2 = np.where(Wt[:, :, :-1] > 0, (S[:, :, 1:] - S[:, :, :-1]) ** 2, np.nan).reshape(n, -1)
    with np.errstate(all='ignore'):
        nz = np.nan_to_num(np.nanpercentile(dx2, 25, axis=1) / 0.1015)
    D = np.zeros((n, len(STEPS), len(KS)), np.float32)
    for ia, (sx, sy) in enumerate(STEPS):
        for il, k in enumerate(KS):
            if k <= LAG_FULL:
                D[:, ia, il] = _incr(S, Wt, sx * k, sy * k, t)
            else:
                D[:, ia, il] = _incr(Sb, Wb, sx * k // 2, sy * k // 2, t // 2)
    D = np.maximum(D - nz[:, None, None], 0.0)
    th = np.arange(len(STEPS)) * np.pi / len(STEPS)
    A = np.stack([np.ones(len(STEPS)), np.cos(2 * th), np.sin(2 * th)], 1)
    dist = np.array([np.array(KS, float) * np.hypot(*st) for st in STEPS])  # px, per direction and lag
    i4 = KS.index(4)
    Ls, Us = [], []
    for i in range(n):
        if D[i, :, i4].max() < D_MIN:
            continue
        c = np.array([_crossover(D[i, a], dist[a]) for a in range(len(STEPS))])
        L, u = _fit(c, A)
        Ls.append(L)
        Us.append(u)
    out['tiles'] = len(Ls)
    if Ls:
        Ls, Us = np.array(Ls), np.array(Us)
        o = np.argsort(Ls)
        i = o[min(len(o) - 1, int(np.ceil(TOP_Q * len(o))) - 1)]
        out['raw_px'] = float(Ls[i])
        out['blur_px'] = float(CAL * Ls[i])
        out['blur_dir'] = float(Us[i])
        out['blur_lvl'] = level(out['blur_px'])
        out['tile_L'], out['tile_u'] = Ls.tolist(), Us.tolist()
    out['ms'] = 1e3 * (time.perf_counter() - t0)
    return out


def rate_subject(jpg, box, mask, W, H):
    """rate() on the subject of one frame: jpg the embedded JPEG, box the subject box (x0, y0, x1, y1) in JPEG px,
    mask its packed mask (subject_cpu.pack_mask string, '' or None: no mask, the whole crop counts), W and H the
    JPEG size. The grey crop is the box plus CROP_PAD px on every side, at most CROP_MAX px on a side, centred on the
    box, decoded at full resolution (only that region) -> rate()'s dict, with blur_px NaN when nothing was rated"""
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    X0, X1 = max(0, max(x0 - CROP_PAD, cx - CROP_MAX / 2)), min(W, min(x1 + CROP_PAD, cx + CROP_MAX / 2))
    Y0, Y1 = max(0, max(y0 - CROP_PAD, cy - CROP_MAX / 2)), min(H, min(y1 + CROP_PAD, cy + CROP_MAX / 2))
    R = (int(X0), int(Y0), int(np.ceil(X1)), int(np.ceil(Y1)))
    g = tjdec.decode_gray(jpg, R)
    m = np.zeros(g.shape, bool)
    up = subject_cpu.unpack_mask(mask) if mask else None
    if up is not None:
        mx0, my0, mx1, my1, mm = up
        ya, xa = my0 - R[1], mx0 - R[0]
        ys0, xs0 = max(0, ya), max(0, xa)
        ys1, xs1 = min(g.shape[0], ya + mm.shape[0]), min(g.shape[1], xa + mm.shape[1])
        if ys1 > ys0 and xs1 > xs0:
            m[ys0:ys1, xs0:xs1] = mm[ys0 - ya : ys1 - ya, xs0 - xa : xs1 - xa]
    return rate(g, m if m.any() else None)
