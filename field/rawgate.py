# SPDX-License-Identifier: GPL-3.0-or-later
"""RAW step of the analysis pass and the scoring inputs of the merged model (field/merged.py).

Since merged10 (GATE_V g8) the Fusion Score reads the RAW, not the embedded JPEG. For every CR3 frame with a single AF
box (or, for a multi-point frame, a window: its Subject Fusion zone, since g12) this step makes two readings from the RAW file (the JPEG is not read):

  RAW Box     the library's box features (the C++ sharpness library, the same measurement as for the JPEG) on a grey image
              of the AF window made from the RAW: crxfast pruned decode (PRUNE_HF), full-resolution demosaic, camera-matrix
              luma and the Scoring Tone (field/rawcrop.py box_grey). Stored as the columns rb_* (box_features); rb_noise_sigma
              is the RAW noise of that grey image and the model's noise input.
  RAW Detail  lum_r2post and lum_z2_log10, and RAW Edge Width x_E, on the full decode of the window as before (features()).

There is no noise gate any more: every frame gets the main model. The Noise Anchor calibration (a threshold per camera setting)
is retired with it. J5 (the JPEG-only model of the box) is the fallback only for a frame with no RAW reading: a file that is not a
CR3, a decode that failed, a box under 32 px; the score says why (merged.why_j5). The No-Edge Rule is decided on the tiles of the
RAW box (merged_inputs).

GATE_V is stored in every row the step ran on (raw_gv); a change of the rules bumps it and af_field.CACHE_V.
"""

import logging
import math
import os
import time

from field import cutofflib, emptytarget
from field import rawcrop as _rawcrop  # BOX_SHRINK and shrink_tag for GATE_V (rawcrop does not import rawgate)

log = logging.getLogger(__name__)

NO_TARGET_WHY = 'No target: this frame has no single AF box and no subject is selected. Run subject detection (T) to rate it.'  # why of a frame with no target (the user's box or mask, or one camera AF box)
GATE_V = (
    'g24' + _rawcrop.shrink_tag() + ('' if os.environ.get('MAGPIE_RAW_ROUTE', '1').strip() != '0' else '+noroute')
)  # g24: the noise route (route_of): a frame whose own noise is clearly below the JPEG switch (own_ok, sn_ref < SN_JPEG_MAX / ROUTE_K, a measured JPEG box with a tone range, a box of RAW Box size) skips the RAW Box (rb_rc RB_SKIP, rb_* NaN); rows store raw_route ('jpeg' or 'both'); '+noroute' marks MAGPIE_RAW_ROUTE=0; g23: the RAW Box and the JPEG box also store the two-pass Box Edges (rb_es_q75_2p, lib_es_q75_2p: the geometric mean of es_q75 at the 120 and the 240 px tile, cppbox.box_edges_2p), which the Fusion Score reads as Box Edges; g22: the embedded JPEG box (merged14n) is used only when it holds a tone range (jpeg_reject: p99 - p1 >= 32 grey levels, median 32-223), else the RAW Box; rows store lib_jp_p1, lib_jp_med, lib_jp_p99 and mg_jpeg_reject; g21: the Box Shrink strength is k = rawcrop.BOX_SHRINK (1) at every ISO again (Gemini's dynamic Wiener attenuation of e61adc4 is removed; rows scored with it carry g20); g20: Spectral Cutoff (field/cutofflib.py): the RAW step also stores raw_cx (the 40-bin cross-spectrum sums S and V of the centred square, the window side and the mask flag) and raw_cut (the reading, cycles per sensor px; NaN when the window is under the minimum side or the library has no export); g19: a mask ROI (the Subject target: eye, head or mask) is read through its mask: Empty Target with the masked Tukey window, RAW Edge Width inside the mask (numpy reference), the box features still on the ROI bounding box (roi_mask 0); g18: Empty Target (field/emptytarget.py): the RAW step stores the target's shared green-pair structure (raw_td) and score_frames leaves a frame with no detail (or too noisy to tell) unrated, tg_state / tg_l / tg_u; g17: sn_ref also takes the frame's own measured slope (framenoise.line_ok) when the Frame Noise chain has none, so a whole folder with no trusted slope keeps the main model; g16: the RAW step also stores raw_full (white level minus the G1 black level) and score_frames writes rb_sn_ref, the Reference-Exposure Noise (sn_ref) the Fusion Score's Ln reads, from the frame's Frame Noise line and Dark Strip; rb_sn stays stored for display; g15: no clustered AF zone mode (a multi-point frame has no score without a selection, NO_TARGET_WHY); g14: no body constants: a frame with no noise line of its own is measured from its own file (framenoise.measure_file), else it has no RAW reading (STEP_NONE is 4 again); no silent fallbacks in _noise_read, noise_of and stored
# g13: RAW readings run for clustered AF zones; J5 strictly non-CR3/decode failure
# g2: Noise Anchor, the threshold calibrated per camera setting (calibrate);
# g3: no per-camera table: uncalibrated frames with fa_sn use ANCHOR_T, those without the ISO rule
# g4: the read-noise strip and the black level are measured on the left-margin pixels (rawfeat.ob_measure)
# g5: no ISO floor and no ISO rule: fa_sn against the threshold alone decides; no fa_sn: off
# g6: Noise Anchor ratio measured at equal RAW noise (srel) instead of equal ISO (CAL_V na2)
# g7: the RAW features are the ungated sums again (Edge Gated Cross left the rating pass; '+gx2' marks the switch)
# g8: no noise gate (every CR3 frame is read) and no Noise Anchor; + the RAW Box columns rb_* (RAW Box, Scoring Tone)
# g12: the RAW readings take a window (the Subject Fusion zone of a multi-point frame) in place of the AF box; rows of single-box frames are bit-identical to g11
# g11: RAW Edge Width is read only when the frame's own noise slope passes framenoise.own_ok (else NaN columns)
# g9: the RAW Box grey is the RAW Box shrink (the finest wavelet level shrunk by the noise model, rawcrop.BOX_SHRINK 1) in place
#     of the pruned decode: every rb_* value moves (rb_noise_sigma median 2.21 -> 2.69 on the 854 set); '+k<k>' marks another
#     strength (MAGPIE_RAW_BOX_SHRINK, '+k0' the pruned decode), on which the Fusion Score is not fitted
# g10: the Frame Noise pool is keyed on the third-stop f-number and the compression (raw_a_used of a frame that fails own_ok moves)
# +gx2: Edge Gated Cross mask variance uses the signal above the black level (+gx rows had the black level in it)
RB_KEYS = (
    'es_c50',
    'es_n50',
    'ob_q25',
    'ob_med',
    'ob_n',
    'tiles_c',
    'hf_n',
    'tx_ok',
    'p_tex',
    'es_q75',
    'noise_sigma',
    'tiles',
)  # library features kept for the RAW box (columns rb_<key>): cppmodel.KEYS, the tile steepness, the noise sigma, the tile count
RAW_COLS = (
    'lum_r2post',
    'lum_z2_log10',
    'raw_gate',
    'raw_why',
    'raw_dec',
    'raw_ms',
    'raw_gv',
    'raw_route',
    'raw_a',
    'raw_a_se',
    'raw_bins',
    'raw_mw',
    'raw_bg',
    'raw_full',
    'rb_sn_ref',
    'raw_contam',
    'raw_nbits',
    'raw_td',
    'raw_cx',
    'raw_cut',
    'raw_a_used',
    'raw_step',
    'raw_ew_x',
    'raw_ew_s',
    'raw_ew_se',
    'raw_ew_state',
    'raw_ew_core',
    'raw_ew_share',
    'rb_rc',
    'rb_ms',
    *(f'rb_{k}' for k in RB_KEYS),
    'rb_es_q75_2p',
)  # raw_a_used, raw_step and rb_sn_ref are written by score_frames (the Frame Noise chain), the rest by add_to_row
SN_REF_FRAC = 0.08262460383978454  # reference signal of Reference-Exposure Noise as a share of (white level - G1 black level): the median m_G / (white - black_G) over the 1285 pair-crop frames of eagle's calibration (notes/eagle/2026-10-18-rawnoise-blackstrip.md)
SN_REF_K = 30.328909648326253  # tone-unit calibration of sn_ref: the median of the Scoring Tone noise sigma over sqrt(a m + b_G) / m on the same frames, so sn_ref is in rb_sn's 8-bit units
EDGE_KEYS = (
    ('x_E', 'raw_ew_x'),
    ('ew_s', 'raw_ew_s'),
    ('ew_se', 'raw_ew_se'),
    ('ew_state', 'raw_ew_state'),
    ('ew_core', 'raw_ew_core'),
    ('ew_share', 'raw_ew_share'),
)  # (key of features() and stored(), row column): RAW Edge Width, read with the frame's own noise slope in the pass


def sn_ref_of(a, b_g, full):
    """Reference-Exposure Noise (sn_ref) of a frame in the 8-bit units of rb_sn: K sqrt(a m + b_G) / m at the fixed reference
    signal m = SN_REF_FRAC * full. a: the frame's noise slope (the Frame Noise chain's raw_a_used), b_g: the G1 Dark Strip read
    variance (raw_bg), full: white level minus the G1 black level, DN (raw_full). It reads the sensor state only, no image content,
    so it is flat inside a burst of one setting and rises monotonically with ISO. NaN when a, b_g or full is missing or not above 0"""
    try:
        a, b, full = float(a), float(b_g), float(full)
    except (TypeError, ValueError):
        return math.nan
    if not (math.isfinite(a) and math.isfinite(b) and math.isfinite(full) and a > 0 and b >= 0 and full > 0):
        return math.nan
    m = SN_REF_FRAC * full
    return SN_REF_K * math.sqrt(a * m + b) / m


def row_sn_ref(row):
    """sn_ref of a stored row: the frame's resolved noise slope (noise_of: the Frame Noise chain, which includes the folder pool
    and the model slope), else, when the chain has none, the frame's own measured slope if framenoise.line_ok passes (the own_ok
    texture and window tests are for the edge and detail readings; sn_ref follows sqrt(a m + b_G), so a slope with a few percent
    error moves it by half of that); with its Dark Strip variance (raw_bg) and raw_full. NaN when the row has no RAW reading, no
    usable slope at all, or was analysed before the column existed (GATE_V g16)"""
    from field import framenoise

    a, _st = noise_of(row)
    if not math.isfinite(a):
        own = dict(a=_f(row.get('raw_a')), a_se=_f(row.get('raw_a_se')), n_bins=_f(row.get('raw_bins')))
        if framenoise.line_ok(own):
            a = own['a']
    return sn_ref_of(a, _f(row.get('raw_bg')), _f(row.get('raw_full')))


def edge_fields(edge):
    """rawedge.read() result (or None) as the flat keys of EDGE_KEYS: NaN where there is no number, None for a missing
    state"""
    e = edge or {}
    num = lambda v: math.nan if v is None else float(v)
    return dict(
        x_E=num(e.get('x_E')),
        ew_s=num(e.get('s_hat')),
        ew_se=num(e.get('se')),
        ew_state=e.get('state'),
        ew_core=num(e.get('core')),
        ew_share=num(e.get('share')),
    )


WORKER_THREADS = max(1, int(os.environ.get('MAGPIE_CANON_RAW_THREADS', '1') or 1))  # crxfast threads per pool worker


class Unavailable(Exception):
    """the RAW features cannot be computed for this frame (the message says why)"""


def _f(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return math.nan
    return v


def gate(row):
    """(on, why) for a row: on when the frame is read from its RAW. Every CR3 frame is (no noise gate since GATE_V g8);
    add_to_row decides the files that are not CR3. why explains"""
    return True, 'every CR3 frame is read from its RAW'


# ---- Noise Anchor (retired since GATE_V g8) ----
#
# The Noise Anchor calibration (a fa_sn threshold per camera setting, measured without labels when a folder was opened) decided
# which frames got their RAW features. Every CR3 frame is read from its RAW now, so nothing is gated and nothing is
# calibrated. The constants stay because tools/visualize_raw_algos.py draws the retired curve; no runtime code reads them.

ANCHOR_T = 2.3
REF_A, REF_B, REF_S0 = 0.7738, 0.7390, 0.04960  # ln fa_ref = REF_A + REF_B ln(srel / REF_S0); REF_S0: srel at ISO 1600
RATIO_MIN, RATIO_MAX = 0.4, 1.0


def _box(row, window=None):
    """the box the RAW readings are taken on, image px (x0, y0, x1, y1). window: a box (x0, y0, x1, y1) that stands in for the AF
    box, whatever the AF mode (the Subject Fusion zone of a multi-point frame); None: the frame's single AF box. Raises
    Unavailable when there is none or it is empty"""
    if window is not None:
        b = [int(round(float(v))) for v in window]
        if len(b) != 4 or b[2] <= b[0] or b[3] <= b[1]:
            raise Unavailable('the window is empty')
        return tuple(b)
    try:
        b = [int(v) for v in str(row.get('af_boxes') or '').split(';')[0].split(',')]
    except ValueError:
        b = []
    if row.get('af_mode') != 'single' or len(b) != 4:
        raise Unavailable('the frame has no single AF box')
    if b[2] <= b[0] or b[3] <= b[1]:
        raise Unavailable('the camera recorded no AF area on this frame')
    return tuple(b)


def _noise_read(path, row, box_read=False, window=None):
    """the RAW read both features() and cal_raw() start from: one decode of the AF window's rows (plus the rows above
    them for the Frame Noise band) from sensor column 0, the Dark Strip measured on it, the read-noise variances and the
    Frame Noise estimate. -> dict(inf, window (sensor px), win (mosaic of the window), obv, est, box_read, ms_decode,
    ms_noise); raise Unavailable(why). box_read: when the RAW Box shrink is on (rawcrop.BOX_SHRINK, and the library has
    it), the decode is widened to the window of the RAW Box (rawcrop.shrink_box) so the same pixels serve it; the
    Dark Strip, the Frame Noise band and the window are slices of it, the same values as without the widening, and
    box_read is (mosaic, (X0, Y0)) of the whole read; otherwise box_read is None. window: _box's window"""
    from field import framenoise, rawcrop, rawfeat, rawfeat_cpp

    box = _box(row, window)
    if not str(path).lower().endswith('.cr3'):
        raise Unavailable('the file is not a CR3')
    ok, why = rawcrop.available()
    if not ok:
        raise Unavailable(why)
    if not framenoise.available():  # an older sharplib build: no per-frame noise slope, so no RAW readings
        raise Unavailable(framenoise.reason)
    t0 = time.perf_counter()
    got = _noise_read_facade(path, box, box_read)
    if got is not None:
        return got
    try:
        inf = rawcrop.info(path, measure=False)
        W, H = inf['sensor']
        (sx0, sy0, sx1, sy1), (oy0, oy1) = rawfeat_cpp.box_window(box, inf['crop'][0], inf['crop'][1], W, H)
        if sx1 - sx0 < 2 or sy1 - sy0 < 2:
            raise Unavailable('the AF box lies outside the sensor crop')
        tm, lm = inf['ob_extra']['margins']
        # a box within a few px of the image top reaches into the decoder's top margin rows, which band_rows never reads:
        # keep the window and its context rows below them (else the window slice starts at a negative row)
        ymin = (int(tm) + rawfeat.OB_BAND_TOP + 1) & ~1
        oy0, sy0 = max(oy0, ymin), max(sy0, ymin)
        if sx1 - sx0 < 2 or sy1 - sy0 < 2:
            raise Unavailable('the AF box lies outside the sensor crop')
        # one read: from column 0 (the dark strip and the lit edge are measured on it), the window's rows and the rows
        # above them up to OB_BAND_ROWS + OB_BAND_LEAD in all; the decoder reads those rows anyway
        by0, by1 = rawfeat.band_rows(oy0, oy1, tm, H)
        X1 = max(sx1, lm + rawfeat.OB_SCAN_PAST + 1) + 1 & ~1
        shared, ey0, eX1, ey1 = None, by0, X1, by1
        if box_read and rawcrop.BOX_SHRINK > 0 and rawcrop.shrink_available():
            reg = box_region(box, inf['crop'][2], inf['crop'][3])
            if reg is not None:  # widen the read to the RAW Box window: its rows are decoded anyway, only copied wider
                bx0, by0b, bx1, bby1 = rawcrop.shrink_box(reg[0], inf['crop'], inf['sensor'])
                ey0, eX1, ey1 = min(by0, by0b) & ~3, max(X1, bx1), max(by1, bby1)
        # full decode: model weights calibrated on full-decode features
        big = rawcrop.sensor(path, 0, ey0, eX1, ey1)
        m = big[by0 - ey0 : by1 - ey0, :X1]
        if (ey0, eX1, ey1) != (by0, X1, by1):
            shared = (big, (0, ey0))
        ob, blk, note, _ = rawfeat_cpp.measure_rows(m, by0, path, lm, inf['ph'], inf['ob_extra']['tag_black'])
        if ob is None:  # no measurable dark strip wide enough for the read noise
            raise Unavailable('no optical-black strip: ' + (note or 'the RAW reports no usable left margin'))
        o0, o1 = ob
        inf['black'] = (float(blk[0]), float(blk[1]), float(blk[3]), float(blk[2]))
        mband = m  # the whole read: the Frame Noise band
        m = m[oy0 - by0 : oy1 - by0]
        X0 = 0
    except rawcrop.Unavailable as e:
        raise Unavailable(str(e))
    t1 = time.perf_counter()
    win = m[sy0 - oy0 : sy1 - oy0, sx0 - X0 : sx1 - X0]
    ob = m[:, o0 - X0 : o1 - X0]
    obv = rawfeat_cpp.ob_variances(ob, inf['ph'], (o0, oy0))
    # Frame Noise: the noise slope a from the band read above (its rows above the window and the window's own,
    # the lit columns from the left margin), the AF window and 64 px around it left out
    xa = (lm + 2) & ~1
    red = rawfeat_cpp.plane_offsets(inf['ph'], (xa, by0))[0]
    est = framenoise.estimate(
        mband[:, xa:],
        (red[0] << 1) | red[1],
        inf['black'],
        float(inf['white']),
        obv,
        framenoise.exclusion(sx0, sy0, sx1, sy1, xa, by0),
    )
    t2 = time.perf_counter()
    return dict(
        inf=inf,
        window=(sx0, sy0, sx1, sy1),
        win=win,
        obv=obv,
        est=est,
        box_read=shared,
        ms_decode=1e3 * (t1 - t0),
        ms_noise=1e3 * (t2 - t1),
    )


def _noise_read_facade(path, box, box_read):
    """_noise_read through the imgcore facade (facade.raw_read: the same geometry, decode, Dark Strip, read-noise variances
    and Frame Noise in one call, the same numbers), or None when the facade is off or cannot serve the frame (then the
    Python path runs). Raises Unavailable as _noise_read does"""
    from field import facade, rawcrop, rawfeat_cpp

    if not facade.available():
        return None
    try:
        inf = rawcrop.info(path, measure=False)
        f = rawcrop._frame(path)
    except rawcrop.Unavailable:
        return None
    if not isinstance(f, rawcrop._CrxFrame):
        return None
    widen = bool(box_read and rawcrop.BOX_SHRINK > 0 and rawcrop.shrink_available())
    with f.dec:
        got = facade.raw_read(f, box, widen, rawcrop.THREADS)
    if got is None:
        return None
    r, read = got
    if r.why == facade.OUTSIDE:
        raise Unavailable('the AF box lies outside the sensor crop')
    lm = int(inf['ob_extra']['margins'][1])
    edge = int(r.ob_edge) if r.ob_edge >= 0 else None
    bc = (int(r.ob_black_cols[0]), int(r.ob_black_cols[1])) if r.ob_has_black else None
    note = rawfeat_cpp.ob_why_text(r.ob_why, lm, edge, bc)
    name = os.path.basename(path)
    if not r.black_measured:  # rawfeat._digest's log lines
        tag = inf['ob_extra']['tag_black']
        log.warning('%s: dark strip not measured (%s); black level from the decoder tags %s', name, note, list(tag))
    elif note:
        log.warning('%s: %s', name, note)
    if r.why == facade.NO_STRIP:
        raise Unavailable('no optical-black strip: ' + (note or 'the RAW reports no usable left margin'))
    inf['black'] = tuple(float(v) for v in r.black)
    sx0, sy0, sx1, sy1 = (int(v) for v in r.window)
    ey0 = int(r.read[1])
    est = dict(
        a=r.nf_a,
        a_se=r.nf_a_se,
        n_tiles=r.nf_tiles,
        n_bins=r.nf_bins,
        status=r.nf_status,
        resid=r.nf_resid,
        contam=r.nf_contam,
        b_g=r.nf_b_g,
        m_lo=r.nf_m_lo,
        m_hi=r.nf_m_hi,
        ms=r.nf_ms,
    )
    return dict(
        inf=inf,
        window=(sx0, sy0, sx1, sy1),
        win=read[sy0 - ey0 : sy1 - ey0, sx0:sx1],
        obv=[float(v) for v in r.obv],
        est=est,
        box_read=(read, (0, ey0)) if r.widened else None,
        ms_decode=float(r.ms_decode),
        ms_noise=float(r.ms_noise),
    )


ROUTE = (
    os.environ.get('MAGPIE_RAW_ROUTE', '1').strip() != '0'
)  # the noise route (MAGPIE_RAW_ROUTE=0: both boxes on every frame)
ROUTE_K = 1.25  # factor around merged.SN_JPEG_MAX: the route decides on the frame's own slope, the score may read the folder's
RB_SKIP = (
    -100.0
)  # rb_rc of a frame whose RAW Box the noise route left out (raw_route 'jpeg'): its JPEG box carries the inputs


def route_of(row, rd, box):
    """the noise route of a frame from its RAW read (rd: _noise_read): 'jpeg' when the frame's own noise slope passes
    framenoise.own_ok, its Reference-Exposure Noise sn_ref is below merged.SN_JPEG_MAX / ROUTE_K, its JPEG box was measured and
    holds a tone range (jpeg_reject '') and the box is large enough for a RAW Box (box_region): the score will read the JPEG box,
    so the RAW Box is not measured; else 'both' (both boxes, as without the route). Every RAW reading (RAW Detail, Empty
    Target, Spectral Cutoff, RAW Edge Width) is read as without the route. Decided on the frame alone (one-shot)"""
    from field import cppmodel, framenoise, merged

    est, inf = rd['est'], rd['inf']
    if box_region(box, inf['crop'][2], inf['crop'][3]) is None or not math.isfinite(_f(cppmodel.lib_level(row)[0])):
        return 'both'
    sx0, sy0 = rd['window'][:2]
    mean = plane_means(rd['win'], inf['ph'], (sx0, sy0), inf['black'])
    if mean is None:
        return 'both'
    own = dict(
        a=est['a'],
        a_se=est['a_se'],
        n_bins=est['n_bins'],
        contam=est['contam'],
        b_g=est['b_g'],
        m_w=0.5 * (mean[1] + mean[2]),
    )
    sn = sn_ref_of(est['a'], est['b_g'], float(inf['white']) - float(inf['black'][1]))
    if framenoise.own_ok(own) and math.isfinite(sn) and 0 < sn < merged.SN_JPEG_MAX / ROUTE_K and not jpeg_reject(row):
        return 'jpeg'
    return 'both'


RB_MARGIN = 32  # the library analyses the box plus this margin (boxbackend.cpp_box_measure.margin)


def box_region(box, cw, ch):
    """(Rd, ib, bx) of the AF box for the RAW box measurement: ib the box clipped to the crop cw x ch, Rd the decode
    region (ib plus RB_MARGIN, even origin: the Bayer phase), bx the box in Rd pixels, as fastframe does for the JPEG;
    None when the box is under 32 px a side after clipping"""
    ib = (max(0, box[0]), max(0, box[1]), min(cw, box[2]), min(ch, box[3]))
    if ib[2] - ib[0] < 32 or ib[3] - ib[1] < 32:
        return None
    Rd = (
        max(0, ib[0] - RB_MARGIN) & ~1,
        max(0, ib[1] - RB_MARGIN) & ~1,
        min(cw, ib[2] + RB_MARGIN),
        min(ch, ib[3] + RB_MARGIN),
    )
    return Rd, ib, (ib[0] - Rd[0], ib[1] - Rd[1], ib[2] - Rd[0], ib[3] - Rd[1])


_shrink_noted = set()  # why lines already logged (once per process)


def shrink_plan(est, obv, read=None):
    """the shrink argument of rawcrop.box_grey for a frame, or None for the pruned decode. None when the RAW Box shrink is
    off (rawcrop.BOX_SHRINK is 0, MAGPIE_RAW_BOX_SHRINK=0, a study switch) or when the frame has no usable noise slope
    (est['a'] not finite or not above 0: the Wiener gain cannot be formed; such a frame keeps the pruned decode). Raises
    Unavailable when the shrink is on and the crxfast build has no crxfast_shrink_hf (an old build: the frame gets no RAW
    reading and J5 scores it, with the reason; one log line). est: the Frame Noise estimate (framenoise.estimate); obv: the 4 Dark Strip read
    variances (R, G1, G2, B); read: (mosaic, (X0, Y0)) of the shared decode (_noise_read box_read), or None"""
    from field import rawcrop

    k = rawcrop.BOX_SHRINK
    if not k > 0:
        return None
    # the Fusion Score is fitted on the shrunk grey: no silent fallback to the pruned one
    if not rawcrop.shrink_available():
        if 'lib' not in _shrink_noted:
            _shrink_noted.add('lib')
            log.warning('RAW Box shrink is on but this crxfast build has no crxfast_shrink_hf: rebuild crxfast')
        raise Unavailable('this crxfast build has no crxfast_shrink_hf (the RAW Box shrink): rebuild crxfast')
    a = _f(est.get('a'))
    if not (math.isfinite(a) and a > 0):
        return None
    ov = [_f(v) for v in obv]
    if not all(math.isfinite(v) and v >= 0 for v in ov):
        return None
    return dict(a=a, obv=ov, k=k, read=read)


def box_features(path, box, iso, inf, shrink=None):
    """the library's box features of the RAW itself (RAW Box): a grey image of the AF window made from the pruned decode
    of the RAW (crxfast PRUNE_HF) or, with shrink, from the full decode with the finest wavelet level shrunk by the noise
    model (RAW Box shrink, proposed; shrink_plan), a full-resolution demosaic, the camera-matrix luma and the Scoring Tone
    (rawcrop.box_grey), measured by the same C++ library as the JPEG's. No JPEG pixel enters. box: (x0, y0, x1, y1) in
    JPEG pixels (the crop of the sensor); iso: the row's ISO; inf: rawcrop.info() of the frame with its black levels
    (the ones measured on the frame's own margin read in features()); shrink: shrink_plan() or None. -> dict(rb_rc 0
    when measured, rb_<RB_KEYS>, rb_ms); raises Unavailable(why) when the RAW window cannot be decoded; rb_rc is the
    library's negative status when the box is too small"""
    from field import cppbox, rawcrop

    cw, ch = inf['crop'][2], inf['crop'][3]
    reg = box_region(box, cw, ch)
    out = {f'rb_{k}': math.nan for k in RB_KEYS}
    out['rb_es_q75_2p'] = math.nan
    if reg is None:
        out.update(rb_rc=float(cppbox.E_SMALL), rb_ms=0.0)
        return out
    Rd, ib, bx = reg
    t0 = time.perf_counter()
    try:
        img = rawcrop.box_grey(path, Rd, black=inf['black'], shrink=shrink)
    except rawcrop.Unavailable as e:
        raise Unavailable(str(e))
    rc, f, be2p = cppbox.measure_u8_2p(img, bx, iso)
    out['rb_rc'] = float(rc)
    if rc == 0:
        d = f.as_dict()
        out.update({f'rb_{k}': _f(d.get(k)) for k in RB_KEYS})
        out['rb_es_q75_2p'] = be2p  # two-pass Box Edges (g23)
    out['rb_ms'] = 1e3 * (time.perf_counter() - t0)
    return out


def detect_edge_mask(win, ph, origin, a, obv, black, dilate_r=3, z_thresh=5.0, return_levels=False):
    """Detect edges on (R+B)/2 at z >= 5.0, dilated by 3 half-res px (6 sensor px). black: the frame's black levels in
    plane order R, G1, G2, B (inf['black']); the shot-noise variance a/2 * D uses the signal above the black level of
    the R and B planes (with the black level in D the variance was several times too large at high ISO).
    When return_levels is True, returns uint8 array where 0=background, 1=dilation padding, 2=core edge."""
    import numpy as np
    from field import rawfeat_cpp

    offs = rawfeat_cpp.plane_offsets(ph, origin)
    pr = [offs[p][0] for p in range(4)]
    pc = [offs[p][1] for p in range(4)]
    H2 = win.shape[0] // 2
    W2 = win.shape[1] // 2
    Rp = win[pr[0] : 2 * H2 : 2, pc[0] : 2 * W2 : 2].astype(np.float32)
    Bp = win[pr[3] : 2 * H2 : 2, pc[3] : 2 * W2 : 2].astype(np.float32)
    H_half = min(Rp.shape[0], Bp.shape[0])
    W_half = min(Rp.shape[1], Bp.shape[1])
    D = 0.5 * (Rp[:H_half, :W_half] + Bp[:H_half, :W_half])
    bD = (float(obv[0]) + float(obv[3])) / 4.0
    a_sig = float(a) / 2.0 if (math.isfinite(float(a)) and float(a) > 0) else 0.5

    x = np.arange(-3, 4, dtype=float)
    g = np.exp(-0.5 * x**2)
    g /= g.sum()
    dg = -x * g

    H, W = D.shape
    pad = 3
    Dp = np.pad(D, pad, mode='reflect')

    conv_g_y = sum(g[i] * Dp[i : i + H, :] for i in range(7))
    conv_dg_y = sum(dg[i] * Dp[i : i + H, :] for i in range(7))

    gx = sum(dg[j] * conv_g_y[:, j : j + W] for j in range(7))
    gy = sum(g[j] * conv_dg_y[:, j : j + W] for j in range(7))

    norm_k = float(np.sqrt(np.sum(g**2) * np.sum(dg**2)))
    blk_d = 0.5 * (float(black[0]) + float(black[3]))  # black level of D = (R + B) / 2
    var_d = np.maximum(a_sig * np.maximum(D - blk_d, 0.0) + bD, 1e-9)
    sd_filt = np.sqrt(var_d) * norm_k

    mag = np.hypot(gx, gy)
    z = mag / sd_filt
    edge = z >= z_thresh

    out = edge.copy()
    for di in range(-dilate_r, dilate_r + 1):
        for dj in range(-dilate_r, dilate_r + 1):
            if di * di + dj * dj <= dilate_r * dilate_r:
                out |= np.roll(np.roll(edge, di, 0), dj, 1)
    if return_levels:
        res = np.zeros(edge.shape, dtype=np.uint8)
        res[out] = 1
        res[edge] = 2
        return res
    return out.astype(np.uint8)


def plane_means(win, ph, origin, black):
    """the R, G1, G2, B plane means above black of a mosaic window (DN), or None when the window is under 8 x 8 px. The same
    numbers the C++ fine-detail call returned (exact integer plane sum over H2 x W2, minus the black level), which Frame Noise reads
    as m_w. win: the mosaic window; ph: the 2 x 2 colour phase (rawcrop.info()['ph']); origin: the window's (x, y) on the sensor;
    black: the black levels in plane order R, G1, G2, B"""
    import numpy as np

    from field import rawfeat

    H2, W2 = win.shape[0] // 2, win.shape[1] // 2
    if min(H2, W2) < 4:
        return None
    n = float(H2) * float(W2)
    return [
        float(np.sum(win[r : 2 * H2 : 2, c : 2 * W2 : 2], dtype=np.uint64)) / n - float(black[p])
        for p, (r, c) in enumerate(rawfeat.plane_offsets(ph, origin))
    ]


def plane_mask(mask, window, crop, shape):
    """a mask ROI on the green-plane grid of a RAW window -> bool image `shape` (rows // 2, cols // 2). mask: (x0, y0, x1, y1, bool)
    in image px (field/subject_cpu.unpack_mask, or field/roi.py's ROI); window: the window's (sx0, sy0) on the sensor; crop:
    (left, top) of the image on the sensor (rawcrop.info()['crop'][:2]). Plane px (i, j) is the sensor px (sy0 + 2 i + 1, sx0 + 2 j + 1)
    less the crop; a plane px outside the mask's box is False"""
    import numpy as np

    mx0, my0, mx1, my1, m = mask
    h2, w2 = shape
    ys = window[1] + 2 * np.arange(h2) + 1 - crop[1] - my0
    xs = window[0] + 2 * np.arange(w2) + 1 - crop[0] - mx0
    oy, ox = (ys >= 0) & (ys < my1 - my0), (xs >= 0) & (xs < mx1 - mx0)
    out = np.zeros((h2, w2), bool)
    if oy.any() and ox.any():
        out[np.ix_(oy, ox)] = np.asarray(m, bool)[np.ix_(ys[oy], xs[ox])]
    return out


def features(path, row, window=None, mask=None):
    """the RAW readings of the frame's AF box: dict(edge fields, rb, backend, decoder, window, noise, td, ms); rb is the
    RAW Box (box_features: the library's features of the RAW grey image, keys rb_*; raises Unavailable when its window
    cannot be decoded); td is the Empty Target reading; cx the Spectral Cutoff reading (cutofflib.read; None without the library export or under the minimum side); edge is the RAW Edge Width reading of the same window (field/rawedge.read, with the frame's own noise slope when it
    passes framenoise.own_ok; None when that is unusable or not trusted); raise Unavailable(why). One decode covers the analysis window and the optical-black
    strip (the same rows).
    window: _box's window (the zone of a multi-point frame; a mask ROI's bounding box). mask: a mask ROI (x0, y0, x1, y1, bool) in
    image px: the Empty Target and the RAW Edge Width are read inside it (plane_mask); the RAW Box stays on the window
    (the library has no masked box export yet)"""
    from field import framenoise, rawedge, rawfeat_cpp

    rd = _noise_read(path, row, box_read=True, window=window)
    route = (
        route_of(row, rd, _box(row, window)) if ROUTE else ''
    )  # the noise route: the RAW Box only where the score reads it
    inf, est, obv, win = rd['inf'], rd['est'], rd['obv'], rd['win']
    sx0, sy0, sx1, sy1 = rd['window']
    # RAW Box: the pruned decode of its own, or (RAW Box shrink on) the shared full decode with the finest level shrunk;
    # left out on the JPEG route (the score reads the JPEG box there)
    if route == 'jpeg':
        rb = {f'rb_{k}': math.nan for k in RB_KEYS}
        rb.update(rb_rc=RB_SKIP, rb_ms=0.0, rb_es_q75_2p=math.nan)
    else:
        rb = box_features(
            path, _box(row, window), _f(row.get('iso')), inf, shrink=shrink_plan(est, obv, rd['box_read'])
        )
    t2 = time.perf_counter()

    lum = None
    try:
        lum = rawfeat_cpp.lum_features(
            win, inf['ph'], inf['black'], obv, float(est['a']), origin=(sx0, sy0), mark_exact=True
        )
    except Exception:
        lum = None
    # the plane means: the C++ fine-detail call's exact ones when it ran, else plane_means (the same numbers)
    mean = lum['mean'] if lum and lum.get('mean_exact') else plane_means(win, inf['ph'], (sx0, sy0), inf['black'])
    if (
        mean is None
    ):  # a window under 8 x 8 px is too small for the RAW readings, as it was for the old fine-detail features
        raise Unavailable('the AF box window is too small for the RAW readings')
    pm = None if mask is None else plane_mask(mask, (sx0, sy0), inf['crop'][:2], (win.shape[0] // 2, win.shape[1] // 2))
    try:  # Empty Target: the shared green-pair structure of the window (a failed reading leaves the rule undecided)
        td = emptytarget.measure(win, inf['ph'], (sx0, sy0), inf['black'], mask=pm)
    except Exception:
        td = None
    cx = None
    if (
        cutofflib.available()
    ):  # Spectral Cutoff: the centred square of the window (the mask's bounding box for a mask ROI)
        try:
            cx = cutofflib.read(win, inf['ph'], (sx0, sy0), inf['black'], _f(row.get('iso')))
        except Exception:  # an advisory reading must not lose the row
            cx = None
    noise = dict(
        iso=_f(row.get('iso')),
        a=est['a'],
        a_se=est['a_se'],
        n_bins=est['n_bins'],
        m_w=0.5 * (mean[1] + mean[2]),
        b_g=est['b_g'],
        contam=est['contam'],
        nbits=int(inf['nbits']),
    )
    own = framenoise.own_ok(noise)
    # RAW Edge Width: the frame's own slope when it passes own_ok, or when line_ok passes and margin is clean (contam >= 0.85)
    edge_ok = own or (framenoise.line_ok(noise) and _f(noise.get('contam')) >= 0.85)
    t3 = time.perf_counter()
    edge = None
    if edge_ok:
        try:
            edge = rawedge.read(win, inf['ph'], (sx0, sy0), float(est['a']), obv, inf['black'], inf['white'], mask=pm)
        except Exception:  # a failed edge reading must not lose the two features
            edge = None
    t4 = time.perf_counter()
    return dict(
        **edge_fields(edge),
        lum_r2post=_f(lum.get('lum_r2post')) if lum else None,
        lum_z2_log10=_f(lum.get('lum_z2_log10')) if lum else None,
        rb=rb,
        backend=rawfeat_cpp.backend(),
        decoder=inf['backend'],
        window=[sx0, sy0, sx1, sy1],
        full=float(inf['white']) - float(inf['black'][1]),
        noise=noise,
        td=td,
        cx=cx,
        masked=mask is not None,
        route=route,
        ms=dict(
            decode=rd['ms_decode'],
            noise=rd['ms_noise'],
            features=1e3 * (t3 - t2),
            edge=1e3 * (t4 - t3),
            box=rb['rb_ms'],
        ),
    )


def worker_init():
    """pool worker: WORKER_THREADS crxfast threads per window decode (the pool already fills the cores)"""
    from field import rawcrop

    rawcrop.THREADS = WORKER_THREADS


def add_to_row(path, row, window=None, mask=None, keep=False):
    """the analysis-pass step for a cpp row of a single-box frame: the RAW readings of every CR3 frame (no gate since GATE_V g8),
    as row columns RAW_COLS (raw_gate 'on' / 'off' / 'fail'; raw_why the reason; the rb_* columns NaN unless
    computed). The RAW Box (rb_*: the library's features of the RAW grey image, box_features) is what the Fusion Score reads.
    The frame's open RAW handle is dropped afterwards (one frame per call). Frame Noise: the row also gets the frame's own
    noise estimate (raw_a, raw_a_se, raw_bins, raw_mw, raw_bg, raw_contam, raw_nbits), the Empty Target reading (raw_td), the Spectral Cutoff (raw_cx, raw_cut) and the
    RAW Edge Width reading made with that slope (raw_ew_*; the x_E, s and se columns stay NaN where the state is none or
    lowsnr). window, mask: as features (a mask ROI). keep: leave the frame open with the facade's kept reads (at most rawcrop.KEEP frames) instead of dropping it, for a caller that re-rates the same frame (track.measure). RAW Detail (lum_r2post, lum_z2_log10 of features()) is stored: it has no weight of its own, but merged._box_z reads lum_z2_log10 (the z_x_E fill of a frame with no edge reading) and the ramp reads raw_cut."""
    nan = math.nan
    out = dict(lum_r2post=nan, lum_z2_log10=nan, raw_dec='', raw_ms=nan, raw_gv=GATE_V, raw_route='')
    out.update({col: ('' if col == 'raw_ew_state' else nan) for _, col in EDGE_KEYS})
    out.update(
        raw_td='',
        raw_cx='',
        raw_cut=nan,
        rb_rc=nan,
        rb_ms=nan,
        raw_full=nan,
        rb_sn_ref=nan,
        rb_es_q75_2p=nan,
        **{f'rb_{k}': nan for k in RB_KEYS},
    )
    on, why = gate(row)
    if not str(path).lower().endswith('.cr3'):
        on, why = False, 'not a CR3 (the RAW readings decode CR3 only)'
    if not on:
        out.update(raw_gate='off', raw_why=why)
    else:
        t0 = time.perf_counter()
        try:
            f = features(path, row, window=window, mask=mask)
            nz = f['noise']
            out.update(
                lum_r2post=f.get('lum_r2post') if f.get('lum_r2post') is not None else nan,
                lum_z2_log10=f.get('lum_z2_log10') if f.get('lum_z2_log10') is not None else nan,
                raw_dec=f['decoder'],
                raw_gate='on',
                raw_why=why,
                raw_a=nz['a'],
                raw_a_se=nz['a_se'],
                raw_bins=nz['n_bins'],
                raw_mw=nz['m_w'],
                raw_bg=nz['b_g'],
                raw_full=f['full'],
                raw_contam=nz['contam'],
                raw_nbits=nz['nbits'],
                raw_td=emptytarget.pack(f['td']),
                raw_cx=cutofflib.pack(f['cx'], f['masked']),
                raw_cut=cutofflib.cut_of(f['cx']['S'], f['cx']['V'])[0] if f['cx'] else nan,
            )
            out.update(f['rb'])
            out['raw_route'] = f.get('route') or ''
            out.update({col: f[k] for k, col in EDGE_KEYS if f[k] is not None and f[k] == f[k]})  # NaN stays unset
        except Unavailable as e:
            out.update(raw_gate='fail', raw_why=f'no RAW reading: {e}')
        except Exception as e:  # a decoder or library error must not lose the row
            out.update(raw_gate='fail', raw_why=f'no RAW reading: the RAW decode or the library failed ({e})')
        out['raw_ms'] = 1e3 * (time.perf_counter() - t0)
        if not keep:  # keep: the caller re-rates this frame soon (track.measure): its open frame and kept reads stay
            try:
                from field import rawcrop

                with rawcrop._lock:
                    rawcrop._frames.clear()
            except Exception:
                pass
    row.update(out)
    return row


def target_state(row, a=None):
    """(state, L, U) of the Empty Target rule for a row: state '' (detail, or the rule cannot decide: no reading, no Frame Noise
    slope), 'empty' or 'noisy' (emptytarget.decide). a: the frame's resolved Frame Noise slope (NaN or None: noise_of(row))"""
    td = emptytarget.unpack(row.get('raw_td', ''))
    if td is None:
        return '', math.nan, math.nan
    if a is None or not math.isfinite(a):
        a = noise_of(row)[0]
    return emptytarget.decide(td, a, _f(row.get('raw_bg')))


def noise_of(row):
    """(a, step) the Frame Noise chain gave this row's frame: the resolved values score_frames wrote (raw_a_used,
    raw_step), else the frame's own slope when it passes step 1; (NaN, STEP_NONE) otherwise"""
    from field import framenoise

    a, st = _f(row.get('raw_a_used')), _f(row.get('raw_step'))
    if math.isfinite(a) and st in (framenoise.STEP_FRAME, framenoise.STEP_POOL, framenoise.STEP_SLOPE):
        return a, int(st)
    own = dict(
        iso=_f(row.get('iso')),
        a=_f(row.get('raw_a')),
        a_se=_f(row.get('raw_a_se')),
        n_bins=_f(row.get('raw_bins')),
        m_w=_f(row.get('raw_mw')),
        b_g=_f(row.get('raw_bg')),
        contam=_f(row.get('raw_contam')),
    )
    if framenoise.own_ok(own):
        return own['a'], framenoise.STEP_FRAME
    return math.nan, framenoise.STEP_NONE


def stored(row):
    """the RAW features stored in a row by add_to_row: (features dict or None, why or None); (None, None) when
    the row has no gate result (a row from another backend, or not a single-box frame). The features follow the
    frame's noise slope from the Frame Noise chain (noise_of); the RAW Edge
    Width reading (x_E, ew_s, ew_se, ew_state, ew_core, ew_share; NaN / None where the frame has none) is the one the
    pass made with the frame's own slope; features also carries noise_a and noise_step (the step's name)"""
    from field import framenoise

    g = row.get('raw_gate')
    if g not in ('on', 'off', 'fail'):
        return None, None
    if g != 'on':
        return None, row.get('raw_why') or 'no RAW features'
    a, step = noise_of(row)
    if not math.isfinite(a):
        return (
            None,
            'no noise slope for this frame: its own estimate is not usable (a box as wide as the frame leaves no pixels outside it to read the noise from) and no frame of its settings has one',
        )
    ew = {k: _f(row.get(col)) for k, col in EDGE_KEYS}
    st = row.get('raw_ew_state')
    ew['ew_state'] = st if isinstance(st, str) and st else None  # a missing cell reads back as NaN
    return dict(
        **ew,
        lum_r2post=_f(row.get('lum_r2post')),
        lum_z2_log10=_f(row.get('lum_z2_log10')),
        decoder=row.get('raw_dec'),
        ms=row.get('raw_ms'),
        why=row.get('raw_why'),
        noise_a=a,
        noise_step=framenoise.STEP_NAMES[step],
        stored=True,
    ), None


def raw_box_why(r):
    """why row r has no RAW Box reading (cppmodel.has_raw_box false): the step's own reason when it did not run or failed,
    else the box size or the row's age"""
    g = r.get('raw_gate')
    if g in ('off', 'fail'):
        return r.get('raw_why') or 'no RAW reading'
    if g == 'on' and _f(r.get('rb_rc')) == RB_SKIP:
        return 'the noise route left the RAW Box out: the JPEG box carries the box inputs at this noise'
    if g == 'on':
        return 'the AF box is under 32 px: the RAW Box is not measured'
    return 'the row was analysed before the RAW step (clear the cache to analyse the folder again)'


def detail_snr_of(row, a=None, b=None):
    """(tdm, tdf) the Detail SNR of a row (emptytarget.detail_snr): its stored Empty Target reading raw_td over the noise line var = a m + b
    of the frame, a = raw_a_used (a: the caller's line, as the Pair Rating passes the frame's), b = raw_bg (b: the caller's). NaN for a
    band when the row has no reading or no usable noise line"""
    td = emptytarget.unpack(row.get('raw_td', ''))
    if td is None:
        return math.nan, math.nan
    if a is None or not math.isfinite(a):
        a = noise_of(row)[0]
    return emptytarget.detail_snr(td, a, _f(row.get('raw_bg')) if b is None else b)


def jpeg_box(sn_ref, iso):
    """True when a frame takes its box inputs from the embedded JPEG box (merged14n): when its Reference-Exposure Noise sn_ref is finite
    and positive, sn_ref < merged.SN_JPEG_MAX (the noise rule, about ISO 1600 on the R5 Mark II); else the old EXIF ISO rule, ISO <
    merged.JPEG_ISO_MAX, False for an unknown ISO. Decided per frame"""
    from field import merged

    s = _f(sn_ref)
    if math.isfinite(s) and s > 0:
        return s < merged.SN_JPEG_MAX
    v = _f(iso)
    return math.isfinite(v) and 0 < v < merged.JPEG_ISO_MAX


JPEG_RANGE_MIN = (
    32  # grey levels: the JPEG box needs p99 - p1 at least this to hold a tone range (display units, not px)
)
JPEG_MED_LO, JPEG_MED_HI = 32, 223  # grey levels: and its median inside this span (not a near-black or near-white box)


def jpeg_reject(r):
    """why the embedded JPEG box of row r cannot carry the box inputs, '' when it can: its grey range p99 - p1 is under JPEG_RANGE_MIN
    or its median is outside JPEG_MED_LO..JPEG_MED_HI (an under- or over-exposed target: the 8-bit JPEG has lost the detail, so its
    box readings measure the quantisation, not the image; the RAW Box does not have that limit). A row with no tone columns (analysed
    before GATE_V g22) is not rejected: nothing says its box is empty"""
    p1, med, p99 = _f(r.get('lib_jp_p1')), _f(r.get('lib_jp_med')), _f(r.get('lib_jp_p99'))
    if not (math.isfinite(p1) and math.isfinite(med) and math.isfinite(p99)):
        return ''
    if p99 - p1 < JPEG_RANGE_MIN:
        return f'tone range {p99 - p1:.0f} grey levels (under {JPEG_RANGE_MIN})'
    if not JPEG_MED_LO <= med <= JPEG_MED_HI:
        return f'median grey {med:.0f} (outside {JPEG_MED_LO}-{JPEG_MED_HI})'
    return ''


def merged_inputs(r, rawf=None):
    """(features, RAW features or None, why): the merged model's inputs of one cpp row, read from the row's columns. With a RAW Box
    (cppmodel.has_raw_box) fa_p is the box-only p of the RAW Box features, fa_tile75 its Diffraction-Corrected steepness of the
    sharpest tiles (es_q75), sn_ref the frame's Reference-Exposure Noise (row_sn_ref: its Frame Noise slope and Dark Strip at a fixed
    exposure, not the box's own noise sigma rb_sn): the main model. Without a RAW Box (a file that is not a CR3, a failed decode, a box
    under 32 px, or a row analysed before the RAW step) or without a noise slope sn_ref is None, the model is the JPEG fallback J5, and why says why. The other
    inputs: x_E (RAW Edge Width, raw_ew_x), es_n50 (rb_es_n50 of the RAW Box, else lib_es_n50; no diffraction correction), gd_z (the
    column mg_gd: Green Detail of a registered frame of a complete burst, regdetail.apply) and bl_rel (Burst Octaves), the last two
    missing until the registration pass has run, and airy, the frame's diffraction disc in sensor px from its f-number and sensor
    (EXIF: fnum, sensor_diag, img_w, img_h). A frame with no box p or no measurable edge tile (the No-Edge Rule) or beyond the Noise
    Ceiling is still scored and ranked: the missing inputs stand at the training medians (merged._z), why holds the cap reason and
    the level is at most likely (merged.cap_why). rawf is returned as passed (it only fills lum_z2_log10 and lum_r2post when the row has none: RAW Detail has no weight in the sum, but merged._box_z reads lum_z2_log10). merged14: tdm and tdf (the Detail SNR, detail_snr_of) from raw_td and the frame's noise line; merged14n: when
    the frame's sn_ref is below merged.SN_JPEG_MAX (the ISO rule, ISO below merged.JPEG_ISO_MAX, when sn_ref is missing; jpeg_box) a frame with a RAW Box takes fa_p (cppmodel.lib_level), fa_tile75 (diffraction.tile75) and es_n50
    (lib_es_n50) from the embedded JPEG box and is marked box_src 'jpeg' (merged._box_z reads them against J5's mu and sd); sn_ref, x_E
    and the Detail SNR stay RAW"""
    from field import cppmodel, merged

    lp, _, tile, _sn = cppmodel.scoring_box(r)
    raw_box = cppmodel.has_raw_box(r)
    skipped = cppmodel.raw_box_skipped(r)  # the noise route read the JPEG box only (raw_route 'jpeg')
    sn = (
        row_sn_ref(r) if raw_box or skipped else math.nan
    )  # the frame's Reference-Exposure Noise, not the box's own noise sigma (rb_sn)
    feats = dict(fa_p=lp, fa_tile75=tile, sn_ref=sn if math.isfinite(sn) else None)
    es = _f(r.get('rb_es_n50')) if raw_box else math.nan
    if not math.isfinite(es):
        es = _f(r.get('lib_es_n50'))
    feats['box_src'] = 'raw'
    feats['jpeg_reject'] = ''
    if skipped or (raw_box and jpeg_box(sn, r.get('iso'))):  # merged14n: the JPEG box when sn_ref < SN_JPEG_MAX ...
        feats['jpeg_reject'] = jpeg_reject(r)  # ... and it holds a tone range (g22), else the RAW Box
        if skipped and not jpeg_box(sn, r.get('iso')):  # the route decided on the own slope, the score reads the pool's
            feats['route_mismatch'] = True
        if (
            not feats['jpeg_reject'] or skipped
        ):  # a skipped RAW Box leaves the JPEG box (the route checked its tone range)
            from field import diffraction

            feats.update(
                fa_p=cppmodel.lib_level(r)[0], fa_tile75=diffraction.tile75(r, 'lib_es_q75_2p'), box_src='jpeg'
            )
            es = _f(r.get('lib_es_n50'))
    feats['es_n50'] = es if math.isfinite(es) else None
    feats['x_E'] = _f(r.get('raw_ew_x'))
    feats['ew_s'] = _f(r.get('raw_ew_s'))
    feats['ew_se'] = _f(r.get('raw_ew_se'))
    feats['ew_state'] = r.get('raw_ew_state')
    feats['fa_tiles'] = _f(r.get('fa_tiles'))
    feats['box_mb'] = _f(r.get('box_mb'))
    feats['box_mb_dir'] = _f(r.get('box_mb_dir'))
    feats['box_es_dirs'] = r.get('box_es_dirs')
    feats['blur_px'] = _f(r.get('blur_px'))
    feats['blur_lvl'] = r.get('blur_lvl')
    feats['blur_dir'] = _f(r.get('blur_dir'))
    ll = _f(r.get('l_lens'))
    feats['l_lens'] = ll if math.isfinite(ll or math.nan) else 0.0
    z2 = _f(r.get('lum_z2_log10'))
    r2 = _f(r.get('lum_r2post'))
    if rawf:
        if not math.isfinite(z2 or math.nan) and 'lum_z2_log10' in rawf:
            z2 = _f(rawf['lum_z2_log10'])
        if not math.isfinite(r2 or math.nan) and 'lum_r2post' in rawf:
            r2 = _f(rawf['lum_r2post'])
    feats['lum_z2_log10'] = z2 if math.isfinite(z2 or math.nan) else None
    feats['lum_r2post'] = r2 if math.isfinite(r2 or math.nan) else None
    feats['tdm'], feats['tdf'] = (v if math.isfinite(v) else None for v in detail_snr_of(r))
    cut = _f(r.get('raw_cut'))
    feats['raw_cut'] = cut if math.isfinite(cut or math.nan) else None
    feats['c_zc'] = cutofflib.coarse_z(
        cutofflib.unpack(r.get('raw_cx', ''))
    )  # level v3: the cutoff's content reference (log10 z)
    feats['gd_z'] = _f(r.get('mg_gd'))
    feats['bl_rel'] = _f(r.get('bl_rel'))
    feats['airy'] = merged.airy_px(r.get('fnum'), r.get('sensor_diag'), r.get('img_w'), r.get('img_h'))
    why = None if raw_box or skipped else raw_box_why(r)
    return feats, rawf, why


PARITY_KEYS = (
    'lum_z2_log10',
    'lum_r2post',
    'ew_s',
    'ew_se',
    'ew_state',
    'fa_tiles',
    'raw_cut',
    'c_zc',
    'l_lens',
    'box_mb',
    'box_mb_dir',
    'box_es_dirs',
)  # the inputs beyond the box terms that merged.burst_explain reads (RAW Detail, RAW Edge Width, smear anisotropy): every scoring path carries them


def parity_inputs(r):
    """the PARITY_KEYS of one measured row (a measure() row_out, or the JSON copy of it a Subject zone holds), as merged_inputs reads them from
    the columns: a Pair Rating crop and a Subject zone take them from here, so they reach the same path and level as an AF-box row on the
    same pixels. r: the row dict -> dict of those keys"""
    f = merged_inputs(r)[0]
    return {k: f.get(k) for k in PARITY_KEYS}


def burst_keys(df):
    """the scoring group of every row of a scored table, as a float array: the burst id. Each target's table holds only its own frames
    (the AF target's table every frame on its camera AF box, the Subject target's the frames that have a selection, on their zone;
    field/score_target.py), so a burst in a table never mixes two readings and no frame is held apart from its burst: the frames of
    one burst of the table are scored, registered and ranked as one burst. df: the table (column burst; a table without one is one
    burst)"""
    import numpy as np

    return df['burst'].to_numpy(float) if 'burst' in df else np.zeros(len(df))


def resolve_noise(recs):
    """the Frame Noise a of every row of a scored table and the chain step that gave it (framenoise.resolve over the table's RAW
    frames, the pools and slopes taken from its step-1 frames) -> (a_used float array, step int array), NaN and 0 for a row that
    has no RAW reading. recs: the rows as dicts (columns iso, Model, ShutterMode, raw_nbits, Quality, fnum, raw_a, raw_a_se,
    raw_bins, raw_mw, raw_bg, raw_contam, raw_gate), or the table itself. The chain is
    per target: score_frames runs it on the table of one target"""
    import numpy as np
    from field import framenoise

    if hasattr(recs, 'to_dict'):
        recs = recs.to_dict('records')
    n = len(recs)
    on = [i for i in range(n) if recs[i].get('raw_gate') == 'on']
    keyed = [
        dict(
            iso=_f(recs[i].get('iso')),
            model=recs[i].get('Model'),
            shutter=recs[i].get('ShutterMode'),
            nbits=_f(recs[i].get('raw_nbits')),
            quality=recs[i].get('Quality'),
            fnum=_f(recs[i].get('fnum')),
            a=_f(recs[i].get('raw_a')),
            a_se=_f(recs[i].get('raw_a_se')),
            n_bins=_f(recs[i].get('raw_bins')),
            m_w=_f(recs[i].get('raw_mw')),
            b_g=_f(recs[i].get('raw_bg')),
            contam=_f(recs[i].get('raw_contam')),
        )
        for i in on
    ]
    a_used, step = framenoise.resolve(keyed)
    A, STEP = np.full(n, np.nan), np.zeros(n, int)
    for k, i in enumerate(on):
        A[i], STEP[i] = a_used[k], (step[k] if math.isfinite(a_used[k]) else 0)
    return A, STEP


def score_frames(df):
    """the merged12 Fusion Score of the frames of a scored table (after burst.analyse: the burst ids are known), as the columns
    mg_p (the absolute score S / 100, the shown score: the page shows 100 x mg_p without a % sign), mg_p_lvl (the chance of the Sharp level, a diagnostic), mg_e and mg_uabs (log2 px: the estimate over the system limit, the burst-anchored blur estimate u_abs), mg_rank (the burst order: the competition rank of mg_p within the frame's burst, 1 = highest S, equal S = equal rank, so every frame that reads 100 is rank 1; NaN for a frame with no score; no other reading breaks a tie, and no other frame of the burst enters S),
    mg_level ('sharp' / 'likely' / 'soft' / 'verysoft' from merged.burst_explain, 'unsure' for a frame that errored, '' for a
    frame that is not scored here), mg_box_src ('jpeg' when the box inputs came from the embedded JPEG because the frame's Reference-Exposure Noise is below 1.70 (about ISO 1600 on the R5 Mark II), else 'raw'), mg_cap (the cap reason, '' when the level is not capped: no edge tile, or noise above the
    fitted range), mg_airy (the diffraction disc of the frame in sensor px) and mg_ex (the whole merged.burst_explain dict of the frame, for the
    Library View's rows; the viewer keeps it beside the frames and does not serve it). The score of a frame reads only the frame (one-shot); the frames are grouped per burst (burst_keys: df['burst'], where
    one burst when the column is missing) only to rank them by S. A frame with no measurable edge tile or beyond the Noise Ceiling is capped at likely.
    Only cpp rows of single-box frames get a score (fa_p is the box-only p of the RAW Box, cppmodel.scoring_box); a multi-point frame with
    a Subject Fusion zone counts as a single-box frame: field/subject_target.py gives its row the zone's measurements and af_mode 'single'.
    A frame whose target has no detail (Empty Target, field/emptytarget.py: tg_state 'empty', or 'noisy' when the noise hides it, with tg_l / tg_u the bounds) is unrated: no score,
    mg_why says why, and it does not join its burst's statistics.
    Level v3 (the default, field/levelv3.py; MAGPIE_LEVEL=off is the merged27 level) leaves a frame it cannot measure unrated: no score, no rank, mg_why says why; a not-measurable frame reads the level noedge.
    The other rows keep the backend's own model (mg_p NaN, with mg_why saying why). A frame whose box has no data at all (the library
    gave no steepness) is errored: no score, level 'unsure'. The columns mg_gd (Green Detail the model reads)
    and bl_rel (Burst Octaves) are read when present (regdetail.apply writes them and calls this again)"""
    import numpy as np
    from field import cppmodel, diffraction, merged

    n = len(df)
    P, MOD, WHY = np.full(n, np.nan), np.full(n, '', object), np.full(n, '', object)
    RK = np.full(n, np.nan)  # mg_rank: the competition rank of S within the burst
    PL, EE, UA = np.full(n, np.nan), np.full(n, np.nan), np.full(n, np.nan)  # p_lvl, e, u_abs
    LV, CAP, AIRY = np.full(n, '', object), np.full(n, '', object), np.full(n, np.nan)
    EX = np.full(n, None, object)
    JR = np.full(
        n, '', object
    )  # jpeg_reject: why the JPEG box was not used while the noise rule chose it ('' when it was used or not chosen)
    TL75 = np.full(
        n, np.nan
    )  # mg_tile75: the Box Edges reading (fa_tile75) the score read, of the box_src source (the stored fa_tile75 column is the JPEG box's)
    BS = np.full(n, '', object)  # box_src of the inputs the score read ('raw' / 'jpeg'; '' unscored)
    TG, TL, TU = np.full(n, '', object), np.full(n, np.nan), np.full(n, np.nan)  # Empty Target state, L, U
    cpp = (df['box_backend'] == 'cpp').to_numpy() if 'box_backend' in df else np.zeros(n, bool)
    single = (df['af_mode'] == 'single').to_numpy() if 'af_mode' in df else np.zeros(n, bool)
    cols = [
        c
        for c in df.columns
        if c.startswith(cppmodel.PREFIX)
        or c in merged.JPEG
        or c in RAW_COLS
        or c in diffraction.INPUTS
        or c
        in (
            'iso',
            'fa_tiles',
            'Model',
            'ShutterMode',
            'Quality',
            'mg_gd',
            'bl_rel',
            'box_mb',
            'box_mb_dir',
            'box_es_dirs',
            'blur_px',
            'blur_lvl',
            'blur_dir',
            'fn_a',
            'fn_step',
        )
    ]
    recs = df[cols].to_dict('records')
    # Frame Noise: one a per RAW frame from the chain over the table's frames (frame, pool of its settings and f-number, slope). The
    # chain is per target: a frame's own a is measured in the target's window (the AF box, or the Subject zone), and its pool is the
    # a of the same target's other frames
    on = [i for i in range(n) if recs[i].get('raw_gate') == 'on']
    A, STEP = resolve_noise(recs)
    for i in on:  # a row that carries its frame's own Frame Noise line (fn_a, fn_step: the Subject ROI of a frame, whose window leaves no
        # pixels to read noise from) keeps it: the noise line is a property of the frame, not of the ROI
        fa, fs = _f(recs[i].get('fn_a')), _f(recs[i].get('fn_step'))
        if fa and math.isfinite(fa) and fa > 0 and fs in (1, 2, 3):
            A[i], STEP[i] = fa, int(fs)
    for i in on:
        recs[i]['raw_a_used'], recs[i]['raw_step'] = A[i], STEP[i]
    df['raw_a_used'], df['raw_step'] = A, STEP
    SNR = np.full(
        n, np.nan
    )  # rb_sn_ref: the Reference-Exposure Noise of the frames with a RAW reading (after the chain, so a folder-pool slope counts)
    for i in on:
        SNR[i] = row_sn_ref(recs[i])
    df['rb_sn_ref'] = SNR
    burst = burst_keys(df)
    groups = {}  # burst id -> [(row index, features, why)]
    for i in range(n):
        if not single[i]:
            zw = (
                str(df['zone_why'].iat[i]) if 'zone_why' in df else ''
            )  # a multi-point frame: why it has no zone (field/subject_target.py)
            WHY[i] = zw or NO_TARGET_WHY
            continue
        if not cpp[i]:
            WHY[i] = 'the merged model needs the C++ library\'s box features (cpp box backend)'
            continue
        r = recs[i]
        if cppmodel.scoring_box(r)[1] == 'nodata':  # the library gave no steepness for the box: errored, no score
            WHY[i], LV[i] = 'no box data (the library read nothing in the box)', 'unsure'
            continue
        tg, TL[i], TU[i] = target_state(
            r, A[i]
        )  # Empty Target: no detail (or too noisy to tell) in the target: unrated
        if tg:
            WHY[i], TG[i] = emptytarget.WHY[tg], tg
            continue
        feats, rawf, why = merged_inputs(r)
        groups.setdefault(burst[i], []).append((i, feats, why))
    for g in groups.values():
        res = merged.burst_explain([f for _, f, _ in g])
        for (i, feats, why), m in zip(g, res):
            if (
                m.get('v3') and not m['v3']['rated']
            ):  # level v3: unrated (no score, no rank); a not-measurable frame reads noedge
                MOD[i], EX[i], WHY[i] = m['model'], m, m['v3']['why']
                if m['v3']['noedge']:
                    LV[i], AIRY[i] = 'noedge', m['airy']
                BS[i] = feats.get('box_src') or 'raw'
                TL75[i] = _f(feats.get('fa_tile75'))
                JR[i] = feats.get('jpeg_reject') or ''
                continue
            P[i], MOD[i], LV[i], EX[i] = m['p'], m['model'], m['level'], m
            BS[i] = feats.get('box_src') or 'raw'
            TL75[i] = _f(feats.get('fa_tile75'))
            JR[i] = feats.get('jpeg_reject') or ''
            if m['u_abs'] is not None:
                AIRY[i] = m['airy']
                PL[i], EE[i], UA[i] = m['p_lvl'], m['e'], m['u_abs']
            CAP[i] = m['capped']
            if m['model'] == 'J5':
                WHY[i] = merged.why_j5(feats, None, why)
            elif m['capped']:
                WHY[i] = m['capped']
    for (
        g
    ) in groups.values():  # the burst order is the shown score: competition rank (1, 1, 3), no tiebreak, none without S
        ix = np.array([i for i, _, _ in g if np.isfinite(P[i])], int)
        if len(ix):
            srt = np.sort(P[ix])
            RK[ix] = len(ix) - np.searchsorted(srt, P[ix], side='right') + 1
    df['mg_p'], df['mg_model'], df['mg_why'], df['mg_rank'] = P, MOD, WHY, RK
    df['mg_p_lvl'], df['mg_e'], df['mg_uabs'] = PL, EE, UA
    df['mg_level'], df['mg_cap'], df['mg_airy'] = LV, CAP, AIRY
    df['mg_ex'] = EX
    df['mg_box_src'] = BS
    df['mg_tile75'] = TL75
    df['mg_jpeg_reject'] = JR
    df['tg_state'], df['tg_l'], df['tg_u'] = TG, TL, TU
    return df
