# SPDX-License-Identifier: GPL-3.0-or-later
"""RAW Edge Width: the blur of the edges inside the AF window, read from the two green planes of the mosaic.

An edge's width is a property of the scene and the optics, not of the noise: the two green planes (G1, G2) see the
same scene at half a pixel's distance with independent noise, so the cross products of their gradients at three
scales (SF 0.6, SM 1.5, SC 3.0 half px) hold only signal. The ratio of the energies at the three scales gives the
Gaussian-equivalent blur sigma s of the edge in sensor px. Four steps:

  1 mask     per plane gradient z (Gaussian derivative, scale SD) against the noise model var = a m + b (a the frame's
             own shot slope, b the Dark Strip read variance of the plane); the lowest threshold of T_GRID at which the
             opposed-direction count (the false-confirmation estimate) is at most FDR_MAX of the aligned count; the
             confirmed core is where both planes pass it and the gradients agree within 30 degrees; the band is the
             core dilated by BAND half px. State none (fewer than MIN_CORE core px, no threshold passes), texture (the
             core takes more than MAX_CORE_SHARE of the zone) or edge
  2 energy   cross-gradient products between G1 and G2 at the three scales, summed over the band per 16 x 16 block
  3 solve    L1 = ln(E_f / E_m) goes through a table of noise-free steps (the same pipeline on synthetic steps) to s; the
             second ratio L2 = ln(E_m / E_c) gives the exponent p of the edge profile (0.5 to 2), which corrects L1; the
             energies must fall in the order E_f > E_m > E_c > 0, else the state is lowsnr
  4 jackknife  leave one block out gives the standard error of log2 s; x_E = minus the posterior mean of log2 s under
             the prior N(MU0, TAU0^2) (empirical Bayes on the 854 graded frames), so a sharper edge scores higher

The saturation rule leaves out every pixel within 3 SC of a sample at or above (white - black) - 3 sqrt(a m + b) (m =
white - black) in any plane. Every camera quantity comes from the frame: the black levels, the white level, the shot
slope a (Frame Noise, field/framenoise.py), the plane read variances b (Dark Strip) and the plane positions of the
mosaic (rawfeat_cpp.plane_offsets). A change of a constant, the table or a rule bumps af_field.CACHE_V (the reading is
stored in the frame's row, field/rawgate.py). The constants are those of the prototype of the spike
(analysis-scripts/rawnoise/edgewidth/ew.py, notes/2026-10-10-raw-edge-width-spike.md); `read_numpy` gives the same numbers.
Units: half-res px (one Bayer-plane sample = 2 sensor px) unless stated; DN above black. numpy only.

`read` runs the C++ port (sharp_raw_mosaic_edge_width of libsharp, include/sharp/rawedge.h) when the library has it and
falls back to `read_numpy`, the reference, otherwise or when the library rejects the window. The two agree to float
rounding (the library sums in numpy's order; only libm and hypot differ).
"""

import ctypes
import math

import numpy as np

from field import bordertaper, imgapi

SD = 1.5  # detection scale
BAND = 5  # dilation of the confirmed core for the measurement band
COS_MIN = 0.87  # direction agreement for confirmation (|angle| <= 30 deg)
T_GRID = (3.0, 3.25, 3.5, 4.0, 4.5, 5.0)  # per-plane z thresholds tried, lowest first
FDR_MAX = 0.05  # accepted share of false confirmations, estimated from the opposed count
MIN_CORE = 20  # minimum confirmed core pixels for a reading
MIN_BLOCKS = 4  # minimum 16 x 16 blocks holding band pixels (jackknife)
MAX_CORE_SHARE = 0.5  # core share of the zone above which the zone is texture, not edges
BLOCK = 16
SCALES = (0.6, 1.5, 3.0)  # SF, SM, SC, half px
P_MIN, P_MAX = 0.5, 2.0  # range of the edge-profile exponent
MU0, TAU0 = 0.36502371814827494, 0.6086496393668217  # prior of log2 s (sensor px): empirical Bayes on the 854 frames
SAT_K = 3.0  # saturation margin in noise sd
SAT_R = 3.0 * SCALES[2]  # exclusion radius around a saturated sample: 3 SC, half px
ZONE_MARGIN = 8  # half px (16 sensor px, the rating pass margin)
STRIP = 48  # rows per strip of the separable filter (cache size, not a result)
MIN_SE = 0.03  # floor of the jackknife standard error of log2 s
TILE_COVER = (
    0.5  # a 16 px block counts for a mask ROI when at least this share of its area lies in the mask (Target ROI)
)

# plane positions in G1-grid coordinates (half px), the geometry the step table was built with
OFFSET = {'R': (0.0, -0.5), 'G1': (0.0, 0.0), 'G2': (0.5, -0.5), 'B': (0.5, 0.0)}
NAMES = ('R', 'G1', 'G2', 'B')

# step table: sensor-px sigma of noise-free Gaussian steps (random angles and sub-pixel offsets, default RGGB geometry)
# against L1 = ln(E_f / E_m) of the same pipeline; computed by ew.calibration() of the spike and checked against it
# by analysis-scripts/rawnoise/calib/c6_edgewidth_port.py
S_GRID = np.array([0.4, 0.5, 0.6, 0.75, 0.9, 1.1, 1.35, 1.65, 2.0, 2.5, 3.0, 4.0, 5.0, 6.5, 8.0])
CAL_L1 = np.array(
    [
        0.8439883186260245, 0.807563287970031, 0.7927997646215539, 0.757422411173208, 0.7204958429751043,
        0.6601383607678337, 0.5897613167830831, 0.5109283478177804, 0.4308046721198957, 0.33947300540781167,
        0.2705224489218986, 0.17925335536458958, 0.12533926255817063, 0.07965668075587942, 0.05493071899040396,
    ]
)  # fmt: skip
_ORDER = np.argsort(CAL_L1)
_L1_SORTED, _LOGS_SORTED = CAL_L1[_ORDER], np.log(S_GRID[_ORDER])
_KERNELS = {}


def offsets_from_plane_offsets(offs):
    """plane_offsets (rows, cols per plane in R, G1, G2, B order, sensor px) -> dict of G1-grid offsets in half px"""
    r1, c1 = offs[1]
    return {nm: ((offs[q][0] - r1) / 2.0, (offs[q][1] - c1) / 2.0) for q, nm in enumerate(NAMES)}


def kernels(sigma, shift):
    """1-D Gaussian g and derivative-of-Gaussian d, sampled at tap positions t - shift, normalised so that sum g = 1 and
    the derivative of a unit ramp is 1; returns (taps, g, d). Cached by (sigma, shift)"""
    key = (sigma, shift)
    if key not in _KERNELS:
        r = int(math.ceil(4 * sigma)) + 1
        t = np.arange(-r, r + 1, dtype=float)
        x = t + shift  # displacement output - sample
        g = np.exp(-0.5 * (x / sigma) ** 2)
        g /= g.sum()
        d = -x * g
        d -= g * d.sum()
        d /= -np.sum(x * d)
        _KERNELS[key] = (t.astype(int), g, d)
    return _KERNELS[key]


def sep_filter(P, ky, kx):
    """separable correlation out(i, j) = sum_t sum_u ky[t] kx[u] P(i - t, j - u), reflect padding; ky, kx = (taps,
    weights)"""
    ty, wy = ky
    tx, wx = kx
    ry, rx = int(np.abs(ty).max()), int(np.abs(tx).max())
    Pp = np.pad(P, ((ry, ry), (rx, rx)), mode='reflect')
    H, W = P.shape
    # the taps are added in order into one accumulator (the same floating-point sums as sum() over the tap images, without
    # a temporary per tap), strip by strip so the buffers stay in the cache: the pass runs one worker per core, and the
    # whole-image form is limited by memory bandwidth
    out = np.empty((H, W))
    for i0 in range(0, H, STRIP):
        i1 = min(i0 + STRIP, H)
        tmp = np.multiply(Pp[ry - ty[0] + i0 : ry - ty[0] + i1, :], wy[0])
        buf = np.empty_like(tmp)
        for t, w in zip(ty[1:], wy[1:]):
            np.multiply(Pp[ry - t + i0 : ry - t + i1, :], w, out=buf)
            tmp += buf
        o = out[i0:i1]
        np.multiply(tmp[:, rx - tx[0] : rx - tx[0] + W], wx[0], out=o)
        buf = buf[:, :W]
        for u, w in zip(tx[1:], wx[1:]):
            np.multiply(tmp[:, rx - u : rx - u + W], w, out=buf)
            o += buf
    return out


def gradient(P, name, sigma, off=OFFSET):
    """Gaussian-derivative gradient (gy, gx) of plane `name` at the G1 grid points, DN per half px, and the white-noise
    gain of each component (sd of the output per unit input sd)"""
    oy, ox = off[name]
    ty, gy_, dy_ = kernels(sigma, -oy)
    tx, gx_, dx_ = kernels(sigma, -ox)
    gy = sep_filter(P, (ty, dy_), (tx, gx_))
    gx = sep_filter(P, (ty, gy_), (tx, dx_))
    gain_y = math.sqrt(np.sum(dy_**2) * np.sum(gx_**2))
    gain_x = math.sqrt(np.sum(gy_**2) * np.sum(dx_**2))
    return gy, gx, 0.5 * (gain_y + gain_x)


def smooth(P, name, sigma=2.0, off=OFFSET):
    """local mean of plane `name` at the G1 grid points"""
    oy, ox = off[name]
    ty, gy_, _ = kernels(sigma, -oy)
    tx, gx_, _ = kernels(sigma, -ox)
    return sep_filter(P, (ty, gy_), (tx, gx_))


def dilate(mask, r):
    """disk dilation (di^2 + dj^2 <= r^2), no wrap-around, separable per row offset: a window sum per row width"""
    H, W = mask.shape
    m = mask.astype(np.int32)
    out = np.zeros((H, W), bool)
    cache = {}
    for di in range(-int(r), int(r) + 1):
        w = int(math.floor(math.sqrt(max(r * r - di * di, 0.0)) + 1e-9))
        if w not in cache:
            c = np.zeros((H, W + 2 * w + 1), np.int32)
            c[:, w + 1 : w + 1 + W] = np.cumsum(m, axis=1)
            c[:, w + 1 + W :] = c[:, w + W : w + W + 1]
            cache[w] = c[:, 2 * w + 1 : 2 * w + 1 + W] - c[:, 0:W] > 0  # any set pixel in [j - w, j + w]
        h = cache[w]
        if di >= 0:
            out[di:] |= h[: H - di]
        else:
            out[:di] |= h[-di:]
    return out


def sat_mask(planes, white_minus_black, a, b):
    """zone exclusion: True within SAT_R half px of a sample at or above (white - black) - 3 sqrt(a m + b), m = white -
    black, in any plane. white_minus_black, b: dict per plane"""
    sat = np.zeros(planes['G1'].shape, bool)
    for nm in NAMES:
        full = float(white_minus_black[nm])
        sat |= planes[nm] >= full - SAT_K * math.sqrt(a * full + b[nm])
    return dilate(sat, SAT_R) if sat.any() else sat


def block_cover(mask, share=TILE_COVER):
    """the pixels of the 16 px blocks (BLOCK, the jackknife blocks) that the bool image mask covers by at least `share` of their
    area -> bool image of mask's shape. A block cut by the image edge is judged by its own area"""
    H, W = mask.shape
    out = np.zeros((H, W), bool)
    for i0 in range(0, H, BLOCK):
        for j0 in range(0, W, BLOCK):
            if mask[i0 : i0 + BLOCK, j0 : j0 + BLOCK].mean() >= share:
                out[i0 : i0 + BLOCK, j0 : j0 + BLOCK] = True
    return out


def edge_mask(planes, a, b, off=OFFSET, excl=None, mask=None):
    """the confirmed edge core and its band (bool images), the state and the counts: dict(core, band, t, n_core, n_op,
    fdr, state ('none', 'texture', 'edge'), share (core share of the zone), zone_px, and grad: the detection-scale gradients of G1 and G2, g1y, g1x, g2y, g2x, for
    cross_energy_maps). excl: bool image of the pixels left
    out of the zone (saturation rule). The zone is the window less ZONE_MARGIN half px on every side. mask: bool image
    (the planes' shape) of a mask ROI, or None: the zone is also cut to the mask, and the confirmed core and its band keep
    only the 16 px blocks the mask covers by TILE_COVER, so every pixel and every jackknife block the reading uses lies in
    the ROI (the counts, the share and the state follow the cut core)"""
    G1, G2 = planes['G1'], planes['G2']
    g1y, g1x, k = gradient(G1, 'G1', SD, off)
    g2y, g2x, _ = gradient(G2, 'G2', SD, off)
    m_for_1 = np.maximum(smooth(G2, 'G2', off=off), 0.0)
    m_for_2 = np.maximum(smooth(G1, 'G1', off=off), 0.0)
    h1, h2 = np.hypot(g1y, g1x), np.hypot(g2y, g2x)
    z1 = h1 / (np.sqrt(a * m_for_1 + b['G1']) * k)
    z2 = h2 / (np.sqrt(a * m_for_2 + b['G2']) * k)
    cos = (g1y * g2y + g1x * g2x) / np.maximum(h1 * h2, 1e-12)
    zone = np.zeros(G1.shape, bool)
    zone[ZONE_MARGIN:-ZONE_MARGIN, ZONE_MARGIN:-ZONE_MARGIN] = True
    taper = None
    if bordertaper.ON:  # Border Taper (experimental, off by default): the detection z leans to the zone centre
        taper = np.zeros(G1.shape)
        taper[ZONE_MARGIN:-ZONE_MARGIN, ZONE_MARGIN:-ZONE_MARGIN] = bordertaper.weights_2d(
            G1.shape[0] - 2 * ZONE_MARGIN, G1.shape[1] - 2 * ZONE_MARGIN
        )
        z1, z2 = z1 * taper, z2 * taper
    if excl is not None:
        zone &= ~excl
    if mask is not None:
        zone &= mask
    zpx = int(zone.sum())
    counts = []
    chosen = None
    for t in T_GRID:
        both = (z1 >= t) & (z2 >= t) & zone
        n_al = int(np.sum(both & (cos >= COS_MIN)))
        n_op = int(np.sum(both & (cos <= -COS_MIN)))
        counts.append((t, n_al, n_op))
        if chosen is None and n_al >= 1 and n_op / max(n_al, 1) <= FDR_MAX:
            chosen = (t, n_al, n_op, n_op / max(n_al, 1))
    if chosen is None:
        t, n_al, n_op = counts[-1]
        return dict(
            core=None, band=None, t=None, n_core=0, n_op=n_op, fdr=n_op / max(n_al, 1), state='none', share=0.0,
            zone_px=zpx, grad=(g1y, g1x, g2y, g2x), taper=taper,
        )  # fmt: skip
    t, n_al, n_op, fdr = chosen
    core = (z1 >= t) & (z2 >= t) & (cos >= COS_MIN) & zone
    if mask is not None:  # the blocks the ROI covers by less than TILE_COVER give no pixel
        core &= block_cover(mask)
        n_al = int(core.sum())
    share = n_al / max(zpx, 1)
    if n_al < MIN_CORE:
        state, band = 'none', None
    else:
        state = 'texture' if share > MAX_CORE_SHARE else 'edge'
        band = dilate(core, BAND) & zone
        if mask is not None:
            band &= block_cover(mask)
    return dict(
        core=core, band=band, t=t, n_core=n_al, n_op=n_op, fdr=fdr, state=state, share=share, zone_px=zpx,
        grad=(g1y, g1x, g2y, g2x), taper=taper,
    )  # fmt: skip


def cross_energy_maps(planes, off=OFFSET, band=None, grad=None):
    """per-pixel cross-gradient products between G1 and G2 at each scale (independent noise: the product holds signal
    only). band: bool image; when given, the maps are computed only on its bounding box grown by the widest kernel (the
    values inside the band are the same, the rest is zero) -- the band sums read nothing else. grad: the
    detection-scale gradients of edge_mask (SD is one of SCALES); that scale's map is formed from them, not recomputed"""
    G1, G2 = planes['G1'], planes['G2']
    box = None
    if band is not None and band.any():
        r = int(math.ceil(4 * max(SCALES))) + 2  # kernel radius of the widest scale, plus one
        ii, jj = np.flatnonzero(band.any(axis=1)), np.flatnonzero(band.any(axis=0))
        H, W = band.shape
        box = (max(ii[0] - r, 0), min(ii[-1] + 1 + r, H), max(jj[0] - r, 0), min(jj[-1] + 1 + r, W))
        G1, G2 = G1[box[0] : box[1], box[2] : box[3]], G2[box[0] : box[1], box[2] : box[3]]
    maps = []
    for sig in SCALES:
        if grad is not None and sig == SD:
            ay, ax, by, bx = (g if box is None else g[box[0] : box[1], box[2] : box[3]] for g in grad)
        else:
            ay, ax, _ = gradient(G1, 'G1', sig, off)
            by, bx, _ = gradient(G2, 'G2', sig, off)
        m = ay * by + ax * bx
        if box is not None:
            full = np.zeros(band.shape)
            full[box[0] : box[1], box[2] : box[3]] = m
            m = full
        maps.append(m)
    return maps


def band_sums(maps, band, weight=None):
    """per-block sums of each scale's map over the band: array (n_blocks, n_scales), the blocks that hold band pixels. weight:
    None, or a float image of per-pixel weights (the Border Taper, edge_mask's taper) the sums then use"""
    H, W = band.shape
    rows = []
    for i0 in range(0, H, BLOCK):
        for j0 in range(0, W, BLOCK):
            m = band[i0 : i0 + BLOCK, j0 : j0 + BLOCK]
            if m.any():
                if weight is None:
                    rows.append([mp[i0 : i0 + BLOCK, j0 : j0 + BLOCK][m].sum() for mp in maps])
                else:
                    wb = weight[i0 : i0 + BLOCK, j0 : j0 + BLOCK][m]
                    rows.append([(mp[i0 : i0 + BLOCK, j0 : j0 + BLOCK][m] * wb).sum() for mp in maps])
    return np.array(rows).reshape(-1, len(maps))


def s_from_step_L1(L1):
    """sensor-px sigma of a step with this L1 (L1 falls as s grows), clipped to the table ends"""
    x = min(max(L1, _L1_SORTED[0]), _L1_SORTED[-1])
    return float(np.exp(np.interp(x, _L1_SORTED, _LOGS_SORTED)))


def solve(E):
    """(y = log2 s in sensor px, p) from the three energies; None unless E_f > E_m > E_c > 0"""
    Ef, Em, Ec = E
    if not (Ec > 0 and Em > Ec and Ef > Em):
        return None
    L1, L2 = math.log(Ef / Em), math.log(Em / Ec)
    sf, sm, sc = SCALES
    p = 0.5
    s = s_from_step_L1(L1)
    for _ in range(3):
        sh2 = (s / 2) ** 2  # half px
        p = min(max(L2 / math.log((sh2 + sc**2) / (sh2 + sm**2)), P_MIN), P_MAX)
        s = s_from_step_L1(L1 * 0.5 / p)
    return math.log2(s), p


def estimate_from_blocks(B):
    """(y, its block-jackknife se, p) of the block sums B; None when the energies are out of order (noise dominates)"""
    E = B.sum(axis=0)
    r = solve(E)
    if r is None:
        return None
    y, p = r
    nb = B.shape[0]
    loo = []
    for k in range(nb):
        rk = solve(E - B[k])
        loo.append(rk[0] if rk is not None else y)
    loo = np.array(loo)
    se = math.sqrt((nb - 1) / nb * np.sum((loo - loo.mean()) ** 2)) if nb > 1 else float('inf')
    return y, max(se, MIN_SE), p


def shrunk(y, se, mu0=MU0, tau0=TAU0):
    """posterior mean of y with the prior N(mu0, tau0^2)"""
    return (y / se**2 + mu0 / tau0**2) / (1 / se**2 + 1 / tau0**2)


def planes_of(win, ph, origin, black):
    """the four black-subtracted Bayer planes (dict R, G1, G2, B, equal shape) of a mosaic window and the plane offsets
    of the G1 grid. win: sensor window (rows, cols); ph: the phase (rawcrop.info()['ph']); origin: the window's (x, y) on
    the sensor; black: the black levels in plane order R, G1, G2, B"""
    from field import rawfeat_cpp

    win = np.asarray(win, dtype=float)
    offs = rawfeat_cpp.plane_offsets(ph, origin)
    H2, W2 = win.shape[0] // 2, win.shape[1] // 2
    planes = {
        nm: win[offs[q][0] : 2 * H2 : 2, offs[q][1] : 2 * W2 : 2][: H2 - 1, : W2 - 1] - float(black[q])
        for q, nm in enumerate(NAMES)
    }
    return planes, offsets_from_plane_offsets(offs)


def read_numpy(win, ph, origin, a, obv, black, white, mask=None):
    """the RAW Edge Width reading of a mosaic window: dict(x_E (the Fusion input, minus the shrunk log2 s; None for the
    states none and lowsnr), s_hat (sensor px, the unshrunk reading; None likewise), se (jackknife standard error of
    log2 s; None likewise), state ('none', 'texture', 'edge', 'lowsnr'), core (confirmed core px), share (core share of
    the zone), zone (zone px), sat (saturation-excluded px)). win: sensor window (rows, cols); ph, origin: as planes_of;
    a: the frame's shot slope (DN^2 per DN above black); obv: the read variances of the four planes (R, G1, G2, B, Dark
    Strip); black: the black levels in the same order; white: the white level. mask: bool image on the G1 grid of the
    window, (rows // 2, cols // 2), of a mask ROI (rawgate.plane_mask), or None: the reading is taken inside the mask only
    (edge_mask)"""
    planes, off = planes_of(win, ph, origin, black)
    if mask is not None:
        mask = np.asarray(mask, bool)[: planes['G1'].shape[0], : planes['G1'].shape[1]]
    bd = {nm: float(obv[q]) for q, nm in enumerate(NAMES)}
    wmb = {nm: float(white) - float(black[q]) for q, nm in enumerate(NAMES)}
    excl = sat_mask(planes, wmb, a, bd)
    mk = edge_mask(planes, a, bd, off, excl, mask)
    out = dict(
        x_E=None, s_hat=None, se=None, state=mk['state'], core=mk['n_core'], share=mk['share'], zone=mk['zone_px'],
        sat=int(excl.sum()),
    )  # fmt: skip
    if mk['state'] == 'none':
        return out
    B = band_sums(cross_energy_maps(planes, off, mk['band'], mk['grad']), mk['band'], mk.get('taper'))
    if B.shape[0] < MIN_BLOCKS:
        out['state'] = 'none'
        return out
    est = estimate_from_blocks(B)
    if est is None:
        out['state'] = 'lowsnr'
        return out
    y, se, _ = est
    out.update(x_E=-shrunk(y, se), s_hat=2.0**y, se=se)
    return out


class RawEdgeWidth(ctypes.Structure):
    """sharp_raw_edge_width of include/sharp/rawedge.h (SHARP_RAWEDGE_VERSION 1)"""

    _fields_ = [
        ('version', ctypes.c_int),
        ('state', ctypes.c_int),
        ('core', ctypes.c_int),
        ('zone_px', ctypes.c_int),
        ('sat_px', ctypes.c_int),
        ('blocks', ctypes.c_int),
        ('share', ctypes.c_double),
        ('x_e', ctypes.c_double),
        ('s_hat', ctypes.c_double),
        ('se', ctypes.c_double),
        ('p', ctypes.c_double),
        ('t', ctypes.c_double),
        ('total_ms', ctypes.c_double),
        ('reserved', ctypes.c_double * 4),
    ]


STRUCT_ID = 39  # SHARP_STRUCT_RAW_EDGE_WIDTH
STATES = ('none', 'texture', 'edge', 'lowsnr')  # SHARP_EDGE_* in order
_lib = None
_tried = False
reason = ''  # why the C++ path is off ('' when it is on)


def _load():
    """libsharp with the RAW Edge Width export, or None (reason says why); an older build of the same ABI still loads"""
    global _lib, _tried, reason
    if _tried:
        return _lib
    _tried = True
    try:
        from field import cppbox

        lib = cppbox.load()
    except Exception as e:  # noqa: BLE001 - any loader failure means: the numpy reference
        reason = f'libsharp load failed: {e}'
        return None
    if lib is None:
        reason = 'libsharp not available'
        return None
    if not hasattr(lib, 'sharp_raw_mosaic_edge_width'):
        reason = 'libsharp has no RAW Edge Width export (sharp_raw_mosaic_edge_width)'
        return None
    try:
        imgapi.check_struct(lib, 'sharp', STRUCT_ID, RawEdgeWidth)
        P, d4, d = ctypes.POINTER, ctypes.c_double * 4, ctypes.c_double
        lib.sharp_raw_mosaic_edge_width.restype = ctypes.c_int32
        lib.sharp_raw_mosaic_edge_width.argtypes = [P(imgapi.IcImage), ctypes.c_int32, d4, d4, d, d, P(RawEdgeWidth)]
    except (OSError, AttributeError, imgapi.ImgError) as e:
        reason = f'RAW Edge Width export unusable: {e}'
        return None
    _lib, reason = lib, ''
    return lib


def available():
    """the C++ path is in use (libsharp loaded with sharp_raw_mosaic_edge_width)"""
    return _load() is not None


def read_cpp(win, ph, origin, a, obv, black, white):
    """read() through the library; None when the library or the window does not take it (a mosaic that is not a 2-D uint16
    array, a window the library calls too small, an argument it rejects)"""
    lib = _load()
    if lib is None:
        return None
    from field import rawfeat_cpp

    v = rawfeat_cpp._u16_view(win)
    if v is None:
        return None
    arr, im = v
    d4 = ctypes.c_double * 4
    out = RawEdgeWidth()
    rc = lib.sharp_raw_mosaic_edge_width(
        ctypes.byref(im),
        rawfeat_cpp._cfa(ph, origin),
        d4(*(float(x) for x in black)),
        d4(*(float(x) for x in obv)),
        float(a),
        float(white),
        ctypes.byref(out),
    )
    if rc != 0:
        return None
    ok = out.state in (1, 2)
    return dict(
        x_E=out.x_e if ok else None,
        s_hat=out.s_hat if ok else None,
        se=out.se if ok else None,
        state=STATES[out.state],
        core=out.core,
        share=out.share,
        zone=out.zone_px,
        sat=out.sat_px,
    )


def read(win, ph, origin, a, obv, black, white, mask=None):
    """the RAW Edge Width reading (same arguments and result as read_numpy): the C++ port when the library has it, else
    the numpy reference. A mask ROI (mask, see read_numpy) is read by the numpy reference: the library has no masked
    export yet (the C++ port takes the whole window), and the two agree where both run"""
    if mask is not None or bordertaper.ON:  # the Border Taper (experimental) runs in the numpy reference only
        return read_numpy(win, ph, origin, a, obv, black, white, mask)
    r = read_cpp(win, ph, origin, a, obv, black, white)
    return r if r is not None else read_numpy(win, ph, origin, a, obv, black, white)
