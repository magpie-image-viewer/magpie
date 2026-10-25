# SPDX-License-Identifier: GPL-3.0-or-later
"""Pair Rating (proposed): pairwise sharpness judgements of registered 100 % crops, fitted to defocus px.

The user sees two crops of the same part (the eye, else the head, else the subject's zone, else the AF box patch; the part
used is recorded with every pick) of two frames of one burst, side by side,
and says which is sharper (or that they cannot tell). Known-blur anchors, the burst's best crop blurred by 1, 1.5, 2.1,
3, 4.2 and 6 px, sit in the same comparison graph. A Bradley-Terry fit with ties puts every frame on the anchors' px
scale. Nothing here reads a rating, a score or a verdict of the viewer: the judgement is the only input to the fit.

Crop pipeline (one burst, prepare())
  1  the content gate: the reference frame's window around each of its parts in turn (PART_ORDER) until the G1 x G2 cross
     power of the window has GATE_BINS bins with |z| >= 3 above 0.06 cycles per sensor px (a window of noise or of a smooth
     patch has none, the planes share no signal; a sharp bright window has its cross power mostly negative, aliasing
     near the plane Nyquist, so the sign does not count). No part passes: the same windows are read again against their own
     noise (content_reading: the cross power chi above 0.06, compared with the chi of the window with G2 rolled by 12 plane
     shifts, a null that keeps the window's noise; the first part with chi GATE_T sd above that null passes; at high ISO the
     plain bin count above is inflated by the noise, so a real but faint window needs this reading). Still none: the other
     frames become the reference in turn, nearest first (a focus pull's preview-sharpest frame can be sharp in the foreground
     only), the first that passes being kept; none passes: the burst is "not ratable" (NotRatable). A burst the plain count passes keeps its part, so stored picks keep their meaning. Then one
     common window of the sensor around the part, decoded for every frame (rawcrop.sensor, full decode).
  2  registration of every frame to the reference frame (phase correlation of the low-passed G1 plane, whole window,
     then the centre when the content check fails; integer half px, so the Bayer phase is kept) and the content check.
  3  the frame's noise model var = a m + b (Frame Noise a, the green read variance b) of the frame.
  4  the base: the frame with the smallest machine reading (Registered Spectral Ratio against the reference), the reference
     when none reads sharper. Anchors: the base window blurred plane by plane by a disc (FFT, radial OTF table), the lost
     noise topped up by noise shaped by sqrt(1 - |H|^2) and scaled by sqrt(a m + b), so that the anchor carries the frames'
     white noise spectrum. The ladder is ANCHOR_D below ISO 3200, ANCHOR_D_HIGH from it.
  5  one cached picture per frame and anchor (build_cache()), deterministic in the burst and the item: exposure scaled to
     the base's mean, white noise added up to the noisiest item's level (the identical shrink then treats all alike,
     ISO cannot leak into the judgement).
  6  the same a trous B3 Wiener shrink on every Bayer plane (2 levels, strength 0.5; none when the common noise is below
     relative noise 0.02), the RAW view's develop (field/rawrender.py maths: black, white balance, the burst's one exposure
     gain, highlight clip, Malvar-He-Cutler, camera matrix), its one fixed tone LUT and, from relative noise 0.06, the View
     Pass chroma step, no sharpening; stored as 8 bit sRGB. The exposure gain is one number per burst: the base crop's 90th
     percentile of luma goes to 0.45 on the display (1 to 16), the same for every item (not a per-crop stretch).
Pair render (render_pair()), every time a pair is shown: the two cached pictures side by side
  7  PNG, lossless (a JPEG adds spurious high-pass energy to edges and texture).

Calibration, pairing, stops
  The first four pairs are the base against the 4.2 and 6 px anchors, twice each. The base must win 3 of 4, else the page
  offers to skip the burst (marked "not ratable" in the set list, a row of picks.csv). Then one judgement per pair
  (MAX_PAIR; 5 % of the draws repeat a pair once), pairs whose strengths differ by under GAP_MIN logit are not asked once both
  items have K_MIN judgements. A frame is finished at grade posterior 0.9, se(log2 D) 0.25 or 10 judgements; the burst
  after STREAK_STOP judgements in a row that changed no frame's most likely grade.

Fit (fit())
  Bradley-Terry with Davidson ties, strengths t with a N(0, 5^2) prior, Newton steps with the exact Hessian. The
  anchors give t = c0 - c1 log2 hypot(D, D0) (weighted least squares), the base frame t = c0 - c1 log2 D0; D0, the base's
  own blur, is fitted per burst on D0_GRID (the smallest chi square). A frame's log2 D = (c0 - t) / c1 is its total blur
  diameter in sensor px (a frame as sharp as the base reads D0). Mixed versions: see Manager._replay (TRUSTED; the legacy
  anchors of pr3 and pr4 are items of their own with a D0 of their own).

Storage: picks.csv in the viewer state folder, append only, every row flushed and fsync'd; an undo is a row too, and so is a frame's motion mark (pick 'motion', the frame in column a, note
'motion' or 'clear').
"""

import csv
import io
import json
import math
import os
import threading
import time
import zlib
from concurrent.futures import ThreadPoolExecutor

import numpy as np

VERSION = 'pr8-png'  # pipeline version recorded with every pick: bump when a crop, an anchor, the fit or the pairing changes (pr8: Rank mode); '-png' is the lossless transport
SAME_CROPS = (
    'pr5-png',
    'pr6-png',
    'pr7-png',
    'pr8-png',
)  # versions with the same crops and anchors (pr6 changes the fit and the stop only; pr7 registers drifted frames too, so a burst with such frames may take another base frame and anchors; pr8 changes the pairing only): their anchor picks are the burst's own anchors
TRUSTED = (
    'pr3-png',
    'pr4-png',
    'pr5-png',
    'pr6-png',
    'pr7-png',
    'pr8-png',
)  # the versions whose picks the fit uses; pr2-png (per-crop stretch) is not trusted. The picks of the older ones join the fit through their own anchor items (see Manager._replay)
CS = 480  # comparison crop side, sensor px (shown 1:1, two side by side)
PAD_R = 24  # margin around the crop of a frame's decoded window, sensor px (the anchors' blur and the machine reading need it)
SEARCH = (
    600  # side of the window a frame is searched in, sensor px (the crop plus 25 %), centred on a guess of the part
)
TMPL = 360  # side of the reference's template, sensor px: the centre of its crop, where the part is
PART_ORDER = ('head', 'eye', 'zone', 'af')  # the part a burst's crops centre on: the first one the reference frame has
PAD = 2  # demosaic margin (rawcrop.PAD)
ANCHOR_D = (1.0, 1.5, 2.1, 3.0, 4.2, 6.0)  # known blur of the anchors below ANCHOR_ISO, disc diameter sensor px
ANCHOR_D_HIGH = (
    1.5,
    2.1,
    3.0,
    4.2,
    6.0,
    8.5,
)  # the ladder from ANCHOR_ISO: the anchors under 1.5 px drew ties and inverted picks on noisy crops
ANCHOR_ISO = 3200  # the ISO from which the high ladder is used
D0_GRID = np.geomspace(
    0.5, 6.0, 12
)  # the base crop's own blur D0, px, searched per burst (anchor effective D = hypot(D, D0))
CALIB_D = (4.2, 6.0)  # the calibration pairs: the base against these anchors, CALIB_REP times each
CALIB_REP = 2
CALIB_WINS = 3  # the base must win this many of the CALIB_REP * len(CALIB_D) calibration pairs, else the burst is offered for skipping
GATE_BINS = 5  # content gate: this many cross-power bins with |z| >= GATE_Z ...
GATE_Z = 3.0
GATE_F = 0.06  # ... above this spatial frequency, cycles per sensor px, else the next part is tried
GATE_T = 4.0  # second gate, tried only when no part passes the bin count: the window's cross power above GATE_F stands this many sd of its own rolled-plane null above the null mean (content_reading)
GATE_SHIFTS = (
    (7, 0),
    (0, 7),
    (-7, 3),
    (5, -9),
    (11, 11),
    (-13, 6),
    (9, -4),
    (0, -12),
    (-9, -9),
    (13, -3),
    (3, 15),
    (-15, 8),
)  # plane px by which G2 is rolled for the window's null: further than the crops' blur reaches
EXPO_P = 90  # exposure gain: percentile of the base crop's linear luma ...
EXPO_TARGET = 0.45  # ... that goes to this display level (0..1, after the tone LUT)
EXPO_MAX = 16.0  # the largest burst gain (4 stops)
GAP_MIN = 0.3  # a pair of two items with K_MIN judgements each is skipped when their strengths differ by less than this, logit
SE_STOP = 0.4  # a frame is finished when the se of its log2 D is at most this (pr5 judged 10 per frame and se reached 0.25-0.5)
STREAK_STOP = 10  # a burst is finished after this many judgements in a row that change no frame's most likely grade
LIMITS = (1.5, 3.0, 6.0)  # the Blur Scale's grade limits, px (shown, and the grade probabilities of the fit table)
STOP_LIMITS = LIMITS  # the grade limits of the stop decision only, px (shown limits stay LIMITS). (3.0, 6.0) (first grade below 3 px, the user's own sharp / slight boundary) would have saved 103 of 396 picks (26 %) on the pr5 replay but changed 10 of 56 frames' displayed grades at the burst stop (kill rule: 1 in 10), so it is not adopted
NU = 1.0  # Davidson tie parameter (fitted 1.0 on the pr3-pr5 picks)
PRIOR_SD = 5.0  # strengths' prior, log units (looser: saturated anchors are not pulled to 0)
K_MIN = 4  # judgements every frame gets at least
BUDGET = 10  # judgements per frame at most
STOP_P = 0.9  # a frame is finished when one grade has this posterior probability
MAX_PAIR = 1  # judgements per pair by the adaptive pairing (the REPEAT_SHARE draws may add one more: REPEAT_MAX)
REPEAT_MAX = 2  # judgements per pair at most, repeats included
ANCHOR_SHARE = 0.2
REPEAT_SHARE = 0.05
REFIT_EVERY = 5
SHRINK_J, SHRINK_K = 2, 0.5  # a trous levels and strength of the shared Wiener shrink
SHRINK_MIN_R = 0.02  # no shrink below this relative noise
CHROMA_MIN_R = 0.06  # the View Pass chroma step on the crops from this relative noise (about ISO 8000 at mid grey)
WIDE = 1280  # side of the coarse search window of a frame the fine search does not take, sensor px (the template plus 460 px each way)
WIDE_SIGMA = 4.0  # low-pass of the coarse search, plane px
WIDE_DEC = (
    4  # decimation of the coarse planes after the low-pass, plane px (the coarse hit is good to about 4 sensor px)
)
WIDE_NCC = 0.75  # the coarse match is taken at this correlation (blurred frames: the fine score needs detail), when not on the search border
REFINE = 488  # side of the window the coarse hit is refined in, sensor px (the template plus 64 px each way: the low-passed peak of a blurred frame is flat, the coarse hit is off by up to 30 px)
SCORE_MIN = 0.7  # registration content check: the correlation over the ceiling its noise allows (see match_part)
NCC_MIN = 0.5  # and the correlation itself, so that a faint, noise-dominated match is not taken
SLOPE = 3.1  # logistic slope per log2 unit for the machine seed of the pairing only (not the fit)
VERDICT_FILE = 'verdicts.csv'  # in the viewer state folder beside picks.csv: one row per burst the owner settled with a verdict (Manager.verdict), append only, flushed and fsync'd
VERDICT_COLS = (
    'time',
    'item',
    'burst',
    'choice',
    'moved',
    'order',
    'pipeline',
)  # item: the set item id; burst: the burst key (as in picks.csv); choice: bl (Burst Octaves), fu (Fusion) or neither; moved: the file names of the frames the owner placed by hand; order: the file names of the whole burst, sharpest first, the owner's final order
VERDICTS = (
    'bl',
    'fu',
    'neither',
)  # the choices a verdict row can carry; the page writes bl and fu (its Neither button keeps the review going and writes no row)
MARKS = ('unratable', 'ratable')  # rows of picks.csv that mark a burst, not a judgement
REVIEW = 'review'  # a row of picks.csv (pick and mode column) that records the end-of-burst review of a burst (Gap Pairs or classic): column a the frames' file names in the order shown, sharpest first, column b the frames marked out of place, note 'ok=1' (order looks right), 'ok=' (review skipped) or 'ok=0' (frames marked: extra pairs follow), then ';by=you', ';by=bl' or ';by=fu' (the order shown: your fit, Burst Octaves, Fusion Score; rows before 2026-10-18 have no by and show Burst Octaves). The row is no judgement
REVIEW_MAX = 12  # frames the review shows at most (a longer burst shows an even sample of its order)
REVIEW_BY = ('you', 'bl', 'fu')  # the sort bases of the review: your fit, Burst Octaves, Fusion Score
PLACE_SE = 0.9  # a frame is placed by your fit when it has a judgement and its strength's se is below this share of PRIOR_SD (a frame the judgements barely touch keeps the prior's spread)
RERATE = 'rerate'  # a row of picks.csv that restarts a burst: every judgement row of the burst before it is superseded (kept in the file, ignored by replay and by judged()); motion marks stay
MOTION = 'motion'  # a row of picks.csv that marks a frame (column a) as motion blur: note 'motion' sets the mark, note 'clear' takes it off; the last row of a frame wins. The row is no judgement
SKIP = 'skip'  # a row of picks.csv (pick column; column a the frame's file name, note 'review') that takes a frame out of the burst: the pair fit, Gap Pairs, the review and the agreement counts ignore it and every judgement that involves it; the row 'unskip' brings it back. The last row of a frame wins. The row is no judgement
UNSKIP = 'unskip'  # the row that takes a SKIP back
SKIPS = (SKIP, UNSKIP)
PREVIEW = 'preview'  # the note of a skip row or an 'unratable' row made in the preview before the first pair (the review's skip rows carry REVIEW)
TOP_FILE = 'top_round.json'  # in a local export's burst folder: {"frames": [k, ...]}, frame indices; a round of direct frame against frame pairs
TOP_NOTE = 'top'  # note column of a pick of that round
PICK_COLS = (
    'time',
    'burst',
    'a',
    'b',
    'pick',
    'crop',
    'part',
    'reg',
    'ms',
    'pipeline',
    'note',
    'mode',
    'bl_a',
    'bl_b',
    'bl_gap',
    'bl_choice',
    'bl_agree',
    'fu_a',
    'fu_b',
    'fu_gap',
    'fu_choice',
    'fu_agree',
    'gd_a',
    'gd_b',
    'gd_gap',
    'gd_choice',
    'gd_agree',
)  # the last sixteen are Gap Pairs' (Manager.pick): mode 'gapbl' (or 'gapval' of a validation set: the gd_ columns, the Green Detail score gd_z in the same layout, are filled only then); then per model (bl_ Burst Octaves, which orders the pairs and runs the stop rule; fu_ the Fusion Score on the pair crop, recorded only) the score of frame a, of frame b, the |gap|, the model's side (L or R, blank for a tie or a missing score) and 1 / 0 agreement of the user's answer (blank: cannot tell or no side); empty on classic rows
GAP_MODE = 'gapbl'  # the mode column of a pick chosen by the Burst Octaves gap of the two frames (Gap Pairs)
GAP_VAL = 'gapval'  # the mode column of a pick of a validation set: the pair is chosen from the order of three scorers (Fusion Score on the crop, Burst Octaves, Green Detail) by the mean of their ranks, so no scorer orders the pairs (Burst.gap_next_val)
GAP_VAL2 = 'gapval2'  # the mode column of a pick of a validation set of the second kind: two range pairs, then every pair among the owner's own top GAP_SETTLE frames that no answer settles, then one repeat of an answered pair (Burst.gap_next_val2); fewer frames per burst, more decisions on the top
VAL_MODES = (GAP_VAL, GAP_VAL2)  # the validation modes: three scorers (VAL_COLS), the gd_ columns
GAP_MODES = (GAP_MODE, GAP_VAL, GAP_VAL2)  # the modes Gap Pairs writes and replays
GAP_ASK = 'rejudge'  # the mode column (and the note column) of a pick of a re-judge set: the pairs the set item lists ("ask") are asked once each, nothing orders them (Burst.ask); the frames are scored in the background for the review, but the row's score columns are blank
RANK_MODE = 'rank'  # the mode column of a pick of Rank mode (a set file's "gap": {"mode": "rank"}): the owner puts a whole burst in order, a random spanning path first, then the pair of the largest expected information gain; no score orders or hides anything (the score columns of the row are blank), see Burst.rank_next
RANK_NU = 0.6  # Davidson tie parameter of Rank mode's fit (fitted on the owner's picks: ties are rarer than the runtime NU of 1.0 says)
P_IMPLY = 0.95  # a pair the fit puts one way with at least this probability is implied: Rank mode does not ask it
P_RESOLVED = 0.9  # an adjacent pair of the current order is resolved at this probability (or when it was answered directly); every adjacent pair resolved stops the burst
EIG_MIN = 0.02  # expected information gain (nats) under which no pair is worth asking: Rank mode stops
RANK_CAP_A = 1.0  # the answers of a Rank burst are at most max(n, ceil(RANK_CAP_A n log2 n)) for n usable frames (a set file's "gap": {"cap_a": x} changes it; the listed and review pairs do not count)
RANK_GH = 24  # Gauss-Hermite nodes of the expected information gain
RANK_COVER = 'cover'  # role (note column) of a pair of Rank mode's spanning path
RANK_EIG = 'eig'  # role (note column) of a pair chosen by expected information gain
RANK_REVIEW_PAIRS = (
    2  # pairs of the largest information gain a frame marked in a Rank burst's review gets (only pairs that involve it)
)
GAP_TOP = 3  # frames of the sharp end whose pairs are asked (the best three by the ordering score); a set file's "gap": {"top": N} changes it (gap_config)
GAP_RANGE_VAL = 2  # range pairs of a validation burst (best against worst, best against the median by the mean rank)
GAP_DEC_TOP = 3  # a validation burst's decision pairs are drawn from the union of each scorer's best this many frames
VAL_COLS = (
    's_crop',
    'bl_rel',
    'gd_z',
)  # the three scorers of a validation burst (pairscore columns): Fusion Score S on the crop, Burst Octaves, Green Detail; their prefixes in picks.csv are fu_, bl_, gd_
GAP_RANGE = 3  # of the GAP_CAP judgements the first ones are the range pairs (best against worst, best against median, median against worst); the rest are sharp-end pairs
GAP_SETTLE = 3  # frames of the owner's own top that mode GAP_VAL2 puts in order (every pair among them is asked unless the answers imply it)
GAP_REPEAT = 'repeat'  # role (note column) of the one pair mode GAP_VAL2 asks a second time, the sides swapped
GAP_TOPROLE = 'top'  # role (note column) of a pair among the owner's top GAP_SETTLE frames (mode GAP_VAL2); the same word as TOP_NOTE, which Burst replay reads only on a row without a gap mode
VAL_MARGIN = 0.05  # strength lead a decided answer gives its winner over its loser in the owner's order of mode GAP_VAL2 (in units of the prior span)
VAL_PRIOR_SPAN = 1.0  # strength between the best and the worst mean rank in the prior of that order (frames nobody judged yet keep the scorers' order)
GAP_ROLES = (
    'range',
    'sharp',
    'review',
    'decision',
    GAP_TOPROLE,
    GAP_REPEAT,
    GAP_ASK,
    RANK_COVER,
    RANK_EIG,
)  # the values of a Gap Pairs row's note column (the pair's role; 'cover' and 'eig' of Rank mode: a pair of the spanning path, a pair of the largest information gain; 'review' for the extra pairs of marked frames; 'decision' for the pairs of a validation burst drawn from the scorers' top frames; 'top' and 'repeat' of mode gapval2: a pair among the owner's top three, and the repeated pair; 'rejudge' for a pair a re-judge set lists)
SHARP_PAIRS = (
    (0, 1),
    (1, 2),
    (0, 2),
    (0, 3),
    (1, 3),
    (2, 3),
    (0, 4),
)  # the sharp-end pairs by Burst Octaves rank (0 the sharpest), asked in this order; one the answers already imply is replaced by the next
GAP_CAP = 6  # judgements Gap Pairs asks of every burst (a set file's "gap": {"cap": N} changes it; reviewed pairs do not count): GAP_RANGE range pairs that check the whole Burst Octaves order, then close pairs among the sharpest frames that decide the keeper (note column of the row: 'range' or 'sharp'); a cannot-tell counts as one; no early stop
QUEUE = 3  # pairs chosen and rendered ahead of the pair shown
TB = 400  # the page waits at most this long for a render, s


def gap_config(d):
    """the Gap Pairs settings of a pair set, from the set file's "gap" key (any value that is not a dict gives the defaults):
    {"top": frames of the sharp end (default GAP_TOP, 2 to 8), "cap": judgements per burst (default GAP_CAP; GAP_RANGE or
    more, at most 40), "mode": GAP_MODE, GAP_VAL, GAP_VAL2 or RANK_MODE, "cap_a": RANK_CAP_A of Rank mode (0.5 to 3), "prereg": the set
    is pre-registered (the pass-through of the set file's prereg block: rerate and the review's other sort bases are refused)}.
    A set without the key behaves as before. -> dict(mode, top, cap, cap_a, prereg)"""
    d = d if isinstance(d, dict) else {}

    def num(k, dflt, lo, hi):
        try:
            return min(hi, max(lo, int(d.get(k, dflt))))
        except (TypeError, ValueError):
            return dflt

    mode = d.get('mode') if d.get('mode') in GAP_MODES + (RANK_MODE,) else GAP_MODE
    try:
        cap_a = min(3.0, max(0.5, float(d.get('cap_a', RANK_CAP_A))))
    except (TypeError, ValueError):
        cap_a = RANK_CAP_A
    return dict(
        mode=mode,
        top=num('top', GAP_TOP, 2, 8),
        cap=num('cap', GAP_CAP, GAP_RANGE, 40),
        cap_a=cap_a,
        prereg=bool(d.get('prereg')),
    )


B3 = np.array([1, 4, 6, 4, 1], float) / 16.0


# ---------------------------------------------------------------------------------------------------------------------
# a trous Wiener shrink (the shared denoise of the comparison crops) and noise equalisation
# ---------------------------------------------------------------------------------------------------------------------
def _smooth(x, level):
    """B3-spline smoothing with holes 2^level (separable, reflect padding)"""
    step = 2**level
    r = 2 * step
    out = x
    for axis in (0, 1):
        p = np.pad(out, [(r, r) if ax == axis else (0, 0) for ax in (0, 1)], mode='reflect')
        acc = np.zeros_like(out)
        for t, w in zip(range(-2, 3), B3):
            sl = [slice(None), slice(None)]
            sl[axis] = slice(r + t * step, r + t * step + out.shape[axis])
            acc += w * p[tuple(sl)]
        out = acc
    return out


def atrous(x, J):
    """detail planes d_1..d_J and the coarse approximation c_J (x = sum d + c)"""
    d, c = [], x
    for j in range(J):
        c2 = _smooth(c, j)
        d.append(c - c2)
        c = c2
    return d, c


_GAINS = {}


def level_gains(J):
    """white-noise variance gain of each detail level (numerically, unit white noise)"""
    if J not in _GAINS:
        z = np.random.default_rng(0).standard_normal((512, 512))
        d, _ = atrous(z, J)
        _GAINS[J] = [float(np.var(v[16:-16, 16:-16])) for v in d]
    return _GAINS[J]


def box_mean(x, r):
    k = 2 * r + 1
    p = np.pad(x, r, mode='reflect')
    c = np.pad(np.cumsum(np.cumsum(p, 0), 1), ((1, 0), (1, 0)))
    return (c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]) / (k * k)


def wiener_shrink(x, a, b, J=SHRINK_J, k=SHRINK_K, r=2):
    """noise-model-driven local Wiener shrink in the a trous domain of one plane (DN above black, noise var = a m + b):
    d' = d max(0, 1 - k v_j / E_loc), v_j the level's white-noise gain times the model variance at the coarse level's
    value m, E_loc the 5 x 5 mean of d^2. Returns the shrunk plane"""
    d, c = atrous(x, J)
    m = np.maximum(c, 0.0)
    g = level_gains(J)
    out = c.copy()
    for j in range(J):
        v = g[j] * (a * m + b)
        out += d[j] * np.maximum(0.0, 1.0 - k * v / np.maximum(box_mean(d[j] ** 2, r), 1e-12))
    return out


def noise_var(n, m):
    """variance of the noise model n = (a, b) at the mean level m (DN above black)"""
    return n[0] * m + n[1]


def equalise_to(x, n, m_t, n_t, rng):
    """one crop x (DN above black) with its noise model n = (a, b) brought to the common state: exposure scaled to the mean
    m_t, white noise added up to the model n_t (given in m_t's scale) so that every crop of the burst carries the same
    noise. Returns the crop"""
    g = m_t / max(float(x.mean()), 1e-6)
    x = x * g
    a, b = n[0] * g, n[1] * g * g
    return x + np.sqrt(np.maximum((n_t[0] - a) * np.maximum(x, 0) + (n_t[1] - b), 0)) * rng.standard_normal(x.shape)


def shrink_mosaic(mos, offs, a, b):
    """the Wiener shrink on every Bayer plane of a mosaic. offs: (row, col) of each plane inside a 2 x 2 cell"""
    out = np.empty_like(mos)
    for oy, ox in offs:
        out[oy::2, ox::2] = wiener_shrink(mos[oy::2, ox::2].astype(np.float64), a, b)
    return out


# ---------------------------------------------------------------------------------------------------------------------
# registration, disc blur, Registered Spectral Ratio (machine reading of a frame against the reference)
# ---------------------------------------------------------------------------------------------------------------------
N_BINS = 24  # radial bins of the cross spectrum up to the plane Nyquist
D_GRID = np.arange(0.0, 12.0001, 0.05)
_TAU = np.linspace(0.0, math.pi, 401)


def j1(x):
    """Bessel J1 by its integral (trapezoid, 401 points)"""
    x = np.asarray(x, float)
    v = np.cos(_TAU[None, :] - x.reshape(-1, 1) * np.sin(_TAU[None, :]))
    return (np.trapezoid(v, _TAU, axis=1) / math.pi).reshape(x.shape)


def otf_disc(D, f):
    """OTF of a uniform disc of diameter D (sensor px) at radial frequency f (cycles per sensor px)"""
    x = math.pi * D * np.asarray(f, float)
    out = np.ones_like(x)
    nz = x > 1e-9
    out[nz] = 2 * j1(x[nz]) / x[nz]
    return out


def hann2(n0, n1=None):
    n1 = n0 if n1 is None else n1
    return np.outer(
        0.5 - 0.5 * np.cos(2 * math.pi * (np.arange(n0) + 0.5) / n0),
        0.5 - 0.5 * np.cos(2 * math.pi * (np.arange(n1) + 0.5) / n1),
    )


def lowpass(P, sigma=2.0):
    fy = np.fft.fftfreq(P.shape[0])[:, None]
    fx = np.fft.fftfreq(P.shape[1])[None, :]
    return np.real(np.fft.ifft2(np.fft.fft2(P) * np.exp(-2 * (math.pi * sigma) ** 2 * (fy**2 + fx**2))))


_LP_GAIN = {}


def lowpass_noise_gain(shape, sigma=2.0):
    """the factor the lowpass() of sigma multiplies the variance of white noise by (the mean squared transfer function
    over the frequency grid of shape) -> float; cached"""
    key = (tuple(shape), sigma)
    if key not in _LP_GAIN:
        fy = np.fft.fftfreq(shape[0])[:, None]
        fx = np.fft.fftfreq(shape[1])[None, :]
        _LP_GAIN[key] = float(np.mean(np.exp(-4 * (math.pi * sigma) ** 2 * (fy**2 + fx**2))))
    return _LP_GAIN[key]


def ncc_map(T, S):
    """zero-mean normalised cross-correlation of the template T (th, tw) with every valid position of S (H, W) -> array
    (H - th + 1, W - tw + 1); entry (i, j) is the correlation of T with S[i : i + th, j : j + tw]. FFT for the sums,
    integral images for the local mean and energy"""
    th, tw = T.shape
    H, W = S.shape
    Tz = T - T.mean()
    sT = math.sqrt(float((Tz**2).sum()))
    cc = np.fft.irfft2(np.fft.rfft2(S, (H, W)) * np.fft.rfft2(Tz[::-1, ::-1], (H, W)), (H, W))[th - 1 :, tw - 1 :]
    I = np.pad(S, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    I2 = np.pad(S**2, ((1, 0), (1, 0))).cumsum(0).cumsum(1)

    def box(M):
        return (M[th:, tw:] - M[:-th, tw:] - M[th:, :-tw] + M[:-th, :-tw])[: H - th + 1, : W - tw + 1]

    var = np.maximum(box(I2) - box(I) ** 2 / (th * tw), 1e-9)
    return cc / (sT * np.sqrt(var))


def match_part(T, B, nT, nB, sigma=2.0):
    """find the template T (the reference's part) in the search plane B (a frame's window). T, B: G1 planes (black
    subtracted, DN); nT, nB: their (a, b) noise lines (variance = a m + b). Both planes are low-passed (sigma plane px) and
    matched by zero-mean normalised correlation at every position of T inside B. The noise the low-pass leaves is
    subtracted from the variance of T and of the matched block of B, which gives the ceiling the correlation of two noisy
    copies of the same content can reach; the score is the correlation over that ceiling, so a noisy frame is judged by
    what its noise leaves and not by a fixed correlation.
    -> dict(iy, ix, ncc, ceil, score, edge): (iy, ix) the top-left of the match in B (plane px); edge: the best match is at the
    border of the search (the true one may lie outside); ceil 0 when the noise leaves no signal"""
    A, Bl = _lp0(T, sigma), _lp0(B, sigma)
    th, tw = A.shape
    M = ncc_map(A, Bl)
    iy, ix = np.unravel_index(np.argmax(M), M.shape)
    g = lowpass_noise_gain(T.shape, sigma)
    keep = []
    for X, Xraw, (a, b) in ((A, T, nT), (Bl[iy : iy + th, ix : ix + tw], B[iy : iy + th, ix : ix + tw], nB)):
        v = float(X.var())
        nv = g * (a * max(float(Xraw.mean()), 0.0) + b)
        keep.append(max(v - nv, 0.0) / v if v > 0 else 0.0)
    ceil = math.sqrt(keep[0] * keep[1])
    ncc = float(M[iy, ix])
    edge = iy in (0, M.shape[0] - 1) or ix in (0, M.shape[1] - 1)
    return dict(iy=int(iy), ix=int(ix), ncc=ncc, ceil=ceil, score=ncc / ceil if ceil > 0 else 0.0, edge=bool(edge))


def wide_match(T, B, sigma=WIDE_SIGMA, dec=WIDE_DEC):
    """the coarse form of match_part, for a frame that moved far. T, B: G1 planes (template and search plane, DN). Both are
    low-passed (sigma plane px), decimated by dec and matched by zero-mean normalised correlation, so a wide search plane
    costs about what a narrow one does at full resolution. Registration needs the location only, so a blurred frame is judged
    by the correlation alone (no noise ceiling).
    -> dict(iy, ix, ncc, edge): (iy, ix) the top-left of the match in B (plane px, multiples of dec), edge: the best match is at
    the border of the search"""
    A, Bl = _lp0(T, sigma)[::dec, ::dec], _lp0(B, sigma)[::dec, ::dec]
    M = ncc_map(A, Bl)
    iy, ix = np.unravel_index(np.argmax(M), M.shape)
    edge = iy in (0, M.shape[0] - 1) or ix in (0, M.shape[1] - 1)
    return dict(iy=int(iy) * dec, ix=int(ix) * dec, ncc=float(M[iy, ix]), edge=bool(edge))


def _lp0(P, sigma=2.0):
    """lowpass() of the plane without its mean"""
    return lowpass(P - P.mean(), sigma)


def cross_radial(G1, G2, off2, n_bins=N_BINS):
    """radial G1 x G2 cross power and its standard error per bin. G1, G2: square patches (half px, DN above black);
    off2: (dy, dx) of G2 relative to G1 in half px. Returns f_mid (cycles per sensor px), C, se, n per bin"""
    n = G1.shape[0]
    w = hann2(n)
    a, b = (G1 - G1.mean()) * w, (G2 - G2.mean()) * w
    F1, F2 = np.fft.fft2(a), np.fft.fft2(b)
    fy = np.fft.fftfreq(n)[:, None]
    fx = np.fft.fftfreq(n)[None, :]
    F2 = F2 * np.exp(2j * math.pi * (fy * off2[0] + fx * off2[1]))
    C = np.real(F1 * np.conj(F2))
    fr = np.hypot(fy, fx) / 2.0
    edges = np.linspace(0.0, 0.25, n_bins + 1)
    idx = np.digitize(fr, edges) - 1
    f_mid, Cm, se, cnt = [], [], [], []
    for k in range(1, n_bins):
        c = C[idx == k]
        if c.size < 8:
            continue
        f_mid.append(0.5 * (edges[k] + edges[k + 1]))
        Cm.append(c.mean())
        se.append(c.std() / math.sqrt(c.size / 2.0))
        cnt.append(c.size)
    return np.array(f_mid), np.array(Cm), np.array(se), np.array(cnt)


def content_reading(G1, G2, off2, n_pl=256):
    """the content gate's two readings of a window, on the middle n_pl x n_pl block of the two planes. bins: the number of
    G1 x G2 cross-power bins with |z| = |C| / se >= GATE_Z above the spatial frequency GATE_F (cycles per sensor px) -> int.
    t: the noise-aware reading. chi = sum of z^2 over the bins above GATE_F, taken again with G2 rolled by each of
    GATE_SHIFTS plane px (the signal the planes share is gone, their noise and every fixed pattern stay, so the rolled
    readings are this window's own null: z is too large by the correlation of neighbouring FFT bins, and more so the
    noisier the window); t = (chi - mean of the null chi) / sd of the null chi, the window's detail in units of its own noise.
    -> (bins, t)"""
    h, w = min(G1.shape[0], G2.shape[0]), min(G1.shape[1], G2.shape[1])
    n = min(n_pl, h, w)
    y0, x0 = (h - n) // 2, (w - n) // 2
    A, B = G1[y0 : y0 + n, x0 : x0 + n], G2[y0 : y0 + n, x0 : x0 + n]
    f, C, se, _n = cross_radial(A, B, off2)
    z = C / np.maximum(se, 1e-12)
    above = f > GATE_F
    bins = int(np.sum(above & (np.abs(z) >= GATE_Z)))
    chi = float(np.sum(z[above] ** 2))
    null = []
    for sh in GATE_SHIFTS:
        fn, Cn, sen, _m = cross_radial(A, np.roll(B, sh, axis=(0, 1)), off2)
        null.append(float(np.sum((Cn[above] / np.maximum(sen[above], 1e-12)) ** 2)))
    sd = float(np.std(null, ddof=1))
    return bins, (chi - float(np.mean(null))) / max(sd, 1e-9)


def content_bins(G1, G2, off2, n_pl=256):
    """the cross-power bin count of content_reading() -> int"""
    return content_reading(G1, G2, off2, n_pl)[0]


def anchor_ladder(iso):
    """the anchors' disc diameters (px) for a frame of this ISO: ANCHOR_D_HIGH from ANCHOR_ISO, else ANCHOR_D"""
    return ANCHOR_D_HIGH if iso is not None and iso >= ANCHOR_ISO else ANCHOR_D


class NotRatable(Exception):
    """the content gate found no detail at any part of the burst's reference frame"""


def anchor_plane(P, D, a, b, rng):
    """one Bayer plane (DN above black, with the noise of the model var = a m + b) blurred by a disc of D sensor px, with
    the lost noise put back: white noise shaped in the Fourier domain by sqrt(max(1 - H^2, 0)) (H the disc's OTF on the
    plane's grid) and scaled by the local sqrt(a m + b). The blurred noise has the spectrum sigma^2 H^2, the top-up
    sigma^2 (1 - H^2): together the frames' flat sigma^2 -> float64 array"""
    P = np.asarray(P, np.float64)
    H, _gain = disc_otf_grid(D, *P.shape)
    Pb = np.real(np.fft.ifft2(np.fft.fft2(P) * H))
    z = np.real(np.fft.ifft2(np.fft.fft2(rng.standard_normal(P.shape)) * np.sqrt(np.maximum(1.0 - H**2, 0.0))))
    return Pb + np.sqrt(np.maximum(a * np.maximum(Pb, 0) + b, 0)) * z


def fit_relative_disc(f, CX, seX, CY, seY, z_min=3.0):
    """Registered Spectral Ratio: fit ln(CX / CY) = ln k + 2 ln |OTF_disc(D f)| over the bins where both cross powers are
    positive with z >= z_min (weighted least squares, grid over D). Returns dict(D, k, se_D, n_bins, chi2r) or None"""
    ok = (CX > z_min * seX) & (CY > z_min * seY)
    if ok.sum() < 3:
        return None
    f, lr = f[ok], np.log(CX[ok] / CY[ok])
    wts = 1.0 / ((seX[ok] / CX[ok]) ** 2 + (seY[ok] / CY[ok]) ** 2)
    best = None
    sse = np.full(len(D_GRID), np.inf)
    for i, D in enumerate(D_GRID):
        valid = f < 1.0 / max(D, 1e-6)
        if valid.sum() < 3:
            continue
        r = lr[valid] - 2 * np.log(np.abs(otf_disc(D, f[valid])))
        lk = np.sum(wts[valid] * r) / np.sum(wts[valid])
        sse[i] = np.sum(wts[valid] * (r - lk) ** 2) / valid.sum() * ok.sum()
        if best is None or sse[i] < best[0]:
            best = (sse[i], D, math.exp(lk), int(valid.sum()))
    if best is None:
        return None
    s_min, D, k, nb = best
    chi2r = s_min / max(nb - 2, 1)
    within = D_GRID[sse <= s_min + max(chi2r, 1.0)]
    return dict(D=float(D), k=float(k), se_D=float(0.5 * (within.max() - within.min())), n_bins=nb, chi2r=float(chi2r))


_OTF = {}


def disc_otf_grid(D, n0, n1):
    """the OTF of a disc of D sensor px on the FFT grid of an n0 x n1 Bayer plane (a radial table, interpolated), and the
    white-noise power gain mean(H^2)"""
    fy = np.fft.fftfreq(n0)[:, None] / 2.0
    fx = np.fft.fftfreq(n1)[None, :] / 2.0
    fr = np.hypot(fy, fx)
    key = round(D, 4)
    if key not in _OTF:
        g = np.linspace(0.0, 0.5 * math.sqrt(2) + 1e-3, 1500)
        _OTF[key] = (g, otf_disc(D, g))
    g, h = _OTF[key]
    H = np.interp(fr, g, h)
    return H, float(np.mean(H**2))


# ---------------------------------------------------------------------------------------------------------------------
# Bradley-Terry with Davidson ties, anchor scale, pairing
# ---------------------------------------------------------------------------------------------------------------------
def fit_bt(n, comps, nu=NU, iters=50):
    """comps: list of (i, j, outcome), outcome 1 (i sharper), 0 (j sharper) or 0.5 (tie). Newton steps on the penalised
    log-likelihood with the exact Hessian. Returns t (n,) and cov (n, n), the inverse of the negative Hessian"""
    t = np.zeros(n)
    H = -np.eye(n) / PRIOR_SD**2
    for _ in range(iters):
        g = -t / PRIOR_SD**2
        H = -np.eye(n) / PRIOR_SD**2
        for i, j, o in comps:
            a, b = math.exp(t[i]), math.exp(t[j])
            s = nu * math.sqrt(a * b)
            den = a + b + s
            pi, pj, pt = a / den, b / den, s / den
            dli, dlj = (a + 0.5 * s) / den, (b + 0.5 * s) / den
            if o == 1:
                gi, gj = 1 - dli, -dlj
            elif o == 0:
                gi, gj = -dli, 1 - dlj
            else:
                gi, gj = 0.5 - dli, 0.5 - dlj
            g[i] += gi
            g[j] += gj
            ei, ej = pi + 0.5 * pt, pj + 0.5 * pt
            vii, vjj, vij = pi + 0.25 * pt - ei**2, pj + 0.25 * pt - ej**2, 0.25 * pt - ei * ej
            H[i, i] -= vii
            H[j, j] -= vjj
            H[i, j] -= vij
            H[j, i] -= vij
        step = np.linalg.solve(H, -g)
        t += step
        if np.max(np.abs(step)) < 1e-8:
            break
    return t, np.linalg.inv(-H)


def fit_bt_vec(n, comps, nu=NU, iters=50):
    """the same fit as fit_bt, vectorised over the judgements (the same Newton steps, the same stop, so the two agree to
    rounding): comps a list of (i, j, outcome), outcome 1 (i sharper), 0 (j sharper) or 0.5 (tie). Returns t (n,) and cov (n, n),
    the inverse of the negative Hessian"""
    t = np.zeros(n)
    H = -np.eye(n) / PRIOR_SD**2
    if not comps:
        return t, np.linalg.inv(-H)
    I = np.array([c[0] for c in comps], int)
    J = np.array([c[1] for c in comps], int)
    O = np.array([c[2] for c in comps], float)
    for _ in range(iters):
        pi, pt, pj = davidson(t[I] - t[J], nu)
        ei = pi + 0.5 * pt  # the expected score of i (a tie scores half)
        var = pi + 0.25 * pt - ei**2  # the variance of that score: the information about d = t_i - t_j
        gd = O - ei
        g = -t / PRIOR_SD**2
        np.add.at(g, I, gd)
        np.add.at(g, J, -gd)
        H = -np.eye(n) / PRIOR_SD**2
        np.add.at(H, (I, I), -var)
        np.add.at(H, (J, J), -var)
        np.add.at(H, (I, J), var)
        np.add.at(H, (J, I), var)
        step = np.linalg.solve(H, -g)
        t += step
        if np.max(np.abs(step)) < 1e-8:
            break
    return t, np.linalg.inv(-H)


def davidson(d, nu=RANK_NU):
    """the Davidson outcome probabilities for the strength difference d = t_i - t_j (array or float): P(i sharper), P(cannot
    tell), P(j sharper), three arrays. Computed from exp(-|d| / 2), so a large |d| does not overflow"""
    d = np.asarray(d, float)
    e = np.exp(-np.abs(d) / 2)
    big = 1.0 / (1.0 + e * e + nu * e)  # the frame with the larger strength wins
    small = e * e * big
    tie = nu * e * big
    return np.where(d >= 0, big, small), tie, np.where(d >= 0, small, big)


def pair_moments(t, cov):
    """the posterior mean and sd of d_ij = t_i - t_j for every pair, from the fit's strengths t (n,) and covariance cov
    (n, n) -> (M, S), two arrays (n, n)"""
    M = t[:, None] - t[None, :]
    dv = np.diag(cov)
    return M, np.sqrt(np.maximum(dv[:, None] + dv[None, :] - 2 * cov, 1e-12))


def p_order(t, cov):
    """P(t_i > t_j) under the Laplace posterior (normal in d_ij) for every pair -> array (n, n)"""
    M, S = pair_moments(t, cov)
    return 0.5 * (1 + np.vectorize(math.erf)(M / S / math.sqrt(2)))


_GH_X, _GH_W = np.polynomial.hermite_e.hermegauss(RANK_GH)  # probabilists' Gauss-Hermite nodes and weights
_GH_W = _GH_W / math.sqrt(2 * math.pi)  # sum(_GH_W f(_GH_X)) is E f(N(0, 1))


def eig_pairs(t, cov, nu=RANK_NU):
    """the expected information gain (nats) of asking each pair, from the fit's strengths t (n,) and covariance cov (n, n): the
    answer y depends on the strengths only through d = t_i - t_j ~ N(m, s^2) (pair_moments), so EIG = I(y; d) = H(E_d p(y | d)) -
    E_d H(p(y | d)) over the three outcomes (Davidson, no lapse), by RANK_GH-node Gauss-Hermite quadrature in d (Hybrid-MST eq. 6,
    extended to ties). Large for close frames or frames the answers barely touch, 0 when |m| >> s (the answer is implied).
    -> array (n, n), symmetric, 0 on the diagonal"""
    M, S = pair_moments(t, cov)
    pi, pt, pj = davidson(M[..., None] + S[..., None] * _GH_X, nu)
    P = np.stack([pi, pt, pj], -1)  # (n, n, nodes, 3)
    Pbar = np.einsum('ijqk,q->ijk', P, _GH_W)  # the marginal outcome probabilities
    h_marg = -np.sum(Pbar * np.log(np.maximum(Pbar, 1e-300)), -1)
    h_cond = -np.einsum('ijq,q->ij', np.sum(P * np.log(np.maximum(P, 1e-300)), -1), _GH_W)
    E = np.maximum(h_marg - h_cond, 0.0)
    np.fill_diagonal(E, 0.0)
    return E


def anchor_scale(t, cov, anchors):
    """anchors: dict item -> log2 D_eff. Weighted fit t = c0 - c1 log2 D (weights 1 / var t). Returns (c0, c1, cov of
    (c0, c1))"""
    idx = list(anchors)
    x = np.array([anchors[i] for i in idx])
    w = 1.0 / np.maximum(np.diag(cov)[idx], 1e-6)
    A = np.stack([np.ones_like(x), -x], 1)
    M = A.T @ (A * w[:, None])
    c = np.linalg.solve(M, A.T @ (w * t[idx]))
    return float(c[0]), float(c[1]), np.linalg.inv(M)


def anchor_scale_d0(t, cov, pts, base=None):
    """the anchor scale with the base crop's own blur D0 as a nuisance. pts: list of (item, D, legacy): the anchor items,
    their disc diameter D in px and whether they belong to the legacy group (the anchors of an older pipeline version, built
    on another base crop, so with a D0 of their own). base: the base frame's item, or None. Each anchor sits at
    t = c0 - c1 log2 hypot(D, D0), the base frame at t = c0 - c1 log2 D0 (it carries no added blur). For every D0 on D0_GRID
    (a grid of two when there is a legacy group; flat in log D0) the line c0, c1 is a weighted least squares fit (weights
    1 / var t); the fits get the weights exp(-chi2 / 2) of their chi square. D0 is poorly fixed by a few judgements, so the
    caller averages over the fits instead of taking the best one. Returns a list of dict(w, c0, c1, cc, d0, d0l), w summing
    to 1"""
    idx = np.array([p[0] for p in pts])
    D = np.array([p[1] for p in pts], float)
    leg = np.array([bool(p[2]) for p in pts])
    var = np.maximum(np.diag(cov), 1e-6)
    w = 1.0 / var[idx]
    y = t[idx]
    if base is not None:
        w = np.append(w, 1.0 / var[base])
        y = np.append(y, t[base])
    fits = []
    for d0n in D0_GRID:
        for d0l in D0_GRID if leg.any() else (None,):
            d0 = np.where(leg, d0l if d0l is not None else 1.0, d0n)
            x = np.log2(np.hypot(D, d0))
            if base is not None:
                x = np.append(x, math.log2(d0n))
            A = np.stack([np.ones_like(x), -x], 1)
            M = A.T @ (A * w[:, None])
            try:
                c = np.linalg.solve(M, A.T @ (w * y))
            except np.linalg.LinAlgError:
                continue
            chi = float(np.sum(w * (y - A @ c) ** 2))
            fits.append(dict(chi=chi, c0=float(c[0]), c1=float(c[1]), cc=np.linalg.inv(M), d0=float(d0n), d0l=d0l))
    chi0 = min(f['chi'] for f in fits)
    wt = np.array([math.exp(-0.5 * (f['chi'] - chi0)) for f in fits])
    wt /= wt.sum()
    for f, v in zip(fits, wt):
        f['w'] = float(v)
    return fits


def log2d_of(t, cov, c0, c1, cc):
    """frame log2 D = (c0 - t) / c1 and its standard error by the delta method (the strength's variance and the scale's
    covariance). t, cov: the frames' strengths and covariance; cc: cov of (c0, c1). Returns (u, se)"""
    u = (c0 - t) / c1
    var = (np.diag(cov) + cc[0, 0] + u**2 * cc[1, 1] - 2 * u * cc[0, 1]) / c1**2
    return u, np.sqrt(np.maximum(var, 0))


def grade_probs(u, se, limits=LIMITS, airy=0.0):
    """probability of each grade (below the first limit ... above the last) of a frame with log2 D ~ N(u, se^2)"""
    lim = np.log2(np.hypot(np.asarray(limits, float), airy)) if airy else np.log2(np.asarray(limits, float))
    cdf = [0.5 * (1 + math.erf((v - u) / (max(se, 1e-6) * math.sqrt(2)))) for v in lim]
    return [cdf[0]] + [cdf[k] - cdf[k - 1] for k in range(1, len(cdf))] + [1 - cdf[-1]]


# ---------------------------------------------------------------------------------------------------------------------
# a burst, prepared for rating
# ---------------------------------------------------------------------------------------------------------------------
class Burst:
    """one burst under rating: the registered crops of its frames and the anchors, the noise models, the judgements and
    the fit. Built by prepare(); the picks come from and go to the Manager's picks.csv"""

    def __init__(self, key, label, paths):
        self.key = key
        self.label = label
        self.paths = list(paths)
        self.names = [os.path.basename(p) for p in paths]
        self.state = 'preparing'
        self.progress = 'queued'
        self.why = ''
        self.lock = threading.RLock()
        self.mos = []  # per item: float32 mosaic block (CS + 2 PAD)^2, DN above black; anchors after the frames
        self.noise = []  # per item: (a, b)
        self.reg = []  # per item: (dy, dx) half px, 0, 0 for an anchor
        self.ok = []  # per frame: registered and content-checked
        self.mach = []  # per frame: machine reading against the reference, px, or None
        self.items = []  # item names: file names, then 'anchor:<D>'
        self.crop = ''
        self.why_reg = []  # per frame: the registration's correlation and score, for the log
        self.part = ''  # the part the crop is centred on: eye, head, zone, af (AF box) or centre
        self.ref = 0  # index of the reference frame
        self.sid = os.urandom(6).hex()  # the page's opaque id of the burst (the page never sees the key or a file name)
        self.fid = [os.urandom(3).hex() for _ in paths]  # the page's opaque ids of the frames (fit table)
        self.pix = []  # per item: the cached picture, uint8 (CS, CS, 3), sRGB, equalised and shrunk
        self.queue = []  # the pairs chosen ahead: dicts(token, i, j, rep, fut, t0); the first one is the pair shown
        self.rng = np.random.default_rng(zlib.crc32(key.encode()))
        self.meta = None
        self.comps = []  # (i, j, outcome, left item)
        self.done_stack = []  # indices into comps of the undoable picks (undo pops the last)
        self.pair_n = {}
        self.t = None
        self.n_picks = 0
        self.rev = 0
        self.ladder = ANCHOR_D  # the anchors' disc diameters of this burst, px (anchor_ladder(iso))
        self.legacy = {}  # item -> D (px) of the anchors of older pipeline versions (no picture, never paired, fitted)
        self.d0 = None  # the fitted blur of the base crop, dict(cur, legacy) (solve())
        self.gain = 1.0  # the burst's one exposure gain (build_cache)
        self.gate = []  # the content gate's tries: (part, bins with |z| >= GATE_Z above GATE_F, noise-aware sd reading)
        self.gate_how = ''  # which reading let the burst through: 'bins' or 'noise' (content_reading), or 'forced' (no detail measured at the window; prepare force=True)
        self.override = False  # the user went on after a failed calibration
        self.skipped = False  # the user skipped the burst after a failed calibration
        self.verdict = (
            None  # the burst's verdict row (dict of VERDICT_COLS) when the owner settled it with a verdict, else None
        )
        self.streak = 0  # judgements in a row that changed no frame's most likely grade
        self.last_grade = None
        self.motion = (
            set()
        )  # frames (indices) the user marked as motion: they stay in the fit, flagged in the table and the CSV
        self.hist = []  # per comp: (streak, last_grade) before it, for undo
        self.gone = set()  # frames (indices) skipped in the review (SKIP rows): out of the fit, Gap Pairs and the review; their judgements stay in comps but are ignored (live_comps)
        self.scored_gone = frozenset()  # the skipped frames the scores were computed without (Manager._score)
        self.regone = False  # a frame was skipped or unskipped since the last review (Re-review is offered)
        self.top = []  # frames (indices) of the top-frames round: every pair of them is judged directly, whatever the finishing rule says (set_top)
        self.scores = None  # the per-frame algorithm scores on the pair crop (pairscore.score_burst), or None
        self.score_state = 'none'  # 'none' (no RAW files to score, or not started), 'scoring', 'ready' or 'failed'
        self.score_progress = ''
        self.gap_on = (
            False  # the burst is rated by Gap Pairs (the pairs of the largest model gap, the model's side hidden)
        )
        self.gap_mode, self.gap_top, self.gap_cap = (
            GAP_MODE,
            GAP_TOP,
            GAP_CAP,
        )  # the set's Gap Pairs settings (gap_config)
        self.ask = None  # a re-judge burst: the pairs (i, j) asked, in the order the set lists them (open(ask=)); None for any other burst
        self.prereg = False  # the set is pre-registered (gap_config 'prereg'): rerate and the review's other sort bases are refused
        self.rank_cap_a = RANK_CAP_A  # Rank mode's cap factor (gap_config 'cap_a')
        self._rank_fit = None  # Rank mode's fit cache: (the live judgements it was made from, t, cov)
        self.pin = None  # a re-judge burst's pinned crop: dict(crop 'x,y,size', part, reused) (open(pin=)); reused: the crop the burst got is the pinned one
        self.gaplog = []  # per Gap Pairs judgement still in force: (index into comps, dict(i, j, pick, gap, choice, agree))
        self.rev_rows = 0  # review rows in force (after the last rerate)
        self.rev_extra = None  # the pairs still to ask next to the frames marked out of place in the review ((i, j) list), None outside that phase
        self.reviewed = False  # the review was answered (Enter or Esc) and no judgement came after it

    def set_ladder(self, ladder):
        """the anchors of the burst: items nf .. nf + len(ladder) - 1 with these disc diameters"""
        self.ladder = tuple(ladder)

    def set_top(self, frames):
        """the frames of the top-frames round (indices into the burst's frames; out of range or duplicate ones are dropped)"""
        self.top = sorted({int(k) for k in frames if 0 <= int(k) < self.nf})

    def is_top_pair(self, i, j):
        """whether both items are frames of the top-frames round"""
        return i != j and i in self.top and j in self.top

    def usable(self, k):
        """whether frame k takes part: registered and not skipped in the review -> bool"""
        return bool(self.ok[k]) and k not in self.gone

    def live_comps(self):
        """the judgements that count: comps without those that involve a skipped frame (the fit and the gap rules read this) -> list
        of (i, j, outcome, left item)"""
        g = self.gone
        return [c for c in self.comps if c[0] not in g and c[1] not in g] if g else list(self.comps)

    def live_gaplog(self):
        """gaplog without the entries of a skipped frame -> list"""
        g = self.gone
        return [(c, e) for c, e in self.gaplog if e['i'] not in g and e['j'] not in g] if g else list(self.gaplog)

    def range_done(self):
        """the range pairs among the judgements that count (rows before the role column was kept count as range pairs up to
        the GAP_RANGE of the mode) -> int"""
        lg = self.live_gaplog()
        if not any(e.get('role') for _c, e in lg):
            return min(len(lg), GAP_RANGE_VAL if self.gap_mode in VAL_MODES else GAP_RANGE)
        return sum(1 for _c, e in lg if e.get('role') == 'range')

    def top_pairs(self, held=()):
        """the pairs (i, j), i < j, of the top-frames round with no direct judgement yet (pair_n, an undo took its count back)
        and not in held (queued) -> list. Only registered frames count"""
        out = []
        for a, i in enumerate(self.top):
            for j in self.top[a + 1 :]:
                if self.usable(i) and self.usable(j) and not self.pair_n.get((i, j), 0) and (i, j) not in held:
                    out.append((i, j))
        return out

    def top_left(self):
        """(pairs of the round not yet judged, pairs of the round) -> (int, int)"""
        m = sum(1 for a, i in enumerate(self.top) for j in self.top[a + 1 :] if self.usable(i) and self.usable(j))
        return len(self.top_pairs()), m

    # -- Gap Pairs --------------------------------------------------------------------------------------------------
    def gap_scores(self, col='bl_rel'):
        """per frame the model's score on the pair crop, None for a frame that is not registered or has no reading -> list.
        col 'bl_rel' (default): Burst Octaves, the ordering model of Gap Pairs; 's_crop': the Fusion Score S on the crop. The
        Burst Octaves score is burst-relative (bandladder.burst_scores in pairscore.score_burst): its median and its pooled noise
        line come from every registered frame of the burst that has a reading, not from the answered frames"""
        if not self.scores:
            return [None] * self.nf
        fr = self.scores['frames']
        return [fr[k].get(col) if k < len(fr) and self.usable(k) else None for k in range(self.nf)]

    def gap_info(self, i, j, role=''):
        """the Gap Pairs record of the pair (i left, j right): dict(la, lb, gap) the Burst Octaves score of the left and of the
        right frame and the lead of the sharper one (None when a frame has no Burst Octaves score, as in a validation burst), fa,
        fb the Fusion Scores S, ga, gb the Green Detail scores (None for a missing one; recorded only in a validation set), role
        the pair's role ('range', 'sharp', 'decision' or 'review', stored in the note column) -> dict"""
        if (
            self.ask or self.rank
        ):  # a re-judge pair carries no score (Rank mode neither): blind while asked, blank in the row (the review reads the scores itself)
            return dict(la=None, lb=None, gap=None, fa=None, fb=None, ga=None, gb=None, role=role)
        bl, fu, gd = self.gap_scores(), self.gap_scores('s_crop'), self.gap_scores('gd_z')
        gap = None if bl[i] is None or bl[j] is None else abs(bl[i] - bl[j])
        return dict(la=bl[i], lb=bl[j], gap=gap, fa=fu[i], fb=fu[j], ga=gd[i], gb=gd[j], role=role)

    def gap_ready(self):
        """whether Gap Pairs can rate the burst: the scores are in, at least 3 frames have a Burst Octaves score (a validation
        burst: at least 3 frames have two of its three scorers' readings), and no judgement but Gap Pairs' is in force (a burst
        rated the classic way goes on that way). A re-judge burst (ask) and a Rank burst need no score: always ready"""
        if self.ask or self.rank:
            return True
        if self.score_state != 'ready' or len(self.live_comps()) != len(self.live_gaplog()):
            return False
        if self.gap_mode in VAL_MODES:
            return sum(v is not None for v in self.val_ranks()[0]) >= 3
        return sum(v is not None for v in self.gap_scores()) >= 3

    def gap_stats(self):
        """(judgements, agreements, disagreements, cannot-tell, agreements in a row at the end) of Gap Pairs so far"""
        ag = [e['agree'] for _c, e in self.live_gaplog()]
        run = 0
        for v in reversed(ag):
            if v != 1:
                break
            run += 1
        return len(ag), ag.count(1), ag.count(0), ag.count(None), run

    def gap_asked(self):
        """the Gap Pairs judgements in force that count against the cap: every one but the extra pairs of the review -> int"""
        return sum(1 for _c, e in self.live_gaplog() if e.get('role') != REVIEW)

    def gap_stop(self):
        """why Gap Pairs of this burst ends: 'cap' (the set's cap, GAP_CAP by default, judgements; the review's extra pairs do
        not count), 'out' (fewer than the cap, and no pair is left that no answer settles), else ''. A Rank burst: 'cap' (its
        cap of answers), 'rank' (rank_done: the order is settled or nothing is worth asking), else '' -> str"""
        if self.rank:
            if not self.rank_done():
                return ''
            return 'cap' if self.rank_answers() >= self.rank_cap() else 'rank'
        if self.gap_asked() >= self.gap_cap:
            return 'cap'
        return 'out' if self.gap_next() is None else ''

    def gap_known(self):
        """matrix [w, l]: frame w is known sharper than frame l, by a judgement or by transitivity (the closure of the
        strict judgements; a tie and a cannot-tell give no edge, so they break a chain) -> bool array (nf, nf)"""
        n = self.nf
        r = np.zeros((n, n), bool)
        for i, j, o, _l in self.live_comps():
            if i < n and j < n and o != 0.5:
                r[i, j] = o == 1.0
                r[j, i] = o == 0.0
        for k in range(n):
            r |= np.outer(r[:, k], r[k, :])
        return r

    def gap_sharp(self):
        """the sharp-end pairs by ordering rank (0 the sharpest), in the order they are asked: the pairs among the best
        gap_top frames (SHARP_PAIRS order: 1v2, 2v3, 1v3, 1v4, 2v4, 3v4, ...). With the default top (GAP_TOP) the rest of
        SHARP_PAIRS follows as the replacements of a pair the answers imply; a set with its own top asks only the pairs among
        its top frames -> list of (rank, rank)"""
        top = self.gap_top
        out = [p for p in SHARP_PAIRS if p[1] < top] + [
            (a, b) for b in range(1, top) for a in range(b) if (a, b) not in SHARP_PAIRS
        ]
        if top == GAP_TOP:
            out += [p for p in SHARP_PAIRS if p[1] >= top]
        return out

    def val_ranks(self):
        """the order of a validation burst (mode GAP_VAL or GAP_VAL2): per frame the mean of its ranks under the three scorers (VAL_COLS:
        Fusion Score S on the crop, Burst Octaves, Green Detail), each rank a share of its scorer's frames (0 the sharpest, 1 the
        least sharp; frames a scorer has no reading for are not ranked by it), None for a frame read by fewer than two
        scorers. Ties of a score go by frame index. -> (mean list, per-scorer list of dict(frame -> rank share))"""
        per = []
        for col in VAL_COLS:
            sc = self.gap_scores(col)
            ids = sorted((k for k in range(self.nf) if sc[k] is not None), key=lambda k: (-sc[k], k))
            m = len(ids)
            per.append({k: (r / (m - 1) if m > 1 else 0.0) for r, k in enumerate(ids)})
        mean = []
        for k in range(self.nf):
            v = [d[k] for d in per if k in d]
            mean.append(sum(v) / len(v) if len(v) >= 2 else None)
        return mean, per

    def gap_next_val(self):
        """the next pair of a validation burst (i, j, lead, role), i the frame with the better mean rank, lead the gap of the
        mean ranks; None when no pair is left. No scorer orders the pairs. The first GAP_RANGE_VAL judgements are range
        pairs: the best frame against the worst and against the median frame by the mean rank (val_ranks). The rest are
        decision pairs drawn from the union of each scorer's best GAP_DEC_TOP frames: the pairs the scorers disagree about
        most first (the fewer scorers on the minority side of the pair, the later: a 2 to 1 split before a unanimous pair),
        then the closest mean ranks. A pair is skipped when it has a judgement or the judgements imply it (gap_known); a
        range pair is then replaced by the pair of the next largest mean-rank gap, and with the union used up the decision
        pairs go on over all frames in the same order"""
        mean, per = self.val_ranks()
        ids = sorted((k for k in range(self.nf) if mean[k] is not None), key=lambda k: (mean[k], k))
        m = len(ids)
        if m < 2:
            return None
        known = self.gap_known()

        def free(i, j):
            return i != j and not known[i, j] and not known[j, i] and not self.pair_n.get((min(i, j), max(i, j)), 0)

        def ordered(i, j):
            return (i, j) if (mean[i], i) <= (mean[j], j) else (j, i)

        pairs = [ordered(i, j) for a, i in enumerate(ids) for j in ids[a + 1 :] if free(i, j)]
        if self.range_done() < GAP_RANGE_VAL:
            seeds = [ordered(ids[0], ids[-1]), ordered(ids[0], ids[m // 2])]
            rest = sorted(pairs, key=lambda p: mean[p[0]] - mean[p[1]])
            for i, j in seeds + rest:
                if free(i, j):
                    return i, j, mean[j] - mean[i], 'range'
            return None
        sc = [self.gap_scores(c) for c in VAL_COLS]

        def split(i, j):  # scorers on the minority side of the pair, 0 when unanimous
            pro = sum(1 for s in sc if s[i] is not None and s[j] is not None and s[i] > s[j])
            con = sum(1 for s in sc if s[i] is not None and s[j] is not None and s[i] < s[j])
            return min(pro, con)

        pool = {k for d in per for k in sorted(d, key=d.get)[:GAP_DEC_TOP] if mean[k] is not None}
        for cand in ([p for p in pairs if p[0] in pool and p[1] in pool], pairs):
            if cand:
                i, j = min(cand, key=lambda p: (-split(*p), mean[p[1]] - mean[p[0]], p))
                return i, j, mean[j] - mean[i], 'decision'
        return None

    def val_answers(self):
        """the answer in force of every judged pair of a GAP_VAL2 burst: the last judgement of the pair wins, a repeat that flips
        gives the flipped answer, a cannot-tell as the last answer leaves the pair unsettled -> dict (min(i, j), max(i, j)) ->
        (i left, j right, outcome 1.0 / 0.5 / 0.0 for the left frame)"""
        last = {}
        for i, j, o, _l in self.live_comps():
            last[(min(i, j), max(i, j))] = (i, j, o)
        return last

    def val_known(self, last=None):
        """matrix [w, l]: frame w is known sharper than frame l by the answers in force (val_answers) or by transitivity ->
        bool array (nf, nf). Like gap_known, but a pair whose last answer is a cannot-tell has no edge, even if an earlier answer
        of it had one"""
        n = self.nf
        r = np.zeros((n, n), bool)
        for i, j, o in (self.val_answers() if last is None else last).values():
            if o == 1.0:
                r[i, j] = True
            elif o == 0.0:
                r[j, i] = True
        for k in range(n):
            r |= np.outer(r[:, k], r[k, :])
        return r

    def val_order(self):
        """the owner's current order of a GAP_VAL2 burst: the scorers' mean-rank order (val_ranks mapped to strengths 0 ..
        -VAL_PRIOR_SPAN) moved only as far as the answers in force (val_answers, decided ones) demand. A winner that stands
        below its loser is pulled up and the loser pushed down, half the gap each plus VAL_MARGIN, in repeated passes until
        every answer holds (a loop of answers is cut after 100 passes); an answer that agrees with the scorers moves nothing, so
        a frame that lost to a better-ranked one does not fall below frames nobody compared, and a lone contrary answer
        outweighs the scorers. Without an answer the order is the scorers' mean rank. Frames read by fewer than two scorers are
        not in it. -> (frames sharpest first, dict frame -> strength)"""
        mean, _per = self.val_ranks()
        ids = [k for k in range(self.nf) if mean[k] is not None]
        if not ids:
            return [], {}
        mr = np.array([mean[k] for k in ids])
        t = -VAL_PRIOR_SPAN * (mr - mr.min()) / ((mr.max() - mr.min()) or 1.0)
        pos = {k: r for r, k in enumerate(ids)}
        win = []
        for i, j, o in self.val_answers().values():
            if i in pos and j in pos and o != 0.5:
                win.append((pos[i], pos[j]) if o == 1.0 else (pos[j], pos[i]))
        eps = VAL_MARGIN * VAL_PRIOR_SPAN
        for _ in range(100):
            moved = False
            for w, l in win:
                if t[w] < t[l] + eps:
                    h = (t[l] + eps - t[w]) / 2
                    t[w] += h
                    t[l] -= h
                    moved = True
            if not moved:
                break
        st = {k: float(t[pos[k]]) for k in ids}
        return sorted(ids, key=lambda k: (-st[k], mean[k], k)), st

    def gap_next_val2(self):
        """the next pair of a GAP_VAL2 validation burst (i, j, lead, role), i the frame with the better mean rank (the repeat:
        the left frame of the pair as it is to be shown), lead the gap of the mean ranks; None when nothing is left. No scorer
        orders the pairs. 1. The first GAP_RANGE_VAL judgements are range pairs, chosen as in gap_next_val (best against worst,
        best against the median by the mean rank; a settled one is replaced by the pair of the next largest gap). 2. Then the
        owner's top GAP_SETTLE frames (val_order, recomputed after every answer, so a changed top is followed): of the pairs
        among them the first that has no judgement and that no answer implies (val_known), the neighbours in the owner's order
        first, role GAP_TOPROLE. A cannot-tell is a judgement and leaves the pair unsettled; it is not asked again. 3. Then, once,
        one pair among the top that has a decided answer, the one the fit separates least, with the sides swapped against its
        last asking, role GAP_REPEAT. Then None"""
        mean, _per = self.val_ranks()
        ids = sorted((k for k in range(self.nf) if mean[k] is not None), key=lambda k: (mean[k], k))
        m = len(ids)
        if m < 2:
            return None
        last = self.val_answers()
        known = self.val_known(last)

        def free(i, j):
            return i != j and not known[i, j] and not known[j, i] and not self.pair_n.get((min(i, j), max(i, j)), 0)

        def ordered(i, j):
            return (i, j) if (mean[i], i) <= (mean[j], j) else (j, i)

        if self.range_done() < GAP_RANGE_VAL:
            pairs = [ordered(i, j) for a, i in enumerate(ids) for j in ids[a + 1 :] if free(i, j)]
            seeds = [ordered(ids[0], ids[-1]), ordered(ids[0], ids[m // 2])]
            for i, j in seeds + sorted(pairs, key=lambda p: mean[p[0]] - mean[p[1]]):
                if free(i, j):
                    return i, j, mean[j] - mean[i], 'range'
            return None
        order, st = self.val_order()
        top = order[:GAP_SETTLE]
        ranks = [(a, b) for b in range(1, len(top)) for a in range(b)]
        ranks.sort(key=lambda p: (p[1] - p[0], p))  # the neighbours (0, 1) and (1, 2) before (0, 2)
        for a, b in ranks:
            i, j = top[a], top[b]
            if free(i, j):
                i, j = ordered(i, j)
                return i, j, mean[j] - mean[i], GAP_TOPROLE
        if any(e.get('role') == GAP_REPEAT for _c, e in self.live_gaplog()):
            return None
        cand = [
            last[(min(i, j), max(i, j))]
            for a, i in enumerate(top)
            for j in top[a + 1 :]
            if (min(i, j), max(i, j)) in last and last[(min(i, j), max(i, j))][2] != 0.5
        ]
        if not cand:
            return None
        i, j, _o = min(cand, key=lambda c: (abs(st[c[0]] - st[c[1]]), min(c[0], c[1]), max(c[0], c[1])))
        return j, i, abs(mean[j] - mean[i]), GAP_REPEAT  # the frame that was on the right is now on the left

    def gap_next(self):
        """the next pair of Gap Pairs (i, j, gap, role), i the frame the model scores sharper, gap its score lead, role
        'range' or 'sharp'; None when no pair is left. A validation burst takes gap_next_val (mode GAP_VAL) or gap_next_val2 (GAP_VAL2) instead. The frames
        are ordered by the Burst Octaves score (gap_scores). The first GAP_RANGE judgements are the range pairs, which check the
        whole order: best against worst, best against the median, median against worst, each replaced by the pair of the next
        largest gap when it is settled. The rest are the sharp-end pairs, which decide the keeper, taken from gap_sharp (rank
        pairs, rank 1 the sharpest; the pairs among the best gap_top frames). A pair is skipped when it has a judgement or the
        judgements imply it (gap_known); with the list used up, the pair of the largest gap left is asked (not in a set with its
        own top). A re-judge burst (ask) takes the first pair of its list with no judgement whose frames are both in use, in the
        listed order, with no score, role GAP_ASK; answers do not settle a listed pair (no transitivity)"""
        if self.ask:
            for i, j in self.ask:
                if self.usable(i) and self.usable(j) and not self.pair_n.get((min(i, j), max(i, j)), 0):
                    return i, j, None, GAP_ASK
            return None
        if self.gap_mode == GAP_VAL2:
            return self.gap_next_val2()
        if self.gap_mode == GAP_VAL:
            return self.gap_next_val()
        lg = self.gap_scores()
        ids = sorted((k for k in range(self.nf) if lg[k] is not None), key=lambda k: -lg[k])
        m = len(ids)
        if m < 2:
            return None
        known = self.gap_known()

        def free(i, j):
            return i != j and not known[i, j] and not known[j, i] and not self.pair_n.get((min(i, j), max(i, j)), 0)

        rest = sorted(((i, j) for a, i in enumerate(ids) for j in ids[a + 1 :]), key=lambda p: lg[p[1]] - lg[p[0]])
        rest = [(i, j) for i, j in rest if free(i, j)]
        if self.range_done() < GAP_RANGE:
            seeds = [(ids[0], ids[-1]), (ids[0], ids[m // 2]), (ids[m // 2], ids[-1])]
            for i, j in seeds + rest:
                if free(i, j):
                    return i, j, lg[i] - lg[j], 'range'
            return None
        for a, b in self.gap_sharp():
            if b < m and free(ids[a], ids[b]):
                i, j = ids[a], ids[b]
                return i, j, lg[i] - lg[j], 'sharp'
        if rest and self.gap_top == GAP_TOP:
            i, j = rest[0]
            return i, j, lg[i] - lg[j], 'sharp'
        return None

    # -- Rank mode ---------------------------------------------------------------------------------------------------
    def rank_ids(self):
        """the frames Rank mode ranks: registered and not skipped, in capture order -> list of frame indices"""
        return [k for k in range(self.nf) if self.usable(k)]

    def rank_cap(self):
        """the most answers a Rank burst takes (listed and review pairs not counted): max(n, ceil(RANK_CAP_A n log2 n)) for the n
        frames ranked -> int"""
        n = len(self.rank_ids())
        return max(n, int(math.ceil(self.rank_cap_a * n * math.log2(max(n, 2)))))

    def rank_answers(self):
        """the answers in force that count against the cap: the spanning-path and the information-gain pairs -> int"""
        return sum(1 for _c, e in self.live_gaplog() if e.get('role') in (RANK_COVER, RANK_EIG))

    def rank_cover(self):
        """Rank mode's spanning path over the frames ranked: a shuffle of all the frames seeded from crc32(key + ':rank') (so the
        same burst gives the same path in every session and after a reopen, whatever model scores exist; a random order, never a
        model's), the unusable frames dropped, frame k against frame k + 1 -> list of (i, j), n - 1 pairs"""
        perm = np.random.default_rng(zlib.crc32((self.key + ':rank').encode())).permutation(self.nf)
        ids = [int(k) for k in perm if self.usable(int(k))]
        return [(ids[k], ids[k + 1]) for k in range(len(ids) - 1)]

    def rank_fit(self):
        """Rank mode's fit: the Davidson posterior (RANK_NU, N(0, PRIOR_SD^2) prior, Laplace) over the frames from the
        judgements in force between two frames (live_comps), by fit_bt_vec; cached until a judgement is added, dropped or
        changed (the cache key is the judgements themselves, so an undo then another answer cannot return a stale fit)
        -> (t, cov): strengths (nf,) and covariance (nf, nf)"""
        comps = tuple((i, j, o) for i, j, o, _l in self.live_comps() if i < self.nf and j < self.nf)
        if self._rank_fit is None or self._rank_fit[0] != comps:
            t, cov = fit_bt_vec(self.nf, list(comps), RANK_NU)
            self._rank_fit = (comps, t, cov)
        return self._rank_fit[1], self._rank_fit[2]

    def rank_cover_todo(self, held=()):
        """the pairs of the spanning path Rank mode still asks: usable frames, no judgement, not in held (queued: they count as
        asked), and not implied. A path pair is left out when the fit already puts it one way with P_IMPLY or more AND both of
        its frames are in an answered (or held) pair, so every frame stays in at least one asked pair
        -> list of (i, j) in path order"""
        t, cov = self.rank_fit()
        P = p_order(t, cov)
        used = {(min(i, j), max(i, j)) for i, j in held}
        inn = {k for i, j, _o, _l in self.live_comps() for k in (i, j)} | {k for pr in held for k in pr}
        out = []
        for i, j in self.rank_cover():
            k = (min(i, j), max(i, j))
            if not (self.usable(i) and self.usable(j)) or self.pair_n.get(k, 0) or k in used:
                continue
            if i in inn and j in inn and max(P[i, j], P[j, i]) >= P_IMPLY:
                continue
            out.append((i, j))
        return out

    def rank_cands(self, held=()):
        """the pairs Rank mode may ask with the expected information gain of each: both frames ranked, no judgement yet (pair_n),
        not in held (queued: they count as asked) and not implied (the fit puts one way with probability P_IMPLY or more)
        -> list of (eig, i, j), i < j"""
        t, cov = self.rank_fit()
        E, P = eig_pairs(t, cov), p_order(t, cov)
        used = {(min(i, j), max(i, j)) for i, j in held}
        ids = self.rank_ids()
        return [
            (float(E[i, j]), i, j)
            for a, i in enumerate(ids)
            for j in ids[a + 1 :]
            if not self.pair_n.get((i, j), 0) and (i, j) not in used and max(P[i, j], P[j, i]) < P_IMPLY
        ]

    def rank_order(self):
        """the frames ranked, sharpest first (posterior mean strength, ties by frame index), with the posterior probability that
        each frame is sharper than the next one -> (list of frames, list of P, one fewer)"""
        t, cov = self.rank_fit()
        o = sorted(self.rank_ids(), key=lambda k: (-t[k], k))
        P = p_order(t, cov)
        return o, [float(P[o[k], o[k + 1]]) for k in range(len(o) - 1)]

    def rank_settled(self):
        """every adjacent pair of the current order has the posterior P_RESOLVED or more, or was answered directly -> bool"""
        o, p = self.rank_order()
        return all(
            p[k] >= P_RESOLVED or self.pair_n.get((min(o[k], o[k + 1]), max(o[k], o[k + 1])), 0) for k in range(len(p))
        )

    def rank_ties(self):
        """the tied groups of the order for the review: adjacent frames of the order that the owner could not separate (an adjacent
        pair is linked when the posterior P is under P_RESOLVED and no direct answer exists, or when every direct answer was a
        cannot-tell) -> (frames in order, group number per frame, from 0; a frame alone in its group is not tied)"""
        o, p = self.rank_order()
        ans = {}
        for i, j, out, _l in self.live_comps():
            ans.setdefault((min(i, j), max(i, j)), []).append(out)
        grp, g = [0] * len(o), 0
        for k in range(1, len(o)):
            a = ans.get((min(o[k - 1], o[k]), max(o[k - 1], o[k])))
            link = all(x == 0.5 for x in a) if a else p[k - 1] < P_RESOLVED
            g += 0 if link else 1
            grp[k] = g
        return o, grp

    def rank_listed_left(self):
        """(listed pairs of the set not yet judged, listed pairs of the set whose frames are ranked) -> (int, int)"""
        ps = [(min(i, j), max(i, j)) for i, j in (self.ask or ()) if self.usable(i) and self.usable(j)]
        return sum(1 for k in ps if not self.pair_n.get(k, 0)), len(ps)

    def rank_next(self, held=()):
        """the next pair of Rank mode (i, j, role), None when nothing is to be asked. held: the pairs (i, j) already queued: they
        count as asked. In this order: 1. the first pair the set lists (ask) with no judgement, role GAP_ASK; 2. the first pair of
        the spanning path (rank_cover_todo: no judgement, not implied while both frames are covered), role RANK_COVER; 3. the pair of the largest expected information gain
        (rank_cands, ties by (i, j)), role RANK_EIG, unless the answers (and the held pairs) reached the cap, the order is
        settled (rank_settled, only with nothing held) or no pair has EIG_MIN. A listed pair is asked even when the answers imply it"""
        used = {(min(i, j), max(i, j)) for i, j in held}
        for i, j in self.ask or ():
            k = (min(i, j), max(i, j))
            if self.usable(i) and self.usable(j) and not self.pair_n.get(k, 0) and k not in used:
                return i, j, GAP_ASK
        todo = self.rank_cover_todo(held)
        if todo:
            return todo[0][0], todo[0][1], RANK_COVER
        listed = {(min(i, j), max(i, j)) for i, j in (self.ask or ())}
        if self.rank_answers() + len(used - listed) >= self.rank_cap() or (not used and self.rank_settled()):
            return None
        c = self.rank_cands(held)
        if not c:
            return None
        e, i, j = min(c, key=lambda x: (-round(x[0], 12), x[1], x[2]))
        return (i, j, RANK_EIG) if e >= EIG_MIN else None

    def rank_done(self):
        """the burst is finished: the listed pairs and the path are judged, and (the order is settled, or no pair has EIG_MIN, or
        the answers are at the cap); fewer than two frames ranked is finished -> bool"""
        if len(self.rank_ids()) < 2:
            return True
        if self.rank_listed_left()[0] or self.rank_cover_todo():
            return False
        if self.rank_answers() >= self.rank_cap() or self.rank_settled():
            return True
        c = self.rank_cands()
        return not c or max(c)[0] < EIG_MIN

    def rank_review_pairs(self, flagged, order=None):
        """the extra pairs for the frames marked out of place in a Rank burst's review: per marked frame (in the order shown) the
        RANK_REVIEW_PAIRS pairs of the largest expected information gain (EIG_MIN or more) among the pairs that involve it, with
        no judgement and not implied -> list of (other frame, marked frame)"""
        t, cov = self.rank_fit()
        E, P = eig_pairs(t, cov), p_order(t, cov)
        pos = {k: r for r, k in enumerate(order or [])}
        out, seen = [], set()
        for f in sorted((k for k in flagged if self.usable(k)), key=lambda k: (pos.get(k, 1e9), k)):
            c = sorted(
                (-round(float(E[f, g]), 12), g)
                for g in self.rank_ids()
                if g != f
                and not self.pair_n.get((min(f, g), max(f, g)), 0)
                and (min(f, g), max(f, g)) not in seen
                and max(P[f, g], P[g, f]) < P_IMPLY
                and E[f, g] >= EIG_MIN
            )
            for _e, g in c[:RANK_REVIEW_PAIRS]:
                seen.add((min(f, g), max(f, g)))
                out.append((g, f))
        return out

    def rank_view(self):
        """the progress of a Rank burst for the page: dict(seen (frames in at least one answer), n (frames ranked), answers (the
        ones that count against the cap), given (every answer in force: listed, path, information-gain and review pairs),
        review (the review pairs among them), cap, done (rank_done), listed ([judged, listed] pairs of the set, [0, 0] without
        a list)) -> dict"""
        inn = {k for i, j, _o, _l in self.live_comps() for k in (i, j) if k < self.nf}
        left, tot = self.rank_listed_left()
        return dict(
            seen=len(inn & set(self.rank_ids())),
            n=len(self.rank_ids()),
            answers=self.rank_answers(),
            given=len(self.live_comps()),
            review=sum(1 for _c, e in self.live_gaplog() if e.get('role') == REVIEW),
            cap=self.rank_cap(),
            done=self.rank_done(),
            listed=[tot - left, tot],
        )

    def review_table(self):
        """what the review shows per frame: dict(ok, key, placed, you, bl, fu, bls, fus, px, pm, n, scale, mid) over the burst's
        frames. ok: the frame is registered (has a crop). key: the strength your fit gives it (minus log2 of the blur diameter
        when the anchors fix the scale, else the Bradley-Terry strength), None when the frame is not placed (no judgement, or its
        se is still PLACE_SE of PRIOR_SD or more). you, bl, fu: the frame's rank, 1 = sharpest, under your fit, Burst Octaves and
        the Fusion Score (None without a score; ranks run over every registered frame, not only the shown ones). bls, fus: the
        two scores. px, pm: the blur in px and half its 95 % band (None while the scale is not fixed or the frame is not
        placed). n: the judgements of the frame. scale: whether the anchors fix the px scale -> dict"""
        if self.rank:  # Rank mode: the strengths of its own fit (RANK_NU), no anchors, so no blur scale
            t, cov = self.rank_fit()
            sol = dict(t=t, cov=cov, ok_scale=False)
        else:
            sol = self.solve()
        cnt = self.counts()
        nf = self.nf
        t = sol['t'][:nf]
        sd = np.sqrt(np.diag(sol['cov'])[:nf])
        scale = bool(sol['ok_scale'])
        bls, fus = self.gap_scores(), self.gap_scores('s_crop')
        key, px, lo, hi = [None] * nf, [None] * nf, [None] * nf, [None] * nf

        def lim(v):
            return 2.0 ** max(-60.0, min(60.0, v))

        for k in range(nf):
            if not self.usable(k) or cnt[k] == 0 or sd[k] >= PLACE_SE * PRIOR_SD:
                continue
            if scale:
                u, se = float(sol['u'][k]), float(sol['se'][k])
                key[k] = -u
                px[k], lo[k], hi[k] = (
                    lim(u),
                    lim(u - 1.96 * se),
                    lim(u + 1.96 * se),
                )  # a 95 % range, multiplicative: the fit is in log2 px
            else:
                key[k] = float(t[k])

        def rank(vals):
            have = [vals[k] for k in range(nf) if vals[k] is not None]
            return {
                k: 1 + sum(1 for v in have if v > vals[k]) for k in range(nf) if vals[k] is not None
            }  # competition rank: equal scores share one

        ry, rb, rf = rank(key), rank(bls), rank(fus)
        return dict(
            ok=[self.usable(k) for k in range(nf)],
            gone=[k in self.gone for k in range(nf)],
            key=key,
            placed=[k in ry for k in range(nf)],
            you=[ry.get(k) for k in range(nf)],
            bl=[rb.get(k) for k in range(nf)],
            fu=[rf.get(k) for k in range(nf)],
            bls=bls,
            fus=fus,
            px=px,
            lo=lo,
            hi=hi,
            n=[int(cnt[k]) for k in range(nf)],
            scale=scale,
        )

    def review_order(self, by='you', tab=None):
        """the registered frames (indices) in the order of the sort basis by ('you', 'bl' or 'fu'), sharpest first: the frames
        the basis has no rank for follow, in your order (placed frames, then Burst Octaves, then Fusion Score, then capture
        order) -> list"""
        if self.rank and by == 'you':  # Rank mode: the order of the fit's posterior means
            return self.rank_order()[0]
        tab = tab or self.review_table()
        nf = self.nf

        def tail(k):
            return (
                tab['you'][k] if tab['you'][k] is not None else 1e9,
                tab['bl'][k] if tab['bl'][k] is not None else 1e9,
                tab['fu'][k] if tab['fu'][k] is not None else 1e9,
                k,
            )

        ks = [k for k in range(nf) if tab['ok'][k]]
        if by == 'you':
            return sorted(ks, key=tail)
        r = tab[by]
        return sorted(ks, key=lambda k: (r[k] if r[k] is not None else 1e9,) + tail(k))

    def review_shown(self, by='you', tab=None):
        """the frames the review shows (indices) in the order of the basis by: every registered frame, or for a burst of more
        than REVIEW_MAX an even sample of your order (the first and the last included) -> list"""
        tab = tab or self.review_table()
        prim = self.review_order('you', tab)
        if len(prim) > REVIEW_MAX:
            sel = {prim[i] for i in np.linspace(0, len(prim) - 1, REVIEW_MAX).round().astype(int).tolist()}
        else:
            sel = set(prim)
        return [k for k in self.review_order(by, tab) if k in sel]

    def review_pairs(self, flagged, order=None):
        """the extra pairs for the frames marked out of place in the review: each marked frame against the frame one
        place above and the frame one place below it in the order shown (order, a list of frame indices; Burst Octaves order
        by default; the marked frames in that order), a pair skipped when it has a judgement or the judgements imply it
        (gap_known) -> list of (neighbour, marked frame). A Rank burst: rank_review_pairs"""
        if self.rank:
            return self.rank_review_pairs(flagged, order)
        if order is None:
            lg = self.gap_scores()
            order = sorted((k for k in range(self.nf) if lg[k] is not None), key=lambda k: -lg[k])
        pos = {k: r for r, k in enumerate(order)}
        known = self.gap_known()
        bl = self.gap_scores()
        out, seen = [], set()
        for f in sorted((k for k in flagged if k in pos), key=pos.get):
            for r in (pos[f] - 1, pos[f] + 1):
                if not 0 <= r < len(order):
                    continue
                g = order[r]
                key = (min(f, g), max(f, g))
                if key in seen or known[f, g] or known[g, f] or self.pair_n.get(key, 0):
                    continue
                if self.gap_on and (bl[f] is None or bl[g] is None):  # a Gap Pairs row records both scores
                    continue
                seen.add(key)
                out.append((g, f))
        return out

    def gap_view(self):
        """the Gap Pairs part of the status: state and progress of the scores, available, on, the counts (agree, disagree, tie: left out while a Gap Pairs burst has a pair to answer), the stop reason,
        the number of judgements the burst gets (est, the set's cap) -> dict"""
        n, ag, dis, tie, run = self.gap_stats()
        out = dict(
            state=self.score_state,
            progress=self.score_progress,
            available=self.gap_ready(),
            on=self.gap_on,
            n=n,
            cap=self.gap_cap,
            rated=len(self.live_comps()) > len(self.live_gaplog()),
            ask=bool(self.ask),
            settle=GAP_SETTLE if self.gap_mode == GAP_VAL2 else 0,
            rank=self.rank,
        )
        if self.rank:
            out['cap'] = self.rank_cap()
        if not (
            self.gap_on and (self.pending is not None or self.rank)
        ):  # while pairs are asked no agreement shows: it would give the verdict of the last answer; Rank mode has no model to agree with
            out.update(agree=ag, disagree=dis, tie=tie)
        if self.gap_on:
            out.update(
                stop=self.gap_stop(),
                est=self.rank_cap() if self.rank else self.gap_cap,
                extra=self.rev_extra is not None and not self.reviewed,
                reviewed=self.reviewed,
            )
        return out

    @property
    def pending(self):
        """the pair shown (the head of the queue), or None"""
        return self.queue[0] if self.queue else None

    @property
    def rank(self):
        """whether the burst is ranked in Rank mode"""
        return self.gap_mode == RANK_MODE

    @property
    def nf(self):
        return len(self.names)

    @property
    def n(self):
        return len(self.items)

    @property
    def n_cur(self):
        """the items that have a picture: the frames and the burst's own anchors"""
        return self.nf + len(self.ladder)

    @property
    def anchors(self):
        """the burst's own anchors: item -> disc diameter D, px"""
        return {self.nf + k: float(d) for k, d in enumerate(self.ladder)}

    def counts(self):
        c = np.zeros(self.n, int)
        for i, j, _o, _l in self.live_comps():
            c[i] += 1
            c[j] += 1
        return c

    def solve(self):
        """the fit of the judgements so far: dict(t, cov, c0, c1, cc, d0, u, se, ok_scale); u, se: per frame log2 D (the
        frame's own total blur diameter, with D0 fitted: a frame as sharp as the base reads D0) and its se, None when the
        anchors do not fix the scale (c1 <= 0.3 or too few anchor judgements)"""
        out = dict(t=np.zeros(self.n), cov=np.eye(self.n) * PRIOR_SD**2, ok_scale=False, u=None, se=None)
        comps = self.live_comps()
        if not comps:
            return out
        t, cov = fit_bt(self.n, [(i, j, o) for i, j, o, _l in comps])
        out.update(t=t, cov=cov)
        c = self.counts()
        pts = [(i, d, False) for i, d in self.anchors.items() if c[i] > 0]
        pts += [(i, d, True) for i, d in self.legacy.items() if c[i] > 0]
        if len(pts) >= 3:
            fits = anchor_scale_d0(t, cov, pts, self.ref if self.ref < self.nf and self.usable(self.ref) else None)
            wt = np.array([f['w'] for f in fits])
            c0, c1 = (float(np.sum(wt * [f[k] for f in fits])) for k in ('c0', 'c1'))
            d0 = dict(
                cur=float(np.exp(np.sum(wt * np.log([f['d0'] for f in fits])))),
                legacy=float(np.exp(np.sum(wt * np.log([f['d0l'] for f in fits])))) if self.legacy else None,
            )
            out.update(c0=c0, c1=c1, d0=d0)
            if c1 > 0.3:
                # the mixture over D0: its mean, and its variance with the spread between the fits (D0's uncertainty)
                us, ses = zip(
                    *(log2d_of(t[: self.nf], cov[: self.nf, : self.nf], f['c0'], f['c1'], f['cc']) for f in fits)
                )
                us, ses = np.array(us), np.array(ses)
                u = wt @ us
                se = np.sqrt(np.maximum(wt @ (ses**2 + us**2) - u**2, 0))
                out.update(u=u, se=se, ok_scale=True)
        return out

    def frame_done(self, i, cnt, sol):
        """a frame is finished at BUDGET judgements, or (K_MIN judgements and the scale fixed) when one grade has a posterior
        of STOP_P (under STOP_LIMITS) or the se of its log2 D is at most SE_STOP"""
        if cnt[i] >= BUDGET:
            return True
        if cnt[i] < K_MIN or not sol['ok_scale']:
            return False
        return max(grade_probs(sol['u'][i], sol['se'][i], STOP_LIMITS)) >= STOP_P or sol['se'][i] <= SE_STOP

    def grades(self, sol):
        """the most likely grade of every frame under the fit, by the stop limits (-1: no px yet) -> tuple"""
        if not sol['ok_scale']:
            return tuple([-1] * self.nf)
        return tuple(
            int(np.argmax(grade_probs(sol['u'][i], sol['se'][i], STOP_LIMITS))) if self.usable(i) else -1
            for i in range(self.nf)
        )

    def note_grades(self, top=False):
        """update the burst-stop streak after a judgement was added: judgements in a row that left every frame's most
        likely grade as it was (the streak only counts while the scale is fixed). top: a judgement of the top-frames round,
        which leaves the streak as it was (the round is a separate measurement: a finished burst is finished again when it
        ends), the grades are noted"""
        self.hist.append((self.streak, self.last_grade))
        sol = self.solve()
        g = self.grades(sol)
        if not top:
            self.streak = self.streak + 1 if sol['ok_scale'] and g == self.last_grade else 0
        self.last_grade = g

    def forget_grades(self):
        """undo of note_grades for the judgement just dropped"""
        if self.hist:
            self.streak, self.last_grade = self.hist.pop()

    def calib_state(self):
        """the calibration of the burst: the base crop against the anchors CALIB_D, CALIB_REP times each. -> 'pending' (fewer
        judged than planned), 'pass' (the base won at least CALIB_WINS), 'fail' or 'skipped'. A tie is not a win"""
        if self.skipped:
            return 'skipped'
        ids = {self.nf + self.ladder.index(d) for d in CALIB_D}
        n = wins = 0
        for i, j, o, _l in self.comps:
            if i == self.ref and j in ids:
                n += 1
                wins += o == 1.0
            elif j == self.ref and i in ids:
                n += 1
                wins += o == 0.0
        if n < CALIB_REP * len(CALIB_D):
            return 'pending'
        return 'pass' if wins >= CALIB_WINS else 'fail'

    def burst_done(self):
        """no more pairs: skipped, calibration failed and not overridden, or STREAK_STOP judgements changed no grade"""
        cal = self.calib_state()
        return cal == 'skipped' or (cal == 'fail' and not self.override) or self.streak >= STREAK_STOP

    def next_pair(self, rng, held=()):
        """the next pair (i, j). First the calibration pairs (the base against the anchors CALIB_D, CALIB_REP times each).
        Then by expected information p (1 - p) of the current fit; None when every frame is finished or the burst is
        (burst_done()). One judgement per pair (MAX_PAIR); 5 % of the draws repeat an earlier pair (up to REPEAT_MAX); 20 %
        of the pairs hold an anchor; a pair of two items that both have K_MIN judgements is skipped when the fit puts
        them under GAP_MIN logit apart (it would be a tie or a coin toss). Before all of that, the pairs of the top-frames
        round (set_top) that have no direct judgement yet, in random order, a finished burst included. held: the pairs (i, j) already queued: they
        count as judged, and a pair sharing an item with them is weighted down (0.6 per shared item) so that the queue
        spreads over the frames"""
        used = {}
        inq = {}
        for i, j in held:
            k = (min(i, j), max(i, j))
            used[k] = used.get(k, 0) + 1
            inq[i] = inq.get(i, 0) + 1
            inq[j] = inq.get(j, 0) + 1
        top = self.top_pairs(set((min(i, j), max(i, j)) for i, j in held))
        if top:  # the top-frames round comes first, before the calibration and whatever the finishing rule says
            return top[int(rng.integers(len(top)))]
        cal = self.calib_state()
        if cal == 'pending':
            for d in CALIB_D:
                a = self.nf + self.ladder.index(d)
                k = (min(self.ref, a), max(self.ref, a))
                if self.pair_n.get(k, 0) + used.get(k, 0) < CALIB_REP:
                    return k
            return None
        if self.burst_done():
            return None
        sol = self.solve()
        cnt = self.counts()
        live = [i for i in range(self.nf) if self.usable(i) and not self.frame_done(i, cnt, sol)]
        if not live:
            return None
        if self.comps and rng.random() < REPEAT_SHARE:
            cand = [
                (i, j)
                for i, j, _o, _l in self.live_comps()
                if i < self.n_cur
                and j < self.n_cur
                and self.pair_n.get((min(i, j), max(i, j)), 0) + used.get((min(i, j), max(i, j)), 0) < REPEAT_MAX
                and (i in live or j in live)
            ]
            if cand:
                return cand[int(rng.integers(len(cand)))]
        anchors = self.anchors
        seed = np.array(
            [-SLOPE * math.log2(max(m, 0.7)) if m is not None else 0.0 for m in self.mach]
            + [-SLOPE * math.log2(math.hypot(d, 1.0)) for d in anchors.values()]
            + [0.0] * (self.n - self.n_cur)
        )
        t = np.where(cnt >= 2, sol['t'], seed)
        want_anchor = rng.random() < ANCHOR_SHARE
        need = [i for i in live if cnt[i] < K_MIN]
        cand = []
        for i in range(self.n_cur):
            if (i < self.nf and not self.usable(i)) or (i >= self.nf and i not in anchors):
                continue
            for j in range(i + 1, self.n_cur):
                if (j < self.nf and not self.usable(j)) or (i in anchors and j in anchors):
                    continue
                if i not in live and j not in live:
                    continue
                if self.pair_n.get((i, j), 0) + used.get((i, j), 0) >= MAX_PAIR:
                    continue
                if cnt[i] >= K_MIN and cnt[j] >= K_MIN and abs(t[i] - t[j]) < GAP_MIN:
                    continue
                p = 1 / (1 + math.exp(-(t[i] - t[j])))
                info = p * (1 - p) * 0.6 ** (inq.get(i, 0) + inq.get(j, 0))
                if need and i not in need and j not in need:
                    info *= 0.3
                cand.append((info + 1e-3 * rng.random(), i, j, i in anchors or j in anchors))
        if want_anchor and any(c[3] for c in cand):
            cand = [c for c in cand if c[3]]
        if not cand:
            return None
        cand.sort(reverse=True)
        return cand[0][1], cand[0][2]

    # -- rendering ---------------------------------------------------------------------------------------------------
    def develop(self, mos, gain=1.0):
        """a mosaic block (DN above black, equalised and shrunk) -> linear sRGB float32 (3, CS, CS), the RAW view's maths
        (field/rawrender.py): per-colour white balance and 1 / (white - mean black), the burst's exposure gain (the same
        for every item) in front of the highlight clip to 1.0 (so the highlights clip properly, before the demosaic),
        Malvar-He-Cutler, the camera matrix, a clamp to 0..1"""
        from field import rawcrop

        m = self.meta
        cfa = m['cfa']
        g = m['wb'][cfa] / (m['white'] - float(np.mean(m['black'])))
        w = np.minimum(np.maximum(mos, 0) * (g * gain).astype(np.float32), 1.0)
        r, gg, b = rawcrop._demosaic(w, cfa)
        return np.clip(np.einsum('ij,jhw->ihw', m['rgb_cam'], np.stack([r, gg, b])), 0.0, 1.0)

    def tone(self, lin, chroma):
        """linear sRGB (3, CS, CS) -> uint8 (CS, CS, 3) through the RAW view's one fixed tone LUT (rawrender.lut(): gain
        EXPOSURE_K, highlight shoulder, sRGB gamma), the same for every item; chroma: the View Pass chroma step on the
        result (guided filter of Cb, Cr on Y)"""
        from field import rawcrop, rawrender, viewpass

        t = rawrender.lut()
        rgb = np.ascontiguousarray(t[np.rint(lin * (rawrender.LUT_N - 1)).astype(np.intp)].transpose(1, 2, 0))
        if chroma:
            viewpass.apply(rgb, True, self.meta['iso'], rawcrop._crxfast())
        return rgb

    def exposure_gain(self, lin):
        """the burst's one exposure gain from the base crop's linear sRGB (3, CS, CS): the gain that brings the EXPO_P
        percentile of its luma to the display level EXPO_TARGET through the fixed tone LUT; at least 1 (a bright subject is
        left alone), at most EXPO_MAX"""
        from field import rawrender

        y = np.tensordot(np.array([0.2126, 0.7152, 0.0722], np.float32), lin, axes=1)
        p = max(float(np.percentile(y, EXPO_P)), 1e-4)
        lut = rawrender.lut()
        at = int(np.searchsorted(lut, int(round(255 * EXPO_TARGET)), side='left'))
        x = min(at, rawrender.LUT_N - 1) / (rawrender.LUT_N - 1)
        return float(min(max(x / p, 1.0), EXPO_MAX))

    def build_cache(self, say=None, stages=None):
        """the cached picture of every registered frame and every anchor (self.pix, None for an unregistered frame):
        equalise (exposure to the reference's mean, noise up to the noisiest item's level, a seeded draw per item),
        shrink, develop (the RAW view's black, white balance, the burst's one exposure gain, clip, matrix), the RAW view's one fixed tone, chroma step of
        the View Pass above relative noise CHROMA_MIN_R, sRGB, 8 bit. The pairs then differ only in which two pictures
        meet. stages: a dict that receives {'eq', 'shrunk', 'lin'} per item (a debug hook)"""
        say = say or (lambda s: None)
        items = [i for i in range(self.n_cur) if i >= self.nf or self.ok[i]]
        m_t = max(float(self.mos[self.ref].mean()), 1e-6)
        g = {i: m_t / max(float(self.mos[i].mean()), 1e-6) for i in items}
        scaled = {i: (self.noise[i][0] * g[i], self.noise[i][1] * g[i] ** 2) for i in items}
        n_t = max(scaled.values(), key=lambda n: noise_var(n, m_t))
        r = math.sqrt(max(noise_var(n_t, m_t), 0)) / m_t
        self.pix = [None] * self.n_cur

        def prep(i):
            rng = np.random.default_rng(zlib.crc32(f'{self.key}|{i}'.encode()))
            x = equalise_to(self.mos[i], self.noise[i], m_t, n_t, rng)
            eq = x
            if r >= SHRINK_MIN_R:
                x = shrink_mosaic(x, self.meta['offs'], n_t[0], n_t[1])
            return eq, x

        eq0, x0 = prep(self.ref)  # the base crop, developed once at gain 1 to find the burst's gain
        self.gain = self.exposure_gain(self.develop(x0))
        for k, i in enumerate(items):
            say(f'crops {k + 1}/{len(items)}')
            eq, x = (eq0, x0) if i == self.ref else prep(i)
            st = {'eq': eq, 'shrunk': x}
            st['lin'] = lin = self.develop(x, self.gain)
            if stages is not None:
                stages[i] = st
            self.pix[i] = self.tone(lin, r >= CHROMA_MIN_R)

    def render_pair(self, i, j, rep=0):
        """the PNG of the pair (i on the left, j on the right): the two cached pictures side by side, lossless. rep: the
        repeat number of the pair (the pictures are the same: the noise is the item's, not the pair's)"""
        from PIL import Image

        buf = io.BytesIO()
        Image.fromarray(np.concatenate([self.pix[i], self.pix[j]], axis=1)).save(buf, 'PNG', compress_level=1)
        return buf.getvalue()


def _origin(cx, cy, crop, size):
    """top-left (x, y) of the size x size sensor window centred on (cx, cy) sensor px, kept inside the crop area, multiples
    of 4 (so that every window has the Bayer phase of the others)"""
    cl, ct, cw, ch = crop
    if cw < size or ch < size:
        raise ValueError('the frame is smaller than the comparison window')
    x0 = min(max(int(cx - size / 2) & ~3, (cl + 3) & ~3), (cl + cw - size) & ~3)
    y0 = min(max(int(cy - size / 2) & ~3, (ct + 3) & ~3), (ct + ch - size) & ~3)
    return x0, y0


def part_centre(cands, kind, crop):
    """the centre (sensor px) of the part of a frame and the kind used. cands: dict kind -> (x0, y0, x1, y1) in the RAW
    crop's JPEG px or None (pair_cands); kind: the burst's part. The frame's own kind when it has it, else the next one in
    PART_ORDER; (None, None) when it has none"""
    cl, ct = crop[0], crop[1]
    order = PART_ORDER[PART_ORDER.index(kind) :] if kind in PART_ORDER else ()
    for k in order:
        box = cands.get(k)
        if box:
            return ((box[0] + box[2]) / 2 + cl, (box[1] + box[3]) / 2 + ct), k
    return None, None


def prepare(b, ref, part_fn, progress=None, window=None, force=False, keep_ref=False, _alt=False, pin_part=None):
    """fill the Burst b: part, window decode, noise model, registration, machine reading and anchors. ref: index of the
    reference frame (the burst's best, whose blurred crops are the anchors); part_fn(path) -> dict(head, eye, zone, af) of
    (x0, y0, x1, y1) boxes in the RAW crop's JPEG px or None (af_viewer.pair_cands; it raises when the networks are
    installed but not open, so the part is never a fallback). The burst's part is the first of PART_ORDER the reference has,
    else 'centre'. The reference's crop is centred on it; the centre TMPL px of that crop is the template. Every other frame
    is decoded in a SEARCH window centred on the reference's part (the part has not moved) and, when the frame has a part of
    its own, in one centred on that (the part moved); the template is matched in each (match_part) and the better one that
    passes SCORE_MIN and NCC_MIN is taken. A frame that matches is decoded again, in a window shifted by the displacement
    (an even number of sensor px: the Bayer phase is kept, so the crop is a plain cut of the mosaic, no resampling).
    window: (cx, cy) sensor px, or None. A window replaces every part: the burst's part is 'scene', the crops centre on
    that point (the point of most detail found for the scene, by the exporter), the gate reads that window first and the
    frame centre's reading is kept after it in b.gate as a comparison only. force: a burst whose gate fails is prepared
    anyway on its first window, b.gate_how = 'forced' (the gate readings are still recorded). keep_ref: the base is the
    reference itself, not the frame with the smallest machine reading (for a caller that chose the reference as the sharpest
    frame by an independent reading: the Registered Spectral Ratio of a frame far blurrier than the reference can fit as
    negative, and that frame would be taken for a sharper base). pin_part: with a window, the part the burst records
    instead of 'scene' (a re-judge burst pins the crop its first judgement used: the window is that crop's centre, and the
    part is the one that crop was centred on, so replayed rows and the registration search treat it as that part).
    A reference frame the content gate refuses is replaced (not with window or keep_ref): the other frames follow in order of
    their distance from it, each read by the same gate, and the first that passes becomes the reference (b.ref). The set's
    reference is the frame of the most preview detail, and in a focus pull that can be the frame whose foreground is sharp
    while the subject is not; a frame the pull has brought to the subject has detail where the AF box is. _alt marks such a
    call (no further search; it keeps the first reference's gate readings on the Burst when every frame fails).
    Raises on a failure; b.state is set by the caller. progress(text) reports"""
    from field import framenoise, rawcrop, rawedge, rawfeat_cpp

    say = progress or (lambda s: None)
    paths = b.paths
    n = len(paths)
    cands = []
    for k, p in enumerate(paths):
        say(f'part {k + 1}/{n}')
        cands.append(part_fn(p))
    inf0 = rawcrop.info(paths[ref])
    crop0 = inf0['crop']
    b.ref = ref
    cl, ct, cw, ch = crop0
    FW = CS + 2 * PAD_R
    ph = inf0['ph']
    # the content gate: the reference's window of each part it has, in PART_ORDER, until the cross power of its G1 and G2
    # planes (the signal the two planes share; their noise is independent) shows detail: the bin count first (the original
    # gate, so that no earlier verdict or part changes), and only when no part passes it the noise-aware reading, the first
    # part in the same order that stands GATE_T sd above its own rolled-plane null
    kinds = [k for k in PART_ORDER if cands[ref].get(k)] or ['centre']
    if window:
        kinds = ['scene']
    got = None
    b.gate = []
    b.gate_how = ''
    tries = []
    for kind in kinds:
        say(f'content check: {kind}')
        c0, _k0 = part_centre(cands[ref], kind, crop0) if kind not in ('centre', 'scene') else (None, None)
        cx, cy = c0 if c0 else (cl + cw / 2, ct + ch / 2)
        if kind == 'scene':
            cx, cy = window
        x0, y0 = _origin(cx, cy, crop0, FW)
        win = rawcrop.sensor(paths[ref], x0, y0, x0 + FW, y0 + FW)
        pl, g1 = rawedge.planes_of(win, ph, (x0, y0), inf0['black'])
        off_w = rawedge.offsets_from_plane_offsets(rawfeat_cpp.plane_offsets(ph, (x0, y0)))
        nb, tz = content_reading(pl['G1'], pl['G2'], (off_w['G2'][0], off_w['G2'][1]))
        b.gate.append((kind, nb, round(tz, 1)))
        tries.append((kind, cx, cy, x0, y0, win, pl, rawfeat_cpp.plane_offsets(ph, (x0, y0))[1], nb, tz))
        if nb >= GATE_BINS:
            got, b.gate_how = tries[-1][:8], 'bins'
            break
    if got is None:
        for tr in tries:
            if tr[9] >= GATE_T:
                got, b.gate_how = tr[:8], 'noise'
                break
    if window:  # the frame centre, read for comparison only: it is never the rated part
        x0c, y0c = _origin(cl + cw / 2, ct + ch / 2, crop0, FW)
        plc, _g = rawedge.planes_of(
            rawcrop.sensor(paths[ref], x0c, y0c, x0c + FW, y0c + FW), ph, (x0c, y0c), inf0['black']
        )
        offc = rawedge.offsets_from_plane_offsets(rawfeat_cpp.plane_offsets(ph, (x0c, y0c)))
        nbc, tc = content_reading(plc['G1'], plc['G2'], (offc['G2'][0], offc['G2'][1]))
        b.gate.append(('centre', nbc, round(tc, 1)))
    # the reference frame has no detail at its parts: try the others as the reference
    if got is None and not (window or keep_ref or _alt):
        first = list(b.gate)
        for alt in sorted((k for k in range(n) if k != ref), key=lambda k: (abs(k - ref), k)):
            try:
                prepare(b, alt, part_fn, progress, window, False, keep_ref, _alt=True)
                return
            except NotRatable:
                continue
        b.ref, b.gate, b.gate_how = ref, first, ''
    if got is None and force and tries:
        got, b.gate_how = tries[0][:8], 'forced'
    if got is None:
        raise NotRatable(
            'no detail at any part ('
            + ', '.join(f'{k} {n} bins, {t:.1f} sd' for k, n, t in b.gate if not (window and k == 'centre'))
            + f'; {GATE_BINS} bins or {GATE_T:g} sd needed)'
        )
    b.part, cx, cy, x0, y0, win_r, pl_r, g1_r = got
    if window and pin_part:
        b.part = pin_part
    offs_w = rawfeat_cpp.plane_offsets(ph, (x0, y0))
    bx, by = x0 + PAD_R - PAD, y0 + PAD_R - PAD  # the block (crop + demosaic margin) in the reference window
    offs_b = [tuple(int(v) for v in o) for o in rawfeat_cpp.plane_offsets(ph, (bx, by))]
    BS = CS + 2 * PAD
    ys, xs = (by + np.arange(BS)) % 2, (bx + np.arange(BS)) % 2
    cfa = np.asarray(ph)[ys[:, None], xs[None, :]]
    b.meta = dict(
        cfa=cfa,
        wb=np.asarray(inf0['wb'], np.float32),
        white=float(inf0['white']),
        black=tuple(inf0['black']),
        rgb_cam=np.asarray(inf0['rgb_cam'], np.float32),
        offs=offs_b,
        iso=inf0.get('iso'),
    )
    b.crop = f'{x0 + PAD_R},{y0 + PAD_R},{CS}'
    # the noise of every frame
    infos, noise = [], []
    for k, p in enumerate(paths):
        say(f'noise {k + 1}/{n}')
        inf = inf0 if k == ref else rawcrop.info(p)
        try:
            r = framenoise.measure_file(p, inf)
            ab = (float(r['a']), float(r['b_g'])) if r['status'] == 0 and math.isfinite(r['a']) else None
        except Exception:
            ab = None
        infos.append(inf)
        noise.append(ab)
    got = [x for x in noise if x]
    if not got:
        raise RuntimeError('no frame of the burst has a noise estimate')
    fill = (float(np.median([x[0] for x in got])), float(np.median([x[1] for x in got])))
    noise = [x or fill for x in noise]

    def decode(k, wx, wy, size):
        win = rawcrop.sensor(paths[k], wx, wy, wx + size, wy + size)
        pl, off = rawedge.planes_of(win, infos[k]['ph'], (wx, wy), infos[k]['black'])
        return win, pl, rawfeat_cpp.plane_offsets(infos[k]['ph'], (wx, wy))[1]

    # the reference window (decoded by the content gate) and its template (the centre TMPL px of its crop, a G1 plane block)
    off_r = rawedge.offsets_from_plane_offsets(rawfeat_cpp.plane_offsets(ph, (x0, y0)))
    G1r = pl_r['G1']
    t0 = (FW - TMPL) // 4  # plane index of the template's top-left
    T = G1r[t0 : t0 + TMPL // 2, t0 : t0 + TMPL // 2]
    tref = (y0 + g1_r[0] + 2 * t0, x0 + g1_r[1] + 2 * t0)  # the template's top-left, sensor px (y, x)
    wins = [None] * n
    wins[ref] = (win_r, pl_r, x0, y0)
    b.reg = [(0, 0)] * n
    b.ok = [False] * n
    b.ok[ref] = True
    why = [''] * n
    say('registering')
    for k in range(n):
        if k == ref:
            continue
        say(f'registering {k + 1}/{n}')
        inf = infos[k]
        cl_k, ct_k, cw_k, ch_k = inf['crop']
        centres = [(cx, cy)]  # the reference's part: the part has not moved
        own, _kind = part_centre(cands[k], b.part, inf['crop']) if b.part not in ('centre', 'scene') else (None, None)
        if own and math.hypot(own[0] - cx, own[1] - cy) > (SEARCH - TMPL) / 4:
            centres.append(own)  # the part moved
        best = None
        for hc in centres:
            wx, wy = _origin(hc[0], hc[1], inf['crop'], SEARCH)
            win, pl, g1 = decode(k, wx, wy, SEARCH)
            m = match_part(T, pl['G1'], noise[ref], noise[k])
            m['pos'] = (wy + g1[0] + 2 * m['iy'], wx + g1[1] + 2 * m['ix'])
            m['win'] = (win, pl, wx, wy)
            good = not m['edge'] and m['ceil'] > 0 and m['score'] >= SCORE_MIN and m['ncc'] >= NCC_MIN
            m['good'] = good
            if best is None or (good, m['score']) > (best['good'], best['score']):
                best = m
            if good and m['score'] >= 0.9:
                break
        if not best['good']:
            # the frame drifted beyond the fine window (an AF pulse moves the framing by hundreds of px) or is too blurred for
            # the noise-ceiling score: the coarse search over a WIDE window, then the fine match around its hit
            wide = None
            for hc in centres:
                wx, wy = _origin(hc[0], hc[1], inf['crop'], WIDE)
                _win, pl, g1 = decode(k, wx, wy, WIDE)
                w = wide_match(T, pl['G1'])
                w['pos'] = (wy + g1[0] + 2 * w['iy'], wx + g1[1] + 2 * w['ix'])
                if wide is None or (not w['edge'], w['ncc']) > (not wide['edge'], wide['ncc']):
                    wide = w
            if wide['edge'] or wide['ncc'] < WIDE_NCC:
                why[k] = f"wide ncc {wide['ncc']:.2f}" + (' edge' if wide['edge'] else '') + '; '
            else:
                ty, tx = wide['pos']  # the template's top-left in this frame, sensor px
                wx, wy = _origin(tx + TMPL / 2, ty + TMPL / 2, inf['crop'], REFINE)
                win, pl, g1 = decode(k, wx, wy, REFINE)
                m = match_part(T, pl['G1'], noise[ref], noise[k], sigma=WIDE_SIGMA)
                m['pos'] = (wy + g1[0] + 2 * m['iy'], wx + g1[1] + 2 * m['ix'])
                m['win'] = (win, pl, wx, wy)
                m['good'] = not m['edge']
                m['wide'] = wide['ncc']
                if m['good']:
                    best = m
                else:
                    why[k] = f"wide ncc {wide['ncc']:.2f}, refine on the border; "
        why[k] = (
            why[k]
            + f"ncc {best['ncc']:.2f} score {best['score']:.2f}"
            + (' edge' if best['edge'] else '')
            + (f" wide {best['wide']:.2f}" if 'wide' in best else '')
        )
        if not best['good']:
            continue
        dy, dx = best['pos'][0] - tref[0], best['pos'][1] - tref[1]
        fx, fy = (
            x0 + dx,
            y0 + dy,
        )  # the final window of the frame, same size and place relative to the part as the reference's
        if fx < cl_k or fy < ct_k or fx + FW > cl_k + cw_k or fy + FW > ct_k + ch_k:
            why[k] += ' outside'
            continue
        win, pl, wx, wy = best['win']
        if fx >= wx and fy >= wy and fx + FW <= wx + SEARCH and fy + FW <= wy + SEARCH:
            win = win[fy - wy : fy - wy + FW, fx - wx : fx - wx + FW]
            pl, _o = rawedge.planes_of(win, inf['ph'], (fx, fy), inf['black'])
        else:
            win, pl, _g = decode(k, fx, fy, FW)
        wins[k] = (win, pl, fx, fy)
        b.ok[k] = True
        b.reg[k] = (dy // 2, dx // 2)
    b.why_reg = why
    # the aligned blocks, the machine reading against the reference
    off2 = (off_r['G2'][0], off_r['G2'][1])
    n_pl = 256
    mach = []
    for k in range(n):
        if wins[k] is None:
            b.mos.append(None)
            mach.append(None)
            continue
        win, pl, _fx, _fy = wins[k]
        blk = win[PAD_R - PAD : PAD_R - PAD + BS, PAD_R - PAD : PAD_R - PAD + BS].astype(np.float32)
        for q, (oy, ox) in enumerate(offs_b):
            blk[oy::2, ox::2] -= float(infos[k]['black'][q])
        b.mos.append(blk)
        mach.append(0.0 if k == ref else None)
        if k != ref:
            try:
                hh, ww = G1r.shape
                hk, wk = pl['G1'].shape
                hh, ww = min(hh, hk), min(ww, wk)
                cy0, cx0 = (hh - n_pl) // 2, (ww - n_pl) // 2
                sl = lambda P: P[cy0 : cy0 + n_pl, cx0 : cx0 + n_pl]  # noqa: E731
                cY = cross_radial(sl(G1r), sl(pl_r['G2']), off2)
                cX = cross_radial(sl(pl['G1']), sl(pl['G2']), off2)
                r1 = fit_relative_disc(cY[0], cX[1], cX[2], cY[1], cY[2])
                r2 = fit_relative_disc(cY[0], cY[1], cY[2], cX[1], cX[2])
                if r1 or r2:
                    mach[k] = float((r1['D'] if r1 else 0.0) - (r2['D'] if r2 else 0.0))
            except Exception:
                pass
    # the base: the frame the anchors are blurred from and the exposure and the noise are equalised to. The smallest machine
    # reading (the sharpest frame by the Registered Spectral Ratio against the first reference); the reference itself when no
    # frame reads sharper. The readings are then taken against the base
    cand = [k for k in range(n) if b.ok[k] and mach[k] is not None]
    base_k = min(cand, key=lambda k: mach[k]) if cand else ref
    if keep_ref or mach[base_k] is None or mach[base_k] >= 0.0:
        base_k = ref
    m0 = mach[base_k] or 0.0
    mach = [None if m is None else (0.0 if k == base_k else float(m - m0)) for k, m in enumerate(mach)]
    b.ref = base_k
    b.mach = mach
    b.noise = list(noise)
    # anchors: the base window blurred plane by plane by a disc; the lost noise is topped up by white noise shaped by
    # sqrt(1 - |H|^2) (so that the blurred noise |H|^2 and the top-up add to the frames' flat spectrum) and scaled by the
    # local sqrt(a m + b) of the base's noise line
    say('anchors')
    ladder = anchor_ladder(b.meta.get('iso'))
    b.set_ladder(ladder)
    a_ref, b_ref = noise[base_k]
    win_b = wins[base_k][0]
    base = win_b.astype(np.float32)
    for q, (oy, ox) in enumerate(offs_w):
        base[oy::2, ox::2] -= float(infos[base_k]['black'][q])
    for k, D in enumerate(ladder):
        out = np.empty_like(base)
        rng = np.random.default_rng(1000 + k)
        for oy, ox in offs_w:
            out[oy::2, ox::2] = anchor_plane(base[oy::2, ox::2], D, a_ref, b_ref, rng)
        b.mos.append(out[PAD_R - PAD : PAD_R - PAD + BS, PAD_R - PAD : PAD_R - PAD + BS].astype(np.float32))
        b.noise.append((a_ref, b_ref))
        b.reg.append((0, 0))
    b.items = list(b.names) + [f'anchor:{d:g}' for d in ladder]
    b.build_cache(say)
    say('ready')


LOCAL_FILE = 'burst.npz'  # the local export of one burst: everything rating it needs, no RAW (save_local, load_local)
LOCAL_V = 1  # layout version of LOCAL_FILE


def save_local(b, folder):
    """write the prepared Burst b (prepare() done: the cached pictures, the registration, the noise models, the machine
    readings, the part, the crop) to folder/LOCAL_FILE, so that load_local() can serve the burst with no RAW file and no
    network: the page needs nothing else (a pair is two cached pictures, the fit needs the readings, the replay of picks.csv
    needs the frame names, the crop and the part). Written to a temporary name and renamed. Returns the file's size, bytes"""
    import json

    os.makedirs(folder, exist_ok=True)
    have = np.array([p is not None for p in b.pix])
    pix = np.stack([p if p is not None else np.zeros((CS, CS, 3), np.uint8) for p in b.pix])
    info = dict(
        v=LOCAL_V,
        key=b.key,
        label=b.label,
        names=list(b.names),
        items=list(b.items),
        crop=b.crop,
        part=b.part,
        ref=int(b.ref),
        gain=float(b.gain),
        iso=(b.meta or {}).get('iso'),
        ladder=[float(d) for d in b.ladder],
        gate=[list(g) for g in b.gate],
        gate_how=b.gate_how,
        why_reg=list(b.why_reg),
        pipeline=VERSION,
    )
    tmp = os.path.join(folder, LOCAL_FILE + '.new')
    with open(tmp, 'wb') as f:
        np.savez_compressed(
            f,
            pix=pix,
            have=have,
            ok=np.array(b.ok, bool),
            mach=np.array([np.nan if m is None else m for m in b.mach], float),
            noise=np.array(b.noise, float),
            reg=np.array(b.reg, int),
            info=np.array(json.dumps(info, default=float)),
        )
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, os.path.join(folder, LOCAL_FILE))
    return os.path.getsize(os.path.join(folder, LOCAL_FILE))


def load_local(folder, key=None, label=None):
    """the Burst saved by save_local() in folder, with no RAW read: names, pictures, readings, part and crop restored
    (b.mos stays empty: nothing after the cache needs it). key, label: replace the stored ones when given. Raises on a file of
    another LOCAL_V or another pipeline VERSION (the pictures would not be the ones the picks were made on)"""
    import json

    z = np.load(os.path.join(folder, LOCAL_FILE), allow_pickle=False)
    info = json.loads(str(z['info']))
    if info.get('v') != LOCAL_V or info.get('pipeline') != VERSION:
        raise ValueError(f'local export of another version ({info.get("pipeline")}, layout {info.get("v")})')
    b = Burst(key or info['key'], label or info['label'], info['names'])
    pix, have = z['pix'], z['have']
    b.pix = [pix[i] if have[i] else None for i in range(len(have))]
    b.ok = [bool(x) for x in z['ok']]
    b.mach = [None if not np.isfinite(m) else float(m) for m in z['mach']]
    b.noise = [tuple(float(v) for v in n) for n in z['noise']]
    b.reg = [tuple(int(v) for v in r) for r in z['reg']]
    b.items = list(info['items'])
    b.crop, b.part, b.ref, b.gain = info['crop'], info['part'], int(info['ref']), float(info['gain'])
    b.ladder = tuple(info['ladder'])
    b.gate = [tuple(g) for g in info['gate']]
    b.gate_how = info.get('gate_how', '')
    b.why_reg = list(info['why_reg'])
    b.meta = dict(iso=info.get('iso'))
    return b


def read_verdicts(path):
    """the rows of a verdicts.csv in file order (dicts of VERDICT_COLS); a missing or unreadable file gives [] -> list"""
    try:
        with open(path, newline='', encoding='utf-8') as f:
            return list(csv.DictReader(f))
    except OSError:
        return []


def verdict_orders(path):
    """the owner's final full order of every burst the owner settled with a verdict, for the analysis scripts (the pair-derived
    orders come from the fit of picks.csv; the review rows with note ok=1 carry the order accepted with Enter). path: the
    verdicts.csv file or the viewer state folder that holds it. The last row of a burst wins. -> dict burst key ->
    dict(item, choice ('bl', 'fu' or 'neither'), order (file names, sharpest first, the whole burst), moved (file names
    placed by hand, a subset of order), time)"""
    if os.path.isdir(path):
        path = os.path.join(path, VERDICT_FILE)
    out = {}
    for r in read_verdicts(path):
        if r.get('burst') and r.get('choice') in VERDICTS:
            out[r['burst']] = dict(
                item=r.get('item', ''),
                choice=r['choice'],
                order=(r.get('order') or '').split(),
                moved=(r.get('moved') or '').split(),
                time=r.get('time', ''),
            )
    return out


# ---------------------------------------------------------------------------------------------------------------------
# the manager: bursts, the pending pair with its prefetch render, the picks file
# ---------------------------------------------------------------------------------------------------------------------
def in_force(rows):
    """the judgement rows of one burst that count, from its rows of picks.csv in file order: a rerate row drops the judgements
    before it, an undo row drops the last judgement row that no skipped frame is in, and a judgement row of a frame whose last
    skip row is 'skip' is left out (skip and unskip rows are read in order; a rerate leaves them). Marks, motion and review rows
    are no judgements. The same rule as Manager._replay -> list of rows"""
    seq, gone = [], set()
    for r in rows:
        p = r.get('pick')
        if p in MARKS or p in (MOTION, REVIEW):
            continue
        if p == RERATE:
            seq.clear()
        elif p == SKIP:
            gone.add(r.get('a'))
        elif p == UNSKIP:
            gone.discard(r.get('a'))
        elif p == 'undo':
            at = next((q for q in range(len(seq) - 1, -1, -1) if not gone & {seq[q].get('a'), seq[q].get('b')}), None)
            if at is not None:
                seq.pop(at)
        else:
            seq.append(r)
    return [r for r in seq if not gone & {r.get('a'), r.get('b')}]


class Manager:
    """the bursts under rating of one viewer and picks.csv. A pick is appended (flushed, fsync'd) before the reply;
    an undo is a row 'undo'. The pairs are held server side under random tokens, the bursts under random ids (sid): the
    page learns no file name, no folder name and no burst key while it rates. Up to QUEUE pairs are chosen and rendered
    ahead, so that a pick shows the next pair at once"""

    def __init__(self, state_dir):
        self.path = os.path.join(state_dir, 'picks.csv')
        self.vpath = os.path.join(state_dir, VERDICT_FILE)
        self.bursts = {}  # burst key -> Burst
        self.by_sid = {}  # opaque id -> Burst
        self.lock = threading.RLock()
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.prep = ThreadPoolExecutor(max_workers=1)
        self.score_pool = ThreadPoolExecutor(max_workers=1)  # the scores of Gap Pairs, one burst at a time
        from field import pairscore

        self.store = pairscore.Store(state_dir)  # <state>/pair_scores.json
        self._migrate()
        self.rows = self._read()
        self.verdicts = verdict_orders(
            self.vpath
        )  # burst key -> the last verdict of the burst (read again after a restart)
        self.tokens = {}

    def _read(self):
        try:
            with open(self.path, newline='', encoding='utf-8') as f:
                return list(csv.DictReader(f))
        except OSError:
            return []

    def _migrate(self):
        """a picks.csv written before the part or note column existed gets the columns (empty), the file replaced whole. The
        reason of a 'unratable' / 'ratable' row (older files kept it in the part column) moves to the note column"""
        try:
            with open(self.path, newline='', encoding='utf-8') as f:
                rows = list(csv.reader(f))
        except OSError:
            return
        if not rows or tuple(rows[0]) == PICK_COLS:
            return
        old = rows[0]
        tmp = self.path + '.new'
        with open(tmp, 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            w.writerow(PICK_COLS)
            for r in rows[1:]:
                d = dict(zip(old, r))
                if d.get('pick') in MARKS and 'note' not in old:
                    d['note'], d['part'] = d.get('part', ''), ''
                w.writerow([d.get(c, '') for c in PICK_COLS])
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.path)

    def _append(self, row):
        new = not os.path.exists(self.path)
        os.makedirs(os.path.dirname(self.path) or '.', exist_ok=True)
        with self.lock, open(self.path, 'a', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            if new:
                w.writerow(PICK_COLS)
            w.writerow([row.get(c, '') for c in PICK_COLS])
            f.flush()
            os.fsync(f.fileno())
        self.rows.append({c: str(row.get(c, '')) for c in PICK_COLS})

    def judged(self, key):
        """the judgements stored for the burst key in picks.csv that count (in_force: the L, R and T rows less the undone ones,
        the rows before a rerate and the rows of skipped frames), so the burst list can show where the rating stands without
        opening the burst -> int"""
        with self.lock:
            return len(in_force([r for r in self.rows if r.get('burst') == key]))

    def gap_results(self, labels=None):
        """the Gap Pairs agreement of every burst in picks.csv (the rows in force, in_force: an undo takes the last judgement row away, a
        rerate row starts the burst again, the rows of a skipped frame are left out), so the Results view can reveal what the models chose. Burst Octaves orders the pairs
        and runs the stop rule (fields without a prefix); the Fusion Score on the crop is recorded beside it (fields with the
        prefix f). labels: burst key -> the name the page shows (a key without one is shown as 'burst N'). -> dict(
        overall=dict(bursts, answers, decided, agree, tie, fdecided, fagree), bands=[dict(lo, hi, decided, agree, fdecided,
        fagree)] (the Burst Octaves |gap| in four bands of equal answer count, a band has none while there are fewer than 4
        decided answers; fdecided and fagree count the same answers by the Fusion side), bursts=[dict(label, answers, decided,
        agree, tie, fdecided, fagree, picks=[dict(pick, choice, gap, agree, fchoice, fgap, fagree)])]). agree: the user's pick
        equals the model's side; decided: an L or an R pick (fdecided: and the model has a side); a T pick is a cannot-tell
        and counts in answers and tie only"""
        labels = labels or {}
        per = {}
        with self.lock:
            rows = list(self.rows)
        for r in rows:
            if r.get('burst'):
                per.setdefault(r['burst'], []).append(r)
        out, gaps = [], []
        for k, seq in ((k, in_force(v)) for k, v in per.items()):
            gr = [r for r in seq if r.get('mode') in GAP_MODES]
            if not gr:
                continue
            picks = []
            for r in gr:
                g = self._gap_of(r)
                picks.append(
                    dict(
                        pick=r['pick'],
                        choice=g['choice'],
                        gap=g['gap'],
                        agree=g['agree'],
                        fchoice=g['fchoice'],
                        fgap=g['fgap'],
                        fagree=g['fagree'],
                    )
                )
            dec = [e for e in picks if e['pick'] in ('L', 'R')]
            out.append(
                dict(
                    label=labels.get(k) or f'burst {len(out) + 1}',
                    answers=len(picks),
                    decided=len(dec),
                    agree=sum(1 for e in dec if e['agree'] == 1),
                    tie=len(picks) - len(dec),
                    fdecided=sum(1 for e in dec if e['fagree'] is not None),
                    fagree=sum(1 for e in dec if e['fagree'] == 1),
                    picks=picks,
                )
            )
            gaps += [
                (e['gap'], e['agree'], e['fagree']) for e in dec if e['gap'] is not None and e['agree'] is not None
            ]
        bands = []
        if len(gaps) >= 4:
            g = np.array([x[0] for x in gaps])
            a = np.array([x[1] for x in gaps])
            fa = np.array([-1 if x[2] is None else x[2] for x in gaps])
            edges = np.quantile(g, [0.25, 0.5, 0.75])
            idx = np.searchsorted(edges, g, side='right')
            for q in range(4):
                m = idx == q
                if m.any():
                    bands.append(
                        dict(
                            lo=float(g[m].min()),
                            hi=float(g[m].max()),
                            decided=int(m.sum()),
                            agree=int(a[m].sum()),
                            fdecided=int((fa[m] >= 0).sum()),
                            fagree=int((fa[m] == 1).sum()),
                        )
                    )
        overall = dict(
            bursts=len(out),
            answers=sum(b['answers'] for b in out),
            decided=sum(b['decided'] for b in out),
            agree=sum(b['agree'] for b in out),
            tie=sum(b['tie'] for b in out),
            fdecided=sum(b['fdecided'] for b in out),
            fagree=sum(b['fagree'] for b in out),
        )
        return dict(overall=overall, bands=bands, bursts=out)

    def unratable(self, key):
        """whether the burst is marked not ratable: the last of its 'unratable' and 'ratable' rows is 'unratable' -> bool"""
        with self.lock:
            last = [r['pick'] for r in self.rows if r.get('burst') == key and r.get('pick') in MARKS]
        return bool(last) and last[-1] == 'unratable'

    def preview_skipped(self, key):
        """whether the burst was skipped in the Preview: its last mark row is 'unratable' with the note PREVIEW (a reopened burst
        then shows the not-ratable screen, as in the session that skipped it; Rate anyway adds a 'ratable' row) -> bool"""
        with self.lock:
            last = [r for r in self.rows if r.get('burst') == key and r.get('pick') in MARKS]
        return bool(last) and last[-1]['pick'] == 'unratable' and last[-1].get('note') == PREVIEW

    def verdict_choice(self, key):
        """the choice of the burst's verdict ('bl', 'fu', 'neither') or None when it has none: such a burst is finished and is
        not asked again -> str or None"""
        with self.lock:
            v = self.verdicts.get(key)
        return v['choice'] if v else None

    def verdict_summary(self, labels=None):
        """the verdicts of the owner, apart from the pair answers (they never enter gap_results): dict(total, bl, fu, neither,
        moved (frames placed by hand, all bursts), bursts=[dict(label, choice, n (frames), moved)]). labels: burst key -> the name
        the page shows"""
        labels = labels or {}
        with self.lock:
            vs = list(self.verdicts.items())
        out = [
            dict(label=labels.get(k) or v['item'] or k, choice=v['choice'], n=len(v['order']), moved=len(v['moved']))
            for k, v in vs
        ]
        return dict(
            total=len(out),
            bl=sum(o['choice'] == 'bl' for o in out),
            fu=sum(o['choice'] == 'fu' for o in out),
            neither=sum(o['choice'] == 'neither' for o in out),
            moved=sum(o['moved'] for o in out),
            bursts=out,
        )

    def _load_verdict(self, b):
        """a burst with a verdict and no judgement asks no pair after a restart (it opens like a skipped one; Rate anyway asks the
        pairs): b.verdict is set from verdicts.csv, b.skipped too. Call after the replay"""
        with self.lock:
            b.verdict = self.verdicts.get(b.key)
        if b.verdict and not b.comps:
            b.skipped = True

    def verdict_order(self, sid, by):
        """the whole order of a burst under one model, for the verdict step: every registered frame that is not skipped, sharpest
        first, in the rank of by ('bl' Burst Octaves, 'fu' Fusion, as the review table ranks them) -> dict(by, frames=[dict(id,
        name, bl, fu)]) or an error dict (the scores are still being computed, or a frame has no rank under the model). The
        burst needs no judgement and no finished pairs: it serves the Preview and the review alike"""
        b = self.get(sid)
        if b is None or b.state != 'ready':
            return dict(error='burst not ready')
        if by not in ('bl', 'fu'):
            return dict(error='bad model')
        with b.lock:
            if b.rank:  # a Rank burst computes no scores; a re-judge burst (ask) has them for the review
                return dict(error='a Rank burst has no model order to take')
            if b.score_state != 'ready' or b.scored_gone != frozenset(b.gone):
                return dict(
                    error='the frames are still being scored'
                    if b.score_state == 'scoring'
                    else 'the burst has no scores'
                )
            tab = b.review_table()
            ks = [k for k in range(b.nf) if tab['ok'][k]]
            if len(ks) < 2:
                return dict(error='fewer than 2 frames are registered')
            if any(tab[by][k] is None for k in ks):
                return dict(error='a frame has no score under that model')
            ks.sort(key=lambda k: (tab[by][k], k))
            return dict(
                by=by,
                frames=[dict(id=b.fid[k], name=b.names[k], bl=tab['bl'][k], fu=tab['fu'][k]) for k in ks],
            )

    def verdict_done(self, sid, choice, order, moved=()):
        """record the owner's verdict on a burst: one row of verdicts.csv (flushed, fsync'd before the reply), no pair answer
        written or implied. choice: 'bl' (Burst Octaves is right), 'fu' (Fusion is right) or 'neither'. order: the frame ids of
        the whole burst (every registered frame that is not skipped) in the owner's final order, sharpest first; moved: the ids
        of the frames the owner placed by hand. Every other frame keeps the rank the chosen model gave it: leave the moved frames
        out of that model's order and of order and the rest must read the same (for 'neither' the owner's own order is the base, so
        no check). The burst counts as finished: with no judgement it asks no pair after this (after a restart too). Returns
        dict(ok, choice, moved, n) or an error dict"""
        b = self.get(sid)
        if b is None or b.state != 'ready':
            return dict(error='burst not ready')
        if choice not in VERDICTS:
            return dict(error='bad verdict')
        with b.lock:
            ks = sorted(k for k in range(b.nf) if b.usable(k))
            ids = {b.fid[k]: k for k in ks}
            if sorted(order) != sorted(ids) or len(set(order)) != len(order):
                return dict(error='the order must list every frame of the burst once')
            mv = [m for m in dict.fromkeys(moved)]
            if any(m not in ids for m in mv):
                return dict(error='unknown moved frame')
            if choice != 'neither':
                base = self.verdict_order(sid, choice)
                if 'error' in base:
                    return base
                bo = [f['id'] for f in base['frames'] if f['id'] not in mv]
                if bo != [i for i in order if i not in mv]:
                    return dict(error='a frame not marked as moved is out of the model order')
            row = dict(
                time=time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime()) + 'Z',
                item=b.label,
                burst=b.key,
                choice=choice,
                moved=' '.join(b.names[ids[m]] for m in order if m in mv),
                order=' '.join(b.names[ids[i]] for i in order),
                pipeline=VERSION,
            )
            self._append_verdict(row)
            b.verdict = self.verdicts[b.key]
            if not b.comps:  # nothing is asked: the burst opens like a skipped one until Rate anyway
                b.skipped = True
                for p in b.queue:
                    self.tokens.pop(p['token'], None)
                b.queue = []
        return dict(ok=True, choice=choice, moved=len(mv), n=len(order))

    def _append_verdict(self, row):
        """append a row to verdicts.csv (header on a new file), flushed and fsync'd, and keep it in self.verdicts"""
        new = not os.path.exists(self.vpath)
        os.makedirs(os.path.dirname(self.vpath) or '.', exist_ok=True)
        with self.lock, open(self.vpath, 'a', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            if new:
                w.writerow(VERDICT_COLS)
            w.writerow([row.get(c, '') for c in VERDICT_COLS])
            f.flush()
            os.fsync(f.fileno())
            self.verdicts[row['burst']] = dict(
                item=row['item'],
                choice=row['choice'],
                order=row['order'].split(),
                moved=row['moved'].split(),
                time=row['time'],
            )

    def mark(self, key, how, why=''):
        """append the row 'unratable' (the content gate or the calibration says there is nothing to judge) or 'ratable'
        (the user rates on anyway); why: the reason, in the note column"""
        self._append(
            dict(
                time=time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime()) + 'Z',
                burst=key,
                pick=how,
                note=why,
                pipeline=VERSION,
            )
        )

    def get(self, sid):
        """the burst of an opaque id, or None"""
        return self.by_sid.get(sid)

    # -- bursts ------------------------------------------------------------------------------------------------------
    def open(self, key, label, paths, ref, part_fn, gap=None, ask=None, pin=None):
        """start (or return) the preparation of a burst in the background; the picks of the file are replayed. gap: the
        pair set's Gap Pairs settings (gap_config: mode, top, cap, cap_a, prereg), the defaults when None. Mode RANK_MODE ranks the burst
        (Burst.rank_next; with ask: the listed pairs first). ask: a re-judge item's pairs, a list
        of (frame name, frame name) of the burst: the burst opens with all its frames, then asks exactly those pairs once each, in
        that order, the sides drawn at random, scores hidden and none computed (Gap Pairs on from the start, mode GAP_ASK, the
        cap the number of pairs); a name the burst does not have raises ValueError. pin: dict(crop 'x,y,size', part) the crop and the
        part of the owner's first judgement (the crop column and the part column of its picks row): the crop is cut again at
        that place (prepare window = the crop's centre, keep_ref when the part is 'scene', as the local exporter did), b.pin
        records whether the burst got that very crop. Returns the Burst; its sid is the id the page uses from then on"""
        win = None
        if pin:
            x, y, size = (int(v) for v in str(pin['crop']).split(','))
            win = (x + size / 2, y + size / 2)
        with self.lock:
            b = self.bursts.get(key)
            if b is not None and b.state != 'failed':
                return b
            b = Burst(key, label, paths)
            gc = gap_config(gap)
            b.gap_mode, b.gap_top, b.gap_cap, b.rank_cap_a, b.prereg = (
                gc[k] for k in ('mode', 'top', 'cap', 'cap_a', 'prereg')
            )
            if ask:
                idx = {nm: k for k, nm in enumerate(b.names)}
                b.ask = [(idx[x], idx[y]) for x, y in ask if x != y]  # KeyError: a name the burst does not have
                b.gap_on = True
                if not b.rank:  # in Rank mode the listed pairs come first, then the ranking (Burst.rank_next)
                    b.gap_mode, b.gap_cap = GAP_ASK, len(b.ask)
            if b.rank:
                b.gap_on = True
            self.bursts[key] = b
            self.by_sid[b.sid] = b

        def work():
            try:
                if pin:
                    prepare(
                        b,
                        ref,
                        part_fn,
                        lambda s: setattr(b, 'progress', s),
                        window=win,
                        keep_ref=pin.get('part') == 'scene',
                        pin_part=pin.get('part') or None,
                    )
                    b.pin = dict(crop=str(pin['crop']), part=pin.get('part', ''), reused=b.crop == str(pin['crop']))
                else:
                    prepare(b, ref, part_fn, lambda s: setattr(b, 'progress', s))
                self._lift_gate_mark(key, b)
                self._replay(b)
                b.skipped = b.skipped or self.preview_skipped(b.key)
                self._load_verdict(b)
                b.state = 'ready'
                with b.lock:
                    if not b.skipped:  # skipped in the Preview: no pair is asked until Rate anyway
                        self._fill(b)
                if not b.rank:  # a Rank burst needs no scores: its review shows your order only
                    self._score(b)  # a re-judge burst too: the review shows the scores, the pairs stay blind (gap_info)
            except NotRatable as e:  # the content gate: nothing to judge in this burst
                b.state, b.why = 'failed', f'Not ratable: {e}'
                if not self.unratable(key):
                    self.mark(key, 'unratable', 'no detail')
            except Exception as e:  # shown on the page, without the frames' names
                msg = f'{type(e).__name__}: {e}'
                for nm in b.names + [os.path.dirname(p) for p in b.paths]:
                    if nm:
                        msg = msg.replace(nm, '<frame>')
                b.state, b.why = 'failed', msg

        self.prep.submit(work)
        return b

    def _lift_gate_mark(self, key, b):
        """a burst the content gate once marked 'unratable' ('no detail' in the note, an earlier gate) and that passes
        the gate now gets a 'ratable' row, so the sets list offers it again; a mark of another reason (the calibration) stays"""
        with self.lock:
            last = [r for r in self.rows if r.get('burst') == key and r.get('pick') in MARKS]
        if last and last[-1]['pick'] == 'unratable' and last[-1].get('note') == 'no detail':
            self.mark(key, 'ratable', f'content gate passed ({b.gate_how})')

    def open_local(self, key, label, folder):
        """start (or return) a burst from its local export (save_local): no RAW file is read, no part is looked up; the
        picks of the file are replayed against the stored crop and part. Returns the Burst, as open() does; raises when the
        export is missing or of another version"""
        with self.lock:
            b = self.bursts.get(key)
            if b is not None and b.state != 'failed':
                return b
            b = load_local(folder, key, label)
            try:
                with open(os.path.join(folder, TOP_FILE), encoding='utf-8') as f:
                    b.set_top(json.load(f).get('frames') or [])
            except (OSError, ValueError, AttributeError, TypeError):
                pass  # no round for this burst
            self.bursts[key] = b
            self.by_sid[b.sid] = b

        def work():
            try:
                self._replay(b)
                b.skipped = b.skipped or self.preview_skipped(b.key)
                self._load_verdict(b)
                b.state = 'ready'
                with b.lock:
                    if not b.skipped:  # skipped in the Preview: no pair is asked until Rate anyway
                        self._fill(b)
            except Exception as e:
                b.state, b.why = 'failed', f'{type(e).__name__}: {e}'

        self.prep.submit(work)
        return b

    def _replay(self, b):
        """the burst's judgements from picks.csv, then the streak of the burst stop is rebuilt. Which rows count:
        - the same crop and the same part as the burst now has (the content gate may have moved the part: then none count);
        - the pipeline version in TRUSTED. pr2-png is out (a per-crop stretch). pr5-png, pr6-png and pr7-png rows join as they are.
        - pr3-png and pr4-png rows (same crops, anchors built on another base frame, no exposure gain, white top-up noise)
          keep their frame-against-frame picks as they are (a frame is one strength in the fit, whichever version judged
          it), and their anchors become legacy anchor items 'anchor:<D>@legacy' of their own: known D, their own strengths,
          never paired again, and one common base blur D0 of their own in the scale fit (anchor_scale_d0)
        An undo drops the last pick of the file, whether it was replayed or not.
        - the rows before the burst's last 'rerate' row are superseded: their judgements and undos are skipped (their motion
          marks still count)"""
        idx = {nm: i for i, nm in enumerate(b.items)}
        rq = [
            None
        ]  # a Rank burst's review: the extra pair queued (taken off Burst.rev_extra) as the live viewer had it

        def adv():
            """queue the next extra pair of the review as Manager._fill_gap does: the head of rev_extra that no answer settles"""
            known = (lambda P: np.maximum(P, P.T) >= P_IMPLY)(p_order(*b.rank_fit()))
            while b.rev_extra and rq[0] is None:
                i, j = b.rev_extra.pop(0)
                if not (known[i, j] or known[j, i] or b.pair_n.get((min(i, j), max(i, j)), 0)):
                    rq[0] = (i, j)

        seq = []  # per pick row of the burst: (its comps index or None when it was not replayed, the names of its two items)
        last_re = max(
            (n for n, r in enumerate(self.rows) if r.get('burst') == b.key and r.get('pick') == RERATE), default=-1
        )
        for n, r in enumerate(self.rows):
            if r.get('burst') != b.key or r.get('pick') in MARKS:
                continue
            if r['pick'] == RERATE:
                if n == last_re:  # the restart asks the frames left afresh
                    b.regone = False
                continue
            if (
                r['pick'] == REVIEW
            ):  # the review of the burst: no judgement; its rows after the last rerate stop the burst's own pairs
                if n > last_re:
                    b.rev_rows += 1
                    b.reviewed = not r.get('note', '').startswith('ok=0')
                    b.rev_extra, rq[0] = None, None
                    if (
                        b.rank and not b.reviewed
                    ):  # the extra pairs of the marked frames, from the fit as it stood at the review
                        nm = {x: k for k, x in enumerate(b.names)}
                        order = [nm[x] for x in r.get('a', '').split() if x in nm]
                        fl = [nm[x] for x in r.get('b', '').split() if x in nm]
                        b.rev_extra = b.review_pairs(fl, order)
                        adv()
                continue
            if (
                r['pick'] in SKIPS
            ):  # a frame skipped in the review: kept whatever the pipeline version, the last row of a frame wins
                if r.get('a') in b.names:
                    (b.gone.add if r['pick'] == SKIP else b.gone.discard)(b.names.index(r['a']))
                    b.reviewed = False
                    b.regone = b.regone or r.get('note') != PREVIEW  # a preview skip is no business for a Re-review
                    b.streak, b.last_grade = 0, None
                    b.rev_extra, rq[0] = None, None
                continue
            if (
                r['pick'] == MOTION
            ):  # a frame's motion mark, kept whatever the pipeline version: the last row of a frame wins
                if r.get('a') in b.names:
                    (b.motion.add if r.get('note') == 'motion' else b.motion.discard)(b.names.index(r['a']))
                continue
            if n < last_re:  # superseded by a restart
                continue
            if r['pick'] == 'undo':  # the last pick row that no skipped frame is in
                out = {b.names[k] for k in b.gone}
                at = next((q for q in range(len(seq) - 1, -1, -1) if not out & set(seq[q][1])), None)
                if at is not None:
                    ci = seq.pop(at)[0]
                    if ci is not None:
                        role = next((e.get('role', '') for c, e in b.gaplog if c == ci), '')
                        if (
                            b.rev_extra is not None and role == REVIEW
                        ):  # the queued extra goes back, the undone pair is asked again
                            b.rev_extra = ([rq[0]] if rq[0] else []) + b.rev_extra
                            rq[0] = tuple(b.comps[ci][:2])
                        elif role != REVIEW:
                            b.rev_extra, rq[0] = None, None
                        b.done_stack.remove(ci)
                        self._drop(b, ci)
                        seq = [((c - (c > ci)) if c is not None else None, nm) for c, nm in seq]
                continue
            ver = r['pipeline']
            ok = ver in TRUSTED and r.get('crop', '') == b.crop and r.get('part', '') == b.part
            ia = ib = None
            if ok:
                ia, ib = (self._item(b, idx, r[c], ver) for c in ('a', 'b'))
                ok = ia is not None and ib is not None
            seq.append((len(b.comps) if ok else None, (r.get('a', ''), r.get('b', ''))))
            b.reviewed = b.regone = False  # a pair asked after a skip is the answer to it
            if ok:
                self._add(
                    b, ia, ib, r["pick"], r.get("note") == TOP_NOTE and r.get('mode') not in GAP_MODES, self._gap_of(r)
                )
            if (
                b.rev_extra is not None
            ):  # an extra pair of the review answered: the next one is queued (any other pair ends that phase)
                if r.get('note') == REVIEW:
                    rq[0] = None
                    adv()
                else:
                    b.rev_extra, rq[0] = None, None
        if (
            rq[0] is not None and b.rev_extra is not None
        ):  # the extra pair queued when the viewer closed is the next one again
            b.rev_extra.insert(0, rq[0])

    @staticmethod
    def _item(b, idx, name, ver):
        """the item of a name in a picks row of the version ver: a frame, one of the burst's anchors (a pr5-png or pr6-png row) or a
        legacy anchor (an older version's: created on first use); None when the burst has no such item"""
        if not name.startswith('anchor:'):
            return idx.get(name) if idx.get(name, b.nf) < b.nf else None
        if ver in SAME_CROPS:
            return idx.get(name)
        key = name + '@legacy'
        if key not in idx:
            try:
                d = float(name[7:])
            except ValueError:
                return None
            idx[key] = len(b.items)
            b.items.append(key)
            b.legacy[idx[key]] = d
        return idx[key]

    @staticmethod
    def _gap_of(r):
        """the Gap Pairs record of a picks row (mode GAP_MODE, GAP_VAL, GAP_ASK or RANK_MODE): dict(gap, choice, agree) of Burst Octaves (the ordering
        model, agree is what the stop rule counts) and fgap, fchoice, fagree of the Fusion Score (and ggap, gchoice, gagree of
        Green Detail, blank in a gapbl row; every score field is blank in a rejudge row), or None for any other row"""
        if r.get('mode') not in GAP_MODES + (GAP_ASK, RANK_MODE):
            return None

        def num(v):
            try:
                return float(v)
            except (TypeError, ValueError):
                return None

        out = {}
        for pre, name in (('bl_', ''), ('fu_', 'f'), ('gd_', 'g')):
            ag = r.get(pre + 'agree', '')
            out[name + 'gap'] = num(r.get(pre + 'gap'))
            out[name + 'choice'] = r.get(pre + 'choice', '')
            out[name + 'agree'] = int(ag) if ag in ('0', '1') else None
        out['role'] = r.get('note', '') if r.get('note', '') in GAP_ROLES else ''
        return out

    def _add(self, b, i, j, pick, top=False, gap=None):
        o = {'L': 1.0, 'R': 0.0, 'T': 0.5}[pick]
        b.comps.append((i, j, o, i))
        if gap is not None:
            b.gaplog.append((len(b.comps) - 1, dict(gap, i=i, j=j, pick=pick)))
        k = (min(i, j), max(i, j))
        b.pair_n[k] = b.pair_n.get(k, 0) + 1
        b.done_stack.append(len(b.comps) - 1)
        b.n_picks += 1
        b.note_grades(top)

    def _drop(self, b, ci):
        """take the judgement comps[ci] out (the caller has taken ci off done_stack); the indices after it move up one. The
        streak and last grades go back only when it was the last judgement (a skipped frame's judgements may come after the one
        undone: their history entries stay)"""
        last = ci == len(b.comps) - 1
        i, j, _o, _l = b.comps.pop(ci)
        b.gaplog = [(c - (c > ci), e) for c, e in b.gaplog if c != ci]
        b.done_stack = [c - (c > ci) for c in b.done_stack]
        k = (min(i, j), max(i, j))
        b.pair_n[k] = max(0, b.pair_n.get(k, 1) - 1)
        b.n_picks -= 1
        if last:
            b.forget_grades()
        elif ci < len(b.hist):
            del b.hist[ci]

    def _queue(self, b, i, j, rep, gap=None, role=''):
        """put the pair (i left, j right) at the end of the queue and start its render. gap: a Gap Pairs pair's record, dict(la,
        lb, gap, fa, fb): Burst.gap_info, the Burst Octaves score of the left and of the right frame, the lead of the sharper
        one, and the two Fusion Scores. role: the pair's role for the note column when it has no gap record (an extra pair of
        a classic burst's review)"""
        tok = os.urandom(8).hex()
        fut = self.pool.submit(self._timed_render, b, i, j, rep)
        b.queue.append(
            dict(
                token=tok,
                i=i,
                j=j,
                rep=rep,
                fut=fut,
                t0=time.perf_counter(),
                top=b.is_top_pair(i, j),
                gap=gap,
                role=role,
            )
        )
        with self.lock:
            self.tokens[tok] = b

    def _fill(self, b):
        """top the queue up to QUEUE pairs (each chosen by the current fit, the queued ones held out); the pairs queued
        whose frames are all finished since are dropped first, the shown one stays. In Gap Pairs the queue holds the one
        pair shown (the next pair depends on its answer: transitivity)"""
        if b.rank and b.rev_extra is None:
            return self._fill_rank(b)
        if b.gap_on:
            return self._fill_gap(b)
        if b.rev_extra is not None:  # the pairs next to the frames marked in the review of a classic burst
            self._fill_gap(b)
            if b.queue:
                return
            b.rev_extra = None
        if len(b.queue) > 1 and b.calib_state() != 'pending' and not b.top_pairs():
            sol, cnt = b.solve(), b.counts()
            live = [i for i in range(b.nf) if b.usable(i) and not b.frame_done(i, cnt, sol)]
            keep = [b.queue[0]]
            for p in b.queue[1:]:
                if p['top'] or (p['i'] in live or p['j'] in live) and not b.burst_done():
                    keep.append(p)
                else:
                    self.tokens.pop(p['token'], None)
            b.queue = keep
        while len(b.queue) < QUEUE:
            pr = b.next_pair(b.rng, [(p['i'], p['j']) for p in b.queue])
            if pr is None:
                break
            i, j = pr
            if b.rng.random() < 0.5:
                i, j = j, i
            self._queue(b, i, j, b.pair_n.get((min(i, j), max(i, j)), 0))

    def _fill_gap(self, b):
        """Gap Pairs: queue the next pair (Burst.gap_next) when the queue is empty and the burst's stop rule has not fired;
        the sides are drawn at random, so the model's choice shows neither in the order nor in the side. In the extra phase
        of the review (Burst.rev_extra) the next pair is the next one of that list that no answer settles since, whatever
        the stop rule says, and nothing else is asked"""
        if b.queue:
            return
        if b.rev_extra is not None:
            known = b.gap_known() if not b.rank else (lambda P: np.maximum(P, P.T) >= P_IMPLY)(p_order(*b.rank_fit()))
            while b.rev_extra:
                i, j = b.rev_extra.pop(0)
                if known[i, j] or known[j, i] or b.pair_n.get((min(i, j), max(i, j)), 0):
                    continue
                if b.rng.random() < 0.5:
                    i, j = j, i
                self._queue(b, i, j, 0, b.gap_info(i, j, REVIEW) if b.gap_on else None, REVIEW)
                return
            return
        if b.gap_stop():
            return
        nxt = b.gap_next()
        if nxt is None:
            return
        i, j, _gap, role = nxt
        if role != GAP_REPEAT and b.rng.random() < 0.5:  # the repeat comes with its sides already swapped
            i, j = j, i
        self._queue(b, i, j, 0, b.gap_info(i, j, role))

    def _fill_rank(self, b):
        """Rank mode: the queue follows Burst.rank_next. The pairs the burst would ask now, one after the other with the queued
        ones counted as asked (up to QUEUE; any number of listed and path pairs, but after the shown pair at most one pair
        of the largest information gain), are compared with the queue: the queued pairs that are the same, in order, stay (their
        pictures are rendered, the sides drawn), the rest of the queue is dropped unseen (an information-gain pair the last
        answer implies, or any pair after the stop) and the missing pairs are queued. So the pair shown is always what the
        answers in force give, after a reopen or an undo too"""
        want, held = [], []
        while len(want) < QUEUE:
            nxt = b.rank_next(held)
            if nxt is None:
                break
            if nxt[2] == RANK_EIG and any(w[2] == RANK_EIG for w in want[1:]):
                break
            want.append(nxt)
            held.append(nxt[:2])
        k = 0
        while k < len(b.queue) and k < len(want) and {b.queue[k]['i'], b.queue[k]['j']} == set(want[k][:2]):
            k += 1
        for p in b.queue[k:]:
            self.tokens.pop(p['token'], None)
        b.queue = b.queue[:k]
        for i, j, role in want[k:]:
            if b.rng.random() < 0.5:
                i, j = j, i
            self._queue(b, i, j, 0, b.gap_info(i, j, role))

    def _score(self, b, after=None):
        """start the scores of the burst's frames on the pair crop in the background (pairscore.score_burst; the stored result
        of the same burst, crop, registration and algorithm versions is read instead). A burst with no RAW file (a local
        export) has none: its score_state stays 'none' and it is rated the classic way. The frames skipped in the review
        (Burst.gone) are left out of the scoring like the unregistered ones (the Burst Octaves median and noise line, the Green
        Detail burst term run over the frames left). after: called, under the burst's lock, when the scoring ended"""
        from field import pairscore

        if not b.paths or not os.path.isfile(b.paths[0]):
            return
        b.score_state, b.score_progress = 'scoring', 'queued'

        def work():
            try:
                nf = b.nf
                reg, ok = list(b.reg[:nf]), [b.usable(k) for k in range(nf)]
                gone = frozenset(b.gone)
                stamp = pairscore.burst_stamp(b.key, b.crop, reg, ok)
                res = self.store.get(b.key, stamp)
                if res is None:
                    res = pairscore.score_burst(
                        b.paths, b.crop, reg, ok, b.noise[:nf], lambda s: setattr(b, 'score_progress', s)
                    )
                    self.store.put(b.key, stamp, res)
                b.scores, b.scored_gone = res, gone
                b.score_state = 'ready'
            except Exception as e:  # the burst is rated the classic way
                b.score_state, b.score_progress = 'failed', type(e).__name__
            if after is not None:
                with b.lock:
                    after()

        self.score_pool.submit(work)

    def set_gap(self, sid, on):
        """turn Gap Pairs on or off for the burst: on only when the burst has its scores and no classic judgement
        (Burst.gap_ready). The queue is thrown away and rebuilt (the pair shown may change); the judgements stay in the fit.
        Returns the next pair (as next) or an error dict"""
        b = self.get(sid)
        if b is None or b.state != 'ready':
            return dict(error='burst not ready')
        with b.lock:
            if b.ask:
                return dict(error='This burst asks the pairs its set lists: Gap Pairs stays on')
            if b.rank:
                return dict(error='This burst is ranked (Rank mode): the pairs follow the ranking')
            if on and not b.gap_ready():
                return dict(error='Gap Pairs is not available for this burst')
            if bool(on) != b.gap_on:
                b.gap_on = bool(on)
                b.rev_extra = None
                for p in b.queue:
                    self.tokens.pop(p['token'], None)
                b.queue = []
                self._fill(b)
        return self.next(sid)

    @staticmethod
    def _timed_render(b, i, j, rep):
        t0 = time.perf_counter()
        png = b.render_pair(i, j, rep)
        return png, (time.perf_counter() - t0) * 1000

    @staticmethod
    def _can_review(b):
        """whether the end-of-burst review can open: the pairs are all answered, at least 2 frames are registered, the burst is
        not marked unratable or failed on calibration, and a Gap-pairs burst reached its stop while a classic one has a judgement
        (or a frame was skipped or unskipped since the last Re-review). The frames count that are registered and not skipped"""
        if b.pending is not None or b.queue or b.skipped or sum(b.usable(k) for k in range(b.nf)) < 2:
            return False
        cs = b.calib_state()
        if cs == 'skipped' or (cs == 'fail' and not b.override):
            return False
        if b.regone:  # a frame was skipped or unskipped: the review opens to go on (Re-review asks what is missing)
            return True
        return bool(b.gap_stop()) if b.gap_on else b.n_picks > 0

    def status(self, sid):
        b = self.get(sid)
        if b is None:
            return dict(state='none')
        out = dict(
            state=b.state,
            progress=b.progress,
            why=b.why,
            n_frames=b.nf,
            picks=b.n_picks,
            part=b.part,
            gate_how=b.gate_how,
        )
        if b.state == 'ready':
            cnt = b.counts()
            sol = b.solve()
            fin = sum(1 for i in range(b.nf) if b.usable(i) and b.frame_done(i, cnt, sol))
            out.update(
                finished=fin,
                unregistered=sum(1 for o in b.ok if not o),
                skipped=len(b.gone),
                rerev=b.regone,
                done=b.pending is None,
                reviewed=b.reviewed or bool(b.verdict),
                can_review=self._can_review(b),
                top_left=b.top_left()[0],
                top_total=b.top_left()[1],
                can_undo=self._undo_ci(b) is not None,
                gap=b.gap_view(),
                prereg=b.prereg,
                calib=b.calib_state(),
                override=b.override,
                gain=round(b.gain, 2),
                verdict=dict(choice=b.verdict['choice'], moved=len(b.verdict['moved']), n=len(b.verdict['order']))
                if b.verdict
                else None,
            )
            if b.rank:
                out['rank'] = b.rank_view()
            if b.pin:  # a re-judge burst: the crop it was asked to reuse and whether it got it
                out['pin'] = dict(b.pin)
        return out

    def skip(self, sid):
        """the user skips the burst after a failed calibration: the burst is marked not ratable (a row of picks.csv, the set
        list shows it), no more pairs. Returns the status or an error dict"""
        b = self.get(sid)
        if b is None or b.state != 'ready':
            return dict(error='burst not ready')
        with b.lock:
            if b.calib_state() != 'fail':
                return dict(error='the calibration has not failed')
            b.skipped = True
            self.mark(b.key, 'unratable', 'calibration')
            for p in b.queue:
                self.tokens.pop(p['token'], None)
            b.queue = []
        return self.next(sid)

    def go_on(self, sid):
        """the user rates on after a failed calibration (or after skipping the burst): the burst is marked ratable again,
        the pairs go on. An error dict before the calibration has failed"""
        b = self.get(sid)
        if b is None or b.state != 'ready':
            return dict(error='burst not ready')
        with b.lock:
            if b.calib_state() not in ('fail', 'skipped') and not self.unratable(b.key):
                return dict(error='the calibration has not failed')
            b.override, b.skipped = True, False
            if self.unratable(b.key):
                self.mark(b.key, 'ratable', 'user')
            self._fill(b)
        return self.next(sid)

    def next(self, sid):
        """the pending pair of a ready burst -> dict(token, n, ...) with no frame identity, or done"""
        b = self.get(sid)
        if b is None or b.state != 'ready':
            return dict(error='burst not ready')
        with b.lock:
            if b.pending is None:
                return dict(self.status(sid), done=True)
            p = b.pending
            return dict(token=p['token'], w=CS * 2, h=CS, **self.status(sid))

    def image(self, token):
        """PNG of the pending pair of the token, or None; (bytes, render ms)"""
        b = self.tokens.get(token)
        if b is None or b.pending is None or b.pending['token'] != token:
            return None
        return b.pending['fut'].result(timeout=TB)

    def pick(self, sid, token, side, ms=0):
        """record the judgement of the pending pair: side 'L', 'R' or 'T' (cannot tell), the row appended before the
        reply, then the queue shifts and is topped up. Returns the status or an error dict"""
        b = self.get(sid)
        if b is None or b.state != 'ready':
            return dict(error='burst not ready')
        if side not in ('L', 'R', 'T'):
            return dict(error='bad pick')
        with b.lock:
            p = b.pending
            if p is None or p['token'] != token:
                return dict(error='stale pair')
            i, j = p['i'], p['j']
            row = dict(
                time=time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime()) + 'Z',
                burst=b.key,
                a=b.items[i],
                b=b.items[j],
                pick=side,
                crop=b.crop,
                part=b.part,
                reg=f'{b.reg[i][0]},{b.reg[i][1]}/{b.reg[j][0]},{b.reg[j][1]}',
                ms=int(ms),
                note=TOP_NOTE if p['top'] else (p.get('gap') or {}).get('role', '') or p.get('role', ''),
                pipeline=VERSION,
            )
            g = p.get('gap')
            rec = None
            if g:  # Gap Pairs: both models' scores, the lead, their sides and whether the answer agrees (blank: cannot tell)

                def side_of(x, y):
                    return '' if x is None or y is None or x == y else 'L' if x > y else 'R'

                def fmt(v):
                    return '' if v is None else '%.4f' % v

                ch, fch = side_of(g['la'], g['lb']), side_of(g['fa'], g['fb'])
                ag = None if side == 'T' or not ch else int(side == ch)
                fag = None if side == 'T' or not fch else int(side == fch)
                fgap = None if g['fa'] is None or g['fb'] is None else abs(g['fa'] - g['fb'])
                gch = side_of(g.get('ga'), g.get('gb'))
                gag = None if side == 'T' or not gch else int(side == gch)
                ggap = None if g.get('ga') is None or g.get('gb') is None else abs(g['ga'] - g['gb'])
                row.update(
                    mode=b.gap_mode,
                    bl_a=fmt(g['la']),
                    bl_b=fmt(g['lb']),
                    bl_gap=fmt(g['gap']),
                    bl_choice=ch,
                    bl_agree='' if ag is None else ag,
                    fu_a=fmt(g['fa']),
                    fu_b=fmt(g['fb']),
                    fu_gap=fmt(fgap),
                    fu_choice=fch,
                    fu_agree='' if fag is None else fag,
                )
                if b.gap_mode in VAL_MODES:  # the third scorer of a validation set
                    row.update(
                        gd_a=fmt(g.get('ga')),
                        gd_b=fmt(g.get('gb')),
                        gd_gap=fmt(ggap),
                        gd_choice=gch,
                        gd_agree='' if gag is None else gag,
                    )
                rec = dict(
                    gap=None if g['gap'] is None else float('%.4f' % g['gap']),
                    choice=ch,
                    agree=ag,
                    fgap=None if fgap is None else float('%.4f' % fgap),
                    fchoice=fch,
                    fagree=fag,
                    ggap=None if ggap is None else float('%.4f' % ggap),
                    gchoice=gch,
                    gagree=gag,
                    role=g.get('role', ''),
                )
            self._append(row)
            b.reviewed = False
            self._add(b, i, j, side, p["top"], rec)
            self.tokens.pop(token, None)
            b.queue.pop(0)
            self._fill(b)
        return self.next(sid)

    def skip_frame(self, sid, fid, on):
        """take the frame with the opaque id fid out of the burst (on true) or bring it back (on false): the end-of-burst
        review calls it for a crop that shows other content than its neighbours, so the owner cannot rank it with them. A row
        'skip' or 'unskip' (frame in column a, note 'review') is appended. The frame leaves the fit, Gap Pairs, the review order and
        the agreement counts, and every judgement that involves it is ignored (Burst.live_comps); the judgements stay in
        the file and come back with an unskip. It needs a registered frame and at least two other frames left, and either a burst
        with no pair pending (the review) or a burst with no judgement yet (the preview before the first pair: note 'preview'). In
        the preview case the queued pairs are dropped and the plan is built again over the frames left (a Rank set's listed
        pairs and path pairs that touch the frame are not asked, an unskip asks them again; a scored burst is scored again over
        the frames left first, the reply then has scoring true and the pairs follow when the scoring ended). The streak of the
        classic stop rule starts again. Returns dict(on, ...status) or an error dict"""
        b = self.get(sid)
        if b is None or b.state != 'ready':
            return dict(error='burst not ready')
        with b.lock:
            fresh = bool(b.queue) and not b.comps  # the preview: nothing is answered yet
            if b.queue and not fresh:
                return dict(error='the burst is not finished')
            if fid not in b.fid:
                return dict(error='unknown frame')
            k = b.fid.index(fid)
            on = bool(on)
            if not b.ok[k]:
                return dict(error='the frame is not registered')
            if on == (k in b.gone):
                return dict(self.status(sid), on=on)
            if on and sum(b.usable(i) for i in range(b.nf)) <= 2:
                return dict(error='at least two frames must stay in the burst')
            self._append(
                dict(
                    time=time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime()) + 'Z',
                    burst=b.key,
                    a=b.names[k],
                    pick=SKIP if on else UNSKIP,
                    crop=b.crop,
                    part=b.part,
                    pipeline=VERSION,
                    note=PREVIEW if fresh else REVIEW,
                )
            )
            (b.gone.add if on else b.gone.discard)(k)
            b.reviewed, b.rev_extra = False, None
            b.streak, b.last_grade = 0, None
            if not fresh:
                b.regone = True
            else:
                for p in b.queue:
                    self.tokens.pop(p['token'], None)
                b.queue = []  # the plan is built again now: there is nothing left for a Re-review to ask
                if (
                    b.score_state == 'ready'
                    and b.scored_gone != frozenset(b.gone)
                    and b.paths
                    and os.path.isfile(b.paths[0])
                ):
                    self._score(b, after=lambda: self._fill(b))
                    return dict(self.status(sid), on=on, scoring=True)
                self._fill(b)
        return dict(self.status(sid), on=on)

    def skip_burst(self, sid):
        """the owner skips the whole burst in the preview, before the first pair: the burst is marked not ratable (a row
        'unratable' with the note 'preview' in picks.csv, the set list shows it and the next-burst key leaves it out), the queued
        pairs are dropped and none is asked. It needs a burst with no judgement. 'go' (Rate anyway, or Enter on the preview of
        a marked burst) rates it after all. Returns the finished status (calib 'skipped') or an error dict"""
        b = self.get(sid)
        if b is None or b.state != 'ready':
            return dict(error='burst not ready')
        with b.lock:
            if b.comps:
                return dict(error='the burst has judgements: it cannot be skipped as a whole')
            if not b.skipped:
                b.skipped = True
                if not self.unratable(b.key):
                    self.mark(b.key, 'unratable', PREVIEW)
            for p in b.queue:
                self.tokens.pop(p['token'], None)
            b.queue = []
        return self.next(sid)

    def preview(self, sid):
        """the preview of a burst before its first pair: the registered frames that are not skipped, in shot order (at most
        REVIEW_MAX: a longer burst gives an even sample of its shot order, the first and the last frame included), each with its
        opaque id and file name, and, once the burst's scores are ready, bl and fu (the Burst Octaves and Fusion ranks of the review table; for the page's
        bar on frames the two rank differently; no score, no planned pair), the frames skipped so far in skipped
        (id, name), n (registered frames not skipped), total (all frames), marked (the burst is marked not ratable), prereg
        and started (a judgement exists: the page shows no preview then). Returns dict or an error dict"""
        b = self.get(sid)
        if b is None or b.state != 'ready':
            return dict(error='burst not ready')
        with b.lock:
            ks = [k for k in range(b.nf) if b.usable(k)]
            if len(ks) > REVIEW_MAX:
                ks = [ks[i] for i in np.linspace(0, len(ks) - 1, REVIEW_MAX).round().astype(int).tolist()]
            tab = b.review_table() if b.score_state == 'ready' and b.scored_gone == frozenset(b.gone) else None
            return dict(
                frames=[
                    dict(id=b.fid[k], name=b.names[k], **(dict(bl=tab['bl'][k], fu=tab['fu'][k]) if tab else {}))
                    for k in ks
                ],
                skipped=[dict(id=b.fid[k], name=b.names[k]) for k in sorted(b.gone)],
                n=sum(b.usable(k) for k in range(b.nf)),
                total=b.nf,
                marked=bool(b.skipped or self.unratable(b.key)),
                prereg=b.prereg,
                started=bool(b.comps),
            )

    def rereview(self, sid):
        """ask what the gap rules still want among the frames left after skips and unskips: the range pairs whose best, worst
        or median frame was skipped are chosen again among the others, the cap counts only the judgements of frames that
        stay. A burst with Burst Octaves scores is scored again over the frames left first (the median and the noise line of the
        burst-relative scores), so the pairs follow the runtime scores of the set the frames form now; the reply then has
        scoring true and the pairs follow when the scoring ended (the page polls the status). A burst scored the classic way
        asks the pairs its finishing rule wants. Returns the next pair, or the finished status when nothing is needed (done
        true), with rereview true, or an error dict"""
        b = self.get(sid)
        if b is None or b.state != 'ready':
            return dict(error='burst not ready')
        with b.lock:
            if not b.regone:
                return dict(error='no frame was skipped or unskipped since the last Re-review')
            if b.queue:
                return dict(error='the burst is not finished')
            b.rev_extra, b.reviewed, b.regone = None, False, False
            if (
                b.score_state == 'ready'
                and b.scored_gone != frozenset(b.gone)
                and b.paths
                and os.path.isfile(b.paths[0])
            ):
                self._score(b, after=lambda: self._fill(b))
                return dict(self.status(sid), scoring=True, rereview=True)
            self._fill(b)
        return dict(self.next(sid), rereview=True)

    def motion(self, sid, token, side):
        """mark the frame on the side 'L' or 'R' of the pending pair as motion blur, or take the mark off when it is on (the
        same call twice undoes it): a row 'motion' with the frame in column a and the note 'motion' or 'clear'. The mark is
        no judgement: the pair stays pending, the frame stays in the fit. An anchor cannot be marked. Returns dict(marked,
        ...status) or an error dict"""
        b = self.get(sid)
        if b is None or b.state != 'ready':
            return dict(error='burst not ready')
        if side not in ('L', 'R'):
            return dict(error='bad side')
        with b.lock:
            p = b.pending
            if p is None or p['token'] != token:
                return dict(error='stale pair')
            i = p['i'] if side == 'L' else p['j']
            if i >= b.nf:
                return dict(error='an anchor cannot be marked')
            on = i not in b.motion
            self._append(
                dict(
                    time=time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime()) + 'Z',
                    burst=b.key,
                    a=b.items[i],
                    pick=MOTION,
                    note='motion' if on else 'clear',
                    pipeline=VERSION,
                )
            )
            (b.motion.add if on else b.motion.discard)(i)
        return dict(self.status(sid), marked=on)

    @staticmethod
    def _undo_ci(b):
        """the comps index the next undo takes back: the last judgement that no skipped frame is in (a skipped frame's judgements
        are ignored, so undo does not touch them), None when there is none -> int or None"""
        return next(
            (c for c in reversed(b.done_stack) if b.comps[c][0] not in b.gone and b.comps[c][1] not in b.gone), None
        )

    def undo(self, sid):
        """drop the last judgement (a row 'undo' is appended; the file stays append only), show that pair again: the
        queue is thrown away and rebuilt behind it"""
        b = self.get(sid)
        if b is None or b.state != 'ready':
            return dict(error='burst not ready')
        with b.lock:
            ci = self._undo_ci(b)
            if ci is None:
                return dict(error='nothing to undo')
            b.done_stack.remove(ci)
            b.reviewed = False
            i, j, _o, _l = b.comps[ci]
            self._append(
                dict(
                    time=time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime()) + 'Z',
                    burst=b.key,
                    a=b.items[i],
                    b=b.items[j],
                    pick='undo',
                    pipeline=VERSION,
                )
            )
            role = next((e.get('role', '') for c, e in b.gaplog if c == ci), '')  # the undone pair keeps its role
            self._drop(b, ci)
            held = [
                (p['i'], p['j']) for p in b.queue if ((p.get('gap') or {}).get('role') or p.get('role')) == REVIEW
            ]  # an extra pair already queued
            for p in b.queue:
                self.tokens.pop(p['token'], None)
            b.queue = []
            if role != REVIEW:  # an undo past the extra pairs: the stop rule asks again
                b.rev_extra = None
            elif (
                b.rev_extra is not None
            ):  # the queued extras go back to the head of the list: they follow the re-asked pair
                b.rev_extra = held + b.rev_extra
            g = b.gap_info(i, j, role) if b.gap_on else None
            self._queue(b, i, j, b.pair_n.get((min(i, j), max(i, j)), 0), g)
            self._fill(b)
        return self.next(sid)

    def rerate(self, sid):
        """restart the burst: a row 'rerate' is appended (the earlier judgement rows stay in the file as superseded rows,
        replay and judged() ignore them), the judgements, the streak, the calibration state and the queue are thrown away,
        the pairs start again from the calibration pairs. Motion marks and skipped frames stay. Returns the first pair (as next) or an error dict"""
        b = self.get(sid)
        if b is None or b.state != 'ready':
            return dict(error='burst not ready')
        with b.lock:
            if b.prereg:
                return dict(
                    error='This set is pre-registered: a burst is not rated again (undo goes back one answer at a time)'
                )
            self._append(
                dict(
                    time=time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime()) + 'Z',
                    burst=b.key,
                    pick=RERATE,
                    pipeline=VERSION,
                )
            )
            for p in b.queue:
                self.tokens.pop(p['token'], None)
            b.queue = []
            b.comps, b.done_stack, b.hist, b.pair_n = [], [], [], {}
            b.n_picks, b.streak, b.last_grade = 0, 0, None
            b.override = b.skipped = False
            b.rev_rows, b.rev_extra, b.reviewed, b.gaplog = 0, None, False, []
            b.regone = False  # the skipped frames stay skipped (like the motion marks)
            self._fill(b)
        return self.next(sid)

    def strip(self, sid, names=False):
        """the frames of the burst for the page's strip: per frame id, n (judgements), px (the fit's blur, None before the
        fit has it), sharp (minus its log2 D: larger is sharper, None when no px), path (server side only, the caller drops
        it; the name only with names), in capture order. Returns dict(frames) or an error dict"""
        f = self.fit(sid, names)
        if 'error' in f:
            return f
        b = self.get(sid)
        out = []
        for i, r in enumerate(f['frames']):
            e = dict(id=r['id'], n=r['n'], px=r.get('px'), sharp=-r['log2d'] if 'log2d' in r else None, path=b.paths[i])
            if names:
                e['name'] = r['name']
            out.append(e)
        return dict(frames=out, gap=b.gap_on)

    def review(self, sid, by='you'):
        """the end-of-burst review of a burst, rated by Gap Pairs or the classic way: the frames in the order of the sort basis
        by ('you', 'bl', 'fu'; at most REVIEW_MAX: a longer burst gives an even sample of your order, the first and the last
        frame included). Per frame its opaque id, file name, ranks (you, bl, fu: 1 = sharpest, None when the basis has none),
        the two scores (bls, fus), the blur in px with half its 95 % band (px, pm; None while the anchors do not fix the scale or
        your fit has not placed the frame), the judgements n and whether a judgement compared it. Frames skipped in the review
        are not in frames: they are listed in skipped (id, name), the tray of the page; rerev: a frame was skipped or unskipped
        since the last Re-review. Returns dict(frames, n (the registered frames that are not skipped), total (all frames), nyou, nbl, nfu (the frames with that rank), scale, by, reviewed, gap, scores (the
        Burst Octaves scoring state), rank, prereg) or an error dict. A Rank burst: every frame carries tie, the number of its tied group (None when it stands alone; Burst.rank_ties). A pre-registered set (prereg) offers only by 'you'"""
        b = self.get(sid)
        if b is None or b.state != 'ready':
            return dict(error='burst not ready')
        if by not in REVIEW_BY or (b.prereg and by != 'you'):
            return dict(error='bad sort basis')
        with b.lock:
            if b.queue:
                return dict(error='the burst is not finished')
            tab = b.review_table()
            if sum(tab['ok']) < 2:
                return dict(error='fewer than 2 frames are registered')
            cmp_ = {k for i, j, _o, _l in b.live_comps() for k in (i, j) if k < b.nf}
            frames = [
                dict(
                    id=b.fid[k],
                    name=b.names[k],
                    you=tab['you'][k],
                    bl=tab['bl'][k],
                    fu=tab['fu'][k],
                    bls=tab['bls'][k],
                    fus=tab['fus'][k],
                    px=tab['px'][k],
                    lo=tab['lo'][k],
                    hi=tab['hi'][k],
                    n=tab['n'][k],
                    compared=k in cmp_,
                )
                for k in b.review_shown(by, tab)
            ]
            if b.rank:  # tied groups of the owner's order: the frames the answers could not separate share a number
                o, grp = b.rank_ties()
                gid = dict(zip(o, grp))
                size = {g: grp.count(g) for g in set(grp)}
                for f in frames:
                    k = b.fid.index(f['id'])
                    f['tie'] = gid[k] if k in gid and size[gid[k]] > 1 else None
            return dict(
                frames=frames,
                n=sum(tab['ok']),
                skipped=[dict(id=b.fid[k], name=b.names[k]) for k in sorted(b.gone)],
                rerev=b.regone,
                nyou=sum(tab['placed']),
                nbl=sum(v is not None for v in tab['bl']),
                nfu=sum(v is not None for v in tab['fu']),
                scale=tab['scale'],
                by=by,
                reviewed=b.reviewed,
                gap=b.gap_on,
                rank=b.rank,
                prereg=b.prereg,
                scores=b.score_state,
                total=b.nf,
            )

    def review_done(self, sid, how, flagged=(), by='you'):
        """close the review of a burst. how: 'ok' (the order looks right: a review row with note 'ok=1;by=<by>'), 'skip' (a row
        with note 'ok=;by=<by>'), 'flag' (the frames with the ids in flagged are out of place: a row with note 'ok=0;by=<by>' and
        the file names of the marked frames in column b, then the pairs of Burst.review_pairs are asked, in the normal pair
        view). Every row carries the order shown (the sort basis by, the sample of a long burst) in column a. Returns the
        next pair or the finished status (as next), with extra, the number of pairs queued for a 'flag', or an error dict"""
        b = self.get(sid)
        if b is None or b.state != 'ready':
            return dict(error='burst not ready')
        if how not in ('ok', 'skip', 'flag') or by not in REVIEW_BY or (b.prereg and by != 'you'):
            return dict(error='bad review answer')
        with b.lock:
            if b.queue:
                return dict(error='the burst is not finished')
            order = b.review_shown(by)
            if len(order) < 2:
                return dict(error='fewer than 2 frames are registered')
            ids = {b.fid[k]: k for k in order}
            fl = [ids[f] for f in flagged if f in ids] if how == 'flag' else []
            if how == 'flag' and not fl:
                return dict(error='no frame marked')
            self._append(
                dict(
                    time=time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime()) + 'Z',
                    burst=b.key,
                    a=' '.join(b.names[k] for k in order),
                    b=' '.join(b.names[k] for k in sorted(fl, key=order.index)),
                    pick=REVIEW,
                    crop=b.crop,
                    part=b.part,
                    pipeline=VERSION,
                    note={'ok': 'ok=1', 'skip': 'ok=', 'flag': 'ok=0'}[how] + ';by=' + by,
                    mode=REVIEW,
                )
            )
            b.rev_rows += 1
            b.reviewed = how != 'flag'
            extra = 0
            if how == 'flag':
                b.rev_extra = b.review_pairs(fl, order)
                extra = len(b.rev_extra)
                self._fill(b)
                if not b.queue:  # no pair left to ask: the marks are saved, nothing follows
                    b.reviewed, extra = True, 0
                    if not b.gap_on:
                        b.rev_extra = None
            else:
                b.rev_extra = None
        return dict(self.next(sid), extra=extra)

    def thumb(self, sid, fid, w=160):
        """(png, real) for the frame with the opaque id fid, scaled to w px wide: real is True for the cached crop, False
        for a flat grey placeholder (a frame that is not registered has no crop, so its strip cell still gets a picture).
        Returns None for an unknown burst, a burst that is not ready or an unknown frame id"""
        from PIL import Image

        b = self.get(sid)
        if b is None or b.state != 'ready' or fid not in b.fid:
            return None
        i = b.fid.index(fid)
        real = i < len(b.pix) and b.pix[i] is not None
        arr = b.pix[i] if real else np.full((8, 8, 3), 48, np.uint8)
        buf = io.BytesIO()
        Image.fromarray(arr).resize((w, w), Image.BILINEAR).save(buf, 'PNG', compress_level=1)
        return buf.getvalue(), real

    def fit(self, sid, names=False):
        """the fit of a burst: per frame the judgement count, strength, log2 D with its se, px with a 95 % band, the
        grade probabilities and the machine reading; the anchors; the scale; the part of the crop. Each frame has its opaque
        id; the file name is in the reply only when names is true (the page asks for it when the burst is finished or the
        user asks: blind rating)"""
        b = self.get(sid)
        if b is None or b.state != 'ready':
            return dict(error='burst not ready')
        with b.lock:
            sol = b.solve()
            cnt = b.counts()
            rows = []
            for i in range(b.nf):
                r = dict(
                    id=b.fid[i],
                    n=int(cnt[i]),
                    registered=bool(b.ok[i]),
                    skipped=i in b.gone,
                    machine_px=b.mach[i],
                    motion=i in b.motion,
                )
                if names:
                    r['name'] = b.names[i]
                if sol['ok_scale'] and b.usable(i) and cnt[i] > 0:
                    u, se = float(sol['u'][i]), float(sol['se'][i])
                    r.update(
                        px=2.0 ** max(-60.0, min(60.0, u)),
                        lo=2.0 ** max(-60.0, min(60.0, u - 1.96 * se)),
                        hi=2.0 ** max(-60.0, min(60.0, u + 1.96 * se)),
                        log2d=u,
                        se=se,
                        grade=[round(v, 3) for v in grade_probs(u, se)],
                    )
                rows.append(r)
            anc = [
                dict(name=b.items[i], n=int(cnt[i]), t=float(sol['t'][i]), px=b.ladder[i - b.nf])
                for i in range(b.nf, b.n_cur)
            ]
            sc = dict(ok=sol['ok_scale'], c0=sol.get('c0'), c1=sol.get('c1'), d0=sol.get('d0'))
            return dict(
                frames=rows,
                anchors=anc,
                scale=sc,
                limits=list(LIMITS),
                picks=b.n_picks,
                pipeline=VERSION,
                gain=b.gain,
                legacy_anchors=len(b.legacy),
                part=b.part,
            )

    def fit_csv(self, sid):
        """the fit as CSV, with the file names (a download the user asks for)"""
        f = self.fit(sid, names=True)
        b = self.get(sid)
        if 'error' in f:
            return None
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(
            [
                'burst',
                'part',
                'frame',
                'judgements',
                'registered',
                'px',
                'px_lo95',
                'px_hi95',
                'machine_px',
                'motion',
                'focus_gt',
                'p_below1.5',
                'p_1.5_3',
                'p_3_6',
                'p_above6',
                'pipeline',
            ]
        )
        for r in f['frames']:
            g = r.get('grade') or [''] * 4
            w.writerow(
                [
                    b.key,
                    b.part,
                    r['name'],
                    r['n'],
                    int(r['registered']),
                    *[('%.3f' % r[k]) if k in r else '' for k in ('px', 'lo', 'hi')],
                    '' if r['machine_px'] is None else '%.3f' % r['machine_px'],
                    int(r['motion']),
                    int(
                        not r['motion'] and 'px' in r
                    ),  # 1: the frame may enter a focus ground truth (a marked frame blurs by motion)
                    *g,
                    VERSION,
                ]
            )
        return out.getvalue()
