# Band Ladder: per-ISO octave noise calibration (spike, 2026-10-14)

Author: sparrow. Script: `analysis-scripts/bandladder/07_octave_noise_cal.py` (throwaway). Full tables (both label
variants, both zones, leave-one-stack-out and leave-one-scene-out): `<scratch>/bandladder/octcal_A.md` and
`octcal_B.md` (`$MAGPIE_DATA/_scratch/bandladder`). No runtime code changed.

## Question

Does replacing the fixed white-noise gains `G_CAL` in `octave_x` with `g_k * f_k(ISO)`, where `f_k` is estimated per ISO
from defocused frames, beat the fixed gains at high ISO (mainly 25600 and 51200)?

## Data and protocol

- Labels are PHYSICAL ladder labels (agent-made from the focus stacks): variant A (`labels.csv` of the ladders spike) and
  variant B (z from the box_std peak). They are not human ratings. No user ratings file is read.
- Stacks (variant A): ISO 6400 19, 12800 19 (14 scenes), 25600 14 (10 scenes), 51200 2 (one scene, scene 2). Variant B:
  15 / 15 / 13 / 2.
- Calibration: frames with |c| > 40 px. `f_k` of a stack = sum E_k / sum (g_k * 2 (a mloc + b)) over those frames, with
  the stack's pooled noise line (as `octave_x`). `f_k` of an ISO = mean over its calibration stacks. The CI of `f_k` is a
  2000-draw stack bootstrap.
- Scoring: leave-one-stack-out (LOSO). The held-out stack is scored with `g_k f_k` calibrated on the other stacks of the
  same ISO and zone. A leave-one-scene-out (LOSceneO) check removes both stacks of a scene (same result within 0.02 at
  every cell below; it is impossible at 51200). At 51200 there are two stacks, one scene, so each stack is calibrated on
  the other one: this is a flagged single-stack calibration.
- The reading is the Band Ladder sum of the five burst-relative octave logs, no contrast jitter. Pair metric, bootstrap
  and paired differences as `03_eval.py` (pairs with |dlog2 c| > 0.28, tie 0.5, pooled over stacks, 2000-draw stack
  bootstrap, differences on the same resample). The bootstrap does not carry the calibration uncertainty (LOSO fixes it per
  stack).
- Variants: fixed = `G_CAL`; cal = all five `f_k`; cal01 = `f_0`, `f_1` only; cal0 = `f_0` only; ratio0 = `g_0 * f_0/f_1`
  (octave 0 against octave 1, as eagle measured); const0.88 = eagle's constant on octave 0.
- Floored = frames with P_0 <= 2 sd_0. Counts are given near focus (|c| < 6), middle (6 to 40) and calibration frames
  (|c| > 40). A floor on a defocused frame is expected when octave 0 holds no signal, so the near count is the one that
  matters for ranking and the far count says how much noise is left over after the subtraction.

## Fitted factors f_k per ISO (mean of stacks [95 % CI over stacks]; variant A stacks, 288 px zone, 576 px in brackets)

| ISO | f0 | f1 | f0/f1 |
|---|---|---|---|
| 6400 | 1.012 [0.932, 1.099] (1.044) | 1.062 [0.962, 1.177] (1.117) | 0.95 |
| 12800 | 0.983 [0.924, 1.046] (1.028) | 1.015 [0.947, 1.089] (1.072) | 0.97 |
| 25600 | 0.976 [0.931, 1.013] (1.002) | 1.013 [0.967, 1.054] (1.042) | 0.96 |
| 51200 (2 stacks) | 0.942 [0.940, 0.944] (0.930) | 1.078 [1.071, 1.085] (1.061) | 0.87 |

- f2 (288 px) is 2.64 / 1.67 / 1.27 / 1.16, f3 is 51 / 22 / 8.9 / 1.34 and f4 is 613 / 273 / 132 / 3.5 at 6400 / 12800 /
  25600 / 51200, with wide CIs. The |c| > 40 frames still carry scene signal in the coarse octaves, so only f0 and f1 are
  noise estimates. Using all five (variant `cal`) lowers pair accuracy by 0.05 to 0.09 over all pairs at every ISO with CI
  below 0 (for example 25600, 288 px, all pairs 0.987 to 0.899 [-0.121, -0.058]). Do not calibrate octaves 2 to 4 this way.
- Against eagle's relative measurement: f0/f1 = 0.87 at 51200 (eagle 0.87 to 0.89), 0.96 at 25600 (eagle 0.97 to 0.98),
  0.97 at 12800 (eagle 0.99). They agree. But the absolute f0 against the noise line is 0.94 at 51200, not 0.88, because f1
  is 1.08: the noise line `a m + b` itself under-states octave 1 by 8 % at 51200. A per-ISO octave calibration against
  the line therefore moves g_0 by only 2 to 6 %, not 12 %. The 0.88 is a ratio to octave 1, so it is the `ratio0`
  variant (`f0/f1`, which reproduces 0.87 at 51200 but 0.96 at 25600) that matches eagle's number.
- Per-stack f0 spreads from 0.65 to 1.42 at 6400 (0.71 to 1.39 at 12800, 0.80 to 1.14 at 25600): the stack-to-stack
  spread is larger than the ISO trend, so the mean over stacks is the weak part of the estimate.

## Pair accuracy and floored frames, LOSO, labels A (PHYSICAL agent labels)

Pairs under 6 px, 288 px zone, difference = variant minus fixed with 95 % stack-bootstrap CI. cal0 equals cal01 within
0.001 at every cell shown. All-pair accuracy differences are at most 0.001 for cal01, cal0 and ratio0 and const0.88 at 12800 and
25600 in both zones (CI includes 0 or lies within 0.003).

| ISO (pairs all / lt6) | fixed lt6 | cal01 lt6 d [CI] | ratio0 lt6 d [CI] | const0.88 lt6 d [CI] | floored near/mid/far: fixed | cal01 | ratio0 | const0.88 |
|---|---|---|---|---|---|---|---|---|
| 288, 12800 (19451 / 87) | 0.851 | +0.000 [0, 0] | +0.000 [0, 0] | +0.000 [0, 0] | 14 / 221 / 312 | 11 / 176 / 257 | 9 / 160 / 225 | 3 / 84 / 95 |
| 288, 25600 (14006 / 54) | 0.778 | +0.000 [0, 0] | +0.019 [0, +0.073] | +0.037 [-0.043, +0.122] | 19 / 179 / 245 | 19 / 122 / 163 | 14 / 119 / 158 | 3 / 50 / 42 |
| 288, 51200 (2132 / 5) | 0.400 | +0.000 | +0.000 | +0.000 | 6 / 42 / 52 | 6 / 42 / 49 | 0 / 0 / 0 | 0 / 0 / 0 |
| 576, 12800 (19451 / 87) | 0.816 | +0.011 [0, +0.042] | +0.000 [0, 0] | +0.023 [0, +0.062] | 10 / 136 / 203 | 18 / 194 / 331 | 5 / 108 / 186 | 0 / 35 / 46 |
| 576, 25600 (14006 / 54) | 0.907 | +0.000 [0, 0] | -0.019 [-0.071, 0] | +0.019 [0, +0.058] | 15 / 117 / 160 | 15 / 120 / 161 | 9 / 106 / 149 | 0 / 12 / 5 |
| 576, 51200 (2132 / 5) | 0.800 | -0.200 [-0.500, 0] | -0.200 | -0.200 | 6 / 42 / 52 | 1 / 39 / 48 | 0 / 0 / 0 | 0 / 0 / 0 |

Floored totals (all frames; 288 px, 25600; 666 frames): fixed 443, cal01 304, ratio0 291, const0.88 95. At 576 px:
fixed 292, cal01 296, ratio0 264, const0.88 17. At 288 px, 51200 (100 frames): fixed 100, cal01 97, const0.88 0.
Eagle's 100 / 443 / 292 counts for the fixed gains are reproduced.

Labels B (same protocol; 25600 288 px: 616 frames, 43 pairs under 6 px, 12573 pairs): lt6 fixed 0.744; cal01 +0.000 [0, 0]; ratio0
+0.023 [0, +0.075]; const0.88 +0.000 (eagle: unchanged). 576 px: lt6 fixed 0.907; cal01 +0.000; ratio0 -0.047 [-0.116, 0];
const0.88 +0.000. Floored at 288 px, 25600: fixed 405 (15 / 123 / 267 near/mid/far), cal01 302 (15 / 77 / 210), ratio0 146 (2 / 32 / 112), const0.88 95 (2 / 9 / 84). 12800 and 6400 show lt6 changes of at most +0.019 (const0.88 and
cal01 at 576 px, variant B), always with a CI lower bound of 0.

## Kill criterion

Stated: no pair-accuracy gain under 6 px at 25600 with the paired CI lower bound above 0, AND no drop in the floored count.

- Pair accuracy: no variant has a paired CI lower bound above 0 at 25600 in any zone, either label variant. cal0 and
  cal01 (the honest per-ISO calibration) give +0.000 exactly under 6 px. The accuracy half of the criterion holds.
- Floored count at 25600: cal01 drops it at 288 px (443 to 304) and does not at 576 px (292 to 296). The criterion
  therefore does not fire at 288 px and fires at 576 px. At 288 px the drop is in the middle and calibration frames
  (179 to 122 and 245 to 163 of them); near-focus floors do not change (19 to 19), so the floored drop does not reach
  the frames that are ranked against each other.
- const0.88 gets most of the floored drop (443 to 95 at 288 px, 292 to 17 at 576 px) and +0.019 to +0.037 under 6 px with
  CI lower bounds at or below 0: not significant, 54 pairs. It also floors almost none of the defocused calibration
  frames (far 245 to 42 at 288 px), which means it over-corrects: noise power is read as signal on frames that carry none.

## What this test can and cannot see

- 25600: 54 (A) and 43 (B) pairs under 6 px from 14 and 13 stacks. A change of one or two pairs is a 2 to 4 point
  accuracy change, so the CI lower bounds sit at 0 for any small gain. The test cannot see a gain below about 0.07.
- 51200: two stacks of one scene, 5 (A) or 9 (B) near pairs. This ISO gives floored counts only, not accuracy. Its
  all-pair accuracy differences (+0.013 to +0.019 for cal and cal01 at 288 px, -0.005 to -0.003 at 576 px) come from far
  frames, with CIs from two stacks, and carry no weight.
- Calibration frames are also scored in their held-out stack (all pairs include |c| > 40 frames), but never in their own
  calibration (LOSO). Near pairs (|c| < 6) are never part of the calibration sample.
- The scenes: stacks of one scene share content, so LOSO may leak scene noise statistics; LOSceneO removes this and gives
  the same numbers within 0.02.

## If this were adopted (not made here)

The accuracy result gives no reason to. If wanted anyway: store per-ISO `f_0` (and `f_1`) beside `G_CAL` (a dict keyed
by ISO band, nearest-ISO lookup, from `Exif ISO`), apply `g * f` in `octave_x` for octaves 0 and 1 only, and bump
`BL_V` (`bl1` to `bl2`). The estimator needs |c| > 40 frames, which a field shoot does not have; the factors would be
fixed constants from lab stacks. A cheaper alternative with the same effect on octave 0 is the single ratio
`f_0/f_1`, with the noise-line error understood as a separate defect of `a m + b` at 51200.

## Caveats

- Mean over stacks of ratio-of-sums; one stack with signal left at |c| > 40 raises its f. Per-stack f0 spreads 0.65 to 1.42.
- f_2 to f_4 are scene-contaminated (above), so only octaves 0 and 1 were used outside variant `cal`.
- Two stacks at 51200; the CIs there are not meaningful.
- The noise line (a, b) is the stack's pooled one; a per-frame line changes f.

Reproduce: `export MAGPIE_DATA=<data>; python analysis-scripts/bandladder/07_octave_noise_cal.py A` (and `B`); needs the
`af_features.csv` and `calibration.json` of `01_extract.py` / `02_features.py` and the ladder labels (run time under
1 s).
