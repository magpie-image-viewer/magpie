# SPDX-License-Identifier: GPL-3.0-or-later
"""Noise-free fine-detail features of the AF box from the RAW Bayer mosaic (numpy reference).

Two features feed the merged sharpness model (field/merged.py):

  lum_r2post    posterior log10 ratio of fine-detail (0.15-0.25 cycles per sensor px) to coarse-detail
                (0.05-0.10) signal power, shrunk toward a prior of -1.5 (sd 0.5) by its noise variance
  lum_z2_log10  log10 of the detection statistic of the fine band against the noise model (floored at 0.3)

Method. The four CFA planes are black-subtracted, mean-removed and zero-filled back onto the full-resolution
grid (so the half-pixel offsets between planes stay exact), Hann-windowed and Fourier transformed. The signal
power per band is the real part of the cross-spectrum (G1 + G2) x conj(R + B), summed over the quincunx
diamond |fx| + |fy| < 0.5: the photon and read noise of different planes is independent, so the cross-spectrum
carries the scene signal without a noise term, and the axial alias copies cancel between the two greens.
The noise model of each plane is white with variance a(ISO) * mean + b, where b is the read-noise variance
measured on the optical-black columns of the same rows and a(ISO) comes from NOISE_A below.

The window is the AF box plus MARGIN sensor px, corners rounded to even. The optical-black strip covers the
sensor columns of the frame's measured dark strip (ob_measure / measure_frame: from column 8 up to 8 columns before the first lit
column, or ob_cols(left_margin) when the measurement fails) on the window's rows plus OB_ROW_PAD rows above and below. The strip
and the black level are measured on the pixels of the first rows below the top margin (biased rows dropped), not taken from the file's tags. These are the definitions
the model was fitted with (noisefree study, crop_dump.cpp + features.py + build_features.py); the numbers
match that code to float tolerance.

lum_features() is decoder-agnostic: it takes a uint16 mosaic, its CFA phase, the per-plane black level, the
optical-black strip (or its per-plane variances) and the ISO. raw_features() is a thin adapter that reads a
CR3 with rawpy (optional dependency) for testing; box_window() gives the sensor rectangles for any decoder.
"""

import logging
import os

import numpy as np

log = logging.getLogger(__name__)

MARGIN = 16  # sensor px around the AF box (analysis window)
OB_ROW_PAD = 16  # extra rows above and below the window for the optical-black strip
OB_INSET = (8, 10)  # optical-black strip: skip the first 8 columns; the last 10 before the left margin at most
# The read-noise variance of a plane is the variance of n pixels (column means removed), relative error sqrt(2 / (n - 1)).
# A strip is wide enough when the smallest analysis window (OB_MIN_ROWS strip rows) gives at most OB_MIN_SE on the
# variance of a plane: 800 pixels per plane, 46 columns. The strips are not white noise: measured on 2048 rows of 8
# bodies, the variance of a 48-column strip over 72 rows scatters 6 to 12 % (sd of the log), the R5 Mark II's 64
# columns 11 %, so 46 columns do not fall below the reference body's stability.
OB_MIN_SE = 0.05
OB_MIN_ROWS = 2 * OB_ROW_PAD + 2 * MARGIN + 8
OB_MIN_W = 2 * (-(-int(2 / OB_MIN_SE**2) // (OB_MIN_ROWS // 2 - 1)))
OB_GUARD = 8  # columns kept between the strip and the first lit column (ob_measure)
OB_SCAN_PAST = 8  # ob_measure needs the columns up to left margin + this many
OB_REF = (64, 40)  # ob_measure reference level: the columns from margin - 64 up to margin - 40
OB_BLACK_MIN_W = 32  # the black level needs at least this many columns of one dark level
# The strip is measured on rows a read already decodes (measure_rows: the window's rows plus the ones above it, band_rows;
# a decoder that reads a window decodes every row above it anyway), or by measure_frame on the rows right below the top
# margin for a caller without a window: the black level of a body's first rows sits above the rest (the R5 Mark II's first 300
# rows 1 to 5 DN, the R6's first 200 rows 1 DN, the R7's first row block hundreds of DN), so the rows until the block
# means settle are dropped (settle_rows), and the band is extended by OB_BAND_LEAD rows at a time, adjacent to the rows
# already read, until OB_BAND_ROWS settled rows are left or OB_BAND_MAX rows are read.
OB_BAND_ROWS = 512
OB_BAND_MAX = 1024
OB_BAND_TOP = 16  # never nearer the top than this below the decoder's top margin
OB_BAND_MIN = 128  # fewest settled rows a measurement may rest on
OB_BAND_LEAD = 128  # rows read beyond OB_BAND_ROWS at first (room for the biased top rows), and per extension
OB_BLOCK = 16  # rows per block of the settling profile
OB_SETTLE_K = 4.0  # a block has settled within this many standard errors of the band's later median
OB_STEP_MIN = 6.0  # smallest column-mean step (DN) that counts as leaving the dark level
EDGES = (0.0, 0.025, 0.05, 0.075, 0.1, 0.125, 0.15, 0.175, 0.2, 0.225, 0.25)  # radial bins, cycles per px
REF = (2, 3)  # bins inside 0.05-0.10
B2 = (6, 7, 8, 9)  # bins inside 0.15-0.25
PRIOR_R, PRIOR_VAR = -1.5, 0.25
Z_FLOOR = 0.3

# a(ISO): noise variance per DN of signal above black (DN^2 / DN), fitted on the 854 labelled frames of the
# study from auto-minus-cross power of the green planes in 0.175-0.25 cycles per px. ISO between two entries:
# linear interpolation in ISO; outside the table: the nearest entry.
NOISE_A = {
    400: 1.8752656274920678,
    500: 1.4940422914687657,
    800: 4.876748384538295,
    1600: 6.9965342447296335,
    2000: 9.064810625145892,
    2500: 18.518557722656222,
    3200: 14.484649245360378,
    4000: 18.961551074159576,
    5000: 17.77366227248678,
    6400: 14.505441116139215,
    8000: 22.186598050687394,
    10000: 45.03604019502843,
    12800: 49.04330407429533,
}
_ISO = np.array(sorted(NOISE_A), float)
_A = np.array([NOISE_A[k] for k in sorted(NOISE_A)], float)


BITS_REF = 14  # bits per sample of the frames NOISE_A was fitted on (R5 Mark II, 14-bit)
BITS_RANGE = (10, 16)  # bit depths the noise terms are scaled for; others skip the RAW path
_logged = set()


def noise_a(iso, scale=1.0):
    """a(ISO) of the noise model (DN^2 per DN), times scale (bit_scale of the frame; 1.0 for a 14-bit frame)"""
    return float(np.interp(float(iso), _ISO, _A)) * scale


def bit_scale(nbits):
    """(proposed, unvalidated: no 12-bit labelled frame exists) factor of the shot-noise coefficient a for a frame
    of nbits bits per sample: 2 ** (nbits - BITS_REF), since the gain in DN per electron scales with the
    sample range. Exactly 1.0 for 14 bits (the results stay bit-identical), None when nbits is missing or
    outside BITS_RANGE (the caller skips the RAW path). The read-noise term (ob_var) is measured on the
    frame's own dark strip and takes no scale."""
    try:
        n = int(nbits)
    except (TypeError, ValueError):
        return None
    if not BITS_RANGE[0] <= n <= BITS_RANGE[1]:
        return None
    return 1.0 if n == BITS_REF else 2.0 ** (n - BITS_REF)


def log_depth_once(path, nbits, scale):
    """print one line per folder and bit depth when a frame is not 14-bit: the scale applied (scale not None), or
    the reason the RAW path is skipped (scale None). Never raises."""
    key = (os.path.dirname(os.path.abspath(str(path))), nbits, scale is None)
    if key in _logged:
        return
    _logged.add(key)
    if scale is None:
        log.warning('RAW bit depth %s outside %d..%d: RAW features skipped in %s', nbits, *BITS_RANGE, key[0])
    else:
        log.warning(
            'RAW bit depth %s (model fitted on %d-bit); noise terms scaled by %g in %s', nbits, BITS_REF, scale, key[0]
        )


def plane_offsets(ph, origin=(0, 0)):
    """(row, col) offsets of the R, G1, G2, B planes inside a mosaic whose top-left pixel is sensor (x0, y0).

    ph: 2 x 2 colour index in sensor coordinates, ph[y % 2][x % 2] with 0 = R, 1 = G, 2 = B (field/rawcrop.py
    convention; a 3 marking the second green is accepted too). G1 is the green on the red row."""
    ph = np.asarray(ph).reshape(2, 2)
    x0, y0 = origin
    loc = np.empty((2, 2), int)
    for r in range(2):
        for c in range(2):
            loc[r, c] = ph[(r + y0) % 2, (c + x0) % 2]
    rr, rc = [(r, c) for r in range(2) for c in range(2) if loc[r, c] == 0][0]
    bb = [(r, c) for r in range(2) for c in range(2) if loc[r, c] == 2]
    if not bb or bb[0] != (1 - rr, 1 - rc):
        raise ValueError('unsupported CFA phase %r' % ph.tolist())
    return (rr, rc), (rr, 1 - rc), (1 - rr, rc), (1 - rr, 1 - rc)


def ob_variances(ob, ph, origin=(0, 0)):
    """read-noise variance of the R, G1, G2, B planes of an optical-black strip (column means removed)"""
    ob = np.asarray(ob, np.float32)
    out = []
    for r, c in plane_offsets(ph, origin):
        o = ob[r::2, c::2]
        o = o - o.mean(0, keepdims=True)
        out.append(float(o.var()))
    return out


_mask_cache = {}


def _bins(H, W):
    """per rfft2 cell: band index (-1 outside the used bands) and the Hermitian weight (1 or 2)"""
    key = (H, W)
    m = _mask_cache.get(key)
    if m is None:
        fy = np.fft.fftfreq(H)[:, None]
        fx = np.fft.rfftfreq(W)[None, :]
        fr = np.hypot(fx, fy)
        idx = np.searchsorted(np.asarray(EDGES), fr, side='right') - 1
        ok = ((np.abs(fx) + np.abs(fy)) < 0.5) & (fr < EDGES[-1])
        idx = np.where(ok, idx, -1)
        wt = np.full(fr.shape, 2.0)
        wt[:, 0] = 1.0  # column fx = 0 appears once in the half spectrum
        if W % 2 == 0:
            wt[:, -1] = 1.0  # the Nyquist column (never inside the diamond, kept for completeness)
        sel = idx >= 0
        m = (idx[sel], wt[sel], sel)
        if len(_mask_cache) > 64:
            _mask_cache.clear()
        _mask_cache[key] = m
    return m


def posterior(r2, z2, zr, shift=0.0):
    """lum_r2post: the log10 band ratio r2 (shift, the diffraction term delta_r2 of field/diffraction.py, taken off it
    when r2 is finite) shrunk toward the prior PRIOR_R (sd 0.5) by its variance from the band detection SNRs z2 (fine
    band) and zr (reference band); r2 NaN (no signal in the reference band) reads -3.0 and is not shifted"""
    v = (1 / max(z2, Z_FLOOR) ** 2 + 1 / max(zr, Z_FLOOR) ** 2) / np.log(10) ** 2
    rhat = r2 - shift if np.isfinite(r2) else -3.0
    return float((rhat / v + PRIOR_R / PRIOR_VAR) / (1 / v + 1 / PRIOR_VAR))


def lum_features(win, ph, black, ob, iso, origin=(0, 0), a_scale=1.0):
    """lum_r2post, lum_z2_log10 and diagnostics of one RAW window.

    win     uint16 (or float) Bayer mosaic, H x W sensor px, the AF box plus MARGIN (see box_window)
    ph      2 x 2 CFA colour index in sensor coordinates (0 R, 1 G, 2 B), see plane_offsets
    black   black level: scalar or (R, G1, G2, B)
    ob      optical-black strip (uint16 mosaic of the window's rows +- OB_ROW_PAD, columns ob_cols(left_margin), with the
            same sensor-column parity as the window) or its per-plane variances (R, G1, G2, B)
    iso     ISO speed of the frame
    origin  sensor (x, y) of win[0, 0] and of the strip's first pixel; only the parity is used
    a_scale factor of a(ISO) for a frame that is not 14-bit (bit_scale); 1.0 leaves the result unchanged

    Returns dict: lum_r2post, lum_z2_log10, z_B2, z_REF (signal against noise), S_B2, S_REF (cross-spectrum
    band sums), r2 (raw log10 ratio, NaN when S_REF <= 0), H, W. A window too small for the bands (under
    8 x 8 px) returns NaN features."""
    img = np.asarray(win)
    H, W = img.shape
    H -= H % 2
    W -= W % 2
    nan = dict(
        lum_r2post=float('nan'),
        lum_z2_log10=float('nan'),
        z_B2=float('nan'),
        z_REF=float('nan'),
        S_B2=float('nan'),
        S_REF=float('nan'),
        r2=float('nan'),
        H=H,
        W=W,
    )
    if H < 8 or W < 8:
        return nan
    img = img[:H, :W]
    offs = plane_offsets(ph, origin)
    blk = np.broadcast_to(np.asarray(black, np.float32), (4,))
    obv = list(ob) if np.ndim(ob) == 1 and len(ob) == 4 else ob_variances(ob, ph, origin)

    win_ = np.outer(np.hanning(H), np.hanning(W)).astype(np.float32)
    w24 = float((win_**2).sum()) / 4
    g = np.zeros((H, W), np.float32)  # G1 + G2, zero-filled
    rb = np.zeros((H, W), np.float32)  # R + B, zero-filled
    means = []
    for k, (r, c) in enumerate(offs):
        p = img[r::2, c::2].astype(np.float32) - blk[k]
        m = float(p.mean())
        means.append(m)
        (g if k in (1, 2) else rb)[r::2, c::2] = p - m
    Fg = np.fft.rfft2(g * win_)
    Frb = np.fft.rfft2(rb * win_)
    idx, wt, sel = _bins(H, W)
    cross = (Fg.real * Frb.real + Fg.imag * Frb.imag)[sel]
    nb = len(EDGES) - 1
    x = np.bincount(idx, weights=cross * wt, minlength=nb)
    n = np.bincount(idx, weights=wt, minlength=nb)

    a = noise_a(iso, a_scale)
    nR, nG1, nG2, nB = ((a * max(m, 0.0) + v) * w24 for m, v in zip(means, obv))
    vpb = (nG1 + nG2) * (nR + nB)  # noise variance of the cross-spectrum per cell

    def zs(bl):
        return float(x[list(bl)].sum() / np.sqrt(max(vpb * n[list(bl)].sum(), 1e-9)))

    s2 = float(x[list(B2)].sum())
    sr = float(x[list(REF)].sum())
    z2, zr = zs(B2), zs(REF)
    r2 = float(np.log10(max(s2, 1e-3 * abs(sr)) / sr)) if sr > 0 else float('nan')
    post = posterior(r2, z2, zr)
    return dict(
        lum_r2post=post,
        lum_z2_log10=float(np.log10(max(z2, Z_FLOOR))),
        z_B2=z2,
        z_REF=zr,
        S_B2=s2,
        S_REF=sr,
        r2=r2,
        H=H,
        W=W,
    )


def ob_cols(left_margin):
    """(x0, x1) sensor columns of the left optical-black strip for the read noise, derived from the decoder's
    left margin (the first column of the light-sensitive area: LibRaw sizes.left_margin, crxfast left_margin),
    even; None when the margin is unknown or too narrow for OB_MIN_W columns. Measured on RAW columns: the dark
    area ends at the left margin (R5 Mark II 258, first light-sensitive column 256; R8 154, first at 152), and
    the reference body's margin 258 gives (8, 248), the strip the model was fitted with."""
    lm = int(left_margin or 0)
    o0, o1 = OB_INSET[0], (lm - OB_INSET[1]) & ~1
    return (o0, o1) if o1 - o0 >= OB_MIN_W else None


def ob_measure(m, x0, y0, ph, left_margin, tag=None):
    """dark-area strip and black level of a frame, measured on the pixels of its left margin.

    m: uint16 mosaic of some rows, sensor column x0 (even, at most OB_INSET[0]) onward, covering the columns up
    to left_margin + OB_SCAN_PAST; y0: its first sensor row; ph: 2 x 2 colour index as plane_offsets;
    left_margin: the decoder's first light-sensitive column (the upper bound of the dark area); tag: the decoder's
    black level (R, G1, G2, B), only compared. Returns a dict:
      cols   (x0, x1): the read-noise strip, or None (then why says why)
      black  (R, G1, G2, B) mean of the black-level columns, else None
      black_cols  the columns black is measured on
      kind   '' (measured), 'narrow' (strip too narrow; black may still be set) or 'unmeasurable'
      edge   first lit column found (the left margin when none)
      tag_dev  largest |black - tag| over the planes (None without tag)
    Method. The mean of every column pair over the rows gives a profile. The reference dark level is the median of
    the profile from margin - 64 to margin - 40; its noise is taken from the profile's own column-to-column steps
    (step limit T = max(OB_STEP_MIN, 6 s)). The first two consecutive column pairs beyond the reference by more than
    T, searched up to the margin + OB_SCAN_PAST, mark the lit edge (the margin itself when none; the decoders'
    margin is right on most bodies, 14 columns too far on the R6 Mark III). The strip is (OB_INSET[0], edge -
    OB_GUARD), at most up to margin - OB_INSET[1], even, and needs OB_MIN_W columns. The black level is the mean of
    the columns of the strip that lie at the level next to the edge: walking left from the strip end, the level of
    a dark block that departs from it stops the walk (the R5 Mark II's first 128 columns sit 47 DN below the
    rest and carry more noise, so they are in the strip for the read noise but not in the black level)."""
    lm = int(left_margin or 0)
    hi = (lm - OB_INSET[1]) & ~1
    no = dict(cols=None, black=None, black_cols=None, edge=None, tag_dev=None, kind='unmeasurable')
    if hi - OB_INSET[0] < OB_MIN_W:
        return dict(
            no, kind='narrow', why=f'the left margin ({lm} columns) is too narrow for a {OB_MIN_W}-column dark strip'
        )
    m = np.asarray(m)
    nc = lm + OB_SCAN_PAST - x0
    if x0 > OB_INSET[0] or x0 % 2 or m.ndim != 2 or m.shape[0] < 4 or m.shape[1] < nc:
        return dict(no, why='the pixels read do not cover the left margin')
    prof = m[:, : nc & ~1].mean(0, dtype=np.float64)
    c2 = 0.5 * (prof[0::2] + prof[1::2])  # column pairs; pair i is columns x0 + 2 i
    col = lambda i: x0 + 2 * i
    idx = lambda c: (c - x0) // 2
    r0, r1 = idx(lm - OB_REF[0]), idx(lm - OB_REF[1])
    a0 = idx(OB_INSET[0])
    d = np.abs(np.diff(c2[a0:r1]))
    s = 1.048 * float(np.median(d))  # sd of a pair mean from the median column-to-column step
    T = max(OB_STEP_MIN, 6.0 * s)
    L = float(np.median(c2[r0:r1]))
    if np.abs(c2[r0:r1] - L).max() > T:
        return dict(no, why='the left margin does not hold a flat dark level near its inner edge')
    dev = np.abs(c2[r1:] - L) > T
    edge = lm
    for i in range(len(dev) - 1):
        if dev[i] and dev[i + 1]:
            edge = col(r1 + i)
            break
    x1 = min(hi, (edge - OB_GUARD)) & ~1
    if x1 - OB_INSET[0] < OB_BLACK_MIN_W:
        return dict(
            no, kind='narrow', edge=edge, why=f'the dark area ends at column {edge}: too narrow for a black level'
        )
    e1 = idx(x1)
    Lb = float(np.median(c2[max(a0, e1 - 16) : e1]))
    b0 = a0
    for i in range(e1 - 17, a0 - 1, -1):  # walk left until two pairs leave the level
        if abs(c2[i] - Lb) > T and abs(c2[max(i - 1, a0)] - Lb) > T and i > a0:
            b0 = i + 2
            break
    if x1 - col(b0) < OB_BLACK_MIN_W:
        b0 = a0
    bx0 = col(b0)
    blk = m[:, bx0 - x0 : x1 - x0]
    black = tuple(float(blk[r::2, c::2].mean(dtype=np.float64)) for r, c in plane_offsets(ph, (bx0, y0)))
    tag_dev = None if tag is None else float(np.abs(np.asarray(black) - np.asarray(tag, float)).max())
    if x1 - OB_INSET[0] < OB_MIN_W:
        return dict(
            cols=None,
            black=black,
            black_cols=(bx0, x1),
            edge=edge,
            tag_dev=tag_dev,
            kind='narrow',
            why=f'the dark area ends at column {edge}: {x1 - OB_INSET[0]} columns, too narrow for the '
            f'{OB_MIN_W}-column read-noise strip',
        )
    return dict(cols=(OB_INSET[0], x1), black=black, black_cols=(bx0, x1), edge=edge, tag_dev=tag_dev, kind='', why='')


def settle_rows(m, cols):
    """number of leading rows of m (a multiple of OB_BLOCK) to leave out before the black level is taken.

    cols: (x0, x1) of the black-level columns in m. The mean of every OB_BLOCK-row block over those columns is
    compared with the median of the later half of the blocks: the rows before the first two consecutive blocks within
    OB_SETTLE_K standard errors (the standard error of a block mean from the pixel scatter) are the biased top rows."""
    z = np.asarray(m[:, cols[0] : cols[1]], np.float64)
    nb = z.shape[0] // OB_BLOCK
    if nb < 4:
        return 0
    z = z[: nb * OB_BLOCK]
    bm = z.reshape(nb, OB_BLOCK, -1).mean((1, 2))
    se = float((z - z.mean(1, keepdims=True)).std()) / np.sqrt(OB_BLOCK * z.shape[1])
    ok = np.abs(bm - np.median(bm[nb // 2 :])) <= OB_SETTLE_K * se
    for i in range(nb - 1):
        if ok[i] and ok[i + 1]:
            return i * OB_BLOCK
    return 0


def _band(m, y0, ph, lm, ptag):
    """(ob_measure result, rows to leave out at the top) of the mosaic rows m from sensor row y0 (column 0 onward)"""
    res = ob_measure(m, 0, y0, ph, lm, ptag)
    skip = settle_rows(m, res['black_cols']) if res['black'] is not None else 0
    if skip and m.shape[0] - skip >= OB_BAND_MIN:
        res = ob_measure(m[skip:], 0, y0 + skip, ph, lm, ptag)
    else:
        skip = 0
    return res, skip


def _digest(res, skip, tagged, lm, path):
    """(ob, black, note, extra) from an ob_measure result; the tags stand in, with a logged reason, when it failed"""
    note = ''
    if res['black'] is None:
        note = res['why']
        black, ob = tagged, (None if res.get('kind') == 'narrow' else ob_cols(lm))
        log.warning(
            '%s: dark strip not measured (%s); black level from the decoder tags %s',
            os.path.basename(path),
            note,
            tagged.tolist(),
        )
    else:
        b = res['black']  # R, G1, G2, B
        black = np.array([b[0], b[1], b[3], b[2]], np.float32)
        ob, note = res['cols'], res['why']  # a strip too narrow for the noise: no RAW features
        if note:
            log.warning('%s: %s', os.path.basename(path), note)
    return (
        ob,
        black,
        note,
        dict(
            edge=res['edge'],
            tag_dev=res['tag_dev'],
            black_cols=res['black_cols'],
            skip_rows=skip if res['black'] is not None else None,
        ),
    )


def measure_rows(m, y0, path, lm, ph, tag):
    """(ob, black, note, extra) of a frame from mosaic rows m already read: sensor rows from y0 (even), columns from 0 up
    to at least lm + OB_SCAN_PAST. The caller's own read covers them (rows of the analysis window plus rows above it
    up to OB_BAND_ROWS + OB_BAND_LEAD), so the measurement costs no decode. tag, ob, black, note, extra as measure_frame."""
    tagged = np.asarray(tag, np.float32)
    ptag = (tagged[0], tagged[1], tagged[3], tagged[2])
    if int(lm) <= 0:
        res, skip = (
            dict(
                cols=None,
                black=None,
                edge=None,
                tag_dev=None,
                black_cols=None,
                kind='unmeasurable',
                why='the file has no left margin to measure',
            ),
            0,
        )
    else:
        try:
            res, skip = _band(m, y0, ph, lm, ptag)
        except Exception as e:
            res, skip = (
                dict(
                    cols=None,
                    black=None,
                    edge=None,
                    tag_dev=None,
                    black_cols=None,
                    kind='unmeasurable',
                    why=f'the margin could not be measured ({type(e).__name__}: {e})',
                ),
                0,
            )
    return _digest(res, skip, tagged, lm, path)


def band_rows(oy0, oy1, tm, raw_h):
    """(y0, y1): the rows one read must cover so that measure_rows finds OB_BAND_ROWS settled rows next to the rows
    oy0..oy1 that the read needs anyway: extended upward (rows above are decoded by any window read below them, at
    the price of copying them), and downward only when the top of the sensor stops it. Even rows."""
    need = OB_BAND_ROWS + OB_BAND_LEAD
    ymin = (int(tm) + OB_BAND_TOP + 1) & ~1
    y0 = max(ymin, min(oy0, oy1 - need)) & ~1
    y1 = max(oy1, min(y0 + need, int(raw_h))) & ~1
    return y0, y1


def measure_frame(read, path, lm, tm, raw_h, ph, tag):
    """(ob, black, note, extra) of a frame from the first rows below its top margin (the cheapest rows to decode).

    read(sx0, sy0, sx1, sy1) gives the mosaic window; lm, tm: the decoder's left and top margin; ph: 2 x 2 colour
    index; tag: the decoder's black level in colour order R, G, B, G2. ob: (x0, x1) of the read-noise strip or None;
    black: the 4 levels in the same colour order as tag; note: '' or why the tags stand in (also logged);
    extra: edge, tag_dev, black_cols, skip_rows for info()."""
    tagged = np.asarray(tag, np.float32)
    ptag = (tagged[0], tagged[1], tagged[3], tagged[2])  # R, G1, G2, B
    x1 = (int(lm) + OB_SCAN_PAST + 1) & ~1
    y0 = (int(tm) + OB_BAND_TOP) & ~1
    yend = min(int(raw_h) & ~1, y0 + OB_BAND_MAX)
    skip = 0
    if int(lm) <= 0 or yend - y0 < 4:
        res = dict(
            cols=None,
            black=None,
            edge=None,
            tag_dev=None,
            black_cols=None,
            kind='unmeasurable',
            why='the file has no left margin to measure',
        )
    else:
        try:
            m, y = None, y0
            while True:
                nxt = min(y + (OB_BAND_ROWS + OB_BAND_LEAD if m is None else OB_BAND_LEAD), yend)
                chunk = read(0, y, x1, nxt)
                m = chunk if m is None else np.vstack([m, chunk])
                y = nxt
                res, skip = _band(m, y0, ph, lm, ptag)
                if m.shape[0] - skip >= OB_BAND_ROWS or y >= yend:
                    break
        except Exception as e:  # a decoder failure on the margin rows: the tags stand in
            res = dict(
                cols=None,
                black=None,
                edge=None,
                tag_dev=None,
                black_cols=None,
                kind='unmeasurable',
                why=f'the margin could not be read ({type(e).__name__}: {e})',
            )
    return _digest(res, skip, tagged, lm, path)


def box_window(box, crop_left, crop_top, raw_w, raw_h):
    """sensor rectangles for an AF box given in embedded-JPEG px (x0, y0, x1, y1).

    crop_left, crop_top: sensor position of JPEG pixel (0, 0); raw_w, raw_h: sensor size.
    Returns (window, ob_rows): window = (sx0, sy0, sx1, sy1) of the analysis mosaic, ob_rows = (oy0, oy1)
    of the optical-black strip (take sensor columns ob_cols(left_margin) of those rows). All corners are even."""
    x0, y0, x1, y1 = (int(v) for v in box)
    # the study decoded box +- (MARGIN + OB_ROW_PAD) first and cut the window from it; same result here
    cy0 = max(0, (y0 - MARGIN - OB_ROW_PAD + crop_top) & ~1)
    cy1 = min(raw_h, (y1 + MARGIN + OB_ROW_PAD + crop_top + 1) & ~1)
    cx0 = max(0, (x0 - MARGIN - OB_ROW_PAD + crop_left) & ~1)
    cx1 = min(raw_w, (x1 + MARGIN + OB_ROW_PAD + crop_left + 1) & ~1)
    sx0 = max(cx0, (x0 - MARGIN + crop_left) & ~1)
    sy0 = max(cy0, (y0 - MARGIN + crop_top) & ~1)
    sx1 = min(cx1, (x1 + MARGIN + crop_left + 1) & ~1)
    sy1 = min(cy1, (y1 + MARGIN + crop_top + 1) & ~1)
    return (sx0, sy0, sx1, sy1), (cy0, cy1)


def raw_features(path, box, iso):
    """lum_features of a CR3's AF box (x0, y0, x1, y1 in embedded-JPEG px), read with rawpy (optional
    dependency). Test adapter: rawpy decodes the whole frame. rawpy has no ISO field, so the caller passes it."""
    import rawpy

    with rawpy.imread(path) as r:
        s = r.sizes
        pat = np.asarray(r.raw_pattern)
        desc = r.color_desc.decode()
        ph = np.empty((2, 2), np.int8)
        for y in range(2):
            for x in range(2):
                ph[(y + s.top_margin) % 2, (x + s.left_margin) % 2] = 'RGBG'.index(desc[pat[y, x]])
        raw = r.raw_image
        oc, blk, note, _ = measure_frame(
            lambda a, b, c, d: raw[b:d, a:c],
            path,
            s.left_margin,
            s.top_margin,
            s.raw_height,
            ph,
            [float(v) for v in r.black_level_per_channel],
        )
        (sx0, sy0, sx1, sy1), (oy0, oy1) = box_window(
            box, s.crop_left_margin, s.crop_top_margin, s.raw_width, s.raw_height
        )
        win = raw[sy0:sy1, sx0:sx1].copy()
        if oc is None:
            raise ValueError(f'no optical-black strip: {note}')
        ob = raw[oy0:oy1, oc[0] : oc[1]].copy()
    black = (blk[0], blk[1], blk[3], blk[2])  # measure_frame: R, G, B, G2 -> R, G1, G2, B
    obv = ob_variances(ob, ph, (oc[0], oy0))
    return lum_features(win, ph, black, obv, iso, origin=(sx0, sy0))
