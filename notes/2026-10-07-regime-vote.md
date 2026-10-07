# Regime vote spike (2026-10-07): numbers, no verdict

Offline research, no RAW decoding. Code: `analysis-scripts/rawnoise/vote/` (throwaway). Outputs: `<scratch>/rawnoise/vote/` (`results_vote.md`, `results_vote_fresh.md`, score archives). Labels: the user's own HUMAN grades (854 study table; a fresh copy of the ratings file as a headline check). Runtime: compute_scores about 4 s, report about 20 s per label set.

Question: does a regime-aware vote of the existing readers rank sharp vs not-sharp better than Fusion (and v1), pooled and within bursts?

## Protocol

- Rows 839 (515 sharp, 177 slight, 124 soft, 23 verysoft), 47 bursts. Target a = sharp vs rest, target b = sharp+slight vs soft+verysoft.
- 20 readers: spectral v1, v2, n1, n4 in post and z forms; Edge Width e0, e0p, e1, e1p, e2k4, e2k6, e2k8, e2q6, e3, e3q; JPEG fa_p, fa_tile75. Edge Spread left out.
- Everything leave-one-burst-out (regime cuts, reader ranking, weights, thresholds, calibration). Bootstrap over bursts, 2000 resamples, seed 20261006, percentile 95 % CI. Paired differences share the draws.
- Regimes, measured quantities only (ISO not used): noise axis = zone SNR `m / sqrt(a m + b)` (mean green signal, measured gain, measured background variance), tertiles of the training bursts. Content axis = flat-heavy (non-edge share of window cells above the training 2/3 quantile) / sparse-edge / dense-edge (training median of edge candidates per box pixel). Primary = 3 x 3 = 9 regimes. Sensitivity: 1 or 3 noise classes, 2 noise x 3 content, noise by gain `a`, noise by JPEG sigma `fa_sn`.
- Zone SNR has Spearman -0.93 with ISO and -0.93 with `a`: a measured quantity, but nearly the same ordering as ISO on this data. The `a` and `fa_sn` variants are there for that reason. Non-edge share vs edge density: -0.74.
- Vote forms: F1 best single reader per regime; F2 majority of the top 3 or 5 readers (each at its training-balanced-accuracy cut, ties to the best reader); F3 weighted rank vote (weight = training AUC - 0.5, training-ECDF ranks); F4 one global ridge logistic over all 20 readers (lambda 5); extra X per-regime ridge logistic (not in the brief). A regime with fewer than 40 training rows or 8 of a class falls back to all training rows.
- Baselines: v1 (post reading); Fusion = the shipped form (fa_p, fa_tile75, v1 reading, lum_z2_log10, each with a noise-level interaction, plus the level; ridge 5) refit leave-one-burst-out on these rows; JPEG-only (the same without the reading). The rank spike's 7-input refit is listed as Fusion7 for reference.

## Headline numbers (854 grades; full tables in `results_vote.md`)

Pooled AUC target a [95 % CI], and paired difference vs Fusion:
- v1 0.879 [0.847, 0.908], -0.030 [-0.070, 0.001]
- Fusion 0.909 [0.878, 0.936]; Fusion7 0.903 [0.871, 0.931]; JPEG-only 0.869 [0.810, 0.915]
- F4 global logistic 0.892 [0.854, 0.927], -0.017 [-0.032, 0.000]
- 3 x 3 regimes: F1 0.872 (-0.037 [-0.078, -0.001]); F2 k3 0.897 (-0.012 [-0.054, 0.020]); F2 k5 0.900 (-0.009 [-0.046, 0.018]); F3 0.889 (-0.019 [-0.034, -0.003]); X 0.902 (-0.007 [-0.027, 0.009])
- 3 noise classes only: F1 0.894; F2 k3 0.903 (-0.005 [-0.029, 0.014]); F2 k5 0.894; F3 0.890 (-0.019 [-0.034, -0.003]); X 0.900
- Best single cell of all configs: X with noise by `a` 0.907 (-0.001 [-0.019, 0.014]). No vote form has a paired AUC gain over Fusion with a CI above 0 on target a.

Pooled AUC target b: Fusion 0.946 [0.898, 0.976]; v1 0.918; F3 / 3 x 3 0.940 (-0.006 [-0.027, 0.018]); F3 / no regime 0.948 (+0.003 [-0.016, 0.027]); F1 / 3 noise classes 0.954 (+0.009 [-0.021, 0.049]); F2 and the 9-regime forms below Fusion (-0.04 to -0.05, CI below 0).

Within-burst pairwise accuracy (32 bursts, 5473 pairs for target a; 17 bursts, 3578 pairs for b):
- Target a: v1 0.900, Fusion 0.932 [0.904, 0.958]; best vote F3 / 3 x 3 0.924 (-0.007 [-0.023, 0.002]); F2 k5 / 3 x 3 0.917 (-0.014 [-0.040, 0.003]); F1 and F2 k3 mostly -0.03 with CI below 0. F3 beats v1 by +0.024 [0.010, 0.040].
- Target b: Fusion 0.970; F3 / 3 x 3 0.964 (-0.006 [-0.020, 0.000]); others lower.
- No vote form shows a within-burst gain over Fusion with a CI above 0 on either target. Of the 41 configuration x form entries (8 configs x 5 forms, plus F4), none is flagged + on any of the four metrics.

Three-class agreement (soft / slight / sharp; two cuts per score fitted leave-one-burst-out, agreement and balanced accuracy; "always sharp" = 0.614):
- v1 0.704 / 0.663, Fusion 0.640 / 0.649, Fusion7 0.679 / 0.667.
- Noise-only regimes: F1 0.749 [0.693, 0.797] / 0.729 [0.667, 0.774]; paired vs Fusion +0.108 [0.017, 0.220] / +0.080 [0.009, 0.148]; vs v1 +0.044 [-0.022, 0.123] / +0.066 [0.002, 0.122].
- X per-regime logistic / 3 x 3: 0.752 / 0.710, vs Fusion +0.112 [0.036, 0.204] / +0.060 [0.009, 0.113].
- The Fusion three-class number is below v1 because the Fusion score is a sharp-vs-rest score; paired differences vs v1 are not clear for most forms.

Check of whether the test can see the benefit:
- The reader ranking does change with noise: best reader by tertile (descriptive, all rows, target a) is n1_post (0.844) in the noisiest, n1_post (0.907) in the middle, fa_p (0.933) in the quietest; edge and JPEG readers rise from about 0.4-0.6 AUC in the noisiest tertile to 0.87-0.93 in the quietest. Inside the 9 cells six different readers are best (e1, fa_p, n1_post, v1_post, v1_z, v2_post).
- The cells are unbalanced: noise t0 / dense edge 13 rows (5 bursts), noise t1 / flat-heavy 28 rows (6 bursts, 12 vs 16), noise t2 / flat-heavy 53 rows (51 sharp, 2 not), noise t2 / sparse 60 rows (11 sharp). Per-cell reader AUCs there have CIs spanning 0.0-1.0; several cells fall back to all training rows in some folds.
- Target b noisiest tertile has 14 negatives in 25 bursts; ISO >= 6400 has 9. Target b AUCs there are not informative (CIs span 0.3).
- The 9-regime forms fit per-regime choices on a handful of rows in some cells; the 3-class noise-only form is the better-fed one.

Fresh ratings copy (headline check, same rows): Fusion a 0.915 [0.886, 0.941]; F3 / 3 x 3 0.896 (-0.020 [-0.035, -0.002]); F2 k5 / 3 x 3 0.901 (-0.014 [-0.049, 0.013]); X 0.905 (-0.010 [-0.029, 0.006]). Target b Fusion 0.947; F3 / 3 x 3 0.940 (-0.007 [-0.029, 0.017]). Same picture. Fresh copy differs from the 854 table in 4 rows (slight 175 vs 177, soft 126 vs 124).

Secondary cross-check by ISO band (not a regime variable; bands <1600 all sharp so skipped): in 1600-5000 and >= 6400 the paired differences vs Fusion are inside the pooled picture; F3 / 3 x 3 +0.031 [-0.011, 0.054] at ISO >= 6400 on target a (12 bursts), -0.004 [-0.021, 0.013] at 1600-5000. Details in `results_vote.md`.

Round-4 picks: not evaluated. Per-item noise (`a_es`) exists but the mean signal for zone SNR and the content classes (non-edge share, edge density) are not in the round-4 table; a noise-only substitute would not test the regime idea. Skipped.

## Reading notes (not a verdict)

- Pooled and within-burst, no vote form is clearly better than refit Fusion; several are clearly worse (best-reader and majority forms).
- Fusion refit with 4 inputs gives 0.909; the rank spike's 7-input form gives 0.903 on the same rows.
- Three-class agreement is where the noise-regime forms gain over Fusion with a CI above 0; Fusion is not tuned for that target.
- Circularity: none of the readers measures the human label; the regime variables use signal, gain and window content, no grades. The reader choice and cuts are fitted on training bursts only.
- Zone SNR is nearly a rank-equivalent of ISO here (Spearman -0.93), so "noise not ISO" is only partly tested on this one-body data set.
