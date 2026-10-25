# SPDX-License-Identifier: GPL-3.0-or-later
"""Merged sharpness model (Fusion Score), merged14 (2026-10-19; merged12 owner decision: "New model replaces the old one"): the blur of
a frame in sensor px of its own camera, its P(sharp) and its focus level (sharp / likely / soft / very soft), from the RAW
alone. Source: notes/eagle/2026-10-19-merged14-design.md (merged14; the prototypes are notes/eagle/proto/2026-10-19-m14-*.py), notes/eagle/2026-10-18-merged12-spec.md (the model form).

Inputs of the measured region (the target the user gives: a box or a mask, else the camera's one AF box; every algorithm runs on that target and none picks another):
  z_fa_p, z_fa_tile75, z_x_E   the box p, the steepness of the sharpest tiles and the RAW Edge Width, standardised with the
                               MAIN constants (clip +-6, a missing value at its median); these three come from the one box
  Ln                           clip(log2(sn_ref / s0), lo, hi): the reference-exposure noise of the frame (Frame Noise at a fixed exposure)
  les                          ln(es_n50): the box's edge steepness at the median tile (rb_es_n50, else lib_es_n50; the JPEG box's lib_es_n50 when sn_ref < 1.70)
  tdf, tdm                     the Detail SNR: log10(max(z, 0.3)) of the detection SNR of the structure the two green planes share in the fine [0.08, 0.25]
                               and mid [0.03, 0.08) bands (field/emptytarget.py detail_snr, from the stored Empty Target reading raw_td and the noise line)
Green Detail (xrel = ln(max(gd_z, 0) + 0.1)) and the Burst Octaves (bl = bl_rel / 5) are burst advisories since merged14: measured and
shown (advisory()), no weight in the score. When the frame's sn_ref is below SN_JPEG_MAX (about ISO 1600 on the R5 Mark II) the box inputs fa_p, fa_tile75 and es_n50 are those of the embedded
JPEG box (box_src 'jpeg'; z against J5's own mean and sd), sn_ref, x_E and the Detail SNR stay RAW.
RAW Detail (lum_r2post, lum_z2_log10) has no weight in the Stage A or Stage B sums (2026-10-18 lum study: no variant earns a place), but
_box_z still reads lum_z2_log10 (the z_x_E fill of a frame with no edge reading) and raw_cut (the ramp), so every scoring path must carry them
(rawgate.parity_inputs).

Stage A, burst-centred term: C = sum_j w_j (phi_j(f) - median over the burst of phi_j) over the 12 terms PHI (the three z, the
three z x Ln, les, les x Ln, tdf, tdf x Ln, tdm, tdm x Ln). A missing les, tdf or tdm (no es, no Empty Target reading or noise line) gives that
term 0; the median is over the frames with a reading; a burst of one frame has C = 0. The Edges terms always give a C, so a
frame whose burst is not registered still has one: it is the Fusion Score's own burst-centred part.
Stage B, blur: u_hat = [1, Ln, C, med z_fa_p, med z_fa_tile75, med z_x_E, med les] . STAGE_B, log2 of the blur disc in sensor px,
one scale for every camera (the model reads the frame's own sensor px); the four absolute terms enter at their BURST MEDIAN
(v2, spec section 9; the weights of z_fa_p and les are 0 in the shipped fit), so inside a burst u_hat differs only through Ln and
C and the rank within a burst follows C and Ln (a frame's own z in u_hat, as in the first merged12 fit, scrambled the order: H 69.5
%, R 70.0 % pair agreement against 93.2 % and 74.1 % for C); k = pi / (sqrt 3 s) with the residual sd s of the fit;
logit = k (log2 3 - u_hat), p = P(D < 3 px) = 1 / (1 + exp(-logit)). The median is over the frames of the burst with a RAW
reading (the frames burst_explain scores with the main model); a frame alone or in an unregistered burst is its own median
(explain: C = 0, the frame's own z).

Score and levels (merged13, 2026-10-19; spec notes/eagle/2026-10-19-target-roi-score-spec.md section 3). The shown number is the
absolute score S, 0 to 100; 100 is the best this body and lens can do at the frame's aperture and noise.
  u_full    u_hat of burst_explain: the burst-centred estimate (an advisory since merged29: the ranking, logit and p_blur3 read the frame's own Stage-A sum with fixed pooled fills, levelv3.PHI_REF)
  u_abs     (merged27: the frame's OWN blur u_one: the edge reading, or on the fallback path its own u_hat; the lines below are the
            merged13 to merged26 form, kept for the ranking) u_one(b) + (u_hat - u_hat(b)): b is the burst's best frame, u_one(b) the u_hat of b ALONE
            (a burst of one: C = 0, its own z for the medians). Exactly invariant to the other frames of the burst;
            the spread below the best frame is the in-burst one. A burst of one frame: u_abs = u_hat
  limit     u_lim = log2 hypot(D_PIX, airy) + BETA Ln, airy = 0.958 um x N / pitch (EXIF f-number, focal-plane tags; 0 when unknown)
  e, S      e = u_abs - u_lim; S = 100 x 2^-max(0, e): 100 at or past the limit, 50 at twice the limit blur
  levels    fixed BANDS on S: sharp >= 74, likely >= 45, soft >= 28, else very soft (no relative rule, no caps); a frame with no
            measurable edge tile (fa_tile75 missing) or a noise above SN_MAX is ranked and its level is at most likely (it is no
            longer withheld; the Noise Ceiling marks it "extrapolated"); its S is not clipped
A frame with no RAW reading (not a CR3, a failed decode, a box under 32 px) is scored by the JPEG-only model J5 (p only, its level
from J5_CUTS: sharp, likely, else soft; merged26: J5 honours the caps of cap_why, a smeared, over-noise or no-edge frame is at most likely, p below the Sharp cut);
a frame with no score at all is unsure (errored), done by the callers.

User overlay. The user's Edges / Detail balance b (uw, field/fusion_user.py) multiplies the weight of every Edges input (fa_p,
fa_tile75, x_E, les) by 2^-b and of every Detail input (tdf, tdm) by 2^+b, on both the C terms and the absolute terms, at the
frame's own Ln (balance_at). A WSet also carries w (log2 multiplier per input), c (a shift of the logit), n (the Ln weight of
u_hat scaled by 1 + n), h (the Ln x z_fa_tile75 weight scaled by 1 + h) and cuts, which merged12 ignores (levels are not p cuts).
uw=None is the shipped model.

merged14 (2026-10-19, owner decision: Green Detail and Burst Octaves become burst advisories; design and held-out numbers in
notes/eagle/2026-10-19-merged14-design.md). Dropping them with no replacement failed the bar, so the Detail SNR (tdf, tdm) joins stage A;
stage A and stage B are refitted on the owner's pair picks (1 / sqrt(pairs per burst) row weights; stage B on the 285 R frames in 38
bursts: leave-one-burst-out sd 0.7191, K 2.522, Spearman 0.685, within-burst slope 0.932). Held out (leave-one-burst-out, scene-level
bootstrap 95 % CI, pair agreement against arm B, the eight-term model without GD and BO): +18.7 [+14.0, +23.5] on 2381 pairs in 112 bursts;
V +5.6 [-2.7, +13.9]; by ISO band below 1600 +6.9 [+2.1, +11.5], 1600 to 5000 +5.9 [+1.9, +10.8], 6400 and above +25.3 [+18.9, +31.2]
(sub-band 3201 to 6399 -0.9, a tie). Against merged13 it costs -6.0 [-7.9, -3.9] overall (H -10.5, C -2.2, P -2.1, R -2.1, ISO 6400 and
above -8.8): the price of making GD and BO advisories. Agreement with the owner's picks, held out: all 80.3 %, H 82.9, C 91.0, P 95.7,
R 72.4. Levels sharp / likely / soft / very soft 31.6 / 27.5 / 16.4 / 24.5 %. Below EXIF ISO 1600 (merged14n: below sn_ref 1.70) the JPEG box in place of the RAW Box
shrink: +2.3 [-0.8, +5.5] on 262 pairs (a point gain, the interval touches 0, kept for ISO below 1600 only; sweeps Spearman +0.007).
The score form, D_PIX, BETA, BANDS, SN_MAX, the caps and J5 are unchanged.

merged14n (2026-10-20, eagle's spec notes/eagle/2026-10-20-noise-switch.md, KNOWLEDGE 5ax): the JPEG box / RAW Box switch is keyed on the frame's
Reference-Exposure Noise, sn_ref < SN_JPEG_MAX 1.70 (about ISO 1600 on the R5 Mark II), instead of EXIF ISO < 1600; ISO stays the fallback when
sn_ref is missing. Decided per frame, not per burst. Of 12,012 local frames one differs (park30sep R52_1065, ISO 1000, sn_ref 1.748, now RAW).
Stage A, stage B and K_SLOPE are unchanged; no GATE_V or CACHE_V bump.

History. The text below is the merged11z documentation, kept as history: the five-input p model, its p cuts and the withheld levels
(noedge, overnoise, nodata) no longer exist. s0, lo, hi and the standardisation of fa_p, fa_tile75 and x_E are still those of merged11.

Merged sharpness model (Fusion Score): P(sharp) of a frame from the RAW alone (box tiles of the RAW, RAW Detail, RAW Edge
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

  logit = w0 + sum_i w_i z_i + sum_i w'_i z_i Ln + w_N Ln,   Ln = clip(log2(sn_ref / s0), lo, hi)  (rb_sn until merged12b)
  z_i = clip((x_i - mu_i) / sd_i, -6, 6), a missing x_i (None / NaN) replaced by median_i first
  P(sharp) = 1 / (1 + exp(-logit))

rb_sn (the noise input until merged12b) is the library's noise sigma of the RAW grey image of the same region (8-bit units; the row's rb_noise_sigma for the AF box), so the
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

Levels. Since merged12 LEVELS are four (sharp, likely, soft, verysoft); unsure is only an errored frame. Since merged13 they are cut from the
fixed BANDS of the absolute score S (see the module head) by level_index(); the relative rule (du over the burst's best frame) and the absolute
caps of merged12 are gone. The p of an explain dict is S / 100 (the shown score on a 0-1 scale; the name is kept because the viewer's rows,
overlays and API carry it as `p`); p_lvl is the chance of the Sharp level, p_level(): sigmoid(K_SLOPE x (log2(100 / BANDS[0]) - e)), above 0.5
exactly when the level is sharp, a diagnostic. The former p = P(D < 3 px) is kept as p_blur3 (the logit and the ranking stay on it), and
merged12p's p (a chance of the Sharp level from the relative rule and the caps) is gone. What follows is the history of the p cuts up to merged11z (sharp >= 0.82, likely >= 0.45,
else unsure; the user's grades: sharp = sharp, likely = slight, unsure = soft or very soft). The cuts were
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

Noise Ceiling (merged9n; on the RAW noise scale since merged10). noise_max() = SN_MAX is the largest noise input of the labelled frames (sn_ref 13.11 since merged12n, the maximum over the frames of the pair sets; rb_sn 23.2, the p98 of the fit rows, before it). A frame above
it whose box has no measurable edge tile would get the noedge level, which says "no crisp edge" where the edge test may
simply have failed in the noise; it gets the overnoise level (no p) instead. A frame above it that does get a p keeps its
level; the viewer marks it "extrapolated".

merged12n (2026-10-18, owner decision: build the reference-exposure noise input and merge after QA; notes/eagle/2026-10-18-rawnoise-blackstrip.md).
Ln takes sn_ref in place of rb_sn. rb_sn depends on the content of the region: the Scoring Tone puts the box median at 0.18, so
the same sensor state read a different noise as the AF box moved over brighter or darker detail (2 stops inside one burst,
R52_9494..9510). sn_ref is the frame's own Frame Noise line (a of framenoise.resolve, the Dark Strip G1 read variance b) evaluated at a
fixed exposure, m_ref = SN_REF_FRAC x (white - black), and put in rb_sn's 8-bit units by SN_REF_K (field/rawgate.py sn_ref_of): flat
inside a burst, monotone in ISO, no content in it. s0, lo and hi are kept (eagle's V4 refit: with the refitted stage B they score
within +-0.6 of merged12b on the owner's pairs, none of the sets or ISO bands with a CI wholly below 0, the re-derived s0 / lo / hi with the same stage A lose: Spearman 0.641 against 0.658).
Stage B is refitted on the 265 R frames with a pair-fit blur and a Frame Noise line (b_Ln 0.457 against 0.335; the other slots move
with it); stage A is unchanged; SN_MAX is the maximum of sn_ref over the frames of the pair sets. A frame with no Frame Noise line at all has no sn_ref and
gets J5. Pair agreement and level shares: docs/STATUS.md and docs/sharpness_algorithms/raw-noise-term.md.
"""

import logging
import math

import numpy as np

from field import levelv3

log = logging.getLogger(__name__)

MODEL_V = (
    'merged29' + levelv3.TAG
)  # the tag is empty unless MAGPIE_LEVEL=v3 (field/levelv3.py: the switch and its parts are in every cache key); merged29 (2026-10-26, owner: replace with m27-1): the burst order (rank logit, p_blur3, mg_rank) is the frame's own Stage-A sum with fixed pooled fills (levelv3.PHI_REF), no burst medians, with or without MAGPIE_LEVEL; S, level and bands are bit for bit merged27's (merged28 was retired by the owner and is not reused); merged27: one-shot fallback level (a frame without an in-focus edge reads its OWN u_hat: own z and les, no burst medians, no C; the rank logit / p_blur3 keep the burst u_hat) with feature parity (pair crops and zone rows carry the AF-box row's inputs, so they take the same path); merged26: J5 honours the caps (motion smear, over-noise, no edge): level at most likely, p below the Sharp cut; merged25: rule fixes: no graded smear penalty, no fabricated blur_px, no registration-gated Stage A (the 4*s edge experiment on sparrow-merged25 was not shipped) (2026-10-24)
LEVELS = (
    'sharp',
    'likely',
    'soft',
    'verysoft',
)  # the focus levels of a frame with a merged12 score, best first (unsure: errored, no score)
D_PIX = 0.9  # sensor px: pixel aperture + low-pass filter + lens at focus as an equal-disc diameter (median in-focus floor F of the owner's through-focus stacks, human-derived geometry fit; the limit is in the camera's own px, so no body table)
BETA = 0.12  # log2 px per Ln unit: the noise term of the system limit (slope of the best frame of 507 field bursts on Ln, no labels; bootstrap 95 % CI 0.04 to 0.21)
BANDS = (
    74,
    45,
    28,
)  # the fixed score cuts Sharp / Probably sharp / Soft (the owner's decision 2026-10-19, eagle's spec 3.4 set H); below the last is Very soft
AIRY_UM = 0.958  # equal-disc diameter of the diffraction blur in um per unit of f-number (2.18 px at f/10 on 4.39 um)
SN_MAX = 13.1123  # sn_ref above which no labelled frame exists (the maximum over the 1223 frames of the owner's pair sets H, C, P, R, V, ISO 51200 stacks included; p99.5 13.0871): a frame above it is capped at likely and marked extrapolated
P_PX = 3.0  # the owner's sharp / slight line in sensor px: p = P(D < P_PX)
J5_CUTS = (0.82, 0.45)  # level cuts of the JPEG-only fallback p: sharp, likely, else soft

SN_JPEG_MAX = 1.70  # Reference-Exposure Noise sn_ref in 8-bit rb_sn units; equals EXIF ISO < 1600 on the R5 Mark II (1 of 12,012 frames differ). A frame with sn_ref below this takes the JPEG box; decided per frame (merged14n)
JPEG_ISO_MAX = 1600  # fallback when sn_ref is missing: EXIF ISO below this: the box inputs fa_p and fa_tile75 are those of the embedded JPEG box (z of J5's own mu and sd), es_n50 its lib_es_n50; sn_ref, x_E and the Detail SNR stay RAW
JPEG = ('fa_p', 'fa_tile75')  # the box inputs (of the RAW box; of the JPEG in J5); the name is historic
RAW = ()  # RAW Detail readings have no weight in merged12; the stored readings stay
EDGE = ('x_E',)  # RAW Edge Width (field/rawedge.py): an input of the main model; missing = median, not a J5 trigger
NOISE = (
    'sn_ref',
)  # the noise input of the main model: the frame's Frame Noise at the reference exposure (field/rawgate.py sn_ref_of), 8-bit units of rb_sn

# Standardisation of the three box inputs and the noise range (merged11 constants, unchanged in merged12n)
MAIN = dict(
    s0=2.10038161277771,
    lo=-0.21091073250140494,
    hi=2.0894913287535988,
    # (feature, median, mu, sd)
    z=(
        ('fa_p', 0.26153600215911865, 0.3264816293254336, 0.2524057026376239),
        ('fa_tile75', 0.2067818591407675, 0.20440839658844565, 0.047903152468782566),
        ('x_E', -0.39304790446015525, -0.3620851469786237, 0.5552438301734667),
    ),
)

PHI = (
    'z_fa_p',
    'z_fa_tile75',
    'z_x_E',
    'Lx_z_fa_p',
    'Lx_z_fa_tile75',
    'Lx_z_x_E',
    'les',
    'Lx_les',
    'tdf',
    'Lx_tdf',
    'tdm',
    'Lx_tdm',
)  # the 12 stage-A terms in the fit's order ("Lx_" = times Ln); tdf and tdm: the Detail SNR of the fine and mid band (emptytarget.detail_snr)
STAGE_A = np.array(
    [
        0.118275163344096,
        0.599555,
        0.03514122913806095,
        -0.14583832690149462,
        -0.292327,
        -0.03615350234809596,
        3.343913080160574,
        -1.7336143849902974,
        2.425164,
        -0.755172,
        3.267474,
        -0.075129,
    ]
)  # stage-A single-frame weights, raw units (regularised pair fit; merged19 x_E rebalanced by +0.05)
STAGE_B = (
    1.4704298903366864,
    0.4354692920030345,
    -0.3684312233548974,
    0.0,
    -0.3478517617387973,
    -0.2628011677007488,
    0.0,
)  # u_hat = b0 + b_Ln Ln + b_C C + b_zp med z_fa_p + b_zt med z_fa_tile75 + b_zx med z_x_E + b_les med les (log2 sensor px; med = the burst median; merged14: refitted on the 285 R frames, z_fa_p and les stay 0)
K_SLOPE = 2.5222947846108834  # k = pi / (sqrt 3 s), s = 0.7191068130896661 the stage-B residual sd (leave one burst out): logit = K_SLOPE (log2 P_PX - u_hat)

# J5, the JPEG-only fallback (feature, w, median, mu, sd): p only
J5 = dict(
    bias=0.6373714004698584,
    terms=(
        ('fa_p', 0.500094056499563, 0.6306270168165563, 0.555512697112649, 0.33875750185425996),
        ('fa_tile75', 1.122098881064105, 0.2510221004486084, 0.2491321812058849, 0.06118594969170665),
    ),
)

# the user's fusion weights (field/fusion_user.py), a runtime overlay on the model: one balance b in [-1, +1] per RAW-noise band,
# the band's Edges group scaled by 2^-b and its Detail group by 2^+b. The shipped model is not changed
GROUP = dict(
    fa_p='edges', fa_tile75='edges', x_E='edges', les='edges', tdf='detail', tdm='detail'
)  # input -> group (Edges: the box steepness readings; Detail: the Detail SNR bands; Green Detail and Burst Octaves are advisories since merged14)
INPUT_OF = tuple(
    n[2:] if n.startswith('z_') else n for n in (m[3:] if m.startswith('Lx_') else m for m in PHI)
)  # the GROUP input of each stage-A term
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
    on keep working) plus the Model Weights page's extras as attributes: w {input: log2 multiplier of its weight} (inputs of
    GROUP), c (shift of the logit, logit units), n (the weight of Ln in u_hat is scaled by 1 + n, n in [-1, 0]), h (the weight of
    Ln x z_fa_tile75 in the burst-centred term is scaled by 1 + h, h in [-1, 0]) and cuts, kept for a stored set of the p model and
    ignored by merged12 (its levels are not p cuts). The defaults change nothing"""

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
C_MAX = 2.0  # logit shift range
N_MAX = 1.0  # noise prior range: the Ln weight of u_hat is scaled by 1 + n
H_MAX = 1.0  # box weight at high noise range: the Ln x z_fa_tile75 weight is scaled by 1 + h


def _extras(uw):
    """(w dict, c, n, h) of a user set; zeros for a plain balance tuple or None"""
    return (
        getattr(uw, 'w', None) or {},
        getattr(uw, 'c', 0.0) or 0.0,
        getattr(uw, 'n', 0.0) or 0.0,
        getattr(uw, 'h', 0.0) or 0.0,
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


NOEDGE_WHY = 'no measurable edge tile in the box: ranked, level at most likely'  # why a no-edge frame is capped
OVERNOISE_WHY = (
    'the measured noise is above the range the Fusion Score was fitted on: extrapolated, level at most likely'
)
_V3_WHY = {  # level v3: why a frame is unrated (no score; a not-measurable frame reads the level noedge and keeps its burst rank)
    'not-measurable': 'no edge: no fine-band detail, no edge width and no spectral cutoff in the target; no score, ranked by its own Stage-A sum',
    'noise-limited': 'not measurable at this noise: no fine-band detail in the target',
    'none': 'no Box Edges or Spectral Cutoff reading in the target',
}
MOTION_WHY = 'directional motion smear detected: level capped at most likely'
MB_MOTION_THRESH = 0.20  # directional edge steepness anisotropy threshold for motion smear


def motion_smear(features):
    """True when the frame exhibits confirmed directional motion smear:
    high directional edge anisotropy (box_mb >= MB_MOTION_THRESH) with collapsed sharpness in the smeared direction
    (min(box_es_dirs) < 0.135), or visible Blur Meter smear (blur_px >= 30 px)."""
    mb = _num(features.get('box_mb'))
    dirs_str = features.get('box_es_dirs')
    if mb is not None and mb >= MB_MOTION_THRESH and dirs_str:
        try:
            if isinstance(dirs_str, str):
                dirs = [float(x) for x in dirs_str.split() if x.strip()]
            elif isinstance(dirs_str, (list, tuple)):
                dirs = [float(x) for x in dirs_str]
            else:
                dirs = []
            if dirs and min(dirs) < 0.135:
                return True
        except (ValueError, TypeError):
            pass

    bp = _num(features.get('blur_px'))
    if bp is not None and bp >= 30.0:
        return True

    return False


def has_edge_reading(features):
    """True when either RAW Edge Width has a verified edge reading or the legacy fa_tile75 is present"""
    st = features.get('ew_state')
    if st in ('edge', 'texture'):
        s = _num(features.get('ew_s'))
        if s is not None and math.isfinite(s) and s > 0:
            return True
        xe = _num(features.get('x_E'))
        if xe is not None and math.isfinite(xe):
            return True
    return _num(features.get('fa_tile75')) is not None


def no_edge(features):
    """True when the box has no measurable edge tile or RAW edge reading. Since merged12
    such a frame is ranked (the median stands in for the tile) and its level is at most likely; before it was withheld"""
    return not has_edge_reading(features)


def noise_max():
    """the largest reference-exposure noise (sn_ref, 8-bit units of the Scoring Tone) the stage-B fit has frames at: SN_MAX. A frame above
    it is scored at the edge of the fitted noise range (Ln clipped), an extrapolation; its level is at most likely and the
    viewer marks it extrapolated"""
    return SN_MAX


def over_noise(features):
    """True when the sn_ref of these inputs is above noise_max() (the Noise Ceiling); False when it is missing or not above"""
    sn = _num(features.get('sn_ref'))
    return sn is not None and sn > SN_MAX


def cap_why(features):
    """why the level of a frame is capped at likely: the motion smear, over-noise, or no-edge reason (motion smear first),
    '' when it is not capped"""
    if motion_smear(features):
        return MOTION_WHY
    if over_noise(features):
        return OVERNOISE_WHY
    return NOEDGE_WHY if no_edge(features) else ''


def pitch_um(diag, w, h):
    """pixel pitch in um from the sensor diagonal (mm, the focal-plane resolution tags) over the image size; None when unknown"""
    diag, w, h = _num(diag), _num(w), _num(h)
    if diag is None or w is None or h is None or diag <= 0 or w <= 0 or h <= 0:
        return None
    return diag * 1000.0 / math.hypot(w, h)


def dla_fnum(diag, w, h):
    """diffraction-limited aperture (f-number) where Airy disc equals D_PIX in sensor px; None if unknown"""
    p = pitch_um(diag, w, h)
    return (D_PIX * p / AIRY_UM) if p else None


def airy_px(fnum, diag, w, h):
    """the diffraction blur disc of the frame's own aperture in sensor px: AIRY_UM x N / pitch; 0.0 when N or the pitch is unknown"""
    n, p = _num(fnum), pitch_um(diag, w, h)
    return AIRY_UM * n / p if n and n > 0 and p else 0.0


def noise_term(features):
    """Ln = clip(log2(sn_ref / s0), lo, hi) of the main model for these inputs; None when sn_ref is missing or not positive"""
    sn = _num(features.get('sn_ref'))
    if sn is None or sn <= 0:
        return None
    return min(MAIN['hi'], max(MAIN['lo'], math.log2(sn / MAIN['s0'])))


def which(features):
    """'main' or 'J5': the model these inputs get: J5 only when the reference-exposure noise sn_ref is missing (no RAW Box: a failed RAW
    decode, a file that is not a CR3, a box under 32 px)"""
    return 'J5' if noise_term(features) is None else 'main'


def _box_z(features):
    """the three standardised box inputs (z_fa_p, z_fa_tile75, z_x_E) of one frame. A frame with box_src 'jpeg' (the embedded JPEG
    box, sn_ref below SN_JPEG_MAX; rawgate.merged_inputs) has fa_p and fa_tile75 read against J5's own mean and sd,
    z = clip((x - mu_J5) / sd_J5, -6, 6), the same as moving x onto the RAW Box scale of MAIN; a missing reading stands at the MAIN
    median in both cases"""
    jp = features.get('box_src') == 'jpeg'
    j5 = {k: (mu, sd) for k, _w, _med, mu, sd in J5['terms']}
    xe = _num(features.get('x_E'))
    z2 = _num(features.get('lum_z2_log10'))
    fcut = _num(features.get('raw_cut'))
    sn = _num(features.get('sn_ref')) or _num(features.get('rb_sn'))
    clean_noise = sn is not None and sn <= 5.0
    ramp = min(1.0, max(0.0, (xe - 1.0) / 0.32)) if (xe is not None and xe >= 1.0 and clean_noise) else 0.0

    z = []
    for k, med, mu, sd in MAIN['z']:
        if jp and k in j5 and _num(features.get(k)) is not None:
            z.append(min(6.0, max(-6.0, (_num(features.get(k)) - j5[k][0]) / j5[k][1])))
        elif k == 'fa_tile75':
            zt = _z(features.get(k), med, mu, sd)
            if ramp > 0.0:
                zt *= 1.0 - 0.35 * ramp
            z.append(zt)
        elif k == 'x_E':
            if xe is None and z2 is not None:
                z.append(min(3.0, max(-2.0, (z2 - 0.80) / 0.46)))
            elif xe is not None:
                zx = _z(xe, med, mu, sd)
                if ramp > 0.0:
                    if z2 is not None:
                        z2_std = (z2 - 0.80) / 0.46
                        zx = min(6.0, max(-6.0, zx + 0.15 * ramp * z2_std))
                    elif fcut is not None and fcut > 0:
                        lcut = math.log2(fcut)
                        cut_std = (lcut - (-3.0)) / 0.5
                        zx = min(6.0, max(-6.0, zx + 0.15 * ramp * cut_std))
                z.append(zx)
            else:
                z.append(_z(features.get(k), med, mu, sd))
        else:
            z.append(_z(features.get(k), med, mu, sd))
    return z


def _inputs(features):
    """the model inputs of one main-model frame: (Ln, z (the three standardised box inputs), les, tdf, tdm); the last three are
    NaN where the frame has no reading. Green Detail and Burst Octaves are not inputs since merged14 (advisories, see advisory())"""
    z = _box_z(features)
    e, f, m = _num(features.get('es_n50')), _num(features.get('tdf')), _num(features.get('tdm'))
    les = math.nan if e is None or e <= 0 else math.log(e)
    return noise_term(features), z, les, math.nan if f is None else f, math.nan if m is None else m


def advisory(features):
    """the burst advisories of one frame: [dict(name, label, value (None: missing), z)] for Green Detail ('xrel': ln(gd_z + 0.1)) and
    Burst Octaves ('bl': bl_rel / 5), still measured and shown but with no weight in the score since merged14. z is the term value the
    merged12 / 13 fit used (None: missing)"""
    g, b = _num(features.get('gd_z')), _num(features.get('bl_rel'))
    return [
        dict(name='xrel', label='Green Detail', value=g, z=None if g is None else math.log(max(g, 0.0) + 0.1)),
        dict(name='bl', label='Burst Octaves', value=b, z=None if b is None else b / 5.0),
    ]


def phi_matrix(feats):
    """the (n, 12) stage-A term matrix PHI of the main-model frames (a list of feature dicts), NaN where a burst-relative reading
    (les, tdf, tdm) is missing, with Ln and the (n,) Ln and (n,) les-or-NaN arrays used by the stage B"""
    ins = [_inputs(f) for f in feats]
    L = np.array([i[0] for i in ins], float)
    Z = np.array([i[1] for i in ins], float).reshape(-1, 3)
    les, tf, tm = (np.array([i[k] for i in ins], float) for k in (2, 3, 4))
    P = np.column_stack(
        [Z[:, 0], Z[:, 1], Z[:, 2], L * Z[:, 0], L * Z[:, 1], L * Z[:, 2], les, L * les, tf, L * tf, tm, L * tm]
    )
    return P, L, Z, les


def centre(P):
    """the burst-centred differences of the term matrix P (n, 12): P minus the median of each column over the frames with a
    reading, 0 where the reading is missing (and for a column with no reading at all)"""
    ok = np.isfinite(P)
    med = np.zeros(P.shape[1])
    for j in range(P.shape[1]):
        if ok[:, j].any():
            med[j] = np.median(P[ok[:, j], j])
    return np.where(ok, P - med, 0.0), med


def u_limit(airy, ln, l_lens=0.0):
    """log2 of the system limit of a frame, the sharpest blur this body and lens can show at the frame's aperture and noise.
    Separates optical sensor floor (D_PIX), dynamic DLA (airy > D_PIX), lens quality offset (l_lens), and sensor noise (BETA * Ln).
    Diffraction limit expands only when aperture exceeds DLA (airy > D_PIX); below DLA, optical limit is strictly D_PIX."""
    airy_arr = np.asarray(airy, float)
    opt_disc = np.maximum(D_PIX, airy_arr)
    return np.log2(opt_disc) + float(l_lens) + BETA * np.asarray(ln, float)


def score_of(e):
    """the absolute score S = 100 x 2^-max(0, e) of the blur e (log2 of the estimated blur over the system limit): 100 at or past the
    limit, 50 at twice the limit blur, 25 at four times. e: float or array"""
    return 100.0 * 2.0 ** -np.maximum(0.0, np.asarray(e, float))


def level_index(score, capped, bands=None):
    """the level index 0..3 (sharp .. very soft) of each frame from its score S against the fixed BANDS (S >= 74 sharp, >= 45 likely,
    >= 28 soft, else very soft); a capped frame (no edge tile, noise above SN_MAX) is at least 1 (likely). score: (n,) array; capped: (n,) bool"""
    bands = BANDS if bands is None else bands
    lv = sum((np.asarray(score, float) < c).astype(int) for c in bands)
    return np.where(np.asarray(capped, bool), np.maximum(lv, 1), lv)


def p_level(e, capped):
    """the chance that each frame is at the Sharp level, a diagnostic since merged13: sigmoid(K_SLOPE x (log2(100 / BANDS[0]) - e)),
    above 0.5 exactly when S >= BANDS[0]; a capped frame stays under 0.5 (the largest float below it). e: (n,) array of u_abs minus
    the limit; capped: (n,) bool. Returns an (n,) array in [0, 1]"""
    room = math.log2(100.0 / BANDS[0]) - np.asarray(e, float)
    p = 1.0 / (1.0 + np.exp(-np.clip(K_SLOPE * room, -700, 700)))
    return np.where(np.asarray(capped, bool), np.minimum(p, np.nextafter(0.5, 0.0)), p)


def weight_at(name, ln):
    """the shipped total linear weight of the input `name` (a GROUP key: fa_p, fa_tile75, x_E, les, tdf, tdm) at noise level ln, in
    logit units per unit of its standardised value: its own absolute stage-B weight plus its share of the burst-centred term (the
    terms times Ln weigh Ln of their input). It is what a frame's explain term w0 reports; the Model Weights card shows it per band"""
    cols = [j for j, m in enumerate(INPUT_OF) if m == name]
    d = {'fa_p': STAGE_B[3], 'fa_tile75': STAGE_B[4], 'x_E': STAGE_B[5], 'les': STAGE_B[6]}.get(name, 0.0)
    c = sum(STAGE_A[j] * (ln if PHI[j].startswith('Lx_') else 1.0) for j in cols)
    return -K_SLOPE * (d + STAGE_B[2] * c)


def _factors(uw, L):
    """the per-frame multipliers of the user set on each GROUP input -> {input: (n,) array}; None for no set (the shipped model)"""
    if uw is None:
        return None
    ew, _c, _n, _h = _extras(uw)
    fac = {}
    for k, g in GROUP.items():
        s = np.array([2.0 ** ((-1.0 if g == 'edges' else 1.0) * balance_at(uw, float(x))) for x in L])
        fac[k] = s * (2.0 ** ew[k] if ew.get(k) else 1.0)
    return fac


def _stage_b(mf, uw):
    """the Stage-B estimate of the frames mf (the frames of one burst: burst-median z and les, burst-centred C) and every intermediate
    burst_explain shows. Returns (P, L, Z, med, ec, wA, wz, wles, bN, contrib, C, names, zf, lf, Zb, les0, uhat, logit);
    uhat is the blur u_hat in log2 sensor px and logit the logit of p_blur3. Called with ONE frame it gives that frame's own u_hat (C = 0,
    its own values as the burst median): the one-shot blur burst_explain uses for a frame without an in-focus edge (merged27)"""
    P, L, Z, les = phi_matrix(mf)
    D, med = centre(P)
    fac = _factors(uw, L)
    ew, ec, en, eh = _extras(uw)
    wA = np.tile(STAGE_A, (len(mf), 1))
    wz, wles = np.array(STAGE_B[3:6]), STAGE_B[6]
    bN = STAGE_B[1] * (1.0 + en)
    if fac is not None:
        if eh:
            wA[:, PHI.index('Lx_z_fa_tile75')] *= 1.0 + eh
        wA = wA * np.column_stack([fac[k] for k in INPUT_OF])
    contrib = D * wA  # (n, 12): the frame's share of C per term
    C = contrib.sum(axis=1) if fac is not None else D @ STAGE_A
    names = ('fa_p', 'fa_tile75', 'x_E')
    zf = np.column_stack([fac[k] for k in names]) if fac is not None else np.ones((len(mf), 3))
    lf = fac['les'] if fac is not None else np.ones(len(mf))
    Zb = np.tile(med[:3], (len(mf), 1))  # the burst median of each z (the MAIN fill makes every frame's z finite)
    les0 = np.full(len(mf), med[PHI.index('les')])  # the burst median of les (0 when no frame has an es reading)
    uhat = STAGE_B[0] + bN * L + STAGE_B[2] * C + (Zb * zf) @ wz + wles * lf * les0
    logit = K_SLOPE * (math.log2(P_PX) - uhat) + ec
    return P, L, Z, med, ec, wA, wz, wles, bN, contrib, C, names, zf, lf, Zb, les0, uhat, logit


def own_uhat(f, uw=None):
    """the blur u_hat (log2 sensor px) of ONE frame read alone: its own z and les, C = 0 (the u_hat of explain(f)); the one-shot blur a
    frame without an in-focus edge takes in burst_explain (merged27)"""
    return float(_stage_b([f], uw)[16][0])


def burst_explain(feats, uw=None):
    """the Fusion Score of every frame of ONE burst, one dict per feature dict of feats (the frames of the burst that have a measured
    region), in order. feats: dicts with fa_p, fa_tile75, x_E, sn_ref (the reference-exposure noise), es_n50 (the edge steepness), tdf and tdm
    (the Detail SNR, log10 units), box_src ('jpeg' for the embedded JPEG box inputs, else the RAW Box), airy (the diffraction disc in
    sensor px, 0 or absent when unknown) and, for display only, gd_z (Green Detail) and bl_rel (Burst Octaves; advisories, no weight); a
    missing reading is None or NaN. uw: the user's balances (or a WSet), or None. Each result: model ('main' or 'J5'), p (the shown absolute score S / 100; for J5 its own p, a probability),
    score (S, 0 to 100, None for J5), p_lvl (the chance of the Sharp level, above 0.5 exactly when the level is sharp), u_abs, u_lim, e (log2
    px: the burst-anchored estimate, the system limit, their difference; None for J5), p_blur3 (P(D < 3 px), sigmoid of logit, the burst ranking's input; equals p for J5), logit (of p_blur3), bias (the logit without the
    box terms), intercept, terms [dict(name, value (None: missing), missing, z (the standardised box input, or the term value of
    les / tdf / tdm), clip, w (the input's total linear weight at the frame's Ln, logit units per unit of z: its own absolute term plus its share of the burst-centred term, the user's factors in), w0 (the same without the user's set), mu, sd, median, term (its
    logit contribution, its burst-centred part included), centre (the burst median of its main term))], noise (dict(value, ln,
    clipped, w, w0, term) or None), uhat (log2 sensor px, None for J5), px (2^uhat), c (the burst-centred term C), du (u_hat over
    the burst's best), level ('sharp'..'verysoft', from the fixed bands of S), capped (the cap reason or ''), airy, advisory (Green Detail and Burst Octaves: name, label, value, z; not in the score). u_abs is the frame's own blur (merged27: an in-focus edge reading, else its own u_hat computed alone, so the level never reads other frames; uhat, c, du, p_blur3 and logit stay burst values and rank only, never enter S or the level). Frames of J5 take no part in the burst. A burst of one frame has C = 0 and its own values as the burst median. The direct terms
    (fa_p, fa_tile75, x_E, les) enter through the median over the burst's frames (v2): a direct term's term is its weight times its
    `centre` (the burst median of its z), not times the frame's own z, so the frame's z is shown for reference and ranks nothing. Since merged29 logit and p_blur3 (the order) are not those terms' sum: they are the frame's own Stage-A sum with a missing les / tdf / tdm term at levelv3.PHI_REF, no burst median"""
    n = len(feats)
    out = [None] * n
    mi = [i for i in range(n) if which(feats[i]) == 'main']
    for i in range(n):
        if i not in mi:
            out[i] = _j5(feats[i])
    if not mi:
        return out
    mf = [feats[i] for i in mi]
    P, L, Z, med, ec, wA, wz, wles, bN, contrib, C, names, zf, lf, Zb, les0, uhat, logit = _stage_b(mf, uw)
    p = 1.0 / (1.0 + np.exp(-np.clip(logit, -700, 700)))  # P(D < P_PX): p_blur3, the ranking and the logit's p
    airy = np.array([_num(f.get('airy')) or 0.0 for f in mf])
    capped = np.array([bool(cap_why(f)) for f in mf])
    du = uhat - uhat.min()
    l_lens = np.array([_num(f.get('l_lens')) or 0.0 for f in mf])
    u_abs = np.zeros(len(mf), float)
    u_one_arr = np.zeros(len(mf), float)

    # merged23: Continuous Physical Blur - nuked 4x defocus cliff and in-burst spread.
    # Every frame's absolute blur, score, and level are determined strictly from its own optical limits
    # and physical edge scale. In heterogeneous target boxes (e.g. eye within head box), block jackknife
    # heterogeneity (ew_se) isolates the sharpest in-focus physical component.
    for k, f_k in enumerate(mf):
        ew_s_k = _num(f_k.get('ew_s'))
        ew_se_k = _num(f_k.get('ew_se'))
        x_e_k = _num(f_k.get('x_E'))
        st_k = f_k.get('ew_state')
        has_edge_k = (st_k in ('edge', 'texture')) if st_k else False
        s_edge_k = None
        if ew_s_k is not None and math.isfinite(ew_s_k) and ew_s_k > 0:
            s_edge_k = ew_s_k
        elif x_e_k is not None and math.isfinite(x_e_k):
            s_edge_k = 2.0 ** (-x_e_k)

        t75_k = _num(f_k.get('fa_tile75'))
        tiles_k = _num(f_k.get('fa_tiles'))

        # Physical in-focus edge proof: verified edge reading supported by steep tiles,
        # texture analysis, or optical floor bounds.
        has_in_focus_edge = (
            has_edge_k
            and s_edge_k is not None
            and (
                (tiles_k is not None and tiles_k > 0)
                or (t75_k is not None and t75_k > 0)
                or (x_e_k is not None and x_e_k >= 0.70)
                or st_k == 'texture'
            )
        )

        if has_in_focus_edge:
            # Physical scale of the in-focus feature: jackknife standard error across blocks
            # isolates the sharpest physical component in heterogeneous boxes (e.g. eye in head box)
            se_k = (
                min(float(ew_se_k), 0.50) if (ew_se_k is not None and math.isfinite(ew_se_k) and ew_se_k > 0) else 0.0
            )
            s_eff_k = s_edge_k * (2.0**-se_k)
            u_one_k = math.log2(max(D_PIX, airy[k], s_eff_k)) + l_lens[k]
        else:
            u_one_k = own_uhat(f_k, uw)  # merged27: the frame's own u_hat (own z and les, C = 0), no burst medians

        u_one_arr[k] = u_one_k
        u_abs[k] = u_one_k

    u_lim = np.array([float(u_limit(a, l, ll)) for a, l, ll in zip(airy, L, l_lens)])
    e_rel = u_abs - u_lim  # log2 of the estimated blur over the system limit
    sc = np.array(score_of(e_rel), dtype=float)
    for k, f_k in enumerate(mf):
        if capped[k]:
            cap_ceil = BANDS[0] - 0.1
            sc[k] = min(
                float(sc[k]), cap_ceil
            )  # motion smear and every other cap: at most likely, no graded penalty below it
    # merged29: the burst order is the frame's own Stage-A sum (eagle's m27-1), a missing les / tdf / tdm term at its fixed pooled value
    # (levelv3.PHI_REF) instead of the burst median: one-shot, on with or without MAGPIE_LEVEL. S, the level and the caps never read it.
    for k in range(len(mf)):
        pf = np.where(np.isfinite(P[k]), P[k], levelv3.PHI_REF)
        logit[k] = K_SLOPE * (math.log2(P_PX) - (STAGE_B[0] + bN * L[k] + STAGE_B[2] * float(pf @ wA[k]))) + ec
        p[k] = 1.0 / (1.0 + math.exp(-max(-700.0, min(700.0, float(logit[k])))))
    v3 = [None] * len(mf)
    if levelv3.ON:  # level v3 (proposed, MAGPIE_LEVEL): the level and S from the frame's own readings
        for k, f_k in enumerate(mf):
            v3[k] = r = levelv3.level_of(f_k, bool(motion_smear(f_k)))
            r['rated'] = r['S'] is not None
            r['noedge'] = (
                r['state'] == 'not-measurable'
            )  # no edge: level noedge, no score, the m27-1 order still ranks it
            r['why'] = (
                ''
                if r['rated']
                else _V3_WHY[r['state'] if r['state'] in ('not-measurable', 'noise-limited') else 'none']
            )
            if r['rated'] and r['u1'] is not None and not levelv3.part('m27order'):
                logit[k] = K_SLOPE * (
                    math.log2(P_PX) - r['u1']
                )  # part m27order off: the order is u1's (monotone in -u1)
                p[k] = 1.0 / (1.0 + math.exp(-max(-700.0, min(700.0, float(logit[k])))))
            if r['rated']:
                u_abs[k], u_lim[k], sc[k], capped[k] = r['u'], r['u_lim'], r['S'], r['capped']
                e_rel[k] = r['u'] - r['u_lim']
    lv = level_index(sc, capped)
    pl = p_level(e_rel, capped)
    for k, i in enumerate(mi):
        f = feats[i]
        raw_ln = math.log2(float(f['sn_ref']) / MAIN['s0'])
        wn = -K_SLOPE * bN
        noise = dict(
            value=_num(f.get('sn_ref')),
            ln=float(L[k]),
            clipped='low' if raw_ln < MAIN['lo'] else 'high' if raw_ln > MAIN['hi'] else None,
            w=wn,
            w0=-K_SLOPE * STAGE_B[1],
            term=wn * float(L[k]),
        )
        intercept = K_SLOPE * (math.log2(P_PX) - STAGE_B[0]) + ec
        bias = intercept + noise['term']
        terms = []
        for name in ('fa_p', 'fa_tile75', 'x_E', 'les', 'tdf', 'tdm'):
            cols = [j for j, m in enumerate(INPUT_OF) if m == name]
            zi = names.index(name) if name in names else None
            direct = 0.0
            if zi is not None:
                direct = wz[zi] * zf[k, zi] * Zb[k, zi]
            elif name == 'les':
                direct = wles * lf[k] * les0[k]
            term = -K_SLOPE * (direct + STAGE_B[2] * float(contrib[k, cols].sum()))
            lnf = [
                float(L[k]) if PHI[j].startswith('Lx_') else 1.0 for j in cols
            ]  # a term times Ln weighs Ln of its input
            d0 = -K_SLOPE * (STAGE_B[3 + zi] if zi is not None else wles if name == 'les' else 0.0)
            w0 = d0 - K_SLOPE * STAGE_B[2] * sum(STAGE_A[j] * x for j, x in zip(cols, lnf))
            w = d0 * (zf[k, zi] if zi is not None else lf[k] if name == 'les' else 1.0)
            w -= K_SLOPE * STAGE_B[2] * sum(float(wA[k, j]) * x for j, x in zip(cols, lnf))
            if zi is not None:
                z, (_nm, mdn, mu, sd) = float(Z[k, zi]), MAIN['z'][zi]
                v = _num(f.get(name))
            else:
                z = P[k, PHI.index(name)]  # les is ln(es_n50); tdf and tdm are log10 of the band's detection SNR
                z, mdn, mu, sd = (None if not math.isfinite(z) else float(z)), None, None, None
                v = _num(f.get({'les': 'es_n50'}.get(name, name)))
            terms.append(
                dict(
                    name=name,
                    value=v,
                    missing=v is None,
                    z=z,
                    clip=(1 if z >= 6.0 else -1 if z <= -6.0 else 0) if (z is not None and zi is not None) else 0,
                    w=w,
                    w0=w0,
                    mu=mu,
                    sd=sd,
                    median=mdn,
                    term=float(term),
                    centre=float(med[cols[0]]),
                )
            )
        r3 = v3[k]
        un = r3 is not None and not r3['rated']  # level v3: an unrated frame has no score
        ne = (
            un and r3['noedge']
        )  # level v3 not-measurable: level noedge, no score; the logit and p_blur3 (the burst order) stay
        out[i] = dict(
            model='main',
            p=None if un else float(sc[k]) / 100.0,
            score=None if un else float(sc[k]),
            p_lvl=None if un else float(pl[k]),
            u_abs=None if un else float(u_abs[k]),
            u_lim=float(u_lim[k]),
            e=None if un else float(e_rel[k]),
            p_blur3=None if un and not ne else float(p[k]),
            logit=None if un and not ne else float(logit[k]),
            logit_own=float(
                logit[k]
            ),  # the burst order's logit of every frame, also one level v3 leaves unrated (logit is None there)
            bias=float(bias),
            intercept=float(intercept),
            terms=terms,
            noise=noise,
            uhat=float(uhat[k]),
            px=float(2.0 ** uhat[k]),
            c=float(C[k]),
            du=float(du[k]),
            level='noedge' if ne else '' if un else LEVELS[int(lv[k])],
            capped='' if un else (cap_why(f) if r3 is None or r3['capped'] else ''),
            airy=float(airy[k]),
            u_one=float(u_one_arr[k]),
            l_lens=float(l_lens[k]),
            advisory=advisory(f),
            motion=dict(
                detected=bool(motion_smear(f)),
                mb=_num(f.get('box_mb')),
                dir=_num(f.get('box_mb_dir')),
                px=_num(f.get('blur_px')),
                lvl=str(f.get('blur_lvl') or ('visible' if motion_smear(f) else 'none')),
            ),
        )
        if r3 is not None:
            out[i]['v3'] = dict(
                state=r3['state'],
                rated=r3['rated'],
                noedge=r3['noedge'],
                why=r3['why'],
                u=r3['u'],
                u1=r3['u1'],
                u2=r3['u2'],
                ue=r3['ue'],
                parts=sorted(levelv3.PARTS),
            )
    return out


def _j5(features):
    """the explain() dict of a frame the JPEG-only fallback J5 scores (no RAW noise): p and a level from J5_CUTS, no u_hat"""
    terms = []
    s = J5['bias']
    for k, w, med, mu, sd in J5['terms']:
        v = _num(features.get(k))
        z = _z(features.get(k), med, mu, sd)
        s += w * z
        terms.append(
            dict(
                name=k,
                value=v,
                missing=v is None,
                z=z,
                clip=1 if z >= 6.0 else -1 if z <= -6.0 else 0,
                w=w,
                w0=w,
                mu=mu,
                sd=sd,
                median=med,
                term=w * z,
            )
        )
    p = 1.0 / (1.0 + math.exp(-s)) if s > -700 else 0.0
    capped = cap_why(
        features
    )  # J5 has no S: a capped frame (motion smear, over-noise, no edge) keeps its p just below the Sharp cut
    p_b3 = p
    if capped:
        p = min(p, J5_CUTS[0] - 0.001)
    return dict(
        model='J5',
        p=p,
        score=None,
        p_lvl=p,
        u_abs=None,
        u_lim=None,
        e=None,
        p_blur3=p_b3,
        logit=s,
        bias=J5['bias'],
        intercept=J5['bias'],
        terms=terms,
        noise=None,
        uhat=None,
        px=None,
        c=0.0,
        du=0.0,
        level='sharp' if p >= J5_CUTS[0] else 'likely' if p >= J5_CUTS[1] else 'soft',
        capped=capped,
        airy=0.0,
        advisory=advisory(features),
    )


def explain(features, uw=None):
    """burst_explain() of a frame alone (a burst of one: C = 0, u_abs = u_hat, so its score and level read the system limit and the likely cap only); the
    dict of burst_explain, for a display or a frame measured on its own"""
    return burst_explain([features], uw)[0]


def logit(features, uw=None):
    """decision value of p_blur3: K (log2 3 - u_hat) of the frame alone (explain), the J5 logit without a RAW noise"""
    return explain(features, uw)['logit']


def score(features, uw=None):
    """the absolute score S / 100 in [0, 1] of a frame alone (explain, p of burst_explain; a burst of one has u_abs = u_hat): features as burst_explain; uw the user's balance per noise band or None"""
    return explain(features, uw)['p']


def why_j5(features, rawf, why_raw=None):
    """why a frame is scored with J5: it has no RAW box reading (why_raw: not a CR3, the decode failed, the box is under 32 px,
    or the row predates the RAW step), or it has no reference-exposure noise (no Frame Noise line, not even its own)"""
    if why_raw:
        return why_raw
    return 'no reference-exposure noise: the frame has no noise line'
