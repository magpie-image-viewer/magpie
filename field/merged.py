# SPDX-License-Identifier: GPL-3.0-or-later
"""Merged sharpness model: P(sharp) of a frame from the embedded JPEG and the RAW (J5+N2 x JPEG noise).

Model. A logistic regression on seven features of the measured region (the AF box, or another box the caller
measured):

  JPEG (J5)  fa_p, es, fa_tile75, fa_hf, fa_ob   the C++ library's box features and the burst focus score, as
                                                 stored in the frame's row (field/cppmodel.py legacy_fa,
                                                 field/burst.py focus_scores)
  RAW  (N2)  lum_r2post, lum_z2_log10            noise-free fine-detail features of the Bayer mosaic
                                                 (field/rawfeat.py)

with a measured-noise interaction:

  logit = w0 + sum_i w_i z_i + sum_i w'_i z_i Ln + w_N Ln,   Ln = clip(log2(fa_sn / s0), lo, hi)
  z_i = clip((x_i - mu_i) / sd_i, -6, 6), a missing x_i (None / NaN) replaced by median_i first
  P(sharp) = 1 / (1 + exp(-logit))

fa_sn is the library's JPEG noise sigma of the same region (8-bit units; the row's fa_sn for the AF box), so the
weights follow the noise the JPEG features have to read through and not the ISO setting: a noisier body at the
same ISO, or a stronger in-camera noise reduction, moves the model as the noise does. Until merged2 the term was
L = log2(ISO / 1600). s0 is the median fa_sn of the labelled ISO 1600 frames; lo and hi (p2 and p98 of Ln on the
fitted frames, fa_sn 2.02 to 6.64) keep a frame noisier or cleaner than any labelled frame at the noise of the
edge of the labelled set instead of extrapolating the line.

Fit. L2 logistic (lambda 5 on the standardised weights, bias unpenalised) on the 804 human-labelled frames of the
study table that the main model scores (ISO >= 1600, both RAW features; 43 bursts; positive = graded sharp; frames
tagged no subject / wrong part dropped), fa_sn as the current runtime library measures it
(analysis-scripts/merged/fit_merged3.py, which prints MAIN). Leave-one-burst-out AUC 0.888 [0.855, 0.917]
against 0.901 [0.870, 0.928] for the same fit with the ISO term, paired difference -0.0125 [-0.0302, +0.0034]; in-sample
AUC 0.914. One body only: nothing here shows that the noise term carries over to another camera or JPEG engine
(docs/viewer/FOCUS-MODEL.md, "Merged model").

Fallback. The JPEG-only model J5 (the same five JPEG features, no noise term, refitted exactly as the study's
gating did: lambda 5, all 854 frames; its leave-one-burst-out AUC is 0.797) scores a frame when the RAW features are
missing (the Noise Gate is off for it, it is not a CR3, the decode failed or the box is too small) or fa_sn is
unknown. There is no ISO floor: the ISO does not enter the model or the gate.

Gate. Whether a frame gets RAW features at all is decided before the RAW decode by field/rawgate.py: the
library's noise sigma of the AF box in the JPEG (fa_sn) against a threshold calibrated per camera setting when
a folder is opened (Noise Anchor; 2.3 on the labelled R5 Mark II shoot). A frame gated off is scored with J5.

Levels. LEVELS are the merged p's level thresholds (sharp >= 0.90, likely >= 0.70, unsure >= 0.40, else soft). The
merged p is calibrated (out of fold, the share of sharp frames per p bin follows p), so the library's 0.8 / 0.5 /
0.2 would pass many more frames than today's levels. These thresholds keep the share of sharp frames per level
close to that of the library levels on the 854 labelled frames (out of fold: sharp 0.96 against 0.92, likely 0.83
against 0.87, unsure 0.58 against 0.62, soft 0.12 against 0.33) and the sharp share of the passing levels (sharp
+ likely) the same (0.898 against 0.892, difference +0.006 [-0.041, +0.051]), while they pass 0.77 of the sharp
frames instead of 0.41 (+0.35 [+0.19, +0.52]); docs/viewer/FOCUS-MODEL.md, "Merged model: levels".
"""

import math

MODEL_V = 'merged4'  # merged4: no-edge frames get no p (No-Edge Rule); merged3: measured-noise term Ln in place of log2(ISO / 1600), no ISO floor; merged2: the noise gate and LEVELS
LEVELS = (0.90, 0.70, 0.40)  # sharp, likely, unsure

JPEG = ('fa_p', 'es', 'fa_tile75', 'fa_hf', 'fa_ob')
RAW = ('lum_r2post', 'lum_z2_log10')
NOISE = ('fa_sn',)  # the noise input of the main model: the JPEG noise sigma of the measured region

# (feature, w_main, w_x_noise, median, mu, sd) of the main model J5+N2 x noise: fitted by
# analysis-scripts/merged/fit_merged3.py on the 804 main-model rows of the study table, fa_sn re-measured with the
# runtime library; s0 = median fa_sn of the 247 ISO 1600 rows, lo / hi = p2 / p98 of Ln on the 804 rows
MAIN = dict(
    bias=0.09169573127806255,
    w_noise=0.4917094909111494,
    s0=2.658925771713257,
    lo=-0.3949097835889463,
    hi=1.3192532084901671,
    terms=(
        ('fa_p', 0.063777258912489, -0.5262996430223275, 0.5842864033180718, 0.5296700959635384, 0.3327233809738296),
        ('es', 0.17190130444793106, -0.376750409708331, 0.20142201334238052, 0.1989219243642851, 0.034776798297192324),
        (
            'fa_tile75',
            1.028949403800868,
            -0.19408942162918,
            0.24530892074108124,
            0.24057907856240943,
            0.05142263766020782,
        ),
        ('fa_hf', 0.12041203506699966, -0.09127720907687445, 2.039458394050598, 2.14264608809214, 0.9722912231243388),
        ('fa_ob', 0.07520946361439418, 0.23909807773627315, 1.7294455170631409, 1.8792448391577607, 0.8148204874161072),
        (
            'lum_r2post',
            1.2290121900582451,
            0.5471431704608918,
            -0.8476530669836554,
            -0.9349386901241008,
            0.3855871339680222,
        ),
        (
            'lum_z2_log10',
            0.21452827165876048,
            0.7129631005844381,
            2.0527812325176775,
            1.834107220609002,
            0.8003998389501707,
        ),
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


NOEDGE_WHY = 'no measurable edge tile in the box'  # why a no-edge frame has no p


def no_edge(features):
    """True when the box has no measurable edge tile (No-Edge Rule): fa_tile75, the steepness of its sharpest
    tiles, is missing. The median that _z() would put in its place is the typical frame's, so such a frame scored
    near 0.45 and passed for unsure; it gets no p and the noedge level instead. Only this case: another missing
    feature (the RAW pair, fa_hf, fa_ob) keeps the median or the J5 fallback"""
    return _num(features.get('fa_tile75')) is None


def noise_term(features):
    """Ln = clip(log2(fa_sn / s0), lo, hi) of the main model for these inputs; None when fa_sn is missing or not
    positive"""
    sn = _num(features.get('fa_sn'))
    if sn is None or sn <= 0:
        return None
    return min(MAIN['hi'], max(MAIN['lo'], math.log2(sn / MAIN['s0'])))


def which(features):
    """'main' or 'J5': the model score() uses for these inputs"""
    if noise_term(features) is None:
        return 'J5'
    if all(_num(features.get(k)) is None for k in RAW):
        return 'J5'
    return 'main'


def logit(features):
    """decision value of score(); features: mapping with the JPEG and RAW feature names (missing = median) and
    fa_sn"""
    if which(features) == 'J5':
        return J5['bias'] + sum(w * _z(features.get(k), med, mu, sd) for k, w, med, mu, sd in J5['terms'])
    L = noise_term(features)
    s = MAIN['bias'] + MAIN['w_noise'] * L
    for k, w, wl, med, mu, sd in MAIN['terms']:
        z = _z(features.get(k), med, mu, sd)
        s += (w + wl * L) * z
    return s


def score(features):
    """P(sharp) in [0, 1] of a frame: features = dict of fa_p, es, fa_tile75, fa_hf, fa_ob (the frame row),
    lum_r2post, lum_z2_log10 (field/rawfeat.py) and fa_sn (the JPEG noise sigma of the same region)"""
    s = logit(features)
    return 1.0 / (1.0 + math.exp(-s)) if s > -700 else 0.0


def explain(features):
    """score() with its terms, for a display: dict(model ('main' or 'J5'), p, logit, bias (the intercept, with
    the noise term of the main model), terms [dict(name, value (None: missing, the median used), term)], noise
    (main model: dict(value fa_sn, ln the clipped Ln, clipped None / 'low' / 'high'); J5: None))"""
    m = which(features)
    noise = None
    if m == 'J5':
        bias, terms = J5['bias'], J5['terms']
    else:
        L = noise_term(features)
        raw = math.log2(float(features['fa_sn']) / MAIN['s0'])
        noise = dict(
            value=_num(features.get('fa_sn')),
            ln=L,
            clipped='low' if raw < MAIN['lo'] else 'high' if raw > MAIN['hi'] else None,
        )
        bias = MAIN['bias'] + MAIN['w_noise'] * L
        terms = [(k, w + wl * L, med, mu, sd) for k, w, wl, med, mu, sd in MAIN['terms']]
    out = [
        dict(name=k, value=_num(features.get(k)), term=w * _z(features.get(k), med, mu, sd))
        for k, w, med, mu, sd in terms
    ]
    s = bias + sum(t['term'] for t in out)
    return dict(model=m, p=1.0 / (1.0 + math.exp(-s)) if s > -700 else 0.0, logit=s, bias=bias, terms=out, noise=noise)


def level(p):
    """level of a merged p (LEVELS); nodata when p is missing"""
    p = _num(p)
    if p is None:
        return 'nodata'
    return 'sharp' if p >= LEVELS[0] else 'likely' if p >= LEVELS[1] else 'unsure' if p >= LEVELS[2] else 'soft'


def why_j5(features, rawf, why_raw=None):
    """why a frame is scored with J5: the JPEG noise is unknown, the gate or the missing RAW features (why_raw),
    or a box too small for the RAW features (rawf given, features missing)"""
    if noise_term(features) is None:
        return 'the JPEG noise of the box is unknown'
    if not rawf:
        return why_raw or 'no RAW features'
    return 'the AF box is too small for the RAW features'
