# SPDX-License-Identifier: GPL-3.0-or-later
"""Diffraction Correction: the readings of a frame are corrected for the blur the aperture alone puts on it.

The user's meaning of a level is "the frame physically can not be any sharper than this", so the loss that the
aperture forces on a perfectly focused frame must not count against it. The correction removes the whole diffraction
term of the frame's own effective f-number (the "abs" anchor of the research spike, notes/eagle/2026-10-07-diffraction-
noise-plan.md, sections 2, 4 and 8). The Fusion weights and the other coefficients are unchanged: only the inputs move.

Inputs come from the file only (no lens or body table):
  N       EXIF FNumber of the row (fnum). Canon's value already includes an extender: never multiply by the Extender tag
  pitch   sensor diagonal from the focal-plane resolution tags over the image size (optics.pitch_from_diag), um
  m       thin-lens magnification from the focus distance tag fd_mm (optics.magnification); N_eff = N (1 + m).
          Unknown m (no focus distance, closer than the thin-lens limit): m = 0 and the flag says so.
fd_mm is used, not the lag-corrected fd_img, so the correction is the same in the analysis pass and in a later rescore.

Flag (row column diff): 'abs' (N, pitch and m known), 'abs-m0' (m unknown, N_eff = N), 'abs-mhigh' (m above MHIGH: the
focus distance is coarse there, corrected all the same), 'none' (N or pitch unknown: no correction, the old values
exactly), 'off' (MAGPIE_DIFFRACTION=0).

What is corrected (each one only when the flag is not 'none' / 'off'):
  RAW Detail  lum_r2post: r2 - delta_r2 before the posterior (r2_shift, posterior in field/rawfeat.py). The detection
              SNR lum_z2_log10 is not corrected.
  JPEG        the widths behind fa_tile75, es_c50, es_n50 (steepness) and ob_q25 (outline blur, half-resolution px):
              s_c = sqrt(s^2 - s_airy^2) with the floor of width_fix, through the steepness <-> width map of the
              library's 0.5 prefilter. They feed fa_p (Detail Contrast, cppmodel.lib_level), J5 and the Fusion Score.

  Subject mode  the Subject Score's inputs fa_sm_es_c50_*, fa_sm_es_n50_* (steepness) and fa_sm_ob_q25_* (outline blur,
              half-resolution px) of every variant (best, all, raw) take the same corrections as the AF box's lib_*
              features (subj_row). The Subject Score's missing-outline constant b_miss is a logistic weight, not a
              width: it stays. The Subject Fusion zone score already goes through the box path (track.measure).

Physics: the exact polychromatic diffraction MTF of a circular, aberration-free pupil over 450-650 nm (uniform
weight), units: pitch in um, frequency in cycles per sensor px, widths in sensor px (the embedded JPEG is full size,
so a JPEG px is a sensor px). numpy only.
"""

import math
import os

import numpy as np

ENABLED = os.environ.get('MAGPIE_DIFFRACTION', '1').strip().lower() not in ('0', 'off', 'no', 'false')
INPUTS = ('fnum', 'fl', 'fd_mm', 'sensor_diag', 'img_w', 'img_h')  # row columns the terms are computed from
COLS = ('diff', 'diff_neff', 'diff_sa', 'diff_dr2')  # row columns of row_cols()

LAMBDAS_UM = np.linspace(0.45, 0.65, 21)  # visible band, uniform weight
GAUSS_K = 0.42  # sigma of the Gaussian fit to the Airy pattern, in units of lambda * N
LAMBDA_MID_UM = 0.55
S0_PX = float(np.hypot(0.5, 0.29))  # in-focus floor sqrt(OLPF^2 + pixel^2) in sensor px (OLPF inferred, plan section 2)
PREFILTER_VAR = 0.25  # the library's Gaussian 0.5 prefilter on steepness readings
REF_BAND = (0.05, 0.10)  # RAW Detail coarse band (cycles per sensor px)
B2_BAND = (0.15, 0.25)  # RAW Detail fine band
MHIGH = 0.25  # magnification above which the focus distance tag is too coarse for N_eff: flagged
_MEMO = {}  # INPUTS values -> terms
_PHYS = {}  # (n_eff rounded 0.01, pitch rounded 0.001) -> delta_r2


def _f(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return math.nan
    return v if math.isfinite(v) else math.nan


# ---- physics -------------------------------------------------------------------------------------------------------
def mtf_circular(nu):
    """diffraction MTF of a circular pupil at normalised frequency nu = f / fc, fc = 1 / (lambda N)"""
    nu = np.clip(np.abs(nu), 0.0, 1.0)
    return (2.0 / np.pi) * (np.arccos(nu) - nu * np.sqrt(1.0 - nu * nu))


def mtf_poly(f_cyc_px, n_eff, pitch_um):
    """polychromatic diffraction MTF at spatial frequency f (cycles per sensor px)"""
    nu = (np.asarray(f_cyc_px, float)[..., None] / pitch_um) * LAMBDAS_UM * n_eff
    return mtf_circular(nu).mean(axis=-1)


def band_mean_sq(lo, hi, n_eff, pitch_um):
    """mean of MTF^2 over an annulus lo..hi, weighted by the ring circumference (2-D spectrum bins are uniform in area)"""
    f = np.linspace(lo, hi, 201)
    return float(np.sum(mtf_poly(f, n_eff, pitch_um) ** 2 * f) / np.sum(f))


def delta_r2(n_eff, pitch_um):
    """expected shift of the RAW Detail ratio r2 = log10(S_B2 / S_REF) that diffraction alone causes (relative to N -> 0);
    n_eff rounded to 0.01 and pitch to 0.001 um (memoised)"""
    k = (round(float(n_eff), 2), round(float(pitch_um), 3))
    if k not in _PHYS:
        _PHYS[k] = float(np.log10(band_mean_sq(*B2_BAND, *k) / band_mean_sq(*REF_BAND, *k)))
    return _PHYS[k]


def sigma_airy(n_eff, pitch_um):
    """Gaussian-equivalent Airy sigma in sensor px (not the disc diameter 2.44 lambda N / pitch)"""
    return GAUSS_K * LAMBDA_MID_UM * n_eff / pitch_um


def width_fix(s, sa, s_min=S0_PX):
    """s: width (px), sa: Airy sigma of the frame. s_c^2 = max(s^2 - sa^2, min(s, s_min)^2): a width already under the
    floor stays (never raised)"""
    s = np.asarray(s, float)
    return np.sqrt(np.maximum(s * s - sa * sa, np.minimum(s, s_min) ** 2))


def es_to_width(es):
    """steepness max|grad|/range of a Gaussian edge seen through the library's 0.5 prefilter -> sigma (sensor px)"""
    es = np.asarray(es, float)
    with np.errstate(divide='ignore', invalid='ignore'):
        return np.sqrt(np.maximum(1.0 / (2 * np.pi * es * es) - PREFILTER_VAR, 1e-6))


def width_to_es(s):
    return 1.0 / np.sqrt(2 * np.pi * (np.asarray(s, float) ** 2 + PREFILTER_VAR))


def es_fix(es, sa):
    """steepness es with the Airy width of sigma sa (px) taken out; NaN and non-positive values stay as they are"""
    es = np.asarray(es, float)
    with np.errstate(invalid='ignore'):
        ok = es > 0
    out = np.where(ok, width_to_es(width_fix(es_to_width(np.where(ok, es, 1.0)), sa)), es)
    return out if out.ndim else float(out)


def ob_fix(ob, sa):
    """outline blur ob_q25 is in half-resolution px: the Airy sigma and the floor are halved"""
    ob = np.asarray(ob, float)
    with np.errstate(invalid='ignore'):
        ok = ob > 0
    out = np.where(ok, width_fix(np.where(ok, ob, 1.0), 0.5 * sa, 0.5 * S0_PX), ob)
    return out if out.ndim else float(out)


# ---- the terms of a frame ------------------------------------------------------------------------------------------
def terms(r):
    """the diffraction terms of the frame row r (keys fnum, fl, fd_mm, sensor_diag, img_w, img_h; missing ones are
    unknown) -> dict(diff flag, n_eff, pitch, sa (Airy sigma, px), dr2 (RAW Detail shift)); sa and dr2 are None when
    the flag is 'none' or 'off'"""
    out = dict(diff='off', n_eff=math.nan, pitch=math.nan, sa=None, dr2=None)
    if not ENABLED:
        return out
    key = tuple(r.get(k) for k in INPUTS)
    try:
        if key in _MEMO:
            return _MEMO[key]
    except TypeError:  # an unhashable value: no memo
        key = None
    n, diag, w, h = _f(r.get('fnum')), _f(r.get('sensor_diag')), _f(r.get('img_w')), _f(r.get('img_h'))
    pitch = 1000.0 * diag / math.hypot(w, h) if diag > 0 and w > 0 and h > 0 else math.nan
    if not (n > 0 and pitch > 0):
        out['diff'] = 'none'
    else:
        from field import optics

        m = optics.magnification(dict(fl=r.get('fl'), fd_mm=r.get('fd_mm')))['m']
        flag = 'abs-m0' if m is None else 'abs-mhigh' if m > MHIGH else 'abs'
        ne = n * (1.0 + (m or 0.0))
        out.update(
            diff=flag,
            n_eff=ne,
            pitch=pitch,
            sa=float(sigma_airy(ne, pitch)),
            dr2=delta_r2(ne, pitch),
        )
    if key is not None:
        _MEMO[key] = out
    return out


def row_cols(r):
    """the terms as row columns COLS (diff: the flag; diff_neff, diff_sa, diff_dr2: NaN without a correction)"""
    t = terms(r)
    nan = math.nan
    return dict(
        diff=t['diff'],
        diff_neff=t['n_eff'] if t['sa'] is not None else nan,
        diff_sa=t['sa'] if t['sa'] is not None else nan,
        diff_dr2=t['dr2'] if t['dr2'] is not None else nan,
    )


# ---- corrections of the readings -----------------------------------------------------------------------------------
def lib_row(r, prefix='lib_'):
    """row r with the library widths es_c50, es_n50 and ob_q25 (keys prefix + name) corrected, for
    cppmodel.classify; r itself when there is nothing to correct"""
    sa = terms(r)['sa']
    if sa is None:
        return r
    out = dict(r)
    for k in ('es_c50', 'es_n50'):
        out[prefix + k] = es_fix(_f(r.get(prefix + k)), sa)
    out[prefix + 'ob_q25'] = ob_fix(_f(r.get(prefix + 'ob_q25')), sa)
    return out


def subj_row(r, prefix='fa_sm_'):
    """row r with the Subject-mode widths (keys prefix + es_c50_<variant>, es_n50_<variant>, ob_q25_<variant> for
    every variant present) corrected as lib_row corrects the AF box's, for cppmodel.classify_subject; r itself when
    there is nothing to correct (no aperture or pixel pitch in the row, or MAGPIE_DIFFRACTION=0)"""
    sa = terms(r)['sa']
    if sa is None:
        return r
    out = dict(r)
    for k in r:
        if not k.startswith(prefix):
            continue
        name = k[len(prefix) :]
        if name.startswith(('es_c50', 'es_n50')):
            out[k] = es_fix(_f(r[k]), sa)
        elif name.startswith('ob_q25'):
            out[k] = ob_fix(_f(r[k]), sa)
    return out


def tile75(r, key='fa_tile75'):
    """the steepness of the sharpest tiles (fa_tile75, the J5 and Fusion input) with the Airy width taken out; the stored
    value when there is nothing to correct"""
    sa = terms(r)['sa']
    v = _f(r.get(key))
    return v if sa is None or not math.isfinite(v) else es_fix(v, sa)


def r2_shift(r):
    """delta_r2 to take off the RAW Detail ratio r2 of the frame row r, or None when it is not corrected"""
    return terms(r)['dr2']
