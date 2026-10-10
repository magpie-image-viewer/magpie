# Smear Ellipse *(proposed)*: a RAW motion-blur reading that can feed the sharpness score

eagle, 2026-10-11. Design note, uncommitted. Prototypes: `notes/eagle/proto/2026-10-11-smear-ellipse.py` (synthetic),
`notes/eagle/proto/2026-10-11-smear-ellipse-real.py` (real AF windows, read-only). Label sources are named on every
number: **human** = the user's own grades and Motion tags; **agent** = agent labels or proxies; **synthetic** = known
truth in simulated data.

## 1. Recommendation

- Build **Smear Ellipse**: per-orientation RAW edge widths from the G1 x G2 cross-gradient energies (the RAW Edge Width
  machinery, `field/rawedge.py`), split into 8 edge-normal orientation bins, fitted as an ellipse
  `s^2(phi) = s^2 + (L^2/12) cos^2(phi - u)`. Output per AF zone: smear length L (sensor px), direction u, isotropic
  blur s (the minor axis, defocus + lens), the worst-direction width s_major, a significance z_R and a state.
- The ellipse minor axis is the defocus-versus-motion separation: defocus moves only the mean, motion moves only the
  cos 2 phi amplitude. A significance gate (z_R >= z*, z* set on a real static null) replaces the Blur Meter's bare
  length, so large defocus no longer reads as motion unless the scene itself is anisotropic.
- Feed it into the score as a **gated multiplicative penalty on p** (sparrow's option B form, refitted leave one burst
  out with the new reading), applied to every frame including the J5 fallback, because the burst 705 failure is a J5
  (JPEG-only) frame. Secondary: the worst-axis width s_major in place of the pooled width inside `x_E` (no new fitted
  weight). Within-burst-only ranking is the fallback if the pooled AUC cost is not acceptable.
- The exposure time, focal length and pitch from EXIF give a physical cap and prior in angular units
  (L_max = omega_max t f / pitch), replacing the focal-length-blind `V_MAX` px/s cap.
- Expected precision (synthetic, derived scaling below): at ISO 1600 on a sharp subject, smears of 8-10 sensor px are
  detected with about 10 000 edge px, 15 px with 1000; at ISO 6400 about 16 / 27 px; at ISO 12800 with low contrast
  nothing under about 32 px. Real bird eyes and outlines have more contrast than the synthetic scene and do better.
- Kill criteria in section 9. The first gate is cheap: a static defocus stack must not read as motion.

## 2. Problem statement

- Quantity: the linear smear of the subject's image on the sensor during the exposure, L (sensor px) and its axis u,
  separately from the isotropic blur s (defocus, lens, diffraction, OLPF, pixel aperture). The user's grade asks
  "is the subject sharp?"; a smear makes the worst direction soft while the best direction stays sharp.
- Observation model in the AF window, per green plane k in {G1, G2}, half-res sample x:
  `G_k(x) = [scene * PSF_iso(s) * PSF_smear(L, u) * pixel box](x_k) + n_k(x)`,
  `var n_k = a m + b_k` (a: the frame's own shot slope, Frame Noise; b_k: Dark Strip read variance), n_1 and n_2
  independent. G2 sits half a sample off G1 diagonally (R5 Mark II: (+0.5, -0.5) half px, read from
  `rawfeat_cpp.plane_offsets`, never assumed).
- Known per frame: a, b_k, black, white, plane positions (the RAW path), exposure t, focal length f, pixel pitch p
  (EXIF FocalPlaneXResolution), ISO. Unknown: scene, s, L, u. The scene's own anisotropy (a twig, a wing bar, hair
  strands) is the main nuisance: it is not noise and no noise model removes it.
- Smear length in px for an angular rate omega (rad/s) of the image relative to the sensor: `L = omega t f / p`
  (derived). Burst 705 (50 mm, 1/300 s, 4.39 um): 38 px per rad/s. A 500 mm lens at 1/1600 s: 71 px per rad/s.

## 3. Why the current readings miss motion (burst 705)

- An orientation-blind sharpness reading is dominated by the sharpest orientation. A smear along u leaves edges whose
  normal is perpendicular to u untouched (their profile does not change). The JPEG edge measures take local steepest
  gradients or the sharpest tiles (`fa_p`, `fa_tile75`), so they read the untouched orientation; a smear of fine
  texture can even make streaks that are steeper and more coherent than the texture was (sparrow, burst 705:
  `fa_tile75` 0.307 for 2156 vs 0.275 for 2154, `notes/2026-10-11-motion-into-fusion.md`).
- Pooled widths see part of it: synthetic, L 16, s 0.8, ISO 1600: pooled width 2.95 sensor px vs worst axis 5.37 and
  best axis 1.05 (prototype E1). RAW Edge Width's pooled `x_E` therefore underweights motion by about half in log2 s.
- Burst 705 (2026-10-10 card, R52_2152-2158, ISO 4000-12800, 1/300 s, 50 mm f/1.4, a head/hair zone): the noise gate
  is off (`fa_sn` 1.1-1.7), so Fusion runs J5 (JPEG only) and no RAW reading enters (sparrow). The RAW prototype on the
  same AF windows (section 7) reads 2154 pooled 1.11 sensor px and 2156 1.93: the RAW width already ranks 2154 as
  sharper. The fix needs a RAW read of gate-off frames, not only a better motion reading.
- Blur Meter quality on the **human** Motion tags (sparrow, 1746 frames with 3+ tiles, 93 tagged): AUC 0.690
  [0.561, 0.779] vs all, 0.739 [0.611, 0.822] vs graded sharp; 50 of 93 tagged frames read below 15 px. Graded
  soft/very soft non-motion frames have median 14.4 px, the tagged ones 14.2: the Blur Meter does not separate defocus
  from motion on human labels. Its penalty (option B) moved 95 frames down, of which 60 graded sharp and 8 tagged.

## 4. Approaches considered

### A. Smear Ellipse (pick): per-orientation edge widths, ellipse fit

- Derivation (checked numerically where noted). A straight edge with unit normal n, blurred by any PSF, is a 1-D step
  convolved with the projection of the PSF onto n. Variances add: `s_n^2 = s^2 + var(proj of smear)`. A uniform smear
  of length L along u projects onto n as a box of length `L |cos(phi - u)|`, variance `L^2 cos^2(phi - u) / 12`. So
  `s_n^2 = m + b cos 2phi + c sin 2phi`, with `m = s^2 + L^2/24`, `R = hypot(b, c) = L^2/24`, `u = atan2(c, b)/2`,
  `L = sqrt(24 R)`, `s^2 = m - R` (minor axis), `s_major^2 = m + R`.
- The step-width estimator assumes a Gaussian gradient profile. Cross-gradient energy of a box-blurred step relative to
  a Gaussian step of equal variance, 1-D, at measuring scales 0.6 / 2.4 / 7.2 half px and box 4-16: 0.958-1.000
  (checked numerically, prototype `check_box_vs_gauss`). The variance-matching model is good to 4 %.
- Noise: the per-bin energies are sums of G1 x G2 gradient products, unbiased by independent noise (RAW Edge Width
  argument). The ellipse fit is weighted by block-jackknife variances of s_k^2.
- Defocus separation: an isotropic blur changes m only. Large defocus raises the variance of every s_k^2 (se of s^2
  scales as s^2), so the false amplitude grows with s; the significance z_R = R / se_R handles that, the bare length
  does not (synthetic E2: L reads 9-17 px on pure defocus s 3-5 px, but z_R >= 3 in only 1 of 6 seeds).
- Predicted wins: a sharp subject with a smear (burst 705 type), a bird with a wing smear on a sharp eye ring, smear
  on any subject with edges in three or more orientations. Predicted losses: scenes with edges in one orientation
  (twig, grass, a single wing bar), which are unidentifiable (state none; synthetic E4); texture and hair without the
  p guard (section 7); non-uniform motion (wings rotate, the head turns): the ellipse reads an average.

### B. Directional anisotropy of the G1 x G2 cross-spectrum

- Per orientation wedge theta, the noise-unbiased cross-power `P(f, theta) = A(theta) f^-beta |H(f, theta)|^2`;
  the smear gives `|sinc(f L cos(theta - u))|^2`, approximately `exp(-pi^2 f^2 L^2 cos^2 / 3)` for f L < 0.5.
  Scene amplitude A(theta) cancels in a per-wedge high/low band ratio, so the cos 2 theta harmonic of the log ratio
  gives L^2.
- Rejected as the main reading: area dilution and texture energy (the v1 failure, KNOWLEDGE section 5), the small-fL
  window (L 16 half px needs f < 0.03 cycles per half px, a handful of bins in a 300 px window), and per-wedge scene
  slope beta(theta) that is not separable in real scenes (feather barbs). Keep it as a cross-check on texture zones
  where A has no edges.

### C. Burst-relative mode (a mode of A, not a separate reading)

- Subtract the burst's per-bin median s_k^2 and fit the ellipse to the differences: the scene's per-orientation widths
  cancel if the window holds the same structure. Synthetic E5: on an isotropic scene it does not reduce the noise (frame
  with L 16: relative 19.3 px vs absolute 21.0; static frames 4-7 px either way). It only helps scene anisotropy, and it
  needs the same content in the window; in burst 705 the AF box changes size between frames (planes 313 x 313, 545 x
  889, 228 x 228), so it would compare different content. Use only on tracked subject windows of equal size.

### D. Cepstrum / sinc-zero detection (rejected)

- The uniform-smear OTF has zeros at f = k / L; the cepstrum shows a negative peak at L along u (classical blind
  deblurring). Real motion is not uniform (acceleration, rotation, wing beats), zeros fill in, and the zone noise at
  ISO >= 6400 hides them. Not tried here; the record has no use of it.

## 5. Estimator (Smear Ellipse)

Units: half px = one Bayer-plane sample; L and s reported in sensor px. All steps on the window the RAW path already
decodes for RAW Edge Width.

1. Planes: black-subtracted G1, G2 (`rawedge.planes_of`), saturation exclusion as RAW Edge Width.
2. Detection on the coarse scale: cross-gradient z at SD 2.4 half px (the prototype; RAW Edge Width uses 1.5), null sd
   `sqrt(2) (a m + b) / (8 pi SD^4)`, direction agreement cos >= 0.87, threshold by the opposed-direction FDR rule of
   `rawedge.edge_mask`. Reason for the coarse scale: a long smear spreads the gradient of the edges it widens; a fine
   detector drops exactly those edges and the ellipse loses its major axis (KNOWLEDGE 5d: select on coarse evidence).
3. Band: core dilated by 12 half px (the coarse scales need the energy of a widened edge).
4. Orientation per band pixel: the cross structure tensor (G1 x G2 gradient products at 1.2 half px, smoothed over 3
   half px), `phi = atan2(2 J_xy, J_xx - J_yy) / 2`, 8 bins over [0, pi).
5. Energies per 16 x 16 block, per bin, per scale: scales 0.6, 1.2, 2.4, 4.8, 7.2 half px (prototype). Runtime port:
   the three RAW Edge Width scales plus 4.8 and 7.2 for long smears.
6. Per-bin width: invert the scale ratios through a noise-free calibration table made by the same pipeline (as
   RAW Edge Width's CAL_L1). The runtime port must use RAW Edge Width's p guard per bin (steps p 1/2, lines 3/2,
   texture 2); the prototype assumes steps and fails on hair (section 7).
7. Block jackknife variance of each s_k^2 (floor 0.01 sensor px^4).
8. Weighted least squares of s_k^2 on (1, cos 2phi_k, sin 2phi_k). Coverage rule: at least 4 valid bins spanning at
   least 3 of the 4 45-degree sectors, else state `unidentified` (synthetic E4/E5 bars give absurd values without it;
   the prototype has only the 4-bin rule).
9. Outputs: `L = sqrt(24 R)`, debiased `L_db = sqrt(24 sqrt(max(R^2 - se_R^2, 0)))` (first-order Rician correction),
   `z_R = R / se_R` (delta method on the fit covariance), u, `s_minor`, `s_major`, `s_pooled`, n_core, bins, state
   in {none, unidentified, texture, lowsnr, ok}.
10. Saturation of the scale ladder: with 7.2 half px as the widest scale, s_major above about 10 sensor px (L above
    about 35) is not resolved; report "at least". Synthetic: L 32 reads 42 +- 11 at ISO 1600, unreliable at >= 6400.

Cost estimate (not measured): RAW Edge Width does 3 scales x 2 planes of separable filtering; Smear Ellipse adds 2
scales, the tensor and the binning, about 2-2.5x RAW Edge Width per window. Gate-off frames need the RAW window
decode they skip today.

## 6. Synthetic checks (prototype, **synthetic** truth)

Setup: random-ellipse scene (edges at all orientations), level 600 DN, region contrasts uniform +-350 DN, R5 Mark II
noise model (a = 2.63 ISO/1000, b_G 153 / 1970 / 7807 DN^2), G1/G2 sampling with pixel aperture, no OLPF, 192 x 192
half px window, u = 30 deg, 6 seeds per cell. Contrast to noise at 600 DN, typical adjacent-region step about 230 DN:
C/sigma_n about 4.5 / 2.1 / 1.4 at ISO 1600 / 6400 / 12800. Core 6000-12000 px.

- Shift sign of G2 (checked): mean |G1 - shifted G2| 0.00 DN with the sign used, 17.6 with the opposite.
- ISO 1600, s 0.8: L 0 / 4 / 8 / 16 / 32 read 3.7 / 5.2 / 9.5 / 18.2 / 42.4 (sd 2.0 / 1.9 / 2.1 / 2.2 / 11.7),
  z_R >= 3 in 0.17 / 0.33 / 0.67 / 1.00 / 1.00 of seeds, direction error 2-6 deg once detected, s_minor 0.60-1.37.
- ISO 1600, s 2.0: L 8 / 16 / 32: z_R >= 3 in 0.33 / 0.83 / 1.00; s_minor 1.83-2.12 (true 2.0).
- ISO 6400, s 0.8: L 8 / 16 / 32: 0.33 / 0.67 / 0.17 (the L 32 cell saturates the scales); s 2.0: at most 0.33.
- ISO 12800 (C/sigma_n 1.4): z_R >= 3 in 0 of 6 seeds for every L <= 16, 2 of 6 at L 32. Not usable at this contrast.
- False motion at L 0 (all cells, z_R >= 3): 6 of 48 seed-cells (0.125). The jackknife se is too small for a z* of
  3; set z* on a real static null (section 9).
- Defocus only (E2): s 3 / 5 at ISO 1600: L 8.6 / 15.3, z_R >= 3 in 1 of 6 each; at ISO 12800 0 of 6.
- Edge count (E3, ISO 6400, s 0.8, L 8): core 485 / 4004 / 8409 px: L sd 7.3 / 3.0 / 2.7.
- One-orientation scene (E4, bars): L 0 reads 1.3, L 8 reads 3.9 with z_R 0.0-0.1: no detection, as predicted.
- Pooled vs worst axis (E1, ISO 1600, s 0.8, L 16): pooled 2.95, s_major 5.37, s_minor 1.05 sensor px.

Derived scaling (from the fit covariance; checked only at the grid points above): `se(R) ~ s_tot^2 (sigma_n / C) /
sqrt(N_edge)`, so the detectable length `L_det ~ s_tot sqrt(sigma_n / C) N_edge^(-1/4)`. Anchored on E1 (L_det about 8
sensor px at s 0.8, C/sigma_n 4.5, 11 500 core px), as a guess for planning, not a measurement:

- ISO 1600 (C/sigma_n 4.5): N 1000 about 15 px, N 50 about 31 px.
- ISO 6400 (C/sigma_n 2): N 1000 about 22-27 px, N 50 about 45-58 px; with a strong eye/outline edge (C/sigma_n 6)
  about 16 / 34 px.
- ISO 12800+ (C/sigma_n 1.4 or less): not detectable below about 32 px at any N in this range unless C/sigma_n >= 4.
- Defocused subjects: L_det scales with s_tot; a smear shorter than the defocus blur is invisible and does not matter.

## 7. Real probe: burst 705 (read-only RAW windows; reading of the prototype, **human** context from sparrow's note)

Steps-only prototype, mirror-padded windows, the frame's own a and Dark Strip b, G2 shift (0.5, -0.5) read from the
file. Fusion p and Blur Meter values are the viewer's.

- 2152 (ISO 4000, p 0.341, Blur Meter 12.0): L 9.0, z_R 2.0, s_minor 1.21, s_major 2.87, pooled 2.25 sensor px.
- 2153 (p 0.752, 7.5): 6 of 8 bins at the table floor 0.30: unreadable (hair lines read as the sharpest step: the
  known no-p-guard failure, KNOWLEDGE 5c).
- 2154 (p 0.758, 7.2): L 4.8, z_R 2.3, s_minor 0.75, s_major 1.58, pooled 1.11.
- 2155 (p 0.771, 10.1): L 5.4, z_R 2.6, s_minor 0.95, s_major 1.83, pooled 1.27.
- 2156 (ISO 5000, p 0.902, 17.1): L 7.3, z_R 2.5, s_minor 1.57, s_major 2.63, pooled 1.93.
- 2157 (p 0.222, 18.3): L 20.7, z_R 3.1, s_minor 2.76, s_major 6.59, pooled 3.96 (small window, 228 x 228 half px).
- 2158 (ISO 12800, p 0.975, 16.7): bins at the floor: unreadable (as 2153).
- Reading: the core covers 46-55 % of the 2154-2156 windows (texture state by the RAW Edge Width rule), so these are
  indicative. 2156 is softer than 2154 in every orientation bin (s_k 1.6-2.8 vs 0.85-1.8 sensor px), with an
  anisotropic excess equivalent to about 6 px of smear (ellipse on the per-bin s^2 differences: R 1.55 sensor px^2,
  L 6.1) and an isotropic rise of 3.2 sensor px^2. Neither smear
  is significant at z* = 3. The RAW width alone (pooled or worst axis) ranks 2154 above 2156; the motion component is
  part of the difference, not all of it. The user's "motion" on 2156 is consistent with this (the Blur Meter's La/Lc
  8.0/3.0 says the same direction effect).

## 8. Combination with the Fusion Score and with EXIF

### Options

- P1 (pick): gated penalty `p' = p * exp(-max(0, L_db - m1) / m0)` when `z_R >= z*` and state ok, else `p' = p`,
  on every frame with a reading, including J5 frames. m1, m0, z* by leave-one-burst-out on the human labels, as
  sparrow's B. Why: it fixes the decision the user wants ("smeared frames are not sharp") whatever the base model,
  and the gate is what the Blur Meter lacked (penalty precision 0.37).
- P2: the worst-axis width in `x_E`: compute `x_E` from `log2 s_major` when `z_R >= z*`, else from the pooled width.
  No new weight; the existing `x_E` weight (merged9: w 0.376, w' 0.117 per standardised unit, sd 0.555 in log2 s)
  carries it. Weak by construction (x_E is the smallest RAW weight) and absent on J5 frames. Run it as a variant.
- P3: within-burst ranking only: re-order frames of one burst whose p differ by less than a margin by s_major. Shows
  the user the sharper frame first without moving levels. Fallback if P1 costs pooled AUC.
- Not recommended: a sixth fitted Fusion input with its own Ln interaction. 97 Motion tags (64 graded) in 1780
  labelled frames, 25 in the 854 table: too few to fit a weight and an interaction without overfitting; the reading
  also has a different noise behaviour (its z gate) from the inputs the Ln term models.

### EXIF prior (no camera tables)

- Physical cap: `L_cap = omega_max t f / p`, with t (ExposureTime), f (FocalLength), p (25.4 mm /
  FocalPlaneXResolution) from the file. omega_max (rad/s) is a property of subjects and handling, not of the camera:
  calibrate it from the same AF-box speed steps used for `V_MAX` (9 613 steady steps), converted per step to rad/s
  with that frame's f and p, at the p99.9.
- Why: the current `V_MAX` = 30 000 px/s is focal-length blind. At 500 mm it means 0.26 rad/s, at 50 mm 2.6 rad/s.
  A bird crossing at 10 m/s at 20 m is 0.5 rad/s: at 500 mm and 1/1600 s that is 36 px, which the px/s cap clips to
  18.8 px (derived). The angular form keeps long-lens motion and still limits short-lens false readings.
- Use: (1) when `L_cap < L_det` for the frame, skip the reading (state `capped`): motion cannot be visible, so no
  false penalty at fast shutters; (2) clip L_db at L_cap; (3) optional soft prior: the posterior of L^2 with a
  half-normal prior of scale L_cap/2 (a guess to be tested, not fitted).
- Frame-to-frame AF-box displacement (E3) stays out: it is zero on 23 % of steps while the subject moves (frozen box),
  `notes/2026-10-04-motion-blur-rating.md` round 4.
- Camera shake versus subject motion (display only): the same ellipse on a background ring with the same axis says
  shake; a smear on the subject only says subject motion. Not needed for the score.

## 9. Evaluation protocol for sparrow (analysis-scripts only, no runtime change)

Rows: the motionfuse rows (1780 labelled frames, 1718 with p, 212 bursts; **human** grades and Motion tags), plus the
static stack `stack0929` (380 frames, a focus stack: defocus without motion; label = static by construction,
**agent** knowledge of the shoot, to be confirmed by magpie). Port the prototype with RAW Edge Width's per-bin p guard,
the 5-scale ladder, the coverage rule and the jackknife; run it on the AF window of every frame (gate on or off).

1. Static null (first, cheap). stack0929 and any 1/2000 s or faster frame of a perched subject (agent proxy): share
   with `z_R >= z` for z in 2.5 / 3 / 4 / 5. Pick z* as the smallest z with a false rate <= 2 % on stack0929.
   **Kill** if no z* <= 6 reaches 5 % on stack0929 (defocus still reads as motion).
2. Reading quality on human tags. AUC of the gated reading (L_db if z_R >= z*, else 0) for Motion-tagged vs
   graded-sharp non-motion and vs graded soft/very soft non-motion, burst bootstrap CI, per ISO band; paired difference
   against the Blur Meter on the same rows (Blur Meter: 0.739 vs sharp; vs soft not reported, the medians 14.2 vs 14.4
   px suggest about 0.5, inferred). **Kill** if the
   motion-vs-soft AUC is below 0.65 (no defocus separation) or the paired gain vs sharp is below +0.03.
3. Fusion. P1 with LOBO (m1, m0, z*) over the grid sparrow used; P2 as a variant; same metrics as sparrow's B:
   pooled AUC sharp-vs-rest (base 0.893), ISO bands, the motion-tagged subset (base 0.853), frames moved down and how
   many are graded sharp, penalty precision, Spearman with the grade, within-burst pair accuracy (base 0.917, 5501
   pairs) and top-1 (0.860, 93 bursts). **Pass**: pooled AUC diff >= 0 with CI lower bound >= -0.005, ISO >= 6400 diff
   >= -0.01, penalty precision >= 0.6 (Blur Meter B 0.37), graded-sharp frames moved down <= half of Blur Meter B's at
   an equal or larger count of tagged frames moved down. **Kill** P1 if the penalty precision stays below 0.5.
4. Burst 705 with the LOBO parameters (not hand-tuned): 2154 must rank above 2156. Report the frames' L_db, z_R,
   s_major, s_minor and p'.
5. Spot 10 (when it exists, **human**): within-burst pairs where Smear Ellipse and Fusion disagree on the order; the
   user picks the sharper frame. Baseline 0.5 by selection; pass at a pick accuracy >= 0.65 with the burst bootstrap CI
   above 0.5. Include 10 pairs from slow-shutter bursts (1/500 s or slower) where the Blur Meter and Smear Ellipse
   disagree.
6. Side measurements: share of frames per state (none, unidentified, texture, lowsnr, capped, ok) by ISO band and box
   size; time per window in numpy; the omega_max p99.9 from the box-speed steps.

## 10. What is derived, checked, cited, guessed

- Derived: the ellipse model and L = sqrt(24 R); the angular smear formula; the se(R) scaling and L_det scaling; the
  focal-length dependence of the `V_MAX` cap.
- Checked numerically: box vs Gaussian energy match (0.958-1.000); G2 shift sign; synthetic recovery, false rates,
  defocus, edge count and one-orientation cases (section 6, 6 seeds per cell: small samples, rates are coarse);
  burst 705 RAW readings (section 7, steps-only prototype).
- Cited: burst 705 diagnosis, Blur Meter AUCs and option B numbers (`notes/2026-10-11-motion-into-fusion.md`, sparrow,
  **human** labels); `V_MAX` and the box-speed statistics (`notes/2026-10-04-motion-blur-rating.md`); merged9 weights
  (`docs/viewer/FOCUS-MODEL.md`).
- Guessed: the L_det numbers for 50-1000 edge px (scaling law anchored on one synthetic cell); the soft-prior scale
  L_cap/2; the cost factor 2-2.5x RAW Edge Width; z* (to be set on the static null).

## 11. Open questions

- Hair, fur and feather texture: does the per-bin p guard rescue them, or do they need their own state (texture) and
  no motion reading? 2153 and 2158 say the steps-only model fails there.
- Non-uniform motion (wing beat, rotation): the ellipse averages; a per-block ellipse could map where the smear is.
- The decode cost of gate-off frames, which skip the RAW window today.
- The JPEG variant for frames with no RAW (no CR3): the same ellipse on luminance with a noise-floor subtraction;
  in-camera sharpening changes the edge profile (p), untested.
