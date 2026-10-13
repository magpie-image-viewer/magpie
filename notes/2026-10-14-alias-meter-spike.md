# Alias Meter spike: G1 - G2 disagreement as a top-end sharpness probe (eagle, 2026-10-14)

Label source: the user's own Pair Rating picks (picks-4.csv, **human**), turned into a pair-scale blur u = log2 D per
frame by `notes/eagle/proto/2026-10-13-r1-weights.py` (`frames_u.csv`). merged11 p is the runtime Fusion Score on the
AF box. No agent labels are used.

## 1. Answer

- The effect is real and lives in the RAW mosaic. On sharp frames the two green planes disagree beyond the noise in
  fine feather and hair texture; on defocused frames of the same burst the difference map is pure noise. Our demosaic
  and the View Pass cannot cause it: the difference is computed on the undemosaiced planes.
- The disagreement is one-axis content beyond the plane Nyquist limit (0.25 to 0.5 cycles per sensor px along one
  axis), derived below and checked on synthetic data. Our Malvar-He-Cutler render shows it as a maze. The camera JPEG
  renders the same content as directional strokes with at least as much fine energy.
- As a sharpness reading it adds nothing. The best Alias Meter statistic (A1, noise-normalised alias power on the pair
  crop) matches merged11 within bursts. A plain in-band fine-detail energy on the same crop (S1, the control) beats it
  in every ISO band and at the sharp end. A1 adds nothing over merged11 + S1: AUC +0.004 [-0.003, +0.013], within-burst
  pair accuracy -0.008 [-0.030, +0.013].
- It does not resolve the sharp end better. The derivation explains why: the OLPF and the pixel aperture already hold
  the MTF beyond the plane Nyquist limit low, so alias power falls only about 20 % from D 0 to 1 px. Its SNR is lower
  than that of the in-band band.
- Verdict: **kill** as a rating input. Optional display use: the D map shows where an adaptive demosaic would remove
  the maze in the RAW view (section 6).

## 2. Observation model and the derivation

- Green samples: G1 at sensor (2i, 2j+1), G2 at (2i+1, 2j) (RGGB; the real offsets come from the file's CFA phase via
  `rawedge.planes_of`). Each plane has period 2 sensor px, so its Nyquist limit is 0.25 cycles per sensor px per axis.
  Noise is independent per sample, with var = a m + b (Frame Noise a, Dark Strip b_g).
- G2 is resampled onto the G1 positions by a separable band-limited half-px shift (Lanczos-8 windowed sinc). A scene
  component at sensor frequency f folds in each plane to f' = f - k/2, with k in {(0,0), (1,0), (0,1), (1,1)}. The
  interpolator applies the phase of f' instead of f. The residual over the G1-G2 offset delta = (+-1, +-1) sensor px is
  exp(i pi k . delta):
  - k = (0,0) and k = (1,1): +1. The planes agree.
  - k = (1,0) and k = (0,1): -1. The planes have opposite sign.
- So G1 = B + A + n1 and G2s = B - A + n2s, which gives D = G1 - G2s = 2A + noise and S = G1 + G2s = 2B + noise.
  - The noise-free excess of D is the power of content beyond the plane Nyquist limit on exactly one axis.
  - Content beyond the limit on both axes (the corners) cancels in D.
  - A demosaic cannot place A; MHC renders it as a maze.
- Why it is weak: the 4-spot OLPF (spot spacing about 1 px, MTF cos(pi f)) passes 0.59 at 0.3 and 0.38 at 0.375
  cycles per sensor px, and the pixel aperture passes 0.86 at 0.3 (derived; OLPF strength inferred, Canon does not
  publish it).
- Checked numerically (proto, synthetic, 512 px):
  - A scene band-limited inside the square |f| < 0.22 per axis reads A1 -0.003 (z -0.4).
  - A corner-only scene (|f| > 0.28 on both axes) reads A1 -0.004.
  - A one-axis-beyond scene reads A1 +18.1.
  - Pure noise reads A1 -0.002 / -0.004 / -0.011 at the low / mid / high noise levels.

## 3. Statistics (prototype `notes/eagle/proto/2026-10-14-alias-meter.py`)

All four statistics are computed on a region of the two planes and are noise-model based. D is first cleaned of G1/G2
gain and offset mismatch: regression on the local mean of S, then the 7 x 7 local mean of D is removed.

- A1, alias z = (mean D^2 - mean var_D) / mean var_D. This is noise-normalised alias power. It depends on contrast and
  ISO.
- A2, alias ratio = E_D / E_S. E_S is the noise-subtracted power of hp(S) = S - Gauss(S, 1 plane px). Contrast cancels:
  it is an MTF ratio beyond Nyquist against just below it.
- A3 = A2 on the top quarter of 16 x 16 tiles by E_S (a local form, against area dilution).
- A4 = the A2 slope from a tile regression, mean D^2 = k var_D + A2 (mean hpS^2 - k var_H). It is immune to a
  multiplicative noise-model error k.
- Control S1 = E_S / var_H. This is the in-band fine-detail energy on the same region, noise-normalised. It is not an
  Alias Meter statistic; it tests whether the alias adds anything beyond ordinary fine detail.

Synthetic results (1/f texture, contrast 0.3, OLPF 1 px, pixel box, disc D, 4 seeds; noise low / mid / high = a, b of
0.3, 20 / 4, 150 / 34, 7800 at 1000 DN):

- A2 by D (0, 1, 2, 3, 4.5, 6 px), low noise: 0.120 / 0.099 / 0.052 / 0.014 / 0.003 / 0.005. Mid noise is the same
  within 0.003. A2 is monotone and most sensitive between 1 and 3 px. It changes by only -18 % from 0 to 1 px.
- High noise: A2 sd 0.01-0.25. D 0 vs 1 px cannot be separated (0.107 vs 0.094 +- 0.017).
- A 5 % noise-model error moves A2 at high noise from +0.107 to -0.020, and at 3 px from -0.006 to -0.29. A4 is
  unchanged by it, but its sd is 0.04-0.09 at high noise.

## 4. Data and protocol

- Frames: the R1 fit set (`in_fits` = 1 of frames_u.csv), 371 frames in 39 bursts. Items 1, 23 and 26 are excluded,
  and so are the items without a px scale (2, 3, 21, 29), as in the pair-sets README and section 5n.
- D bands: < 2 px 183, 2-3 px 61, >= 3 px 127 frames.
- Regions:
  - c: the pair crop as `field/pairs.py` cut it. This is the burst's current crop (480 sensor px), shifted by each
    frame's registration (2 x the reg half-px offsets in picks-4).
  - b: the AF box of the merged11 run (`_scratch/r1-weights/af/frames.csv`), 256-768 sensor px square.
- Noise: `framenoise.measure_file` (a, b_g) per frame.
- Run: `notes/eagle/proto/2026-10-14-alias-meter-run.py`, 412 frames, 8 processes, about 1 min. Per-frame table:
  `<magpie-data>/_scratch/alias-meter/frames.csv`.
- Evaluation: `notes/eagle/proto/2026-10-14-alias-meter-eval.py` (500 burst-bootstrap draws). Output:
  `<magpie-data>/_scratch/alias-meter/eval.txt`.
- Metrics (larger statistic = sharper):
  - within-burst Spearman with -u (rho_wb), and among D < 3 px frames only (rho_s);
  - within-burst pair accuracy over pairs with |du| > 0.28 log2 (pacc), and over pairs with both frames below 3 px
    (pacc_s);
  - within-burst pairs with one frame below 2 px and the other at 2-3 px (auc12);
  - LOBO logistic regression on y = [D < 3 px].

## 5. Results

### 5.1 Is the effect in the RAW? (step 1)

- Coverage, z_D >= 3 (jackknife over tiles) on the pair crop:
  - all frames 0.79, frames below 3 px 0.87;
  - ISO < 1600 0.84, 1600-5000 0.80, >= 6400 0.74.
  - On the AF box: 0.80 overall.
- Median A1 by D band on the pair crop:

  | D band (px) | n | median A1 |
  |---|---|---|
  | < 1.5 | 131 | 0.255 |
  | 1.5-2 | 52 | 0.211 |
  | 2-3 | 61 | 0.194 |
  | 3-4.5 | 50 | 0.098 |
  | >= 4.5 | 77 | 0.034 |

  The pooled trend is monotone.
- Noise-model check: the tile-regression k (true noise of D over the model) is 1.10 at ISO < 1600, 0.98 at
  1600-5000 and 0.96 at >= 6400.
  - At low ISO about 0.1 of A1 can be model error. One cause is C-RAW quantisation noise (inferred; L0 step about one
    noise sd at low ISO, section 5g of KNOWLEDGE).
  - At high ISO A1 is conservative.
- PNGs (rows: sharpest frame, then a soft frame of the same burst; panels: our RAW view render with the View Pass,
  camera JPEG, G1 - G2s in noise sd units +-4, hp(S) in noise sd units). All are in `<magpie-data>/_scratch/alias-meter/`:
  - `am-item20.png`: R52_1338 (1.9 px) and R52_1335 (9.9 px), ISO 1250, head.
  - `am-item33.png`: R52_7539 (1.6 px) and R52_7538 (6.2 px), ISO 1250, eye.
  - `am-item46.png`: R52_2076 (0.7 px) and R52_2070 (6.0 px), ISO 3200, zone.
  - `am-item20-zoom.png` and `am-item46-zoom.png`: 4x zooms of a 120 px window.
  - What they show: on sharp frames the D map has oriented stripe structure on fine feather barbs and hair. Strong
    in-band texture (the jay's blue wing checker) has none. On soft frames the D map is noise.
- Render against JPEG, measured on the PNG panels (per 32 px tile; scratch helper `maze.py`):
  - On sharp frames, tiles with mosaic alias are where the camera JPEG has the most fine luma energy: corr(alias,
    JPEG hp energy) +0.82 / +0.91 / +0.94.
  - Our render has no extra fine energy there: render/JPEG hp energy in the top-20 % alias tiles is 0.59-1.04, against
    1.03-1.47 elsewhere, where the excess is our noise.
  - So the maze is how MHC shows real mosaic content; it is not energy that the render adds. In the 4x zoom the JPEG
    renders the same barbs as clean directional strokes (Canon's demosaic is direction-adaptive, inferred).

### 5.2 Ranking against the pair scale (step 3)

Within-burst ranking, all ISO:

| stat | rho_wb | rho_s | pacc (pairs) | pacc_s (pairs) | auc12 (pairs) |
|---|---|---|---|---|---|
| merged11 p (AF box) | 0.541 | 0.428 | 0.761 (1322) | 0.653 (647) | 0.806 (196) |
| A1 crop | 0.599 | 0.412 | 0.788 (1366) | 0.684 (670) | 0.793 (203) |
| A2 crop | 0.355 | 0.407 | 0.676 | 0.640 | 0.788 |
| A3 crop | 0.365 | 0.358 | 0.687 | 0.646 | 0.759 |
| A4 crop | 0.413 | 0.328 | 0.722 | 0.675 | 0.749 |
| A1 AF box | 0.473 | 0.366 | 0.736 | 0.628 | 0.695 |
| S1 crop (control) | 0.714 | 0.536 | 0.854 | 0.727 | 0.837 |
| S1 AF box (control) | 0.539 | 0.393 | 0.750 | 0.666 | 0.739 |

Paired differences against merged11 p (burst bootstrap 95 % CI):
- A1 crop: pacc +0.028 [-0.015, +0.081]; pacc_s +0.031 [-0.039, +0.109]; auc12 -0.013 [-0.059, +0.026].
- A1 AF box: pacc -0.025 [-0.064, +0.027]; auc12 -0.112 [-0.222, -0.020].
- A4 crop: pacc -0.039 [-0.110, +0.025].
- S1 crop: pacc +0.093 [+0.045, +0.150]; pacc_s +0.074 [+0.015, +0.141].

Incremental value (LOBO logistic, y = D < 3 px, 365 frames; the statistic enters as its burst-centred rank):
- merged11 + A1 crop: AUC 0.832 to 0.860 (+0.028 [+0.002, +0.059]); pacc +0.019 [-0.011, +0.048]; pacc_s +0.007
  [-0.054, +0.067].
- merged11 + S1 crop: AUC +0.026 [-0.006, +0.058]; pacc +0.061 [+0.033, +0.094]; pacc_s +0.053 [+0.008, +0.105].
- A1 over merged11 + S1 (crop): AUC +0.004 [-0.003, +0.013]; pacc -0.008 [-0.030, +0.013]; pacc_s -0.011 [-0.036,
  +0.014]. No added value.
- A1 over merged11 + S1 (AF box): AUC -0.003; pacc -0.005.
- merged11 + A1 AF box: AUC +0.003 [-0.014, +0.019].

ISO bands (within-burst pair accuracy, pacc / pacc_s):

| ISO band | frames | bursts | merged11 | A1 crop | A4 crop | S1 crop |
|---|---|---|---|---|---|---|
| < 1600 | 64 | 8 | 0.837 / 0.679 | 0.888 / 0.714 | 0.786 / 0.607 | 0.923 / 0.821 |
| 1600-5000 | 174 | 17 | 0.785 / 0.668 | 0.804 / 0.677 | 0.780 / 0.745 | 0.854 / 0.717 |
| >= 6400 | 133 | 15 | 0.677 / 0.627 | 0.714 / 0.686 | 0.596 / 0.594 | 0.819 / 0.720 |

- A4's contrast-free form wins only at the sharp end of ISO 1600-5000 (0.745 vs S1 0.717; 353 pairs, no CI computed).
- Noise hides the alias at ISO >= 6400: A4 0.596.

### 5.3 Motion-marked frames (step 4)

- Only 6 frames have the user's motion mark (items 7, 8, 30 x3, 31); 6 are in the fit set.
- Burst-centred rank of A1 crop: 0.00, -0.38, -0.25, -0.38, -0.50, -0.10. These frames are also blurrier than their
  burst median on the pair scale (D 4.7-6.6 against medians 3.6-6.3). Motion lowers A1, but no more than the same
  defocus would.
- The AF-box A1 ranks are mixed (-0.50 to +0.50).
- Not a motion detector. The directional form (alias along one axis only) is untested; n is too small.

## 6. Verdict and reasons

- **Kill** as a rating input.
  - A1 is fine-detail energy measured through a narrower and noisier window. It carries no information beyond S1 on
    the same region (incremental CI centred on 0).
  - The contrast-free forms (A2-A4) are worse because their denominators are noisy.
  - The hypothesis that alias saturates later at the sharp end fails: rho_s 0.412 vs S1 0.536, auc12 0.793 vs 0.837.
- Kill criterion used: incremental over merged11 + the same-region in-band control. Lower CI >= 0 and point >= +0.01
  on pacc was required; the result is -0.008 [-0.030, +0.013].
- Side finding (not an Alias Meter result): on the pair crop, readings beat merged11's AF box against the pair scale.
  S1 crop pacc +0.093 [+0.045, +0.150]; the same S1 on the AF box only matches merged11 (-0.010).
  - This is partly by construction: the user judged that crop.
  - It still means that a pair-scale target needs readings on the pair crop region (the eye or head part).
  - This differs from section 5g of KNOWLEDGE, where whole-frame grades agreed better with the AF box than with the
    eye zone. Magpie should decide which region the levels should follow.
- Display option, not tested: the maze in the RAW view is MHC on real one-axis-beyond-Nyquist content. An
  edge-directed green interpolation (e.g. Hamilton-Adams, already prototyped in 5f, or a D-map-gated direction choice)
  would render it as strokes the way the camera JPEG does. Within-burst rating does not need it (5f: demosaic choice
  did not change box accuracy).

## 7. What is derived, checked, cited, guessed

- Derived: the fold and sign rule for k, and that D measures one-axis-beyond-Nyquist content only.
- Checked numerically: the fold rule (band-limited, corner-only and one-axis scenes); the null; A2 against D at three
  noise levels; A4's immunity to a 5 % noise-model error.
- Cited from the record: OLPF present on the R5 Mark II (Canon specifications, KNOWLEDGE 7); C-RAW L0 quantisation
  steps (KNOWLEDGE 5g).
- Inferred:
  - the OLPF spot spacing of about 1 px;
  - C-RAW quantisation as the cause of the low-ISO k 1.10;
  - Canon's direction-adaptive demosaic.
- Guessed: none of the numbers.

## 8. Files

- `notes/eagle/proto/2026-10-14-alias-meter.py`: the estimator and the synthetic check (`python <file>`).
- `notes/eagle/proto/2026-10-14-alias-meter-run.py`: readings on the pair crop and the AF box of the Pair Rating
  frames.
- `notes/eagle/proto/2026-10-14-alias-meter-eval.py`: metrics, CIs, LOBO and motion.
- `notes/eagle/proto/2026-10-14-alias-meter-png.py`: side-by-side panels.
- Scratch (`<magpie-data>/_scratch/alias-meter/`): `frames.csv`, `eval.txt`, `synthetic.txt`, the PNGs, `zoom.py`,
  `maze.py`.
