# Blue-channel noise on the R5 Mark II and the R1 (2026-10-07, eagle spike)

Status: finding recorded, cause narrowed, not fully resolved. Research only; no runtime change.

## 1. The finding

The per-frame noise model (`notes/eagle/2026-10-07-noise-model-design.md`, section 2.1) assumed one shot-noise slope
`a` (DN per photo-electron) for all four Bayer planes. On the two newer bodies the blue plane is noisier per electron:

- Shot-slope gain g_B = a_B / a_G (axial-residual ratio, `analysis-scripts/rawnoise/noise/bodies.py`, one 1024-row
  band through the frame centre; output `$MAGPIE_SCRATCH/rawnoise/noise/spike/bodies.md`):
  - R5 Mark II: 1.18 / 1.13 (ISO 1000, two frames), 1.28 (ISO 5000); park1 prototype 1.18-1.22 (ISO 1000-12800).
  - R1: 1.20-1.54, median 1.32 (8 frames, ISO 12800-102400).
  - R5: 0.90-1.05, median 0.985 (9 frames, ISO 800-51200).
  - g_R: 0.90-1.14 over the three bodies (R5 Mark II 0.97-1.05, R1 1.02-1.14, R5 0.90-1.06).
- Dark-Strip read-noise ratio b_B / b_G (strip columns, column means removed, `field/rawfeat.py` `ob_variances`):
  - R5 Mark II samples: 1.29-1.30 (3 frames). R1: 1.30-1.36 (8 frames). R5: 1.00-1.08 (9 frames).
  - b_R / b_G: 1.04-1.12 on all three bodies.

## 2. Tests run in this spike

All on the sample folders `$MAGPIE_DATA/raw-samples/<body>/` and the park1 set, read only. Throwaway probes, not kept.

### 2.1 Does the blue excess follow the as-shot white balance?

If the camera applied the as-shot white-balance multiplier to blue before the ADC, the blue gain would be the as-shot
B/G multiplier (1.3-3.1 on these frames) and b_B / b_G would change by its square from frame to frame.

- park1, R5 Mark II, 61 frames spread over the set, ISO 160-10000, as-shot B/G multiplier 1.48-2.09 (exiftool
  `WB_RGGBLevelsAsShot`): b_B / b_G median 1.31 (ISO < 800, n 3), 1.32 (ISO 800-3199, n 19, sd 0.017), 1.29
  (ISO >= 3200, n 39, sd 0.023); full range 1.25-1.38. Correlation with the as-shot B multiplier -0.19, -0.07, -0.48.
  An as-shot gain predicts a 2.0x change of the ratio across this multiplier range; the observed spread is +-5 %.
- R1 samples, 8 frames, as-shot B multiplier 1.81-2.57: b_B / b_G 1.30-1.36, correlation -0.54.
- b_R / b_G on park1: band medians 1.00, 1.03, 1.03.

Result: the blue excess is a fixed property of the body. It does not follow the as-shot white balance, and it is flat
in ISO from 160 to 10000, across the suspected dual-gain switch near ISO 800.

### 2.2 Daylight white-balance multipliers (a camera constant in the maker notes)

`WB_RGGBLevelsDaylight` B/G: R5 1.872 (1917/1024; 1.828 in one firmware), R5 Mark II 1.549, R1 1.575.
R/G: R5 1.899 (or 1.950), R5 Mark II 1.868, R1 1.855.

- R5 / R5 Mark II blue ratio 1.21, R5 / R1 1.19; red ratio 1.02 for both.
- So the raw blue response to a grey target, relative to green, is about 1.2x higher on the newer bodies, and red is
  unchanged. This fits a blue gain of about 1.2 if the colour-filter and quantum-efficiency ratios are close to the
  R5's. It cannot by itself separate gain from quantum efficiency (a back-illuminated sensor usually gains most in
  blue QE). The noise slope g_B can: QE does not change DN per electron.

### 2.3 Spatial correlation and code histograms

- Dark Strip, lag-1 same-plane autocorrelation, per plane: equal in B and G within each frame (for example R1:
  -0.007 to +0.019 in all planes). R5 Mark II ISO 1000 has horizontal -0.11 in all four planes; R5 at ISO 12800-51200
  has horizontal +0.08 to +0.12 in all planes. No plane-specific filtering, so a weaker in-camera noise filter on blue
  does not explain the blue excess.
- Image code histograms show periodic combs in every plane on all three bodies (periods 2.6-12 codes, minimum count
  1-20 % of the median, no fully empty codes). So the RAW values pass through a non-integer digital scaling at a
  precision finer than one output code, on the R5 too. This voids the earlier argument "no empty codes, so the blue
  gain is analog": a digital gain applied before the final rounding leaves no empty codes either.

## 3. Interpretation

Model: blue passes a gain g ahead of part of the read noise. With f the fraction of the green read variance that
enters before that gain, b_B / b_G = f g^2 + (1 - f), and the shot slope ratio is g.

- R5 Mark II: g 1.20 gives f = 0.29 / 0.44 = 0.66. R1: g 1.32 gives f = 0.31 / 0.74 = 0.42.
- A pure digital gain on the final value would give b_B / b_G = g^2 exactly (1.44 and 1.74). Observed 1.29 and 1.31.
  So either part of the read noise enters after the gain (an analog per-colour gain, for example a per-colour ramp
  slope in a column-parallel single-slope ADC, which is a standard design: see the patent survey below), or g_B is
  overestimated and the true gain is sqrt(b_B / b_G), about 1.14 on both bodies.
- The constant ratio over ISO 160-10000 means f does not change with ISO. That suggests both noise parts are upstream
  of the ISO gain.
- Point against a g_B overestimate on the R1: the R5 gives g_B 0.99 with the same estimator, so the method has no
  general bias. Point for it: on the R1 g_B correlates +0.60 with the as-shot B multiplier (warmer light, less blue
  signal, fewer high-signal blue tiles); the outlier 1.54 is a frame with B multiplier 2.55.

On stacking: the R5 Mark II and the R1 are stacked back-illuminated designs and the R5 is front-illuminated, so the
user's guess fits the data. But per-colour gain in the column readout does not need stacking; column-parallel ADCs
with per-colour ramp slopes are an older technique. With one older body and two newer ones, "stacked" and "newer
readout generation" cannot be separated here. Inferred, not verified.

## 4. What it means for the noise model

- Green-only readings are unaffected: the green slope a from the quincunx G1/G2 residual and any G1 x G2 term use
  green only.
- v1 (`lum_r2post`, `field/rawfeat.py` `lum_features`) uses G x (R+B). Its noise variance per cell is
  (n_G1 + n_G2)(n_R + n_B) with n_k = a m_k + b_k. b_k is already per plane (from the strip), so only the blue shot term
  is low by (g_B - 1) a m_B. With m_R about m_B and shot noise dominant: n_R + n_B is low by about 10 % (R5 Mark II)
  and 16 % (R1), so z is about 5 % and 8 % too high. This is small next to the error of the ISO table a on the R1
  (table a 49 against measured 17 at ISO 12800).
- Recommendation: keep b per plane (done). Add g_B as a per-body constant, pooled over a folder (median of frames with
  rel se < 3 %), with sqrt(b_B / b_G) from the strip as the per-frame fallback. Phase 2 of the noise model, low
  priority. Any per-plane noise threshold in the Bayer Denoiser should use it too.

## 5. Open questions and next tests

- True g on the R1: g_B 1.32 or sqrt(b ratio) 1.14? Test: g_B on R1 frames with strong blue signal (daylight sky,
  B multiplier below 1.8) against warm-light frames. Kill the "analog gain with post-gain noise" reading if g_B falls
  to about 1.14 on blue-rich frames.
- Stacking or generation: measure b_B / b_G and the daylight multipliers on an R6 Mark III, R8, RP or EOS R file. If a
  front-illuminated newer body shows about 1.3, the cause is the readout generation, not stacking.
- The histogram combs: identify the per-plane digital factors (ISO trim at 1/3 stops, per-plane calibration).

## Sources

- Per-colour analog gain in CMOS readout, including per-colour column ADC ramp slopes and line-rate alternating
  per-colour PGAs: US patent application 20090310001 (Solid-state imaging device, driving method thereof, and camera),
  https://patents.justia.com/patent/20090310001 ; US 11290674 B1 (column amplifier capacitor switch to adjust analog
  gain), https://patents.google.com/patent/US11290674
- photonstophotos (Bill Claff) reports noise reduction in R5 Mark II raw data at all ISOs (via forum summaries; not
  read at the source in this spike): https://www.photonstophotos.net/GeneralTopics/Sensors_&_Raw/Read_Noise.htm
- No public per-channel measurement of these bodies was found in this spike.
