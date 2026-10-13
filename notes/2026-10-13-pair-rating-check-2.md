# Pair Rating: second check, pr5-png (eagle, 2026-10-13)

Data: the user's own pairwise picks (**human**), `magpie-data/_scratch/pair-check/picks-2.csv`, 630 rows, copied after
11 bursts of `rate-2026-10.json` (burst 12, park1-b151, in progress). Earlier grades: `noise_bands.json` near_miss
`user_grade` (**human**). Previous check: `notes/2026-10-13-pair-rating-early-check.md` (pr3/pr4). Pipeline: `field/pairs.py`
(pr5-png). Prototypes:
- `notes/eagle/proto/2026-10-13-pair-check-2.py`: ties, repeats, calibration, anchor monotonicity, per-burst fit with the
  runtime's `fit_bt` and `anchor_scale_d0` (200 judgement bootstraps, first half against all), agreement with the
  grades, pooled discrimination profile, pace. Output: `magpie-data/_scratch/pair-check-eagle/check2.txt`.
- `notes/eagle/proto/2026-10-13-motion-aniso.py`: directional G1 x G2 cross power on the pair crop (burst 7).

## 1. Answer first

- pr5 works. Ties on frame-anchor pairs halved, silent repeats are gone, response time halved, calibration passed on
  every burst, the anchors are monotone, and the fit agrees with the user's earlier grades on every near-miss burst
  (AUC 0.86-1.00).
- The user's discrimination step is finer than first estimated: W75 = 0.14 log2 (95 % profile range 0.11-0.22), not
  0.31. The first estimate was pulled down by the dark crops.
- New finding: on the pair scale, the user's earlier sharp/slight boundary sits near 3 px, not at the Blur Scale's
  1.5 px limit. With 1.5 px, bursts of sharp frames (1-2 px) never settle: the frames straddle the limit and run to
  BUDGET.
- Motion: the motion frames (user grade "motion") read as blurred on the pair scale (5.1 and 6.7 px), the same as
  focus-slight frames. The pair method measures blur amount, not cause. Without a per-frame motion flag, motion enters
  the focus ground truth as misfocus.
- Continue as is. Next fixes (section 8): a per-frame motion mark, the stop rule (SE_STOP and the grade limits), and
  NU 1.0.

## 2. Data accounting

- Kept: 591 judgements (pr3/pr4 200, pr5 391). Excluded: 5 pr2-png rows (b45), 17 undo rows and the 17 picks they
  removed. No `unratable` / `ratable` rows, and the `note` column is empty on every row.
- Bursts (set order):
  - 2 b34, 3 b23, 4 b9: pr3/pr4 only (not re-rated under pr5). R52_0854+2 (not in the set): pr4.
  - 5 b280 (R52_1910+12): 13 pr4 rows (legacy anchors) and 71 pr5 rows.
  - 6 b192, 7 b247, 8 b35, 9 b67, 10 b243, 11 b326: pr5 only.
  - 12 b151: 8 pr5 rows, in progress.
- In pr5 the anchor base is not the registration reference: it is the frame of the calibration pairs (the machine
  reading's choice). The prototype takes it from the first pr5 rows.

## 3. Did pr5 work?

Ties and repeats (old = pr3/pr4, 200 judgements; pr5, 391):
- Ties overall: 0.21 then 0.16.
  - Frame against anchor: 22 / 123 (0.18) then 17 / 199 (0.085).
  - Frame against frame: 20 / 77 (0.26) then 47 / 192 (0.245). These are true near-equal frames; the gap skip
    (GAP_MIN) did not lower this rate.
- Second judgements of a pair: 71 (0.35) then 33 (0.08). 16 of the 33 are the planned calibration repeats, so the
  random repeats are about 17 / 391 = 0.043, close to the 0.05 design.
- Repeat outcome, pr5: same 25, tie against pick 5, flip 3. Decisive-only consistency 24 / 27 = 0.89 (old 35 / 44 =
  0.80).

Calibration (base against anchors 4.2 and 6, twice each):
- Pass on 8 of 8 pr5 bursts, 4 / 4 base wins every time, no tie. Over all pr5 judgements, the base beat anchors 1.5-6
  in 40 of 40 (it lost one of two against anchor 1.0).
- Sensible: on a crop the content gate passed, a base of D0 1.1-2.2 px against 4.2 px is 1.0-1.9 log2, which is 7-14
  W75. The calibration only catches presentation failures of the b34 kind (dark, featureless), and no such burst has
  been rated under pr5 yet. Cost: 4 judgements per burst, about 1 s each.

Anchor monotonicity (BT strengths by D, pr5 anchors):
- b192: 1.5 -1.1, 3 -2.2, 4.2 -3.3, 6 -3.6, 8.5 -3.4 (one inversion at the floor; rank rho -0.90).
- b247: 1 +4.1 (3 judgements), 1.5 0.0, 2.1 +0.7, 3 +0.2, 4.2 -2.8, 6 -2.9 (rho -0.83).
- b35: 1.5 +2.7, 2.1 +2.0, 3 +1.1, 4.2 +0.5, 6 -1.8, 8.5 -4.4 (monotone, rho -1.00).
- b67: 1.5 +0.6, 2.1 -0.4, 3 -1.8, 4.2 -2.6, 6 -3.6, 8.5 -3.3 (1 judgement on 8.5; rho -0.94).
- b243: 1 +0.9, 1.5 +0.9, 2.1 -0.4, 3 -2.1, 4.2 -4.0, 6 -4.0 (rho -0.94).
- b326 (all-sharp control): every anchor -2.1 to -2.4, rho -0.43. This is saturation, not reversal: every frame beat
  every anchor.
- b280: pr5 anchors 1.5 / 4.2 / 6 only, all at the floor (-2.9 to -3.3).
- Model-free, pr5, other frames against anchors (frame / tie / anchor): D 1.0 4/0/5, 1.5 17/4/12, 2.1 12/4/10,
  3.0 19/2/6, 4.2 18/2/4, 6.0 23/5/1, 8.5 9/0/0. Monotone.

Judgements per frame:
- Graded bursts: 8-12 judgements per frame (each pick counts for two items), 6.1-7.2 picks per frame. Most frames
  reach BUDGET 10; the se stop almost never fires.
- The all-sharp control b326 stopped at 28 picks (2.8 per frame): the streak stop (STREAK_STOP 10) works on bursts
  whose grades do not move.
- Why the se stop does not fire: the 80 % bands have a median width of 0.6-1.3 log2 at 10 judgements, so se(log2 D)
  is about 0.25-0.5. SE_STOP 0.25 is at the edge of reach.

## 4. Per burst

Runtime fit (`fit_bt`, `anchor_scale_d0`, D0 fitted, NU 0.5). px = the frame's own disc diameter, sensor px; [80 %
bootstrap band]; "half" = the fit on the first half of the judgements. Grades: the user's earlier grades (**human**).
Level and es_rel: the set's older af_field cache (model, not human). Base marked *.

park1-b280 (R52_1910+12, ISO 4000, 84 judgements, c1 2.0, D0 1.1): every frame graded sharp; px 0.64-1.59. 11 of 12
at or under 1.5 px. Not settled: half against all, median 0.71 log2, max 1.23. 10 of 12 bands straddle 1.5 px. This
is expected for a burst of equal frames around the 1.5 px limit.

park1-b192 (R52_0337+12, ISO 8000, 61, c1 2.0, D0 1.2): sharp-over-slight AUC 0.86 (7 sharp, 3 slight).
- Sharp: 0339* 0.78, 0342 0.23, 0343 0.43, 0346 0.40, 0348 0.22, 0341 1.15 (1 judgement), 0340 2.31 [1.00-3.75].
- Slight: 0344 1.01, 0345 1.74, 0347 2.34.
- Discordant: 0340 (sharp) against 0344 (slight). Half against all: median 0.29 log2.

park1-b247 (R52_1325+5, ISO 400, burst 7, 36, c1 4.0, D0 1.5): see section 6.
- 1329* 1.62 sharp, 1325 2.27 sharp, 1328 3.80 slight, 1327 5.12 slight, 1326 5.13 motion.
- AUC sharp over slight 1.00. Settled (half against all, max 0.33 log2).

park30sep-b35 (R52_0984+12 window, ISO 12800, zone part, 55, c1 4.8, D0 2.2): AUC 1.00.
- 0990* and 0991 sharp at 2.3-2.6.
- Slight 4.4-7.2 (0989, 0992-0995). Soft 0988 8.1. Motion 0987 6.7.
- Half against all, median 0.35 log2; 0989 moved from 8.2 to 4.6.

park30sep-b67 (R52_1214+12, ISO 10000, 84, c1 2.5, D0 1.2): AUC 1.00.
- Ten sharp frames at 1.2-1.75 px.
- Slight: 1218 3.2, 1217 5.6.
- All 12 bands straddle 1.5 px. The burst ran to BUDGET.

park1-b243 (R52_1288+7, ISO 400, 48, c1 3.8, D0 1.1): AUC 1.00.
- Sharp: 1288* 1.1, 1290 1.3, 1294 1.1, 1289 1.45, 1292 2.4, 1291 3.3.
- Slight: 1293 4.5.

park1-b326 (R52_3041+12, all-sharp control, ISO 2000, 28): no grades. px 0.24-1.73. Streak stop at 2.8 picks per
frame; wide bands (2.2 log2) and a poor first half are acceptable for a control.

park1-b151 (in progress, 8): calibration passed; nothing else to read yet.

Legacy bursts, refit with D0 fitted (old anchors only):
- b9: c1 6.6, D0 1.9. Sharp 1.6-2.4 except 9583 (3.6). Slight 3.1-3.7. AUC 0.87.
- b34: c1 0.76, rank rho of the anchors +0.14. Still not identified.
- b23: c1 1.1, 18 judgements. Not identified.

Pooled grade boundary (pr5 bursts and b9; 43 sharp, 16 slight frames, 9 bursts; motion and soft excluded):
- Sharp-over-slight AUC of px: 0.94.
- Agreement with the grade at the limit: 1.5 px 40 / 59, 2.5 px 54 / 59, 3.0 px 54 / 59. The best limit is 3.1 px
  (0.92).
- So the user's earlier "slight" corresponds to a disc of about 3 px or more on the pair scale. The Blur Scale's
  first limit (1.5 px) sits inside the user's sharp cluster.
- Caveat: the earlier grades used another protocol (whole-frame review), and the absolute px level of a burst rests on
  its fitted D0.

Bursts that never settle:
- b280 and b67: sharp frames cluster at 1-2 px across the 1.5 px limit, and the grade posterior cannot reach 0.9. Both
  ran to BUDGET.
- b326: wide bands, but the streak stop is right there.
- b34 and b23 (legacy): presentation-limited, not re-rated.

merged11 levels: not computed. No merged11 cache covers these frames, and a scratch run was outside the time box. The
set's older af_field levels call 1218, 0992, 1327 and 1326 "sharp", but the user grades them slight, slight, slight and
motion. On the pair scale they read 3.2, 4.4, 5.1 and 5.1 px. es_rel against the grades: AUC 1.00 on b192, b35, b67 and
b243, 0.67 on b247.

## 5. Discrimination step

- Model: Davidson BT. Anchors of a group sit at t = -c1 log2 hypot(D, D0_group), and the group's base frame at
  -c1 log2 D0_group. D0 per burst and group on a grid of 0.5-6 px; frames free; profile over c1 and nu.
- pr5 bursts (8): c1 10, nu 1.0, 95 % c1 5-16, so W75 = ln 3 / c1 = 0.11 log2 (0.07-0.22).
- All 12 bursts: c1 8 (5-10), W75 0.14 log2 (0.11-0.22).
- Previous estimate: 0.31 (0.18-0.44), from 4 bursts, 3 of them dark or featureless.
- Per burst, best c1 4-16, all CIs overlapping. b192 is the lowest (4).
- The lower bound on c1 (5) is robust. The upper end rests partly on near-separated data: the base won 40 of 40
  against anchors of 1.5 px or more.
- Meaning: on a crop with detail, the user tells apart discs about 10 % different in size at 75 %. The ladder spacing
  of 0.5 log2 is 3.5 W75, so adjacent anchors are almost always resolved. The frame-against-frame pairs carry the fine
  information.
- The runtime fit gives lower per-burst c1 (2.0-4.8). PRIOR_SD 3 shrinks the saturated anchors toward 0, and NU 0.5
  is below the fitted 1.0. The frames' ranking does not change, but px differences inside a burst may be compressed or
  stretched by this, up to about a factor 2 (guess, not checked).

## 6. Burst 7 (park1-b247, ISO 400) and motion

- The user's earlier grade marks 1326 "motion". On the pair scale it reads 5.13 [4.0-6.3] px, the same as 1327 (5.12,
  slight) and above 1328 (3.80, slight). The b35 motion frame 0987 reads 6.7 px, in the range of its slight frames.
- So the motion frame stands out from the sharp frames (1.6-2.3 px), but not from the focus-slight frames. The pair
  judgement is "which is blurrier". Motion and defocus land on one axis, so motion confounds the focus scale by design.
- Directional RAW check (G1 x G2 cross power in 8 orientation sectors, 0.03-0.15 and 0.08-0.2 cycles per sensor px,
  each frame against 1329):
  - 1325: loss -0.65 / -0.54 log2, anisotropy 2.7 / 4.8 stops.
  - 1326: loss -0.71 / -0.99 log2, anisotropy 1.5 / 3.1 stops.
  - 1327 and 1328: loss -0.1 to -0.7 log2, anisotropy 0.8-1.4 stops.
  - Every frame loses most power in the 68-90 deg frequency sectors.
- The loss is shared by the frame the user calls sharp (1325). With 5 frames and pose change, this test cannot tell
  motion from scene change. It is inconclusive, not a negative.
- 1327 and 1328 may also hold motion: the user named "some shots". The pair data cannot tell.
- Consequence: these frames must not enter a focus ground truth as misfocus. Mark them (section 7, item 1).

## 7. Pace and projection

- Response time (the page's ms):
  - pr5: median 2.0 s (IQR 1.3-3.1 s); 2 % over 20 s.
  - Before (pr3/pr4): median 3.6 s; 7 % over 20 s.
- Wall clock inside bursts (gaps capped at 60 s): 3.0 s per pick over the pure pr5 bursts (312 picks in 15.6 min).
- Whole pr5 session: 391 picks in 30 min (22:01-22:31 UTC), 4.6 s per pick, with burst opening and renders included.
- Picks per frame: 6-7 on graded bursts, about 3 on all-sharp controls.
- Left: 35 bursts with 356 registered frames by the README count. pr5 registers more frames than the README probe
  (b280 12 against 7, b192 10 against 5), so assume 360-430 frames.
- At about 5.5 picks per frame, that is 2000-2400 picks. At 3.0-4.6 s per pick: about 100-180 min, so 2-3 h in
  sessions.

## 8. Recommendations

1. **Continue as is.** pr5 meets every check of the first note's list that could be tested.
2. **Per-frame motion mark.** Add a key on the pair page, for example M, that marks a frame "motion" (a picks row with
   `pick=motion` and the frame in `a`; the `note` column is unused so far).
   - The fit keeps the frame's judgements. A focus ground truth built from the pairs excludes or separately labels
     marked frames.
   - Test: on b247 and b35 the user marks 1326 and 0987. Their px stays as it is, and they leave the focus ground
     truth.
3. **Stop rule.**
   - Set SE_STOP to 0.4. At BUDGET 10, se is 0.25-0.5, so 0.25 rarely fires.
   - Keep the grade-posterior stop, but make its limits a setting. Until the boundary is confirmed, use the observed
     user boundary of about 3 px as the first limit for the stop only (not for the shipped Blur Scale).
   - Expected: b280 and b67 stop after about 5 picks per frame, not 7.
   - Test: replay picks-2 with the new rule and count the picks saved. Kill: the grades at the stop must not differ
     from the full-data grades on more than 1 frame in 10.
4. **NU 1.0** (fitted 1.0 in both checks), and **PRIOR_SD 5** so that saturated anchors are not pulled to 0.
   - Test: per-burst c1 moves toward the pooled 8-10, and the frame ranking is unchanged (rank rho >= 0.95).
5. **Re-rate b34 under pr5 at the end of the set.** It is the open test of the exposure gain and the content gate
   (first note: c1 > 0.3 on b34).
6. **Grade limits.**
   - Do not change LIMITS (1.5, 3, 6) yet.
   - After 20 graded bursts, refit the sharp/slight boundary on the pair scale with a burst bootstrap.
   - If it stays near 3 px, the Blur Scale's first limit is too strict against the user's own grading.

## 9. Derived, checked, measured, guessed

- Measured (**human** picks and grades):
  - Ties, repeats, calibration, anchor tables.
  - Per-burst fits, the pooled profile, the grade boundary.
  - Pace.
- Checked numerically:
  - The G1 x G2 shift sign of the directional test, on the data (the right sign gives the larger positive high-band
    cross power).
  - The runtime fit reproduced through `field/pairs.py` functions.
- Derived: the calibration's margin in W75 units, the se reach at BUDGET 10.
- Guessed:
  - The effect of NU and PRIOR_SD on the px spread (factor up to 2).
  - The projected frame count (360-430).
  - The picks saved by the stop-rule change.
- Not done: merged11 levels for these frames.
