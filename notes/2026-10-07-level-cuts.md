# Level cuts spike (2026-10-07): numbers, no verdict

Offline research, no RAW decoding. Code: `analysis-scripts/rawnoise/levels/` (throwaway). Outputs: `<scratch>/rawnoise/levels/` (`results_levels.md` with every table, `scores_*.npz`, `levdata.npz`). Runtime: about 10 s for both label sets with 2000 resamples.

Question: the viewer's levels are polarised (sharp / soft, little in between). Is there a level assignment that puts the user's in-between frames in the middle levels without hurting the ranking?

## Protocol

- Rows: the 835 decoded frames of the 854 study table, 47 bursts. Inputs are the merged7 Fusion inputs of the Frame Noise refit (`refit_frames.pkl` of `analysis-scripts/rawnoise/noise/refit_extract.py`; fa_p, fa_tile75, lum_r2post, lum_z2_log10 rebuilt as `refit_fusion.py` does). No new features.
- Reproduction check: the LOBO merged7 Fusion refit on the 854-table grades gives pooled AUC 0.9046 (835 rows, 511 sharp), the reported NEW value.
- Labels: the user's own HUMAN grades, four grades. Headline: the fresh ratings copy (sharp 511, slight 175, soft 126, verysoft 23). Secondary: the 854 table (slight 177, soft 124). Caveat: many grades were made with the levels visible (anchoring is possible).
- Levels 3..0 = sharp / likely / unsure / soft, grades 3..0 = sharp / slight / soft / verysoft. Exact 4-class agreement therefore compares level soft with grade verysoft and level unsure with grade soft; verysoft has 23 frames. Balanced accuracy = mean recall over the four grades.
- 3-class: grades sharp / slight / soft+verysoft. Mapping M1 sharp -> sharp, likely+unsure -> mid, soft -> soft; M2 sharp+likely -> sharp, unsure -> mid, soft -> soft.
- Everything leave-one-burst-out (LOBO): Fusion weights, cuts, ordinal fit, reader choice. The cut searches use the out-of-fold Fusion scores of the other bursts (second-level leak as in the vote spike; the E calibration and the C-cut latent scores of the training rows are in-sample). Bootstrap over bursts, 2000 resamples, seed 20261006, percentile 95 % CI, paired differences share the draws. Cuts are searched on a quantile grid of 41 points of the training scores.
- Candidates: A current (LEVELS 0.90 / 0.70 / 0.40 on the LOBO merged7 p). B same score, three cuts fitted to maximise balanced accuracy of the 4 x 4 (B-mae: minimise mean absolute ordinal error). C ordinal logistic (cumulative logit, proportional odds, ridge 5, Fusion design with the Ln interactions, ISO >= 1600 fit rows): C-arg argmax class, C-cut cuts on the latent score. D two Fusion-form logistics (sharp vs rest, sharp+slight vs soft+verysoft): sharp if p_a >= t1, soft if p_b < t3, else likely if p_a >= t2 else unsure (t1 > t2, t3 fitted for balanced accuracy). E noise-tertile best reader (zone SNR m / sqrt(a m + b) with the frame's own merged7 a; tertiles of the training bursts; best training AUC reader per tertile out of the 20 readers of the vote spike with the v1 pair replaced by the merged7 pair, Platt line per tertile, three cuts on the pooled calibrated logit); E4 the same restricted to the four Fusion inputs.
- Ranking guard: pooled AUC sharp vs rest and within-burst pairwise accuracy (sharp vs not-sharp pairs in a burst, ties 0.5; 32 bursts) of the candidate's score. The score of B and B-mae is A's score, so their guard difference is exactly 0. C uses the latent score, D the mean of p_a and p_b, E the calibrated logit.

## Step 0: the problem (fresh labels, A)

LOBO merged7 p per grade (counts; p bins [0, 0.1), [0.1, 0.4), [0.4, 0.7), [0.7, 0.9), [0.9, 0.97), [0.97, 1]):
- sharp (511): 7, 20, 87, 213, 102, 82
- slight (175): 31, 51, 49, 39, 5, 0
- soft (126): 81, 32, 10, 3, 0, 0
- verysoft (23): 15, 7, 1, 0, 0, 0

Frames per level against the grade shares (835 graded): level sharp 189 (0.226) against grade sharp 0.612; likely 255 (0.305) against slight 0.210; unsure 147 (0.176) against soft 0.151; soft 244 (0.292) against verysoft 0.028. The levels are not polarised in share: the sharp level is small (only 0.36 of the sharp frames reach it) and likely holds 213 graded-sharp frames.

4 x 4 confusion A (rows level, columns grade sharp / slight / soft / verysoft):
- sharp: 184 5 0 0
- likely: 213 39 3 0
- unsure: 87 49 10 1
- soft: 27 82 113 22

Slight frames: 175; 88 (0.503) are in likely+unsure, 82 in soft, 5 in sharp. The soft level holds 82 slight frames; likely and unsure hold 39 and 49.

## Results, fresh labels (headline); observed [95 % CI], paired = minus A

Exact 4-class / balanced accuracy / 3-class M1 / 3-class M2 / slight in likely+unsure / mean absolute ordinal error:
- A: 0.305 [0.227, 0.408] / 0.405 [0.360, 0.462] / 0.487 [0.400, 0.576] / 0.696 [0.616, 0.760] / 0.503 [0.373, 0.622] / 0.962 [0.810, 1.113]
- B (BA cuts): 0.556 / 0.540 [0.480, 0.617] / 0.661 / 0.740 / 0.589 [0.464, 0.703] / 0.532. Paired: exact +0.250 [+0.175, +0.324]; BA +0.136 [+0.080, +0.197]; M1 +0.174 [+0.109, +0.238]; M2 +0.044 [-0.033, +0.132]; slight-mid +0.086 [-0.068, +0.226]; MAE -0.430 [-0.529, -0.328]
- B-mae: 0.698 / 0.443 / 0.686 / 0.661 / 0.560 / 0.341. Paired: exact +0.393 [+0.299, +0.479]; BA +0.038 [-0.032, +0.098]; M1 +0.199 [+0.083, +0.324]; M2 -0.035 [-0.138, +0.088]; MAE -0.620 [-0.787, -0.474]. Level shares soft / unsure / likely / sharp 0.022 / 0.133 / 0.195 / 0.650: the objective moves almost every frame to sharp, since most grades are sharp.
- C-arg: 0.669 / 0.387 / 0.686 / 0.671 / 0.189 / 0.396. Paired: BA -0.018 [-0.092, +0.097]; slight-mid -0.314 [-0.496, -0.093]; level shares 0.060 / 0.073 / 0.068 / 0.799 (the argmax puts 0.80 of the frames at sharp; the middle classes are rarely the most probable)
- C-cut: 0.578 / 0.542 [0.462, 0.630] / 0.691 / 0.741 / 0.674 [0.573, 0.765] / 0.498. Paired: exact +0.273 [+0.191, +0.345]; BA +0.138 [+0.053, +0.211]; M1 +0.204 [+0.135, +0.261]; M2 +0.046 [-0.038, +0.135]; slight-mid +0.171 [+0.026, +0.308]; MAE -0.463 [-0.556, -0.362]
- D: 0.559 / 0.545 [0.442, 0.599] / 0.678 / 0.743 / 0.640 [0.544, 0.720] / 0.515. Paired: exact +0.254 [+0.173, +0.330]; BA +0.141 [+0.029, +0.194]; M1 +0.190 [+0.128, +0.249]; M2 +0.047 [-0.025, +0.125]; slight-mid +0.137 [+0.006, +0.252]; MAE -0.447 [-0.542, -0.346]
- E: 0.623 / 0.524 [0.372, 0.607] / 0.733 / 0.743 / 0.657 [0.544, 0.764] / 0.426. Paired: exact +0.317 [+0.221, +0.410]; BA +0.120 [-0.058, +0.212]; M1 +0.246 [+0.149, +0.337]; M2 +0.047 [-0.033, +0.130]; slight-mid +0.154 [+0.000, +0.323]
- E4: 0.638 / 0.521 [0.369, 0.603] / 0.734 / 0.741 / 0.657 / 0.404. Paired: BA +0.117 [-0.064, +0.212]; M1 +0.247 [+0.140, +0.352]

Level shares (soft / unsure / likely / sharp; the user's grades are 0.028 / 0.151 / 0.210 / 0.612 for verysoft / soft / slight / sharp):
- A 0.292 / 0.176 / 0.305 / 0.226; B 0.189 / 0.056 / 0.307 / 0.448; C-cut 0.174 / 0.084 / 0.289 / 0.454; D 0.186 / 0.025 / 0.341 / 0.448; E 0.145 / 0.059 / 0.260 / 0.537

Sharp level purity (share of its frames graded sharp) and reach (share of graded-sharp frames in it): A 0.974 [0.941, 0.995] / 0.360 [0.238, 0.506]; B 0.914 [0.867, 0.956] / 0.669 [0.555, 0.786]; C-cut 0.926 / 0.687; D 0.917 / 0.671; E 0.895 / 0.785; B-mae 0.847 / 0.900; C-arg 0.748 / 0.977. Cuts that raise balanced accuracy and slight recall also let slight frames into the sharp level (B: 31 of 342 sharp-level frames are slight).

### Ranking guard (fresh labels)

- AUC sharp vs rest / within-burst pairwise accuracy: A 0.912 [0.884, 0.938] / 0.937 [0.909, 0.961]
- B, B-mae: same score as A, paired difference exactly 0
- C (latent score): 0.900 [0.860, 0.934] / 0.936 [0.903, 0.962]; paired AUC -0.012 [-0.032, +0.003], pairwise -0.000 [-0.014, +0.007]
- D (mean of p_a and p_b): 0.906 [0.874, 0.935] / 0.933 [0.904, 0.961]; paired AUC -0.006 [-0.016, +0.001], pairwise -0.003 [-0.008, +0.001]
- E: 0.900 / 0.917 [0.885, 0.933]; paired AUC -0.013 [-0.037, +0.007], pairwise -0.020 [-0.043, -0.004] (lower bound below -0.01)
- E4: 0.906 / 0.920; paired pairwise -0.017 [-0.035, -0.003] (lower bound below -0.01)

### 4 x 4 confusions (rows level sharp / likely / unsure / soft; columns grade sharp / slight / soft / verysoft)

- A: 184 5 0 0 / 213 39 3 0 / 87 49 10 1 / 27 82 113 22
- B: 342 31 1 0 / 150 84 20 2 / 9 19 18 1 / 10 41 87 20
- C-cut: 351 28 0 0 / 134 92 14 1 / 18 26 22 4 / 8 29 90 18
- D: 343 30 1 0 / 153 99 31 2 / 4 13 4 0 / 11 33 90 21
- E: 401 43 4 0 / 98 90 29 0 / 4 25 13 7 / 8 17 80 16

## Results, 854 table (secondary; LOBO Fusion pooled AUC 0.9046)

Paired vs A (A: exact 0.295, BA 0.402, M1 0.475, M2 0.684):
- B: exact +0.259 [+0.178, +0.341]; BA +0.145 [+0.087, +0.207] (0.547); M1 +0.189 [+0.120, +0.256]; M2 +0.053 [-0.030, +0.140]; slight-mid +0.102 [-0.014, +0.217]
- B-mae: BA +0.024 [-0.053, +0.087]; exact +0.393
- C-arg: BA +0.016 [-0.083, +0.121]; slight-mid -0.322 [-0.510, -0.095]
- C-cut: BA +0.095 [-0.012, +0.176]; M1 +0.182 [+0.114, +0.240]; slight-mid +0.147 [+0.012, +0.271]
- D: BA +0.160 [+0.105, +0.212] (0.562); M1 +0.204 [+0.140, +0.262]; slight-mid +0.153 [+0.039, +0.254]
- E: BA +0.159 [-0.007, +0.253]; M1 +0.241 [+0.140, +0.338]; E4 BA +0.112 [-0.068, +0.211]
- Guard: C paired AUC -0.012 [-0.031, +0.004], pairwise -0.002 [-0.017, +0.005]; D -0.007 [-0.017, +0.002] / -0.004 [-0.011, -0.000]; E pairwise -0.027 [-0.050, -0.010]; E4 -0.025 [-0.043, -0.009]

## Splits, fresh labels (full tables in `results_levels.md`)

Balanced accuracy, A -> B, paired difference of B vs A:
- Zone SNR tertile 1 (noisiest, 279 rows, 13 bursts): 0.445 -> 0.547, +0.101 [-0.018, +0.285]
- Tertile 2 (278 rows, 22 bursts): 0.408 -> 0.599, +0.192 [+0.104, +0.255]
- Tertile 3 (278 rows, 25 bursts): 0.402 -> 0.552, +0.150 [+0.085, +0.341]
- ISO 1600-5000 (601 rows, 32 bursts): 0.404 -> 0.553, +0.149 [+0.081, +0.224]; ISO >= 6400 (184 rows, 12 bursts): 0.362 -> 0.500, +0.138 [+0.109, +0.361]; ISO < 1600 is 50 sharp frames, skipped.
- Exact 4-class paired B vs A: +0.229, +0.299, +0.223 in tertiles 1 to 3, CI above 0 in all three.
- C-cut and D in the same splits are within the noise of B (tertile 1 BA: C-cut 0.610, D 0.576; tertile 3 BA: C-cut 0.549, D 0.293, the quiet tertile has 14 soft+verysoft frames).
- E balanced accuracy per tertile is below B in the quiet tertile (0.392 against 0.552) and the tertiles have 1 to 13 verysoft frames, so these per-tertile balanced accuracies rest on very few frames.
- E reader choice (47 folds): noisiest tertile n1_post 25 / v1_post 22; middle v2_post 26 / v1_post 17 / n1_post 4; quietest fa_p 46 / fa_tile75 1.

## Fitted values on all graded rows (fresh labels)

- B (BA objective) cuts on the LOBO merged7 Fusion p: sharp >= 0.778, likely >= 0.310, unsure >= 0.142 (logit +1.253, -0.799, -1.795). 854 table: 0.792 / 0.323 / 0.151.
- B-mae cuts: 0.537 / 0.104 / 0.004 (854 table 0.489 / 0.069 / 0.004).
- D thresholds: sharp if p_a >= 0.778; soft if p_b < 0.679; likely if p_a >= 0.310 (854 table 0.811 / 0.524 / 0.046).
- C ordinal cutpoints on the latent scale -3.921, -2.250, -0.735; C-cut cuts on the in-sample latent score +1.171, -0.925, -1.926.
- These cuts are on the LOBO out-of-fold p. The runtime p of MAIN is a full-data fit and is in-sample on these frames, so the same cuts on the shipped p would not reproduce these agreement numbers exactly; the LOBO folds only give a cut estimate (the full-data fit of MAIN has 0.9137 in-sample AUC against 0.9046 LOBO).

## Reading notes (not a verdict)

- Reproduction holds: LOBO merged7 Fusion pooled AUC 0.9046.
- The current levels place 0.50 of the slight frames in likely+unsure and 0.47 in soft; the sharp level is very pure (0.974) but holds only 0.36 of the graded-sharp frames. The polarisation is partly a small sharp level, not only a thin middle.
- B, C-cut and D gain 0.136 to 0.141 balanced accuracy over A with a CI above 0 on the fresh labels (854 table: B +0.145, D +0.160 clear of 0, C-cut +0.095 [-0.012, +0.176] not). E and E4 gain 0.12 and 0.12 with a CI crossing 0. B, C-cut and D are within noise of each other on every metric. Slight recall in the middle levels rises from 0.50 to 0.59 (B, CI of the paired difference crossing 0), 0.64 (D), 0.66 (E), 0.67 (C-cut).
- B keeps the ranking exactly (same score). C-cut and D move AUC by -0.012 and -0.006 with CIs touching 0 and within-burst accuracy by -0.000 and -0.003. E and E4 lose 0.017 to 0.020 within-burst accuracy with CI lower bound below -0.01.
- The gain in balanced accuracy comes with a purer-to-wider sharp level: purity 0.974 -> 0.914 and reach 0.36 -> 0.67 for B. The objective is balanced accuracy over the grades, which weights the 23 verysoft and 175 slight frames as much as the 511 sharp ones.
- C-arg and B-mae reduce the absolute ordinal error but not the balanced accuracy: they send 0.65 to 0.80 of the frames to sharp.
- The labelling caveat applies: grades made with levels visible may follow the current levels.
- Not tested: a change of the levels in the runtime, a check on another body, a second label source. The B cuts are searched on the out-of-fold scores of the other bursts, which share the Fusion fits with the held-out burst.
