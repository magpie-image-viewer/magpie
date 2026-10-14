# Alias Map lights bright defocused background (R52_9639) - diagnosis

eagle, 2026-10-14. Quick diagnosing pass (about 30 minutes). No runtime code changed.

## Report

The user (human) reported: "zones behind the bird are clearly out of focus, why are they shown in the alias map?" Library
View Alias Map on a pigeon on a sunlit bench: magenta tiles on the sunlit bench boards, the grey background and the light
feathers; dark plumage, shadow and dark foliage stay off.

## Frame

- `park1/100EOSR5/R52_9639.CR3` (named by the user through magpie). EOS R5 Mark II, RF100-500mm at 472 mm, ISO 640,
  1/1250 s, f/7.1, electronic shutter, Quality CRAW (lossy C-RAW), 14 bit. AF Flexible Zone 1, AF box 4170,2708 -
  4474,3012 (image px).
- Analysed window: 2048 x 2048 sensor px centred on the AF box (the Library View cap `ALIAS_MAX_SIDE`), 3844 tiles of
  16 x 16 plane px. Black 2048.1 (Dark Strip), white 16383.
- The Frame Noise reading the Alias Map used (`rawgate._noise_read(...)['est']`): a = 0.608 DN^2/DN, a_se = 0.279
  (relative 0.46), 13 bins, contam 0.984, band mean 38 - 3977 DN; b (Dark Strip green read variance) = 202 DN^2.

## Measurements

Scripts (prototypes, numpy, run on the decoded window in memory; nothing written next to the raw):
`notes/eagle/proto/2026-10-14-alias-bright-diag.py`, `notes/eagle/proto/2026-10-14-alias-bright-diag2.py`. Overlay
picture: `$MAGPIE_DATA/_scratch/alias-diag/maps.png` (left: frame a, right: pool a 1.48).

Per luminance fifth of the tiles (m = mean of (G1 + G2s)/2 above black, DN), runtime statistic with the frame's a:

| m (DN) | tiles | z >= 3 | drawn | median z | D^2 obs / pred | plane noise G1 / model | G2 / model |
|---|---|---|---|---|---|---|---|
| 25-148 | 769 | 0.062 | 0.057 | -3.49 | 0.687 | 0.689 | 0.683 |
| 148-471 | 768 | 0.503 | 0.488 | +3.01 | 1.273 | 1.328 | 1.331 |
| 471-2160 | 769 | 1.000 | 0.999 | +15.5 | 2.437 | 2.492 | 2.484 |
| 2160-4184 | 768 | 1.000 | 1.000 | +19.3 | 2.739 | 2.772 | 2.777 |
| 4184-7951 | 769 | 1.000 | 1.000 | +19.9 | 2.787 | 2.800 | 2.759 |

- "D^2 obs / pred": mean of the cleaned D^2 over the model var_D per tile (median over tiles). The observed D sd is
  sqrt(ratio) times the predicted sd: 0.83x in the darkest fifth, 1.67x in the brightest.
- "plane noise / model": per-tile noise variance of ONE plane from a 3 x 3 Laplacian (gain 20 on white noise), no
  G1/G2 pairing, no shift, against v = a m + b. It matches the D ratio within 2 % in every fifth. Restricted to the
  flattest third of the tiles (scene gradient) the numbers are the same (0.66, 1.22, 2.02, 2.58, 2.63).
- Fit of v = a' m + b' on the flat tiles: G1 a' = 1.701, b' = 78; G2 a' = 1.692, b' = 79; from D a' = 1.739, b' = 39.
  The true slope of this frame is about 1.70, 2.8 times the 0.608 used. Pool reference: 6 park1 ISO 640 frames in the
  scratch field outputs have raw_a median 1.48 (IQR 1.47-1.49); raw_a_used is 1.49.
- Re-run of the runtime statistic with other slopes (share of tiles drawn):

| slope used | all | bench back (defocused, 672 tiles, median m 4302) | rest (bird + rest, 3172) |
|---|---|---|---|
| frame a 0.608 (runtime) | 0.709 | 0.954 | 0.657 |
| pool a 1.48 | 0.182 | 0.121 (median z +1.70) | 0.195 |
| flat-tile fit a 1.70 | 0.138 | 0.000 (median z +0.12) | 0.168 |

  With a = 1.70 the remaining drawn tiles sit on the light, in-focus feathers of the bird and the head (overlay).
- Blur test: G1 and G2 planes blurred by sigma 3 sensor px (1.5 plane px), plus Poisson-Gaussian noise of the model:
  z >= 3 in 0.5 / 1.6 / 3.1 / 2.0 / 1.2 % of tiles by fifth, median z +0.06 to +0.46. Without added noise the blurred
  scene leaves a D^2 residual of 1.0 % (darkest fifth) to 4.5 % (brightest) of the model noise variance. The lit tiles
  do not survive total blur once the noise follows the model: the excess on the real frame is noise, not scene.
- Pure synthetic noise, uniform fields at m = 60, 300, 1200, 3000, 6000 DN (a 1.48, b 202; 1156 tiles each): median z
  -0.14 to -0.05, z >= 3 in 0.17 - 0.43 % of tiles. The statistic is calibrated when the model is right. (A first
  synthetic run with per-tile steps gave high rates; that was the step edges between tiles, a test artefact.)

## Verdict per hypothesis

- (a) Noise model too low in bright tiles: SUPPORTED, but the cause is the slope of this frame, not the shape of the
  model. The real noise is linear in m with a' = 1.70 (G1 and G2 alike, also without pairing or shift); the map used
  a = 0.608. Excess D^2 = 2.4 - 2.8 x the predicted noise in the three upper fifths, z +15 to +20. PRNU or another
  term in m^2 is not needed to explain it (untested at the 10 % level, see below).
- Why the slope is low (inferred, not tested): the Frame Noise band of this frame is the top of the frame (dark
  foliage, band mean 38 - 3977 DN, most tiles dark). At ISO 640 on C-RAW the dark tiles hold 0.66 - 0.69 of the model
  variance (the C-RAW low-ISO threshold, KNOWLEDGE section C-RAW: step about one noise sd), and the slope through the
  origin after b = 202 is taken off follows the darks down. The frame's own a_se says so: relative se 0.46, so
  `framenoise.own_ok` rejects this a (SE_MAX 0.05) and the Fusion path uses the pool slope.
- The bug: `field/libview.py:486` (`_alias_tiles`) passes `rd['est']['a']`, the frame's raw estimate, to
  `aliasmap.tiles` without the `framenoise.resolve` chain. A rejected slope reaches the display. `field/libheat.py:153`
  and `:191` read `rd['est'].get('a')` the same way (not checked whether they gate it).
- (b) G1/G2 gain mismatch varying in space or colour: small. The blur test keeps the real G1/G2 gains and the real
  scene at low frequency; the residual it leaves is at most 4.5 % of the noise variance (median z about +0.4).
- (c) Half-px shift residual on smooth gradients: small, inside the same 1 - 4.5 % (it grows with m, so it adds a few
  tenths of z in bright tiles; with the 2-neighbour rule it draws nothing on its own).
- (d) 7 x 7 mean leakage: same bound as (b) and (c); not separable from them in this pass.
- (e) True alias on the defocused bench: REFUTED on this frame. With the frame's true slope the bench back has median
  z +0.12 and no drawn tile. The bird's light, in-focus feathers stay lit, as they should.
- Sensitivity, derived and seen here: for a tile of 256 px, z moves by about 16 (r - 1) / sqrt(2 S) per relative
  variance error r - 1, about 1 z unit per 10 % of model error (pool 1.48 against true 1.70: median z +1.7 on the bench).
  The statistic cannot tolerate a model error above about 10 %.

Not tested: a quadratic (PRNU) term at the 10 % level (pool 1.48 vs frame 1.70 could be PRNU, C-RAW or pool spread);
C-RAW quantisation as an independent per-plane noise in bright tiles; other frames (one frame only); the libheat path.

## Proposed fix

1. Use the resolved slope. In `_alias_tiles`, take the frame's resolved a (`raw_a_used` of the row when the Fusion pass
   stored it, else `framenoise.own_ok` on `rd['est']` and the pool a of the folder; no a, no map). Same check for
   `libheat`.
2. Carry the model uncertainty into se: z = excess / sqrt(2 S sum v^2 + (eps * sum (var_D - b part))^2) with
   eps = max(a_se / a, 0.05). Tested here: pool a with eps 0.05 gives bench back 3.9 % drawn, rest 18.1 %. Alone (frame
   a with its own a_se) it is not enough: 87 % of the bench drawn, because the error is a bias of 4 se.
3. Optional, to test: a region self-check. Fit a' from the region's own per-plane Laplacian (lower quartile per
   luminance bin, chi-square corrected) and use max(a resolved, a') . Here it gives 1.70 and an empty bench. On a fully
   textured region it biases a' up and hides alias, which is the safe side for a "certain" map.

Kill criterion (run on the alias-certificate set, 377 frames, human pair scale): ship 1 + 2 if (i) on soft frames
(D >= 4.5 px) the share of drawn tiles falls from about 33 % (ISO < 1600) to <= 5 % in every luminance fifth, and (ii)
on sharp frames (D < 3 px) the alias-density peak still falls in the pair crop >= 0.45 of the time (now 0.52). Kill
step 2 if (ii) falls below 0.45; kill step 3 if it does not lower (i) by a further 2 points. On R52_9639: bench back
drawn <= 2 %, light feathers drawn >= 50 % of the in-focus bird tiles.

## Question for Gemini

A per-tile test for detail beyond the green Nyquist limit compares the two green planes of a Bayer RAW: D = G1 - G2
shifted by half a plane pixel, z = sum(D^2 - var_D) / sqrt(2 S sum v^2) per 256-px tile, noise v = a m + b with a from
the frame's own shot-noise fit and b from the masked black strip. On Canon C-RAW (lossy wavelet) at ISO 640 the per-plane
noise of dark tiles is 0.66 - 0.69 of a m + b and that of bright tiles is linear with a slope 15 % above the median of
other frames of the same ISO; a 10 % variance error moves z by about 1. How should a per-frame shot-noise slope be
estimated on C-RAW so that it stays within 5 % of the true slope when the frame's flat areas are mostly dark?
