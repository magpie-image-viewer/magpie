# SPDX-License-Identifier: GPL-3.0-or-later
"""Merged sharpness model (Fusion Score): P(sharp) of a frame from the RAW alone (box tiles of the RAW, RAW Detail, RAW Edge
Width, with the RAW noise). Since merged10 no JPEG pixel enters the score.

merged10 (2026-10-11, user decision: "Scoring: let's go for the RAW ... Let's go with RAW only ... okay with the JPEGs being
used in required places"). The two box inputs fa_p and fa_tile75 are the C++ library's box features of a RAW-derived grey
image of the AF window (field/rawgate.py box_features: crxfast pruned decode, full-resolution demosaic, camera-matrix luma,
the Scoring Tone of field/rawcrop.py tone_m; row columns rb_*), not of the embedded JPEG. The noise input is the library's
noise sigma of that same grey image (rb_sn; 8-bit units of the Scoring Tone, median 2.7 on the labelled shoot against 3.3 for
the JPEG's), with s0, lo and hi refitted. The model is refitted on the 835 usable rows of the 854 human-graded set
(analysis-scripts/rawnoise/rawscore/p1_fit.py; the form, lambda 5 and the ISO >= 1600 fit rows are merged9's). Leave-one-burst-out
AUC 0.914 [0.884, 0.938] against 0.908 [0.875, 0.937] for merged9n as shipped (J5 below JPEG noise 2.3, the main model above),
paired +0.006 [-0.013, +0.023]; JPEG-noise tertile 3 0.877 against 0.858; ISO >= 6400 0.915 against 0.884. Every CR3 frame
gets the main model: the Noise Gate (Noise Anchor) is retired. J5 (the JPEG-only model, JPEG inputs fa_p and fa_tile75 of the
embedded image) scores only a frame without a RAW reading: not a CR3, a decode failure or a box under 32 px; the score says
why. The levels LEVELS are refitted in merged10b (see Levels). The Diffraction Correction applies to the RAW box widths
as it did to the JPEG's (scaling it by 0, 0.5 or 1 moves the AUC by under 0.001, so it is kept at 1). The user fusion weights
stay, reworked for the RAW-only model: one Edges / Detail balance per RAW-noise band (see User overlay).

Model. A logistic regression on five features of the measured region (the AF box, or another box the caller
measured):

  box (J5)   fa_p, fa_tile75   the C++ library's box p and its steepness of the sharpest tiles, of the RAW box
                               (merged10; of the embedded JPEG before, and in J5). Until merged4 three more inputs entered
                               (es, fa_hf, fa_ob); the 854 graded frames showed no loss without them
                               (notes/2026-10-06-rawnoise-v3.md, step 3)
  RAW  (N2)  lum_r2post, lum_z2_log10            noise-free fine-detail features of the Bayer mosaic
                                                 (field/rawfeat.py)
  RAW edge   x_E                                 RAW Edge Width: minus the shrunk log2 of the edge blur
                                                 in sensor px, read between the two green planes (field/rawedge.py);
                                                 a frame without a reading (state none or lowsnr, no RAW) gets the
                                                 median

with a measured-noise interaction:

  logit = w0 + sum_i w_i z_i + sum_i w'_i z_i Ln + w_N Ln,   Ln = clip(log2(rb_sn / s0), lo, hi)
  z_i = clip((x_i - mu_i) / sd_i, -6, 6), a missing x_i (None / NaN) replaced by median_i first
  P(sharp) = 1 / (1 + exp(-logit))

rb_sn is the library's noise sigma of the RAW grey image of the same region (8-bit units; the row's rb_noise_sigma for the AF box), so the
weights follow the noise the JPEG features have to read through and not the ISO setting: a noisier body at the
same ISO, or a stronger in-camera noise reduction, moves the model as the noise does. Until merged2 the term was
L = log2(ISO / 1600). s0 is the median noise sigma of the labelled ISO 1600 frames; lo and hi (p2 and p98 of Ln on the
fitted frames) keep a frame noisier or cleaner than any labelled frame at the noise of the
edge of the labelled set instead of extrapolating the line.

User overlay. score, logit and explain take an optional uw, the user's four Edges / Detail balances b in [-1, +1], one
per band of Ln (N_BANDS bands of equal width over [lo, hi] of the RAW noise, balance_at interpolates b linearly in Ln
between the band centres). The effective weight w_i + w'_i Ln of an Edges input (GROUP: fa_p, fa_tile75 of the RAW box and
the RAW Edge Width x_E) is multiplied by 2^-b and of a Detail input (RAW Detail lum_r2post, lum_z2_log10) by 2^+b
(user_factor); the intercept and the noise term are unchanged and J5 ignores uw. uw is a runtime preference
(field/fusion_user.py), not a fit, so MODEL_V does not change; uw=None is the shipped model bit for bit.
A WSet (a tuple of the four balances that also carries optional hand-tuned extras, the Model Weights page) adds to the main
model: w, a log2 multiplier per input on its effective weight, c, a shift of the intercept in logit units, n, a log2
multiplier of the noise weight, and cuts, the two p level cuts the AF-box levels use instead of LEVELS. With every extra
at its default a WSet scores as the plain balances do.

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
missing (since merged10: it is not a CR3, the RAW decode failed, the box is under 32 px, or no noise slope is known for it).
There is no ISO floor: the ISO does not enter the model.

Gate. There is none since merged10: field/rawgate.py reads the RAW of every CR3 single-box frame (GATE_V g8). The Noise Anchor
calibration that decided it per camera setting is retired.

Levels. LEVELS are the merged p's level thresholds (sharp >= 0.82, likely >= 0.45, else unsure since merged11t; the former soft level below 0.10 is dropped,
the shot is unusable either way). The levels follow the user's grades: sharp = sharp, likely = slight, unsure = soft or very soft. The cuts are
the ones that maximise the balanced accuracy over the four grades, fitted leave one burst out on the user's grades
by analysis-scripts/rawnoise/levels/ (notes/2026-10-07-level-cuts.md: 0.778 / 0.310 / 0.142 on the fresh ratings
copy, 0.792 / 0.323 / 0.151 on the 854-table grades). Against the former 0.90 / 0.70 / 0.40 (835 graded frames, leave
one burst out): balanced accuracy 0.405 -> 0.540 (paired +0.136 [+0.080, +0.197]); the sharp level's purity (share of
its frames graded sharp) 0.97 -> 0.91 and its reach (share of graded-sharp frames in it) 0.36 -> 0.67. The ranking is
unchanged: the score is the same p. The former cuts kept the library levels' sharp share per level and left few
frames in the middle levels (docs/viewer/FOCUS-MODEL.md, "Merged model: levels").
merged10b: the same procedure refitted on the merged10 p (835 graded frames, human grades, cuts rounded from 0.673 / 0.344 / 0.099).
On the merged10 out-of-fold p, against the cuts 0.78 / 0.31 / 0.14: balanced accuracy 0.550 -> 0.570 (+0.020 [-0.011, +0.045], not
significant), exact level 0.576 -> 0.662 (+0.086 [+0.053, +0.114]), three-class agreement 0.684 -> 0.763; the sharp reach 0.68 -> 0.85,
its purity 0.926 -> 0.904. The cuts are fitted on the same rows they are scored on (a leave-one-burst-out refit gives balanced
accuracy 0.542); the ranking is unchanged.
merged11s (2026-10-14, user decision): the cuts become 0.82 / 0.45 / 0.10 (were 0.67 / 0.34 / 0.10); the weights stay merged11, so the p
and the ranking are unchanged. On the 347 frames of the Pair Rating picks (notes/2026-10-14-r1-weights-final.md, section 3) the sharp
level's purity (share of its frames with D < 3.0 px) rises 0.874 -> 0.902 [0.801, 0.959] and its reach falls 0.838 -> 0.654 [0.547, 0.758];
the likely cut 0.45 sits at the user's 3 px sharp / slight line (median D 3.06 px). Median D at the cuts: 2.37 px at 0.82, 3.06 px at 0.45,
4.12 px at 0.10. The 0.67 / 0.34 / 0.10 set stays on the Model Weights page as the Previous preset.
merged11 (2026-10-12, user decision: ship the RAW Box shrink with a refit): the RAW Box grey is the shrink of the finest wavelet
level (field/rawcrop.py BOX_SHRINK 1, crxfast_shrink_hf) in place of the pruned decode, so every rb_* value moves (rb_sn median
2.69 against 2.21). The weights, s0, lo and hi are refitted by the same procedure on the RAW Box as rawgate.features computes it
(835 rows, human grades; notes/eagle/proto/2026-10-12-shrink-refit-fit.py, which reproduces the merged10 constants exactly from
the merged10 box rows); LEVELS and J5 are kept. Leave one burst out against the same refit on the pruned RAW Box: within-burst
binary pair accuracy 0.927 against 0.919 (+0.008 [-0.000, +0.016]), ordinal +0.007 [+0.001, +0.016], pooled AUC 0.919 against
0.914 (+0.004 [-0.005, +0.014]); ISO >= 6400 pooled -0.006 [-0.023, +0.005] (12 bursts). On the user's near-miss grades (13
bursts, 200 frames, not used in the fit): binary +0.031 [+0.013, +0.050], pooled AUC 0.857 against 0.844. The old constants
on the shrunk grey would lose (near-miss pooled AUC -0.052): the refit is required. On park1 and park30sep (8804 frames) 1064
frames (12 %) change level, 568 lower, 357 higher, 134 newly withheld (noedge / overnoise: the noisier grey leaves no edge tile
on some noisy boxes, 120 of them at ISO >= 5000; 73 of them were soft). notes/2026-10-12-raw-signal-for-algos.md, section 10.

Noise Ceiling (merged9n; on the RAW noise scale since merged10). noise_max() = s0 * 2^hi, about 8.9 (6.8 before merged11), is the p98 of the RAW noise sigma
of the fit rows (the largest the model was fitted on; the maximum row is 16.5 on the shrunk grey, 12.1 on the pruned one, a handful of frames: notes/2026-10-11-rawonly-high-noise.md). A frame above
it whose box has no measurable edge tile would get the noedge level, which says "no crisp edge" where the edge test may
simply have failed in the noise; it gets the overnoise level (no p) instead. A frame above it that does get a p keeps its
level; the viewer marks it "extrapolated".
"""

import math

MODEL_V = 'merged11z'  # merged11z: the Band Ladder term reads the Region-Balanced score (bandladder.BL_V rb1; bl_x has another scale, W_TERM and the clip unchanged); merged11y: a frame with a RAW Box noise but no RAW Detail reading is scored by the main model with the RAW Detail medians (which() no longer falls back to J5 for it; the user asked that JPEG fallbacks be only for a failed RAW decode or a non-CR3 file), and ResFiLM is off by default (MAGPIE_RESFILM=1; field/resfilm.py), the p of every other frame is unchanged; merged11x: a multi-point AF frame is scored on its Subject Fusion zone as the box (af_viewer.zone_rows), the p of a single-box frame is unchanged bit for bit; merged11v: merged11u plus the Band Ladder term above a noise gate (field/bandladder.py W_TERM, GATE_LN0, GATE_LNW: 0.0 below Ln 0.60, 5.27 from Ln 0.85, the logit it adds is W x bl_term beside Green Detail's), the p and mg_rank of every frame below the gate are the same bit for bit; merged11u: merged11t (three levels) plus the Registered Green Detail term: Burst Registration adds 2.19 x_rel to the logit of mg_p and mg_rank (field/regdetail.py), weights and cuts unchanged; merged11r (the term on the four-level merged11s) and merged11t both came from merged11s and were never shipped together; merged11t: three levels, sharp / likely / unsure (the soft level and its cut 0.10 are dropped, 2026-10-15: a frame that was soft reads unsure), the p and the other cuts unchanged; merged11s: LEVELS 0.82 / 0.45 / 0.10 (were 0.67 / 0.34 / 0.10), the p and the weights unchanged; merged11: the RAW Box grey is the RAW Box shrink (finest wavelet level shrunk by the noise model, not pruned): weights, s0 / lo / hi and the Noise Ceiling (8.94) refitted on it, LEVELS kept; merged10b: LEVELS refitted on the merged10 p (0.67 / 0.34 / 0.10, the p and the ranking unchanged); merged10: the RAW box features and the RAW noise sigma replace the JPEG's, no Noise Gate, weights, s0 / lo / hi and the Noise Ceiling refitted, the user fusion weights regrouped as Edges / Detail on the RAW noise bands; merged9n: the Noise Ceiling: a frame above the fitted noise range that would be noedge gets the overnoise level; merged9: RAW Edge Width x_E as the fifth input (Ln interaction), weights refitted, LEVELS and J5 unchanged; merged8: LEVELS refitted to the user's four grades (0.78 / 0.31 / 0.14), the p is unchanged; merged7: the RAW features use each frame's own noise slope (Frame Noise) in place of the R5 Mark II table, weights refitted; merged6: the inputs fa_p, fa_tile75 and lum_r2post carry the Diffraction Correction (field/diffraction.py), weights as merged5; merged5: two JPEG inputs fa_p and fa_tile75 (es, fa_hf, fa_ob dropped); merged4: no-edge frames get no p (No-Edge Rule); merged3: measured-noise term Ln in place of log2(ISO / 1600), no ISO floor; merged2: the noise gate and LEVELS
LEVELS = (0.82, 0.45)  # sharp, likely; below the likely cut is unsure (the soft level was dropped 2026-10-15)

JPEG = ('fa_p', 'fa_tile75')  # the box inputs (of the RAW box; of the JPEG in J5); the name is historic
RAW = ('lum_r2post', 'lum_z2_log10')
EDGE = (
    'x_E',
)  # RAW Edge Width (field/rawedge.py): the fifth input of the main model; missing = median, not a J5 trigger
NOISE = ('rb_sn',)  # the noise input of the main model: the noise sigma of the RAW grey image of the measured region

# (feature, w_main, w_x_noise, median, mu, sd) of the main model (merged11): the merged10 form and procedure
# (analysis-scripts/rawnoise/rawscore/p1_fit.py: lambda 5, ISO >= 1600 rows) refitted on the 835 usable frames of the 854 study
# table (785 fit rows) with the RAW Box of the RAW Box shrink (rawcrop.BOX_SHRINK 1: box inputs fa_p, fa_tile75 with the
# Diffraction Correction, and the noise sigma of the shrunk grey), as rawgate.features computes them, RAW Detail from each
# frame's own noise slope (Frame Noise) and x_E (empirical-Bayes prior of the 854 readings); s0 = median RAW noise sigma of the
# ISO 1600 fit rows, lo / hi = p2 / p98 of Ln (notes/eagle/proto/2026-10-12-shrink-refit-fit.py; the same script refits the
# merged10 constants exactly from the merged10 box rows)
MAIN = dict(
    bias=0.280361234435105,
    w_noise=0.4315447226984305,
    s0=2.10038161277771,
    lo=-0.21091073250140494,
    hi=2.0894913287535988,
    terms=(
        (
            'fa_p',
            0.4184687132827833,
            0.15739110735995954,
            0.26153600215911865,
            0.3264816293254336,
            0.2524057026376239,
        ),
        (
            'fa_tile75',
            1.3290674741742186,
            -0.6721761208710235,
            0.2067818591407675,
            0.20440839658844565,
            0.047903152468782566,
        ),
        (
            'lum_r2post',
            1.164174929364091,
            0.08361183704153898,
            -0.6454466891261804,
            -0.7494936282615469,
            0.39654984588990677,
        ),
        (
            'lum_z2_log10',
            0.13967527812236474,
            0.28191598104295695,
            2.208591603272738,
            2.0479700696703556,
            0.7762012702932456,
        ),
        (
            'x_E',
            0.06546330419216849,
            0.02723690270888739,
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


# the user's fusion weights (field/fusion_user.py), a runtime overlay on MAIN: one balance b in [-1, +1] per RAW-noise band,
# the band's Edges group scaled by 2^-b and its Detail group by 2^+b. The shipped model is not changed
GROUP = dict(fa_p='edges', fa_tile75='edges', x_E='edges', lum_r2post='detail', lum_z2_log10='detail')  # input -> group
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
    """the Edges / Detail balance b of the user weight set uw (N_BANDS values) at Ln: linear in Ln between the band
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
    """the factor of the user weight set uw on input `name` at Ln: 2^-b for an Edges input, 2^+b for a Detail one; 1 without a set"""
    if uw is None:
        return 1.0
    b = balance_at(uw, ln)
    return 2.0 ** (-b if GROUP[name] == 'edges' else b)


class WSet(tuple):
    """a user weight set: the four Edges / Detail balances b (the tuple itself, so balance_at and every caller that passes uw
    on keep working) plus the Model Weights page's extras as attributes: w {input: log2 multiplier of its effective weight},
    c (intercept shift, logit units), n (the noise prior: its weight is scaled by 1 + n, n in [-1, 0]), h (box weight at high noise: the
    noise slope w' of fa_tile75 is scaled by 1 + h, h in [-1, 0]), cuts (two p cuts, sharp > likely,
    or None for LEVELS; a third value given is ignored). The defaults change nothing"""

    w = {}
    c = 0.0
    n = 0.0
    h = 0.0
    cuts = None

    def __new__(cls, b, w=None, c=0.0, n=0.0, cuts=None, h=0.0):
        o = super().__new__(cls, tuple(float(v) for v in b))
        o.w, o.c, o.n, o.h = dict(w or {}), float(c or 0.0), float(n or 0.0), float(h or 0.0)
        o.cuts = tuple(float(v) for v in cuts)[:2] if cuts else None
        return o


W_MAX = 2.0  # the page's per-input weight range: |log2 multiplier| <= 2 is a factor of 4 either way
C_MAX = 2.0  # intercept shift range, logit units
N_MAX = 1.0  # noise prior range: the noise weight is scaled by 1 + n
H_MAX = 1.0  # box weight at high noise range: w' of fa_tile75 is scaled by 1 + h


def _extras(uw):
    """(w dict, c, n, h) of a user set; zeros for a plain balance tuple or None"""
    return (
        getattr(uw, 'w', None) or {},
        getattr(uw, 'c', 0.0) or 0.0,
        getattr(uw, 'n', 0.0) or 0.0,
        getattr(uw, 'h', 0.0) or 0.0,
    )


def cuts_of(uw=None):
    """the two p level cuts (sharp, likely) in force for a user set: its own, else LEVELS"""
    return getattr(uw, 'cuts', None) or LEVELS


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
    """the largest RAW noise sigma (rb_sn, 8-bit units of the Scoring Tone) the main model was fitted on: s0 * 2^hi, the sigma at which Ln
    reaches its upper clip (about 8.9 since merged11). A frame above it is scored at the edge of the fitted set (Ln clipped), which
    is an extrapolation: the 854 labelled frames have only a handful above it"""
    return MAIN['s0'] * 2.0 ** MAIN['hi']


def over_noise(features):
    """True when the measured rb_sn of these inputs is above noise_max() (the Noise Ceiling); False when it is
    missing or not above"""
    sn = _num(features.get('rb_sn'))
    return sn is not None and sn > noise_max()


def noedge_level(features):
    """the level of a frame that has no measurable edge: 'overnoise' above the Noise Ceiling (beyond the calibrated
    noise: the missing edge may be the noise's doing), else 'noedge'"""
    return 'overnoise' if over_noise(features) else 'noedge'


def noise_term(features):
    """Ln = clip(log2(rb_sn / s0), lo, hi) of the main model for these inputs; None when rb_sn is missing or not
    positive"""
    sn = _num(features.get('rb_sn'))
    if sn is None or sn <= 0:
        return None
    return min(MAIN['hi'], max(MAIN['lo'], math.log2(sn / MAIN['s0'])))


def which(features):
    """'main' or 'J5': the model score() uses for these inputs: J5 only when the RAW noise rb_sn is missing (no RAW Box:
    a failed RAW decode, a file that is not a CR3, a box under 32 px). A missing RAW Detail reading keeps the main model,
    with the RAW Detail medians (merged11y)"""
    if noise_term(features) is None:
        return 'J5'
    return 'main'


def logit(features, uw=None):
    """decision value of score(); features: mapping with the box and RAW feature names (missing = median) and
    rb_sn (the RAW box noise sigma); uw: the user's balance per noise band (N_BANDS values) or None for the shipped
    weights. J5 ignores uw"""
    if which(features) == 'J5':
        return J5['bias'] + sum(w * _z(features.get(k), med, mu, sd) for k, w, med, mu, sd in J5['terms'])
    L = noise_term(features)
    ew, ec, en, eh = _extras(uw)
    s = MAIN['bias'] + ec + MAIN['w_noise'] * (1.0 + en) * L
    for k, w, wl, med, mu, sd in MAIN['terms']:
        z = _z(features.get(k), med, mu, sd)
        s += (
            (w + wl * L * (1.0 + eh if eh and k == 'fa_tile75' else 1.0))
            * user_factor(uw, L, k)
            * (2.0 ** ew[k] if ew.get(k) else 1.0)
            * z
        )
    return s


def score(features, uw=None):
    """P(sharp) in [0, 1] of a frame: features = dict of fa_p, fa_tile75 (the frame row),
    lum_r2post, lum_z2_log10 (field/rawfeat.py), x_E (field/rawedge.py) and rb_sn (the RAW box noise sigma of the same region);
    uw: the user's balance per noise band, or None"""
    s = logit(features, uw)
    return 1.0 / (1.0 + math.exp(-s)) if s > -700 else 0.0


def explain(features, uw=None):
    """score() with its terms, for a display (uw as in logit): dict(model ('main' or 'J5'), p, logit, bias (the intercept, with
    the noise term of the main model), intercept (the intercept alone, with the user's shift), terms [dict(name, value (None:
    missing, the median used), missing, z (the clipped standardised value), clip (+-1 when z hit the +-6 clip, else 0), w (the
    effective weight with the user's factors), w0 (the shipped effective weight), mu, sd, median, term (w z, the logit
    contribution))], noise (main model: dict(value rb_sn, ln the clipped Ln, clipped None / 'low' / 'high', w the noise weight
    with the user's multiplier, w0 shipped, term its logit contribution); J5: None))"""
    m = which(features)
    noise = None
    if m == 'J5':
        intercept, bias = J5['bias'], J5['bias']
        terms = [(k, w, w, med, mu, sd) for k, w, med, mu, sd in J5['terms']]
    else:
        L = noise_term(features)
        ew, ec, en, eh = _extras(uw)
        raw = math.log2(float(features['rb_sn']) / MAIN['s0'])
        wn = MAIN['w_noise'] * (1.0 + en)
        noise = dict(
            value=_num(features.get('rb_sn')),
            ln=L,
            clipped='low' if raw < MAIN['lo'] else 'high' if raw > MAIN['hi'] else None,
            w=wn,
            w0=MAIN['w_noise'],
            term=wn * L,
        )
        intercept = MAIN['bias'] + ec
        bias = intercept + wn * L
        terms = [
            (
                k,
                (w + wl * L * (1.0 + eh if eh and k == 'fa_tile75' else 1.0))
                * user_factor(uw, L, k)
                * (2.0 ** ew[k] if ew.get(k) else 1.0),
                w + wl * L,
                med,
                mu,
                sd,
            )
            for k, w, wl, med, mu, sd in MAIN['terms']
        ]
    out = []
    for k, w, w0, med, mu, sd in terms:
        v = _num(features.get(k))
        z = _z(features.get(k), med, mu, sd)
        out.append(
            dict(
                name=k,
                value=v,
                missing=v is None,
                z=z,
                clip=1 if z >= 6.0 else -1 if z <= -6.0 else 0,
                w=w,
                w0=w0,
                mu=mu,
                sd=sd,
                median=med,
                term=w * z,
            )
        )
    s = bias + sum(t['term'] for t in out)
    return dict(
        model=m,
        p=1.0 / (1.0 + math.exp(-s)) if s > -700 else 0.0,
        logit=s,
        bias=bias,
        intercept=intercept,
        terms=out,
        noise=noise,
    )


def level(p, cuts=None):
    """level of a merged p (LEVELS, or the two cuts given): sharp, likely, else unsure; nodata when p is missing"""
    p = _num(p)
    if p is None:
        return 'nodata'
    c = cuts or LEVELS
    return 'sharp' if p >= c[0] else 'likely' if p >= c[1] else 'unsure'


def why_j5(features, rawf, why_raw=None):
    """why a frame is scored with J5: it has no RAW box reading (why_raw: not a CR3, the decode failed, the box is under 32 px,
    or the row predates the RAW step), or no RAW Detail, or the RAW noise is unknown"""
    if why_raw:
        return why_raw
    if noise_term(features) is None:
        return 'the RAW noise of the box is unknown'
    return 'no RAW Detail reading'
