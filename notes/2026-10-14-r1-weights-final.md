# R1 final: Fusion Score weights and level cuts against the full Pair Rating set (eagle, 2026-10-14)

Data:
- Picks: the user's own pairwise picks (**human**), `magpie-data/_scratch/pair-check/picks-4.csv` (2767 rows, 47 burst keys;
  read-only copy).
- Set: `pair-sets/rate-2026-10.json`, all 46 items.
- Absolute grades: the user's own grades (**human**), near-miss `user_grade`, else the 854-set v2 grade.
- No agent labels.

Script and output:
- Script: `notes/eagle/proto/2026-10-13-r1-weights.py`.
- Command: `$MAGPIE_PY notes/eagle/proto/2026-10-13-r1-weights.py ../magpie-data/_scratch/pair-check/picks-4.csv --boot 1000`.
- Output: `magpie-data/_scratch/r1-weights/run-final.txt`.
- Per-frame table: `magpie-data/_scratch/r1-weights/frames_u.csv`.
- Interim note: `notes/2026-10-13-r1-weights-interim.md` (method, definitions).

## 1. Verdicts

- **Weights: keep merged11.** The kill rule fails. Both paired CIs against merged11 must be above 0 for a refit to ship;
  the prior-centred refit B gives:
  - AUC -0.016 [-0.046, +0.009];
  - within-burst pair accuracy -0.013 [-0.066, +0.021];
  - AUC on the user's grades 0.865, against 0.898 for merged11.
  - The free refit C is worse: AUC -0.051 [-0.096, -0.010].
- **The box-edge lead held in direction, but it buys nothing.** B, item 27 out, against merged11:
  - fa_tile75: 0.84 [0.52, 1.15] against 1.33;
  - fa_p: 0.14 [0.01, 0.30] against 0.42.
  - Both CIs exclude the merged11 values, but leave-one-burst-out prediction does not improve.
  - The lower box weights change the calibration of p against px, not the ranking. merged11 is overconfident on px:
    recalibration slope 0.40 [0.24, 0.60].
- **Cuts: the only cut set that reaches sharp-level purity 0.90 is the strict 0.82.** Purity is the share of
  sharp-level frames with D < L1 = 3.0 px. Each line gives purity, then reach, both with 95 % burst CI, then the
  median D at the sharp cut:
  - shipped 0.67 / 0.34 / 0.10: 0.874 [0.786, 0.934], 0.838 [0.769, 0.921], 2.67 px;
  - decided default 0.75 / 0.45 / 0.10: 0.881 [0.802, 0.942], 0.771 [0.685, 0.840], 2.52 px;
  - strict 0.82 / 0.45 / 0.10: 0.902 [0.801, 0.959], 0.654 [0.547, 0.758], 2.37 px;
  - no merged11 cut reaches purity 0.95.
- Pick:
  - Ship 0.82 / 0.45 / 0.10 as the default if the user accepts a sharp reach of 0.65. That follows his "lean strict"
    rule.
  - Otherwise keep the decided 0.75 default, with 0.82 as the strict preset. 0.75 gains only +0.007 purity over 0.67.
  - All CIs overlap at 38 bursts.
  - The 0.45 likely cut sits at the user's boundary: median D 3.06 px [2.67, 3.55] at p 0.45.
  - The unsure cut 0.10 has median D 4.12 px [3.29, 4.95]. It is not testable against L2 (17 frames beyond L2, no very
    soft).
  - With weights unchanged only LEVELS move, so bump MODEL_V for the levels only.
- **Limits on the pair scale** (90 graded frames in 11 bursts: 63 sharp, 22 slight, 5 soft; burst bootstrap):
  - L1 (sharp/slight): 3.02 px [2.67, 3.56].
  - L2 (slight/soft): 6.90 px [5.28, 10.45].
  - L3: not identifiable (no very-soft grade); 2 x L2 = 13.8 px by the Blur Scale ratio, an assumption.
  - User grading noise s: 0.
  - Sharp-over-slight AUC of -u: 0.936.
  - Agreement of "sharp vs not" with the grades: 0.68 at 1.5 px, 0.89 at 3 px.
  - The new bursts added almost no absolute grades: the limits rest on the same near-miss and 854 frames as the interim.
- **Diffraction: unchanged. The pair scale is relative to the base, so `grade_probs` keeps airy 0.**
  - D0 by aperture: geometric mean 1.43 px at f/7.1 and wider (29 bursts; Airy disc 1.51 px), 1.42 px at f/8 and
    narrower (14 bursts; Airy disc 2.37 px).
  - Limit model nll by kappa: 0 36.55; 1 37.95; 2 46.09.
  - L1 on u: 3.46 px at f/7.1 and wider, 2.90 px at f/8 and narrower. Adding the Airy disc would predict the reverse.
  - Still confounded with the extender and ISO. Capture Set 6 is the clean test.
- **Item 27: no longer material, so keep it.**
  - L1 and L2 are unchanged; lambda of B is 30 both ways.
  - Every B weight moves by 0.41 CI half-widths or less (the largest is lum_z2_log10 x Ln).
  - The cut tables are identical, and the px-mapped sharp cut moves 0.49 to 0.45.
  - This reverses the interim verdict: at 22 bursts item 27 moved two weights, at 38 bursts it does not.
  - The numbers below are the item-27-out block, as asked. The item-27-in block agrees within the rounding shown.

## 2. Burst accounting

- Fitted: 38 bursts, 347 frames (merged inputs, no motion mark), item 27 out. With item 27: 39 bursts, 359 frames.
- Excluded:
  - item 23 (skipped, occluded);
  - item 26 (unreliable, user; 5 rows plus an `unratable` calibration mark);
  - item 1, park30sep b45 `R52_1084+3` (5 pr2-png rows only, an untrusted pipeline, so no data).
- No px scale (anchor slope c1 < 2), listed but not fitted:
  - item 2, b34: c1 1.22. **The b34 re-rate is not in picks-4.** Its key holds only the 94 old pr4-png rows.
  - item 3, b23: c1 1.55 (legacy).
  - item 21, b158: c1 2.00.
  - item 29, b91: c1 1.55.
- Partial burst: item 37 (park1-b2, `R52_6487+12`) has 8 judgements, mostly calibration, and one rated frame. It enters the
  fits with that one frame and no within-burst pair; harmless.
- Items 15 and 40 (AF point, static leaf) are kept. Their picks are valid ground truth for the AF-box model, the px scale
  and the discrimination step.
- The R52_0854+2 key is not a set item and is ignored.
- Per-burst W75 on the fitted bursts: 0.09-0.42 log2.

## 3. Item-27-out block (leave one burst out, target P(D < L1))

| model | log loss | AUC | rho | rho_wb | pacc (1257 pairs) | AUC on user grades (89) |
|---|---|---|---|---|---|---|
| M0 merged11 | 0.691 | 0.827 | 0.535 | 0.561 | 0.769 | 0.898 |
| A recal (+0.08 + 0.40 x logit) | 0.585 | 0.817 | 0.511 | 0.561 | 0.769 | 0.893 |
| B prior m11, lambda 30 | 0.602 | 0.811 | 0.531 | 0.518 | 0.757 | 0.865 |
| C free, lambda 5 | 0.605 | 0.776 | 0.455 | 0.521 | 0.755 | 0.836 |

Paired against M0 (burst bootstrap 95 % CI):
- A: AUC -0.010 [-0.018, -0.005].
- B: AUC -0.016 [-0.046, +0.009]; rho -0.004 [-0.075, +0.070]; pacc -0.013 [-0.066, +0.021].
- C: AUC -0.051 [-0.096, -0.010]; pacc -0.014 [-0.077, +0.025].

Weights. Each line gives merged11, then B [95 % burst CI]:
- bias: 0.28, then 0.07 [-0.33, 0.44].
- w_noise: 0.43, then 0.46 [0.24, 0.63].
- fa_p: 0.42, then 0.14 [0.01, 0.30].
- fa_tile75: 1.33, then 0.84 [0.52, 1.15].
- lum_r2post: 1.16, then 1.04 [0.81, 1.26].
- lum_z2_log10: 0.14, then -0.02 [-0.16, 0.15].
- x_E: 0.07, then -0.09 [-0.44, 0.23].
- fa_p x Ln: 0.16, then 0.16 [-0.03, 0.28].
- fa_tile75 x Ln: -0.67, then -0.70 [-0.89, -0.48].
- lum_r2post x Ln: 0.08, then 0.08 [-0.07, 0.23].
- lum_z2_log10 x Ln: 0.28, then 0.15 [0.04, 0.30].
- x_E x Ln: 0.03, then -0.14 [-0.31, 0.09].

Blur Estimate on the pair scale:
- Fit: log2 D = 1.569 - 0.215 x logit_m11, scatter tau 0.47 log2 beyond the se.
- Median D by p, sensor px [burst CI]:
  - p 0.89: 2.17 [1.81, 2.70]
  - p 0.82: 2.37 [2.02, 2.88]
  - p 0.75: 2.52 [2.18, 2.99]
  - p 0.67: 2.67 [2.33, 3.15]
  - p 0.45: 3.06 [2.67, 3.55]
  - p 0.34: 3.28 [2.83, 3.80]
  - p 0.10: 4.12 [3.29, 4.95]
- Over the full p range, D changes by only a factor of about 2. merged11 p ranks frames inside a burst well (pacc 0.77),
  but it is a weak absolute px meter.

Cuts on merged11 p (347 frames; pair classes 240 / 90 / 17 / 0):

| cuts | purity | reach | exact | n sharp | sharp-level frames at D >= L2 |
|---|---|---|---|---|---|
| 0.67 / 0.34 / 0.10 | 0.874 [0.786, 0.934] | 0.838 [0.769, 0.921] | 0.654 | 230 | 1 |
| 0.75 / 0.45 / 0.10 | 0.881 [0.802, 0.942] | 0.771 [0.685, 0.840] | 0.582 | 210 | 1 |
| 0.82 / 0.45 / 0.10 | 0.902 [0.801, 0.959] | 0.654 [0.547, 0.758] | 0.524 | 174 | 1 |
| px-mapped 0.45 / 0.004 / 0.000 | 0.841 [0.768, 0.898] | 0.925 [0.867, 0.975] | 0.793 | 264 | 3 |

- The sharp cut by purity target:
  - purity >= 0.85: cut 0.57 (reach 0.89);
  - purity >= 0.90: cut 0.82 (reach 0.65);
  - purity >= 0.95: no cut reaches it.
- The px-mapped sharp cut, where P(D < L1 | p) = 0.5, is 0.45 [0.22, 0.64]. It equals the likely cut.

## 4. Open after R1

1. Re-rate b34 under pr6 for the open presentation test. The re-rate rows are missing from picks-4.
2. Collect absolute grades for the new bursts and for soft or very-soft frames.
   - L2 rests on 5 soft frames, and L3 is unknown.
   - One user grade per burst base frame would fix each burst's D0 (posterior sd about 1 log2, the largest part of se).
3. Box-edge weights: revisit only with an absolute-px target on the 854-set rows. On this set they change the calibration,
   not the ranking.
4. The diffraction question stays open until capture Set 6 (the aperture ladder).

## 5. Derived, checked, measured, guessed

- Measured (**human** picks and grades): every number above.
- Checked:
  - The captured inputs reproduce merged11 p exactly (406 frames).
  - The replay follows the runtime rules.
  - The bootstrap seed is fixed, so the run is reproducible.
- Derived: D0 as a perceptual offset, which is why the scale is relative.
- Assumed:
  - L3 = 2 x L2;
  - the c1 >= 2 rule;
  - the 0.28 log2 gap for pacc.
- Caveat: merged11 scores the AF box, while the pair crop may sit on the eye, head or zone, which adds scatter.

## 6. picks-5 update (2026-10-14)

Data and runs:
- Picks: `picks-5.csv`, the user's own picks (**human**). Item 2 (park30sep b34) now has 43 pr6-png picks on the eye crop, as
  well as the 94 old pr4-png picks on the head crop.
- The runtime replay keeps only the burst's current crop and part, so the pr4 rows drop out, as they do in the viewer.
- User addendum: item 2 is semi-unreliable. It is left out of the limit fit, and the weights and cuts are reported with
  and without it.
- New script options: `--limit-exclude` (default `2`) and `--sens` (the sensitivity item).
- Outputs, in `magpie-data/_scratch/r1-weights/`:
  - `run-picks5.txt`: before the addendum, item 2 inside the limit fit;
  - `run-picks5-s2.txt`: item 2 in and out;
  - `run-picks5-s27.txt`: item 27 in and out, with item 2 out of the limits.
- Shipped default cuts: 0.82 / 0.45 / 0.10 (MODEL_V merged11s, the user's decision).

What changed against the final:
- **Item 2 now has a px scale.** c1 2.81 (W75 0.39 log2), D0 1.19 px, 6 rated frames:
  - R52_0974 (base): 0.91 px;
  - R52_0973: 1.41 px;
  - R52_0972: 2.58 px;
  - R52_0971: 5.28 px;
  - R52_0970: 11.6 px;
  - R52_0969: 17.1 px.
- The soft pair (0969, 0970) agrees with the user's grades (soft).
- The rest contradicts them. The user's earlier grades (**human**) call 0974 slight and 0971 sharp, which is the reverse of
  the pair scale.
- With item 2 inside the limit fit, the sharp-over-slight AUC of -u drops from 0.936 to 0.889, and agreement at L1 drops
  from 0.889 to 0.854. Leaving it out is consistent with the data, not only with the user's call.
- **Limits** (item 2 out of the fit): unchanged from the final.
  - L1 3.02 px [2.64, 3.52].
  - L2 6.90 px [5.20, 9.58].
  - L3: still unknown (2 x L2 = 13.8 px is an assumption).
  - Diffraction: unchanged (nll by kappa: 0 36.55, 1 37.95).
- **Weights: still keep merged11.** The kill rule fails with and without item 2, with item 27 in. Each item gives the
  value with item 2 in, then without it:
  - merged11 leave-one-burst-out AUC: 0.843, then 0.842.
  - merged11 within-burst pair accuracy: 0.758 both ways (1312 and 1297 pairs).
  - Refit B against merged11, AUC: -0.015 [-0.045, +0.006], then -0.015 [-0.044, +0.011].
  - Refit B against merged11, pair accuracy: -0.018 [-0.076, +0.020], then -0.020 [-0.087, +0.018].
  - Every B weight moves by 0.08 CI half-widths or less between in and out.
  - Box-edge lead, unchanged: fa_tile75 0.82 [0.53, 1.14], fa_p 0.14 [0.01, 0.32], against merged11's 1.33 and 0.42.
  - Item 27 stays immaterial: B weight moves are 0.38 CI half-widths or less.
- **Cuts on merged11 p** (item 2 in, then item 2 out; purity = share of the sharp level under L1, 95 % burst CI):

| cuts | purity | reach |
|---|---|---|
| 0.67 / 0.34 / 0.10 | 0.872 [0.792, 0.941], then 0.874 | 0.840, then 0.838 |
| 0.75 / 0.45 / 0.10 | 0.879 [0.799, 0.940], then 0.881 | 0.774, then 0.771 |
| 0.82 / 0.45 / 0.10 (shipped) | 0.899 [0.819, 0.963], then 0.902 [0.797, 0.962] | 0.658 [0.545, 0.775], then 0.654 |

- One sharp-level frame sits at D >= L2 under every cut set.
- With item 2 in, purity 0.90 is first reached at 0.84 (reach 0.63) instead of 0.82. The shipped 0.82 sits at the purity
  0.90 edge: 0.899 with item 2, 0.902 without. Not a reason to move it.
- Median D at the cuts, unchanged within 0.05 px: p 0.82 2.40 px [1.98, 2.80]; p 0.45 3.13 px; p 0.10 4.26 px.
