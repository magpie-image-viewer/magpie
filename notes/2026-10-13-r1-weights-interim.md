# R1 interim: Fusion Score weights and level cuts against the Pair Rating picks, items 1-30 (eagle, 2026-10-13)

Data: the user's own pairwise picks (**human**), `magpie-data/_scratch/pair-check/picks-3.csv` (1759 rows, read-only copy),
set `magpie-data/pair-sets/rate-2026-10.json` items 1-30. Absolute grades for the limits: the user's own grades (**human**):
`noise_bands.json` near_miss `user_grade` (2026-10-12) first, else the 854-set grade (`merged_v2.csv`, v2 for every row
used here). No agent labels are used anywhere.

Script (one command, rerunnable on the final picks copy):

```sh
cd <repo>   # the magpie checkout
source ../magpie-data/agent-env.sh
$MAGPIE_PY notes/eagle/proto/2026-10-13-r1-weights.py <picks copy>.csv [--items 1-30] [--boot 1000] [--out DIR] [--min-c1 2.0]
```

- Default `--items`: all 46. Item 23 and item 26 are always excluded. Item 27 is run both ways (see section 6).
- Default `--out`: `magpie-data/_scratch/r1-weights`.
- The RAW inputs of all 488 set frames were computed once by this checkout's `af_field.py` (merged11). They are cached in
  `OUT/af` and reused by the final rerun. Delete `OUT/af` to compute them again.
- Output: the full printout, plus `OUT/frames_u.csv` (one row per rated frame: D, u, se, motion, human grade, merged11 p,
  f-number, Airy diameter, burst c1 and D0).
- This run: `magpie-data/_scratch/r1-weights/run-1-30-v2.txt`.

## 1. Answer first

- **Weights: keep merged11.** On the pair-derived truth, no refit beats merged11. Measured leave one burst out, item 27 out
  (section 6), with paired differences against merged11:
  - prior-centred refit B: AUC -0.031 [-0.108, +0.022], within-burst pair accuracy -0.027 [-0.135, +0.052];
  - free refit C: AUC -0.077 [-0.157, -0.003].
  - merged11 itself: AUC 0.836 against the pair-derived sharp/not-sharp truth, within-burst pair accuracy 0.720, and AUC
    0.894 against the user's own grades on the same rows.
  - The data are 204 frames in 22 bursts. That is too few to move a model fitted on 835 rows.
- **Cuts: adopt the decided 0.75 / 0.45 / 0.10, with 0.82 as the strict preset.** On the pair scale, sharp means a disc
  D below L1 = 3.0 px. Purity is the share of a level's frames with D < L1. Reach is the share of the D < L1 frames that
  the level takes.
  - Shipped 0.67: purity 0.892 [0.815, 0.948], reach 0.870.
  - Proposed 0.75: purity 0.897 [0.829, 0.956], reach 0.809.
  - Strict 0.82: purity 0.940 [0.890, 0.979], reach 0.673.
  - Under all three cuts, no frame at D >= L2 (6.75 px) reaches the sharp level.
  - The 0.45 likely cut sits at the user's own sharp/slight boundary: the median D at p 0.45 is 2.9 px.
  - The 0.75 step buys almost no purity on this set. The real strictness step is 0.82.
- **The user's limits on the pair scale:**
  - sharp/slight L1 = 3.02 px [2.67, 3.57];
  - slight/soft L2 = 6.75 px [5.06, 9.93], from only 5 soft frames;
  - 89 graded frames in 10 bursts, burst bootstrap.
  - This confirms the earlier ~3.1 px estimate. The 1.5 px Blur Scale limit agrees with the user's grades on only 0.67 of
    the frames, against 0.89 at 3 px.
- **Diffraction: the pair scale is relative to the burst's base frame, not absolute.** The Airy floor is inside the base.
  `grade_probs` must keep `airy=0`, so do not wire the argument (section 3).
- **Item 27: drop it from the weights fit.** It moves two refit weights by more than their CI half-width. It does not move
  the limits, which have no graded frame in item 27, or the cut table.

## 2. Q1: per-frame pair scale (u, se)

- Fit: the runtime's own replay and fit (`Manager._replay` rules, `fit_bt` with NU 1.0 and PRIOR_SD 5, the `anchor_scale_d0`
  mixture over D0). u = log2 D, where D is the disc diameter in sensor px; se is in log2 units. The per-frame table is in
  the run output and in `frames_u.csv`.
- Burst accounting for items 1-30:
  - Item 1 (b45): only pr2-png rows, so no trusted judgement.
  - Items 23 and 26: excluded (user).
  - Px scale not identified (anchor slope c1 < 2), listed but left out of the fits:
    - item 2 (b34, legacy pr4 only): c1 1.22;
    - item 3 (b23, legacy): c1 1.55;
    - item 21 (b158): c1 2.00, 32 judgements;
    - item 29 (b91): c1 1.55, 32 judgements, still in progress.
  - Kept: 23 bursts, 223 frames, 216 with merged inputs and no motion mark. Without item 27: 22 bursts, 204 frames.
- Per-burst W75 = ln 3 / c1 on the kept bursts: 0.09-0.42 log2. This is consistent with the pooled 0.14 log2 of the second
  check.
- The se has two regimes:
  - Frames clearly blurrier than the base: se 0.3-0.7 log2.
  - Frames as sharp as the base or sharper: se 0.8-6 log2.
  - Cause: D0, the base's own blur, is poorly fixed by the anchors (posterior sd 0.55-1.13 log2 per burst). A frame near
    the base inherits that uncertainty. For grading this does not matter, because these frames sit far below L1 either
    way. It does matter for absolute px values below about 1.5 px, which are not meaningful.
- Motion: user motion marks (pick `motion`) and near-miss grade "motion" leave the focus truth. In items 1-30 these are
  b247 R52_1326, b35 R52_0987, and b95 R52_1403, 1408 and 1410.

## 3. Diffraction verdict

The plan's question: is u absolute blur, so that the Airy diameter must be added to the limits in quadrature, or blur
relative to the burst's sharpest frame?

- By construction, the anchors are the base crop blurred by a disc. The fit places them at hypot(D_a, D0), with D0 a
  nuisance per burst. So u measures blur added to the base, on a disc-equivalent scale, offset by the poorly fixed D0. The
  aperture is the same for every frame of a burst, so its Airy floor is inside the base and inside every frame alike.
- D0 does not follow the aperture:
  - f/7.1 and wider: geometric mean D0 1.40 px over 13 bursts; mean Airy disc 1.49 px.
  - f/8 and narrower: 1.42 px over 14 bursts; mean Airy disc 2.37 px.
  - Most D0 values lie below the physical floor: Airy 1.5-3.1 px (4-sigma disc convention), plus the low-pass filter and
    the pixel aperture. So D0 is a perceptual offset, not a physical total blur.
- The limit model with the Airy term, P(grade) at hypot(L, kappa * airy), negative log-likelihood on 89 graded frames:
  - kappa 0: 36.17. This is the best fit.
  - kappa 0.5: 36.34.
  - kappa 1, the `blurscale` rule: 37.52 (+1.35, LR 2.7).
  - kappa 1.5: 40.79.
  - kappa 2: 45.74.
- Split by aperture, fitted on u directly:
  - L1 3.46 px at f/7.1 and wider (5 bursts);
  - L1 2.90 px at f/8 and narrower (5 bursts).
  - An absolute scale with the Airy disc added would predict the reverse, about 11 % higher at f/10.
- Verdict: relative. Leave `grade_probs(airy=0)`. Either remove the unused argument or document it as deliberately unused.
  Adding the Airy diameter would double-count the floor and would make f/10 frames grade more leniently, which the user's
  grades contradict.
- Caveat: the f-number is confounded with the extender, the ISO (most f/10 frames are park30sep at ISO 10000-12800) and the
  subject. The capture protocol's aperture ladder (Set 6) is the clean test.

## 4. Q2: the user's limits on the pair scale

Model: an ordinal probit, P(grade <= k) = Phi((log2 L_k - u) / sqrt(se^2 + s^2)), where s is the user's grading noise.
Fit by maximum likelihood; CIs from a 1000-replicate burst bootstrap.

- Data: 89 frames graded by the user (**human**) in 10 bursts: 63 sharp, 21 slight, 5 soft. Motion frames are excluded.
- Fitted values:
  - L1 (sharp/slight): 3.02 px [2.67, 3.57].
  - L2 (slight/soft): 6.75 px [5.06, 9.93].
  - s: 0.00 [0.00, 0.17] log2. The pair se already explains the scatter.
- Sharp-over-slight AUC of -u: 0.933. Agreement of "sharp vs not" with the user's grades, by limit:
  - 1.5 px: 0.674;
  - 2.0 px: 0.831;
  - 2.5 px: 0.899;
  - 3.0 px: 0.888;
  - 4.0 px: 0.831.
- L3 (soft/very soft) cannot be identified: no very-soft grade falls in these bursts. The script uses 2 x L2, the Blur
  Scale's ratio. It matters only for the soft level, which is empty here.
- Item 27 does not move L1 or L2: it has no graded frame.

## 5. Q3: weights refit and cuts

Target: the pair-derived probability y = P(D < L1) = Phi((log2 L1 - u) / se). Classes for the cut tables: D against
L1 / L2 / 2 x L2. All numbers below are with item 27 out.

Models, all fitted leave one burst out:
- M0: merged11 as shipped.
- A: recalibration, logit' = a + b x logit_m11.
- B: the merged11 form (bias, noise, 5 inputs, 5 Ln interactions) with an L2 prior centred on the merged11 weights.
  Lambda is chosen by leave-one-burst-out log loss: 10. With item 27 in it was 30.
- C: the same form from zero, lambda 5 (the merged11 recipe).

Leave-one-burst-out results. AUC is pair-derived sharp against not sharp. rho_wb is the mean within-burst Spearman
correlation with -u. pacc is the within-burst pair accuracy over pairs with |du| > 0.28 log2 (2 W75), 711 pairs.

| model | log loss | AUC | rho_wb | pacc | AUC on user grades (88) |
|---|---|---|---|---|---|
| M0 merged11 | 0.632 | 0.836 | 0.511 | 0.720 | 0.894 |
| A recal | 0.546 | 0.816 | 0.511 | 0.720 | 0.880 |
| B prior m11 | 0.561 | 0.806 | 0.432 | 0.693 | 0.831 |
| C free | 0.556 | 0.760 | 0.443 | 0.685 | 0.782 |

Paired differences against M0 (burst bootstrap 95 % CI):
- B: AUC -0.031 [-0.108, +0.022]; pacc -0.027 [-0.135, +0.052].
- C: AUC -0.077 [-0.157, -0.003].
- A: AUC -0.021 [-0.032, -0.008]. A is a monotone map of the logit inside each fold, so the ranking only changes across
  folds.

What the fits say:
- merged11 ranks frames as well as anything fitted here. The pair truth gives no reason to change the weights.
- merged11 is overconfident on the px truth. The recalibration slope is 0.40 [0.24, 0.60] (intercept +0.30): a merged11
  logit of 2 (p 0.88) means P(D < 3 px) of about 0.75.
- Direction of B, a lead for the final rerun and not a result. Every weight is shown as merged11, then B [95 % burst CI]:
  - box inputs down: fa_p 0.42, then 0.07 [-0.16, 0.32]; fa_tile75 1.33, then 0.70 [0.44, 1.10];
  - RAW Detail about held: lum_r2post 1.16, then 1.02 [0.67, 1.37];
  - x_E x Ln negative: 0.03, then -0.23 [-0.40, +0.11].
  - This drift does not improve leave-one-burst-out prediction.

The Blur Estimate on the pair scale, from a weighted fit with 1 / (se^2 + tau^2):
- log2 D = 1.50 - 0.256 x logit_m11, with tau 0.24 log2 of scatter beyond the se.
- Median D at each p, sensor px [burst CI]:
  - p 0.89: 1.95 [1.54, 2.36]
  - p 0.82: 2.16 [1.78, 2.65]
  - p 0.75: 2.33 [1.95, 2.87]
  - p 0.67: 2.50 [2.06, 3.11]
  - p 0.45: 2.93 [2.40, 3.69]
  - p 0.34: 3.18 [2.57, 4.04]
  - p 0.10: 4.18 [3.18, 5.68]
- The whole p range spans only a factor of about 2 in D. merged11 p is a weak absolute px meter, but a good within-burst
  ranker.

Cuts on merged11 p against the pair classes (204 frames, 22 bursts; 95 % burst CI). "Bad" counts sharp-level frames at D >= L2.

| cuts | sharp purity | sharp reach | exact | n sharp | bad |
|---|---|---|---|---|---|
| shipped 0.67 / 0.34 / 0.10 | 0.892 [0.813, 0.950] | 0.870 [0.794, 0.945] | 0.730 | 158 | 0 |
| proposed 0.75 / 0.45 / 0.10 | 0.897 [0.825, 0.954] | 0.809 [0.703, 0.896] | 0.681 | 146 | 0 |
| strict 0.82 / 0.45 / 0.10 | 0.940 [0.883, 0.980] | 0.673 [0.510, 0.837] | 0.613 | 116 | 0 |
| px-mapped 0.32 / 0.008 / 0.000 | 0.866 [0.774, 0.944] | 0.957 [0.879, 1.000] | 0.828 | 179 | 0 |

- Px-mapped cuts: the p at which P(D < L_k | p) = 0.5.
  - The sharp cut is 0.32 [0.08, 0.62] with item 27 out, and 0.42 with it in.
  - So by the median, even the shipped 0.67 is stricter than the user's own 3 px boundary.
  - The L2 and L3 cuts go to about 0: this set has almost no frame beyond 6.75 px.
  - These are the cuts for a "most likely grade" reading. They are not what the user asked for.
- Strictness as purity, on merged11 p:
  - purity >= 0.85 at cut 0.50 (reach 0.93);
  - >= 0.90 at 0.71 (reach 0.85);
  - >= 0.95 at 0.89 (reach 0.54).
- Pick:
  - Default 0.75 / 0.45 / 0.10: sharp-level median D 2.3 px or less; the likely cut at the user's 3 px boundary; purity
    0.90.
  - Strict preset 0.82 / 0.45 / 0.10: median D 2.2 px or less; purity 0.94; reach 0.67.
  - The likely and unsure cuts (0.45, 0.10) cannot be tested on this set. There are only 10 slight-to-soft frames beyond
    L2, and no very soft frame.
- Purity differences between the cut sets overlap in their CIs on 22 bursts. Only 0.82 against 0.67 is a clear step in
  the point estimates (+0.048 purity, -0.20 reach).

## 6. Item 27 sensitivity

Each line gives the value with item 27, then without.
- L1: 3.02, then 3.02. L2: 6.75, then 6.75. Same CIs.
- Cut tables: identical. All 12 item-27 frames are D 3.4-7.8 px with p 0.005-0.28, so merged11 and the pairs agree there.
- Recalibration A: +0.15 + 0.45 x logit, then +0.30 + 0.40 x logit.
- Px-mapped sharp cut: 0.42, then 0.32.
- B lambda: 30, then 10.
- B weights move by more than one CI half-width on fa_tile75 (0.94, then 0.70) and lum_r2post x Ln (0.05, then 0.19). Part
  of this is the lambda change.
- merged11 leave-one-burst-out AUC: 0.868, then 0.836. Item 27 is an easy all-not-sharp burst.
- Item 27's base reads D0 3.0 px. The whole crop reads blurred, which fits the user's "too noisy".
- Verdict, by the user's rule (material change in the fitted weights): drop item 27 from the weights fit. It changes no
  limit and no cut decision.

## 7. What the final rerun needs

1. A fresh read-only copy of picks.csv after the set is done (and after the burst 34 re-rate under pr6). Then run:
   `$MAGPIE_PY notes/eagle/proto/2026-10-13-r1-weights.py <copy> --boot 1000`.
   - The features of all 46 items are cached already.
   - The script prints the item-27 comparison itself. Report the "item 27 out" block as primary.
2. Soft and very-soft frames. L2 rests on 5 soft frames, and L3 on none. The likely and unsure cuts stay untested until the
   set holds 30+ frames beyond 6 px with a human grade.
3. More human grades on the new bursts. The limits use only near-miss and 854 grades, 10 bursts. Items 11-46 have the pair
   scale but mostly no absolute grade. One "sharp / slight / soft" grade per burst base frame from the user would anchor
   every burst's D0 and remove the D0 uncertainty, which is the largest source of se.
4. Kill criteria for a weights refit in the final rerun. Adopt B only if all three hold:
   - its paired leave-one-burst-out AUC and pacc against merged11 both have the lower CI bound above 0;
   - the AUC on the user's own grades does not drop;
   - the 854-set leave-one-burst-out AUC (the merged11 recipe rows) does not drop by more than 0.005.
   Otherwise ship the cuts on merged11 and bump MODEL_V for the levels only.
5. Items 21 and 29 need more judgements (c1 2.0 and 1.55).

## 8. Derived, checked, measured, guessed

- Measured (**human** picks and grades): the per-frame u and se, the limits, the cut tables, the model comparisons.
- Checked numerically:
  - The captured merged inputs reproduce merged11's p exactly (max |diff| 2e-16 over 262 frames).
  - The replay follows the runtime rules (TRUSTED, SAME_CROPS, current crop and part, undo, motion rows).
  - The fit is the runtime's `fit_bt` and `anchor_scale_d0`.
- Derived: the reading of D0 as a perceptual offset, from the construction of the scale and the D0-against-Airy table.
- Guessed or assumed:
  - L3 = 2 L2.
  - The c1 >= 2 inclusion rule.
  - The 0.28 log2 pair gap for pacc (2 W75).
- Caveat: merged11 scores the AF box, while the pair crop sits on the eye, head, zone or AF box. Bursts where these
  differ add scatter to every pooled number. The cat burst, item 16, is the largest case: p 0.05-0.2 against D 0.7-3.4 px.
