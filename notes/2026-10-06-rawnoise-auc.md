# Rawnoise AUC on the user's ratings (2026-10-06)

Branch `rawnoise-auc`. Scripts (throwaway spike code, `analysis-scripts/rawnoise/`): `auc_v2feat.py` (RAW Detail v2 features on the 360 base frames, Test E of `2026-10-06-rawdetail-v2-spike.md`), `auc_analyze.py` (all tables below), `auc_sheets.py` (contact sheets). Outputs under `$MAGPIE_SCRATCH/rawnoise/auc/`: `results.md` (this data), `auc_strata.csv`, `lobo_oof.csv`, `v2feat.csv`, `sheets/sheet1..5.jpg` + `index.csv`.

**Caution.** The labels are the user's own ratings (human), frozen copy of the viewer rating log 2026-10-06, last row per file, 359 of 360 base frames rated (one unrated). The base is SELECTED for JPEG/RAW disagreement (plus 60 controls), not a random sample: no AUC here is a population AUC, and the class mix (sharp 182, slight 59, soft 32, verysoft 16, motion 25, nosubject 24, wrongpart 21) is a product of the selection. No verdict is given; numbers only.

## Protocol as run

- Join: base `folder_file` == ratings `file`. Primary: sharp = 1; slight + soft + verysoft = 0; motion, nosubject, wrongpart dropped. Secondary A: motion also 0. Secondary B: scores sharp 3, slight 2, soft 1, verysoft 1 (the ">=" read as a tie), Spearman and Kendall tau-b.
- AUC: Mann-Whitney, ties half. CI: burst bootstrap, unit `bid`, 2000 resamples, percentile 95 %. Paired differences use the same resamples. Same rows for every feature in a table (rows finite for all); the row count is printed per table. Pooled primary table uses 285 rows (es, fa_ob, r2 missing on a few frames); the strata table uses 289.
- Sign a priori: higher = sharper for every sharpness feature, including `es` and `fa_ob` (observed AUC < 0.5 then means the opposite sign: `fa_ob` 0.277, so low `fa_ob` goes with sharp here). Noise features (`fa_sn`, `noise_sigma`, `noise_ratio`, `a_frame`, `iso`, `box_w`) are reported as-is (higher = noisier; the other sign is 1 - AUC).
- Strata: ISO bands, box width (embedded-JPEG px), direction (controls = agree_sharp + agree_soft). Kill check: AUC only where the stratum has >= 30 negatives (and >= 5 of each class); else counts only.
- v2 features: `rawdetail_v2.py` as the v2 note, pool key (camera model, ISO, shutter mode, bit depth) with the gain `a` pooled by median over these 360 frames (all R5 Mark II, 14-bit; 357 Electronic, 3 Electronic First Curtain; many keys hold 1-30 frames, so several pooled gains rest on few frames). `r2post_v2`, `z_B2_v2`, `z_REF_v2`, `raw_tr2` (T64 tile ratio), `neg_raw_sigma` (= -blur sigma; only states measured 261 and lowerbound 31 have a value, 67 unknown, so it is scored on its covered rows), v2 detail state (detail 257, lowsnr 67, nodetail 35), `a_frame` (the frame's own gain, a noise level from the RAW). `lum_r2post` from the v2 run matched the base column (checked on the first row).
- Models: numpy ridge logistic, lambda 1.0 on standardised features (clip +-6, train-median fill, intercept free), leave-one-burst-out, primary labels, 286 rows, 155 bursts. (a) lum_r2post + lum_z2_log10; (b) a + ln noise_sigma; (c) r2post_v2 + log10 max(z_B2_v2, 0.3) + raw_tr2 + ln a_frame; (d) J5 (fa_p, es, fa_tile75, fa_hf, fa_ob); (e) d + v1 RAW pair; (e2) e + Ln main effect and interactions (Ln from fa_sn as in `field/merged.py`). The model sets are my reading of the brief: raw_tr2 enters (c) median-filled; `neg_raw_sigma` is left out (coverage).
- Timings (per-frame `perf_counter` inside the workers, 6 workers, page cache warm from earlier base runs, so not cold-disk decode): decode median 74 ms (p90 114), noise estimate 24 ms (p90 46), compute 9 ms (p90 89, includes v1); the whole 360-frame run took 12 s wall (the script's own clock).
## Reading aid (my observations of the tables, not a verdict)

- Pooled primary AUC: mg_p_all 0.826, lum_z2_log10 (= z_B2) 0.823, z_B2_v2 0.814, z_REF_v2 0.783, z_REF 0.777, fa_tile75 0.764, j5_logit 0.761, neg_raw_sigma 0.752 (covered rows), r2post_v2 0.750, raw_proxy 0.727, raw_tr2 0.706 (covered), lum_r2post 0.677. The CIs are wide (about +-0.07); lum_z2 beats lum_r2post paired (+0.145 [0.063, 0.234]); j5_logit is not separated from any single RAW feature except lum_r2post's gap to mg_p_all.
- RAW features rank by contrast evidence (z) better than by the ratio (r2post): both v1 and v2. Contrast evidence also tracks scene contrast; this set cannot tell blur from low-contrast subjects.
- Noise as-is: fa_sn 0.454, noise_sigma 0.488, ISO 0.349, a_frame 0.344 (sharp frames are not the noisier ones; sharp frames sit at lower ISO). Within raw_sharp_jpeg_soft, not-sharp frames have LOWER fa_sn / noise_ratio than sharp ones (MW 0.40 and 0.25), higher ISO (0.57) and a_frame (0.58) within CI of 0.5. Strata AUC of fa_sn as-is for rated sharp: raw_sharp_jpeg_soft 0.60 [0.49, 0.71] (sharp frames slightly noisier), jpeg_sharp_raw_soft 0.26 [0.10, 0.46] (sharp frames less noisy).
- Direction: raw_sharp_jpeg_soft rated sharp (RAW right) 0.63 [0.54, 0.72], n 155 usable; jpeg_sharp_raw_soft sharp (JPEG right) 0.64, i.e. RAW right 0.36 [0.23, 0.50], n 87.
- LOBO: a 0.813, b 0.811, c 0.810, d (J5) 0.788, e 0.814, e2 0.804; all paired differences vs d include 0; by ISO band only 1600-5000 shows a gap (a 0.82, d 0.65), with wide CIs.

Caveats: ratings include "slight" as negative (59 of 107 negatives); the user's frame choice and framing differ by direction and folder; folders are confounded with bursts and bodies' ISO. Frozen ratings include motion/nosubject/wrongpart, excluded from primary because they are not focus ratings.

Contact sheets of the 102 raw_sharp_jpeg_soft frames rated not sharp (all six non-sharp classes; sorted by rating then lum_r2post high to low; 6 x 4 tiles of 200 px AF-box crops, labels: rating, frame, fa_sn, ISO, box width, lum_r2post, r2post_v2): `$MAGPIE_SCRATCH/rawnoise/auc/sheets/sheet1.jpg` ... `sheet5.jpg`.

Not verified: the contact sheets were only glanced at (sheet 1: slight frames, many look plausible-sharp at tile size); no check of the rating-log last-row rule beyond using file order; Kendall CI uses the first 500 of the 2000 resamples; no multiple-comparison correction; the pool `a` for sparse keys.

---

# Full result tables (copy of `results.md`)

# Rawnoise AUC on user ratings (selected disagreement base)

HUMAN ratings (the user's own), frozen copy, last row per file. SELECTED set: frames picked for JPEG/RAW disagreement, so
AUCs are not population AUCs. Bootstrap unit = bid (burst), 2000 resamples, percentile 95 % CI. Sign a priori: higher = sharper
for every sharpness feature (es and fa_ob included, observed AUC < 0.5 means the opposite sign); noise features as-is (higher = noisier).

n rows joined: 359 of 359 base frames; bursts: 184
ratings: sharp 182, slight 59, soft 32, verysoft 16, motion 25, nosubject 24, wrongpart 21; other: 0

v2 states (all rows): detail 257, lowsnr 67, nodetail 35
blur sigma states: lowerbound 31, measured 261, unknown 67
raw_tr2 finite: 356; missing values per feature: fa_ob 4, es 5, r2 2

## Pooled AUC, PRIMARY: sharp vs slight+soft+verysoft
rows 285, positives 180, negatives 105, same rows for every feature

| feature | AUC [95% CI] | d vs j5_logit [CI] | d vs lum_r2post [CI] |
|---|---|---|---|
| j5_logit | 0.761 [0.676, 0.832] | - | 0.084 [-0.037, 0.206] |
| lib_p | 0.744 [0.651, 0.825] | -0.017 [-0.068, 0.034] | 0.067 [-0.058, 0.185] |
| fa_tile75 | 0.764 [0.687, 0.831] | 0.003 [-0.023, 0.034] | 0.087 [-0.028, 0.207] |
| fa_hf | 0.706 [0.615, 0.782] | -0.055 [-0.127, 0.015] | 0.029 [-0.100, 0.150] |
| fa_ob | 0.277 [0.196, 0.369] | -0.484 [-0.628, -0.317] | -0.401 [-0.513, -0.265] |
| es | 0.742 [0.668, 0.809] | -0.019 [-0.083, 0.045] | 0.065 [-0.049, 0.189] |
| mg_p_all | 0.826 [0.752, 0.884] | 0.065 [-0.007, 0.147] | 0.149 [0.078, 0.231] |
| raw_proxy | 0.727 [0.636, 0.802] | -0.034 [-0.147, 0.077] | 0.049 [0.016, 0.084] |
| lum_r2post | 0.677 [0.584, 0.759] | -0.084 [-0.206, 0.037] | - |
| lum_z2_log10 | 0.823 [0.752, 0.883] | 0.061 [-0.017, 0.145] | 0.145 [0.063, 0.234] |
| z_B2 | 0.823 [0.752, 0.883] | 0.061 [-0.017, 0.145] | 0.145 [0.063, 0.234] |
| z_REF | 0.777 [0.703, 0.844] | 0.015 [-0.062, 0.097] | 0.099 [-0.015, 0.219] |
| r2 | 0.644 [0.543, 0.737] | -0.117 [-0.245, 0.010] | -0.033 [-0.058, -0.013] |
| r2post_v2 | 0.750 [0.665, 0.820] | -0.011 [-0.108, 0.089] | 0.073 [0.005, 0.147] |
| z_B2_v2 | 0.814 [0.740, 0.875] | 0.052 [-0.025, 0.132] | 0.136 [0.048, 0.226] |
| z_REF_v2 | 0.783 [0.707, 0.851] | 0.022 [-0.052, 0.097] | 0.106 [-0.004, 0.221] |
| fa_sn (as-is, higher = noisier) | 0.454 [0.356, 0.546] | -0.307 [-0.443, -0.157] | -0.223 [-0.345, -0.097] |
| noise_sigma (as-is, higher = noisier) | 0.488 [0.398, 0.581] | -0.273 [-0.398, -0.133] | -0.189 [-0.300, -0.072] |
| noise_ratio (as-is, higher = noisier) | 0.632 [0.548, 0.712] | -0.130 [-0.245, -0.003] | -0.046 [-0.144, 0.062] |
| a_frame (as-is, higher = noisier) | 0.344 [0.248, 0.444] | -0.417 [-0.554, -0.263] | -0.333 [-0.468, -0.190] |
| iso (as-is, higher = noisier) | 0.349 [0.255, 0.449] | -0.412 [-0.548, -0.263] | -0.328 [-0.460, -0.184] |
| box_w (as-is, higher = noisier) | 0.559 [0.477, 0.639] | -0.202 [-0.289, -0.110] | -0.118 [-0.239, 0.010] |

## Pooled AUC, SECONDARY A: sharp vs slight+soft+verysoft+motion
rows 309, positives 180, negatives 129, same rows for every feature

| feature | AUC [95% CI] | d vs j5_logit [CI] | d vs lum_r2post [CI] |
|---|---|---|---|
| j5_logit | 0.739 [0.664, 0.811] | - | 0.076 [-0.035, 0.197] |
| lib_p | 0.736 [0.654, 0.813] | -0.003 [-0.053, 0.046] | 0.073 [-0.038, 0.195] |
| fa_tile75 | 0.744 [0.674, 0.812] | 0.005 [-0.020, 0.033] | 0.081 [-0.027, 0.203] |
| fa_hf | 0.669 [0.590, 0.744] | -0.071 [-0.139, -0.001] | 0.005 [-0.105, 0.125] |
| fa_ob | 0.276 [0.197, 0.358] | -0.464 [-0.604, -0.321] | -0.388 [-0.492, -0.276] |
| es | 0.746 [0.682, 0.810] | 0.006 [-0.052, 0.065] | 0.082 [-0.027, 0.202] |
| mg_p_all | 0.820 [0.758, 0.873] | 0.080 [0.011, 0.153] | 0.156 [0.090, 0.235] |
| raw_proxy | 0.713 [0.631, 0.785] | -0.026 [-0.138, 0.080] | 0.050 [0.019, 0.082] |
| lum_r2post | 0.664 [0.574, 0.741] | -0.076 [-0.197, 0.035] | - |
| lum_z2_log10 | 0.798 [0.732, 0.857] | 0.059 [-0.026, 0.139] | 0.134 [0.066, 0.215] |
| z_B2 | 0.798 [0.732, 0.857] | 0.059 [-0.026, 0.139] | 0.134 [0.066, 0.215] |
| z_REF | 0.747 [0.678, 0.815] | 0.008 [-0.066, 0.086] | 0.084 [-0.018, 0.199] |
| r2 | 0.637 [0.542, 0.719] | -0.103 [-0.228, 0.015] | -0.027 [-0.046, -0.010] |
| r2post_v2 | 0.727 [0.652, 0.792] | -0.012 [-0.112, 0.084] | 0.064 [0.008, 0.129] |
| z_B2_v2 | 0.794 [0.733, 0.855] | 0.054 [-0.023, 0.132] | 0.130 [0.055, 0.221] |
| z_REF_v2 | 0.753 [0.683, 0.820] | 0.013 [-0.056, 0.089] | 0.089 [-0.008, 0.206] |
| fa_sn (as-is, higher = noisier) | 0.496 [0.409, 0.584] | -0.243 [-0.378, -0.113] | -0.168 [-0.286, -0.046] |
| noise_sigma (as-is, higher = noisier) | 0.531 [0.440, 0.613] | -0.208 [-0.344, -0.074] | -0.133 [-0.238, -0.021] |
| noise_ratio (as-is, higher = noisier) | 0.627 [0.543, 0.705] | -0.112 [-0.230, 0.001] | -0.037 [-0.122, 0.059] |
| a_frame (as-is, higher = noisier) | 0.406 [0.314, 0.500] | -0.334 [-0.472, -0.190] | -0.258 [-0.390, -0.124] |
| iso (as-is, higher = noisier) | 0.412 [0.321, 0.507] | -0.327 [-0.466, -0.187] | -0.251 [-0.380, -0.119] |
| box_w (as-is, higher = noisier) | 0.543 [0.469, 0.625] | -0.196 [-0.280, -0.109] | -0.120 [-0.228, 0.002] |

## Partial-coverage features (raw_tr2, -blur sigma; blur state measured or lowerbound only), PRIMARY, covered rows only
rows 250 (pos 171, neg 79); reference features on the same rows

| feature | AUC [95% CI] | d vs j5_logit [CI] | d vs lum_r2post [CI] |
|---|---|---|---|
| raw_tr2 | 0.706 [0.609, 0.792] | -0.040 [-0.163, 0.090] | -0.015 [-0.082, 0.046] |
| neg_raw_sigma | 0.752 [0.661, 0.838] | 0.006 [-0.100, 0.119] | 0.032 [-0.041, 0.108] |
| j5_logit | 0.746 [0.653, 0.832] | - | 0.025 [-0.095, 0.135] |
| lum_r2post | 0.721 [0.629, 0.803] | -0.025 [-0.135, 0.095] | - |
| r2post_v2 | 0.714 [0.621, 0.802] | -0.032 [-0.149, 0.095] | -0.007 [-0.041, 0.024] |
| raw_proxy | 0.740 [0.647, 0.824] | -0.006 [-0.117, 0.109] | 0.020 [-0.009, 0.047] |

- raw_tr2 alone covered rows 286 (pos 182, neg 104): AUC 0.720 [0.630, 0.801]; j5_logit 0.755 [0.671, 0.830] on the same rows
- neg_raw_sigma alone covered rows 250 (pos 171, neg 79): AUC 0.752 [0.661, 0.838]; j5_logit 0.746 [0.653, 0.832] on the same rows

## Strata, PRIMARY labels (AUC only when >= 30 negatives and >= 5 of each class; else counts only)

rows finite for all shown features: 359 of 359

| stratum | rows | pos | neg | j5_logit | fa_tile75 | mg_p_all | raw_proxy | lum_r2post | lum_z2_log10 | r2post_v2 | z_B2_v2 | fa_sn | noise_sigma | a_frame |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| pooled | 289 | 182 | 107 | 0.76 [0.68, 0.83] | 0.76 [0.69, 0.83] | 0.83 [0.76, 0.89] | 0.73 [0.65, 0.81] | 0.68 [0.59, 0.77] | 0.82 [0.75, 0.88] | 0.75 [0.68, 0.83] | 0.81 [0.75, 0.87] | 0.45 [0.36, 0.55] | 0.48 [0.40, 0.58] | 0.34 [0.24, 0.44] |
| ISO lt1600 | 68 | 50 | 18 | counts only | counts only | counts only | counts only | counts only | counts only | counts only | counts only | counts only | counts only | counts only |
| ISO 1600-5000 | 99 | 66 | 33 | 0.66 [0.46, 0.81] | 0.68 [0.50, 0.81] | 0.73 [0.57, 0.85] | 0.65 [0.47, 0.80] | 0.62 [0.43, 0.78] | 0.82 [0.69, 0.92] | 0.80 [0.67, 0.90] | 0.81 [0.68, 0.91] | 0.60 [0.45, 0.75] | 0.63 [0.46, 0.77] | 0.48 [0.28, 0.65] |
| ISO ge6400 | 122 | 66 | 56 | 0.75 [0.63, 0.86] | 0.73 [0.61, 0.84] | 0.85 [0.76, 0.93] | 0.83 [0.72, 0.91] | 0.78 [0.67, 0.88] | 0.85 [0.74, 0.93] | 0.78 [0.66, 0.87] | 0.83 [0.71, 0.91] | 0.49 [0.37, 0.61] | 0.57 [0.43, 0.72] | 0.21 [0.13, 0.33] |
| box_w <= 300 | 165 | 97 | 68 | 0.72 [0.60, 0.82] | 0.72 [0.60, 0.81] | 0.82 [0.73, 0.89] | 0.79 [0.69, 0.87] | 0.75 [0.64, 0.84] | 0.84 [0.75, 0.91] | 0.79 [0.69, 0.87] | 0.83 [0.75, 0.90] | 0.53 [0.41, 0.65] | 0.61 [0.50, 0.72] | 0.35 [0.24, 0.49] |
| box_w > 300 | 124 | 85 | 39 | 0.83 [0.73, 0.92] | 0.84 [0.75, 0.92] | 0.85 [0.75, 0.93] | 0.64 [0.49, 0.78] | 0.60 [0.43, 0.75] | 0.79 [0.68, 0.88] | 0.71 [0.58, 0.83] | 0.79 [0.68, 0.89] | 0.41 [0.26, 0.56] | 0.36 [0.22, 0.51] | 0.34 [0.20, 0.48] |
| direction raw_sharp_jpeg_soft | 155 | 98 | 57 | 0.69 [0.57, 0.80] | 0.71 [0.59, 0.82] | 0.79 [0.68, 0.88] | 0.74 [0.63, 0.84] | 0.65 [0.53, 0.76] | 0.81 [0.71, 0.89] | 0.74 [0.63, 0.84] | 0.78 [0.68, 0.87] | 0.60 [0.49, 0.71] | 0.61 [0.49, 0.72] | 0.42 [0.30, 0.55] |
| direction jpeg_sharp_raw_soft | 87 | 56 | 31 | 0.81 [0.68, 0.91] | 0.79 [0.65, 0.88] | 0.80 [0.66, 0.90] | 0.75 [0.58, 0.87] | 0.70 [0.52, 0.84] | 0.76 [0.60, 0.89] | 0.72 [0.54, 0.86] | 0.76 [0.61, 0.89] | 0.26 [0.10, 0.46] | 0.17 [0.08, 0.30] | 0.20 [0.09, 0.34] |
| direction controls | 47 | 28 | 19 | counts only | counts only | counts only | counts only | counts only | counts only | counts only | counts only | counts only | counts only | counts only |

Strata, SECONDARY A (motion counted negative):

| stratum | rows | pos | neg | j5_logit | fa_tile75 | mg_p_all | raw_proxy | lum_r2post | lum_z2_log10 | r2post_v2 | z_B2_v2 | fa_sn | noise_sigma | a_frame |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| pooled | 314 | 182 | 132 | 0.74 [0.67, 0.81] | 0.74 [0.68, 0.81] | 0.82 [0.76, 0.88] | 0.72 [0.64, 0.79] | 0.67 [0.58, 0.74] | 0.80 [0.73, 0.86] | 0.73 [0.66, 0.79] | 0.79 [0.73, 0.85] | 0.49 [0.41, 0.58] | 0.53 [0.44, 0.61] | 0.40 [0.31, 0.49] |
| ISO lt1600 | 84 | 50 | 34 | 0.87 [0.78, 0.95] | 0.87 [0.79, 0.95] | 0.86 [0.77, 0.94] | 0.51 [0.35, 0.67] | 0.50 [0.34, 0.67] | 0.69 [0.56, 0.82] | 0.59 [0.44, 0.75] | 0.78 [0.67, 0.88] | 0.41 [0.26, 0.57] | 0.46 [0.32, 0.61] | 0.33 [0.19, 0.47] |
| ISO 1600-5000 | 105 | 66 | 39 | 0.67 [0.50, 0.81] | 0.68 [0.53, 0.81] | 0.75 [0.61, 0.85] | 0.66 [0.50, 0.79] | 0.61 [0.43, 0.76] | 0.81 [0.69, 0.90] | 0.77 [0.63, 0.87] | 0.80 [0.68, 0.90] | 0.61 [0.47, 0.75] | 0.63 [0.47, 0.76] | 0.42 [0.25, 0.58] |
| ISO ge6400 | 125 | 66 | 59 | 0.74 [0.61, 0.85] | 0.73 [0.59, 0.83] | 0.86 [0.76, 0.93] | 0.83 [0.72, 0.91] | 0.79 [0.68, 0.88] | 0.85 [0.75, 0.93] | 0.78 [0.66, 0.87] | 0.83 [0.72, 0.91] | 0.49 [0.38, 0.61] | 0.58 [0.45, 0.72] | 0.22 [0.13, 0.33] |
| box_w <= 300 | 178 | 97 | 81 | 0.68 [0.56, 0.78] | 0.68 [0.56, 0.77] | 0.80 [0.72, 0.87] | 0.77 [0.67, 0.85] | 0.73 [0.63, 0.82] | 0.82 [0.73, 0.89] | 0.77 [0.68, 0.85] | 0.81 [0.72, 0.88] | 0.56 [0.45, 0.68] | 0.64 [0.54, 0.74] | 0.42 [0.31, 0.55] |
| box_w > 300 | 136 | 85 | 51 | 0.83 [0.75, 0.91] | 0.84 [0.77, 0.91] | 0.86 [0.78, 0.93] | 0.64 [0.51, 0.76] | 0.60 [0.46, 0.73] | 0.76 [0.67, 0.85] | 0.70 [0.57, 0.80] | 0.78 [0.67, 0.86] | 0.45 [0.30, 0.59] | 0.41 [0.29, 0.55] | 0.37 [0.25, 0.50] |
| direction raw_sharp_jpeg_soft | 173 | 98 | 75 | 0.67 [0.57, 0.77] | 0.68 [0.58, 0.78] | 0.79 [0.69, 0.87] | 0.75 [0.66, 0.83] | 0.65 [0.55, 0.75] | 0.79 [0.70, 0.86] | 0.73 [0.64, 0.82] | 0.78 [0.69, 0.85] | 0.64 [0.55, 0.74] | 0.66 [0.56, 0.76] | 0.49 [0.38, 0.60] |
| direction jpeg_sharp_raw_soft | 91 | 56 | 35 | 0.78 [0.65, 0.88] | 0.78 [0.65, 0.88] | 0.80 [0.67, 0.90] | 0.76 [0.61, 0.87] | 0.72 [0.55, 0.85] | 0.75 [0.61, 0.87] | 0.72 [0.55, 0.86] | 0.73 [0.58, 0.86] | 0.30 [0.13, 0.50] | 0.22 [0.10, 0.36] | 0.24 [0.12, 0.39] |
| direction controls | 50 | 28 | 22 | counts only | counts only | counts only | counts only | counts only | counts only | counts only | counts only | counts only | counts only | counts only |

Rating counts per stratum (all seven classes):

| stratum | rows | sharp | slight | soft | verysoft | motion | nosubject | wrongpart |
|---|---|---|---|---|---|---|---|---|
| pooled | 359 | 182 | 59 | 32 | 16 | 25 | 24 | 21 |
| ISO lt1600 | 98 | 50 | 10 | 5 | 3 | 16 | 10 | 4 |
| ISO 1600-5000 | 118 | 66 | 21 | 5 | 7 | 6 | 5 | 8 |
| ISO ge6400 | 143 | 66 | 28 | 22 | 6 | 3 | 9 | 9 |
| box_w <= 300 | 183 | 97 | 36 | 24 | 8 | 13 | 2 | 3 |
| box_w > 300 | 176 | 85 | 23 | 8 | 8 | 12 | 22 | 18 |
| direction raw_sharp_jpeg_soft | 200 | 98 | 32 | 14 | 11 | 18 | 15 | 12 |
| direction jpeg_sharp_raw_soft | 100 | 56 | 21 | 9 | 1 | 4 | 4 | 5 |
| direction controls | 59 | 28 | 6 | 9 | 4 | 3 | 5 | 4 |

Rating counts by direction (rows):

| direction | rows | sharp | slight | soft | verysoft | motion | nosubject | wrongpart |
|---|---|---|---|---|---|---|---|---|
| raw_sharp_jpeg_soft | 200 | 98 | 32 | 14 | 11 | 18 | 15 | 12 |
| jpeg_sharp_raw_soft | 100 | 56 | 21 | 9 | 1 | 4 | 4 | 5 |
| agree_sharp | 29 | 25 | 0 | 0 | 1 | 0 | 2 | 1 |
| agree_soft | 30 | 3 | 6 | 9 | 3 | 3 | 3 | 3 |

## SECONDARY B: ordinal sharp > slight > soft = verysoft (scores 3 / 2 / 1 / 1; tie for soft and verysoft), Spearman and Kendall tau-b, burst bootstrap CI
rows 289 (rows finite per feature; partial-coverage features on their covered rows, n in the table)

| feature | n | Spearman [CI] | Kendall tau-b [CI] |
|---|---|---|---|
| j5_logit | 289 | 0.507 [0.361, 0.626] | 0.406 [0.287, 0.494] |
| lib_p | 289 | 0.481 [0.319, 0.616] | 0.385 [0.251, 0.485] |
| fa_tile75 | 289 | 0.504 [0.358, 0.621] | 0.406 [0.288, 0.499] |
| fa_hf | 289 | 0.391 [0.249, 0.508] | 0.309 [0.196, 0.400] |
| fa_ob | 286 | -0.454 [-0.586, -0.293] | -0.362 [-0.473, -0.231] |
| es | 289 | 0.445 [0.316, 0.554] | 0.357 [0.249, 0.444] |
| mg_p_all | 289 | 0.598 [0.477, 0.688] | 0.481 [0.376, 0.552] |
| raw_proxy | 289 | 0.413 [0.257, 0.542] | 0.326 [0.196, 0.427] |
| lum_r2post | 289 | 0.321 [0.153, 0.473] | 0.257 [0.112, 0.371] |
| lum_z2_log10 | 289 | 0.590 [0.467, 0.693] | 0.476 [0.372, 0.561] |
| z_B2 | 289 | 0.590 [0.467, 0.694] | 0.476 [0.372, 0.561] |
| z_REF | 289 | 0.512 [0.386, 0.625] | 0.412 [0.310, 0.502] |
| r2 | 288 | 0.251 [0.069, 0.425] | 0.202 [0.046, 0.333] |
| r2post_v2 | 289 | 0.477 [0.343, 0.592] | 0.378 [0.254, 0.472] |
| z_B2_v2 | 289 | 0.576 [0.454, 0.678] | 0.466 [0.357, 0.550] |
| z_REF_v2 | 289 | 0.524 [0.398, 0.637] | 0.424 [0.321, 0.514] |
| fa_sn | 289 | -0.078 [-0.232, 0.083] | -0.060 [-0.182, 0.068] |
| noise_sigma | 289 | -0.016 [-0.167, 0.143] | -0.013 [-0.134, 0.122] |
| noise_ratio | 289 | 0.267 [0.118, 0.403] | 0.215 [0.091, 0.328] |
| a_frame | 289 | -0.282 [-0.454, -0.098] | -0.226 [-0.360, -0.054] |
| iso | 289 | -0.271 [-0.444, -0.092] | -0.223 [-0.364, -0.049] |
| box_w | 289 | 0.096 [-0.044, 0.235] | 0.081 [-0.037, 0.197] |
| raw_tr2 | 286 | 0.405 [0.246, 0.536] | 0.323 [0.198, 0.426] |
| neg_raw_sigma | 250 | 0.453 [0.290, 0.596] | 0.377 [0.235, 0.506] |

(Kendall CI: first 500 of the 2000 resamples.)

## Direction accuracy: share of rows where the rating sides with RAW
raw_sharp_jpeg_soft: sharp = RAW right, slight/soft/verysoft = JPEG right. jpeg_sharp_raw_soft: slight/soft/verysoft = RAW right, sharp = JPEG right.
motion, nosubject, wrongpart rows are excluded (counted separately). CI: burst bootstrap of the share.

### raw_sharp_jpeg_soft

| stratum | rows | other rated (excluded) | usable | RAW right | share [CI] |
|---|---|---|---|---|---|
| pooled | 200 | 45 | 155 | 98 | 0.63 [0.54, 0.72] |
| ISO lt1600 | 58 | 23 | 35 | 22 | 0.63 [0.45, 0.81] |
| ISO 1600-5000 | 65 | 15 | 50 | 33 | 0.66 [0.47, 0.82] |
| ISO ge6400 | 77 | 7 | 70 | 43 | 0.61 [0.45, 0.76] |
| box_w <= 300 | 130 | 14 | 116 | 77 | 0.66 [0.55, 0.77] |
| box_w > 300 | 70 | 31 | 39 | 21 | 0.54 [0.36, 0.73] |

### jpeg_sharp_raw_soft

| stratum | rows | other rated (excluded) | usable | RAW right | share [CI] |
|---|---|---|---|---|---|
| pooled | 100 | 13 | 87 | 31 | 0.36 [0.23, 0.50] |
| ISO lt1600 | 23 | 2 | 21 | 0 | 0.00 [0.00, 0.00] |
| ISO 1600-5000 | 36 | 1 | 35 | 12 | 0.34 [0.17, 0.55] |
| ISO ge6400 | 41 | 10 | 31 | 19 | 0.61 [0.36, 0.83] |
| box_w <= 300 | 33 | 3 | 30 | 16 | 0.53 [0.30, 0.75] |
| box_w > 300 | 67 | 10 | 57 | 15 | 0.26 [0.12, 0.43] |

## Noise trap check: raw_sharp_jpeg_soft frames, rated NOT sharp (slight+soft+verysoft) vs rated sharp
not sharp 57, sharp 98, other (motion/nosubject/wrongpart) 45. MW AUC = P(feature of a not-sharp frame > feature of a sharp frame), burst bootstrap CI; 0.5 = no difference.

| feature | median not sharp | median sharp | MW AUC (not sharp > sharp) [CI] |
|---|---|---|---|
| fa_sn | 3.633 | 4.167 | 0.40 [0.29, 0.51] |
| noise_sigma | 163.9 | 182.3 | 0.39 [0.28, 0.51] |
| noise_pred | 147 | 155.1 | 0.49 [0.36, 0.62] |
| noise_ratio | 0.7425 | 1.322 | 0.25 [0.16, 0.35] |
| iso | 4000 | 3200 | 0.57 [0.45, 0.69] |
| box_w | 226 | 192 | 0.57 [0.45, 0.68] |
| z_B2 | 16.72 | 291.7 | 0.19 [0.11, 0.29] |
| z_REF | 155.9 | 2000 | 0.22 [0.14, 0.32] |
| a_frame | 10.66 | 8.392 | 0.58 [0.45, 0.70] |
| lum_r2post | -0.657 | -0.4934 | 0.35 [0.24, 0.47] |
| r2post_v2 | -0.8036 | -0.5858 | 0.26 [0.16, 0.37] |
| lum_z2_log10 | 1.223 | 2.465 | 0.19 [0.11, 0.29] |
| j5_logit | -1.01 | -0.3009 | 0.31 [0.20, 0.43] |
| raw_proxy | 1.038 | 2.054 | 0.26 [0.16, 0.37] |

- ISO 1600-5000: not sharp 17, sharp 33
- ISO ge6400: not sharp 27, sharp 43

## RAW-only models (idea 1) and J5, leave-one-burst-out, PRIMARY labels
numpy ridge logistic, L2 lambda 1.0 on standardised features (clip +-6, train-median fill, intercept free); feature sets: raw_tr2 median-filled when missing (coverage low).
rows 286, positives 180, negatives 106, bursts 155

| model | LOBO AUC [CI] | d vs d (J5) [CI] |
|---|---|---|
| a: lum_r2post + lum_z2_log10 | 0.813 [0.741, 0.875] | 0.025 [-0.042, 0.094] |
| b: a + log noise_sigma | 0.811 [0.736, 0.876] | 0.023 [-0.051, 0.100] |
| c: r2post_v2 + log10 z_B2_v2 + raw_tr2 + log a_frame | 0.810 [0.738, 0.872] | 0.022 [-0.048, 0.095] |
| d: J5 (fa_p, es, fa_tile75, fa_hf, fa_ob) | 0.788 [0.702, 0.862] | - |
| e: J5 + v1 RAW | 0.814 [0.736, 0.878] | 0.026 [-0.007, 0.061] |
| e2: J5 + v1 RAW + Ln interactions (merged-like) | 0.804 [0.723, 0.867] | 0.015 [-0.026, 0.062] |

Reference single features on the same rows: j5_logit 0.763 [0.678, 0.833]; lum_r2post 0.680 [0.592, 0.761]; mg_p_all 0.827 [0.753, 0.884]

LOBO AUC by stratum (OOF scores of the pooled fit; counts-only when < 30 negatives):

| stratum | rows | pos | neg | a | b | c | d | e | e2 |
|---|---|---|---|---|---|---|---|---|---|
| pooled | 286 | 180 | 106 | 0.81 [0.74, 0.87] | 0.81 [0.74, 0.88] | 0.81 [0.74, 0.87] | 0.79 [0.70, 0.86] | 0.81 [0.74, 0.88] | 0.80 [0.72, 0.87] |
| ISO lt1600 | 68 | 50 | 18 | counts only | counts only | counts only | counts only | counts only | counts only |
| ISO 1600-5000 | 97 | 64 | 33 | 0.82 [0.69, 0.92] | 0.83 [0.70, 0.92] | 0.82 [0.70, 0.92] | 0.65 [0.44, 0.82] | 0.72 [0.53, 0.87] | 0.72 [0.55, 0.85] |
| ISO ge6400 | 121 | 66 | 55 | 0.83 [0.72, 0.92] | 0.84 [0.72, 0.92] | 0.83 [0.73, 0.91] | 0.80 [0.67, 0.90] | 0.83 [0.71, 0.92] | 0.81 [0.69, 0.91] |
| box_w <= 300 | 163 | 96 | 67 | 0.83 [0.74, 0.91] | 0.83 [0.73, 0.91] | 0.81 [0.71, 0.89] | 0.76 [0.65, 0.86] | 0.80 [0.70, 0.88] | 0.77 [0.65, 0.87] |
| box_w > 300 | 123 | 84 | 39 | 0.78 [0.67, 0.88] | 0.78 [0.66, 0.88] | 0.81 [0.71, 0.90] | 0.81 [0.65, 0.93] | 0.83 [0.73, 0.92] | 0.85 [0.76, 0.92] |
| direction raw_sharp_jpeg_soft | 155 | 98 | 57 | 0.79 [0.69, 0.88] | 0.77 [0.66, 0.87] | 0.77 [0.66, 0.86] | 0.75 [0.63, 0.85] | 0.77 [0.66, 0.87] | 0.76 [0.64, 0.86] |
| direction jpeg_sharp_raw_soft | 85 | 55 | 30 | 0.75 [0.58, 0.88] | 0.79 [0.66, 0.90] | 0.80 [0.65, 0.91] | 0.70 [0.50, 0.86] | 0.74 [0.57, 0.89] | 0.74 [0.60, 0.88] |
| direction controls | 46 | 27 | 19 | counts only | counts only | counts only | counts only | counts only | counts only |

