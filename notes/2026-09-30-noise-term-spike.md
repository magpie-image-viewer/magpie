# Noise term spike: ISO against measured noise in the Fusion Score (2026-09-30)

Throwaway spike, numbers only. No runtime code changed, no version constant bumped. Script: `analysis-scripts/merged/fit_noise_term.py` (header marked throwaway). Decision it feeds: adopt the best noise variant as `merged3` if it is non-inferior to the ISO model (paired leave-one-burst-out AUC difference against M0, burst-bootstrap 95 % CI lower bound above -0.01, no ISO band losing more than 0.02 by point estimate); kill if the CI upper bound is below 0. The spike does not decide.

## Data

- Table: the study table of the merged-model fit (854 labelled frames, 47 bursts, one R5 Mark II body). Labels are the user's ratings as stored in that study's table (a scratch copy; the live ratings file was not read). Positive = graded sharp; frames tagged no subject / wrong part were already dropped.
- Main-model rows, as the runtime qualifies them (ISO >= 1600, both RAW features): 804 frames, 469 sharp, 43 bursts. The 50 frames below ISO 1600 (4 bursts, all sharp) go to the J5 fallback and are out of scope. No row lacks a RAW feature in this table.
- `fa_sn`: from the table, present on all 804. `noise_ref`: the table has no such column, so the script re-measured both with the current runtime library measurement (cpp box backend, no RAW step) on the same CR3 files, read only; all 854 frames measured, none missing. `fa_sn` re-measured equals the table value on 720 of 854 frames; 134 differ by more than 1e-4 (85 by more than 0.05, largest 1.08), cause not investigated (the two values correlate at 0.9955; the differences are spread over 16 bursts, 26 of the 134 at ISO 10000). The primary run uses the table `fa_sn` (what the Noise Gate was calibrated on) and the re-measured `noise_ref`; a sensitivity run uses the re-measured `fa_sn` for everything (same provenance). Both are given below where they differ.

## Protocol

Numpy L2 logistic, lambda 5 on the standardised weights, bias unpenalised; z = clip((x - mu) / sd, -6, 6), median fill. Leave-one-burst-out out-of-fold logits for all five models refitted in one loop on the same rows. 2000 burst-level bootstrap resamples, the same resamples for every model; paired differences against M0.

- M0: `L = log2(ISO / 1600)`, refitted in the loop.
- M1: `Ln = log2(fa_sn / s0)`, s0 = median `fa_sn` of the 247 ISO 1600 frames = 2.6589 (fixed constant), in the main term and in every interaction.
- M2: M1 with `Ln` clipped to the training [p2, p98] of `Ln` in each fold. Full-fit limits: -0.472 to 1.319, that is `fa_sn` 1.92 to 6.64 (sensitivity run: -0.395 to 1.319, `fa_sn` 2.02 to 6.64).
- M3: M1 with `noise_ref` in place of `fa_sn`, own s0 = 1.7641 (median `noise_ref` of the ISO 1600 frames).
- M4: M0 and M1 terms together (information only).

## Results (table `fa_sn`, out of fold)

Frozen merged2 coefficients on the same 804 rows: AUC 0.9225 (in sample); on all 854 rows with J5 below ISO 1600: 0.9298 (in sample, the study's 0.930). M0 refitted out of fold reaches 0.9007 (a different quantity: out of fold, main model only).

AUC pooled [95 % CI]; paired difference against M0 [95 % CI]:

- M0: 0.9007 [0.8698, 0.9285]
- M1: 0.8872 [0.8534, 0.9164]; -0.0136 [-0.0321, +0.0035]
- M2: 0.8878 [0.8544, 0.9169]; -0.0129 [-0.0307, +0.0032]
- M3: 0.8822 [0.8463, 0.9154]; -0.0185 [-0.0417, +0.0009]
- M4: 0.8964 [0.8652, 0.9249]; -0.0043 [-0.0079, -0.0012]

Per ISO band, AUC (difference against M0, point estimate). Band 1600-5000: n 603, 334 sharp. Band >= 6400: n 201, 135 sharp.

- M0: 0.9095, 0.8747
- M1: 0.9061 (-0.0034), 0.8677 (-0.0071)
- M2: 0.9064 (-0.0032), 0.8715 (-0.0033)
- M3: 0.9038 (-0.0058), 0.8603 (-0.0145)
- M4: 0.9053 (-0.0042), 0.8697 (-0.0051)

Band difference CIs: M2 1600-5000 [-0.0174, +0.0075], >= 6400 [-0.0393, +0.0203].

Per `fa_sn` tercile (edges 2.85 and 3.77; 268 frames each; sharp 133, 138, 198), AUC low / mid / high:

- M0: 0.930, 0.898, 0.846
- M1: 0.908, 0.903, 0.824
- M2: 0.909, 0.903, 0.826
- M3: 0.906, 0.900, 0.816
- M4: 0.922, 0.898, 0.840

Within-burst pair accuracy (difference against M0 [CI]); log loss:

- M0: 0.9310; 0.3911
- M1: 0.9332 (+0.0022 [-0.0144, +0.0127]); 0.4133
- M2: 0.9321 (+0.0011 [-0.0156, +0.0116]); 0.4116
- M3: 0.9283 (-0.0027 [-0.0154, +0.0060]); 0.4220
- M4: 0.9301 (-0.0009 [-0.0043, +0.0028]); 0.4002

Calibration, out-of-fold share sharp per band at BANDS 0.90 / 0.70 / 0.40 (n): sharp, likely, unsure, soft.

- M0: 0.957 (186), 0.817 (208), 0.584 (149), 0.130 (261)
- M1: 0.935 (155), 0.831 (237), 0.617 (149), 0.133 (263)
- M2: 0.941 (152), 0.836 (238), 0.616 (151), 0.129 (263)
- M3: 0.946 (147), 0.819 (243), 0.618 (152), 0.141 (262)
- M4: 0.951 (182), 0.827 (208), 0.584 (149), 0.140 (265)

Sensitivity (re-measured `fa_sn` everywhere): M1 -0.0113 [-0.0290, +0.0044], M2 -0.0125 [-0.0302, +0.0034], M3 -0.0185 [-0.0417, +0.0009] (unchanged, it does not use `fa_sn`), M4 -0.0028 [-0.0064, +0.0004]; pooled AUC M1 0.8894, M2 0.8882, M4 0.8980. Per-band M2 -0.0022 and -0.0030. Same ordering.

Against the decision rule as written (for the record, not a verdict): the lower bound of M1 and M2 (-0.032, -0.031) is below -0.01; no band loses more than 0.02 (largest M3 at >= 6400, -0.0145); no upper bound is below 0.

## Can this test see the benefit

(a) Ln and L on these rows: correlation 0.657 (`fa_sn`; 0.671 re-measured) and 0.784 (`noise_ref`). Slope of `log2(fa_sn)` on `log2(ISO)`: 0.296 (0.318 for `noise_ref`), so 8 stops of ISO carry only 2.4 stops of JPEG noise here. The JPEG noise is also far from a function of ISO: the spread inside one ISO is large. `fa_sn` p10 / median / p90 (n, bursts):

- ISO 1600: 2.31 / 2.66 / 3.76 (247, 8)
- ISO 2500: 2.16 / 3.00 / 3.60 (48, 7)
- ISO 3200: 3.03 / 3.49 / 4.04 (205, 10)
- ISO 5000: 2.52 / 3.82 / 4.84 (56, 5)
- ISO 8000: 3.46 / 4.61 / 4.95 (112, 8)
- ISO 10000: 3.85 / 4.70 / 5.65 (47, 4)
- ISO 12800: 5.07 / 6.33 / 6.81 (35, 3)

(other ISO values hold fewer than 25 frames; all in the JSON). ISO 12800 holds 3 bursts, 14 sharp frames. The noise level is mostly a burst-level property (few bursts per ISO), so both terms act as a between-burst offset on 43 bursts; one body cannot separate "noise" from "ISO" beyond that. The portability gain (another sensor, another JPEG engine) cannot be seen here at all.

(b) Extrapolation tests (out-of-fold AUC; the same paired bootstrap):

- Leave one ISO value out (10 folds), pooled AUC, difference against M0 [CI], log loss, mean absolute calibration error: M0 0.8929, 0.4032, 0.0212; M1 0.8719 (-0.0210 [-0.0545, +0.0078]), 0.4401, 0.0018; M2 0.8754 (-0.0175 [-0.0499, +0.0096]), 0.4336, 0.0035; M3 0.8663 (-0.0266 [-0.0669, +0.0070]), 0.4519, 0.0040; M4 0.8873 (-0.0056 [-0.0123, -0.0000]), 0.4153, 0.0231. Mean within-ISO AUC: M0 0.9222, M1 0.9180, M2 0.9176, M3 0.9145, M4 0.9153. Per held-out ISO, AUC M0 / M2 at 4000: 0.850 / 0.825, 5000: 0.857 / 0.818, 8000: 0.910 / 0.925, 12800: 0.901 / 0.918; at 1600: 0.922 / 0.927 (ISO 6400 holds 7 frames, all AUC 1.0).
- Fit on ISO 1600-5000, predict >= 6400 (the closest proxy for a noisier body; 201 frames in 4 ISO values, ISO 6400 holding 7 of them): pooled AUC M0 0.8487, M1 0.8229, M2 0.8356, M3 0.8474, M4 0.8301; differences against M0: M1 -0.0258 [-0.131, +0.082], M2 -0.0131 [-0.114, +0.087], M3 -0.0013 [-0.099, +0.104], M4 -0.0186 [-0.042, -0.006]. Log loss M0 0.4746, M1 0.5862, M2 0.5767, M3 0.6831; mean absolute calibration error M0 0.072, M1 0.188, M2 0.196, M3 0.271. Mean within-ISO AUC (ISO >= 6400): M0 0.9015, M1 0.9265, M2 0.9291, M3 0.9268. So the noise terms rank better inside one noise level when extrapolating (+0.025 to +0.028) but their predicted probabilities are much worse calibrated (the ISO term carries the level, `noise` a smaller extrapolated step). Sensitivity run: same picture.

(c) Effective per-feature weights of the full fits (weight of the standardised feature, `w_i + w'_i t`; order fa_p, es, fa_tile75, fa_hf, fa_ob, lum_r2post, lum_z2_log10; then the intercept):

- M0 at ISO 12800 (L = 3): -0.92, -0.39, +0.50, +0.84, -0.52, +1.78, +1.06; intercept +1.72
- M0 at ISO 25600 (L = 4, the ISO twice as high): -1.40, -0.73, +0.36, +1.01, -0.83, +2.06, +1.42; intercept +2.44
- M2 at the ISO 12800 median `fa_sn` 6.33 (Ln = 1.25): -0.63, -0.26, +0.74, -0.01, +0.36, +1.90, +1.12; intercept +0.66
- M2 at twice that noise: the term clips at 1.319 (`fa_sn` 6.64), so the weights barely move: -0.67, -0.28, +0.73, -0.02, +0.37, +1.94, +1.17; intercept +0.69. Unclipped (M1, Ln = 2.25): -1.20, -0.56, +0.50, -0.05, +0.45, +2.40, +1.69; intercept +1.22.

M0 still has negative fa_p and es weights at ISO 12800 (the straight line overshoots, as the brief says); the M2 weights for fa_p and es are smaller in size but also negative. The clip makes M2 saturate at the noise of the noisiest training frames: it guards extrapolation and gives up the correction exactly where a noisier body would need it.

## Case check (stack0929 R52_9900 to R52_9908)

Not in the 854 rows. Scored with each model's full fit from the stored row inputs of a scratch analysis of those nine frames (ISO 12800, `fa_sn` 4.72 to 4.94, `noise_ref` 3.68 to 3.87). No burst pass ran, so `es` is missing and takes the median; the numbers are not the viewer's values. p, in frame order 9900 to 9908:

- M0: 0.002, 0.101, 0.849, 0.082, 0.900, 0.009, 0.002, 0.053, 0.003
- M2: 0.008, 0.200, 0.910, 0.125, 0.867, 0.011, 0.002, 0.089, 0.010
- M3: 0.006, 0.189, 0.924, 0.113, 0.875, 0.007, 0.002, 0.080, 0.009
- frozen merged2: 0.002, 0.119, 0.868, 0.095, 0.902, 0.009, 0.003, 0.067, 0.005

The noise here is below the ISO 12800 median of the labelled set (6.33). Against M0, the noise models raise p on the frames M0 scores low (9901: 0.101 to 0.200 under M2) and lower it slightly on 9904 (0.900 to 0.867). Under BANDS (0.90, 0.70, 0.40), 9902 moves from 0.849 to 0.910 (likely to sharp under M2 and M3) and 9904 from 0.900 to 0.867 (sharp to likely under M2 and M3); no other frame changes band (the low-p frames stay soft). The frozen merged2 puts 9902 at 0.868 and 9904 at 0.902. No labels exist for these frames here, so nothing says which is right.

## Flags

- The pooled AUC with a noise or ISO term is mostly a between-burst offset correction (fewer than 6 bursts per ISO value above 3200 except ISO 8000). Noise and ISO are both burst-level on 43 bursts, and only 3 bursts sit at ISO 12800, so the comparison has little power (CI width 0.035 for the paired difference).
- `fa_sn` is a JPEG-engine quantity (this body, this picture style); its s0 is a body-specific constant. A second body with another engine would need its own s0; `noise_ref` (M3) has the same property. Neither spike variant tests that.
- Possible overlap: the JPEG-side features may already be normalised by the library noise estimate, and `fa_hf` and the RAW features may partly encode noise, so the test may partly measure information the model already has. Not checked here.
- The secondary set (high-ISO stacks, agent labels) was not run: no cheap labelled Fusion inputs were at hand.
- Unverified: why 134 `fa_sn` values differ between the table and the re-measurement; the nine-frame case-check inputs come from an older scratch cache; the study table comes from an earlier job's scratch, not from the repository; numbers use the current library, not the one at original fit time; `--measure` was run through a separate scratch copy, not the script's own path.

## Reproduce

    python analysis-scripts/merged/fit_noise_term.py --table <merged_v2.csv> --ref <ref.csv> --measure     # writes ref.csv (needs sharplib, CR3s)
    python analysis-scripts/merged/fit_noise_term.py --table <merged_v2.csv> --ref <ref.csv> --stack <cache.json> --out <result.json> [--sn remeasured]

Bootstrap: 2000 burst resamples, seed 0.
