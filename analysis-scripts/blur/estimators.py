# SPDX-License-Identifier: GPL-3.0-or-later
"""THROWAWAY research code (motion-blur rating spike). Candidate estimators of the motion-blur length of the subject
in one frame. Input: grey crop g (uint8, full resolution), subject mask m (bool, same shape; all False = no mask,
the whole crop is used). Every estimator returns a dict with L (blur length, full-resolution px), th (direction of
the blur, deg, 0 = image x, 90 = image y pointing down, in [0, 180)), plus extras. Direction of an edge's gradient
is the direction the blur acts along when the edge is smeared by motion.

E1 edge_ellipse: per tile, the width (local range / |gradient|) of the strong edges per gradient orientation;
   a linear smear of length L along u widens an edge with unit normal n to w^2 = w0^2 + L^2 (n.u)^2, so a
   least-squares fit of w^2 over the orientation gives L, u and the intrinsic width w0 (defocus, isotropic, goes
   into w0 and not into L). Tiles on a pyramid level where the widths fit the range window.
E2 sfunc_ratio: per tile, the ratio of the increment variance along the best direction to the orthogonal one over
   the lag; it crosses a level at the smear length. Failed on sparse content and noise (kept as a record, unused).
E2b slope_cross: per tile, the lag where the log-log slope of the increment variance falls through 1.5 in four
   directions, fitted like E1. The runtime Blur Meter (field/blurmeter.py) is this estimator, tiled and bounded
   (est 'bm' below runs it). 'e2g' is its global (all tiles pooled) fit.
E3 physical: subject displacement between the neighbour frames x exposure / frame interval, in e3_physical.py.
"""

import numpy as np

from field import sharp

NB = 12  # orientation bins over 180 deg
RANGE_FLOOR = 6.0  # grey levels of local range at an edge (JPEG grey, 0..255); dark subjects have little contrast
TOP_BIN = 0.3  # share of the strongest gradients kept per orientation bin
MIN_BIN = 30  # edge pixels a bin needs
TILE = 160  # tile side, full-res px
MIN_FRAC = 0.2  # share of a tile that must lie in the region
W_MAX = 8.0  # widest edge (level px) trusted on a pyramid level (range window 21)
W_LO = 4.0  # on coarser levels: narrowest edge (level px) taken; narrower ones belong to a finer level


def _bin2(a):
    h, w = a.shape[0] // 2 * 2, a.shape[1] // 2 * 2
    a = a[:h, :w]
    return 0.25 * (a[0::2, 0::2] + a[1::2, 0::2] + a[0::2, 1::2] + a[1::2, 1::2])


def _grads(y):
    gx = np.zeros_like(y)
    gy = np.zeros_like(y)
    gx[:, 1:-1] = 0.5 * (y[:, 2:] - y[:, :-2])
    gy[1:-1, :] = 0.5 * (y[2:, :] - y[:-2, :])
    return gx, gy


def _dilate(m, r):
    """binary dilation by a (2r+1) square, separable, via cumulative sums"""
    if r <= 0:
        return m
    k = 2 * r + 1
    a = np.pad(m.astype(np.int32), ((r, r), (r, r)))
    c = a.cumsum(1)
    c = np.pad(c, ((0, 0), (1, 0)))
    a = c[:, k:] - c[:, :-k]
    c = a.cumsum(0)
    c = np.pad(c, ((1, 0), (0, 0)))
    a = c[k:] - c[:-k]
    return a > 0


def fit_ellipse(ph, w, n):
    """w^2 = a + b cos 2 phi + c sin 2 phi over orientation bins -> (L, th_deg, w0, ok)"""
    ok = np.isfinite(w) & (n >= MIN_BIN)
    if ok.sum() < 4:
        return np.nan, np.nan, np.nan, False
    p, ww, nn = ph[ok], w[ok] ** 2, np.sqrt(n[ok])
    cs = (nn * np.cos(2 * p)).sum() ** 2 + (nn * np.sin(2 * p)).sum() ** 2
    if np.sqrt(cs) / nn.sum() > 0.85:  # orientations too concentrated: the cos 2 phi fit is ill-posed
        return np.nan, np.nan, np.nan, False
    A = np.stack([np.ones_like(p), np.cos(2 * p), np.sin(2 * p)], 1) * nn[:, None]
    sol = np.linalg.lstsq(A, ww * nn, rcond=None)[0]
    R = np.hypot(sol[1], sol[2])
    L = np.sqrt(max(2 * R, 0))
    th = (np.degrees(0.5 * np.arctan2(sol[2], sol[1]))) % 180
    w0 = np.sqrt(max(sol[0] - R, 0))
    return float(L), float(th), float(w0), True


GMIN = 1.5  # smallest gradient (grey levels per px) of an edge pixel: below it the width is noise


def _smooth121(y):
    p = np.pad(y, 1, mode='edge')
    y = 0.25 * (p[:-2, 1:-1] + 2 * p[1:-1, 1:-1] + p[2:, 1:-1])
    p = np.pad(y, 1, mode='edge')
    return 0.25 * (p[1:-1, :-2] + 2 * p[1:-1, 1:-1] + p[1:-1, 2:])


def collect_edges(y, region, scales=(1, 2, 4, 8, 16)):
    """edge pixels over a pyramid: thinned along the gradient (NMS), range >= RANGE_FLOOR, gradient >= GMIN.
    Level s keeps the edges whose width, in that level's pixels, lies in (W_LO, W_MAX] (level 1: up to W_MAX), so each
    edge is measured once, on the level whose range window fits it. Returns arrays cy, cx, phi (gradient orientation
    mod pi), w (full-resolution px), strength."""
    out = []
    ys = np.asarray(y, np.float32)
    for k, s in enumerate(scales):
        if k:
            ys = _bin2(ys)
        if min(ys.shape) < 32:
            break
        z = _smooth121(ys)
        gx, gy = _grads(z)
        gm = np.hypot(gx, gy)
        rng = sharp._local_range_np(ys)
        # NMS along the gradient direction, 4 quantised directions
        ph = np.arctan2(gy, gx) % np.pi
        q = (np.round(ph / (np.pi / 4)).astype(int)) % 4
        nms = np.ones(gm.shape, bool)
        P = np.pad(gm, 1)
        sh = {0: ((0, 1), (0, -1)), 1: ((1, 1), (-1, -1)), 2: ((1, 0), (-1, 0)), 3: ((1, -1), (-1, 1))}
        for d, ((a1, b1), (a2, b2)) in sh.items():
            n1 = np.roll(np.roll(P, -a1, 0), -b1, 1)[1:-1, 1:-1]
            n2 = np.roll(np.roll(P, -a2, 0), -b2, 1)[1:-1, 1:-1]
            nms &= (q != d) | ((gm >= n1) & (gm >= n2))
        reg = region[::s, ::s][: gm.shape[0], : gm.shape[1]]
        w = rng / np.maximum(gm, 1e-6)
        lo = 0.0 if k == 0 else W_LO
        sel = nms & reg & (rng >= RANGE_FLOOR) & (gm >= GMIN) & (w > lo) & (w <= W_MAX)
        sel[:3, :] = sel[-3:, :] = False
        sel[:, :3] = sel[:, -3:] = False
        cy, cx = np.nonzero(sel)
        out.append((cy * s, cx * s, ph[sel], w[sel] * s, gm[sel]))
    return [np.concatenate([o[i] for o in out]) for i in range(5)]


def edge_ellipse(g, m, tile=TILE, return_tiles=False):
    """E1. -> dict(L_med, th_med, L_p90, th_p90, w0, n_tiles); tiles = list of (cy, cx, L, th, w0, n)"""
    y = np.asarray(g, np.float32)
    H, Wd = y.shape
    region = _dilate(m, 8) if m.any() else np.ones_like(m, bool)
    cy, cx, ph, wd, gm = collect_edges(y, region)
    pc = (np.arange(NB) + 0.5) * np.pi / NB
    b = np.minimum((ph / (np.pi / NB)).astype(int), NB - 1)
    tiles = []
    for ty in range(0, H - tile // 2, tile):
        for tx in range(0, Wd - tile // 2, tile):
            y1, x1 = min(H, ty + tile), min(Wd, tx + tile)
            if region[ty:y1, tx:x1].mean() < MIN_FRAC:
                continue
            s = (cy >= ty) & (cy < y1) & (cx >= tx) & (cx < x1)
            if s.sum() < 4 * MIN_BIN:
                continue
            Wt = np.full(NB, np.nan)
            Nt = np.zeros(NB, int)
            for j in range(NB):
                t = s & (b == j)
                Nt[j] = int(t.sum())
                if Nt[j] >= MIN_BIN:
                    Wt[j] = float(np.median(wd[t]))
            L, th, w0, ok = fit_ellipse(pc, Wt, Nt)
            if ok:
                tiles.append((ty + (y1 - ty) / 2, tx + (x1 - tx) / 2, L, th, w0, int(Nt.sum())))
    out = dict(n_tiles=len(tiles), L_med=np.nan, th_med=np.nan, L_p90=np.nan, th_p90=np.nan, w0=np.nan)
    if tiles:
        T = np.array(tiles)
        L, th, w = T[:, 2], T[:, 3], T[:, 5]
        o = np.argsort(L)
        out['L_med'] = float(np.median(L))
        i90 = o[min(len(o) - 1, int(np.ceil(0.9 * len(o))) - 1)]
        out['L_p90'] = float(L[i90])
        out['th_p90'] = float(th[i90])
        sel = L >= np.median(L)
        z = (w[sel] * np.exp(2j * np.radians(th[sel]))).sum()
        out['th_med'] = float(np.degrees(np.angle(z)) / 2 % 180)
        out['w0'] = float(np.median(T[:, 4]))
    if return_tiles:
        out['tiles'] = tiles
    return out


# ---------------------------------------------------------------------------------------------------------------
# E2 structure-function ratio. D_u(d) = mean (I(x + d u) - I(x))^2 is the increment variance along direction u at lag
# d. A smear of length L along u makes D_u(d) grow like (d / L)^2 up to d ~ L while the orthogonal direction keeps
# growing at the scene's own rate, so r(d) = D_u(d) / D_perp(d) rises from ~0 to 1 over d ~ L. L = the lag where r
# crosses R_CROSS (calibrated on synthetic line-PSF blur, see the notes); u = the direction with the smallest D at
# lags around the crossing. Isotropic defocus gives r ~ 1 for every direction: L ~ 0. No edge extraction, so wide
# blur (tens of px) works where the edge-width window saturates.
NDIR = 4  # directions over 180 deg: 0, 45, 90, 135 (integer pixel steps, no interpolation)
STEPS = ((1, 0), (1, 1), (0, 1), (-1, 1))  # (dx, dy) of one step per direction
KS = np.array([1, 2, 3, 4, 5, 6, 8, 10, 12, 16, 20, 24, 32, 40, 48, 64])  # lags in steps (all above 8 are even)
LAGS = KS.astype(float)  # axis-direction lag in px; diagonal directions are sqrt(2) longer (DIST)
DIST = np.array([KS * np.hypot(*st) for st in STEPS])  # full-resolution px, per direction and lag
R_CROSS = 0.5  # ratio level that defines L
TILE2 = 192  # tile side for E2, full-res px
D_MIN = 16.0  # tile skipped when the orthogonal increment variance at lag 4 is below this (flat sky), grey^2


def _shift_diff2(y, dy, dx):
    """squared increment image y(x + (dx, dy)) - y(x) with the wrapped margin left to the caller"""
    return (np.roll(y, (-dy, -dx), (0, 1)) - y) ** 2


def _tile_sums(a, tile):
    H, W = a.shape
    h, w = H // tile * tile, W // tile * tile
    return a[:h, :w].reshape(h // tile, tile, w // tile, tile).sum((1, 3))


def tile_noise(y, wgt, tile=TILE2):
    """per-tile noise floor of the lag-1 increment variance (2 sigma^2): lower quartile of the squared 1-step
    differences of pixels inside the weight region, over the Gaussian-noise value of that quartile (0.1015)"""
    H, W = y.shape
    h, w = H // tile * tile, W // tile * tile
    dx = np.zeros_like(y)
    dx[:, :-1] = (y[:, 1:] - y[:, :-1]) ** 2
    d = dx
    d = np.where(wgt > 0, d, np.nan)[:h, :w]
    t = d.reshape(h // tile, tile, w // tile, tile).transpose(0, 2, 1, 3).reshape(h // tile, w // tile, -1)
    with np.errstate(all='ignore'):
        q = np.nanpercentile(t, 25, axis=2)
    return np.nan_to_num(q / 0.1015)


def sfunc_tiles(y, wgt, tile=TILE2):
    """D[t_y, t_x, dir, lag] (grey^2), weight[t_y, t_x] (pixel count) of the increment variance per tile. y float32
    full-res grey, wgt float32 pixel weights (region). Lags above 8 steps run on the 2x binned image."""
    M = int(KS.max() * 1.5) + 1
    wm = wgt.copy()
    wm[:M, :] = 0
    wm[-M:, :] = 0
    wm[:, :M] = 0
    wm[:, -M:] = 0
    y2 = _bin2(y)
    wm2 = _bin2(wm)
    wt = _tile_sums(wm, tile)
    out = None
    for ia, (sx, sy) in enumerate(STEPS):
        for il, k in enumerate(KS):
            if k <= 8:
                yy, ww, kk, t = y, wm, k, tile
            else:
                yy, ww, kk, t = y2, wm2, k // 2, tile // 2
            D = _tile_sums(_shift_diff2(yy, sy * kk, sx * kk) * ww, t) / np.maximum(_tile_sums(ww, t), 1e-6)
            if out is None:
                out = np.zeros(D.shape + (NDIR, len(KS)), np.float32)
            out[..., ia, il] = D
    return out, wt, DIST, tile_noise(y, wgt, tile)


def _cross(r, lags):
    """lag where the rising ratio curve r first reaches R_CROSS, linear on log lag; <= first lag: scaled"""
    idx = np.nonzero(r >= R_CROSS)[0]
    if len(idx) == 0:
        return float(lags[-1])
    k = idx[0]
    if k == 0:
        return float(lags[0] * R_CROSS / max(r[0], 1e-3))
    f = (R_CROSS - r[k - 1]) / max(r[k] - r[k - 1], 1e-6)
    return float(np.exp(np.log(lags[k - 1]) + f * (np.log(lags[k]) - np.log(lags[k - 1]))))


def sfunc_ratio(g, m, tile=TILE2):
    """E2 -> dict(L_med, th_med, L_p90, th_p90, n_tiles, tiles=[(cy,cx,L,th)])"""
    y = np.asarray(g, np.float32)
    region = _dilate(m, 8) if m.any() else np.ones_like(m, bool)
    D, wt, dist, nz = sfunc_tiles(y, region.astype(np.float32), tile)
    angs = np.arange(NDIR) * 180.0 / NDIR
    tiles = []
    for ty in range(D.shape[0]):
        for tx in range(D.shape[1]):
            if wt[ty, tx] < MIN_FRAC * tile * tile:
                continue
            d = D[ty, tx]  # (dir, lag)
            # blur direction: smallest summed log-D over the mid lags
            mid = slice(3, 9)
            sc = np.log(d[:, mid] + 1.0).sum(1)
            i = int(np.argmin(sc))
            ip = (i + NDIR // 2) % NDIR
            if d[ip, 3] < D_MIN:
                continue
            r = d[i] / np.maximum(d[ip], 1e-6)
            # monotone envelope so that texture ripples do not cross early
            r = np.maximum.accumulate(np.minimum(r, 1.5))
            L = _cross(r, LAGS)
            tiles.append((ty * tile + tile / 2, tx * tile + tile / 2, L, float(angs[i])))
    out = dict(n_tiles=len(tiles), L_med=np.nan, th_med=np.nan, L_p90=np.nan, th_p90=np.nan, tiles=tiles)
    if tiles:
        T = np.array(tiles)
        L, th = T[:, 2], T[:, 3]
        o = np.argsort(L)
        out['L_med'] = float(np.median(L))
        i90 = o[min(len(o) - 1, int(np.ceil(0.9 * len(o))) - 1)]
        out['L_p90'] = float(L[i90])
        out['th_p90'] = float(th[i90])
        sel = L >= np.median(L)
        z = np.exp(2j * np.radians(th[sel])).sum()
        out['th_med'] = float(np.degrees(np.angle(z)) / 2 % 180)
    return out


# ---------------------------------------------------------------------------------------------------------------
# E2b slope crossover. Along a direction in which the image is smooth over c px, the increment variance grows like d^2
# (log-log slope 2) for lags d < c and like d (edge-dominated, slope 1) beyond. A sharp scene has slope ~1 from lag 1,
# so c ~ 1; natural anisotropy (a single edge) changes the level of D, not its slope. c(theta)^2 = w0^2 + L^2 cos^2(
# theta - theta_u) for a smear L along theta_u over a defocus w0, so the six directions give L, theta_u, w0 by the same
# least-squares fit as E1.
SLOPE_X = 1.5  # log-log slope that marks the end of the smooth range


def _crossover(d, lags):
    """lag of the first downward crossing of SLOPE_X by the log-log slope of d(lag); lags[0] when the curve starts
    below it"""
    d = np.maximum(d, 1e-3)
    s = np.diff(np.log(d)) / np.diff(np.log(lags))
    if s[0] < SLOPE_X:
        return float(lags[0])
    k = int(np.argmax(s < SLOPE_X)) if (s < SLOPE_X).any() else len(s)
    if k >= len(s):
        return float(lags[-1])
    # interpolate the slope between mid-lags of segment k-1 and k
    m0, m1 = np.sqrt(lags[k - 1] * lags[k]), np.sqrt(lags[k] * lags[k + 1])
    f = (s[k - 1] - SLOPE_X) / max(s[k - 1] - s[k], 1e-6)
    return float(np.exp(np.log(m0) + f * (np.log(m1) - np.log(m0))))


EDGE_MIN = 150  # NMS edge pixels (all pyramid levels) a tile needs to be rated: smooth shading is not blur


def slope_cross(g, m, tile=TILE2, edge_min=EDGE_MIN):
    """E2b -> dict(L_med, th_med, L_p90, th_p90, w0, n_tiles, tiles=[(cy,cx,L,th,w0)])"""
    y = np.asarray(g, np.float32)
    region = _dilate(m, 8) if m.any() else np.ones_like(m, bool)
    D, wt, dist, nz = sfunc_tiles(y, region.astype(np.float32), tile)
    D = np.maximum(D - nz[:, :, None, None], 0.0)
    th = np.arange(NDIR) * np.pi / NDIR
    A = np.stack([np.ones(NDIR), np.cos(2 * th), np.sin(2 * th)], 1)
    if edge_min:
        cy, cx, _, _, _ = collect_edges(y, region)
        ne = np.zeros(D.shape[:2])
        iy, ix = np.minimum(cy // tile, D.shape[0] - 1), np.minimum(cx // tile, D.shape[1] - 1)
        np.add.at(ne, (iy, ix), 1)
        wt = np.where(ne >= edge_min, wt, 0)
    tiles = []
    for ty in range(D.shape[0]):
        for tx in range(D.shape[1]):
            if wt[ty, tx] < MIN_FRAC * tile * tile:
                continue
            d = D[ty, tx]
            if d[:, 3].max() < D_MIN:  # lag 4 steps
                continue
            c = np.array([_crossover(d[i], DIST[i]) for i in range(NDIR)])
            sol = np.linalg.lstsq(A, c**2, rcond=None)[0]
            R = np.hypot(sol[1], sol[2])
            L = np.sqrt(max(2 * R, 0))
            tu = np.degrees(0.5 * np.arctan2(sol[2], sol[1])) % 180
            tiles.append(
                (ty * tile + tile / 2, tx * tile + tile / 2, float(L), float(tu), float(np.sqrt(max(sol[0] - R, 0))))
            )
    out = dict(
        n_tiles=len(tiles),
        L_med=np.nan,
        th_med=np.nan,
        L_p90=np.nan,
        th_p90=np.nan,
        w0=np.nan,
        tiles=tiles,
        L_glob=np.nan,
        th_glob=np.nan,
    )
    ww = wt.copy()
    ww[wt < MIN_FRAC * tile * tile] = 0
    if ww.sum() > 0:
        Dg = (D * ww[:, :, None, None]).sum((0, 1)) / ww.sum()
        c = np.array([_crossover(Dg[i], DIST[i]) for i in range(NDIR)])
        sol = np.linalg.lstsq(A, c**2, rcond=None)[0]
        R = np.hypot(sol[1], sol[2])
        out['L_glob'] = float(np.sqrt(max(2 * R, 0)))
        out['th_glob'] = float(np.degrees(0.5 * np.arctan2(sol[2], sol[1])) % 180)
    if tiles:
        T = np.array(tiles)
        L, tt = T[:, 2], T[:, 3]
        o = np.argsort(L)
        out['L_med'] = float(np.median(L))
        i90 = o[min(len(o) - 1, int(np.ceil(0.9 * len(o))) - 1)]
        out['L_p90'] = float(L[i90])
        out['th_p90'] = float(tt[i90])
        sel = L >= np.median(L)
        out['th_med'] = float(np.degrees(np.angle(np.exp(2j * np.radians(tt[sel])).sum())) / 2 % 180)
        out['w0'] = float(np.median(T[:, 4]))
    return out


def run(name, g, m):
    """uniform wrapper for the strip and table scripts -> dict(L, th, L_hi, ms)"""
    import time

    t0 = time.perf_counter()
    if name == 'e1':
        r = edge_ellipse(g, m)
        o = dict(L=r['L_med'], th=r['th_med'], L_hi=r['L_p90'], th_hi=r['th_p90'])
    elif name == 'e2':
        r = sfunc_ratio(g, m)
        o = dict(L=r['L_med'], th=r['th_med'], L_hi=r['L_p90'], th_hi=r['th_p90'])
    elif name == 'e2g':
        r = slope_cross(g, m)
        o = dict(L=r['L_glob'], th=r['th_glob'], L_hi=r['L_p90'], th_hi=r['th_p90'])
    elif name == 'e2b':
        r = slope_cross(g, m)
        o = dict(L=r['L_med'], th=r['th_med'], L_hi=r['L_p90'], th_hi=r['th_p90'])
    elif name == 'bm':  # the runtime Blur Meter (field/blurmeter.py), calibrated px
        from field import blurmeter

        sc = blurmeter.work_scale(g.shape[1], g.shape[0])
        mb = blurmeter.bin_to(m.astype(np.float32), sc) > 0.5 if m.any() else None
        r = blurmeter.rate(blurmeter.bin_to(g.astype(np.float32), sc), mb, sc)
        o = dict(L=r['blur_px'], th=r['blur_dir'], L_hi=r['blur_la'], th_hi=r['blur_dir'])
        o['lvl'], o['la'], o['lc'], o['tiles'] = r['blur_lvl'], r['blur_la'], r['blur_lc'], r['tiles']
    else:
        raise ValueError(name)
    o['ms'] = (time.perf_counter() - t0) * 1e3
    return o
