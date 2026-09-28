# SPDX-License-Identifier: GPL-3.0-or-later
"""Merged sharpness model: P(sharp) of a frame from the embedded JPEG and the RAW (J5+N2 x ISO).

Model. A logistic regression on seven features of the AF box:

  JPEG (J5)  fa_p, es, fa_tile75, fa_hf, fa_ob   the C++ library's box features and the burst focus score, as
                                                 stored in the frame's row (field/cppmodel.py legacy_fa,
                                                 field/burst.py focus_scores)
  RAW  (N2)  lum_r2post, lum_z2_log10            noise-free fine-detail features of the Bayer mosaic
                                                 (field/rawfeat.py)

with an ISO interaction:

  logit = w0 + sum_i w_i z_i + sum_i w'_i z_i L + w_L L,   L = log2(ISO / 1600)
  z_i = clip((x_i - mu_i) / sd_i, -6, 6), a missing x_i (None / NaN) replaced by median_i first
  P(sharp) = 1 / (1 + exp(-logit))

Fit. L2 logistic (lambda 5 on the standardised weights, bias unpenalised) on 854 human-labelled frames in 47
bursts (positive = graded sharp; frames tagged no subject / wrong part dropped), ISO 400-12800.
Leave-one-burst-out AUC 0.911 [0.877, 0.937] (bootstrap over bursts), +0.112 over the JPEG-only model;
within-burst pair accuracy 0.934. In-sample AUC 0.930.

Fallback. Below ISO 1600 the labelled set holds no soft frames (50 frames, 4 bursts, all sharp), so the RAW
gain is untested there and the JPEG-only model J5 is used: the same five JPEG features, no ISO term, refitted
exactly as the study's gating did (lambda 5, all 854 frames; its leave-one-burst-out AUC is 0.797). J5 is also
used when the ISO is unknown or neither RAW feature is available (a frame without RAW); the main model was
fitted with both RAW features present on every frame.

Gate. Whether a frame gets RAW features at all is decided before the RAW decode by field/rawgate.py: the
library's noise sigma of the AF box in the JPEG (fa_sn) against a threshold calibrated per camera setting when
a folder is opened (Noise Anchor; 2.3 on the labelled R5 Mark II shoot, static per-camera rules as the fallback)
and the ISO floor ISO_MIN_RAW. A frame gated off is scored with J5.

Bands. BANDS are the merged p's band thresholds (sharp >= 0.90, likely >= 0.70, unsure >= 0.40, else soft). The
merged p is calibrated (out of fold, the share of sharp frames per p bin follows p), so the library's 0.8 / 0.5 /
0.2 would pass many more frames than today's bands. These thresholds keep the share of sharp frames per band
close to that of the library bands on the 854 labelled frames (out of fold: sharp 0.96 against 0.92, likely 0.83
against 0.87, unsure 0.58 against 0.62, soft 0.12 against 0.33) and the sharp share of the passing bands (sharp
+ likely) the same (0.898 against 0.892, difference +0.006 [-0.041, +0.051]), while they pass 0.77 of the sharp
frames instead of 0.41 (+0.35 [+0.19, +0.52]); docs/viewer/FOCUS-MODEL.md, "Merged model: bands".
"""
import math

MODEL_V = 'merged2'   # merged2: the noise gate (field/rawgate.py) and BANDS; coefficients as merged1
ISO_MIN_RAW = 1600
BANDS = (0.90, 0.70, 0.40)      # sharp, likely, unsure

JPEG = ('fa_p', 'es', 'fa_tile75', 'fa_hf', 'fa_ob')
RAW = ('lum_r2post', 'lum_z2_log10')

# (feature, w_main, w_x_log2iso, median, mu, sd) of the main model J5+N2 x ISO
MAIN = dict(
    bias=-0.10859766245673451,
    w_log2iso=0.624706123811992,
    terms=(
        ('fa_p', 0.5263314047991475, -0.47667078668433677, 0.6306270168165563, 0.5555126971126488, 0.3387575018542601),
        ('es', 0.7374957687561764, -0.3897393239438202, 0.20499445497989655, 0.20592187539580556, 0.045177425968745),
        ('fa_tile75', 1.0660386726808349, -0.17725771780674554, 0.2510221004486084, 0.2491321812058849, 0.06118594969170661),
        ('fa_hf', 0.3652380094937006, 0.14733548194858762, 2.0922521684894257, 2.2253838477500008, 1.0545589613845199),
        ('fa_ob', 0.39665592448977494, -0.2872524809685314, 1.69504976272583, 1.813690769105783, 0.8373884501177136),
        ('lum_r2post', 0.9265127693786939, 0.2651157922382377, -0.8510692675692889, -0.9284089460733004, 0.3781465807650056),
        ('lum_z2_log10', -0.012536495966185212, 0.35510841560904527, 2.0645990105168837, 1.851971962934325, 0.793926028322701),
    ),
)

# (feature, w, median, mu, sd) of the JPEG-only fallback J5
J5 = dict(
    bias=0.643026195648224,
    terms=(
        ('fa_p', 0.3595960505435223, 0.6306270168165563, 0.5555126971126488, 0.3387575018542601),
        ('es', -0.1310239203997837, 0.20499445497989655, 0.20592187539580556, 0.045177425968745),
        ('fa_tile75', 1.199052325312567, 0.2510221004486084, 0.2491321812058849, 0.06118594969170661),
        ('fa_hf', 0.2546826472743849, 2.0922521684894257, 2.2253838477500008, 1.0545589613845199),
        ('fa_ob', -0.06596275134309304, 1.69504976272583, 1.813690769105783, 0.8373884501177136),
    ),
)


def _num(v):
    """float of v, or None when missing / not finite"""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _z(v, med, mu, sd):
    x = _num(v)
    x = med if x is None else x
    return min(6.0, max(-6.0, (x - mu) / sd))


def which(features, iso):
    """'main' or 'J5': the model score() uses for these inputs"""
    iso = _num(iso)
    if iso is None or iso < ISO_MIN_RAW:
        return 'J5'
    if all(_num(features.get(k)) is None for k in RAW):
        return 'J5'
    return 'main'


def logit(features, iso):
    """decision value of score(); features: mapping with the JPEG and RAW feature names (missing = median)"""
    if which(features, iso) == 'J5':
        return J5['bias'] + sum(w * _z(features.get(k), med, mu, sd) for k, w, med, mu, sd in J5['terms'])
    L = math.log2(float(iso) / 1600.0)
    s = MAIN['bias'] + MAIN['w_log2iso'] * L
    for k, w, wl, med, mu, sd in MAIN['terms']:
        z = _z(features.get(k), med, mu, sd)
        s += (w + wl * L) * z
    return s


def score(features, iso):
    """P(sharp) in [0, 1] of a frame: features = dict of fa_p, es, fa_tile75, fa_hf, fa_ob (the frame row) and
    lum_r2post, lum_z2_log10 (field/rawfeat.py); iso = the frame's ISO speed"""
    s = logit(features, iso)
    return 1.0 / (1.0 + math.exp(-s)) if s > -700 else 0.0


def explain(features, iso):
    """score() with its terms, for a display: dict(model ('main' or 'J5'), p, logit, bias (the intercept, with
    the ISO term of the main model), terms [dict(name, value (None: missing, the median used), term)])"""
    m = which(features, iso)
    if m == 'J5':
        bias, terms = J5['bias'], J5['terms']
    else:
        L = math.log2(float(iso) / 1600.0)
        bias = MAIN['bias'] + MAIN['w_log2iso'] * L
        terms = [(k, w + wl * L, med, mu, sd) for k, w, wl, med, mu, sd in MAIN['terms']]
    out = [dict(name=k, value=_num(features.get(k)), term=w * _z(features.get(k), med, mu, sd))
           for k, w, med, mu, sd in terms]
    s = bias + sum(t['term'] for t in out)
    return dict(model=m, p=1.0 / (1.0 + math.exp(-s)) if s > -700 else 0.0, logit=s, bias=bias, terms=out)


def band(p):
    """band of a merged p (BANDS); nodata when p is missing"""
    p = _num(p)
    if p is None:
        return 'nodata'
    return 'sharp' if p >= BANDS[0] else 'likely' if p >= BANDS[1] else 'unsure' if p >= BANDS[2] else 'soft'


def why_j5(iso, rawf, why_raw=None):
    """why a frame is scored with J5: the ISO, the gate or the missing RAW features (why_raw), or a box too
    small for the RAW features (rawf given, features missing)"""
    iso = _num(iso)
    if iso is None:
        return 'the ISO is unknown'
    if iso < ISO_MIN_RAW:
        return f'ISO {iso:.0f} is below {ISO_MIN_RAW}, where the labelled set holds no soft frames'
    if not rawf:
        return why_raw or 'no RAW features'
    return 'the AF box is too small for the RAW features'
