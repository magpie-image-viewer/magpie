# SPDX-License-Identifier: GPL-3.0-or-later
"""Focus model for the rows of the cpp box backend (libsharp features; field/boxbackend.py).

The C++ sharpness library (repository sharplib) measures the AF box with its own features. Rows
produced by the cpp backend keep them under the prefix PREFIX ('lib_': lib_es_c50, lib_ob_q25, ...),
and their focus level comes from this module, not from focus_abs.p_sharp:

  box only   the library's default model (SHARP_MODEL_CONTRAST, src/sharp.cpp model_default):
             p = logistic(b0 + b_es * es_c50 + b_es2 * es_n50 + b_ob * ob_q25), with ob_missing in place
             of the ob term when ob_q25 was not measured, no ISO term. es_c50 is the noise-corrected
             steepness of the edges that are coherent at the fine scale (detail), es_n50 that of the edges
             coherent at the coarse scale (outlines); the fit weighs them almost exactly oppositely, so p
             reads how much steeper the fine detail is than the outlines. Levels as the library:
             p >= 0.8 sharp, >= 0.5 likely, else unsure; noedge when no tile qualified for
             es_c (tiles_c 0) while the noise-corrected energy is known, except that such a box with
             texture above the grain (tx_ok) takes p = p_tex and its level (the library's texture fallback,
             off with SHARP_TEX=0 as in the library); wrongpart when a sharp/likely box
             has >= 22 outline points with a median outline blur >= 3 px; nodata without es_c50.
             classify() reproduces sharp_classify in float32, so the level equals the library's own level
             (checked on the 837 frames of the evaluation manifest, analysis-scripts/viewer/cpp_equiv.py).
  detector   focus_abs.classify's subject stage on top of the contrast level (classify_row): when the
             subject has >= 50 boundary points, focus_abs.p_bird decides, fed with the fa4 box p computed
             from the legacy fa_* columns below (focus_abs.p_sharp); p_bird < 0.5 turns a passing contrast
             level into wrongpart; no subject near the box caps a passing contrast level at unsure; otherwise
             the contrast level stands; a noedge / nodata box that the subject mask does not cover
             (focus_abs.box_off_subject, fa4c) keeps its level instead of taking p_bird's. Out of fold (leave-one-burst-out, 249 user ratings) this matches fa4
             on the python features (0.811 both) where feeding p_bird the contrast p scores 0.787;
             analysis-scripts/focus_abs/cpp_model.py and docs/viewer/FOCUS-MODEL.md ("cpp box backend").

Every cpp row stores MODEL_V as lib_model. A cached cpp row with another lib_model (for example one
measured by the library's version 2, before the texture fallback and the 16 tile grids, or by a build that still capped the grain)
is stale: boxbackend.compatible() rejects it and the viewer re-analyses it with the current library.

The cpp rows also carry the fa_* box columns, filled from the library's version-1 features with the
mapping of the library's README (legacy_fa): fa_tile75 = es_q75, fa_tiles = tiles, fa_hf = 1.5 hf_snr
+ 0.75, fa_sn = noise_sigma, fa_ob = ob_med, fa_obn = round(ob_n / 0.45). They are the inputs of the
detector stage's legacy box p and of the ratings snapshot; the box-only level does not use them.
"""

import math, os
import numpy as np

PREFIX = 'lib_'
MODEL_V = 'lib3g16h'  # the library's version-3 contrast model on 16 tile grids (bump when the library's
# features, DEFAULT or the rules change: cached rows with another value are re-analysed);
# h: classify_row keeps the Fusion Score's noedge / unsure verdict (the fa4 subject stage cannot rate a frame level v3 could not
#    measure); the first pass measures the JPEG box only for a frame with no RAW Box (boxbackend.LazyBox); the model is unchanged;
# g: the row stores es_q75_2p (the two-pass Box Edges, cppbox.box_edges_2p), read by scoring_box; the model itself is unchanged;
# c: the noise and grain estimates leave clipped 16 px blocks out (sharplib clip-noise);
# d: Diffraction Correction of the widths es_c50, es_n50, ob_q25 before the model (field/diffraction.py), coefficients unchanged;
# e: the same correction on the Subject Score's widths (classify_subject, diffraction.subj_row), coefficients unchanged;
# f: the library has no grain cap and no camera grain table (the grain energies are the frame's own estimates), coefficients unchanged

# src/sharp.cpp model_default() (library ABI 4, 16 tile grids, 14682c5)
DEFAULT = dict(
    b0=-0.76648,
    b_es=122.11794,
    b_es2=-127.61960,
    b_ob=-0.81939,
    ob_missing=-0.96942,
    t_sharp=0.80,
    t_likely=0.50,
    t_unsure=0.20,
    ob_soft=3.0,
    ob_min_n=22,
)
CPP_MODEL = dict(DEFAULT)

# library feature columns kept in a cpp row (with PREFIX); KEYS are the ones classify() reads
LIB_COLS = (
    'noise_sigma',
    'es_q50',
    'es_q75',
    'es_q75_2p',
    'tiles',
    'tiles_total',
    'hf_snr',
    'hp_snr',
    'ob_med',
    'ob_q25',
    'ob_q75',
    'ob_n',
    'noise_ref',
    'es_n50',
    'es_n75',
    'tiles_n',
    'hf_n',
    'hp_n',
    'es_c50',
    'es_c75',
    'tiles_c',
    'ms',
    'tx',
    'tx_ok',
    'tx_s',
    'p_tex',
)
KEYS = ('es_c50', 'es_n50', 'ob_q25', 'ob_med', 'ob_n', 'tiles_c', 'hf_n', 'tx_ok', 'p_tex')
LIB_INT = ('tiles', 'tiles_total', 'ob_n', 'tiles_n', 'tiles_c', 'tx_ok')
# the automatic 'wrongpart' level (outline-blur rule, subject veto, offsub case) is off since 2026-10-10 (user decision:
# "remove or hide the 'wrong part sharp' check for now"); MAGPIE_WRONGPART=1 brings it back (field/focus_abs.py uses this value)
WRONGPART = os.environ.get('MAGPIE_WRONGPART', '0').strip().lower() in ('1', 'on', 'true', 'yes')
TEX_FALLBACK = os.environ.get('SHARP_TEX', '1')[:1] != '0'  # the library's SHARP_TEX switch

PASS = ('sharp', 'likely')
LEVELS12 = (
    'sharp',
    'likely',
    'soft',
    'verysoft',
)  # the levels of a merged12 score (field/merged.py LEVELS; kept here so importing this module stays light)


def _f(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return math.nan
    return v


def _level(p, m):
    f32 = np.float32
    return 'sharp' if p >= f32(m['t_sharp']) else 'likely' if p >= f32(m['t_likely']) else 'unsure'


def classify(r, coef=None, prefix=''):
    """(p, level) of the contrast model from the library features in mapping r (keys prefix + KEYS);
    float32 arithmetic in the order of src/sharp.cpp classify(), so p and level equal the library's"""
    m = coef or CPP_MODEL
    g = lambda k: _f(r.get(prefix + k))
    f32 = np.float32
    es, es2, ob_q25, ob_med, hf = f32(g('es_c50')), f32(g('es_n50')), f32(g('ob_q25')), f32(g('ob_med')), f32(g('hf_n'))
    tiles, ob_n = g('tiles_c'), g('ob_n')
    if tiles == 0 and np.isfinite(hf):
        pt = f32(g('p_tex'))
        if TEX_FALLBACK and g('tx_ok') == 1 and np.isfinite(pt):  # texture fallback
            return float(pt), _level(pt, m)
        return math.nan, 'noedge'
    if not np.isfinite(es) or (m['b_es2'] != 0 and not np.isfinite(es2)):
        return math.nan, 'nodata'
    with np.errstate(over='ignore'):
        z = f32(m['b0']) + f32(m['b_es']) * es
        if m['b_es2'] != 0:
            z = z + f32(m['b_es2']) * es2
        if m['b_ob'] != 0:
            z = z + (f32(m['b_ob']) * ob_q25 if np.isfinite(ob_q25) else f32(m['ob_missing']))
        # exp in double rounded to float32: the correctly rounded expf of glibc (numpy's float32 exp is up to
        # 2 ulp off it); p then equals the library's on Linux, and within float32 rounding elsewhere
        e = f32(math.exp(-float(z))) if -float(z) < 88.7 else f32(np.inf)
        p = f32(1) / (f32(1) + e)
    b = _level(p, m)
    if (
        WRONGPART
        and b in ('sharp', 'likely')
        and ob_n >= m['ob_min_n']
        and np.isfinite(ob_med)
        and ob_med >= f32(m['ob_soft'])
    ):
        b = 'wrongpart'
    return float(p), b


def legacy_fa(f, prefix=''):
    """fa_* box columns from the library's version-1 features (README, "How Magpie uses the library"); f is a mapping
    or a DataFrame with the library columns"""
    g = lambda k: f[prefix + k]
    if hasattr(f, 'columns'):
        num = lambda k: np.asarray(g(k), float)
        return dict(
            fa_tile75=num('es_q75'),
            fa_tiles=num('tiles'),
            fa_hf=1.5 * num('hf_snr') + 0.75,
            fa_sn=num('noise_sigma'),
            fa_ob=num('ob_med'),
            fa_obn=np.round(num('ob_n') / 0.45),
        )
    hf = _f(g('hf_snr'))
    obn = _f(g('ob_n'))
    return dict(
        fa_tile75=_f(g('es_q75')),
        fa_tiles=int(_f(g('tiles')) or 0),
        fa_hf=1.5 * hf + 0.75,
        fa_sn=_f(g('noise_sigma')),
        fa_ob=_f(g('ob_med')),
        fa_obn=int(round(obn / 0.45)) if obn == obn else 0,
    )


def row_features(feat):
    """row keys of a cpp row from the library's Features mapping (as_dict / CSV row): PREFIX + LIB_COLS, and
    the fa_* legacy columns"""
    out = {}
    for k in LIB_COLS:
        v = feat.get(k)
        if k in LIB_INT:
            out[PREFIX + k] = int(v) if v is not None and v == v else 0
        else:
            v = _f(v)
            out[PREFIX + k] = v if math.isfinite(v) else math.nan
    out.update(legacy_fa(feat))
    out['lib_model'] = MODEL_V
    return out


def has_features(r):
    """row r carries library features (a cpp row)"""
    return (PREFIX + 'es_c50') in r


def lib_level(r):
    """(p, level) of the box-only contrast model for a cpp row (library features under PREFIX): the library's
    own score with the Diffraction Correction of its widths (field/diffraction.py; a row without the aperture or the
    pixel pitch is not corrected). The JPEG box: the display level before the RAW step and the J5 fallback's fa_p; the
    Fusion Score reads the RAW Box (raw_level, scoring_box)"""
    from field import diffraction

    return classify(diffraction.lib_row(r, PREFIX), prefix=PREFIX)


RAW_PREFIX = (
    'rb_'  # the library's features of the RAW box (RAW Box: field/rawgate.py box_features); rb_rc 0 when measured
)


def has_raw_box(r):
    """row r carries a measured RAW Box (rb_rc 0, field/rawgate.py box_features)"""
    return _f(r.get(RAW_PREFIX + 'rc')) == 0.0


def raw_fa(r):
    """the fa_* box columns of row r from its RAW Box (rb_*), for a frame whose JPEG box is not measured (merged33,
    boxbackend.finish_box): fa_tile75 = rb_es_q75 (1/px, no Diffraction Correction, as legacy_fa), fa_tiles = rb_tiles,
    fa_sn = rb_noise_sigma (grey levels), fa_ob = rb_ob_med, fa_obn = round(rb_ob_n / 0.45); fa_hf NaN (the RAW Box keeps no
    hf_snr). Needs has_raw_box(r)"""
    t, obn = _f(r.get(RAW_PREFIX + 'tiles')), _f(r.get(RAW_PREFIX + 'ob_n'))
    return dict(
        fa_tile75=_f(r.get(RAW_PREFIX + 'es_q75')),
        fa_tiles=int(t) if t == t else 0,
        fa_hf=math.nan,
        fa_sn=_f(r.get(RAW_PREFIX + 'noise_sigma')),
        fa_ob=_f(r.get(RAW_PREFIX + 'ob_med')),
        fa_obn=int(round(obn / 0.45)) if obn == obn else 0,
    )


def raw_level(r):
    """(p, level) of the box-only contrast model on the RAW Box features (columns rb_*), with the Diffraction Correction of
    its widths as lib_level has: the merged model's fa_p feature. Needs has_raw_box(r)"""
    from field import diffraction

    return classify(diffraction.lib_row(r, RAW_PREFIX), prefix=RAW_PREFIX)


def scoring_box(r):
    """(p, level, tile, noise) of the box the Fusion Score reads for row r: the RAW Box when the row has one (p and level of
    raw_level, tile its two-pass Box Edges es_q75_2p (the mean of log2 q75 at the 120 and 240 px tile) with the Diffraction Correction, noise its noise sigma, the model's noise input), else the
    JPEG box (lib_level, lib_es_q75_2p, noise NaN: the J5 fallback has no noise term)"""
    from field import diffraction

    if has_raw_box(r):
        p, b = raw_level(r)
        return p, b, diffraction.tile75(r, RAW_PREFIX + 'es_q75_2p'), _f(r.get(RAW_PREFIX + 'noise_sigma'))
    p, b = lib_level(r)
    return p, b, diffraction.tile75(r, PREFIX + 'es_q75_2p'), math.nan


def _wrongpart(r, m=None):
    """the contrast model's wrong-part rule: >= ob_min_n outline points with a median outline blur >= ob_soft, on the box the
    Fusion Score reads (the RAW Box when the row has one)"""
    m = m or CPP_MODEL
    pre = RAW_PREFIX if has_raw_box(r) else PREFIX
    ob_n, ob_med = _f(r.get(pre + 'ob_n')), np.float32(_f(r.get(pre + 'ob_med')))
    return ob_n >= m['ob_min_n'] and np.isfinite(ob_med) and ob_med >= np.float32(m['ob_soft'])


def box_level(r):
    """(p, level) of the AF box alone for a cpp row: the merged12 Fusion Score's P(sharp) and its level (field/merged.py LEVELS: sharp,
    likely, soft, verysoft) from the scored row (mg_p and mg_level, field/rawgate.py score_frames). A frame that errored (the box has
    no data) or that level v3 leaves unrated for another reason than no edge (noise-limited, no reading; merged34u) has mg_level
    'unsure' and gets no p and the level unsure. A frame without a merged score (a row of a removed backend, not yet
    scored) keeps the box-only contrast level of the box the Fusion Score reads (scoring_box: the RAW box, else the JPEG box), where
    noedge and nodata read as unsure (no merged12 level is withheld any more: a no-edge or over-noise frame is ranked and capped at
    likely inside the score). The wrong-part rule applies to a passing merged level as to the library's"""
    p, b, tile, sn = scoring_box(r)
    mp = _f(r.get('mg_p'))
    lv = r.get('mg_level')
    if lv == 'unsure':
        return mp, 'unsure'
    if (
        lv == 'noedge'
    ):  # level v3 not-measurable: no score, the verdict noedge (no rank either: the rank is the order of S)
        return mp, 'noedge'
    if lv in LEVELS12:
        if WRONGPART and lv in PASS and _wrongpart(r):
            lv = 'wrongpart'
        return mp, lv
    return p, 'unsure' if b in ('noedge', 'nodata') else b


def _num(r, k, default=math.nan):
    v = _f(r.get(k))
    return v if math.isfinite(v) else default


# ---------------------------------------------------------------- subject sources and the Subject mode
# notes/superpowers/specs/2026-09-26-subject-mode-design.md. Every frame gets six levels: the AF-box mode
# (classify_row) and the Subject mode (classify_subject) for each subject source. The coefficients below come
# from analysis-scripts/focus_abs/subject_mode.py eval (full data, the user's rated frames); the evaluation
# report is quoted in docs/viewer/FOCUS-MODEL.md ("Subject mode").
SOURCES = ('yolo',)  # focus_abs.SOURCES (kept here so importing this module stays light)
MODES = ('box', 'sub', 'mix')
LEVEL_KEYS = tuple(f'{m}.{s}' for m in MODES for s in SOURCES)
T_SHARP, T_LIKELY = 0.80, 0.50  # below T_LIKELY is unsure (the soft level was dropped 2026-10-15)
SUBJECT_LEVELS = ('sharp', 'likely', 'unsure', 'noedge', 'nosubject', 'nodata')

# the AF-box mode's p_bird coefficients: focus_abs.P_COEF (the YOLO subject's), nothing per source any more
P_COEF_SRC = {}
# the Subject mode's logistic: p = logistic(b0 + b_c * es_c50 + b_n * es_n50 + b_ob * ob_q25) on the
# features of fa_sm_*_<SUBJECT_VARIANT>, b_miss in place of the ob term without outline blur.
# SUBJECT_VARIANT 'best' (the default): the sharpest 3 x 3-tile zone of the subject (SM_V m2 and later); 'all':
# every qualifying tile of the subject after occluder rejection (SM_V m3); 'raw': all tiles without rejection.
# With occluder rejection off (subject_cpu.REJECT, the default; SM_V tag m3n) the *_all features equal *_raw.
# The variant is chosen here, not per request: set SUBJECT_VARIANT = 'all' to score every qualifying tile.
SUBJECT_VARIANT = 'best'
SUBJECT_COEF = {
    # 'best' (2026-09-30): ridge logistic (lam 1e-2, Newton on standardised features, as the earlier 'all' fit) on
    # the 226 rated frames with a measurement (sm_z3_c0.5 features, 88 sharp, 47 bursts) plus the 149 measured
    # frames of 7 high-ISO stacks of one scene (agent labels from a RAW band-pass curve, 32 sharp; the detector
    # mask where it has conf >= 0.20, else the box's inscribed ellipse, removed in track t14), a stack frame weighing 0.05 of a rated frame so the
    # shift from the rated-frames-only fit stays small. notes/2026-09-30-subject-ellipse.md has the numbers.
    'yolo': dict(b0=0.13937, b_c=63.52479, b_n=-63.25354, b_ob=-1.85621, b_miss=-4.14743),
}
SUBJECT_COEF_PROVISIONAL = False  # True while the coefficients are not fitted on the rated frames

# column prefixes per source (focus_abs.SRC_PREFIX): subject features, zone features, subject box, Subject mode
_PREFIX = {'yolo': ('fa_s_', 'fa_z_', 'subj_box', 'fa_sm_')}


def src_row(r, src):
    """row r with source src's subject columns (focus_abs.src_cols) under the YOLO names (fa_s_*, fa_z_*,
    subj_box); YOLO: r itself"""
    if src == 'yolo':
        return r
    from field import focus_abs

    out = dict(r)
    for k, col in focus_abs.src_cols(src).items():
        out[k] = r.get(col, '' if k == 'subj_box' else math.nan)
    return out


def classify_row(r, src='yolo'):
    """(p, level) of a cpp row in the AF-box mode: the contrast level (box only), with the subject stage of
    focus_abs.classify on top when the row has subject features of source src (YOLO: fa_s_*)
    and its p_bird coefficients. Rows without subject features, or with them blanked
    (--detector off), get the box-only contrast level. Import of focus_abs is deferred (it pulls numpy
    kernels in). With a merged p (mg_p) the box level is the merged level and the subject stage only vetoes it:
    p_bird < 0.5 turns a passing level into wrongpart, no subject near the box caps it at unsure; p stays the
    merged p (p_bird is fitted on the older fa4 box p and cannot use the RAW features). A box without a
    measurement (noedge / nodata) that lies off the subject (focus_abs.box_off_subject) keeps its level. A frame the Fusion Score
    could not measure (mg_level 'noedge': level v3 not measurable; 'unsure': errored, no box data, or level v3 noise-limited or
    without a reading) keeps that verdict: the old
    subject model cannot rate it (lib3g16h, owner 2026-10-27)."""
    from field import focus_abs

    p, b = box_level(r)
    if r.get('mg_level') in ('noedge', 'unsure'):  # the Fusion Score's own verdict: no level from the fa4 subject stage
        return p, b
    if src != 'yolo':
        r = src_row(r, src)
    s_bbn, s_conf = _num(r, 'fa_s_bbn', 0), _num(r, 'fa_s_conf')
    if s_bbn >= focus_abs.OB_MIN_N and not focus_abs.box_off_subject(b, _num(r, 'fa_s_cov')):
        p_leg = focus_abs.p_sharp(_num(r, 'fa_tile75'), _num(r, 'fa_hf'), _num(r, 'fa_sn'))
        pb = focus_abs.p_bird(
            p_leg, _num(r, 'fa_s_ob25'), _num(r, 'fa_s_bf25'), _num(r, 'fa_s_bb'), coef=P_COEF_SRC.get(src)
        )
        if math.isfinite(pb):
            if math.isfinite(_f(r.get('mg_p'))):  # merged p: the subject stage only vetoes a passing level
                return p, 'wrongpart' if WRONGPART and pb < 0.5 and b in PASS else b
            if pb >= 0.5:
                return pb, focus_abs.level(pb)
            return pb, 'wrongpart' if WRONGPART and b in PASS else focus_abs.level(pb)
    if s_conf == 0 and b in PASS:
        b = 'unsure'
    return p, b


def subject_level(p):
    return 'sharp' if p >= T_SHARP else 'likely' if p >= T_LIKELY else 'unsure'


def classify_subject(r, src, coef=None):
    """(p, level) of the Subject mode for source src: every qualifying tile of the subject, wherever the AF box
    is, without the tiles something else crosses (occluder rejection). nodata when the source was not computed
    (subject confidence missing); nosubject when it found no subject (confidence 0 or no mask); noedge when no
    tile of the subject qualified or every one was rejected; else the logistic's level"""
    s, _, bcol, m = _PREFIX[src]
    conf = _num(r, s + 'conf')
    if not math.isfinite(conf):
        return math.nan, 'nodata'
    if conf <= 0 or not r.get(bcol):
        return math.nan, 'nosubject'
    if not _num(r, m + 'tiles_q', 0) > 0:
        return math.nan, 'noedge'
    from field import diffraction

    r = diffraction.subj_row(r, m)  # Diffraction Correction of the widths (rows without the aperture pass unchanged)
    v = '_' + SUBJECT_VARIANT
    c, n, ob = _num(r, m + 'es_c50' + v), _num(r, m + 'es_n50' + v), _num(r, m + 'ob_q25' + v)
    if not (math.isfinite(c) and math.isfinite(n)):
        return math.nan, 'noedge'  # every tile rejected (or too few for the sharpest zone)
    k = coef or SUBJECT_COEF.get(src)
    if k is None:
        return math.nan, 'nodata'
    z = k['b0'] + k['b_c'] * c + k['b_n'] * n + (k['b_ob'] * ob if math.isfinite(ob) else k['b_miss'])
    p = 1 / (1 + math.exp(-max(-60.0, min(60.0, z))))
    return p, subject_level(p)


def levels(r):
    """{LEVEL_KEYS key: (p, level)} of row r: the three modes for every source; a source the row does not carry
    gets nodata (the AF-box mode then falls back to the box-only contrast level, as a row without the detector,
    and the AF+Subject mode to that box level)"""
    out = {}
    box = box_level(r)
    for src in SOURCES:
        out['box.' + src] = classify_row(r, src)
        out['sub.' + src] = classify_subject(r, src)
        out['mix.' + src] = combine(r, box, out['sub.' + src], src, out['box.' + src])[:2]
    return out


# ---------------------------------------------------------------- the AF+Subject mode (combined level)
# One level from the measurements the other two modes already have: the AF box alone (box_level: the library's
# contrast model on the box, without the subject stage of classify_row), the whole subject (classify_subject)
# and where the AF box sits on the subject (<prefix>cov: share of the AF box on the subject mask; <prefix>off:
# subject-box centre to AF-box centre over the AF-box size, when there is no mask). Where the two disagree and
# the box lies on the subject, the AF-box mode's level decides. The rule table is the one agreed for the
# prototype (docs/viewer/FOCUS-MODEL.md, "AF+Subject mode"); ON_COV / ON_OFF are not fitted yet.
MIX_PROVISIONAL = True  # True while the rule and its thresholds are not checked on the user's ratings
ON_COV, ON_OFF = 0.25, 0.5  # box on the subject: >= ON_COV of it on the mask, or (no mask) centres <= ON_OFF apart
MIX_CASES = ('agree', 'lag', 'onsub', 'offsub', 'nosub', 'nobox', 'none')
_LEVEL_P = {
    'sharp': (T_SHARP, 1.0),
    'likely': (T_LIKELY, T_SHARP),
    'unsure': (0.0, T_LIKELY),
    'soft': (0.0, T_LIKELY),
    'verysoft': (0.0, T_LIKELY),
}


def _state(b, p=1.0):
    """pass / fail / None (the measurement cannot tell) of a level. p: the level's p; an unsure level with no p is a frame that errored
    (the box had no data), which cannot tell; soft and verysoft are fails"""
    if b == 'unsure' and not math.isfinite(p):
        return None
    return 'pass' if b in PASS else 'fail' if b in ('unsure', 'wrongpart', 'soft', 'verysoft') else None


def _in_level(p, b):
    """p moved into level b's range (T_SHARP / T_LIKELY), so p and level agree for the burst ranking"""
    lo, hi = _LEVEL_P.get(b, (0.0, 1.0))
    if not math.isfinite(p):
        return (lo + hi) / 2
    return min(max(p, lo), hi - 1e-6 if hi < 1 else hi)


def box_on_subject(r, src):
    """True when the AF box lies on source src's subject (share of the box on the mask, else the centre offset),
    None when the row has neither"""
    s = _PREFIX[src][0]
    cov, off = _num(r, s + 'cov'), _num(r, s + 'off')
    if math.isfinite(cov):
        return cov >= ON_COV
    if math.isfinite(off):
        return off <= ON_OFF
    return None


def combine(r, box, sub, src, full=None):
    """(p, level, case) of the AF+Subject mode for source src from box = box_level(r), sub =
    classify_subject(r, src) and full = classify_row(r, src) (the AF-box mode's level, with the subject stage).
    Cases (MIX_CASES):
      agree   box and subject both pass or both fail: sharp / likely (pass), unsure (fail)
      lag     box fails, subject passes, box off the subject (the AF box lagged): the subject's level
      onsub   box and subject disagree with the box on the subject: the AF-box mode's level (full); without it, unsure (box fails) or likely
              (box passes). On the 219 rated park1 / field0925 frames the AF-box mode's level was right on
              0.61-0.76 of these frames, the box alone on 0.47-0.55 (in sample, 2026-09-27)
      offsub  box passes, subject fails, box off the subject: wrongpart
      nosub   no subject, or the subject measurement cannot tell (no crisp edge): the box level
      nobox   no box level (no crisp edge in the box, no box features): the subject level
      none    neither: the box level"""
    (pb, bb), (ps, bs) = box, sub
    xb, xs = _state(bb, pb), _state(bs, ps)
    if xs is None:
        return (pb, bb, 'nosub') if xb is not None else (pb, bb, 'none')
    if xb is None:
        return ps, bs, 'nobox'
    pm = [p for p in (pb, ps) if math.isfinite(p)]
    pm = sum(pm) / len(pm) if pm else math.nan
    if xb == xs:
        if xb == 'pass':
            b = 'sharp' if bb == 'sharp' and bs == 'sharp' else 'likely'
        else:
            b = bb if bb in ('soft', 'verysoft') else 'unsure'
        return _in_level(pm, b), b, 'agree'
    on = box_on_subject(r, src)
    if on is False:
        if xs == 'pass':
            return ps, bs, 'lag'
        if not WRONGPART:  # no wrongpart level: the box passes, the subject fails, so the box does not decide
            return ps, bs, 'offsub'
        return ps, 'wrongpart', 'offsub'
    if full is not None and _state(full[1]) is not None:
        return full[0], full[1], 'onsub'
    b = (bb if bb in ('soft', 'verysoft') else 'unsure') if xb == 'fail' else 'likely'
    return _in_level(pm, b), b, 'onsub'
