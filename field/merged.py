# SPDX-License-Identifier: GPL-3.0-or-later
"""Merged sharpness model: P(sharp) of a frame from the embedded JPEG and the RAW (J5+N2 x JPEG noise).

Model. A logistic regression on five features of the measured region (the AF box, or another box the caller
measured):

  JPEG (J5)  fa_p, fa_tile75   the C++ library's box p and its steepness of the sharpest tiles, as stored in the
                               frame's row (field/cppmodel.py legacy_fa). Until merged4 three more inputs entered
                               (es, fa_hf, fa_ob); the 854 graded frames showed no loss without them
                               (notes/2026-10-06-rawnoise-v3.md, step 3)
  RAW  (N2)  lum_r2post, lum_z2_log10            noise-free fine-detail features of the Bayer mosaic
                                                 (field/rawfeat.py)
  RAW edge   x_E                                 RAW Edge Width: minus the shrunk log2 of the edge blur
                                                 in sensor px, read between the two green planes (field/rawedge.py);
                                                 a frame without a reading (state none or lowsnr, no RAW) gets the
                                                 median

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

User overlay. score, logit and explain take an optional uw, the user's four JPEG / RAW balances b in [-1, +1], one
per band of Ln (N_BANDS bands of equal width over [lo, hi], balance_at interpolates b linearly in Ln between the band
centres). The effective weight w_i + w'_i Ln of a JPEG input (GROUP) is multiplied by 2^-b and of a RAW input by 2^+b
(user_factor); the intercept and the noise term are unchanged and J5 ignores uw. uw is a runtime preference
(field/fusion_user.py), not a fit, so MODEL_V does not change; uw=None is the shipped model bit for bit.

Fit. L2 logistic (lambda 5 on the standardised weights, bias unpenalised) on the 804 human-labelled frames of the
study table that the main model scores (ISO >= 1600, both RAW features; 43 bursts; positive = graded sharp; frames
tagged no subject / wrong part dropped), fa_sn as the current runtime library measures it
(analysis-scripts/jpegslim/refit_slim.py, which prints MAIN and J5; its --full run reproduces the merged4 five-input
fit exactly). merged3 form with five JPEG inputs: leave-one-burst-out AUC 0.888 [0.855, 0.917]
against 0.901 [0.870, 0.928] for the same fit with the ISO term, paired difference -0.0125 [-0.0302, +0.0034]; in-sample
AUC 0.914. merged5, two JPEG inputs: in-sample AUC 0.912; on the 854 graded frames (leave-one-burst-out, target
a) 0.909 against 0.903 for five inputs, paired +0.006 [0.001, 0.011], ISO >= 6400 +0.025 [0.003, 0.055]. One body only: nothing here shows that the noise term carries over to another camera or JPEG engine
(docs/viewer/FOCUS-MODEL.md, "Merged model").
merged7: the same form refitted with the RAW features computed from each frame's own noise slope (Frame Noise) in
place of the fixed table, which ran about 1.7 times higher than the slope measured on the frames
(analysis-scripts/rawnoise/noise/refit_fusion.py): leave-one-burst-out AUC 0.905 [0.874, 0.933] on 835 frames of the
854 set, 0.908 [0.878, 0.935] for the same refit on the table inputs, paired -0.003 [-0.007, +0.001]; ISO >= 6400
-0.016 [-0.028, -0.003].

merged9: x_E enters as a fifth input with its own Ln interaction, the weights refitted (same rows, form and lambda;
analysis-scripts/rawnoise/calib/c6_merged9_fit.py prints them). Of the 77 grass-over-sky tiles among the 296 round-2
tiles (sharp in the J-picked tile rank), 33 score sharp against 18 for merged8; on the 854 graded frames the leave-one-burst-out AUC
moves by +0.004 pooled (notes/2026-10-10-fusion-calibration-spike.md, notes/2026-10-10-raw-edge-width-spike.md). A frame
whose edge reading is missing keeps the fit's median x_E, so its p is the merged8 model's up to the refit shift.

Fallback. The JPEG-only model J5 (the same two JPEG features, no noise term, refitted as the study's gating
did: lambda 5, all 854 frames; its leave-one-burst-out AUC is 0.802, 0.797 with five inputs) scores a frame when the RAW features are
missing (the Noise Gate is off for it, it is not a CR3, the decode failed or the box is too small) or fa_sn is
unknown. There is no ISO floor: the ISO does not enter the model or the gate.

Gate. Whether a frame gets RAW features at all is decided before the RAW decode by field/rawgate.py: the
library's noise sigma of the AF box in the JPEG (fa_sn) against a threshold calibrated per camera setting when
a folder is opened (Noise Anchor; 2.3 on the labelled R5 Mark II shoot). A frame gated off is scored with J5.

Levels. LEVELS are the merged p's level thresholds (sharp >= 0.78, likely >= 0.31, unsure >= 0.14, else soft). The
levels follow the user's four grades: sharp = sharp, likely = slight, unsure = soft, soft = very soft. The cuts are
the ones that maximise the balanced accuracy over the four grades, fitted leave one burst out on the user's grades
by analysis-scripts/rawnoise/levels/ (notes/2026-10-07-level-cuts.md: 0.778 / 0.310 / 0.142 on the fresh ratings
copy, 0.792 / 0.323 / 0.151 on the 854-table grades). Against the former 0.90 / 0.70 / 0.40 (835 graded frames, leave
one burst out): balanced accuracy 0.405 -> 0.540 (paired +0.136 [+0.080, +0.197]); the sharp level's purity (share of
its frames graded sharp) 0.97 -> 0.91 and its reach (share of graded-sharp frames in it) 0.36 -> 0.67. The ranking is
unchanged: the score is the same p. The former cuts kept the library levels' sharp share per level and left few
frames in the middle levels (docs/viewer/FOCUS-MODEL.md, "Merged model: levels").

Noise Ceiling (merged9n). noise_max() = s0 * 2^hi, about 6.4, is the largest JPEG noise sigma the model was fitted on
(the 854 labelled frames have 20 rows at fa_sn >= 6 and 5 at >= 7: notes/2026-10-11-rawonly-high-noise.md). A frame above
it whose box has no measurable edge tile would get the noedge level, which says "no crisp edge" where the edge test may
simply have failed in the noise; it gets the overnoise level (no p) instead. A frame above it that does get a p keeps its
level; the viewer marks it "extrapolated".
"""

import math

MODEL_V = 'merged9n'  # merged9n: the Noise Ceiling: a frame above the fitted noise range that would be noedge gets the overnoise level; merged9: RAW Edge Width x_E as the fifth input (Ln interaction), weights refitted, LEVELS and J5 unchanged; merged8: LEVELS refitted to the user's four grades (0.78 / 0.31 / 0.14), the p is unchanged; merged7: the RAW features use each frame's own noise slope (Frame Noise) in place of the R5 Mark II table, weights refitted; merged6: the inputs fa_p, fa_tile75 and lum_r2post carry the Diffraction Correction (field/diffraction.py), weights as merged5; merged5: two JPEG inputs fa_p and fa_tile75 (es, fa_hf, fa_ob dropped); merged4: no-edge frames get no p (No-Edge Rule); merged3: measured-noise term Ln in place of log2(ISO / 1600), no ISO floor; merged2: the noise gate and LEVELS
LEVELS = (0.78, 0.31, 0.14)  # sharp, likely, unsure

JPEG = ('fa_p', 'fa_tile75')
RAW = ('lum_r2post', 'lum_z2_log10')
EDGE = (
    'x_E',
)  # RAW Edge Width (field/rawedge.py): the fifth input of the main model; missing = median, not a J5 trigger
NOISE = ('fa_sn',)  # the noise input of the main model: the JPEG noise sigma of the measured region

# (feature, w_main, w_x_noise, median, mu, sd) of the main model J5+N2 x noise: fitted by
# analysis-scripts/rawnoise/noise/refit_fusion.py (the merged5 form and procedure of
# analysis-scripts/jpegslim/refit_slim.py: lambda 5, ISO >= 1600 rows) on the 785 main-model rows of the 835 decoded
# frames of the 854 study table, with the RAW features computed from each frame's own noise slope (Frame Noise,
# field/framenoise.py), the JPEG inputs as merged6 and x_E (empirical-Bayes prior of the 854 readings, field/rawedge.py); s0 = median fa_sn of the 247 ISO 1600 rows, lo / hi = p2 / p98 of
# Ln on the fitted rows
MAIN = dict(
    bias=0.24403160373971067,
    w_noise=0.19709352162532673,
    s0=2.658925771713257,
    lo=-0.4918292775118539,
    hi=1.2739763395193764,
    terms=(
        (
            'fa_p',
            0.11872407173307187,
            -0.8277789758651357,
            0.6396093809834688,
            0.5630682459604671,
            0.34068159525695246,
        ),
        (
            'fa_tile75',
            1.1060343299384798,
            -0.3794921662229532,
            0.25353841684312395,
            0.2509965627536718,
            0.05782712601086771,
        ),
        (
            'lum_r2post',
            1.1177367105467362,
            0.5766435443751856,
            -0.6454466891261804,
            -0.7494936282615469,
            0.39654984588990677,
        ),
        (
            'lum_z2_log10',
            0.24073898844274128,
            0.5190287484156518,
            2.208591603272738,
            2.0479700696703556,
            0.7762012702932456,
        ),
        (
            'x_E',
            0.37638444230855517,
            0.11681580680458321,
            -0.39304790446015525,
            -0.3620851469786237,
            0.5552438301734667,
        ),
    ),
)

# (feature, w, median, mu, sd) of the JPEG-only fallback J5
J5 = dict(
    bias=0.6373714004698584,
    terms=(
        ('fa_p', 0.500094056499563, 0.6306270168165563, 0.555512697112649, 0.33875750185425996),
        ('fa_tile75', 1.122098881064105, 0.2510221004486084, 0.2491321812058849, 0.06118594969170665),
    ),
)


# the user's fusion weights (field/fusion_user.py), a runtime overlay on MAIN: one balance b in [-1, +1] per noise band,
# the band's JPEG group scaled by 2^-b and its RAW group by 2^+b. The shipped model is not changed
GROUP = dict(fa_p='jpeg', fa_tile75='jpeg', lum_r2post='raw', lum_z2_log10='raw', x_E='raw')  # input -> group
N_BANDS = 4  # noise bands of the fusion weights: equal widths in Ln over [lo, hi]
B_MAX = 1.0  # the balance range: |b| <= 1 is a factor of 2 either way


def band_edges():
    """the N_BANDS + 1 Ln edges of the fusion-weight noise bands: equal widths from MAIN lo to MAIN hi (a frame outside
    the range is clipped into the first or last band, as Ln is)"""
    return [MAIN['lo'] + (MAIN['hi'] - MAIN['lo']) * k / N_BANDS for k in range(N_BANDS + 1)]


def band_centres():
    """the Ln centre of each fusion-weight band"""
    e = band_edges()
    return [(e[k] + e[k + 1]) / 2 for k in range(N_BANDS)]


def band_of(ln):
    """index 0..N_BANDS-1 of the fusion-weight band of an Ln value"""
    e = band_edges()
    return min(N_BANDS - 1, max(0, sum(1 for x in e[1:-1] if ln >= x)))


def balance_at(uw, ln):
    """the JPEG / RAW balance b of the user weight set uw (N_BANDS values) at Ln: linear in Ln between the band
    centres, the end values held beyond the first and last centre"""
    c = band_centres()
    if ln <= c[0]:
        return float(uw[0])
    if ln >= c[-1]:
        return float(uw[-1])
    k = max(i for i in range(N_BANDS - 1) if c[i] <= ln)
    t = (ln - c[k]) / (c[k + 1] - c[k])
    return float(uw[k]) * (1 - t) + float(uw[k + 1]) * t


def user_factor(uw, ln, name):
    """the factor of the user weight set uw on input `name` at Ln: 2^-b for a JPEG input, 2^+b for a RAW one; 1 without a set"""
    if uw is None:
        return 1.0
    b = balance_at(uw, ln)
    return 2.0 ** (-b if GROUP[name] == 'jpeg' else b)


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
    feature (the RAW pair) keeps the median or the J5 fallback"""
    return _num(features.get('fa_tile75')) is None


OVERNOISE_WHY = 'the measured noise is above the range the Fusion Score was fitted on, and no edge tile is measurable'


def noise_max():
    """the largest JPEG noise sigma (fa_sn, 8-bit units) the main model was fitted on: s0 * 2^hi, the sigma at which Ln
    reaches its upper clip (about 6.4). A frame above it is scored at the edge of the fitted set (Ln clipped), which
    is an extrapolation: the 854 labelled frames have only a handful above it"""
    return MAIN['s0'] * 2.0 ** MAIN['hi']


def over_noise(features):
    """True when the measured fa_sn of these inputs is above noise_max() (the Noise Ceiling); False when it is
    missing or not above"""
    sn = _num(features.get('fa_sn'))
    return sn is not None and sn > noise_max()


def noedge_level(features):
    """the level of a frame that has no measurable edge: 'overnoise' above the Noise Ceiling (beyond the calibrated
    noise: the missing edge may be the noise's doing), else 'noedge'"""
    return 'overnoise' if over_noise(features) else 'noedge'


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


def logit(features, uw=None):
    """decision value of score(); features: mapping with the JPEG and RAW feature names (missing = median) and
    fa_sn; uw: the user's balance per noise band (N_BANDS values) or None for the shipped weights. J5 ignores uw"""
    if which(features) == 'J5':
        return J5['bias'] + sum(w * _z(features.get(k), med, mu, sd) for k, w, med, mu, sd in J5['terms'])
    L = noise_term(features)
    s = MAIN['bias'] + MAIN['w_noise'] * L
    for k, w, wl, med, mu, sd in MAIN['terms']:
        z = _z(features.get(k), med, mu, sd)
        s += (w + wl * L) * user_factor(uw, L, k) * z
    return s


def score(features, uw=None):
    """P(sharp) in [0, 1] of a frame: features = dict of fa_p, fa_tile75 (the frame row),
    lum_r2post, lum_z2_log10 (field/rawfeat.py), x_E (field/rawedge.py) and fa_sn (the JPEG noise sigma of the same region);
    uw: the user's balance per noise band, or None"""
    s = logit(features, uw)
    return 1.0 / (1.0 + math.exp(-s)) if s > -700 else 0.0


def explain(features, uw=None):
    """score() with its terms, for a display (uw as in logit): dict(model ('main' or 'J5'), p, logit, bias (the intercept, with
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
        terms = [(k, (w + wl * L) * user_factor(uw, L, k), med, mu, sd) for k, w, wl, med, mu, sd in MAIN['terms']]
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
