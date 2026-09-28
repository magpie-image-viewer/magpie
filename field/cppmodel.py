# SPDX-License-Identifier: GPL-3.0-or-later
"""Focus model for the rows of the cpp box backend (libsharp features; field/boxbackend.py).

The C++ sharpness library (repository r52-sharplib) measures the AF box with its own features. Rows
produced by the cpp backend keep them under the prefix PREFIX ('lib_': lib_es_c50, lib_ob_q25, ...),
and their focus band comes from this module, not from focus_abs.p_sharp:

  box only   the library's default model (SHARP_MODEL_CONTRAST, src/sharp.cpp model_default):
             p = logistic(b0 + b_es * es_c50 + b_es2 * es_n50 + b_ob * ob_q25), with ob_missing in place
             of the ob term when ob_q25 was not measured, no ISO term. es_c50 is the noise-corrected
             steepness of the edges that are coherent at the fine scale (detail), es_n50 that of the edges
             coherent at the coarse scale (outlines); the fit weighs them almost exactly oppositely, so p
             reads how much steeper the fine detail is than the outlines. Bands as the library:
             p >= 0.8 sharp, >= 0.5 likely, >= 0.2 unsure, else soft; noedge when no tile qualified for
             es_c (tiles_c 0) while the noise-corrected energy is known, except that such a box with
             texture above the grain (tx_ok) takes p = p_tex and its band (the library's texture fallback,
             off with SHARP_TEX=0 as in the library); wrongpart when a sharp/likely box
             has >= 22 outline points with a median outline blur >= 3 px; nodata without es_c50.
             classify() reproduces sharp_classify in float32, so the band equals the library's own band
             (checked on the 837 frames of the evaluation manifest, analysis-scripts/viewer/cpp_equiv.py).
  detector   focus_abs.classify's subject stage on top of the contrast band (classify_row): when the
             subject has >= 50 boundary points, focus_abs.p_bird decides, fed with the fa4 box p computed
             from the legacy fa_* columns below (focus_abs.p_sharp); p_bird < 0.5 turns a passing contrast
             band into wrongpart; no subject near the box caps a passing contrast band at unsure; otherwise
             the contrast band stands; a noedge / nodata box that the subject mask does not cover
             (focus_abs.box_off_subject, fa4c) keeps its band instead of taking p_bird's. Out of fold (leave-one-burst-out, 249 user ratings) this matches fa4
             on the python features (0.811 both) where feeding p_bird the contrast p scores 0.787;
             analysis-scripts/focus_abs/cpp_model.py and docs/viewer/FOCUS-MODEL.md ("cpp box backend").

Every cpp row stores MODEL_V as lib_model. A cached cpp row with another lib_model (for example one
measured by the library's version 2, before the grain cap, the texture fallback and the 16 tile grids)
is stale: boxbackend.compatible() rejects it and the viewer re-analyses it with the current library.

The cpp rows also carry the fa_* box columns, filled from the library's version-1 features with the
mapping of the library's README (legacy_fa): fa_tile75 = es_q75, fa_tiles = tiles, fa_hf = 1.5 hf_snr
+ 0.75, fa_sn = noise_sigma, fa_ob = ob_med, fa_obn = round(ob_n / 0.45). They are the inputs of the
detector stage's legacy box p and of the ratings snapshot; the box-only band does not use them.
"""
import math, os
import numpy as np

PREFIX = 'lib_'
MODEL_V = 'lib3g16c'    # the library's version-3 contrast model on 16 tile grids (bump when the library's
                        # features, DEFAULT or the rules change: cached rows with another value are re-analysed);
                        # c: the noise and grain estimates leave clipped 16 px blocks out (r52-sharplib clip-noise)

# src/sharp.cpp model_default() (library version 3, 16 tile grids, 14682c5)
DEFAULT = dict(b0=-0.76648, b_es=122.11794, b_es2=-127.61960, b_ob=-0.81939, ob_missing=-0.96942,
               t_sharp=0.80, t_likely=0.50, t_unsure=0.20, ob_soft=3.0, ob_min_n=22)
CPP_MODEL = dict(DEFAULT)

# library feature columns kept in a cpp row (with PREFIX); KEYS are the ones classify() reads
LIB_COLS = ('noise_sigma', 'es_q50', 'es_q75', 'tiles', 'tiles_total', 'hf_snr', 'hp_snr', 'ob_med', 'ob_q25',
            'ob_q75', 'ob_n', 'noise_ref', 'es_n50', 'es_n75', 'tiles_n', 'hf_n', 'hp_n', 'es_c50', 'es_c75',
            'tiles_c', 'ms', 'tx', 'tx_ok', 'tx_s', 'p_tex')
KEYS = ('es_c50', 'es_n50', 'ob_q25', 'ob_med', 'ob_n', 'tiles_c', 'hf_n', 'tx_ok', 'p_tex')
LIB_INT = ('tiles', 'tiles_total', 'ob_n', 'tiles_n', 'tiles_c', 'tx_ok')
TEX_FALLBACK = os.environ.get('SHARP_TEX', '1')[:1] != '0'     # the library's SHARP_TEX switch

PASS = ('sharp', 'likely')


def _f(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return math.nan
    return v


def _band(p, m):
    f32 = np.float32
    return 'sharp' if p >= f32(m['t_sharp']) else 'likely' if p >= f32(m['t_likely']) else \
        'unsure' if p >= f32(m['t_unsure']) else 'soft'


def classify(r, coef=None, prefix=''):
    """(p, band) of the contrast model from the library features in mapping r (keys prefix + KEYS);
    float32 arithmetic in the order of src/sharp.cpp classify(), so p and band equal the library's"""
    m = coef or CPP_MODEL
    g = lambda k: _f(r.get(prefix + k))
    f32 = np.float32
    es, es2, ob_q25, ob_med, hf = f32(g('es_c50')), f32(g('es_n50')), f32(g('ob_q25')), f32(g('ob_med')), f32(g('hf_n'))
    tiles, ob_n = g('tiles_c'), g('ob_n')
    if tiles == 0 and np.isfinite(hf):
        pt = f32(g('p_tex'))
        if TEX_FALLBACK and g('tx_ok') == 1 and np.isfinite(pt):      # texture fallback
            return float(pt), _band(pt, m)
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
    b = _band(p, m)
    if b in ('sharp', 'likely') and ob_n >= m['ob_min_n'] and np.isfinite(ob_med) and ob_med >= f32(m['ob_soft']):
        b = 'wrongpart'
    return float(p), b


def legacy_fa(f, prefix=''):
    """fa_* box columns from the library's version-1 features (README, "Integration into r52"); f is a mapping
    or a DataFrame with the library columns"""
    g = lambda k: f[prefix + k]
    if hasattr(f, 'columns'):
        num = lambda k: np.asarray(g(k), float)
        return dict(fa_tile75=num('es_q75'), fa_tiles=num('tiles'), fa_hf=1.5 * num('hf_snr') + 0.75,
                    fa_sn=num('noise_sigma'), fa_ob=num('ob_med'), fa_obn=np.round(num('ob_n') / 0.45))
    hf = _f(g('hf_snr'))
    obn = _f(g('ob_n'))
    return dict(fa_tile75=_f(g('es_q75')), fa_tiles=int(_f(g('tiles')) or 0), fa_hf=1.5 * hf + 0.75,
                fa_sn=_f(g('noise_sigma')), fa_ob=_f(g('ob_med')), fa_obn=int(round(obn / 0.45)) if obn == obn else 0)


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


def lib_band(r):
    """(p, band) of the box-only contrast model for a cpp row (library features under PREFIX): the library's
    own score, and the merged model's fa_p feature"""
    return classify(r, prefix=PREFIX)


def _wrongpart(r, m=None):
    """the contrast model's wrong-part rule: >= ob_min_n outline points with a median outline blur >= ob_soft"""
    m = m or CPP_MODEL
    ob_n, ob_med = _f(r.get(PREFIX + 'ob_n')), np.float32(_f(r.get(PREFIX + 'ob_med')))
    return ob_n >= m['ob_min_n'] and np.isfinite(ob_med) and ob_med >= np.float32(m['ob_soft'])


def box_band(r):
    """(p, band) of the AF box alone for a cpp row: the merged model's P(sharp) and its band (field/merged.py
    BANDS) when the scored row carries one (mg_p, field/rawgate.py score_frames), else the library's contrast
    band (lib_band). noedge / nodata of the library stand (no library p, no merged p); the wrong-part rule
    applies to a passing merged band as to the library's"""
    p, b = lib_band(r)
    mp = _f(r.get('mg_p'))
    if not math.isfinite(mp) or b in ('noedge', 'nodata'):
        return p, b
    from field import merged
    nb = merged.band(mp)
    if nb in PASS and _wrongpart(r):
        nb = 'wrongpart'
    return mp, nb


def _num(r, k, default=math.nan):
    v = _f(r.get(k))
    return v if math.isfinite(v) else default


# ---------------------------------------------------------------- subject sources and the Subject mode
# notes/superpowers/specs/2026-09-26-subject-mode-design.md. Every frame gets six bands: the AF-box mode
# (classify_row) and the Subject mode (classify_subject) for each subject source. The coefficients below come
# from analysis-scripts/focus_abs/subject_mode.py eval (full data, the user's rated frames); the evaluation
# report is quoted in docs/viewer/FOCUS-MODEL.md ("Subject mode").
SOURCES = ('camera', 'yolo', 'hybrid')          # focus_abs.SOURCES (kept here so importing this module stays light)
MODES = ('box', 'sub', 'mix')
BAND_KEYS = tuple(f'{m}.{s}' for m in MODES for s in SOURCES)
T_SHARP, T_LIKELY, T_UNSURE = 0.80, 0.50, 0.20
SUBJECT_BANDS = ('sharp', 'likely', 'unsure', 'soft', 'noedge', 'nosubject', 'nodata')

# the AF-box mode's p_bird coefficients per source (focus_abs.P_COEF form); YOLO keeps focus_abs.P_COEF
P_COEF_SRC = {
    # analysis-scripts/focus_abs/subject_mode.py eval, full data (249 rated frames, 2026-09-26). Camera: the
    # refit on the c1 masks of the benchmark run gave the same coefficients to 4 decimals.
    'camera': {
        ('bf', 1, 1): (2.5564, 0.6423, -1.4410, -0.7428),
        ('bf', 1, 0): (0.6059, 0.7355, 0.0000, -0.9522),
        ('bf', 0, 1): (3.6654, 0.0000, -1.6530, -1.0411),
        ('bf', 0, 0): (1.5254, 0.0000, 0.0000, -1.3437),
        ('bb', 1, 1): (2.9074, 0.6567, -1.4164, -0.7934),
        ('bb', 1, 0): (0.9079, 0.7646, 0.0000, -0.9152),
        ('bb', 0, 1): (3.9132, 0.0000, -1.6541, -0.9508),
        ('bb', 0, 0): (1.6960, 0.0000, 0.0000, -1.1422),
    },
    'hybrid': {         # Hybrid h2 masks (subject model s2), refitted 2026-09-26
        ('bf', 1, 1): (3.2841, 0.6211, -1.7517, -0.9486),
        ('bf', 1, 0): (1.0738, 0.7106, 0.0000, -1.3399),
        ('bf', 0, 1): (4.4860, 0.0000, -1.9687, -1.3546),
        ('bf', 0, 0): (2.0165, 0.0000, 0.0000, -1.8068),
        ('bb', 1, 1): (3.5746, 0.6467, -1.6916, -0.9635),
        ('bb', 1, 0): (1.4367, 0.7578, 0.0000, -1.2662),
        ('bb', 0, 1): (4.6605, 0.0000, -1.9545, -1.1735),
        ('bb', 0, 0): (2.1684, 0.0000, 0.0000, -1.5009),
    },
}
# the Subject mode's logistic per source: p = logistic(b0 + b_c * es_c50 + b_n * es_n50 + b_ob * ob_q25) on the
# features of <prefix>sm_*_<SUBJECT_VARIANT>, b_miss in place of the ob term without outline blur.
# SUBJECT_VARIANT 'all': every qualifying tile of the subject after occluder rejection (SM_V m3); 'best': the
# sharpest 3 x 3-tile zone (the earlier model, SM_V m2); 'raw': all tiles without rejection. With occluder
# rejection off (subject_cpu.REJECT, the default; SM_V tag m3n) the *_all features equal *_raw.
SUBJECT_VARIANT = 'all'
SUBJECT_COEF = {
    # analysis-scripts/focus_abs/subject_mode.py eval --sm (smgrid --zone 3 --cover 0.5), full data: the 249
    # frames the user rated, m3 features (all qualifying tiles after occluder rejection), Hybrid h2, subject
    # model s2 (2026-09-26). The provisional coefficients fitted on unrated frames before were camera
    # b0=-14.32995 b_c=45.22606 b_n=31.47497 b_ob=-1.64494 b_miss=-1.76628; yolo -1.99394 112.00266 -64.50199
    # -8.43491 -9.65299; hybrid -7.38973 38.61780 2.50459 -1.16701 -1.37481. The earlier sharpest-zone model
    # (variant 'best', m2, 249 rated frames): camera -2.37613 81.52989 -73.96744 -1.45822 -7.24403; yolo
    # 0.16333 73.75315 -73.39026 -2.15871 -11.51697; hybrid 0.01195 77.63511 -74.97726 -2.39751 -12.26141.
    'camera': dict(b0=-2.81931, b_c=91.26613, b_n=-78.99746, b_ob=-1.53790, b_miss=-7.06995),
    'yolo': dict(b0=4.44655, b_c=112.80678, b_n=-125.61094, b_ob=-3.63865, b_miss=-4.57016),
    'hybrid': dict(b0=-1.02434, b_c=81.66554, b_n=-69.96105, b_ob=-2.67187, b_miss=-12.43557),
}
SUBJECT_COEF_PROVISIONAL = False    # True while the coefficients are not fitted on the rated frames

# column prefixes per source (focus_abs.SRC_PREFIX): subject features, zone features, subject box, Subject mode
_PREFIX = {'yolo': ('fa_s_', 'fa_z_', 'subj_box', 'fa_sm_'), 'camera': ('cs_', 'cs_z_', 'cs_box', 'cs_sm_'),
           'hybrid': ('hs_', 'hs_z_', 'hs_box', 'hs_sm_')}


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
    """(p, band) of a cpp row in the AF-box mode: the contrast band (box only), with the subject stage of
    focus_abs.classify on top when the row has detector features of source src (YOLO: fa_s_*; Camera: cs_*;
    Hybrid: hs_*) and that source's p_bird coefficients. Rows without subject features, or with them blanked
    (--detector off), get the box-only contrast band. Import of focus_abs is deferred (it pulls numpy
    kernels in). With a merged p (mg_p) the box band is the merged band and the subject stage only vetoes it:
    p_bird < 0.5 turns a passing band into wrongpart, no subject near the box caps it at unsure; p stays the
    merged p (p_bird is fitted on the older fa4 box p and cannot use the RAW features). A box without a
    measurement (noedge / nodata) that lies off the subject (focus_abs.box_off_subject) keeps its band."""
    from field import focus_abs
    p, b = box_band(r)
    if src != 'yolo':
        r = src_row(r, src)
    s_bbn, s_conf = _num(r, 'fa_s_bbn', 0), _num(r, 'fa_s_conf')
    if s_bbn >= focus_abs.OB_MIN_N and not focus_abs.box_off_subject(b, _num(r, 'fa_s_cov')):
        p_leg = focus_abs.p_sharp(_num(r, 'fa_tile75'), _num(r, 'fa_hf'), _num(r, 'iso'))
        pb = focus_abs.p_bird(p_leg, _num(r, 'fa_s_ob25'), _num(r, 'fa_s_bf25'), _num(r, 'fa_s_bb'),
                              coef=P_COEF_SRC.get(src))
        if math.isfinite(pb):
            if math.isfinite(_f(r.get('mg_p'))):     # merged p: the subject stage only vetoes a passing band
                return p, 'wrongpart' if pb < 0.5 and b in PASS else b
            if pb >= 0.5:
                return pb, focus_abs.band(pb)
            return pb, 'wrongpart' if b in PASS else focus_abs.band(pb)
    if s_conf == 0 and b in PASS:
        b = 'unsure'
    return p, b


def subject_band(p):
    return 'sharp' if p >= T_SHARP else 'likely' if p >= T_LIKELY else 'unsure' if p >= T_UNSURE else 'soft'


def classify_subject(r, src, coef=None):
    """(p, band) of the Subject mode for source src: every qualifying tile of the subject, wherever the AF box
    is, without the tiles something else crosses (occluder rejection). nodata when the source was not computed
    (subject confidence missing); nosubject when it found no subject (confidence 0 or no mask); noedge when no
    tile of the subject qualified or every one was rejected; else the logistic's band"""
    s, _, bcol, m = _PREFIX[src]
    conf = _num(r, s + 'conf')
    if not math.isfinite(conf):
        return math.nan, 'nodata'
    if conf <= 0 or not r.get(bcol):
        return math.nan, 'nosubject'
    if not _num(r, m + 'tiles_q', 0) > 0:
        return math.nan, 'noedge'
    v = '_' + SUBJECT_VARIANT
    c, n, ob = _num(r, m + 'es_c50' + v), _num(r, m + 'es_n50' + v), _num(r, m + 'ob_q25' + v)
    if not (math.isfinite(c) and math.isfinite(n)):
        return math.nan, 'noedge'       # every tile rejected (or too few for the sharpest zone)
    k = coef or SUBJECT_COEF.get(src)
    if k is None:
        return math.nan, 'nodata'
    z = k['b0'] + k['b_c'] * c + k['b_n'] * n + (k['b_ob'] * ob if math.isfinite(ob) else k['b_miss'])
    p = 1 / (1 + math.exp(-max(-60.0, min(60.0, z))))
    return p, subject_band(p)


def bands(r):
    """{BAND_KEYS key: (p, band)} of row r: the three modes for every source; a source the row does not carry
    gets nodata (the AF-box mode then falls back to the box-only contrast band, as a row without the detector,
    and the AF+Subject mode to that box band)"""
    out = {}
    box = box_band(r)
    for src in SOURCES:
        out['box.' + src] = classify_row(r, src)
        out['sub.' + src] = classify_subject(r, src)
        out['mix.' + src] = combine(r, box, out['sub.' + src], src, out['box.' + src])[:2]
    return out


# ---------------------------------------------------------------- the AF+Subject mode (combined band)
# One band from the measurements the other two modes already have: the AF box alone (box_band: the library's
# contrast model on the box, without the subject stage of classify_row), the whole subject (classify_subject)
# and where the AF box sits on the subject (<prefix>cov: share of the AF box on the subject mask; <prefix>off:
# subject-box centre to AF-box centre over the AF-box size, when there is no mask). Where the two disagree and
# the box lies on the subject, the subject's parts decide in Canon's order: eye, then head, then upper body,
# then body (field/parts.py, part_verdict), when the parts stage ran. The rule table is the one agreed for the
# prototype (docs/viewer/FOCUS-MODEL.md, "AF+Subject mode"); ON_COV / ON_OFF are not fitted yet.
MIX_PROVISIONAL = True      # True while the rule and its thresholds are not checked on the user's ratings
ON_COV, ON_OFF = 0.25, 0.5  # box on the subject: >= ON_COV of it on the mask, or (no mask) centres <= ON_OFF apart
MIX_CASES = ('agree', 'lag', 'part', 'onsub', 'offsub', 'nosub', 'nobox', 'none')   # 'part' as 'part.<level>'
_BAND_P = {'sharp': (T_SHARP, 1.0), 'likely': (T_LIKELY, T_SHARP), 'unsure': (T_UNSURE, T_LIKELY),
           'soft': (0.0, T_UNSURE)}
_parts = []


def _part_verdict(r):
    """field/parts.part_verdict(r) -> (level, p, band), or None without the parts stage"""
    if not _parts:
        try:
            from field.parts import part_verdict
        except ImportError:
            part_verdict = None
        _parts.append(part_verdict)
    return _parts[0](r) if _parts[0] else None


def _state(b):
    """pass / fail / None (the measurement cannot tell) of a band"""
    return 'pass' if b in PASS else 'fail' if b in ('unsure', 'soft', 'wrongpart') else None


def _in_band(p, b):
    """p moved into band b's range (T_SHARP / T_LIKELY / T_UNSURE), so p and band agree for the burst ranking"""
    lo, hi = _BAND_P.get(b, (0.0, 1.0))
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
    """(p, band, case) of the AF+Subject mode for source src from box = box_band(r), sub =
    classify_subject(r, src) and full = classify_row(r, src) (the AF-box mode's band, with the subject stage).
    Cases (MIX_CASES):
      agree   box and subject both pass or both fail: sharp / likely (pass), unsure / soft (fail)
      lag     box fails, subject passes, box off the subject (the AF box lagged): the subject's band
      part    box and subject disagree with the box on the subject: the band of the highest-priority part
              measured (eye, head, upper body, body; field/parts.py); the case is 'part.<level>'
              (part.eye, part.head, part.upper, part.body)
      onsub   same, without parts: the AF-box mode's band (full); without it, unsure (box fails) or likely
              (box passes). On the 219 rated park1 / field0925 frames the AF-box mode's band was right on
              0.61-0.76 of these frames, the box alone on 0.47-0.55 (in sample, 2026-09-27)
      offsub  box passes, subject fails, box off the subject: wrongpart
      nosub   no subject, or the subject measurement cannot tell (no crisp edge): the box band
      nobox   no box band (no crisp edge in the box, no box features): the subject band
      none    neither: the box band"""
    (pb, bb), (ps, bs) = box, sub
    xb, xs = _state(bb), _state(bs)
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
            b = 'unsure' if bb != 'soft' and bs != 'soft' else 'soft'
        return _in_band(pm, b), b, 'agree'
    on = box_on_subject(r, src)
    if on is False:
        if xs == 'pass':
            return ps, bs, 'lag'
        return ps, 'wrongpart', 'offsub'
    pv = _part_verdict(r)
    if pv and pv[0] and math.isfinite(pv[1]):
        return pv[1], pv[2], 'part.' + pv[0]
    if full is not None and _state(full[1]) is not None:
        return full[0], full[1], 'onsub'
    b = 'unsure' if xb == 'fail' else 'likely'
    return _in_band(pm, b), b, 'onsub'
