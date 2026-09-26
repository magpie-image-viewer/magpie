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
             the contrast band stands. Out of fold (leave-one-burst-out, 249 user ratings) this matches fa4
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
MODEL_V = 'lib3g16'     # the library's version-3 contrast model on 16 tile grids (bump when the library's
                        # features, DEFAULT or the rules change: cached rows with another value are re-analysed)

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


def box_band(r):
    """(p, band) of the box-only contrast model for a cpp row (library features under PREFIX)"""
    return classify(r, prefix=PREFIX)


def _num(r, k, default=math.nan):
    v = _f(r.get(k))
    return v if math.isfinite(v) else default


def classify_row(r):
    """(p, band) of a cpp row: the contrast band (box only), with the subject stage of focus_abs.classify on
    top when the row has detector features (fa_s_*). Rows without subject features, or with them blanked
    (--detector off), get the box-only contrast band. Import of focus_abs is deferred (it pulls numpy
    kernels in)."""
    from field import focus_abs
    p, b = box_band(r)
    s_bbn, s_conf = _num(r, 'fa_s_bbn', 0), _num(r, 'fa_s_conf')
    if s_bbn >= focus_abs.OB_MIN_N:
        p_leg = focus_abs.p_sharp(_num(r, 'fa_tile75'), _num(r, 'fa_hf'), _num(r, 'iso'))
        pb = focus_abs.p_bird(p_leg, _num(r, 'fa_s_ob25'), _num(r, 'fa_s_bf25'), _num(r, 'fa_s_bb'))
        if math.isfinite(pb):
            if pb >= 0.5:
                return pb, focus_abs.band(pb)
            return pb, 'wrongpart' if b in PASS else focus_abs.band(pb)
    if s_conf == 0 and b in PASS:
        b = 'unsure'
    return p, b
