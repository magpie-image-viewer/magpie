# SPDX-License-Identifier: GPL-3.0-or-later
"""Absolute, noise-robust focus rating of the bird in the AF box (no burst reference).

Built on the user's own blind ratings of park1 frames (anchor rounds 1 and 2,
park1-work/anchor/): round 2 asked "is the bird inside the AF box in focus, any
part counts"; round 1 asked about the head. The old burst-relative es_rel failed
(a burst with nothing sharp still has a "100 %" frame), and the plain box es lost
power above ISO 3200. Two features survived cross-validation:

  tile75   edge steepness (|grad| / local range, as sharp.py) per 160 px tile of
           the box, at pixels whose gradient direction agrees with their
           neighbourhood (structure-tensor coherence >= 0.7: sensor noise has
           none) and local range >= 40; the 75th percentile over the tiles with
           >= 40 edge pixels. "Some part of the bird is crisp" without letting
           one lucky twig decide.
  hf_snr   log of the box's spectral power at 0.16-0.30 cycles/px over the
           white-noise power expected from the noise sigma (flattest blocks):
           fine detail that stands above the grain.

p_sharp = logistic(B0 + B_TILE * tile75 + B_HF * hf_snr + B_N * log2(fa_sn / SN_REF)),
fitted on 250 rated frames (park1-work/anchor/fit_focus_abs.py) with an ISO term, B_ISO * log2(ISO/1600);
since fa4e the term reads the box's measured JPEG noise sigma fa_sn (B_N, B0 mapped from the ISO fit
through the 839 study frames, not refitted; notes/eagle/2026-10-07-r5m2-constants.md, item 3), so it follows
the noise the frame has, not its ISO. The noise term
only recalibrates: grain lowers hf_snr even on sharp frames, so without it high-ISO
sharp frames sank into the middle levels (ranking is unchanged). Out-of-fold AUC
(sharp vs slight/soft/motion): 0.81 overall, 0.82 above ISO 3200 (plain es 0.74 /
0.72); round 2 alone above ISO 3200 0.91 (plain es 0.80).

Rating levels: sharp / likely / unsure; 'noedge' when no tile of the box
has enough crisp coherent edges (nothing in the box is sharp enough to measure:
usually defocus, sometimes featureless plumage; R52_6464-6467, a soft ISO 12800
head burst, land here); 'nodata' when the box is too small or the noise cannot be
estimated. Motion blur is not separated.

'wrongpart' (missed focus target): tile75 is decided by the crispest edges, so a
sharp grass blade or leaf in front of or behind a soft bird can push a frame into
sharp/likely (R52_6469: one crisp blade across a very soft head). outline_blur()
measures the blur of the box's MAJOR step edges (bird outline, markings) with a
fine/coarse gradient-ratio estimator: edge amplitude >= max(50, 8 sn) grey levels,
so correlated high-ISO noise cannot fake sharpness, and fine/coarse ratios above
what any step edge can give (thin lines, fine texture) are left out. A sharp or
likely frame whose major edges have a median blur sigma >= OB_SOFT px (from >= OB_MIN_N
edge points) becomes 'wrongpart'. On the 189 rated frames with p >= 0.5 this fired
on 5, all rated not sharp (4 soft, 1 motion); it also catches R52_6469, while
R52_6473-6479 read ~1.4 px (park1-work/cover/outline.py).

Subject context (fa3, fa4). The R5 II AF box lags a flying bird by 20-55 ms in clean
flight and 60-150 ms after twigs, so the box often sits on grass or background
just behind the bird while the bird itself is sharp, or on sharp grass beside a
soft bird. When the optional detector (field/subject.py: YOLO11-seg through
onnxruntime) finds the bird near the box, measure_subject() rates the bird's own
pixels: tiles and hf_snr inside the eroded mask, outline blur of the interior's
step edges (fa_s_ob) and of the bird's boundary against the background (fa_s_bb:
band points whose edge normal follows the mask normal). fa3's classify() applied
the user's rule "same subject, a zone some distance away in focus: pass":
fa_s_bb <= S_SHARP promotes the frame to 'likely' whatever the box shows, and a
sharp/likely box whose bird has fa_s_bb >= S_SOFT becomes 'wrongpart' unless the
box lies almost entirely on the bird (fa_s_cov >= S_COV: then the crisp box part
IS the bird). fa_s_bb beat the interior blur, its q25, the best outline cell,
the masked tile/hf logistic and the best zone on leave-one-burst-out accuracy.
fa4 (docs/viewer/FOCUS-MODEL.md, "Bird model (fa4)") replaces those thresholds with
one logistic, p_bird(), on the box p_sharp, the interior blur fa_s_ob25 and
boundary_fit(): erf step fits across the mask contour, normals from the smoothed
mask, clean-step gates (amplitude, r2), q25 of sigma (fa_s_bf25). p_bird decides the
level when the bird has >= OB_MIN_N boundary points (fa4c: not for a box without a measurement
that the bird mask does not cover, box_off_subject); a crisp box with p_bird < 0.5 is
'wrongpart'; when the detector ran and found no bird, a passing box is capped at
'unsure'. A missing box p or interior blur selects a submodel without it. Leave-one-burst-out
on 217 user ratings: accuracy 0.843, AUC 0.900 (fa3 0.742 / 0.782, box only 0.682 / 0.743).
Without the detector, a bird or a mask the level is the box-only level above.
"""

import numpy as np
from . import native, sharp, submeasure
from .cppmodel import WRONGPART

TILE, COH, FLOOR, MIN_EDGE_PX = 160, 0.7, 40, 40
HF_BAND = (0.16, 0.30)
# fitted by park1-work/anchor/fit_focus_abs.py (raw feature scale), the ISO term mapped to fa_sn (fa4e)
B0, B_TILE, B_HF, B_N = -6.1422, 19.9578, 0.6478, 0.6538
SN_REF = 2.6589  # fa_sn at which the noise term is 0: the median of the 247 ISO 1600 study frames
# (fa4d and before: B0 -6.2068, B_ISO 0.2835 * log2(ISO / 1600))
# out-of-fold share of frames the user rated sharp: >= 0.8: 89 % (85-96 % in every
# ISO band); 0.5-0.8: 68 %; 0.2-0.5: 40 %; < 0.2: 4 % (250 rated frames, both rounds)
# the soft level (p < 0.20) was dropped 2026-10-15: below the likely cut is unsure
LEVELS = ((0.80, 'sharp'), (0.50, 'likely'), (0.0, 'unsure'))
# major-edge blur: scales, amplitude floor, step-edge ratio cap, wrongpart threshold
OB_SF, OB_SC, OB_AMIN, OB_RSTEP = 2.0, 4.0, 50.0, 2.1
OB_SOFT, OB_MIN_N = 3.0, 50
# subject context (field/subject.py): best-zone cluster size (tiles per side), tiles it needs
ZONE, ZONE_MIN_TILES = 2, 3
HF_MASK_FILL = 0.9  # hf_snr on a mask: share of a 128 px tile that must be bird
MASK_ERODE, MASK_ERODE_REL = 8, 0.015  # bird interior: mask eroded by max(px, share of the bird's size)
OBZ_CELL, OBZ_MIN = 320, 30  # best outline cell on the bird: cell size (px), points it needs
BB_COS = 0.8  # boundary points: |cos| between edge normal and mask normal
# subject rule (fitted on 175 rated frames, leave-one-burst-out; analysis-scripts/focus_abs/refit.py):
# bird boundary blur >= S_SOFT px demotes a sharp/likely box to 'wrongpart' unless >= S_COV of the
# box lies on the bird; <= S_SHARP px promotes any other level except 'nodata' to 'likely'
S_SOFT, S_SHARP, S_COV = 1.7, 1.5, 0.9  # fa3 rule; kept for refit.py's comparison, classify no longer uses it
# fa4 boundary edge fit (boundary_fit): erf step templates, blur sigma grid (px) x centre offsets (px)
# along the mask normal, profile half length BF_L px, mask contour sampled every BF_Q px (at most
# BF_MAXN points); a point counts when its step is >= max(BF_AMIN, BF_ASN * noise sigma) grey levels
# and the erf explains >= BF_R2 of the profile's variance (clean step: bird against flat background)
BF_SIG = (0.5, 0.7, 0.9, 1.1, 1.3, 1.5, 1.75, 2.0, 2.3, 2.6, 3.0, 3.5, 4.0, 5.0, 6.5)
BF_CEN = tuple(np.arange(-4, 4.01, 0.5))
BF_L, BF_Q, BF_MAXN, BF_AMIN, BF_ASN, BF_R2, BF_MIN_N = 10, 2, 3000, 25.0, 5.0, 0.9, 20
# fa4 bird model (fa4b: refitted on 221 rated frames with a bird boundary, park1 + field0925;
# analysis-scripts/focus_abs/refit.py part 3): p_bird = logistic(b0 + b_box * logit(box p_sharp)
# + b_ob * fa_s_ob25 + b_edge * edge blur), the edge blur being the boundary edge fit fa_s_bf25, else
# (no edge fit) fa_s_bb. The box logit is clipped to +-6. A frame without a box p or without interior
# blur (fa_s_ob25 NaN: a dark or backlit bird with no interior detail) uses the submodel fitted
# without that input, not a filled-in value. Keys: (edge, has box p, has interior blur).
P_COEF = {
    ('bf', 1, 1): (4.8952, 0.6329, -1.9259, -2.0253),
    ('bf', 1, 0): (2.5558, 0.7576, 0.0000, -2.2656),
    ('bf', 0, 1): (5.9488, 0.0000, -2.3007, -2.1542),
    ('bf', 0, 0): (3.4262, 0.0000, 0.0000, -2.6334),
    ('bb', 1, 1): (5.0648, 0.6741, -1.9446, -1.6959),
    ('bb', 1, 0): (2.8088, 0.7790, 0.0000, -1.9595),
    ('bb', 0, 1): (5.9594, 0.0000, -2.3026, -1.7060),
    ('bb', 0, 0): (3.7004, 0.0000, 0.0000, -2.2572),
}
# AF box without a measurement of its own (level noedge / overnoise / nodata: no crisp edge, no box p) whose subject mask
# covers at most BOX_OFF_COV of it: the subject lies outside the box, so the subject stage does not rate the
# box (fa4c). Before, p_bird's no-box-p submodel gave such a box the level of a bird elsewhere in the frame.
BOX_OFF_COV = 0.0
# WRONGPART (field/cppmodel.py, MAGPIE_WRONGPART=1): the automatic 'wrongpart' level (the outline-blur rule OB_SOFT and the
# subject veto), off by default since 2026-10-10. Off, a box the rules would demote keeps the level of its p (the outline
# rule: the box p's level; the subject veto: the level of p_bird)
# bump when the coefficients or levels change (stored with the user's viewer ratings)
MODEL_V = 'fa4g' if WRONGPART else 'fa4h'
# fa4g / fa4h: three levels (sharp / likely / unsure; no soft level), the p unchanged (fa4e / fa4f before)
# fa4f: no automatic 'wrongpart' level (WRONGPART off, the default); the switch on keeps the tag fa4e, whose levels it reproduces
# fa4c: the subject stage skips an unmeasured AF box that lies off the subject
# fa4d: the box p of a cpp row (fa_p) carries the Diffraction Correction of its widths (field/diffraction.py); the
# python coefficients above are unchanged
# fa4e: p_sharp takes the box's noise sigma fa_sn instead of the ISO (B_N log2(fa_sn / SN_REF)); a missing fa_sn gives NaN


def box_off_subject(b, s_cov):
    """True when box level b carries no measurement (noedge / overnoise / nodata) and the subject mask covers at most
    BOX_OFF_COV of the AF box (s_cov: fa_s_cov or a source's cov); a missing s_cov (no mask) is False"""
    s_cov = _num(s_cov)
    return b in ('noedge', 'overnoise', 'nodata') and bool(np.isfinite(s_cov)) and s_cov <= BOX_OFF_COV


def _gkernel(s):
    r = max(1, int(np.ceil(3 * s)))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / s) ** 2)
    k /= k.sum()
    return k, r


def _gblur(a, s):
    """separable Gaussian, edge padding; float64 result (compiled kernel when field/native is
    built: same result bit for bit)"""
    if native.check():
        k, r = _gkernel(s)
        out = native.gblur(np.asarray(a), k, r)
        if out is not None:
            return out
    return _gblur_np(a, s)


def _gblur_np(a, s):
    k, r = _gkernel(s)
    p = np.pad(a, r, mode='edge')
    t = sum(k[i] * p[:, i : i + a.shape[1]] for i in range(2 * r + 1))
    return sum(k[i] * t[i : i + a.shape[0]] for i in range(2 * r + 1))


def _grads(y):
    gx = np.zeros_like(y)
    gy = np.zeros_like(y)
    gx[:, 1:-1] = 0.5 * (y[:, 2:] - y[:, :-2])
    gy[1:-1, :] = 0.5 * (y[2:, :] - y[:-2, :])
    return gx, gy


# clipped pixels: grey >= 254 (blown highlights) or <= 1 (crushed shadows); a 16 px block with more than
# CLIP_MAX_PX of its 256 pixels clipped is left out of the noise estimate's flat-block selection, before the
# range quantile is taken (sharplib's rule, src/internal.h): a blown sky has zero residual variance, won
# the flattest quarter and gave noise_sigma NaN or far too low
CLIP_HI, CLIP_LO, CLIP_MAX_PX = 253.5, 1.5, 16


def unclipped_blocks(y, H, W):
    """bool (H // 16, W // 16): the 16 px blocks of y[:H, :W] with at most CLIP_MAX_PX clipped pixels"""
    b = y[:H, :W].reshape(H // 16, 16, W // 16, 16)
    return ((b > CLIP_HI) | (b < CLIP_LO)).sum((1, 3)) <= CLIP_MAX_PX


def noise_sigma(y):
    """noise sigma from the sigma-1 high-pass residual in the flattest quarter of the unclipped 16 px blocks"""
    h = y - _gblur(y, 1.0)
    H, W = (y.shape[0] // 16) * 16, (y.shape[1] // 16) * 16
    if H < 32 or W < 32:
        return float('nan')
    ok = unclipped_blocks(y, H, W)
    if not ok.any():
        return float('nan')
    rb = sharp.local_range(y)[:H, :W].reshape(H // 16, 16, W // 16, 16).mean((1, 3))
    hb = h[:H, :W].reshape(H // 16, 16, W // 16, 16).std((1, 3))
    q = ok & (rb <= np.quantile(rb[ok], 0.25))
    s = float(np.median(hb[q]) / 0.62)  # the residual keeps ~62 % of white-noise sigma
    return s if s > 0 else float('nan')


def hf_snr(yb, sn, mb=None):
    """log(box power in HF_BAND / white-noise power of sigma sn), over 128 px tiles;
    mb: optional bool array (yb's shape), only tiles at least HF_MASK_FILL inside it count"""
    t = 128
    H, W = yb.shape
    if H < t or W < t or not np.isfinite(sn):
        return float('nan')
    win = np.outer(np.hanning(t), np.hanning(t))
    f = np.fft.fftfreq(t)
    rad = np.hypot(f[:, None], f[None, :])
    band = (rad >= HF_BAND[0]) & (rad < HF_BAND[1])
    P, n = 0.0, 0
    for i in range(0, H - t + 1, t):
        for j in range(0, W - t + 1, t):
            if mb is not None and mb[i : i + t, j : j + t].mean() < HF_MASK_FILL:
                continue
            a = yb[i : i + t, j : j + t]
            P += float((np.abs(np.fft.fft2((a - a.mean()) * win)) ** 2)[band].mean())
            n += 1
    if n == 0:
        return float('nan')
    return float(np.log((P / n) / (sn**2 * (np.hanning(t) ** 2).sum() ** 2)))


WIN_MARGIN = 32  # tile_values / outline_points look this far (px) beyond the box at most (even)


def _window(y, box, sel=None):
    """(y cut to box + WIN_MARGIN, box in the cut, sel cut, (ox, oy)): the cut gives the same
    tile_values / outline_points results inside the box as the full y. Every value they read
    depends on pixels at most ~24 px away (Gaussian radii, gradients, local-range window), the
    cut keeps 32 px, where the cut meets y's own border nothing changes, and the origin is even
    so the 2x2 binning of sharp.local_range is the same."""
    x0, y0, x1, y1 = box
    H, W = y.shape
    ox, oy = max(0, x0 - WIN_MARGIN) & ~1, max(0, y0 - WIN_MARGIN) & ~1
    ex, ey = min(W, x1 + WIN_MARGIN), min(H, y1 + WIN_MARGIN)
    if ox == 0 and oy == 0 and ex == W and ey == H:
        return y, box, sel, (0, 0)
    return (y[oy:ey, ox:ex], (x0 - ox, y0 - oy, x1 - ox, y1 - oy), None if sel is None else sel[oy:ey, ox:ex], (ox, oy))


def tile_values(y, box, sel=None):
    """per-tile coherent-edge steepness in the box: list of (tile x0, tile y0, value) in y's pixels;
    sel: optional bool array (y's shape), only those pixels count (e.g. the bird's mask)"""
    r = submeasure.tile_values(y, box, sel, _gkernel(1.5), (TILE, FLOOR, MIN_EDGE_PX, COH, sharp.K_RANGE, WIN_MARGIN))
    if r is not None:  # the library's kernel: the same list bit for bit, without the GIL
        return r
    yw, bw, sw, (ox, oy) = _window(y, box, sel)
    return [(tx + ox, ty + oy, v) for tx, ty, v in _tile_values(yw, bw, sw)]


def _tile_values(y, box, sel=None):
    x0, y0, x1, y1 = box
    gx, gy = _grads(y)
    jxx, jyy, jxy = _gblur(gx * gx, 1.5), _gblur(gy * gy, 1.5), _gblur(gx * gy, 1.5)
    # m and keep only over the box (the tiles never leave it); element-wise, so the same values
    if y0 >= 0 and x0 >= 0:
        r0, c0, B = y0, x0, (slice(y0, y1), slice(x0, x1))
    else:
        r0, c0, B = 0, 0, (slice(None), slice(None))
    m = np.hypot(gx[B], gy[B])
    a, b, c = jxx[B], jyy[B], jxy[B]
    keep = np.sqrt((a - b) ** 2 + 4 * c**2) / (a + b + 1e-6) >= COH
    r = sharp.local_range(y)
    vals = []
    for ty in range(y0, max(y0 + 1, y1 - TILE // 2), TILE):
        for tx in range(x0, max(x0 + 1, x1 - TILE // 2), TILE):
            sl = (slice(ty, min(ty + TILE, y1)), slice(tx, min(tx + TILE, x1)))
            sb = (slice(ty - r0, min(ty + TILE, y1) - r0), slice(tx - c0, min(tx + TILE, x1) - c0))
            sel_ = keep[sb] & (r[sl] >= FLOOR)
            if sel is not None:
                sel_ &= sel[sl]
            v = m[sb][sel_]
            if v.size < 400:
                continue
            s = sel_ & (m[sb] >= np.quantile(v, 0.9))
            if s.sum() >= MIN_EDGE_PX:
                vals.append((tx, ty, float(np.median(m[sb][s] / r[sl][s]))))
    return vals


def tile75(y, box, tv=None):
    """75th percentile of per-tile coherent-edge steepness in the box; (value, tiles used)"""
    vals = [v for _, _, v in (tile_values(y, box) if tv is None else tv)]
    return (float(np.quantile(vals, 0.75)) if vals else float('nan')), len(vals)


def outline_points(y, box, sn):
    """outline_points on y cut to the box + WIN_MARGIN (same result, less work); see _outline_points"""
    if type(sn) is float:  # (a numpy scalar of another precision would change the reference's arithmetic)
        taps = (_gkernel(OB_SF), _gkernel(OB_SC), _gkernel(3))
        done, P = submeasure.outline_points(y, box, sn, taps, (OB_SF, OB_SC, OB_AMIN, OB_RSTEP, OB_MIN_N, WIN_MARGIN))
        if done:  # the library's kernel: the same points bit for bit, without the GIL
            return P
    yw, bw, _, (ox, oy) = _window(y, box)
    P = _outline_points(yw, bw, sn)
    if P is not None and (ox or oy):
        P['ey'] = P['ey'] + oy
        P['ex'] = P['ex'] + ox
    return P


def _outline_points(y, box, sn):
    """per-point blur sigma of the box's major step edges (the estimator of outline_blur):
    dict of arrays ey, ex (points in y px), nx, ny (unit gradient), sb (blur sigma px),
    w (coarse gradient, the weight), k (point passes the amplitude floor and the
    step-edge ratio cap); None when the box has fewer than OB_MIN_N candidate points"""
    x0, y0, x1, y1 = box
    if not np.isfinite(sn):
        return None
    H, W = y.shape
    rows, cols = np.arange(H)[y0:y1], np.arange(W)[x0:x1]  # the box as slicing y clips it
    if rows.size == 0 or cols.size == 0:
        return None
    fx, fy = _grads(_gblur(y, OB_SF))
    cx, cy = _grads(_gblur(y, OB_SC))
    jxx, jyy, jxy = _gblur(cx * cx, 3), _gblur(cy * cy, 3), _gblur(cx * cy, 3)
    # The rest is element-wise, so each value is computed only where it is used: the coarse
    # gradient over the box + 1 px (NMS neighbours, edge-replicated at y's border), the angle over
    # the box, the coherence at the NMS maxima, the fine gradient at the points and along their normals.
    r0, r1, c0, c1 = int(rows[0]), int(rows[-1]) + 1, int(cols[0]), int(cols[-1]) + 1
    e0, e1, f0, f1 = max(r0 - 1, 0), min(r1 + 1, H), max(c0 - 1, 0), min(c1 + 1, W)
    p = np.hypot(cx[e0:e1, f0:f1], cy[e0:e1, f0:f1])
    if (e0, e1, f0, f1) != (r0 - 1, r1 + 1, c0 - 1, c1 + 1):  # the box touches y's border
        p = np.pad(p, ((1 - r0 + e0, 1 - e1 + r1), (1 - c0 + f0, 1 - f1 + c1)), mode='edge')
    bh, bw = r1 - r0, c1 - c0
    gc = p[1 : 1 + bh, 1 : 1 + bw]
    ang = (np.round(np.arctan2(cy[r0:r1, c0:c1], cx[r0:r1, c0:c1]) / (np.pi / 4)) % 4).astype(int)
    nms = np.zeros_like(gc, bool)
    for a, (dy, dx) in enumerate(((0, 1), (1, 1), (1, 0), (1, -1))):
        nms |= (
            (ang == a)
            & (gc >= p[1 + dy : 1 + dy + bh, 1 + dx : 1 + dx + bw])
            & (gc >= p[1 - dy : 1 - dy + bh, 1 - dx : 1 - dx + bw])
        )
    iy, ix = np.nonzero(nms)  # row-major, as np.nonzero over the whole array
    ey, ex = iy + r0, ix + c0
    a, b, c = jxx[ey, ex], jyy[ey, ex], jxy[ey, ex]
    keep = np.sqrt((a - b) ** 2 + 4 * c**2) / (a + b + 1e-9) >= 0.5
    iy, ix, ey, ex = iy[keep], ix[keep], ey[keep], ex[keep]
    if ey.size < OB_MIN_N:
        return None
    w = gc[iy, ix]
    nx, ny = cx[ey, ex] / (w + 1e-9), cy[ey, ex] / (w + 1e-9)
    gfm = np.hypot(fx[ey, ex], fy[ey, ex])
    for t in (-3, -2, -1, 1, 2, 3):
        py, px = (
            np.clip(np.round(ey + t * ny).astype(int), 0, H - 1),
            np.clip(np.round(ex + t * nx).astype(int), 0, W - 1),
        )
        gfm = np.maximum(gfm, np.hypot(fx[py, px], fy[py, px]))
    gfc = np.sqrt(np.maximum(gfm**2 - 2 * sn**2 / (4 * np.pi * OB_SF**4), 0))
    r = np.clip(gfc / (w + 1e-9), 1.0005, None)
    sb = np.sqrt(np.clip((OB_SC**2 - r**2 * OB_SF**2) / (r**2 - 1), 0.25, 100))
    k = (w * np.sqrt(2 * np.pi * (sb**2 + OB_SC**2)) >= max(OB_AMIN, 8 * sn)) & (r <= OB_RSTEP)
    return dict(ey=ey, ex=ex, nx=nx, ny=ny, sb=sb, w=w, k=k)


def _wq(s, w, q):
    """weighted q-quantile"""
    o = np.argsort(s)
    return float(s[o][min(len(s) - 1, np.searchsorted(np.cumsum(w[o]) / w.sum(), q))])


def outline_stat(P, pick=None, q=0.5):
    """weighted q-quantile of the blur sigma over the points of outline_points (pick: optional
    bool array over the points); (value, points used)"""
    if P is None or (pick is not None and pick.sum() < OB_MIN_N):
        return float('nan'), 0
    k = P['k'] if pick is None else P['k'] & pick
    if k.sum() < 20:
        return float('nan'), int(k.sum())
    return _wq(P['sb'][k], P['w'][k], q), int(k.sum())


def outline_blur(y, box, sn, sel=None):
    """median blur sigma (px, weighted by coarse gradient) of the box's major step edges; (value, points)
    sel: optional bool array (y's shape), only edge points inside it count

    Step edge blurred by sb: peak |grad| at scale s is A / sqrt(2 pi (sb^2 + s^2)), so the
    fine/coarse peak ratio r gives sb^2 = (SC^2 - r^2 SF^2) / (r^2 - 1) and A. Points: coarse
    gradient maxima along the gradient (NMS), coarse coherence >= 0.5, the fine peak taken
    within +-3 px along the normal, white-noise bias removed in quadrature."""
    P = outline_points(y, box, sn)
    return outline_stat(P, None if (P is None or sel is None) else sel[P['ey'], P['ex']])


def p_sharp(t75, hf, sn):
    """P(sharp) of the box from its tile75, hf_snr and noise sigma sn (fa_sn, 8-bit grey levels; the
    ISO before fa4e) -> float, NaN when a feature or sn is missing or not positive"""
    if not (np.isfinite(t75) and np.isfinite(hf) and np.isfinite(sn) and sn > 0):
        return float('nan')
    return float(1 / (1 + np.exp(-(B0 + B_TILE * t75 + B_HF * hf + B_N * np.log2(sn / SN_REF)))))


def level(p):
    if not np.isfinite(p):
        return 'nodata'
    for lo, name in LEVELS:
        if p >= lo:
            return name
    return 'unsure'


def _num(v, default=float('nan')):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return v if np.isfinite(v) else default


def p_bird(p_box, s_ob25, s_bf25, s_bb, coef=None):
    """fa4 probability that the bird is sharp from the box p_sharp and the bird's interior
    (fa_s_ob25) and boundary (fa_s_bf25, else fa_s_bb) blur; NaN without either boundary measure.
    A missing box p or interior blur selects the P_COEF submodel without it. coef: another
    coefficient set of the same form"""
    edge, e = ('bf', s_bf25) if np.isfinite(s_bf25) else ('bb', s_bb)
    if not np.isfinite(e):
        return float('nan')
    hb, ho = int(np.isfinite(p_box)), int(np.isfinite(s_ob25))
    b0, w_box, w_ob, w_edge = (coef or P_COEF)[(edge, hb, ho)]
    z = b0 + w_edge * e
    if hb:
        z += w_box * float(np.clip(np.log(max(p_box, 1e-9) / max(1 - p_box, 1e-9)), -6, 6))
    if ho:
        z += w_ob * s_ob25
    return float(1 / (1 + np.exp(-z)))


def classify(
    t75,
    tiles,
    hf,
    sn,
    ob=float('nan'),
    obn=0,
    s_bb=float('nan'),
    s_bbn=0,
    s_cov=float('nan'),
    s_ob25=float('nan'),
    s_bf25=float('nan'),
    s_conf=float('nan'),
    coef=None,
):
    """(p, level) from the stored features: lets cached rows be rescored after a refit. sn: the box's
    noise sigma (fa_sn), the noise input of p_sharp (the ISO before fa4e). coef: p_bird's
    coefficients (None: P_COEF, the YOLO masks; field/cppmodel.P_COEF_SRC for the other subject sources)

    Box only (no detector: s_* NaN / 0) this is the fa2 box level. With the bird's boundary
    measured (fa_s_bbn >= OB_MIN_N) p is p_bird() and decides alone: >= 0.8 sharp, >= 0.5
    likely; below 0.5 a sharp/likely box becomes 'wrongpart' (crisp box, soft bird), any other
    box takes level(p_bird). With WRONGPART off (the default) no level is 'wrongpart': the outline-blur rule is skipped and
    the subject veto gives level(p_bird). The detector ran and found no bird near the box (s_conf 0): a
    sharp/likely box is capped at 'unsure' (on the rated frames every such pass was a hidden
    or missed bird). A bird without enough boundary points keeps the box level. An AF box without
    a measurement (noedge / nodata) that lies off the bird (s_cov <= BOX_OFF_COV, fa4c) keeps
    its level: a bird elsewhere in the frame does not rate the box (box_off_subject)."""
    p = p_sharp(t75, hf, sn)
    if tiles == 0 and np.isfinite(hf):
        b = 'noedge'
    else:
        b = level(p)
        if WRONGPART and b in ('sharp', 'likely') and obn >= OB_MIN_N and ob >= OB_SOFT:
            b = 'wrongpart'
    s_bb, s_bbn, s_conf = _num(s_bb), _num(s_bbn, 0), _num(s_conf)
    if s_bbn >= OB_MIN_N and not box_off_subject(b, s_cov):
        pb = p_bird(p, _num(s_ob25), _num(s_bf25), s_bb, coef)
        if np.isfinite(pb):
            if pb >= 0.5:
                return pb, level(pb)
            return pb, 'wrongpart' if WRONGPART and b in ('sharp', 'likely') else level(pb)
    if s_conf == 0 and b in ('sharp', 'likely'):
        b = 'unsure'
    return p, b


def measure(y, box, iso):
    """y: grey decode region (sharp.region), box in its pixels, iso: the frame's ISO -> dict
    fa_tile75, fa_tiles, fa_sn, fa_hf, fa_ob, fa_obn, fa_p, fa_level"""
    y = np.asarray(y, np.float32)
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    x0, y0, x1, y1 = max(2, x0), max(2, y0), min(y.shape[1] - 2, x1), min(y.shape[0] - 2, y1)
    out = dict(
        fa_tile75=float('nan'),
        fa_tiles=0,
        fa_sn=float('nan'),
        fa_hf=float('nan'),
        fa_ob=float('nan'),
        fa_obn=0,
        fa_p=float('nan'),
        fa_level='nodata',
    )
    if x1 - x0 < 32 or y1 - y0 < 32:
        return out
    out['fa_tile75'], out['fa_tiles'] = tile75(y, (x0, y0, x1, y1))
    out['fa_sn'] = noise_sigma(y)
    out['fa_hf'] = hf_snr(y[y0:y1, x0:x1], out['fa_sn'])
    out['fa_ob'], out['fa_obn'] = outline_blur(y, (x0, y0, x1, y1), out['fa_sn'])
    out['fa_p'], out['fa_level'] = classify(
        out['fa_tile75'], out['fa_tiles'], out['fa_hf'], out['fa_sn'], out['fa_ob'], out['fa_obn']
    )
    return out


def best_zone(y, box, tv, sn, sel=None):
    """the steepest ZONE x ZONE cluster of TILE px tiles in the box: (zone box, tile75 of its tiles,
    tiles, hf_snr); zone box None when no cluster has >= ZONE_MIN_TILES measurable tiles"""
    x0, y0 = box[0], box[1]
    g = {((ty - y0) // TILE, (tx - x0) // TILE): (tx, ty, v) for tx, ty, v in tv}
    best, key = None, -1.0
    for i, j in g:
        for di in range(-ZONE + 1, 1):
            for dj in range(-ZONE + 1, 1):
                cell = [
                    g[(i + a, j + b)] for a in range(di, di + ZONE) for b in range(dj, dj + ZONE) if (i + a, j + b) in g
                ]
                if len(cell) < ZONE_MIN_TILES:
                    continue
                v = float(np.quantile([c[2] for c in cell], 0.75))
                if v > key:
                    key, best = v, cell
    if best is None:
        return None, float('nan'), 0, float('nan')
    zb = (
        min(c[0] for c in best),
        min(c[1] for c in best),
        min(box[2], max(c[0] for c in best) + TILE),
        min(box[3], max(c[1] for c in best) + TILE),
    )
    return (
        zb,
        key,
        len(best),
        hf_snr(y[zb[1] : zb[3], zb[0] : zb[2]], sn, None if sel is None else sel[zb[1] : zb[3], zb[0] : zb[2]]),
    )


def _iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - ix
    return float(ix / u) if u > 0 else 0.0


SUBJECT_KEYS = (
    'fa_s_conf',
    'fa_s_iou',
    'fa_s_off',
    'fa_s_cov',
    'fa_s_mask',
    'fa_s_tile75',
    'fa_s_tiles',
    'fa_s_hf',
    'fa_s_ob',
    'fa_s_obn',
    'fa_s_ob25',
    'fa_s_obz',
    'fa_s_bb',
    'fa_s_bbn',
    'fa_z_tile75',
    'fa_z_tiles',
    'fa_z_hf',
    'fa_s_bf25',
    'fa_s_bfn',
)


# The subject the user selects in a burst (field/frame.py subject_sources on the tracked box, field/subject.py
# segment_box): its features carry the fa_s_ / fa_z_ / subj_box columns (AF-box mode's subject stage) and the
# Subject-mode features (field/subject_cpu.SM_KEYS) under fa_sm_. Camera and Hybrid subject sources are gone; the
# source table stays, with the one entry, so the column helpers keep their shape.
SOURCES = ('yolo',)
SRC_PREFIX = {'yolo': ('fa_s_', 'fa_z_', 'subj_box', 'fa_sm_')}


def src_cols(src):
    """{SUBJECT_KEYS name or 'subj_box': that source's column} (identity for YOLO)"""
    s, z, b, _ = SRC_PREFIX[src]
    out = {'subj_box': b}
    for k in SUBJECT_KEYS:
        out[k] = s + k[5:] if k.startswith('fa_s_') else z + k[5:]
    return out


def sm_cols(src):
    """{field/subject_cpu.SM_KEYS name ('sm_...'): that source's Subject-mode column}"""
    from field import subject_cpu

    p = SRC_PREFIX[src][3]
    return {k: p + k[3:] for k in subject_cpu.SM_KEYS}


def subject_empty(ran=True):
    """features of a frame without a subject: fa_s_conf 0 when the detector ran and found no bird,
    NaN when it did not run"""
    d = {k: float('nan') for k in SUBJECT_KEYS}
    d.update(
        subj_box='',
        fa_s_conf=0.0 if ran else float('nan'),
        fa_s_tiles=0,
        fa_s_obn=0,
        fa_s_bbn=0,
        fa_z_tiles=0,
        fa_s_mask=0,
        fa_s_bfn=0,
    )
    return d


def _morph(m, k, op):
    """binary erosion (op np.minimum) or dilation (np.maximum) with a k x k square"""
    if k < 2:
        return m
    a = m.astype(np.uint8)
    if native.check():
        mx = op is np.maximum
        t = native.run_u8(a, k, 0, mx)
        if t is not None:
            t = native.run_u8(t, k, 1, mx)
            if t is not None:
                return t.astype(bool)
    return sharp._run(sharp._run(a, k, 0, op), k, 1, op).astype(bool)


def subject_mask(sub, shape, origin):
    """the subject's mask (subject.find_subject) on a crop grid: bool array of shape, crop
    origin (x, y) in full-res px; None when the subject has no mask"""
    if sub.get('mask') is None:
        return None
    from PIL import Image

    x0, y0, x1, y1 = sub['box']
    w, h = x1 - x0, y1 - y0
    if w < 2 or h < 2:
        return None
    mm = np.asarray(Image.fromarray(sub['mask'].astype(np.uint8) * 255).resize((w, h), Image.BILINEAR)) >= 128
    out = np.zeros(shape, bool)
    a0, b0 = x0 - origin[0], y0 - origin[1]
    ya, yb = max(0, b0), min(shape[0], b0 + h)
    xa, xb = max(0, a0), min(shape[1], a0 + w)
    if ya < yb and xa < xb:
        out[ya:yb, xa:xb] = mm[ya - b0 : yb - b0, xa - a0 : xb - a0]
    return out


_BF_T = None


def _bf_templates():
    """centred erf step templates over the BF_SIG x BF_CEN grid: (T, sum T^2, sigma per template)"""
    global _BF_T
    if _BF_T is None:
        from math import erf, sqrt

        x = np.arange(-BF_L, BF_L + 1, dtype=float)
        T = np.array([[erf((v - c) / (s * sqrt(2))) for v in x] for s in BF_SIG for c in BF_CEN])
        T -= T.mean(1, keepdims=True)
        _BF_T = (T, (T**2).sum(1), np.repeat(np.asarray(BF_SIG, float), len(BF_CEN)))
    return _BF_T


def _bilinear(y, py, px):
    H, W = y.shape
    px = np.clip(px, 0, W - 1.001)
    py = np.clip(py, 0, H - 1.001)
    x0 = px.astype(int)
    y0 = py.astype(int)
    fx, fy = px - x0, py - y0
    return (
        y[y0, x0] * (1 - fx) * (1 - fy)
        + y[y0, x0 + 1] * fx * (1 - fy)
        + y[y0 + 1, x0] * (1 - fx) * fy
        + y[y0 + 1, x0 + 1] * fx * fy
    )


def edge_fit(y, py, px, ny, nx):
    """least-squares erf step fit of the grey profile along the unit normal (ny, nx) at each
    point (float px): (blur sigma px, step amplitude, r2 = share of the profile variance explained)"""
    T, Tv, ts = _bf_templates()
    t = np.arange(-BF_L, BF_L + 1, dtype=np.float32)
    P = _bilinear(y, py[:, None] + ny[:, None] * t, px[:, None] + nx[:, None] * t)
    P = P - P.mean(1, keepdims=True)
    Pv = (P**2).sum(1)
    C = P @ T.T.astype(P.dtype)
    r2 = C**2 / (Tv[None] * Pv[:, None] + 1e-9)
    k = np.argmax(r2, 1)
    i = np.arange(len(k))
    return ts[k], np.abs(2 * C[i, k] / Tv[k]), r2[i, k]


def boundary_fit(y, M, sn):
    """blur of the bird's outline against the background by erf fits across the mask contour:
    (amplitude-weighted 25th percentile of sigma px, points that passed the gates); NaN with fewer
    than BF_MIN_N points. The normal comes from the smoothed mask, not the image, so grass and
    texture next to the bird do not steer it; profiles that are not a clean step (textured or
    low-contrast background, grass across the edge) fail the r2 gate. The 25th percentile: the
    sharpest quarter of the outline, as the user's rule "some part of the bird in focus"."""
    if M is None or not np.isfinite(sn):
        return float('nan'), 0
    q = BF_Q
    Mq = M[::q, ::q]
    gx, gy = _grads(_gblur(Mq.astype(np.float32), 1.5))
    yy, xx = np.nonzero(Mq & ~_morph(Mq, 3, np.minimum))
    if len(yy) > BF_MAXN:
        s = np.linspace(0, len(yy) - 1, BF_MAXN).astype(int)
        yy, xx = yy[s], xx[s]
    mx, my = gx[yy, xx], gy[yy, xx]
    mn = np.hypot(mx, my) + 1e-9
    nx, ny = mx / mn, my / mn
    py, px = yy * q + 0.5, xx * q + 0.5
    H, W = y.shape
    k = (py > BF_L + 2) & (py < H - BF_L - 2) & (px > BF_L + 2) & (px < W - BF_L - 2)
    if k.sum() < 30:
        return float('nan'), 0
    s, A, r2 = edge_fit(y, py[k], px[k], ny[k], nx[k])
    ok = (A >= max(BF_AMIN, BF_ASN * sn)) & (r2 >= BF_R2)
    if ok.sum() < BF_MIN_N:
        return float('nan'), int(ok.sum())
    return _wq(s[ok], A[ok], 0.25), int(ok.sum())


def measure_subject(y, origin, sub, afbox):
    """focus features of the bird found by subject.find_subject -> dict (SUBJECT_KEYS + subj_box)

    y: grey full-res decode of a region around the subject box, origin: its top-left in
    full-res px, sub: find_subject's result (box, conf, mask), afbox: the AF box in full-res
    px. With a mask only bird pixels count: tile steepness and hf_snr inside the eroded mask
    (eye, bill, markings), outline blur of the interior's step edges (fa_s_ob) and of the
    bird's boundary against the background (fa_s_bb, points within the erosion width of the
    mask edge). Grass blades crossing the bird are thin lines, which outline_blur's ratio cap
    leaves out. Without a mask the whole subject box counts (fa_s_mask 0).
    best_zone() adds the steepest 2 x 2 tile cluster on the bird: "some part of the bird is
    crisp" when the whole-bird percentile is diluted by soft or featureless plumage."""
    y = np.asarray(y, np.float32)
    out = subject_empty()
    fb = tuple(int(v) for v in sub['box'])
    out['subj_box'] = '%d,%d,%d,%d' % fb
    out['fa_s_conf'] = float(sub['conf'])
    out['fa_s_iou'] = _iou(fb, afbox)
    s = max(afbox[2] - afbox[0], afbox[3] - afbox[1], 1)
    out['fa_s_off'] = float(
        np.hypot((fb[0] + fb[2] - afbox[0] - afbox[2]) / 2, (fb[1] + fb[3] - afbox[1] - afbox[3]) / 2) / s
    )
    ox, oy = origin
    x0, y0 = max(2, fb[0] - ox), max(2, fb[1] - oy)
    x1, y1 = min(y.shape[1] - 2, fb[2] - ox), min(y.shape[0] - 2, fb[3] - oy)
    if x1 - x0 < 32 or y1 - y0 < 32:
        return out
    b = (x0, y0, x1, y1)
    M = subject_mask(sub, y.shape, origin)
    inner = band = None
    if M is not None and M.any():
        out['fa_s_mask'] = 1
        e = int(max(MASK_ERODE, MASK_ERODE_REL * max(fb[2] - fb[0], fb[3] - fb[1])))
        inner = _morph(M, 2 * e + 1, np.minimum)
        band = _morph(M, 2 * e + 1, np.maximum) & ~inner
        # share of the AF box on the bird (AF box clipped to the crop)
        ax0, ay0 = int(max(0, afbox[0] - ox)), int(max(0, afbox[1] - oy))
        ax1, ay1 = int(min(y.shape[1], afbox[2] - ox)), int(min(y.shape[0], afbox[3] - oy))
        area = max(1.0, (afbox[2] - afbox[0]) * (afbox[3] - afbox[1]))
        out['fa_s_cov'] = float(M[ay0:ay1, ax0:ax1].sum() / area) if ax1 > ax0 and ay1 > ay0 else 0.0
    tv = tile_values(y, b, inner)
    out['fa_s_tile75'], out['fa_s_tiles'] = tile75(y, b, tv)
    sn = noise_sigma(y)
    out['fa_s_hf'] = hf_snr(y[y0:y1, x0:x1], sn, None if inner is None else inner[y0:y1, x0:x1])
    P = outline_points(y, b, sn)
    if P is not None:
        pin = None if inner is None else inner[P['ey'], P['ex']]
        out['fa_s_ob'], out['fa_s_obn'] = outline_stat(P, pin)
        out['fa_s_ob25'] = outline_stat(P, pin, 0.25)[0]
        # best cell: the lowest median blur over OBZ_CELL px cells with >= OBZ_MIN points
        k = P['k'] if pin is None else P['k'] & pin
        if k.sum() >= OBZ_MIN:
            cell = (P['ey'][k] // OBZ_CELL) * 100000 + P['ex'][k] // OBZ_CELL
            sb, w = P['sb'][k], P['w'][k]
            v = [_wq(sb[cell == c], w[cell == c], 0.5) for c in np.unique(cell) if (cell == c).sum() >= OBZ_MIN]
            out['fa_s_obz'] = float(min(v)) if v else float('nan')
        if band is not None:
            # bird-background boundary: points in the band whose edge normal follows the mask normal
            q = 4
            Mq = M[::q, ::q].astype(np.float32)
            gx, gy = _grads(_gblur(Mq, max(1.0, e / q / 2)))
            iy, ix = np.clip(P['ey'] // q, 0, Mq.shape[0] - 1), np.clip(P['ex'] // q, 0, Mq.shape[1] - 1)
            mx, my = gx[iy, ix], gy[iy, ix]
            mn = np.hypot(mx, my)
            cos = np.abs(P['nx'] * mx + P['ny'] * my) / (mn + 1e-9)
            pb = band[P['ey'], P['ex']] & (mn > 1e-3) & (cos >= BB_COS)
            out['fa_s_bb'], out['fa_s_bbn'] = outline_stat(P, pb)
    if band is not None:
        out['fa_s_bf25'], out['fa_s_bfn'] = boundary_fit(y, M, sn)
    _, out['fa_z_tile75'], out['fa_z_tiles'], out['fa_z_hf'] = best_zone(y, b, tv, sn, inner)
    return out
