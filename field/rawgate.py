# SPDX-License-Identifier: GPL-3.0-or-later
"""Noise gate and analysis-pass step of the merged model's RAW features (field/merged.py).

The merged model adds two RAW features (lum_r2post, lum_z2_log10, field/rawfeat_cpp.py) to the JPEG features of
the AF box. They cost a RAW decode of the box rows (about 80 ms on one core of a Zen 5 with crxfast), and
they only help where the embedded JPEG is noisy: in clean frames the JPEG already shows the fine detail and the
merged model scores the same as the JPEG-only model J5. The gate decides per frame, before any RAW decode,
whether to compute them.

Gate score. The Noise Anchor calibration (calibrate, below) gives each camera setting (EXIF Model, high-ISO noise
reduction, picture style and sharpness) its own fa_sn threshold, measured without labels when a folder is opened.
There is no table keyed by camera or lens model. The gate tries, in this order:

  1. the calibrated threshold of the setting, when it has one (fa_sn >= t, t at most ANCHOR_T);
  2. else, when fa_sn is measured: fa_sn >= ANCHOR_T. This is the anchor of the labelled set and the highest
     threshold calibration can give (reason text "uncalibrated: anchor threshold");
  3. else off (reason text "no JPEG noise measurement"): the merged model needs fa_sn as well (merged.which), so a
     RAW decode without it would be wasted.

A setting stays uncalibrated while calibrate() has fewer than CAL_MIN measured frames; it keeps the partial
measurements in the calibration file and adds to them on later folder passes until CAL_MIN is reached. The score:

  fa_sn     the noise sigma of the AF box in the embedded JPEG (8-bit units), measured by the C++ library in
            the JPEG pass (cppmodel.legacy_fa: lib_noise_sigma). It costs nothing extra and sees what matters:
            the noise the JPEG features have to read through, whatever ISO, exposure, subject brightness or
            in-camera noise reduction produced it. The merged model's noise term reads the same number.

RAW features are computed when the score reaches the threshold and for no other reason: since GATE_V g5 there is
no ISO floor (the merged model's weights follow fa_sn, not the ISO; field/merged.py), so a frame below ISO 1600
with enough JPEG noise gets them too.

Calibration (R5 Mark II, 854 human-labelled frames in 47 bursts of one body; leave-one-burst-out logits of the
merged model and of J5, paired burst-bootstrap CIs; docs/viewer/FOCUS-MODEL.md, "Merged model: noise gate").
The merged model's gain over J5 grows with fa_sn: about 0 below fa_sn 2.4 (-0.002 [-0.021, +0.020] on the 200
lowest), +0.047 [+0.007, +0.103] on fa_sn 2.6-3.2, +0.1 to +0.25 above 3.4. fa_sn >= 2.3 (and ISO >= 1600)
scores the same as the ISO >= 1600 rule (pooled AUC 0.910 against 0.910, difference -0.0003 [-0.0040, +0.0029])
with RAW features on 0.90 of the labelled frames instead of 0.94, and on 0.72 of the 3,261 single-box frames of
the whole park1 shoot instead of 0.91. From 2.5 up the loss becomes significant (-0.0039 [-0.0082, -0.0007]).

Other cameras and settings. The labels come from one R5 Mark II body; fa_sn depends on a camera's JPEG engine and
its settings, so the threshold does not carry over as a number. Noise Anchor transfers it: the ratio of a
setting's JPEG noise to the labelled shoot's at equal RAW noise (srel, since CAL_V na2; not ISO, which differs
between bodies) scales the threshold (never above 2.3). This is a
label-free transfer and has not been validated with labels on any other body or setting. The model's
coefficients are R5 Mark II calibrations; the noise slope of the RAW features is not (Frame Noise, field/framenoise.py:
measured on each frame, with a fallback chain over the folder, no table); the dark strip and the black level are measured
on each file's left-margin pixels (rawfeat.measure_frame). An uncalibrated setting whose frames have fa_sn uses the anchor threshold ANCHOR_T (calibration only ever
lowers it), and the RAW step checks that the optical-black strip lies in the sensor's left margin. Labelling
other bodies would validate the transfer; the code holds no per-camera values.

GATE_V is stored in every row the step ran on; a change of ANCHOR_T, the calibration or the rules
bumps it and af_field.CACHE_V, since rows gated off carry no RAW features to fall back on.
"""

import math, os, time

GATED_CROSS = os.environ.get('MAGPIE_RAW_GATED_CROSS', '') == '1'  # Edge Gated Cross (proposed): off in the rating pass
GATE_V = 'g7' + (
    '+gx2' if GATED_CROSS else ''
)  # g2: Noise Anchor, the threshold calibrated per camera setting (calibrate);
# g3: no per-camera table: uncalibrated frames with fa_sn use ANCHOR_T, those without the ISO rule
# g4: the read-noise strip and the black level are measured on the left-margin pixels (rawfeat.ob_measure)
# g5: no ISO floor and no ISO rule: fa_sn against the threshold alone decides; no fa_sn: off
# g6: Noise Anchor ratio measured at equal RAW noise (srel) instead of equal ISO (CAL_V na2)
# g7: the RAW features are the ungated sums again (Edge Gated Cross left the rating pass; '+gx2' marks the switch)
# +gx2: Edge Gated Cross mask variance uses the signal above the black level (+gx rows had the black level in it)
RAW_COLS = (
    'lum_r2post',
    'lum_z2_log10',
    'raw_gate',
    'raw_why',
    'raw_dec',
    'raw_ms',
    'raw_gv',
    'raw_a',
    'raw_a_se',
    'raw_bins',
    'raw_mw',
    'raw_bg',
    'raw_contam',
    'raw_nbits',
    'raw_sums',
    'raw_a_used',
    'raw_step',
    'raw_gated',
    'raw_gamma',
    'raw_mask_px',
    'raw_ew_x',
    'raw_ew_s',
    'raw_ew_se',
    'raw_ew_state',
    'raw_ew_core',
    'raw_ew_share',
)  # raw_a_used and raw_step are written by score_frames (the Frame Noise chain), the rest by add_to_row
EDGE_KEYS = (
    ('x_E', 'raw_ew_x'),
    ('ew_s', 'raw_ew_s'),
    ('ew_se', 'raw_ew_se'),
    ('ew_state', 'raw_ew_state'),
    ('ew_core', 'raw_ew_core'),
    ('ew_share', 'raw_ew_share'),
)  # (key of features() and stored(), row column): RAW Edge Width, read with the frame's own noise slope in the pass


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


SUMS_KEYS = ('S_B2', 'S_REF', 'n_B2', 'n_REF', 'w2', 'mean', 'ob')  # the a-independent sums of rawfeat.lum_features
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
    """(on, why) for a row: on when the merged model's RAW features should be computed; why explains"""
    sn = _f(row.get('fa_sn'))
    c, note = calibration(row)
    if c is not None and math.isfinite(sn):
        t = float(c['t'])
        rule_of = f'calibrated for {c["key"]}: JPEG noise {c["ratio"]:.2f} x the reference at equal RAW noise, {c["n"]} frames'
        if sn >= t:
            return True, f'JPEG noise {sn:.3f} >= {t:.2f} ({rule_of})'
        return False, (
            f'JPEG noise {sn:.3f} is below {t:.2f} ({rule_of}): the JPEG is clean enough, the RAW adds nothing'
        )
    if math.isfinite(sn):
        # no calibration for this setting: the anchor threshold, the highest one calibration can give
        rule_of = f'uncalibrated: anchor threshold; {note}' if note else 'uncalibrated: anchor threshold'
        if sn >= ANCHOR_T:
            return True, f'JPEG noise {sn:.3f} >= {ANCHOR_T:g} ({rule_of})'
        return False, (
            f'JPEG noise {sn:.3f} is below {ANCHOR_T:g} ({rule_of}): the JPEG is clean enough, the RAW adds nothing'
        )
    # no noise measurement: the merged model needs fa_sn too (merged.which), so RAW features would not be used
    return False, 'no JPEG noise measurement (fa_sn): the merged model scores the frame with J5'


# ---- Noise Anchor: the fa_sn threshold calibrated per camera setting, without labels ----
#
# The threshold ANCHOR_T comes from the labelled R5 Mark II set, rated in the park1 shoot. A camera setting
# (KEY_TAGS) whose JPEGs show ratio x the JPEG noise of that shoot at the same RAW noise gets the threshold
# ANCHOR_T x ratio, the ratio clamped to [RATIO_MIN, RATIO_MAX]. Stronger in-camera noise reduction or softer
# sharpening lowers the JPEG noise (ratio < 1) while the RAW noise stays; the RAW features, which do not depend on
# the JPEG settings, then take over at a lower fa_sn. RATIO_MAX 1: the calibration never raises the threshold above
# the labelled one; on the labelled set a higher threshold costs AUC while a lower one only costs RAW decodes.
#
# "The same noise" is the frame's own relative RAW noise, not its ISO (an ISO is not the same exposure or gain on
# another body): srel = sqrt(a m_ref + b) / m_ref at m_ref = (white - black) / M_REF_DIV, the mid-tone signal above
# black, with a the Frame Noise slope (field/framenoise.py) and b the green read-noise variance of the Dark Strip,
# white and black from the file. The reference curve ln fa_ref = REF_A + REF_B ln(srel / REF_S0) is the park1
# shoot's JPEG noise (6,137 single-box frames, Fine Detail, sharpness 4, high-ISO NR off) written over srel instead
# of ISO: the old ISO curve 0.7733 + 0.3821 ln(ISO / 1600) mapped through the shoot's median srel per ISO (850
# study frames; the two curves agree to 0.013 in ln fa over ISO 1600-12800), so the labelled shoot still calibrates
# to ANCHOR_T exactly. The curve was fitted for srel from SREL_MIN (ISO 1600 on that body) up to ISO 12800 (srel 0.137) and is
# extrapolated above that, as the ISO curve was above ISO 12800; frames below SREL_MIN are measured and kept but do
# not enter the ratio (the analogue of the old ISO >= 1600 floor). notes/eagle/2026-10-07-r5m2-constants.md.

ANCHOR_T = 2.3
REF_A, REF_B, REF_S0 = 0.7738, 0.7390, 0.04960  # ln fa_ref = REF_A + REF_B ln(srel / REF_S0); REF_S0: srel at ISO 1600
SREL_MIN = REF_S0  # lowest srel that enters the ratio (R5 Mark II ISO 1600); no upper bound, the curve is extrapolated
M_REF_DIV = 8.0  # m_ref = (white - black) / 8, about three stops below clipping
RATIO_MIN, RATIO_MAX = 0.4, 1.0
CAL_V = 'na2'  # the calibration method; an entry of another version is measured again (na1: ISO reference curve)
KEY_TAGS = ('Model', 'HighISONoiseReduction', 'PictureStyle', 'Sharpness')
CAL_FILES = 192  # files read (header only) to find the folder's camera settings and ISOs
CAL_FRAMES = 24  # frames measured per camera setting, spread across ISO (the upper half of the setting's ISOs)
CAL_MIN = 8  # fewer measured frames: no calibration yet; the partial measurements are kept
CAL_ENV = 'MAGPIE_GATE_CALIB'  # the calibration file; '0' or 'off': no calibration, the anchor rule only
_CAL = dict(path=None, mtime=None, data={})


def key(row):
    """the camera setting a calibration belongs to: EXIF Model, high-ISO noise reduction, picture style and its
    sharpness strength"""
    v = []
    for k in KEY_TAGS:
        x = row.get(k)
        if isinstance(x, float) and x.is_integer():
            x = int(x)
        v.append('' if x is None or (isinstance(x, float) and not math.isfinite(x)) else str(x))
    return f'{v[0] or "unknown camera"} / NR {v[1] or "?"} / {v[2] or "?"} / sharpness {v[3] or "?"}'


def calib_path():
    """the calibration file of this process (CAL_ENV), or None when the calibration is off"""
    p = os.environ.get(CAL_ENV, '')
    return None if p.strip().lower() in ('', '0', 'off', 'no', 'false') else p


def _load():
    p = calib_path()
    if p is None:
        _CAL.update(path=None, mtime=None, data={})
        return {}
    try:
        mt = os.stat(p).st_mtime_ns
    except OSError:
        _CAL.update(path=p, mtime=None, data={})
        return {}
    if _CAL['path'] != p or _CAL['mtime'] != mt:
        import json

        try:
            with open(p, encoding='utf-8') as f:
                d = json.load(f)
            d = d.get('keys', {}) if isinstance(d, dict) else {}
        except (OSError, ValueError):
            d = {}
        _CAL.update(path=p, mtime=mt, data=d)
    return _CAL['data']


def forget():
    """delete the calibration file and this process's copy of it: the next folder pass calibrates again"""
    p = calib_path()
    if p is not None:
        try:
            os.remove(p)
        except OSError:
            pass
    _CAL.update(path=None, mtime=None, data={})


def calibration(row):
    """(entry, None) with the calibrated threshold of the row's camera setting, or (None, why not)"""
    if calib_path() is None:
        return None, f'Noise Anchor off ({CAL_ENV})'
    k = key(row)
    c = _load().get(k)
    if c is None:
        return None, 'no Noise Anchor calibration for this camera setting yet'
    if c.get('state') != 'ok' or c.get('v') != CAL_V:
        return None, f'no Noise Anchor calibration: {c.get("why") or "outdated entry"}'
    return dict(c, key=k), None


def srel_ref(a, b, white, black, htp=False):
    """the relative RAW noise of a frame at the reference mid-tone: sqrt(a m_ref + b) / m_ref, m_ref = (white - black) /
    M_REF_DIV DN above black. a: Frame Noise slope (DN^2 per DN), b: green read-noise variance (DN^2), white and black
    from the file (DN). htp: Highlight Tone Priority, which exposes one stop less, so m_ref is halved (inferred, not
    measured; no caller passes it yet because the metadata layer does not read the tag)."""
    m_ref = (float(white) - float(black)) / M_REF_DIV / (2.0 if htp else 1.0)
    return math.sqrt(a * m_ref + b) / m_ref


def ratio_threshold(srels, sns):
    """(ratio, threshold) from measured (srel, fa_sn) pairs with srel >= SREL_MIN: the median of ln fa_sn
    over the reference curve ln fa_ref(srel), exponentiated and clamped, times ANCHOR_T"""
    lr = sorted(math.log(s) - (REF_A + REF_B * math.log(r / REF_S0)) for r, s in zip(srels, sns))
    n = len(lr)
    med = lr[n // 2] if n % 2 else 0.5 * (lr[n // 2 - 1] + lr[n // 2])
    ratio = math.exp(med)
    return ratio, ANCHOR_T * min(RATIO_MAX, max(RATIO_MIN, ratio))


def cal_head(path):
    """calibration stage 1, pool worker: (path, key, ISO, single AF box) from the CR3 header only"""
    try:
        from field import cr3, fastmeta, meta

        e = fastmeta.meta(cr3.read_head(path), strict=False)
        return path, key(e), _f(e.get('ISO')), len(meta.af_boxes(e)) == 1
    except Exception:
        return path, None, math.nan, False


def cal_measure(path):
    """calibration stage 2, pool worker (the serial calibrate()): (path, ISO, fa_sn, srel) of one frame. fa_sn is
    measured as the cpp box backend does (the library's noise sigma on the AF box, decode region the box plus
    cpp_box_measure.margin, even origin); srel from the frame's RAW (cal_raw). Both NaN when they cannot be measured"""
    try:
        from field import cppbox, cr3, fastmeta, meta, tjdec
        from field.boxbackend import cpp_box_measure

        head, jpg = cr3.read_cr3(path)
        e, _ = fastmeta.get(None, os.path.basename(path), head)
        W, H, _ = tjdec.header(jpg)
        bx = meta.af_boxes(e, W, H)
        iso = _f(e.get('ISO'))
        if len(bx) != 1 or cppbox.load() is None:
            return path, iso, math.nan, math.nan
        b = tuple(int(round(v)) for v in bx[0])
        mg = cpp_box_measure.margin
        R = (max(0, b[0] - mg) & ~1, max(0, b[1] - mg) & ~1, min(W, b[2] + mg), min(H, b[3] + mg))
        row = dict(af_mode='single', af_boxes='%d,%d,%d,%d' % b, iso=iso)  # the row the first pass would store
        b = (max(b[0], 0), max(b[1], 0), min(b[2], W), min(b[3], H))
        if b[2] - b[0] < 32 or b[3] - b[1] < 32:
            return path, iso, math.nan, math.nan
        import numpy as np

        crop = np.ascontiguousarray(tjdec.decode_gray(jpg, R))
        rc, f = cppbox.measure_u8(crop, (b[0] - R[0], b[1] - R[1], b[2] - R[0], b[3] - R[1]), iso)
        row['fa_sn'] = _f(f.as_dict().get('noise_sigma')) if rc == 0 else math.nan
        iso, sn, srel = cal_raw(path, row)
        return path, iso, sn, srel
    except Exception:
        return path, math.nan, math.nan, math.nan


def cal_raw(path, row):
    """calibration stage 2, pool worker of the first pass: (ISO, fa_sn, srel) of a first-pass row without its RAW
    step. srel (srel_ref) comes from one RAW read of the AF window and the Dark Strip (_noise_read, the RAW step's
    own read and Frame Noise fit, no RAW features); the frame's own slope a must pass Frame Noise step 1
    (framenoise.own_ok), else srel is NaN and the frame is left out (no folder chain here: the frames of the set
    are measured one by one). No read when the row has no fa_sn. srel NaN: not measurable; the reason is not kept."""
    iso, sn = row_measure(row)
    nan = math.nan
    if not (math.isfinite(sn) and sn > 0):
        return iso, sn, nan
    try:
        import numpy as np

        from field import framenoise, rawcrop, rawfeat_cpp

        rd = _noise_read(path, row)
        inf, est, win = rd['inf'], rd['est'], rd['win']
        offs = rawfeat_cpp.plane_offsets(inf['ph'], rd['window'][:2])
        m_w = float(
            np.mean(
                [win[r::2, c::2].mean(dtype=np.float64) - inf['black'][k] for k, (r, c) in ((1, offs[1]), (2, offs[2]))]
            )
        )
        own = dict(a=est['a'], a_se=est['a_se'], n_bins=est['n_bins'], m_w=m_w, b_g=est['b_g'], contam=est['contam'])
        if not framenoise.own_ok(own):
            return iso, sn, nan
        # TODO: Highlight Tone Priority exposes one stop less (srel_ref htp=True); the metadata layer does not read
        # the tag, so every frame is taken as normal exposure
        srel = srel_ref(est['a'], est['b_g'], inf['white'], float(np.mean(inf['black'])))
        return iso, sn, srel if math.isfinite(srel) and srel > 0 else nan
    except Exception:  # an unreadable frame is left out of the calibration, never fatal
        return iso, sn, nan
    finally:
        try:
            from field import rawcrop

            with rawcrop._lock:
                rawcrop._frames.clear()
        except Exception:
            pass


def _spread(items, n):
    """n items spread evenly over a list (all when it is shorter)"""
    if len(items) <= n:
        return list(items)
    return [items[int((i + 0.5) * len(items) / n)] for i in range(n)]


def _fid(path):
    """id of a measured frame in a calibration entry: parent folder name and file name"""
    return f'{os.path.basename(os.path.dirname(str(path)))}/{os.path.basename(str(path))}'


def _partial(c):
    """[iso, srel, fa_sn, frame id] measurements kept in a failed (fewer than CAL_MIN usable frames) entry of this
    CAL_V; srel may lie below SREL_MIN (calibrate_finish uses the frames at or above it only)"""
    if not c or c.get('state') != 'failed' or c.get('v') != CAL_V:
        return []
    return [list(m) for m in (c.get('meas') or []) if isinstance(m, (list, tuple)) and len(m) == 4]


def cal_files(paths):
    """the CAL_FILES CR3 files, spread over paths, whose headers calibrate_plan reads"""
    return _spread(sorted(p_ for p_ in paths if str(p_).lower().endswith('.cr3')), CAL_FILES)


def calibrate_plan(paths, mapper=map, folder='', heads=None):
    """Noise Anchor, stage 1: the camera settings (key) of the cal_files header-read files, and for each setting
    without a valid entry in the calibration file, the frames to measure: up to CAL_FRAMES single-box frames spread
    over the upper half of the setting's ISOs (the frames whose RAW noise reaches SREL_MIN or more;
    the ISO only orders the header reads, calibrate_finish selects by the measured srel).
    mapper: map-like (a process pool's map). heads: the cal_head results of the cal_files when the caller has
    read them already. -> plan dict (for calibrate_finish; plan['frames'] lists the paths to measure), or None
    when the calibration is off"""
    import json, time as _t

    p = calib_path()
    if p is None:
        return None
    t0 = _t.perf_counter()
    try:
        with open(p, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        doc = {}
    have = doc.get('keys', {}) if isinstance(doc, dict) else {}
    if heads is None:
        heads = list(mapper(cal_head, cal_files(paths)))
    by = {}
    for path, k, iso, single in heads:
        if k is not None:
            by.setdefault(k, []).append((iso, single, path))
    todo, seen = {}, {}
    for k, lst in by.items():
        seen[k] = len(lst)
        c = have.get(k)
        if c and c.get('state') == 'ok' and c.get('v') == CAL_V:
            continue
        old = {m[3] for m in _partial(c)} | set((c or {}).get('tried') or [])  # frames an earlier pass measured
        cand = sorted((iso if math.isfinite(iso) else 0.0, path) for iso, single, path in lst if single)
        cand = [x for x in cand[len(cand) // 2 :] if _fid(x[1]) not in old]
        todo[k] = [path for _, path in _spread(cand, CAL_FRAMES)]
    frames = [x for v in todo.values() for x in v]
    return dict(path=p, t0=t0, have=have, heads=len(heads), todo=todo, seen=seen, frames=frames, folder=folder)


def calibrate_finish(plan, res):
    """Noise Anchor, stage 2: res maps each path of plan['frames'] to (ISO, fa_sn, srel), the triple cal_raw gives
    (fa_sn or srel NaN when it cannot be measured). A setting with at least CAL_MIN usable frames (srel at or above
    SREL_MIN) gets its entry and keeps it (the threshold of cached rows must not move); a setting with
    fewer keeps its measurements (entry state failed, meas, tried) and adds to them with the next folder until
    CAL_MIN. The calibration file is written. -> summary dict(keys: {key: entry}, ms, measured, headers) for the
    API and the log"""
    import json, time as _t

    p, have, todo, seen, folder = plan['path'], plan['have'], plan['todo'], plan['seen'], plan['folder']
    measured = 0
    if todo:
        measured = len(plan['frames'])
        for k, lst in todo.items():
            new = [
                [res[x][0], res[x][2], res[x][1], _fid(x)]
                for x in lst
                if x in res and all(math.isfinite(v) and v > 0 for v in (res[x][1], res[x][2]))
            ]
            prior = _partial(have.get(k))
            tried = sorted(set((have.get(k) or {}).get('tried') or []) | {_fid(x) for x in lst})  # never re-picked
            allm = prior + new  # measurements of earlier folder passes count too
            ok = [(r, s_, i) for i, r, s_, _ in allm if r >= SREL_MIN]
            ent = dict(
                v=CAL_V,
                gate_v=GATE_V,
                n=len(ok),
                folder=os.path.basename(str(folder)),
                date=_t.strftime('%Y-%m-%d %H:%M:%S'),
            )
            if len(ok) < CAL_MIN:
                ent.update(
                    state='failed',
                    meas=allm,
                    tried=tried,
                    why=f'{len(ok)} measurable single-box frames with RAW noise of at least {SREL_MIN:.3f} so '
                    f'far, {CAL_MIN} needed; the next folder adds to them',
                )
            else:
                ratio, t = ratio_threshold([r for r, _, _ in ok], [s_ for _, s_, _ in ok])
                ent.update(
                    state='ok',
                    ratio=round(ratio, 4),
                    t=round(t, 3),
                    srel=[round(min(r for r, _, _ in ok), 5), round(max(r for r, _, _ in ok), 5)],
                    iso=[min(i for _, _, i in ok), max(i for _, _, i in ok)],
                )
            have[k] = ent
        tmp = f'{p}.tmp{os.getpid()}'
        try:
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(
                    dict(
                        method='Noise Anchor (field/rawgate.py calibrate)',
                        anchor_t=ANCHOR_T,
                        ref=[REF_A, REF_B, REF_S0],
                        keys=have,
                    ),
                    f,
                    indent=1,
                )
            os.replace(tmp, p)
        except OSError:
            try:
                os.remove(tmp)
            except OSError:
                pass
    keys = {k: dict(have[k], frames_in_sample=seen[k]) for k in seen if k in have}
    ms = round(1e3 * (_t.perf_counter() - plan['t0']), 1)
    return dict(keys=keys, measured=measured, headers=plan['heads'], ms=ms)


def row_measure(row):
    """(ISO, fa_sn) of a first-pass row without its RAW step: the pair cal_measure gives for the same frame (cal_raw
    adds srel from the RAW). The row's fa_sn is the library's noise sigma on the same box and pixels, bit-identical
    to cal_measure's; NaN for a row without one (error row, no single AF box)"""
    sn = _f(row.get('fa_sn')) if 'error' not in row else math.nan
    return _f(row.get('iso')), sn


def calibrate(paths, mapper=map, folder=''):
    """Noise Anchor for a folder before its analysis pass: calibrate_plan, fa_sn and srel of the planned frames
    through mapper (cal_measure), then calibrate_finish. The viewer and af_field.py measure the planned frames
    inside their first pass instead (af_field.first_pass: row_measure, then cal_raw on the row).
    mapper: map-like (a process pool's map). -> summary dict(keys: {key: entry}, ms, measured, headers) for the
    API and the log; None when the calibration is off"""
    plan = calibrate_plan(paths, mapper, folder)
    if plan is None:
        return None
    flat = plan['frames']
    res = {path: (iso, sn, srel) for path, iso, sn, srel in mapper(cal_measure, flat)} if flat else {}
    return calibrate_finish(plan, res)


def describe_calibration(summary):
    """one line per camera setting of a calibrate() summary"""
    if summary is None:
        return [f'Noise Anchor off ({CAL_ENV}): the anchor threshold and ISO rule only']
    out = []
    for k, c in summary['keys'].items():
        if c.get('state') == 'ok':
            out.append(
                f'{k}: fa_sn >= {c["t"]:.2f} (JPEG noise {c["ratio"]:.2f} x the reference at equal RAW noise, '
                f'{c["n"]} frames, RAW noise {c["srel"][0]:.3f}-{c["srel"][1]:.3f}, '
                f'ISO {c["iso"][0]:.0f}-{c["iso"][1]:.0f})'
            )
        else:
            out.append(f'{k}: uncalibrated, anchor threshold {ANCHOR_T:g} ({c.get("why")})')
    return out or ['Noise Anchor: no CR3 frames to calibrate on']


def api_state(summary=None):
    """the noise gate's calibration for the viewer API: dict(on, file, keys, lines, measured, ms). summary: the
    folder's calibrate() result; without one (all frames cached), every entry of the calibration file"""
    on = calib_path() is not None
    if summary is not None and 'error' in summary:
        return dict(on=on, error=summary['error'], lines=[f'Noise Anchor failed: {summary["error"]}'])
    if summary is None and on:
        summary = dict(keys={k: dict(v) for k, v in _load().items()}, measured=0, ms=0, cached=True)
    out = dict(
        on=on,
        file=os.path.basename(calib_path() or ''),
        anchor_t=ANCHOR_T,
        lines=describe_calibration(summary if on else None),
    )
    if summary is not None:
        out.update(
            keys=summary['keys'],
            measured=summary.get('measured', 0),
            ms=summary.get('ms', 0),
            cached=bool(summary.get('cached')),
        )
    return out


def _box(row):
    try:
        b = [int(v) for v in str(row.get('af_boxes') or '').split(';')[0].split(',')]
    except ValueError:
        b = []
    if row.get('af_mode') != 'single' or len(b) != 4:
        raise Unavailable('the frame has no single AF box')
    if b[2] <= b[0] or b[3] <= b[1]:
        raise Unavailable('the camera recorded no AF area on this frame')
    return tuple(b)


def _noise_read(path, row):
    """the RAW read both features() and cal_raw() start from: one decode of the AF window's rows (plus the rows above
    them for the Frame Noise band) from sensor column 0, the Dark Strip measured on it, the read-noise variances and the
    Frame Noise estimate. -> dict(inf, window (sensor px), win (mosaic of the window), obv, est, ms_decode, ms_noise);
    raise Unavailable(why)"""
    from field import framenoise, rawcrop, rawfeat, rawfeat_cpp

    box = _box(row)
    if not str(path).lower().endswith('.cr3'):
        raise Unavailable('the file is not a CR3')
    ok, why = rawcrop.available()
    if not ok:
        raise Unavailable(why)
    if not framenoise.available():  # an older sharplib build: no per-frame noise slope, so no RAW readings
        raise Unavailable(framenoise.reason)
    t0 = time.perf_counter()
    try:
        inf = rawcrop.info(path, measure=False)
        W, H = inf['sensor']
        (sx0, sy0, sx1, sy1), (oy0, oy1) = rawfeat_cpp.box_window(box, inf['crop'][0], inf['crop'][1], W, H)
        if sx1 - sx0 < 2 or sy1 - sy0 < 2:
            raise Unavailable('the AF box lies outside the sensor crop')
        tm, lm = inf['ob_extra']['margins']
        # one read: from column 0 (the dark strip and the lit edge are measured on it), the window's rows and the rows
        # above them up to OB_BAND_ROWS + OB_BAND_LEAD in all; the decoder reads those rows anyway
        by0, by1 = rawfeat.band_rows(oy0, oy1, tm, H)
        X1 = max(sx1, lm + rawfeat.OB_SCAN_PAST + 1) + 1 & ~1
        m = rawcrop.sensor(path, 0, by0, X1, by1)  # full decode: model weights calibrated on full-decode features
        ob, blk, note, _ = rawfeat.measure_rows(m, by0, path, lm, inf['ph'], inf['ob_extra']['tag_black'])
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
        ms_decode=1e3 * (t1 - t0),
        ms_noise=1e3 * (t2 - t1),
    )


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


def features(path, row, threads=0):
    """the RAW features of the frame's AF box: dict(lum_r2post, lum_z2_log10, edge, backend, decoder, window, ms);
    lum_r2post carries the Diffraction Correction (field/diffraction.py) when the row has the aperture and the pixel
    pitch; edge is the RAW Edge Width reading of the same window (field/rawedge.read, with the frame's own noise slope;
    None when that is unusable); raise Unavailable(why). One decode covers the analysis window and the optical-black
    strip (the same rows).
    threads: rawfeat_cpp threads (0: the library default)"""
    from field import diffraction, framenoise, rawedge, rawfeat, rawfeat_cpp

    rd = _noise_read(path, row)
    inf, est, obv, win = rd['inf'], rd['est'], rd['obv'], rd['win']
    sx0, sy0, sx1, sy1 = rd['window']
    t2 = time.perf_counter()

    if GATED_CROSS:
        # Edge Gated Cross (proposed, off by default): edge mask M on (R+B)/2 dilated by 3 half-res px
        mask = detect_edge_mask(win, inf['ph'], (sx0, sy0), est['a'], obv, inf['black'])
        zone = (16, 16, win.shape[1] - 16, win.shape[0] - 16)
        f = rawfeat_cpp.raw_gated_cross(win, inf['ph'], inf['black'], obv, 1.0, origin=(sx0, sy0), zone=zone, mask=mask)
    else:
        f = rawfeat_cpp.lum_features(win, inf['ph'], inf['black'], obv, 1.0, origin=(sx0, sy0), threads=threads)
    sums = {k: f[k] for k in SUMS_KEYS}  # the sums do not depend on a; lum_from_sums puts the slope in
    noise = dict(
        iso=_f(row.get('iso')),
        a=est['a'],
        a_se=est['a_se'],
        n_bins=est['n_bins'],
        m_w=0.5 * (sums['mean'][1] + sums['mean'][2]),
        b_g=est['b_g'],
        contam=est['contam'],
        nbits=int(inf['nbits']),
    )
    own = framenoise.own_ok(noise)
    shift = diffraction.r2_shift(row)  # Diffraction Correction: r2 - delta_r2 before the posterior (z2 as measured)
    gated = {}
    if GATED_CROSS and own:
        f_own = rawfeat_cpp.raw_gated_cross(
            win, inf['ph'], inf['black'], obv, noise['a'], origin=(sx0, sy0), zone=zone, mask=mask
        )
        lum_r2post = (
            rawfeat.posterior(f_own['r2'], f_own['z_B2'], f_own['z_REF'], shift or 0.0)
            if math.isfinite(f_own.get('r2', math.nan))
            else f_own['lum_r2post']
        )
        lum_z2_log10 = f_own['lum_z2_log10']
        gated = {k: f_own.get(k) for k in ('raw_gated', 'raw_gamma', 'raw_mask_px')}
    else:
        lum = rawfeat.lum_from_sums(sums, noise['a'] if own else math.nan, shift or 0.0)
        lum_r2post, lum_z2_log10 = lum['lum_r2post'], lum['lum_z2_log10']
        if GATED_CROSS:
            gated = {k: f.get(k) for k in ('raw_gated', 'raw_gamma', 'raw_mask_px')}
    t3 = time.perf_counter()
    edge = None
    if math.isfinite(float(est['a'])) and float(est['a']) > 0:  # RAW Edge Width: the frame's own slope, the same window
        try:
            edge = rawedge.read(win, inf['ph'], (sx0, sy0), float(est['a']), obv, inf['black'], inf['white'])
        except Exception:  # a failed edge reading must not lose the two features
            edge = None
    t4 = time.perf_counter()
    return dict(
        lum_r2post=lum_r2post,
        lum_z2_log10=lum_z2_log10,
        **edge_fields(edge),
        **gated,
        backend=rawfeat_cpp.backend(),
        decoder=inf['backend'],
        window=[sx0, sy0, sx1, sy1],
        noise=noise,
        sums=sums,
        ms=dict(decode=rd['ms_decode'], noise=rd['ms_noise'], features=1e3 * (t3 - t2), edge=1e3 * (t4 - t3)),
    )


def worker_init():
    """pool worker: WORKER_THREADS crxfast threads per window decode (the pool already fills the cores)"""
    from field import rawcrop

    rawcrop.THREADS = WORKER_THREADS


def add_to_row(path, row):
    """the analysis-pass step for a cpp row of a single-box frame: the gate and, when it is on, the RAW
    features, as row columns RAW_COLS (raw_gate 'on' / 'off' / 'fail'; raw_why the reason; lum_* NaN unless
    computed). The frame's open RAW handle is dropped afterwards (one frame per call). Frame Noise: the row also gets
    the frame's own noise estimate (raw_a, raw_a_se, raw_bins, raw_mw, raw_bg, raw_contam, raw_nbits) and the a-independent sums of
    the RAW features (raw_sums), and the RAW Edge Width reading made with that slope (raw_ew_*; the x_E, s and se columns stay NaN where
    the state is none or lowsnr); lum_* are filled here only when the frame's own a passes step 1 of the chain
    (framenoise.resolve), else NaN until score_frames resolves the frame with the folder's other frames."""
    nan = math.nan
    out = dict(lum_r2post=nan, lum_z2_log10=nan, raw_dec='', raw_ms=nan, raw_gv=GATE_V)
    out.update({col: ('' if col == 'raw_ew_state' else nan) for _, col in EDGE_KEYS})
    on, why = gate(row)
    if str(path).lower().endswith('.orf'):
        on, why = False, 'not a CR3 (the RAW features decode CR3 only)'
    if not on:
        out.update(raw_gate='off', raw_why=why)
    else:
        t0 = time.perf_counter()
        try:
            f = features(path, row, threads=1)
            nz = f['noise']
            out.update(
                lum_r2post=f['lum_r2post'],
                lum_z2_log10=f['lum_z2_log10'],
                raw_dec=f['decoder'],
                raw_gate='on',
                raw_why=why,
                raw_a=nz['a'],
                raw_a_se=nz['a_se'],
                raw_bins=nz['n_bins'],
                raw_mw=nz['m_w'],
                raw_bg=nz['b_g'],
                raw_contam=nz['contam'],
                raw_nbits=nz['nbits'],
                raw_sums=pack_sums(f['sums']),
            )
            out.update({k: f[k] for k in ('raw_gated', 'raw_gamma', 'raw_mask_px') if k in f})  # only when GATED_CROSS
            out.update({col: f[k] for k, col in EDGE_KEYS if f[k] is not None and f[k] == f[k]})  # NaN stays unset
        except Unavailable as e:
            out.update(raw_gate='fail', raw_why=f'no RAW features: {e}')
        except Exception as e:  # a decoder or library error must not lose the row
            out.update(raw_gate='fail', raw_why=f'no RAW features: {type(e).__name__}: {e}')
        out['raw_ms'] = 1e3 * (time.perf_counter() - t0)
        try:
            from field import rawcrop

            with rawcrop._lock:
                rawcrop._frames.clear()
        except Exception:
            pass
    row.update(out)
    return row


def pack_sums(sums):
    """the a-independent RAW sums (SUMS_KEYS) as one string of 13 numbers for a row column"""
    v = [sums['S_B2'], sums['S_REF'], sums['n_B2'], sums['n_REF'], sums['w2'], *sums['mean'], *sums['ob']]
    return ','.join(repr(float(x)) for x in v)


def unpack_sums(text):
    """pack_sums() back to a dict; None when the text is missing or malformed"""
    try:
        v = [float(x) for x in str(text).split(',')]
    except ValueError:
        return None
    if len(v) != 13:
        return None
    return dict(S_B2=v[0], S_REF=v[1], n_B2=v[2], n_REF=v[3], w2=v[4], mean=v[5:9], ob=v[9:13])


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
    frame's noise slope from the Frame Noise chain (noise_of) and the Diffraction Correction of the row; the RAW Edge
    Width reading (x_E, ew_s, ew_se, ew_state, ew_core, ew_share; NaN / None where the frame has none) is the one the
    pass made with the frame's own slope; features also carries noise_a and noise_step (the step's name)"""
    from field import diffraction, framenoise, rawfeat

    g = row.get('raw_gate')
    if g not in ('on', 'off', 'fail'):
        return None, None
    if g != 'on':
        return None, row.get('raw_why') or 'no RAW features'
    a, step = noise_of(row)
    sums = unpack_sums(row.get('raw_sums'))
    if sums is None:
        return None, 'the row has no RAW sums (clear the cache to analyse the folder again)'
    if not math.isfinite(a):
        return (
            None,
            'no noise slope for this frame: its own estimate is not usable and no frame of its settings has one',
        )
    lum = rawfeat.lum_from_sums(sums, a, diffraction.r2_shift(row) or 0.0)
    gm, mp = _f(row.get('raw_gamma')), _f(row.get('raw_mask_px'))
    ew = {k: _f(row.get(col)) for k, col in EDGE_KEYS}
    st = row.get('raw_ew_state')
    ew['ew_state'] = st if isinstance(st, str) and st else None  # a missing cell reads back as NaN
    return dict(
        lum_r2post=lum['lum_r2post'],
        lum_z2_log10=lum['lum_z2_log10'],
        **ew,
        raw_gated=bool(_f(row.get('raw_gated')) == 1.0),  # NaN (a row without the column) reads as not gated
        raw_gamma=gm if math.isfinite(gm) else 1.0,
        raw_mask_px=int(mp) if math.isfinite(mp) else 0,
        decoder=row.get('raw_dec'),
        ms=row.get('raw_ms'),
        why=row.get('raw_why'),
        noise_a=a,
        noise_step=framenoise.STEP_NAMES[step],
        stored=True,
    ), None


def merged_inputs(r):
    """(features, RAW features or None, why): the merged model's inputs of one cpp row (the library's box-only p as
    fa_p, the Diffraction-Corrected fa_tile75, fa_sn, and the stored RAW features when the row has them); features is
    None when the frame gets no merged p, and why says so (no library p, or no measurable edge tile). why also tells
    why a frame has no RAW features (scored with J5 then; merged.why_j5)"""
    from field import cppmodel, diffraction, merged

    lp = cppmodel.lib_level(r)[0]
    feats = {k: r.get(k) for k in merged.JPEG + merged.NOISE}
    if not math.isfinite(_f(lp)):
        return (
            None,
            None,
            merged.OVERNOISE_WHY if merged.over_noise(feats) else 'no library p (no crisp edge in the AF box)',
        )
    feats['fa_p'] = lp
    feats['fa_tile75'] = diffraction.tile75(r)
    rawf, why = stored(r)
    if rawf is None and why is None:
        why = 'the row was analysed before the RAW step (clear the cache to analyse the folder again)'
    if rawf:
        feats.update({k: rawf[k] for k in merged.RAW + merged.EDGE})
    if merged.no_edge(feats):
        return None, rawf, merged.OVERNOISE_WHY if merged.over_noise(feats) else merged.NOEDGE_WHY
    return feats, rawf, why


def score_frames(df, uw=None):
    """the merged model's P(sharp) for the frames of a scored table (after burst.analyse: es is known), as
    columns mg_p, mg_model ('main' / 'J5' / ''), mg_why (why J5, or why no merged p). Only cpp rows of
    single-box frames get one (fa_p is the library's box-only p, cppmodel.lib_level); the other rows keep the
    backend's own model (mg_p NaN, with mg_why saying why). uw: the user's fusion weights (field/fusion_user.py; the
    balance per noise band) or None for the shipped weights."""
    import numpy as np
    from field import cppmodel, diffraction, merged

    n = len(df)
    P, MOD, WHY = np.full(n, np.nan), np.full(n, '', object), np.full(n, '', object)
    cpp = (df['box_backend'] == 'cpp').to_numpy() if 'box_backend' in df else np.zeros(n, bool)
    single = (df['af_mode'] == 'single').to_numpy() if 'af_mode' in df else np.zeros(n, bool)
    cols = [
        c
        for c in df.columns
        if c.startswith(cppmodel.PREFIX)
        or c in merged.JPEG
        or c in RAW_COLS
        or c in merged.NOISE
        or c in diffraction.INPUTS
        or c in ('iso', 'Model', 'ShutterMode')
    ]
    recs = df[cols].to_dict('records')
    # Frame Noise: one a per RAW frame from the chain over the whole folder (frame, pool of its settings, slope)
    from field import framenoise

    on = [i for i in range(n) if recs[i].get('raw_gate') == 'on']
    keyed = [
        dict(
            iso=_f(recs[i].get('iso')),
            model=recs[i].get('Model'),
            shutter=recs[i].get('ShutterMode'),
            nbits=_f(recs[i].get('raw_nbits')),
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
        recs[i]['raw_a_used'], recs[i]['raw_step'] = A[i], STEP[i]
    df['raw_a_used'], df['raw_step'] = A, STEP
    for i in range(n):
        if not single[i]:
            WHY[i] = 'the merged model scores the AF box of single-box frames'
            continue
        if not cpp[i]:
            WHY[i] = 'the merged model needs the C++ library\'s box features (cpp box backend)'
            continue
        r = recs[i]
        feats, rawf, why = merged_inputs(r)
        if feats is None:
            WHY[i] = why
            continue
        m = merged.explain(feats, uw)
        P[i], MOD[i] = m['p'], m['model']
        if m['model'] == 'J5':
            WHY[i] = merged.why_j5(feats, rawf, why)
    df['mg_p'], df['mg_model'], df['mg_why'] = P, MOD, WHY
    return df
