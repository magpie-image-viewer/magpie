# Fusion Score calibration spike (2026-10-10), no verdict

Branch `fusion-calib`. Throwaway scripts in `analysis-scripts/rawnoise/calib/` (c1 to c5). Labels: the 854 HUMAN grades, round 7
HUMAN grades, round 6 and round 2 HUMAN picks. No agent labels. Burst bootstrap, 2000 draws, seed 20261006. No runtime change.

## 1. Why M0r and merged8 differ

- M0r (round 7, `build_rater7.fit_models`) was fitted on the STORED columns of the old study table (no Frame Noise slope, no
  Diffraction Correction), then scored on the corrected runtime inputs. merged8 was fitted on the corrected inputs.
- Refit of the merged8 form on the corrected inputs (lambda 5, ISO >= 1600 rows, 785 rows) reproduces the shipped `MAIN` weights
  (c1_repro.py; on the tiles the proxies agree to 0.0, on the reference to 9e-16). The refit on the stored inputs gives M0r.
- So M0r is a mismatch of fit inputs and scoring inputs: its +0.10 p shift is an artefact, not a better calibration.

## 2. LOBO calibration on the 854 (835 usable, 47 bursts; c2_calib.py)

- Pooled: observed sharp share 0.612. Honest LOBO merged8 form (M8): mean p 0.599, gap -0.013 [-0.065, +0.039], Brier 0.119,
  AUC 0.905. Shipped weights in sample (SHIP): gap -0.001, Brier 0.109, AUC 0.922.
- M0r scored on the corrected inputs (ART): mean p 0.707, gap +0.095 [+0.050, +0.143], Brier 0.134, AUC 0.906 (unchanged).
- Per ISO band, M8 gap [CI] (n): <1600 -0.018 (50, all sharp); 1600-5000 +0.019 [-0.034, +0.071] (601); >=6400 -0.115
  [-0.194, +0.036] (184, 12 bursts). ART at >=6400: +0.027 [-0.028, +0.137].
- By Ln tertile, M8 gap: quiet -0.013 (279), middle +0.048 (278), noisy -0.074 [-0.142, +0.023] (278).
- Reliability at ISO >=6400 (M8): p 0.52 bin n 43 observed 0.77; p 0.69 bin n 34 observed 0.88; other bins within 0.06.
  Under-prediction is confined to those mid bins; the CI of the band gap includes 0.
- Level agreement (4 grades, shipped cuts 0.78 / 0.31 / 0.14), exact / within one: SHIP 0.583 / 0.926; M8 0.562 [0.473, 0.653] /
  0.923; ART 0.659 [0.585, 0.724] / 0.949, but ART balanced accuracy 0.502 vs M8 0.543: the exact gain is the +0.1 p shift lowering the
  effective sharp cut on a majority-sharp set. At ISO >=6400 M8 exact 0.418, ART 0.696 [0.477, 0.816].
- Variants (all nested LOBO): refit lambda 1 (L1), fit on all rows (ALL), Platt with and without Ln: pooled gap -0.011 to
  -0.000, Brier 0.118 to 0.119, exact 0.562 to 0.576, none different from M8 beyond CI. Offset recalibration A0 (constant,
  a +0.096 logit), AC (+ Ln slope), AH (hinge): gap about -0.001, exact +0.002 / +0.008 / +0.013 over M8 (all CIs include 0);
  Ln offsets cost 0.011 to 0.026 AUC at ISO >=6400.
- Noise-dependent level cuts (slope per Ln unit chosen in LOBO): no consistent gain (pooled exact 0.558, BA 0.494 vs 0.543).
- Exact-agreement cuts refitted per fold (mean over folds): p 0.162 / 0.275 / 0.789 (unsure, likely, sharp) vs shipped
  0.14 / 0.31 / 0.78; pooled exact 0.702 vs 0.562 (+0.140 [+0.048, +0.235]). Exact agreement is majority-class biased and BA was not checked for these cuts. Proposed numbers only, not applied.

## 3. Independent checks

- Round 7 (56 picked items with a grade, 30 bursts, selection-biased: 33 are the F1 vs m8 disagree stratum): M8 exact 0.375
  [0.217, 0.532], ART 0.607 [0.482, 0.733], AUC 0.810 vs 0.813. A0 0.411, AC 0.464. The ART gain is the same upward p shift
  (gap +0.098 vs -0.058).
- Round 6 (159 picked items, 75 bursts, analyse6 label rule): rank side agrees with the label 0.874 [0.822, 0.923] for M8; a
  constant p shift (A0) changes nothing (rank based).

## 4. Round-2 tiles, grass over sky (c5_tiles.py)

296 tiles, 153 bursts; FB 77 (42 cam0929-card1, 24 park1/101EOSR5, 6 park30sep, 5 park1/100EOSR5; 11 / 45 / 21 at ISO <1600 /
1600-5000 / >=6400). Egc-fb protocol: rank in the 2010-tile reference within the ISO band, sharp >= 0.67, soft <= 0.33, else
mid (wrong). Tile readings are the RAW terms of each fit, (w + w' Ln) z (the Fusion v1 form; the reference tiles carry no fa_p).
All fitted on the 854 (785 rows ISO >= 1600), no LOBO. M8 = shipped; R0 = corrected refit (identical to M8); ART = M0r;
F1 = R0 + x_E (RAW Edge Width, EB prior of the 854) with its own Ln interaction. Common reference.

- FB sharp of 77: M8 18, R0 18, ART 21, F1 33 (F1 - R0 +0.195 [+0.104, +0.293] as share).
- J-picked accuracy (159): M8 0.296 [0.213, 0.384], ART 0.327, F1 0.421 [0.331, 0.509]; F1 - R0 +0.126 [+0.076, +0.181].
- RAW-picked agreement (126): M8 0.746 [0.645, 0.843], ART 0.786, F1 0.817 [0.736, 0.891]; F1 - R0 +0.071 [+0.018, +0.131].
- ART - M8: FB share +0.039 [-0.026, +0.106]; J-picked +0.031 [0.000, +0.065]; RAW-picked +0.040 [-0.008, +0.100].

By ISO band (FB sharp M8 / F1 of n; F1 - R0 paired on J-picked, then RAW-picked):
- <1600: 0 / 0 of 11; J-picked +0.026 [0.000, +0.081]; RAW-picked +0.186 [+0.050, +0.333] (n 43).
- 1600-5000: 9 / 22 of 45; J-picked +0.222 [+0.120, +0.321] (n 63); RAW-picked 0.000 (n 41, all 0.951).
- >=6400: 9 / 11 of 21; J-picked +0.088 [+0.026, +0.159] (n 57); RAW-picked +0.024 [0.000, +0.080] (n 42).

By source folder (FB sharp M8 / F1 of n; F1 - R0 FB share [CI]; J-picked):
- cam0929-card1: 7 / 16 of 42; +0.214 [+0.082, +0.357]; +0.184 [+0.070, +0.323] (n 49). RAW-picked n 8: 0.250 to 0.500.
- park1/101EOSR5: 10 / 14 of 24; +0.167 [+0.040, +0.321]; +0.085 [+0.020, +0.163] (n 47).
- park1/100EOSR5: 1 / 2 of 5; +0.200 [0.000, +0.667]; +0.050 (n 20).
- park30sep: 0 / 1 of 6; +0.167 [0.000, +0.500]; +0.140 [+0.050, +0.250] (n 43).
- stack0929: 2 tiles, no FB.

Sensitivity, detail-only reference (385 tiles; not the protocol): FB sharp M8 1, F1 3 of 77; J-picked 0.069 vs 0.138;
RAW-picked 0.890 both. The reference then ranks the grass tiles as soft: the result depends on the reference chosen.

## 5. Proposed numbers (not applied)

- Weights: the merged8 weights stand (the corrected refit reproduces them). No merged9 refit of the same form is indicated.
- Offset A0: +0.096 logit on all rows; pooled gap -0.013 to -0.001; no AUC change; exact agreement +0.002 [-0.010, +0.013].
- Level cuts from the exact fit: 0.162 / 0.275 / 0.789 (see the caveat on majority bias in section 2).
- F1 form (RAW Edge Width): 12 weights: bias +0.244; z (fa_p, fa_tile75, lum_r2post, lum_z2_log10, x_E) +0.119 +1.106
  +1.118 +0.241 +0.376; z x Ln -0.828 -0.379 +0.577 +0.519 +0.117; Ln +0.197 (c5 log, fitted on all 785).

## 6. Caveats

- The 854 holds 6 non-sharp FB-like frames; rounds 6 and 7 did not target grass over sky. The tile test is the only FB evidence.
- Tile labels are the user's picks mapped to verdicts by the egc-fb protocol (J-picked tiles count the J verdict as truth); the
  reference choice moves the numbers (section 4, sensitivity). Per-folder subsets are small (FB 5 to 42), CIs wide.
- Tile readings are the RAW part only (no fa_p, fa_tile75), so they are the RAW proxy of each model, not its full probability.
- The F1 tile gain was measured on tiles where x_E fed the same tiles that defined the egc-fb picks of RAW readings; the J-picked
  gain is not circular with x_E, the RAW-picked is partly (v1 and v2 define that label).
- Round 7 is selection-biased (disagree stratum); 56 items.
