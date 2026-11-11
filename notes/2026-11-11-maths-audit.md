# Maths audit of the scoring path (magpie, 2026-11-11)

Owner: "Overall have a look at the math operations in our algos and see if you can find any errors, ineffisiencies or other issues."

Read in full: `field/levelv3.py` (the level), `field/cutofflib.py`, `field/emptytarget.py`, `field/diffraction.py`, sharplib
`src/rawcutoff.cpp` and `src/rawnoise.cpp`; read in part: `field/merged.py` (limit, Airy size, inputs), `field/rawgate.py`
(`sn_ref_of`), sharplib `src/kernels_impl.inl` (the Box Edges tile statistic and the local range). Not audited: RAW Edge Width
(`field/rawedge.py`, `src/rawedge.cpp`), the Blur Meter and smear rule, Box Shrink, Burst Octaves and Green Detail, the subject
measures, tracking. Numeric checks are synthetic (`analysis-scripts/hiiso_review/mathcheck.py REPO`; output in
`<data>/hiiso-review-2026-11-11/mathcheck.txt`). Nothing here was tested on labelled frames, and eagle has not reviewed it.

## Checked and found right

- Empty Target / Detail SNR band sums: the Parseval normalisation (band sum over N sum w^2 is a variance in DN^2), the half-sample
  phase shift of G2 onto the G1 grid (same sign in numpy and C++), kappa = sqrt(N sum w^4 / (sum w^2)^2) (1.944 for a 2-D Hann), and
  the noise-only SD kappa sigma^2 sqrt(nb) / N for stationary noise (the Hermitian double count cancels the 1/2 of Re(n1 n2*)):
  simulated SD over the formula 0.92 to 1.07 on a flat field.
- Diffraction: nu = f lambda N / pitch, the Gaussian Airy sigma 0.42 lambda N, the steepness to width map 1 / (sigma sqrt(2 pi)) with
  the 0.5 px prefilter, the pixel-box sigma 1 / sqrt(12). `KD_LIM`: a Gaussian LSF peak equals a uniform disc's at D = 3.19 sigma
  (4 / (pi D) = 1 / (sigma sqrt(2 pi))), and the level's `airy` is 4 sigma_airy by definition, so D = 0.80 airy holds.
- Frame Noise: var(D) = 1.25 sigma^2 for the quincunx residual, the weighted fit through the origin and its standard error.
- Spectral Cutoff: the one-FFT split of the two planes, the half-plane sum, the bin index, the interpolation of the crossing, the
  floor value 1 / 128.

## Findings

| # | Where | Finding | Size | Kind |
|---|---|---|---|---|
| 1 | `src/rawnoise.cpp`, the per-bin pairing | Each mean bin pairs the LOWER QUARTILE of the tile variances with the MEDIAN tile mean. With var = a m + b the variance grows with the mean inside a bin, so the lower quartile belongs to a darker tile than the median: the slope a reads low. | a / true a: 1.000 for tile means over a 2x range, 0.99 over 10x, 0.96 over 160x (synthetic, at every ISO tried) | bias |
| 2 | `field/emptytarget.py` `decide`, `detail_snr` | The noise-only SD uses sigma^2 at the window's MEAN level. Noise that follows the brightness is not stationary in a window holding dark and bright parts: the band-sum SD is larger than the formula, so tdm, tdf (the z_f >= 3 gate of the level) and the Empty Target bounds are over-stated there. | fine-band SD over the formula: 1.13 to 1.23 for a half-dark, half-bright box, 1.27 to 1.47 for a bright blob on dark (ISO 25600, 12800); 1.0 with flat variance. z_f 3 is then a real 2.0 to 2.65 | bias |
| 3 | `field/levelv3.py` `posterior`, `U_GRID` | A frame whose only reading is censored (cutoff at the Nyquist pin, no Box Edges) has a one-sided likelihood; its median is set by where the grid starts. | u2 +0.07 and S 95.6 with the grid from -0.5; S 100 from -1.0 | hidden prior |
| 4 | `field/levelv3.py` `level_of` | The RAW Edge Width enters as a hard minimum, yet its own line has a scatter of sg / b = 0.62 / 0.46 = 1.36 log2 px in u. The minimum of a posterior median and one reading that noisy is biased sharp whenever the reading errs low. | pilot: -0.6 points of pair order overall, -9.5 on P | estimator |
| 5 | `field/cutofflib.py` `coarse_z` | c_zc sums bins 0 to 4, but the cutoff rule itself starts at bin 2 because bins 0 and 1 "sit inside the detrend and window footprint". Those two bins hold most of the coarse power. Also z = S / sqrt(V) is an amplitude SNR where the signal is strong and a power SNR where it is weak, so c_zc is not linear in log content. | not measured yet (in eagle's cutoff design brief) | definition |
| 6 | `src/rawcutoff.cpp` | V sums the per-bin variances only; window correlation between neighbouring bins is left out (measured null sd of z 1.075, so z >= 3 is 2.8 sd). With a mask weight the correlation grows with 1 / coverage and no kappa corrects it; the runtime passes no mask today, so this is latent. | 7 % today; unbounded on a mask | latent |
| 7 | `field/merged.py` `airy_px` against `field/diffraction.py` `sigma_airy` | Two definitions of the same quantity: the limit's Airy size uses the EXIF f-number and 0.958 um per stop (4 x 0.42 x 0.570 um); the Diffraction Correction uses N (1 + m) and 0.55 um. | 3.6 % in wavelength, plus the magnification (m 0.25: 25 %) | inconsistency |
| 8 | sharplib Box Edges: steepness = |grad| / local range | The range is max - min over an 11 x 11 half-res window, an extreme-value statistic: noise alone adds about 4.6 to 5.1 sd to it. An edge just above the Noise Range Floor (8 sd) has its denominator inflated by up to half, a strong edge hardly at all, so at high ISO the steepness depends on edge contrast as well as blur. The level's drift line (-0.198 per Ln) removes only the average. | derived, not measured | bias, candidate |
| 9 | `field/merged.py` `_box_z`, `u_limit`, Stage A / B | The merged27 fallback (`MAGPIE_LEVEL=off`) still carries the ramp and credit constants (0.35, 0.15, (x_E - 1) / 0.32) and the max(D_PIX, airy) limit. Not in the shipped level, but live code with fixed credits. | none on the default path | dead weight |
| 10 | `field/levelv3.py` `RD` | RAW Detail's line has a precision of 10.6 log2 px in u: the term cannot move the median by a visible amount. | at most 5.6 S points on the ladders | complexity |

Speed: the cutoff loop calls hypot, cos and sin for every half-plane bin (about 29,000 on a 480 px window); the phase factor is
separable (one phasor per row and per column) and the bin index depends only on the window size. `sharp_raw_noise_frame` allocates
its per-bin vectors on every call. Neither is a hot spot next to the Box Edges (36 % of the first pass) and the decode.

## Proposed fixes

1. Frame Noise: take the quartile of a mean-free quantity inside the bin (the tile variance over a first-pass line a0 m + b, then one
   more pass), or pair the quartile with the quartile of the mean. Moves `a`, so `GATE_V`, `CACHE_V` and a sharplib export; S moves
   little (a 4 % change of a is 0.03 Ln) but Green Detail's noise subtraction and the RAW Edge Width thresholds read `a` directly.
2. Detail SNR SD: store three window moments beside the band sums (sum w^4, sum w^4 m, sum w^4 m^2 with m the local level), so the
   SD is sqrt(N (a^2 sum w^4 m^2 + 2 a b sum w^4 m + b^2 sum w^4)) / sum w^2 for any noise line later. Moves tdm, tdf and the Empty
   Target states: `GATE_V`, `CACHE_V`.
3. Posterior: start the grid at the calibration floor u_floor (a physical bound), decided with the cutoff model redesign.
4. RAW Edge Width as a credible bound (reading plus k times its scatter) in place of the hard minimum.
5. One Airy definition: N (1 + m) and one wavelength in both modules.
6. Box Edges: subtract the expected noise range (from the Noise Range Floor table the frame already builds) from the local range
   before the division; test on the through-focus ladders at ISO 6400 and above first.
7. Remove the merged27 fallback path once the owner agrees that the debug switch is no longer needed.

## Finding 2 on real frames (added the same day)

Spike `analysis-scripts/hiiso_review/snr_sd_spike.py` (kill rule in its header) and the emulation `snr_sd_preview.py`; outputs in
`<data>/audit-snr-sd/`. Every Pair Rating crop of sets H, C and P (869 frames, read from the RAWs at main), no labels for the ratio:

- The exact noise-only SD over the shipped formula, r: median 1.073, 90th percentile 1.35, 99th 1.91, largest 2.07. By set: C 1.11 to
  1.15 at every ISO band, H 1.03 (90th percentile 1.52), P 1.02 to 1.05. The kill rule (median below 1.05 and under 2 % of gates lost)
  does not fire: 15 of the 443 frames with z_f >= 3 fall below 3 after the correction (3.4 %), 14 of them at ISO 6400 and above.
- Effect on the shipped score, emulated on the same readings (only the SD multiplied by r, then `levelv3.level_of`; parity with the
  stored S 869 of 869): 9 frames change S, 3 of them lose their score (ISO 51200), no Empty Target state changes. Owner pairs (human),
  rank only: 1141.5 to 1142.0 of 1478 (+0.03 points [+0.00, +0.12]), 3 pairs change (+2, -1), all in H.
- Decision (magpie): the formula is wrong by a measurable amount, the score barely moves. Not worth a cache bump of its own: fold the
  three window moments into the next change that moves `CACHE_V` and `GATE_V` anyway. The same holds for finding 1 (a 4 % change of
  the noise slope is 0.03 Ln, a quarter of a percent of S). Not measured: camera AF boxes on a subject against sky (diag, eye, bif
  folders), where r should be largest.
