# Per-frame noise model: design (eagle, 2026-10-07)

Step 7 of section 6 in `notes/eagle/2026-10-07-diffraction-noise-plan.md`. The job is to replace the R5 Mark II-only
noise constants with per-frame measurements, so that every RAW reading, and the diffraction-scaled SNR, works on any
body. Research note only: no runtime change. Prototype: `notes/eagle/noise_model_proto.py` (PROTOTYPE, not runtime
code). Scratch outputs: `<scratch>/rawnoise/noise/` (`proto_run1.txt`, `proto_run2.txt`, `preview_afr.py`,
`preview_afr.txt`).

Labels: the AUC preview in section 3.4 uses the user's own grades (human ground truth), from `merged854/merged_v2.csv`.
The 2026-10-07 label copy agrees with them on 98.5 % of the 742 frames it grades. No agent labels are used.

## 0. Summary

- A measured per frame works on all three bodies at hand (R5 Mark II, R1, R5). Its standard error is 0.3-3 % at
  ISO >= 800 for one 1024-row band.
- On the R5 Mark II it agrees with the v2 spike's `a_frame`: ratio 0.89-1.00, median 0.982, 13 park1 frames. The small
  low bias comes from the new quantile constant and the band position.
- It does **not** agree with NOISE_A. NOISE_A / a_measured is 0.86-2.81 and is not monotone in ISO, so the table is
  not the physical gain (this confirms the 2026-10-06 checkpoint). The R5 Mark II check therefore asks the new estimator
  to agree with the v2 `a_frame` and with 2.63 x ISO/1000, not with NOISE_A.
- New finding: "one a for all planes" is false on the R5 Mark II and the R1. The blue plane has a 1.18-1.22x
  (R5 Mark II) and 1.32-1.37x (R1) higher shot slope, and 1.25-1.30x higher Dark-Strip variance. Red is about 1.0-1.07x.
  On the R5 all planes match (0.98-1.06).
- Offline preview on the 854 set: putting the per-frame a into v1 leaves `lum_r2post` unchanged inside every ISO band
  (paired diff within +-0.002). With the Fusion weights not refitted, pooled `v1_tot` loses 0.004 [-0.009, -0.001].
  That loss comes from the ISO-dependent z rescale (z rises 1.03-1.68x), which fixed weights cannot follow. A Fusion
  refit is part of the change.
- The sharplib RAW functions need no ABI change: a one-entry `sharp_raw_noise` table {ISO, a_frame} gives a constant a.
  The JPEG grain prior needs a new export, and it is a different quantity (JPEG grey levels after the tone curve, NR and
  sharpening). Section 4 gives the options.

## 1. Inventory: fixed noise tables and priors in the runtime

R5 Mark II tables that the per-frame model replaces:

- `field/rawfeat.py:75-91` NOISE_A, and `noise_a(iso, scale)` at :99.
  - Assumes: a(ISO) of the R5 Mark II at 14 bits, fitted from auto-minus-cross green power (the fit script is lost,
    checkpoint :363). It is non-physical: 0.86-2.81x the measured gain.
  - Read instead: `a_frame`, the quincunx fit on the band rows that the RAW path already reads (section 2).
  - Used by `lum_features` at :253 (v1 `lum_r2post`, `lum_z2_log10`, both Fusion inputs).
- `field/rawfeat.py:94,104` BITS_REF and `bit_scale(nbits)`.
  - Assumes: the gain scales as 2^(nbits-14).
  - Read instead: nothing. A measured a already carries the bit depth. Keep it only for the fallback chain.
- `field/rawfeat_cpp.py:29,146-166,186` `noise_table(scale)`.
  - It passes NOISE_A x scale to `sharp_raw_lum_features`. None means the library's built-in copy of the same table
    (`../sharplib/src/rawfeat.cpp:53`, kIso/kA).
  - Read instead: a one-entry table {iso, a_frame}. `interp` clamps to the end values, so a is constant.
- `field/denoise.py:122,173,191` (Bayer Denoiser).
  - Same table, through `rawfeat_cpp.noise_table(a_scale)`. In the library, `denoise.cpp:88` calls `sharp_raw_noise_a`.
  - Read instead: the same one-entry table.
- `../sharplib/src/grain.cpp:38-49` PRIOR_ISO/PRIOR_E.
  - What it is: the R5 Mark II JPEG grain energy per operator (HP, DOG, GY, G2, G05) and ISO, with NR off.
  - Use: a cap of `grain_cap` (4) x `prior_at(k, iso)` on the box's flat-block grain (`grain_estimate`, :106-127).
  - Feeds: Detail Contrast (`lib_p`, MODEL_V `lib3g16d`), the subject variant and the Library View cards.
  - Read instead: a per-frame grain prior passed through a new export (section 4.2).
- `field/focus_abs.py` fa_p, B_ISO 0.2835 x log2(ISO/1600).
  - It uses ISO as a noise proxy, fitted on the R5 Mark II (MODEL_V `fa4d`).
  - Read instead: not in scope here; fa_p also has hf_snr from the measured `fa_sn`. Candidate for a later refit with
    log2(sigma_raw at mid-grey) in place of ISO.
- `field/rawgate.py:30-60,103-116` Noise Anchor.
  - Reference ln fa_sn = 0.7733 + 0.3821 ln(ISO/1600), ANCHOR_T 2.3, all from the R5 Mark II (GATE_V g5, CAL_V na1).
  - It works in the JPEG fa_sn domain, which is measured per frame. Only the reference curve and the threshold are R5 Mark II.
  - Read instead: unchanged in this step. A later option is a gate on the RAW SNR at the window, m / sqrt(a m + b),
    which is body-independent.

Already per frame (no change needed):

- Dark Strip b (`rawfeat.ob_variances`, :152).
- `fa_sn` (`focus_abs.py:479`): flattest quarter of 16 px JPEG blocks.
- Blur Meter NOISE_K 3.0 (`blurmeter.py:55`): a factor on the frame's own noise floor.
- Library View GRAIN_K (`libview.py:274`): display factors on the frame's own grain energies.
- The Fusion term Ln = log2(fa_sn / s0) (`merged.py`): measured, but s0, lo and hi were fitted on the R5 Mark II.
  It is a weight schedule, not a noise table.

## 2. The model

### 2.1 Observation model

For a Bayer plane k (R, G1, G2, B), with signal m above black in DN:

    var_k(m) = a g_k m + b_k  (+ c m^2)

- a is the shot-noise slope of green, in DN per photo-electron. It equals 1/(conversion gain) and is proportional to ISO.
- g_k is the plane gain relative to green (g_G = 1). Measured: g_B 1.18-1.22 on the R5 Mark II, 1.32-1.37 on the R1,
  about 1.0 on the R5 (section 3.3).
- b_k is the read-noise variance of plane k in the Dark Strip (columns with their means removed, as now). Measured
  b_B / b_G is 1.25-1.30 on the R5 Mark II and the R1, and about 1.08 on the R5.
- c is a PRNU-like m^2 term. It is not separable from scene texture in one frame (section 2.3), so it is not used.
- b_row is the row-mean variance in the strip beyond b/ncols, i.e. row banding. It is small at low ISO. On the R5 at
  ISO 12800-51200 it is 9-1844 DN^2 against a per-pixel b of 4000-124000. Reported only. A cross spectrum sees it on
  its fx = 0 column.

Inferred, not verified: g_B > sqrt(b_B / b_G) means part of the read noise enters after the blue gain. This fits a
per-channel analog gain ahead of the ADC on the newer bodies. A digital gain would leave empty codes, and the strip
has none in any plane.

### 2.2 Estimator of a (the green slope)

1. Quincunx residual on the greens: D = G1 - mean of the 4 diagonal G2 neighbours at +-1 sensor px. Also the reverse
   (G2 against G1), which doubles the tiles. For white noise, var(D) = 1.25 sigma^2. A smooth scene cancels to second
   order.
2. Tiles of 32 x 32 plane px (64 sensor px). For each tile: m = mean of the green, v = var(D) / 1.25.
   - Drop a tile when it has clipped pixels, by a pile-up test at the band's maximum code (more than 0.05 % of samples
     at one code above half the white level), when its mean is above 0.6 x (white - black), when its mean is below
     M_MIN 20 DN, or when it overlaps the AF window +- 64 px (the runtime excludes the window, as v2 does).
3. 16 log-spaced m bins, each needing at least 8 tiles.
   - In each bin take the 25th percentile of v. Divide it by the 25th percentile that pure white noise gives for the
     same residual and tile size, found by simulation (`noise_quantiles`). v2 used the hand constant 0.970.
   - The low quantile ignores tiles where scene texture leaks into D.
4. Weighted least squares of (q_bin - b_G) = a m_bin through the origin, with b_G = (b_G1 + b_G2) / 2 fixed from the
   strip and weights n_bin / q_bin^2. se(a) comes from the scatter of the bins about the line.
5. g_R, g_B: the same steps with the axial residual (p - mean of its 4 same-plane neighbours at 2 sensor px). It is run
   on R, B and G1, and g_k = a_k^ax / a_G1^ax. The ratio cancels most of the axial residual's texture leakage, which is
   larger than the quincunx's.
6. Validity:
   - relative se of the predicted variance at the window mean: se_a m_w / (a m_w + b);
   - n_bins >= 3;
   - the contamination ratio (q10/q25 against pure noise; 1.0 means noise-like, below 0.9 means texture-dominated).

### 2.3 Robustness, checked on synthetic data

The synthetic scene has a smooth gradient of 50-9000 DN, 1/f texture of relative amplitude 0.3 or 1.0, a flat sky, a
near-black area and a clipped area. Noise is Poisson-Gaussian with known a and b. Run with
`--synthetic` (8 cases); relative errors of a:

- ISO 1600-like (a 4.2, b 120), optics blur 1 px: -0.6 %. Unblurred texture (the worst case): +29 %.
- ISO 12800-like (a 33.7), blur 1 px: -3.5 %. Strong unblurred texture: +42 %.
- ISO 51200-like (a 135): -4 %. At a few electrons per DN the Poisson noise is non-Gaussian, so the variance of a tile
  variance is larger and the q25 reads low.
- ISO 100-like (a 0.26, b 19), blur 1 px: +32 %. Unblurred: +51 %. With 0.5 % PRNU: +44 %.
  - Cause: relative texture adds variance proportional to m^2, which at low ISO competes with a m over the whole m
    range.
  - A quadratic fit takes most of it out (a_quad -15 %), but texture and PRNU have the same m^2 form, so the c term is
    not interpretable.
  - The real data agree: at ISO 100-320 the R5 Mark II reads a/kISO 2.8-3.6 against 2.63 at ISO >= 500 (v2 spike).
- b from the strip: within 1 % in every case.
- Contamination ratio: 0.92-0.99 on every synthetic case, so it does not flag a texture bias reliably. Do not rely on it.

Consequence: at ISO < 800, the frame's own a is biased high by up to tens of per cent on textured frames. Use the body
slope from the folder instead (fallback chain below). The bias in the noise prediction matters less there, because at
low ISO the window signal is far above the noise and z is large. A 30 % error in a moves z by 14 % and
log10 z by 0.06.

### 2.4 Fallback chain (no body tables)

1. `a_frame`, when ISO >= 800, n_bins >= 3 and the relative se at the window mean is <= 5 %.
2. Else the pooled a for the folder key (model, ISO, shutter mode, nbits): the median of valid `a_frame`, as in the v2
   `pool_key` / `pool_noise`.
3. Else the body slope times ISO: k_body = the median of a_frame / ISO over valid frames of the same model and nbits
   with ISO >= 1600 in the folder.
4. Else the window's own quincunx estimate (texture-biased high, which errs toward lower z, the conservative side).
5. NOISE_A stays only as the last-resort legacy value, flagged in the row (`noise_src = legacy`). It must not be
   reached on a folder that has any frame at ISO >= 1600.

Steps 2-3 depend on the folder, so a frame's value can change when more frames are measured. For the viewer, cache
`a_frame` per frame (deterministic), and apply the pooled value when the row is scored, not when it is measured. Then
a rescore needs no remeasurement.

### 2.5 Cost

- Prototype: 0.5-2.3 s per frame. This is numpy over a 1024-row full-width band, both quincunx directions plus three
  axial passes, about 3800 tiles.
- Runtime form: one quincunx direction on the band the RAW path already decodes (`band_rows`, up to 1024 rows to the
  window's right edge). The v2 spike measured 40 ms median (190 ms p95) for that step in numpy (2026-10-06 spike, cost
  table). No extra decode.
- A C kernel in sharplib (tile variances only, the binning and fit stay in Python) would bring it to a few ms. That is
  optional: 7000 x 40 ms = 4.7 min on one core, about 1 min on 6 threads.
- g_R and g_B: the axial pass adds about 2x. Compute it only when the per-plane form is adopted (phase 2).

## 3. Validation protocol (sparrow spike)

### 3.1 Data

- Multi-body: `$MAGPIE_DATA/raw-samples/<body>/` (INDEX.tsv; read only). Present: R1 8 files (ISO 12800-102400), R5 9
  (800-51200), R5 Mark II 3 (1000, 5000). No other body is local.
- park1 R5 Mark II: all frames of the 854 set (paths in `feat854_v3.csv`), at least 150 of them, all ISO keys.
- Labels: `merged854/merged_v2.csv` grade (the user's human grades), y = sharp; with a cross-check on the copy
  `<scratch>/rawnoise/labels/ratings_user_2026-10-07.csv`.

### 3.2 R5 Mark II agreement

- a_new / v2 `a_frame`: median in [0.95, 1.05], 90 % of frames in [0.90, 1.10]. Prototype on 13 frames: median 0.982,
  range 0.890-0.999.
- a_new / (2.633 ISO/1000) at ISO >= 500: median in [0.93, 1.07]. Prototype: 2.48-2.80 / 2.633 = 0.94-1.06.
- NOISE_A / a_new: report it per ISO key as the documented size of the change. It is not a pass condition.

### 3.3 Spread across bodies and ISO (prototype numbers, one 1024-row band through the frame centre)

Per frame a (green, DN/e-), a/kISO = a / (ISO/1000), b_G = the mean of b_G1 and b_G2 (DN^2), and g_B:

- R5 Mark II (park1 13 + samples 3; fastmeta reports `R5m2`):
  - ISO 400: a 1.12, a/kISO 2.80, b_G 99
  - ISO 500: a 1.28, a/kISO 2.57, b_G 141
  - ISO 800: a 1.98, a/kISO 2.48, b_G 96
  - ISO 1000: a 2.46 / 2.47, a/kISO 2.46 / 2.47, b_G 153 / 152, g_B 1.18
  - ISO 1600: a 4.20, a/kISO 2.63, b_G 153
  - ISO 2000: a 5.16, a/kISO 2.58, b_G 239
  - ISO 2500: a 6.59, a/kISO 2.63, b_G 372
  - ISO 3200: a 8.40, a/kISO 2.63, b_G 554
  - ISO 4000: a 10.36, a/kISO 2.59, b_G 881
  - ISO 5000: a 12.96 / 14.21, a/kISO 2.59 / 2.84, b_G 1392 / 1749
  - ISO 6400: a 16.88, a/kISO 2.64, b_G 1970, g_B 1.20
  - ISO 8000: a 21.62, a/kISO 2.70, b_G 3061
  - ISO 10000: a 25.60, a/kISO 2.56, b_G 4900
  - ISO 12800: a 33.25, a/kISO 2.60, b_G 7807, g_B 1.22
  - Overall a/kISO 2.46-2.84, median 2.60.
  - b_G at ISO 800 (96) is below ISO 500 (141) and ISO 400 (99). This is consistent with a dual-gain switch at about
    ISO 800 (inferred, not verified).
- R1 (samples 8):
  - ISO 12800: a 17.4, a/kISO 1.36, b_G 834, g_B 1.37
  - ISO 16000: a 21.4, a/kISO 1.34, b_G 1295, g_B 1.32
  - ISO 20000: a 29.6 / 30.9, a/kISO 1.48 / 1.54, b_G 2110 / 2054
  - ISO 51200: a 67.8, a/kISO 1.32, b_G 12998
  - ISO 64000: a 84.2, a/kISO 1.32, b_G 21263
  - ISO 80000: a 106.7, a/kISO 1.33, b_G 31876
  - ISO 102400: a 128.4, a/kISO 1.25, b_G 49358
  - Median 1.335. The two ISO 20000 frames have the largest se (2.6 %, 5.4 %) and the largest c, so texture is the
    likely cause.
  - R1/R5 Mark II slope ratio 1.335 / 2.60 = 0.51, against the pixel-area ratio 0.535 (derived in KNOWLEDGE.md).
- R5 (samples 9):
  - ISO 800: a 2.73 / 2.23 / 2.42, a/kISO 3.42 / 2.79 / 3.03, b_G 20-23, g_B 0.99
  - ISO 1600: a 4.49, a/kISO 2.81, b_G 72
  - ISO 12800: a 42.2 / 35.4 / 35.6, a/kISO 3.30 / 2.76 / 2.78, b_G 8838 / 4037 / 4381, g_B 0.99
  - ISO 25600: a 83.0, a/kISO 3.24, b_G 33636
  - ISO 51200: a 154.3, a/kISO 3.01, b_G 123265
  - Median 2.79.
  - At ISO 12800 one frame (8890970493) has 2x the b, 1.2x the a and 14x the b_row of the other two. Possibly a
    different readout mode or in-camera processing; open.
- Pass conditions:
  - within one body and nbits, at ISO >= 1600: relative sd of a/kISO <= 10 %;
  - g_B: sd <= 5 % within a body;
  - b_G monotone in ISO above the dual-gain switch.
  - Report any frame outside +-15 % of its body median, with its se and contamination.

### 3.4 Effect on v1 on the 854 set

Protocol, as in `notes/2026-10-06-rawnoise-v3.md`: Mann-Whitney AUC, paired differences against the current
reading, burst bootstrap 2000, seed 20261006, ISO bands < 1600 / 1600-5000 / >= 6400.

- Variant C1: v1 with a = a_new (green slope, all planes), same windows. Exact offline form from the stored columns:
  z_new = z_old sqrt(vpb_old / vpb_new); w24 cancels.
- Variant C2: C1 plus per-plane a g_k. This needs the numpy path, or a library export with per-plane a (phase 2).
- For each variant: AUC of `lum_r2post`, `lum_z2_log10` and `v1_tot`, both before and after a Fusion refit.
  - The refit uses the merged weights protocol, 804 rows at ISO >= 1600, leave-one-burst-out.
- Report the z scale distribution new/old per ISO band.

Preview (eagle, offline from `feat854_v3.csv` with v2 `a_frame`, Fusion weights not refitted; 839 rows):

- Rebuild check: vpb exact; posterior max abs error 2.7e-7.
- a_old / a_frame median 1.62. z_new / z_old: median 1.57, p10 1.03, p90 1.68.
- `lum_r2post`: all 0.879 -> 0.878, diff -0.001 [-0.001, +0.000]. Band 1600-5000: -0.000 [-0.002, +0.001]. Band
  >= 6400: -0.002 [-0.004, +0.000].
- `lum_z2_log10`: all 0.800 -> 0.779, diff -0.020 [-0.035, -0.006]. Inside the bands: -0.002 [-0.011, +0.006] and
  -0.002 [-0.024, +0.010].
- `v1_tot` (merged weights unchanged): all 0.883 -> 0.879, diff -0.004 [-0.009, -0.001]. Bands: -0.001
  [-0.004, +0.002] and -0.001 [-0.014, +0.006].
- The band < 1600 (50 rows) gives NaN: one class only.
- Reading: inside an ISO band the per-frame a changes nothing. Across bands, NOISE_A's non-monotone inflation acted as
  an ISO-dependent offset on log10 z, and the pooled ranking had adapted to it. Pooled AUC is exactly what a refit
  restores. On the R5 Mark II the change is neutral at best: its value is that the readings become valid on other
  bodies.

### 3.5 Kill criterion

- Stop and debug, without proceeding, if section 3.2 fails: median outside the ranges, or more than 10 % of frames
  outside +-10 % of v2 a_frame.
- Adopt (C1 with refit) when all of these hold:
  - pooled `v1_tot` (refitted, leave-one-burst-out) paired diff against the current Fusion has a lower CI bound
    >= -0.010 and a point estimate >= -0.003;
  - no ISO band has an upper CI bound < 0;
  - `lum_r2post` in each band is within +-0.005.
- Kill C1 (keep NOISE_A on R5 Mark II frames, use a_frame on other bodies only) when the refitted pooled diff has an
  upper CI bound < 0.
  - Then the table's inflation encodes something real (Hann factor, non-white noise NF 0.84-0.89, texture leakage). It
    must be found as a physical term, not as a table: test the Hann correction 1.9 and NF as the next candidates.
- C2 (per-plane) is adopted only if it beats C1 by a paired diff whose lower CI bound is > 0. Otherwise it stays a
  documented physical fact, unused.
- Cross-body (section 3.3) failures do not kill the change on the R5 Mark II. They block the claim "valid on other
  bodies" for the failing body.

## 4. The split

### 4.1 Python (`field/rawfeat.py`, the RAW path)

- New `noise_fit(band, ph, origin, black, white, obv, exclude) -> dict(a, a_se, n_bins, contam, m_lo, m_hi)`: the
  quincunx fit of section 2.2, one direction, numpy, with `noise_quantiles` precomputed as a constant table for
  TILE 32 (seeded, documented).
- `ob_variances` unchanged. Add `ob_row_var` (b_row), stored for diagnostics.
- The frame pipeline (`measure_frame` / `measure_rows`): run `noise_fit` on the band rows already decoded. Store
  `a_frame`, `a_se`, `noise_src` and `b_row` in the row.
- Scoring: the fallback chain (section 2.4) picks a. `lum_features(..., a=None)` takes the a explicitly. When a is
  None, the legacy table applies, so old callers keep their values.
- `rawfeat_cpp.noise_table(a=...)` builds the one-entry table {iso, a}. `denoise.py` does the same. No library change
  for the RAW path; SHARP_RAWFEAT_VERSION stays 1.
- `bit_scale` survives only inside the legacy fallback.
- Pooling per key (step 2-3) lives with the folder's rows: `af_field.py` after the pass, the viewer at scoring time.

### 4.2 sharplib (JPEG grain prior)

- The prior is a JPEG-domain quantity: grain energy in grey levels^2 of five operators, after the tone curve,
  demosaic, NR and sharpening. RAW a and b do not give it without a per-frame tone slope and per-body operator gains,
  which would be a body table again.
- New export, probed with `hasattr` in `field/boxbackend.py`: an extended measure call (or a params field) taking
  `const float grain_prior[NOP_COUNT]` (NaN or NULL = the built-in table, so ABI 4 callers are unchanged). No body
  tables move into sharplib; the built-in R5 Mark II table stays only as the legacy default.
- What the runtime passes, options:
  - (A) Predict from RAW: E_k = G_k (dY/dm)^2 (a m + b), with a per-frame tone slope from regressing JPEG grey on RAW
    mean over blocks. G_k would be calibrated on the R5 Mark II as a stated temporary assumption. Fails on NR-on frames
    and on any picture style with another sharpening.
  - (B) Measure per frame: the low quantile of flat-block grain energies over a wide JPEG region (the whole frame at
    the box scale, or 4x the box area). Deterministic and body-free. Costs an extra pass over more JPEG pixels; the size
    is unknown until measured.
  - (C) Pool per setting key (model, ISO, NR, picture style, sharpness): the q25 of the box grain over the folder's
    frames with that key, at n >= 8. Cheap (no new measurement), but it depends on the order of frames in the viewer.
  - Pick: (B), with "no cap" (iso <= 0 semantics) when B finds too few flat blocks on a non-R5 Mark II body. Applying
    the R5 Mark II prior to another body is worse than no cap. The cap changes 28 of 837 frames (`grain.cpp:14`), so
    this is low priority next to the RAW change.

### 4.3 Version constants

- `af_field.CACHE_V`: bump. Rows gain `a_frame`, `a_se`, `noise_src` and `b_row`, and `lum_*` change.
- `merged.MODEL_V`: merged6 -> merged7 with the Fusion refit (weights, s0, lo and hi refitted on the new z scale).
- `rawgate.GATE_V`: unchanged. The gate reads fa_sn, not the RAW noise. Bump only if the gate moves to a RAW SNR.
- `cppmodel.MODEL_V`: bump (`lib3g16e`) only when the grain prior of section 4.2 changes, and `grain_cap` with it.
- `SHARP_RAWFEAT_VERSION`: unchanged (no ABI change). The sharplib ABI stays 4; the grain export is a probed
  addition.
- The Bayer Denoiser output changes with a: its cache key follows CACHE_V.
- `docs/viewer/ALGORITHMS.md`: new glossary row "Noise Fit" (proposed), and the NOISE_A row marked legacy.

## 5. Prototype

`notes/eagle/noise_model_proto.py` (PROTOTYPE, not runtime code; numpy only; reads CR3 files read only via
`field.rawcrop`).

- `--synthetic`: 8 synthetic cases with known a, b and c; numbers in section 2.3.
- `FILE.CR3 ...`: per file a, se, a_quad, c, a_R, a_B, a_G1ax, g_R, g_B, b per plane, b_row, tiles, bins, m range,
  contamination, NOISE_A at that ISO, and the estimate and decode times. Numbers in section 3.3.
- Run: `.venv/bin/python notes/eagle/noise_model_proto.py <files>`. Output of the 33-file run:
  `<scratch>/rawnoise/noise/proto_run1.txt`. Per-plane gains: `proto_run2.txt`.

## 6. Open questions

- R5 at ISO 12800: one of three frames has 2x the b and 1.2x the a. Is this a readout mode (electronic shutter, high
  speed) or in-camera NR? The maker-note shutter mode should go into the pool key.
- Is the newer bodies' blue gain constant per body, or does it vary with the white-balance setting? The test is frames
  of one body under different WB presets.
- Low ISO: does the folder body slope (fallback step 3) beat the frame's own a on v1 at ISO < 800? The 854 set has
  only 50 frames there, all one class, so this needs round-3 picks or new labels.
- Grain prior option B: cost on a full-size JPEG, to be measured before it is chosen over C.
