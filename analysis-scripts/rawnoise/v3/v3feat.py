# THROWAWAY spike code (RAW scorer v3, 2026-10-06). Not runtime: nothing under field/, the viewer or sharplib imports it.
# Numpy only.
"""New RAW-only window features of the v3 spike: signal level, flatness and an edge-width measure.

All three take the planes of a prepared window (rawdetail_v2.split: black subtracted, float32) and the noise model
var = a * mean + b of the frame (a: pooled or frame gain in DN per unit, b1 / b2: Dark Strip variances of the two
green planes). Plane pixels are green-plane pixels (one per 2 sensor px); widths are reported in sensor px.

Signal level  median DN above black of the green planes of the window (sig_dn), the same divided by the frame gain a
              (sig_el, an electron-count proxy: the shot-noise variance of a signal of m DN is a * m), log2 of both.

Flatness      share of 32 x 32 plane-pixel cells (64 sensor px) of the green planes in which the two green planes carry
              no common high-band energy. Per cell: each plane minus its 3 x 3 local mean (a high-pass), then the
              cross product mean C = mean(h1 * h2). The planes have independent noise, so E[C] is the signal energy
              only and no noise model is needed. z = C / sqrt(E1 * E2 / (N / 2)) with Ei = mean(hi^2), N cell pixels
              (the 3 x 3 high-pass makes neighbours correlated: effective N / 2). A cell is flat when z < 3 (no
              detectable high-band signal: sky, a blurred background). flat_share = flat cells / all cells. flatmid_share is
              the same statistic on the mid band (3 x 3 local mean minus 9 x 9 local mean).

Edge measure  (new, prototype) the strongest edges of the window and how wide they are, measured against the noise.
              g = (G1 + G2) / 2 (the noise sd of g at a pixel is sqrt((a * m + (b1 + b2) / 2) / 2), m the 5 x 5 local
              mean). Smooth with a Gaussian of sd 1 plane px, central-difference gradient; candidates are pixels
              with |grad| >= EDGE_K * sd_unit * sigma(m) (sd_unit: gradient sd of unit white noise through the same
              operators, exact), non-maximum suppressed along the gradient direction. Greedy by normalised gradient
              |grad| / sigma, at least EDGE_SPACING plane px apart, the top EDGE_TOP are profiled: a 7-line average
              (tangent +-3 px) of g along the gradient normal over +-EDGE_HALF plane px in 0.5 px steps. Plateaus
              = mean of the profile at 5.5-8 px each side; contrast C = high - low plateau; the 10-90 % width is
              measured on the running maximum of the normalised profile (linear interpolation between samples). An edge
              counts for the width statistics when C >= EDGE_MIN_CNR * sigma(mid level) (contrast-to-noise per
              pixel) and both crossings lie inside the profile. Ideas reused from the older e_rG_* features: none found
              in the repository (the code of those columns is not under analysis-scripts); this is written fresh.
"""

import math

import numpy as np

CELL = 32  # flatness cell, plane px
FLAT_Z = 3.0  # cell flat when its cross-plane high-band z is below this
EDGE_SIGMA = 1.0  # pre-smoothing sd, plane px
EDGE_K = 6.0  # gradient threshold in sd of the noise gradient
EDGE_SPACING = 6.0  # plane px between profiled edges
EDGE_TOP = 30  # edges profiled
EDGE_HALF = 8.0  # profile half-length, plane px
EDGE_STEP = 0.5  # profile step, plane px
EDGE_TANGENT = 3  # profile averaged over +-this many lines
EDGE_MIN_CNR = 4.0  # contrast over per-pixel noise needed to measure a width (profile sd is 0.38 sigma after 7 lines)
EDGE_PLATEAU = 5.5  # plateau starts this far from the edge, plane px
EDGE_NAN = dict(
    ed_n_cand=0, ed_n_fit=0, ed_w_med=np.nan, ed_w_q25=np.nan, ed_cnr_med=np.nan, ed_gmax=np.nan, ed_noise_ratio=np.nan
)


# ---- helpers ------------------------------------------------------------------------------------------------------
def _box(x, k):
    """k x k moving average (k odd) with edge replication"""
    r = k // 2
    p = np.pad(x, r, mode='edge')
    c = np.cumsum(np.cumsum(p, 0, dtype=np.float64), 1, dtype=np.float64)
    c = np.pad(c, ((1, 0), (1, 0)))
    H, W = x.shape
    s = c[k : k + H, k : k + W] - c[:H, k : k + W] - c[k : k + H, :W] + c[:H, :W]
    return (s / (k * k)).astype(np.float32)


def _gauss_kernel(s):
    r = int(math.ceil(3 * s))
    t = np.arange(-r, r + 1, dtype=np.float64)
    k = np.exp(-0.5 * (t / s) ** 2)
    return k / k.sum()


def _sep(x, ky, kx):
    """separable correlation with edge replication"""
    ry, rx = len(ky) // 2, len(kx) // 2
    p = np.pad(x.astype(np.float32), ((ry, ry), (rx, rx)), mode='edge')
    H, W = x.shape
    t = np.zeros((H + 2 * ry, W), np.float32)
    for i, w in enumerate(kx):
        t += np.float32(w) * p[:, i : i + W]
    out = np.zeros((H, W), np.float32)
    for i, w in enumerate(ky):
        out += np.float32(w) * t[i : i + H]
    return out


def _bilinear(img, y, x):
    """bilinear sample of img at float coordinates (arrays); coordinates must be inside"""
    y0 = np.floor(y).astype(int)
    x0 = np.floor(x).astype(int)
    y0 = np.clip(y0, 0, img.shape[0] - 2)
    x0 = np.clip(x0, 0, img.shape[1] - 2)
    fy, fx = y - y0, x - x0
    return (
        img[y0, x0] * (1 - fy) * (1 - fx)
        + img[y0, x0 + 1] * (1 - fy) * fx
        + img[y0 + 1, x0] * fy * (1 - fx)
        + img[y0 + 1, x0 + 1] * fy * fx
    )


# ---- signal level -------------------------------------------------------------------------------------------------
def signal_level(g1, g2, a):
    """median DN above black of the window's green planes, the same over the gain a, and their log2 -> dict"""
    med = float(np.median(np.concatenate([g1.ravel(), g2.ravel()])))
    el = med / a if a and np.isfinite(a) and a > 0 else float('nan')
    return dict(
        sig_dn=med,
        sig_el=el,
        sig_log2_dn=math.log2(max(med, 1.0)),
        sig_log2_el=math.log2(max(el, 1e-3)) if np.isfinite(el) else float('nan'),
    )


# ---- flatness -----------------------------------------------------------------------------------------------------
def flatness(g1, g2, want_z=False):
    """share of CELL x CELL plane-pixel cells with no common G1 / G2 high-band energy (see the module header) -> dict"""
    h1 = g1 - _box(g1, 3)
    h2 = g2 - _box(g2, 3)
    H, W = h1.shape
    ny, nx = H // CELL, W // CELL
    if ny < 1 or nx < 1:
        return dict(flat_share=float('nan'), flatmid_share=float('nan'), flat_cells=0)
    sl = (slice(0, ny * CELL), slice(0, nx * CELL))

    def cm(x):
        return x[sl].reshape(ny, CELL, nx, CELL).mean((1, 3), dtype=np.float64)

    C = cm(h1 * h2)
    E1, E2 = cm(h1 * h1), cm(h2 * h2)
    z = C / np.sqrt(np.maximum(E1 * E2, 1e-30) / (CELL * CELL / 2.0))
    # mid band (3 x 3 local mean minus 9 x 9 local mean), same statistic: featureless (sky) is flat in both bands,
    # a blurred but textured region is flat in the high band only
    m1 = _box(g1, 3) - _box(g1, 9)
    m2 = _box(g2, 3) - _box(g2, 9)
    Cm = cm(m1 * m2)
    zm = Cm / np.sqrt(np.maximum(cm(m1 * m1) * cm(m2 * m2), 1e-30) / (CELL * CELL / 2.0))
    out = dict(flat_share=float((z < FLAT_Z).mean()), flatmid_share=float((zm < FLAT_Z).mean()), flat_cells=int(z.size))
    if want_z:
        out['_z'], out['_zm'] = z, zm
    return out


# ---- edge measure -------------------------------------------------------------------------------------------------
_UNIT = {}


def _unit_sd():
    """gradient sd of unit white noise through the Gaussian + central difference operators"""
    if 'sd' not in _UNIT:
        gk = _gauss_kernel(EDGE_SIGMA)
        k = np.convolve(gk, [0.5, 0.0, -0.5], mode='full')
        _UNIT['sd'] = float(math.sqrt((k**2).sum() * (gk**2).sum()))
    return _UNIT['sd']


def edge_measure(g1, g2, a, b1, b2, top=EDGE_TOP, want_edges=False, want_mask=False):
    """edge widths of the strongest edges of the window against the noise -> dict (see the module header);
    want_edges adds 'edges': list of dict(y, x, ny, nx, w, cnr) in plane px for the overlay"""
    g = ((g1 + g2) * 0.5).astype(np.float32)
    H, W = g.shape
    out = dict(EDGE_NAN)
    if H < 24 or W < 24 or not (a and np.isfinite(a) and a > 0):
        return out
    m = np.maximum(_box(g, 5), 0.0)
    sig = np.sqrt((a * m + 0.5 * (b1 + b2)) * 0.5).astype(np.float32)
    gk = _gauss_kernel(EDGE_SIGMA)
    sm = _sep(g, gk, gk)
    gx = np.zeros_like(sm)
    gy = np.zeros_like(sm)
    gx[:, 1:-1] = 0.5 * (sm[:, 2:] - sm[:, :-2])
    gy[1:-1, :] = 0.5 * (sm[2:, :] - sm[:-2, :])
    mag = np.hypot(gx, gy)
    nm = mag / (_unit_sd() * sig)  # gradient in noise sd
    # empirical check of the model: robust sd of gx over all pixels against the model
    emp = (
        float(np.median(np.abs(gx[2:-2, 2:-2])) / 0.6745 / np.median(_unit_sd() * sig[2:-2, 2:-2]))
        if H > 6 and W > 6
        else float('nan')
    )
    out['ed_noise_ratio'] = emp
    out['ed_gmax'] = float(nm[8:-8, 8:-8].max()) if H > 17 and W > 17 else float('nan')
    # non-maximum suppression along the gradient
    th = np.arctan2(gy, gx)
    oy = np.rint(np.sin(th)).astype(int)
    ox = np.rint(np.cos(th)).astype(int)
    yy, xx = np.mgrid[0:H, 0:W]
    ya, xa = np.clip(yy + oy, 0, H - 1), np.clip(xx + ox, 0, W - 1)
    yb, xb = np.clip(yy - oy, 0, H - 1), np.clip(xx - ox, 0, W - 1)
    ok = (nm >= EDGE_K) & (mag >= mag[ya, xa]) & (mag >= mag[yb, xb])
    # keep the profile inside: EDGE_HALF + 1 from the border
    bdr = int(EDGE_HALF) + 2
    ok[:bdr] = ok[-bdr:] = False
    ok[:, :bdr] = ok[:, -bdr:] = False
    if want_mask:
        out['_ridge'] = ok
    cy, cx = np.nonzero(ok)
    if len(cy) == 0:
        return out
    order = np.argsort(-nm[cy, cx])[:600]
    cy, cx = cy[order], cx[order]
    keep = []
    for i in range(len(cy)):
        if all((cy[i] - cy[j]) ** 2 + (cx[i] - cx[j]) ** 2 >= EDGE_SPACING**2 for j in keep):
            keep.append(i)
    out['ed_n_cand'] = len(keep)
    keep = keep[:top]
    t = np.arange(-EDGE_HALF, EDGE_HALF + 1e-9, EDGE_STEP)
    s = np.arange(-EDGE_TANGENT, EDGE_TANGENT + 1)
    widths, cnrs, edges = [], [], []
    for i in keep:
        y0, x0 = float(cy[i]), float(cx[i])
        nyv, nxv = gy[cy[i], cx[i]], gx[cy[i], cx[i]]
        nrm = math.hypot(nyv, nxv)
        ny_, nx_ = nyv / nrm, nxv / nrm
        ty_, tx_ = -nx_, ny_
        Y = y0 + s[:, None] * ty_ + t[None, :] * ny_
        X = x0 + s[:, None] * tx_ + t[None, :] * nx_
        if Y.min() < 0 or X.min() < 0 or Y.max() > H - 1 or X.max() > W - 1:
            continue
        P = _bilinear(g, Y, X).mean(0)
        lo = P[t <= -EDGE_PLATEAU].mean()
        hi = P[t >= EDGE_PLATEAU].mean()
        C = hi - lo
        sm_mid = float(math.sqrt(max(0.5 * (a * max(0.5 * (hi + lo), 0.0) + 0.5 * (b1 + b2)), 1e-12)))
        cnr = abs(C) / sm_mid
        if cnr < EDGE_MIN_CNR:
            continue
        p = np.maximum.accumulate((P - lo) / C)  # 0 on the low plateau, 1 on the high one
        a10, a90 = np.argmax(p >= 0.1), np.argmax(p >= 0.9)
        if p[a10] < 0.1 or p[a90] < 0.9 or a10 == 0 or a90 == 0:
            continue

        def cross(j, lev):
            return t[j - 1] + (lev - p[j - 1]) / max(p[j] - p[j - 1], 1e-9) * (t[j] - t[j - 1])

        w = cross(a90, 0.9) - cross(a10, 0.1)
        if not np.isfinite(w) or w <= 0:
            continue
        widths.append(2.0 * w)  # sensor px
        cnrs.append(cnr)
        edges.append(dict(y=y0, x=x0, ny=ny_, nx=nx_, w=2.0 * w, cnr=cnr))
    out['ed_n_fit'] = len(widths)
    if widths:
        out['ed_w_med'] = float(np.median(widths))
        out['ed_w_q25'] = float(np.percentile(widths, 25))
        out['ed_cnr_med'] = float(np.median(cnrs))
    if want_edges:
        out['edges'] = edges
    return out


def window_features(win, ph, origin, black, obv, a_frame, a_pool, want_edges=False):
    """the new columns of one window: signal level (with the frame gain), flatness and the edge measure (with the pooled
    gain a_pool, as v2 does) -> flat dict"""
    import rawdetail_v2 as R

    offs = R.plane_offsets(ph, origin)
    pl, _ = R.split(win, offs, black)
    g1, g2 = pl[1], pl[2]
    out = {}
    out.update(signal_level(g1, g2, a_frame))
    out.update(flatness(g1, g2))
    out.update(
        edge_measure(
            g1, g2, a_pool if a_pool and np.isfinite(a_pool) else a_frame, obv[1], obv[2], want_edges=want_edges
        )
    )
    return out
