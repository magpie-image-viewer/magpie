# Aperture A/B capture: what the f/2 raw gain depends on (eagle, 2026-10-15)

Feeds `notes/2026-10-14-handoff-noise-slope-bugs.md` (bug 2) and open problem 6 of
`notes/eagle/2026-10-14-gemini-high-iso-brief-4.md`. Labels: none needed (physical measurement, no ratings).

## Answer

- The frames are cap-on dark frames. Only b (read-noise variance) and the dark offset can be measured; a cannot.
- b rises smoothly as the aperture opens. There is no single step at f/2. It is flat at f/4 and slower, about
  +2-3 % at f/2.8-f/3.5, then about +3 % per third stop: +10.5 % at f/2, +19 % at f/1.4 (ISO 6400-12800).
- It follows the recorded f-number, not the lens: the EF 50 f/1.8 STM and the RF 50 f/1.4L agree within 0.5 % at
  every common f-number.
- It is uniform over the frame (tile sd 0.2 %), the same in the Dark Strip as in the image, instant (the first frame
  after an aperture change carries the full value), and shows no drift (revisits within 0.03 %).
- At ISO 51200 (lossless RAW) it is a digital gain: the code-histogram comb frequency gives g, and g^2 equals the b
  ratio within 0.15 % at six f-numbers. Prediction for lit frames: a scales by g = sqrt(b ratio), about 1.05 at f/2,
  1.07-1.09 at f/1.4. This prediction is not measured here.
- The ratio depends on ISO: at 51200, ln(ratio) is 0.81-0.83 x its value at 12800 at every f-number.
- The ratio differs by colour: R > G > B (12800, f/1.4: 1.232 / 1.188 / 1.161).
- Bug 2 recommendation: key the pool on the exact recorded f-number, not a bucket. Only a needs it: b comes per frame
  from the Dark Strip, which carries the gain. Where no same-f pool exists, transfer a from the same key at another
  f-number by sqrt(Dark Strip b ratio). Per-burst pooling is not needed for this effect.

- Session 2 (added below): the same curve at ISO 100-25600, in all three shutter modes, and on an RF 70-200 at
  183 mm. Electronic shutter has x 1.66-1.68 the read variance of mechanical or EFC. Peripheral illumination
  correction was OFF (the first version said ON: tag misread, see "Lens-correction tags").

## Data and protocol

- Folder `2026-October-15-aperture-ab` (card copy, read only), 395 CR3, R52_6885..7279, one R5 Mark II body.
- Cells (all 1/125 s at mechanical, 1/160 s at electronic; peripheral illumination correction OFF in every frame
  (see "Lens-correction tags" below);
  High ISO NR setting 3 in every frame):
  - EF 50 f/1.8 STM, ISO 6400, mechanical: f/1.8 x13, f/2 x15, f/2.8 x16, f/4 x13; single frames at f/2.2, 2.5,
    3.2, 3.5, 4.5.
  - RF 50 f/1.4L VCM: f/1.4-f/4 in thirds, 10-13 frames each, ISO 12800 mechanical, ISO 25600 and 51200
    electronic.
- Quality: C-RAW everywhere except ISO 51200 from R52_7173 on (lossless RAW). The ten C-RAW f/1.4 frames at 51200
  (R52_7163-7172) are left out of the 51200 cell. C-RAW vs RAW at 51200 f/1.4: image b x 0.988, strip b x 0.991.
- Order: blocks of ten at one f-number, about 3 s per block, a cell in 47-66 s. Then interleaved revisits: EF 22
  frames, RF 12800 a full down-sweep plus 6, RF 51200 7. Temperature 26-35 C, rising with time (corr 0.84-0.97 per cell).
- Dark check: MeasuredEV2 about -56; image mean minus strip mean 3-9 DN (6400-12800), 43 DN (25600), 88 DN (51200).
  Light would scale with the aperture area (x 8 from f/4 to f/1.4); the offset changes by only x 1.07-1.10 at f/1.4
  (CI 1.01-1.19, electronic cells), about the digital gain g. It is a dark offset, not light.
- Per frame (prototype `notes/eagle/proto/2026-10-15-aperture-ab-measure.py`, full sensor decode via `field.rawcrop`):
  - strip_b: Dark Strip variance per plane, column means removed (as `rawfeat.ob_variances`).
  - img_b: the same estimator over the whole image area.
  - 6 x 8 tile map of G1 variance.
  - code-histogram comb.
  - `framenoise.measure_file` (its a is meaningless on dark frames: status 1-2 on 358 of 395).
- Ratios: cell median / f/4 median of the same cell, frame-level bootstrap 95 % CI (4000 resamples).

## 1-2. b vs f-number, per lens and ISO (G = mean of G1 and G2, DN^2 ratio to f/4)

Columns: f, n, image b_G, strip b_G, image b_R, image b_B. f/4 reference: n 13 / 12 / 10 / 11.

EF 50 f/1.8 STM, ISO 6400, mechanical (f/4: image b_G 1039, strip 1155 DN^2)

| f | n | img b_G | strip b_G | img b_R | img b_B |
|---|---|---|---|---|---|
| 1.8 | 13 | 1.130 [1.129, 1.130] | 1.128 [1.125, 1.132] | 1.155 | 1.117 |
| 2 | 15 | 1.105 [1.104, 1.105] | 1.106 [1.103, 1.109] | 1.125 | 1.098 |
| 2.2 | 1 | 1.068 | 1.073 | 1.081 | 1.064 |
| 2.5 | 1 | 1.048 | 1.045 | 1.057 | 1.042 |
| 2.8 | 16 | 1.029 [1.029, 1.030] | 1.028 [1.024, 1.031] | 1.038 | 1.025 |
| 3.2 | 1 | 1.027 | 1.029 | 1.031 | 1.026 |
| 3.5 | 1 | 1.024 | 1.022 | 1.025 | 1.023 |
| 4.5 | 1 | 1.001 | 1.006 | 0.999 | 1.002 |

RF 50 f/1.4L, image b_G ratio [CI] (strip b_G ratio)

| f | ISO 12800 mech. (f/4 4057) | ISO 25600 el. (f/4 27142) | ISO 51200 el., RAW (f/4 96218) |
|---|---|---|---|
| 1.4 | 1.188 [1.188, 1.189] (1.190) n 12 | 1.180 [1.180, 1.181] (1.173) n 10 | 1.149 [1.149, 1.150] (1.141) n 12 |
| 1.6 | 1.167 (1.169) n 11 | 1.160 (1.155) n 10 | 1.133 (1.126) n 10 |
| 1.8 | 1.135 (1.136) n 11 | 1.129 (1.128) n 10 | 1.108 (1.106) n 10 |
| 2 | 1.105 [1.105, 1.106] (1.106) n 13 | 1.101 [1.101, 1.102] (1.099) n 10 | 1.085 [1.084, 1.085] (1.082) n 12 |
| 2.2 | 1.074 (1.075) n 11 | 1.071 (1.069) n 10 | 1.060 (1.056) n 10 |
| 2.5 | 1.043 (1.046) n 11 | 1.042 (1.040) n 10 | 1.035 (1.032) n 10 |
| 2.8 | 1.029 (1.030) n 13 | 1.028 (1.026) n 10 | 1.024 (1.024) n 12 |
| 3.2 | 1.027 (1.028) n 11 | 1.026 (1.024) n 10 | 1.022 (1.021) n 10 |
| 3.5 | 1.021 (1.023) n 11 | 1.021 (1.018) n 10 | 1.018 (1.021) n 10 |

Image CIs are about +-0.001 for every f with n >= 10. Strip CIs are about +-0.004.

Shape:
- Flat for f/4 and slower (f/4.5 1.001; ladder f/5.6 and f/11 equal f/4, KNOWLEDGE 5w).
- Small step between f/4 and f/3.5 (+1.8-2.4 %), a near plateau to f/2.8 (+2.4-2.9 %).
- Then about +3 % in b per third stop down to f/1.6, slightly less to f/1.4.
- No edge at f/2. The steep part starts below f/2.8.

Lens: at ISO 6400 (EF) and 12800 (RF), both mechanical, the ratios agree within 0.5 % at f/1.8, 2, 2.2, 2.5, 2.8,
3.2 and 3.5. Lens and ISO change together between these two cells. Agreement through two changes is read as
"neither matters between 6400 and 12800" (inference). Both lenses are 50 mm: focal length and exit pupil were not
varied.

ISO: at 51200, ln(ratio) / ln(ratio at 12800) is 0.81-0.83 at every f-number from f/1.4 to f/2.8. 25600 sits
between (0.96-0.98 of 12800). The shutter mode differs between 12800 and 25600, so 12800 vs 25600 is not a clean ISO
comparison.

Colour: R > G > B at every f and ISO. At 12800 f/1.4 the ratios are 1.232 / 1.188 / 1.161. The gain is per CFA
colour (inference: angle-dependent response that differs with wavelength).

Field position (G1 tiles, 6 x 8 over the crop, widest f / f/4):
- EF f/1.8: 1.126-1.135, sd 0.0022.
- RF 12800 f/1.4: 1.182-1.193, sd 0.0021.
- RF 25600: 1.176-1.184, sd 0.0016.
- RF 51200: 1.145-1.153, sd 0.0017.
- Centre equals corners within 0.1 %. This is a global gain, not a shading correction. The strip (outside the image)
  carries the same ratio.

## 3. Drift vs aperture

- XYX triplets (drift-cancelling, ln q(Y) - (ln q(X1) + ln q(X3)) / 2), image b_G:
  - 12800 f/2.8-4-2.8: ratio 0.9717. The block medians give 0.9717 (delta +0.0000).
  - 51200 f/1.4-2-1.4: delta -0.0001. f/2-1.4-2: delta 0.0000.
- Revisits (frames after the main block of their f-number, 10-60 s later), median ln residual against the block median:
  - EF: -0.0003 (n 22). RF 12800: +0.0000 (n 14). RF 51200: +0.0002 (n 7).
  - The strip shows the same, within +-0.003.
- First frame after an aperture change vs later frames: +0.0002 (n 71) vs -0.0000 (n 314). No settling.
- Fit log b = c_f + beta t per cell (image b_G):
  - Cells with revisits (EF, 12800, 51200): the f effects equal the plain medians within 0.002; |beta| <= 0.019 per
    100 s in ln.
  - ISO 25600 has no revisits (one up-sweep), so time and f-number are collinear there. The within-block slope
    (-0.016 per 100 s, over a 47 s sweep: <= 0.7 %) bounds the drift; the drift-adjusted f/1.4 ratio is 1.172 vs
    1.180 plain.
- Not separable: temperature vs time across cells (26 -> 35 C) and ISO vs time. It does not matter here, because
  the aperture contrast is measured inside each cell.
- The ladder's f/2 vs f/4 b ratio (1.117-1.133, KNOWLEDGE 5x) is 1.5-3 % above this session's 1.101-1.105. The ladder's
  f/2 and f/4 groups were an hour apart and 42-56 C. A small time or temperature term there is possible (open).

## 4. Shutter mode

- ISO 6400 and 12800 are mechanical; 25600 and 51200 are electronic. Every ratio above is inside one cell: one lens,
  one ISO, one shutter mode.
- Within mechanical: the EF 6400 and RF 12800 curves match within 0.5 %.
- Within electronic: 25600 and 51200 have the same shape, and 51200 is weaker (ln ratio 0.84-0.86 of 25600's).
- Mechanical and electronic are not compared directly here. The ladder data (all electronic) agree in shape at
  6400-25600.
- EFC was not shot.

## Digital gain at ISO 51200 (code-histogram comb; prototype `2026-10-15-aperture-ab-comb.py`)

- Method: histogram of all G1 and G2 image codes. The residual h / smooth15(h) - 1 is Fourier-transformed.
  y = round(G x) on an integer lattice gives a comb at the distance of 1/G to the nearest integer, in cycles per code.
- Measured fundamental per f-number (lossless frames, the same in every frame of a cell):
  - f/1.4 0.3330, f/1.6 0.2999, f/1.8 0.2474, f/2 0.1968, f/2.2 0.1413, f/2.5 0.0841 cycles per code.
  - f/2.8-f/3.5: weak, near 0.06 and its harmonics.
  - f/4: only a weak comb at 0.1226 (period 8.2). This second comb is present at every f-number, at 0.108-0.123.
- Model: comb = |u0 / g - round(u0 / g)| with g = sqrt(b ratio). The fit gives u0 = 5.003 (rms 0.0008 cycles per
  code). u0 = 4 or 6 give rms 0.044-0.050.
- Gain read from the comb with u0 = 5, g = 5 / (5 - comb), compared with the b ratio:

| f | b ratio | g from b | g from comb | g_comb^2 |
|---|---|---|---|---|
| 1.4 | 1.1495 | 1.0721 | 1.0714 | 1.1478 |
| 1.6 | 1.1333 | 1.0646 | 1.0638 | 1.1317 |
| 1.8 | 1.1083 | 1.0527 | 1.0521 | 1.1068 |
| 2 | 1.0851 | 1.0417 | 1.0410 | 1.0836 |
| 2.2 | 1.0598 | 1.0295 | 1.0291 | 1.0590 |
| 2.5 | 1.0352 | 1.0175 | 1.0171 | 1.0345 |

- Reading:
  - At 51200 the whole b change is a multiplication of the raw codes, after the ADC. Nothing is left for an analog
    part.
  - Gemini's mixed analog-gain model (alpha 0.7-0.8 of b before an analog g of about 1.08; KNOWLEDGE 5x) does not
    hold at 51200.
  - At 6400-25600 all frames are C-RAW, which smears the comb, so the digital nature there is inferred, not shown.
  - The meaning of u0 = 5 (a 1/5-code internal lattice at 51200) is an inference.
- Consequence for a (derived, not measured here): a digital gain scales a by g and b by g^2.
  - Predicted a ratio: f/2 1.042 (51200), about 1.05 (6400-25600); f/1.4 1.072 (51200), about 1.09 (12800).
  - The ladder's lit a ratio at f/2 was 1.075-1.082, against sqrt(b ratio) 1.057-1.064 there. The 1.7-2.4 % gap is
    open (a lit-scene texture bias in a, or an analog part at 6400-25600).

## 5. Recommendation for bug 2

- Key: `(model, iso, shutter, nbits, fnum)`, with the exact recorded f-number as the key.
  - The gain is a deterministic function of the recorded f-number. It is lens-independent on two lenses, instant,
    and shows no drift.
  - The camera records f-numbers in third stops, so the key has at most about 10 values per ISO in practice.
- No bucket. A 2-bucket edge ("f/2.8 and wider") leaves f/1.4 vs f/2.8 in one pool. Their a differs by about 7 %
  (sqrt(1.188 / 1.029) = 1.075), so the pool median errs by up to +-3.5 %. The step between f/3.5 and f/4 is about
  1 % in a.
  - If a bucket is still wanted: edges at f/4 (>= f/4 is one pool) and one pool per third stop below. That is the
    exact key.
- Only a needs the key. b is measured per frame from the Dark Strip. The strip carries the gain: strip ratio = image
  ratio within 0.3 % (mechanical) and 0.4-0.8 % (electronic, strip slightly lower).
- Fallback when a frame's (key with f) pool is empty:
  - Take the pool of the same (model, iso, shutter, nbits) at other f-numbers.
  - Scale each step-1 frame's a by sqrt(b_strip(frame) / b_strip(that frame)), then take the median.
  - Same for the step-3 slope: a / ISO scaled by sqrt(b_G ratio) to a common reference, or the slope keyed with
    fnum. The step-3 slope as written inherits up to 9 % at f/1.4.
  - Expected error of the transfer: <= 0.4 % in a from the strip-image mismatch, plus 0.5 % from per-frame strip
    noise (per-frame strip b sd about 1 %).
  - Not checked: frames whose b changes for reasons other than gain (long exposure dark current, EFC +10 % b with a
    equal). Shutter mode is already in the key. Long exposures: limit the transfer to exposures <= 1/30 s, or leave
    them at step 3.
- Per-burst pooling (option b) is not needed for this effect. It would also handle it, at the cost of more frames
  falling to step 3.
- Acceptance (as in the handoff), plus: on a mixed f/1.4-f/4 folder, pooled a per f within 1 % of the step-1 median
  of that f.
- Version bumps per the handoff (`CACHE_V`, `GATE_V`, framenoise docstring, ALGORITHMS.md Frame Noise row).

## Not verified, and the smallest capture that settles it

- a itself (no light in this set). Capture: a lossless flat field (defocused even wall, 30-60 % of white) at ISO 12800,
  f/1.4, f/2, f/4, f/1.4, f/2, f/4 (ABAB order), 5 frames each. Kill criterion for "a scales by sqrt(b ratio)": an a
  ratio outside sqrt(b ratio) +-1.5 %.
- Digital vs analog at 6400-25600. Capture: cap-on lossless RAW (C-RAW off) at 6400, 12800 and 25600, f/1.4, f/2 and
  f/4, 5 frames each, 45 frames in total. The comb reads g directly.
- (Dropped: "lens corrections off" pair. Peripheral illumination correction was already off, per the user and the
  menu-setting tag; see "Lens-correction tags".)
- Focal length and exit pupil: both lenses are 50 mm. One cap-on f/2.8 vs f/4 or f/5.6 pair on a zoom or tele lens
  (for example the 70-200 at 70 and 200 mm, with and without the 2x) tests whether the gain follows the f-number only.
  Mind: with a teleconverter the camera records the effective f-number.
- Other bodies (R1, R5): not tested.
- EFC: not shot.

## Lens-correction tags (correction, 2026-10-15)

The first version of this note said "Peripheral Illumination Correction ON". That was wrong. Peripheral illumination
correction was OFF in every frame of both sessions (the user's statement; the tags below agree).
- ExifTool `Canon.pm` (read only):
  - `PeripheralLightingSetting` is int32 index 5 of maker-note tag 0x4016 (table `VignettingCorr2`). In both sessions
    it reads Off (the Canon and Track4 copies). `DistortionCorrectionSetting` (index 7) and
    `ChromaticAberrationSetting` (index 6) also read Off. `DigitalLensOptimizerSetting` reads Off.
  - `PeripheralIlluminationCorr` is index 1 of maker-note tag 0x4018 (table `LightingOpt`, documented as "new in
    images from the EOS 7D"). It reads On in every R5 Mark II file sampled (60 files over body-samples, testsets and
    park1, plus this set). An R1 sample reads the opposite pair: Setting On, IlluminationCorr Off. The 0x4018 field
    therefore does not mirror the menu on these bodies. Its meaning is unverified; the 0x4016 setting is the menu value.
  - `VignettingCorrVersion` 2 (0x4015, Track4) is the version byte of the lens vignetting-data block. It is not a
    switch.
- The pixels agree with "off": the gain is uniform over the frame (centre equals corners within 0.1 %, tile sd 0.2 %).
  A vignetting correction would be radial.
- KNOWLEDGE 5b ("peripheral illumination On" on park1) read the same 0x4018 field. Same caveat.

## Session 2 (R52_7689..8099, 411 frames)

### Data
- Folder `2026-October-15-aperture-ab-2` (card copy, read only). One R5 Mark II body.
- Lenses: RF 50 f/1.4L VCM; RF 70-200 f/2.8L IS USM Z at 183 mm (EXIF FocalLength), f/2.8 vs f/4 only.
- All exposures 1/160 s. Temperature 37-43 C (session 1: 26-35 C).
- Dark: MeasuredEV2 -38 to -65. The image-minus-strip offset is 6-46 DN. At f/1.4 vs f/4 it changes by x 0.98-1.18;
  CIs exclude 1 only at ISO 100, 800 and 25600 electronic (x 1.08-1.10). Light would give x 8. So these are cap-on
  dark frames, and none is a flat field.
- Compression: every frame is C-RAW (Canon Quality 7, 4-35 MB; lossless frames in session 1 were 77 MB). Decoder
  reports 14 bits, white 16383. Black is 512 at ISO 100 and about 2048 above.
- The comb index is about 1.0 at 6400-51200, so the comb is smeared by C-RAW. The digital-gain comb test is not
  possible on this set.
- At ISO 100 and 800 the image-area variance is suppressed by C-RAW quantisation (image b_G 2.6 and 39 DN^2 vs strip
  21 and 109). There, only the strip b is used. At ISO 100 the strip b_G at f/4 is 19.9 DN^2 (KNOWLEDGE 4: 19).
- Order: two frames per f-number in up-down sweeps (1.4 1.4 2 2 2.8 2.8 4 4 2.8 2.8 2 2 ...). At ISO 12800 electronic
  the order is single frames, interleaved. Drift and f-number are therefore well separated.
- Cells (lens, ISO, shutter mode: n):
  - RF 50, ISO 100, electronic: 50 frames, f/1.4-f/4 in thirds (4-8 per f).
  - RF 50, ISO 800 electronic: 50. ISO 6400 electronic: 46. Both f/1.4, 2, 2.8, 4.
  - RF 50, ISO 12800: EFC 38, electronic 28. Both f/1.4, 2, 2.8, 4.
  - RF 50, ISO 25600: mechanical 62, EFC 50, electronic 56. All f/1.4, 2, 2.8, 4.
  - RF 70-200 at 183 mm, f/2.8 vs f/4: ISO 12800 mechanical 6, electronic 7; ISO 25600 mechanical 7; ISO 51200
    mechanical 11 (plus one f/4.5).

### b ratio to f/4 (cell median, frame bootstrap 95 % CI; image b_G at ISO >= 6400, strip b_G at 100 and 800)

| cell | f/4 n | f/1.4 | f/2 | f/2.8 |
|---|---|---|---|---|
| ISO 100 el. (strip) | 4 | 1.219 [1.204, 1.243] n 6 | 1.123 [1.110, 1.143] n 8 | 1.037 [1.025, 1.057] n 8 |
| ISO 800 el. (strip) | 8 | 1.189 [1.186, 1.197] n 10 | 1.110 [1.105, 1.116] n 16 | 1.030 [1.026, 1.036] n 16 |
| ISO 6400 el. | 8 | 1.189 [1.188, 1.189] n 10 | 1.105 [1.105, 1.106] n 14 | 1.029 [1.029, 1.030] n 14 |
| ISO 12800 EFC | 6 | 1.188 [1.187, 1.188] n 8 | 1.105 [1.104, 1.105] n 12 | 1.029 [1.028, 1.030] n 12 |
| ISO 12800 el. | 4 | 1.187 [1.186, 1.188] n 5 | 1.105 [1.104, 1.105] n 10 | 1.029 [1.029, 1.030] n 9 |
| ISO 25600 mech. | 10 | 1.184 [1.183, 1.185] n 12 | 1.103 [1.103, 1.104] n 20 | 1.029 [1.028, 1.030] n 20 |
| ISO 25600 EFC | 8 | 1.184 [1.183, 1.184] n 10 | 1.103 [1.102, 1.103] n 16 | 1.029 [1.028, 1.029] n 16 |
| ISO 25600 el. | 10 | 1.179 [1.179, 1.180] n 10 | 1.101 [1.100, 1.101] n 18 | 1.028 [1.028, 1.028] n 18 |

- ISO 100, f/1.4-f/4 in thirds (strip): 1.4 1.219, 1.6 1.200, 1.8 1.154, 2 1.123, 2.2 1.087, 2.5 1.057, 2.8 1.037,
  3.2 1.036, 3.5 1.026 (n 4-8, CI about +-0.02). This is the same shape as session 1 at 12800.
- The strip ratio equals the image ratio within 0.4 % at every cell with ISO >= 6400.
- Drift-adjusted fit (ln b = c_f + beta t): every ratio within 0.003 of the plain median; |beta| <= 0.021 per 100 s.
- RF 70-200 at 183 mm, f/2.8 / f/4 (image b_G): 1.027 (12800 mech., n 3/3), 1.028 (12800 el., n 4/3), 1.028
  (25600 mech., n 3/4), 1.025 (51200 mech., n 5/5); f/4.5 / f/4 1.000. RF 50 at the same f/2.8: 1.028-1.029. The gain
  follows the f-number across 50 and 183 mm and three lens designs.
- Reproducibility across sessions (C-RAW, image b_G at f/4): ISO 25600 electronic 27139 (session 2) vs 27142 (session 1);
  ISO 12800 EFC 4059 vs mechanical 4057 (session 1). The temperature differs by 8-10 C. So b is stable to 0.1 %
  across sessions and 26-43 C at 1/160 s.

### Shutter mode (same ISO, same f-number, image b_G)
- Electronic vs EFC, ISO 12800: x 1.683-1.684 at every f (n 4-12 per cell, CI +-0.001).
- Electronic vs mechanical, ISO 25600: x 1.659-1.665. RF 70-200 at 12800: x 1.661-1.662.
- EFC vs mechanical, ISO 25600: x 0.994-0.995.
- The f-number ratio is the same in all three modes, within 0.005.
- So electronic shutter has 66-68 % more read variance than mechanical or EFC (C-RAW, 12800-25600). Mechanical and
  EFC are equal within 0.6 %.
- CONTRADICTION with the record (KNOWLEDGE 4 and 5w: "EFC b +9-10 % over electronic"; ladder 12800 f/2 electronic b
  8857, EFC 9663). Electronic agrees: ladder 8857 vs here about 8785 (7936 x 1.107, strip). The ladder's EFC (9663) is
  1.9x this session's EFC (about 5020). The ladder's "EFC" frames do not behave like EFC here. Cause open: drive mode,
  frame labelling, or a different readout. Check the ladder EFC frames' ShutterMode and drive mode tags before using
  the old EFC number.
- RESOLVED in session 3 (inference): the ladder EFC frames are drive mode Continuous Low; session 2 EFC was Single.

### ISO dependence (electronic; f/2 ratio)
- 100: 1.123, 800: 1.110, 6400: 1.105, 12800: 1.105, 25600: 1.101.
- Session 1, lossless: 51200 1.085. RF 70-200 at 51200 (C-RAW) f/2.8: 1.025, vs session 1 lossless 1.024. So the
  weaker ratio at 51200 is an ISO effect, not compression.
- The ratio is the same from ISO 100 to 12800 within the CIs (1.10-1.12 at f/2, 1.19-1.22 at f/1.4). Across that range
  the read noise changes from ADC-dominated (b 20 DN^2) to pre-amplifier-dominated (b 7900 DN^2).
  - An analog gain partway along the chain would give a ratio that falls toward 1 at low ISO. That is the mixed model
    of KNOWLEDGE 5x.
  - A constant g^2 on the whole read variance means the gain acts after the ADC, so it is digital. This is inferred
    at 100-25600, and shown by the comb at 51200 (session 1).
  - The ladder's low-ISO b ratio (1.04-1.08 at ISO 100-800, KNOWLEDGE 5x) is contradicted: here it is 1.11-1.12 at
    f/2.

### Ladder check (bug-2 evidence)
- Ladder f/2 / f/4 b ratio, electronic: 1.118 (6400), 1.133 (12800), 1.117 (25600).
- Here, electronic: 1.105, 1.105, 1.101. Session 1, electronic 25600: 1.101.
- The ladder sits 1.3-2.8 % higher. The ladder groups were an hour apart, with no interleaving, and the ladder
  compression mix is unknown. Two sessions here, interleaved, agree with each other to 0.4 %. So take 1.10-1.105 as the
  f/2 ratio; the ladder's extra is unexplained (drift between its groups is the likely cause).
- RESOLVED in session 3: the ladder mixed lossless f/2 with C-RAW f/4; like with like it gives 1.109 / 1.101.

### Updated answers
- The gain depends on the recorded f-number only:
  - Lens: EF 50 STM, RF 50 L, RF 70-200 at 183 mm.
  - Shutter mode: the ratio is the same in all three.
  - Session and temperature: no effect.
  - ISO: no effect from 100 to 12800. Slightly weaker at 25600 (ln ratio x 0.96-0.98). Clearly weaker at 51200 (x 0.81-0.83).
- Recommendation for bug 2 unchanged: an exact f-number key for a, and no bucket.
  - Optional: drop ISO from the f-dependence, because g(N) is the same for ISO 100-12800. That allows a cross-ISO
    transfer, but the ISO key stays for a itself.
  - The shutter mode must stay in the key: b differs x 1.66-1.68 between electronic and mechanical/EFC. a was not
    measured.
- Predicted a ratio (digital model, a scales by g = sqrt(b ratio)): f/2 1.050-1.060, f/2.8 1.014-1.018, f/1.4
  1.086-1.104 (ISO 100-25600).

### Unverified, and the smallest capture that settles it
1. a on lit frames (the one prediction left). Lossless or C-RAW flat field (defocused even wall, 30-60 % of white),
   ISO 6400, electronic, f/1.4, f/2, f/4 in ABAB pairs, 6 frames each (18 frames). Kill criterion: an a ratio outside
   sqrt(b ratio) +-1.5 %, that is f/2 a outside 1.035-1.066.
2. Digital at 6400-25600, by the comb: 5 cap-on lossless frames each at f/1.4 and f/4, ISO 12800, any shutter (10
   frames). Optional now: the flat ratio across ISO already argues for it.
3. The ladder EFC contradiction: read the ShutterMode and drive-mode tags of the ladder EFC frames (no capture). If
   they are EFC in the same drive mode, shoot 5 cap-on EFC and 5 electronic frames at 12800 f/4 in that drive mode.
4. Other bodies (R1, R5): untested. One cap-on f/1.4-or-widest vs f/4 pair per body, 5 frames each, at ISO 6400.

### Files (session 2)
- Prototype: `notes/eagle/proto/2026-10-15-aperture-ab2-analyse.py` (PROTOTYPE). The per-frame measurement reuses
  `2026-10-15-aperture-ab-measure.py`.
- Outputs in `$MAGPIE_DATA/_scratch/aperture-ab2/`: `exif.csv`, `dark.csv`, `merged.csv`, `analyse.txt`.

## Session 3 (R52_8101..8190, 90 frames, lossless RAW, electronic shutter, RF 50 f/1.4L, Single drive)

### Lossless check (from the data)
- Code-histogram comb index of the G1 image codes: 3.6-7.0 (cap-on 12800) and 4-13 (lit 6400). The strip reads 17-37.
  C-RAW frames read about 1.0 (sessions 1-2). File size 59-68 MB vs 27-31 MB for C-RAW at the same ISO. So the
  frames are lossless, as tagged (Quality 4). 14 bits, black about 2048.

### Set 1: cap-on, ISO 12800, 1/160 s (n: f/1.4 8, f/2 12, f/4 7, f/2.2 1, f/3.5 1; order interleaved)
- Image b_G ratio to f/4: f/1.4 1.186, f/2 1.104, f/2.2 1.073, f/3.5 1.022. This is the same as C-RAW sessions 1-2
  (12800: 1.188 / 1.105).
- Comb fundamental per f-number (identical in every frame of a cell):
  - f/1.4 0.3332, f/2 0.1968, f/2.2 0.1413 cycles per code.
  - f/4 0.0785. f/3.5 reads 0.0778, the same base comb as f/4; the aperture comb is not resolved at f/3.5.
- Fit of comb = |u0 / g - round(u0 / g)| with g = sqrt(b ratio): u0 = 3.99 (rms 0.013); integer u0 = 4 rms 0.018;
  3 and 5 give 0.059 and 0.048.

| f | b ratio | g from b | g from comb (u0 = 4) | g_comb^2 |
|---|---|---|---|---|
| 1.4 | 1.1856 | 1.0888 | 1.0909 | 1.1900 |
| 2 | 1.1039 | 1.0507 | 1.0518 | 1.1062 |
| 2.2 | 1.0727 | 1.0357 | 1.0366 | 1.0746 |

- The gain is digital at ISO 12800 as well: g_comb^2 = b ratio within 0.2-0.4 %.
- The comb fundamentals are the SAME numbers as at ISO 51200 (session 1: 0.3330, 0.1968, 0.1413). Only u0 differs:
  4 at 12800, 5 at 51200. Read as g = U / (U - delta_N), with delta_N fixed per f-number (0.333 at f/1.4, 0.197 at
  f/2, 0.141 at f/2.2) and U set by ISO (4 at 12800, 5 at 51200).
  - That reproduces both b ratios and explains the weaker gain at 51200.
  - It is an inference about the implementation, two ISOs only. An internal lattice of 1/4 output code at 12800 (a
    16-bit intermediate) would give U = 4; this is a guess.

### Set 2: lit flat field (defocused wall), ISO 6400, electronic
- Exposures:
  - Block 1 at 1/2500 s for every f-number: f/1.4 x16 (later frames too), f/2 x9, f/2.8 x1, f/4 x7. Signal differs
    with f.
  - EV-matched block: f/2 1/1250 x12, f/2.8 1/640 x6, f/4 1/320 x9, f/1.6 1/2000 x1. f/1.4 exists only at 1/2500,
    which is EV-matched to the others.
- Signal: the central half of the frame is at 1000-1160 DN above black (about 7-8 % of white, 14335 DN span) in the
  EV-matched block, and 150-1000 DN in block 1. Shot noise dominates (a m about 17000-20000 vs b about 2000 DN^2),
  so the set can decide.
- Flatness: corner/centre 0.33 (f/1.4), 0.49-0.52 (f/2), 0.70-0.72 (f/2.8), 0.77 (f/4): lens vignetting plus the
  wall. The 64-px block-mean sd in the central half is 3.0-3.3 % (f/2-f/4) and 12 % at f/1.4. Not flat enough for
  single-frame var-vs-mean, but the pair method below cancels the scene.
- Flicker and banding: row-mean residual after a 4th-order fit, rms 0.30-0.33 % at 1/320-1/1250 and 0.5-1.7 % at
  1/2500 (f/4 1/2500: 1.66 %, dominant period 2 plane rows). There is no slow mains-flicker band. The pair method
  normalises each row (k_r = row mean ratio), which removes it.
- Estimator (prototype `notes/eagle/proto/2026-10-15-aperture-ab3.py`):
  - Pairs of consecutive frames at the same f-number and shutter speed. d = x1 - k_r x2 per row; 128 x 128 plane-px
    tiles; a = (var(d) - (1 + k^2) b) / (m1 + k^2 m2).
  - Synthetic check (vignetting, 0.5 % PRNU, 1 % row banding with a different phase per frame, a 17, b 2000):
    recovered 16.97 (-0.2 %); slope fit 16.83.
  - Two variants:
    - (A) central tiles, b = Dark Strip b.
    - (B) every tile with m in 750-1150 DN, so all apertures are compared at the same signal. Here b = 0.946 x
      strip b; 0.946 is the median pair-fit intercept / strip b.
- Results (G1 and G2, pairs as bootstrap units, 4000 resamples; reference f/4 EV-matched, 4 pairs, a 16.89-16.95):

| f | exposure | pairs | m (DN) | a ratio, variant A | a ratio, variant B (m-matched) | prediction sqrt(b ratio) |
|---|---|---|---|---|---|---|
| 2 | 1/1250 | 6 | 1159 / 1022 | 1.0486 [1.0460, 1.0501] | 1.0440 [1.0427, 1.0457] | 1.051 (6400 el.) |
| 2.8 | 1/640 | 3 | 1136 / 1028 | 1.0137 [1.0128, 1.0157] | 1.0139 [1.0129, 1.0154] | 1.0144 |
| 1.4 | 1/2500 | 8 | 997 / 899 | - | 1.0751 [1.0735, 1.0769] | 1.0904 |

- Frame Noise (the runtime reader, `framenoise.measure_file`, its own a; status 0 on every lit frame; contam 1.00;
  a_se 3.5-5 %), EV-matched medians: f/4 17.35 (n 9), f/2 18.17 (n 12), f/2.8 17.61 (n 6); f/1.4 18.62 at 1/2500
  (n 16). Ratios to f/4: f/2 1.047, f/2.8 1.015, f/1.4 1.073. The runtime reader sees the step on its own.
- Verdict on the prediction:
  - f/2 a ratio 1.044-1.049 (variant B / A), or 1.047 (Frame Noise). This is inside the kill window 1.035-1.066 and
    0.2-0.7 % below sqrt(b ratio) 1.051. PASS.
  - f/2.8: 1.014, equal to the prediction.
  - f/1.4: 1.075, which is 1.4 % below the prediction (1.090). The f/1.4 field is the least flat (corner/centre 0.33),
    and its tiles in the matched range lie off-centre. Treat it as consistent within the method spread, not as
    confirmation.
  - The CIs (+-0.002) are frame noise only. Method spread between variants A and B is about 0.5 %, which is the
    real uncertainty.
  - The ladder's lit a ratio at f/2 (1.075-1.082) is not reproduced. Ladder f/2 C-RAW gives 35.0 / 32.8 = 1.067 on
    scenes; the scene texture bias is the likely cause.
- a rises slowly with m within one f-number (f/2: 17.2 at m 600, 17.7 at m 1158; slope fit with free b: 17.45 vs
  17.80). That is about +2 % per doubling of signal, cause open. It does not affect the m-matched variant B.
- Signal per unit exposure (inference; the nominal shutter times and f-numbers are taken as exact):
  - Centre mean / (t / N^2), relative to f/4: f/2 1.011, f/2.8 1.020, f/1.4 0.886.
  - Divided by g, the light reaching the sensor relative to f/4: f/2 0.96, f/2.8 1.006, f/1.4 0.81.
  - The gain roughly holds the per-EV brightness at f/2 and f/2.8, but not at f/1.4 (lens transmission and
    vignetting even at the centre).

### Ladder EFC and the ladder's f/2 ratio (read only: `card-1014`, `card-1014b` frames.csv, physical metadata)
- The ladder EFC frames are ShutterMode "Electronic First Curtain" with drive mode "Continuous, Low". All ladder
  electronic frames are drive mode "Single". Session 2 EFC and mechanical frames were drive mode "Single".
- Ladder b_G (Frame Noise b), 12800 f/2 C-RAW: electronic Single 8672 (n 50), EFC Continuous Low 9663 (n 15),
  x 1.114. Session 2, 12800 EFC Single at f/2: about 5020.
- Reading: EFC in Continuous Low uses the high-noise readout (about +11 % over electronic). EFC and mechanical in
  Single use the low-noise readout (electronic / EFC-Single x 1.66-1.68).
  - The b of non-electronic modes therefore depends on the drive mode. This is an inference from two sessions; a
    controlled test is missing.
  - REFUTED by session 4 (EFC Continuous Low / EFC Single = 0.999). The real cause is Dual Pixel RAW, which was On
    in the ladder EFC frames; see "Session 4".
  - The ladder also shows EFC Continuous a 36.9 vs electronic 35.0 (C-RAW, scenes), so the readout mode may change a
    too. Unmeasured.
- The ladder's f/2 b ratio (1.117-1.133) is explained by mixed compression:
  - Ladder f/2 frames are mostly lossless, and its f/4-f/11 frames are C-RAW. Lossless b is 1.6-2.3 % above C-RAW at
    the same settings: ladder 12800 f/2 lossless 8867 vs C-RAW 8672; 25600 34633 vs 34087; session 1 51200 x 0.988.
  - Like with like (C-RAW f/2 vs C-RAW f/4, both electronic, both RF 50): 12800 8672 / 7820 = 1.109; 25600
    34087 / 30951 = 1.101. Sessions 1-2 give 1.105 and 1.101. AGREES.
- Teleconverter (ladder, RF 70-200 + RF 2x, electronic, C-RAW; the recorded f/5.6 is physical f/2.8):
  - b at recorded f/5.6 vs f/11: 7867 vs 7912 (12800, n 50 / 101); 31160 vs 31202 (25600, n 50 / 50); 1995 vs 2000
    (6400, n 50 / 100).
  - Physical f/2.8 would give +2.8 %. The gain follows the RECORDED (effective) f-number (no CI computed; medians).

### Updated answers (after session 3)
- The f-number gain is digital: shown at 12800 and 51200 by the comb, inferred at 100-25600 from the ISO-flat ratio.
- a scales by about g = sqrt(b ratio): measured at f/2 and f/2.8 within 0.7 %, and at f/1.4 within 1.4 %.
- The pool key for bug 2:
  - Exact recorded f-number (no bucket), plus shutter mode and drive mode. Continuous vs Single matters for EFC and
    possibly mechanical, by the ladder evidence. (Superseded by session 4: no drive-mode key is needed; key Dual Pixel
    RAW instead.)
  - Compression (C-RAW vs lossless) changes b by about 2 % and may change a. It is worth a key too (`Quality`), or at
    least a check.
  - The transfer of a across f by sqrt(strip b ratio) is supported by the measured a ratios (within 0.7 % at f/2).

### Unverified, and the smallest further capture
1. Drive-mode readout: cap-on, ISO 12800, f/4, 5 frames each of EFC Single, EFC Continuous Low, mechanical Single,
   mechanical Continuous Low, electronic Single (25 frames). Kill: if EFC Continuous b equals EFC Single within 2 %,
   the drive-mode explanation of the ladder EFC is wrong. DONE (session 4): KILLED.
2. a with the field flat at f/1.4: the same flat, f/1.4 and f/4 at equal EV with signal 3000-6000 DN, 6 frames
   each, or a flatter field (diffuser over the lens). Kill: f/1.4 a ratio outside 1.075-1.105.
3. a vs m rise (+2 % per doubling): the same flat at f/4 at 4 exposure levels (1/1250-1/160), 4 frames each.
4. Other bodies (R1, R5): untested.

### Files (session 3)
- Prototype: `notes/eagle/proto/2026-10-15-aperture-ab3.py` (part 1 comb; part 2 pair photon transfer; part 2b
  m-matched, run with the argument `matched`).
- Outputs in `$MAGPIE_DATA/_scratch/aperture-ab3/`: `exif.csv`, `dark.csv`, `comb12800.csv`, `flat_pairs.csv`,
  `flat_pairs_matched.csv`, `ab3.txt`, `ab3-matched.txt`.

## Aperture tags and the lens aperture ring (2026-10-15)

### Tags present (exiftool -G1 -n, all frames of sessions 1-3; Track4 copies equal the main ones)
- `ExifIFD:FNumber`: the rounded nominal value (1.4, 1.6, ... 4.5). Same as `Track4:FNumber` (first copy) and
  `Composite:Aperture`.
- `ExifIFD:ApertureValue`: APEX Av rounded to 1/8 stop (f/2.2 is Av 2.375, f/1.8 1.625).
- `Canon:TargetAperture` (and its Track4 copy): exact third-stop Av (k / 3). It is one-to-one with the nominal value.
- `Canon:FNumber` (and its Track4 copy): Av in 1/8-stop steps.
  - The RF 50 encodes some thirds lower than the EF 50: f/2.2 is 2.25 vs EF 2.333; f/1.6 is 1.25 vs 1.333.
  - It differs from the nominal value inside a cell in session 3 set 2 only: 1.875 vs 2.0, 2.875 vs 3.0, 3.875 vs 4.0.
- `CanonCustom:ApertureRange` (4 numbers): elements 3-4 hold the lens default range (12.9358 ... 1.405 for the RF 50,
  1.751 for the EF 50, 2.664 for the RF 70-200) in every frame of sessions 1, 2 and session 3 set 1.
  - In session 3 set 2 (61 frames), elements 3 and 4 collapse to one value that varies frame to frame.
  - Values: 1.4049 (f/1.4, 16 frames); 1.5527 (f/1.6, 1); 1.8589 / 1.8965 / 1.9348 (f/2: 1 / 14 / 6); 2.5600 / 2.6117
    (f/2.8: 2 / 5); 3.5254 / 3.5966 / 3.6693 (f/4: 5 / 9 / 2).
  - Steps are 0.0577 "Av" in exiftool's conversion (about a constant step of the underlying code). ExifTool's
    decoding of this field as f-numbers is not verified: the values do not equal the f-number.
- No tag named for the ring state exists in these files. `SameExposureForNewAperture`, `DialDirectionTvAv` and
  `RFLensMFFocusRingSensitivity` are constant.
- Reading (inference): when the lens aperture ring sets the aperture, the camera writes the ring position into
  ApertureRange elements 3-4 (the camera's settable range collapses to that one value).
  - Ring-controlled: session 3 set 2 (lit flat).
  - Camera-controlled: sessions 1 and 2, and session 3 set 1, including R52_8115. Its finer tags (ApertureValue
    2.2776, TargetAperture 2.2449, Canon FNumber 2.1810) are only the three encodings of f/2.2.

### Which tag predicts b (sessions 1-3, cap-on, 825 frames, 17 cells; prototype `2026-10-15-aperture-tagfit.py`)
- y = ln(b / cell median at nominal f/4); per cell a cubic in Av of each tag. RMS residual (ln b), frame bootstrap CI:
  - Exif FNumber 0.00525 [0.00488, 0.00564].
  - Exif ApertureValue 0.00510 [0.00473, 0.00548].
  - Canon TargetAperture 0.00474 [0.00437, 0.00515].
  - Canon FNumber 0.00459 [0.00423, 0.00498].
  - Categorical floor (median per cell and nominal f) 0.00236 [0.00186, 0.00280].
- The cells with 1/3-stop sweeps (6 cells, 464 frames): 0.00683 / 0.00662 / 0.00613 / 0.00593, floor 0.00271.
- Reading:
  - In camera-controlled frames every tag is a fixed function of the nominal stop, so no tag beats the categorical
    model.
  - The cubic misses the f/3.5-f/4 step. Canon FNumber's 1/8-stop spacing fits that step slightly better (about
    0.0007 lower RMS; the CIs overlap).
  - A smooth curve in any tag costs about 0.5 % in b against an exact-stop lookup.

### Within a nominal stop: the ring position moves the gain (session 3 set 2, lossless, ISO 6400, 1/2500 s block)
- Comb fundamental per frame (`2026-10-15-aperture-ring.py`; at 6400 the aperture comb equals the 12800 values,
  U = 4):

| nominal | ring (ApertureRange) | Canon FNumber Av | n | comb (cycles per code) | g = 4 / (4 - comb) |
|---|---|---|---|---|---|
| f/1.4 | 1.4049 | 1.0 | 16 | 0.3329-0.3330 | 1.0908 |
| f/2 | 1.8589 | 1.875 | 1 | 0.2074 | 1.0547 |
| f/2 | 1.8965 | 2.0 | 6 | 0.1969 | 1.0518 |
| f/2 | 1.9348 | 2.0 | 2 | 0.1862 | 1.0488 |

- Camera-set f/2 (session 3 set 1, cap-on) reads 0.1968, the same as ring 1.8965.
- One ring step (0.0577 in exiftool's units) moves g by about 0.29 % and b by about 0.57 %. Neither Exif FNumber nor
  TargetAperture sees it; Canon FNumber sees one of the two steps (1.875).
- Dark Strip b agrees in direction (noisy, per-frame sd about 0.6 %): ring 1.8589 2243, 1.8965 2220 (n 6), 1.9348
  2207 (n 2) DN^2.
- At f/4 the aperture comb is not resolvable (g near 1, under the base comb at 0.0785). Strip b at f/4 shows no
  trend across 3.5254 / 3.5966 / 3.6693 (2008 / 2012 / 2003 at 1/2500), within +-0.3 %.
- In the EV-matched block (higher signal) the strongest peak is a different, signal-dependent comb (0.1165-0.1225
  for f/2-f/4), so those frames do not read g. That comb's origin is open.
- Reading: the gain follows the actual aperture position the lens reports, finer than any rounded tag. With the ring
  the spread inside one nominal stop was +-0.6 % in b (+-0.3 % in a).

### Distinct values per folder (bug-2 key)
- Session 1: Exif FNumber 11, ApertureValue 11, TargetAperture 11, Canon FNumber 14 (EF and RF encode three thirds
  differently). Session 2: 11 each. Session 3: 7 / 7 / 7 / 10, ring 10.
- Buckets on Canon FNumber Av: 0.05 or 0.1 stop give the same count as the distinct values (its step is 1/8 stop).
- Buckets on the ring value (session 3, 61 frames): 0.05 stop gives 10 pools, 0.1 stop gives 8. Nominal f/2 (21
  frames) splits into pools of 14 / 6 / 1 at 0.05 stop.
- Recommendation: key on the rounded third stop (`ExifIFD:FNumber`, or equivalently `Canon:TargetAperture`).
  - Within a stop the ring adds at most +-0.3 % in a, far under the pool tolerance (1 %).
  - Finer keys (Canon FNumber, ring) only split pools. Canon FNumber also splits EF and RF frames at the same stop
    for no measurable b difference (EF vs RF within 0.5 %).

## Session 4: drive mode (R52_8191..8231, 41 frames)

### Data
- RF 50 f/1.4L, f/4, ISO 12800, 1/200 s, cap-on. Temperature 33-34 C. Dual Pixel RAW Off.
- Lossless: Quality 4, 58-61 MB, comb index 4.0-4.4 (C-RAW reads about 1.0).
- Cells (verified from tags; `Canon:ContinuousDrive` 0 = Single, 4 = Continuous Low; Composite DriveMode 2 / 0):
  - EFC Single R52_8191-8195 (n 5); EFC Continuous Low 8196-8210 (n 15).
  - Mechanical Single 8211 (n 1); mechanical Continuous Low 8212-8226 (n 15).
  - Electronic Single 8227-8231 (n 5).

### b per cell (G, DN^2; median, sd)

| cell | n | image b_G | sd | strip b_G | sd |
|---|---|---|---|---|---|
| EFC Single | 5 | 4160.0 | 2.4 | 4664.7 | 14.2 |
| EFC Continuous Low | 15 | 4156.3 | 2.3 | 4656.5 | 18.5 |
| mechanical Single | 1 | 4166.7 | - | 4674.4 | - |
| mechanical Continuous Low | 15 | 4167.2 | 1.8 | 4666.6 | 18.7 |
| electronic Single | 5 | 7003.7 | 3.0 | 8127.9 | 24.0 |

- Ratios (frame bootstrap):
  - EFC Continuous / EFC Single: image 0.9991 [0.9989, 1.0006], strip 0.9982 [0.9924, 1.0032].
  - Mechanical Continuous / EFC Continuous: image 1.0026 [1.0021, 1.0029].
  - Electronic / EFC Single: image 1.6836 [1.6832, 1.6861], strip 1.7424 [1.7360, 1.7523].
  - Mechanical Single / mechanical Continuous: image 1.0001.
    - n 1 allows only a check against the spread: the single frame (4166.7) lies inside the 15 continuous frames'
      range (4163.5-4169.7, z -0.3). That excludes a difference above about 0.2 %, but it is one frame.
- KILL criterion met: EFC Continuous b is within 0.1 % of EFC Single. The drive-mode explanation is WRONG. The drive
  mode does not change b, for EFC or (one frame) mechanical.

### The real cause of the ladder EFC b: Dual Pixel RAW
- Tag diff of a ladder EFC frame against a session-4 EFC frame: `DualPixelRaw` On (and RecordMode CR3+JPEG). Ladder
  electronic frames: Off.
- All ladder frames (exiftool on the card copy `2026-October-13-14`, joined to `card-1014` frames.csv):
  - Electronic: 3401 frames, all DPRAW Off.
  - EFC: 186 frames DPRAW On, 34 Off. Every ladder EFC frame in the f/2 and f/2.8 comparisons is DPRAW On.
- Ladder b (Frame Noise strip b, physical metadata): EFC DPRAW On vs electronic DPRAW Off.
  - 12800 f/2 C-RAW: 9663 vs 8672 (x 1.114).
  - 25600 f/2 C-RAW: 38140 vs 34087 (x 1.119).
  - 6400 f/2: 2437 (C-RAW) vs 2204 (lossless).
- Non-DPRAW EFC is x 0.59 of electronic (sessions 2 and 4). So DPRAW EFC is about 1.11 / 0.594 = 1.88x non-DPRAW EFC
  in b at 12800-25600.
  - That fits two sub-pixel reads summed (read variance x 2 minus a shared part). The mechanism is an inference.
  - At ISO 800 the ladder DPRAW EFC b (69) is below electronic (108). No non-DPRAW EFC at 800 was measured.
- The ladder's EFC a was 36.9 vs electronic 35.0 (scenes, 12800). It is not known whether DPRAW changes a.
- Consequence for the record: "EFC b +10 % over electronic" (KNOWLEDGE 4, 5w) is "DPRAW EFC". The pool key needs
  `DualPixelRaw` (or the frames are excluded). The drive mode is not needed.

### Unverified, and the smallest capture
1. DPRAW a and b controlled: cap-on and one lit flat pair, ISO 12800, f/4, EFC, DPRAW On vs Off, 5 frames each (20
   frames).
2. Mechanical Single vs Continuous: 5 more mechanical Single cap-on frames would turn the n-1 check into a CI.
   Optional; EFC already shows no drive effect.

### Files
- Prototypes: `notes/eagle/proto/2026-10-15-aperture-tagfit.py`, `notes/eagle/proto/2026-10-15-aperture-ring.py`;
  session 4 reuses `2026-10-15-aperture-ab-measure.py`.
- Outputs in `$MAGPIE_DATA/_scratch/`: `aperture-tags.csv`, `aperture-tags-2.csv`, `aperture-tags-3.csv`,
  `aperture-tagfit.txt`, `aperture-ring-comb.csv`; `aperture-ab4/` (`exif.csv`, `dark.csv`, `ladder_dpraw.csv`,
  tag dumps).

## Session 5: lit flat on a lamp (R52_8232..8277, 46 frames)

### Data
- RF 50 f/1.4L, ISO 6400, electronic, lossless (Quality 4, 62-70 MB), DPRAW Off. Camera-set apertures (default
  ApertureRange).
- Cells (aperture, shutter: frames):
  - f/1.4 1/32000: 12 (8232-33 early; 8252-54, 8264, 8266-68, 8272-74 later).
  - f/2 1/32000: 9 (8234-36 early; 8249-51, 8255-57).
  - f/2.8 1/32000: 3 (8237-39). f/2.8 1/16000: 6 (8246-48, 8258-60).
  - f/4 1/32000: 3 (8240-42). f/4 1/8000: 6 (8243-45, 8261-63). f/4 1/4000: 7 (8265, 8269-71, 8275-77).
- Prototype `notes/eagle/proto/2026-10-15-aperture-ab5.py` (profile, and the pair estimator of session 3 on
  m-matched tiles). Outputs in `$MAGPIE_DATA/_scratch/aperture-ab5/`.

### Exposure check (G1 above the measured black; centre = central 20 % x 20 %)

| cell | n | centre (DN) | corner / centre | raw max (DN) | row banding rms |
|---|---|---|---|---|---|
| f/1.4 1/32000 | 12 | 2117 | 0.22 | 5306 | 0.55 % |
| f/2 1/32000 | 9 | 1093 | 0.40 | 3943 | 0.41 % |
| f/2.8 1/32000 | 3 | 530 | 0.60 | 3212 | 0.59 % |
| f/2.8 1/16000 | 6 | 1260 | 0.60 | 4136 | 0.31 % |
| f/4 1/32000 | 3 | 259 | 0.68 | 2776 | 1.05 % |
| f/4 1/8000 | 6 | 1324 | 0.67 | 4215 | 0.28 % |
| f/4 1/4000 | 7 | 2493 | 0.67 | 5692 | 0.20 % |

- Nothing is clipped. The highest raw code is 5692 of 16383 (black about 2049), and no sample is at or above 0.98 of
  white.
- The signal is below the 3000-6000 DN target in every cell: centre 7-17 % of the 14335 DN span. It is still
  shot-dominated (a m about 20000-45000 vs b about 2000 DN^2), so it is usable.
- Central-region block-mean sd is 0.7-0.9 % (f/2-f/4) and 3.3 % at f/1.4. Corner/centre 0.22 at f/1.4 (lens
  vignetting plus the lamp's own fall-off). No slow flicker band; banding is 0.2-1 % rms, removed per row by the
  estimator.
- The user's "equal exposure" claim (later bursts, aperture and shutter cycled together):
  - f/1.4 1/32000 vs f/4 1/4000 (3 stops each way): centre 2117 vs 2493, x 0.85.
  - f/2.8 1/16000 vs f/4 1/8000 (1 stop each way): 1260 vs 1324, x 0.95.
  - So the later block is close to equal, but not equal.
  - The short electronic speeds are not proportional: at f/4, 1/32000 to 1/8000 gives x 5.1 (nominal 4), and 1/8000
    to 1/4000 gives x 1.88 (nominal 2). At f/2.8, 1/32000 to 1/16000 gives x 2.38 (nominal 2). Nominal speeds below
    1/8000 are therefore not reliable for "equal exposure".
  - At one shutter speed (1/32000) the aperture ratios are f/1.4 / f/4 8.2, f/2 / f/4 4.2, f/2.8 / f/4 2.05
    (nominal 8, 4, 2, before the gain). But f/4 is only 259 DN there, and the image dark offset (about 11 DN at 6400
    electronic) makes these +-4 %.
- None of this blocks the a measurement: the estimator compares tiles at the same signal (m-matched), so equal
  exposure is not needed. It only needs overlapping signal ranges, which this set has.
- a depends on m (a at f/4: +2.8 % from m 1277 to m 2413). Compare only at matched m. Central-tile ratios across
  cells at different m are invalid (for example f/1.4 vs f/4 1/32000 reads 1.17).

### a ratio, m-matched tiles (G1 and G2; pairs of consecutive frames in a cell; pair bootstrap 95 % CI)
- Window 900-1150 DN, reference f/4 1/8000 (3 pairs, m 1052):
  - f/1.4 1/32000: 1.0832 [1.0822, 1.0852] (6 pairs, m 1026).
  - f/2 1/32000: 1.0372 [1.0364, 1.0387] (4 pairs, m 1012).
  - f/2.8 1/16000: 1.0091 [1.0075, 1.0113] (3 pairs, m 1048).
- Window 1700-2200 DN, reference f/4 1/4000 (3 pairs, m 2004): f/1.4 1/32000 1.0791 [1.0761, 1.0797] (6 pairs,
  m 1884).
- Prediction sqrt(b ratio): f/1.4 1.090, f/2 1.051, f/2.8 1.014.
- Session 3 (other field, other speeds): f/1.4 1.075, f/2 1.044-1.049, f/2.8 1.014.

### Verdict
- The set does give a at f/1.4: 1.079-1.083 (two signal windows), against 1.075 in session 3.
- Across sessions 3 and 5, a ratios run 0-1.4 % below sqrt(b ratio): f/1.4 1.075-1.083 vs 1.090; f/2 1.037-1.049 vs
  1.051; f/2.8 1.009-1.014 vs 1.014. In ln, the a step is 0.8-1.0 of the b-derived g.
- The f/2 kill window (1.035-1.066) holds in both sessions, at its lower edge here. The f/1.4 window (1.075-1.105)
  holds.
- Possible causes of the small shortfall (open):
  - The a(m) rise is in electrons, while the matching is in DN. Matching in DN puts f/1.4 tiles g times lower in
    electrons, which pulls its a down by about 0.35 % (derived from the +2.8 % per doubling slope).
  - The image b vs strip b factor (0.946 assumed) is about 0.15-0.3 % of a at m about 1000.
- The CIs (+-0.002) are frame noise only. The real uncertainty is the about 1 % spread between windows and sessions.
- For the pool: the a step per f-number is g^(0.8-1.0). A transfer by sqrt(strip b ratio) errs by at most about
  1.5 % at f/1.4. The exact-f key has no such error.

### Best subset here
- The later block, 8243-8277: f/1.4 1/32000 (10 frames), f/2 1/32000 (6), f/2.8 1/16000 (6), f/4 1/8000 (6), f/4
  1/4000 (7).
- The early frames 8237-8242 (f/2.8 and f/4 at 1/32000, 259-530 DN) are too dark to help.

### If reshooting (optional; the current set already answers the question)
- Keep ISO 6400, electronic, lossless, DPRAW Off, lens on the same lamp face.
- Use speeds of 1/8000 or slower where possible, and aim for 3000-6000 DN at the centre. Scaling from the measured
  means: f/1.4 1/16000 (about 4200 DN), f/2 1/8000 (about 4400), f/2.8 1/4000 (about 4900), f/4 1/2000 (about 4700).
  - Brightest raw code expected about 9000, so no clipping.
  - If f/1.4 at 1/16000 is not offered, 1/32000 at the current level (2100 DN) is fine.
- Order: f/1.4, f/4, f/1.4, f/4 ... in pairs (2 frames per visit), 6 frames per aperture, then the same for f/2 and
  f/2.8.
- Flatter field (helps f/1.4): one sheet of white printer paper flat between lens and lamp, touching the lens hood.
- Add 5 cap-on frames per aperture at the same settings (ISO 6400, electronic, lossless). They give the image-area b
  directly, so the 0.946 strip-to-image factor is no longer assumed.

## Session 6: lossless ISO 25600 comb and Dual Pixel RAW (R52_8278..8328, 51 frames)

Captured for the round-5 Gemini questions (brief 5, problems 3 and 4). Still on the camera card (read only). RF 50
f/1.4L, ISO 25600, lossless RAW (66-71 MB; DPRAW 144-147 MB), Single drive, 28-33 C. Prototypes
`2026-10-15-gemini5-shots.py` (per-frame dark statistics and comb peaks) and `2026-10-15-gemini5-dpraw.py` (pair photon
transfer). Outputs in `$MAGPIE_DATA/_scratch/gemini5-shots/`; derived data for Gemini in D10 of the package.

### Sets
- A, R52_8278..8293: cap-on, electronic, DPRAW Off, 1/250 s, f/1.4 x 8 and f/4 x 8 (blocks of 5, then alternating).
- B, R52_8294..8310: cap-on, mechanical, DPRAW Off, 1/250 s, f/1.4 x 8, f/4 x 8, f/4.5 x 1.
- C, R52_8311..8320: lit lamp, mechanical, DPRAW On, 1/8000 s, f/1.4 and f/4 alternating (5 each). f/1.4 is too bright
  and unflat (mean 10600 DN above black, image variance 3.4e6 DN^2): unusable for a. f/4 (m 1600-1700) is usable.
- D, R52_8321..8328: lit lamp (dimmer), mechanical, DPRAW On, f/1.4 1/6400 x 4 and f/4 1/800 x 4 (equal exposure; m
  about 1090-1240 DN).
- Missing in the first pass, added by the reshoot below: DPRAW Off lit cells and DPRAW On cap-on frames.

### Lossless 25600 comb and b ratio (sets A and B)
- Comb fundamental at f/1.4: 0.3329 cycles per code in every frame, electronic and mechanical. The same delta as at
  6400, 12800 and 51200.
- Image b ratio f/1.4 / f/4 (G1, G2 mean; frame bootstrap CI): electronic 1.1777 [1.1773, 1.1781], mechanical 1.1820
  [1.1816, 1.1825]. Strip: 1.174 / 1.175 (electronic), 1.182 / 1.186 (mechanical). C-RAW sessions read 1.179 at 25600.
- If b ratio = g^2 (pure gain), U = delta g / (g - 1) = 4.24 (electronic) and 4.15 (mechanical). Not an integer, and
  different by shutter mode. The "U = 4 or 5 set by ISO" reading is broken at 25600.
- Alternative (inferred): the gain is the same at every ISO, g = 4 / (4 - delta) (f/1.4 1.0909, g^2 1.190), and a
  share s of b is added after the gain: s = (1.190 - b ratio) / 0.190 = 2 % (12800 lossless), 4 % (25600
  mechanical), 6 % (25600 electronic), 21 % (51200). Both readings predict the same comb; they differ in a at 51200
  (U = 5: a ratio 1.071; fixed gain: 1.091). An a ratio on a lit flat at 51200 decides.
- Shutter mode at 25600 lossless: electronic / mechanical image b 1.663 (f/4), 1.657 (f/1.4). Image / strip b 0.894
  (mechanical), 0.866 (electronic).
- f/4.5 equals f/4 (16555 vs 16550 DN^2).
- f/4 base comb at 25600: peaks 0.245, 0.312, 0.490 (period about 4.08 and 2.04 codes); a digital factor near 2.04 is
  suggested (inferred).

### Dual Pixel RAW (sets C, D; lit, pair photon transfer, 128-px tiles, G1 and G2)
- Strip b, DPRAW On / Off (same session, mechanical): f/4 1.897, f/1.4 1.885. Confirms the ladder's x 1.88.
- Image b from the intercept of var vs m (lit tiles, m 700-2200): f/4 31900-33800, f/1.4 35500 DN^2, vs DPRAW Off
  cap-on 16550 / 19570: x 1.8-2.0 (extrapolated, about +-5 %).
- The aperture gain also acts on DPRAW frames: strip b ratio f/1.4 / f/4 1.174.
- a ratio f/1.4 / f/4 at matched m (D): 1.079 (m 1090-1110), 1.077 (m about 1560 vs 1690, C f/4 reference). The
  b-derived g is 1.087: ln ratio 0.88-0.90, the same shortfall as the non-DPRAW sessions 3 and 5 (0.8-1.0).
- Absolute a with DPRAW, f/4, 25600 mechanical: 71.5-72.1 (b from strip x 0.895) or 69.3-71.7 (slope), flat from m
  1100 to 2070 (+1.3 % per doubling with measured b; see the reshoot).
- First pass without a DPRAW Off reference (ladder or session-5 scaling) put DPRAW a at +5 to +13 %. Superseded by the
  reshoot below (+3-4 %).

### Reshoot: DPRAW Off lit cells and DPRAW On cap-on (R52_8329..8342; copied with sets A-D to the SSD folder `2026-October-15-aperture-ab-6`, 65 files, SHA-1 verified)
- Lamp about 2x dimmer than set D: DPRAW Off f/4 1/800 reads m about 540 (set D DPRAW On: 1090). The 1/250 cell
  (m about 1680) overlaps set C (DPRAW On f/4, m about 1660).
- DPRAW On cap-on f/4 (3 frames): image b 32414 vs DPRAW Off 16550: x 1.959. Strip x 1.901. Image / strip b 0.921 (On)
  vs 0.894 (Off).
- Pair photon transfer with b = measured image b (strip x 0.894 Off, x 0.921 On), m-matched tiles:
  - f/4, m 1656-1661: DPRAW On 71.38 (C, 978 tiles) vs Off 68.74 (830 tiles): x 1.038. Slope estimates 70.15 vs
    66.20: x 1.060.
  - f/1.4, m 578 vs 540: On 73.28 (109 tiles) vs Off 71.18 (953 tiles): x 1.030 (about x 1.025 after the a(m) rise).
  - A b error of 2 % moves a by 0.3-0.6 % here.
- a(m), f/4: Off 64.80 (m 540), 68.74 (1660): +3.7 % per doubling. On 70.63 (1109), 71.38 (1661): +1.3 % per doubling.
- f/1.4 / f/4 at m 540, DPRAW Off: 71.18 / 64.80 = 1.098, above g = 1.087 (b-derived) and 1.091 (comb, U = 4). With
  DPRAW On (set D, m about 1100): 1.078. The a shortfall seen in sessions 3 and 5 does not repeat here.

### ISO 51200 lit flat: U = 5 vs fixed gain (R52_8343..8349; SSD folder `2026-October-15-aperture-ab-6`, now 72 files, SHA-1 verified)
- Same lamp, RF 50, ISO 51200, mechanical, lossless (85-86 MB), DPRAW Off, Single. f/1.4 1/6400 (3 frames: 8343,
  8346, 8347) and f/4 1/800 (4: 8344, 8345, 8348, 8349), interleaved, equal exposure. Prototype
  `2026-10-15-gemini5-51200.py`; pairs 8346-8347 and 8343-8346 (f/1.4), 8344-8345 and 8348-8349 (f/4).
- No cap-on frames at 51200 mechanical, so image b = strip b x factor. Factor 0.894 (25600 mechanical), checked at
  0.85 and 0.95.
- Comb at f/1.4 (lit, G1 + G2 image codes): 0.3330-0.3331 in all 3 frames. delta unchanged.
- Strip b ratio f/1.4 / f/4: 1.1613 (79225 vs 68219 DN^2, frame medians, n 3 / 4; per-frame spread +-0.5 %). Session 1
  (electronic, lossless) read 1.145-1.153. With b ratio = g^2: g 1.0776, U 4.62.
- m-matched a ratio f/1.4 / f/4 (window 1042-1244 DN, m 1140 vs 1138, 448 vs 1602 tiles):
  - pooled G1 + G2: 1.0906 (factor 0.894), 1.0920 (0.85), 1.0884 (0.95).
  - per plane: G1 1.084, G2 1.099 (factor 0.894). The planes differ by 1.4 %; G1 a is about 4 % above G2 a in both
    cells (cause not checked).
  - window 873-1042 (m 952 vs 987, f/1.4 lower): 1.084.
- Predictions: U = 5 gives g 1.0714 and an a ratio <= 1.071 (less after the 0.8-1.0 ln shortfall). Fixed gain gives
  g 1.0909 and an a ratio about 1.091. sqrt(strip b ratio) is 1.0776.
- Verdict: fixed gain. The a ratio, 1.084-1.099 (pooled 1.091), is 2 % above the U = 5 value (about twice the 1 %
  method spread) and 1.2 % above sqrt(b ratio). The signal gain at f/1.4 is the same at 51200 as at 12800 (comb,
  U = 4). The weaker b ratio at high ISO comes from read variance that does not pass through the aperture gain: share
  s = (1.190 - b ratio) / 0.190 = 15 % (51200 mechanical), 19-24 % (51200 electronic, session 1). The source of
  that share is open.
- For bug 2: at 51200, transferring a across f by sqrt(strip b ratio) under-states the f/1.4 a by about 1.2 %. Use g
  from the comb (fixed per f-number), or the exact-f key.
- Not checked: image b at 51200 mechanical (no cap-on frames); G1 vs G2 a difference; f/2-f/2.8 at 51200.

### Verdict
- Lossless 25600: decisive. delta stays 0.333; the b ratio needs a non-integer U, so the integer-U model fails.
- DPRAW On, ISO 25600, mechanical: b x 1.96 (image) / x 1.90 (strip); a x 1.03-1.04 (pair method; up to x 1.06 by
  slope). Two summed reads explain about x 2 in b; a should not change if the photons are the same, so the +3-4 % in
  a is unexplained (a digital scale on the sum would also raise b by its square: x 2 x 1.077 = 2.15, not seen).
- The aperture gain acts with DPRAW on. The f/1.4 a step is 0.9 of g with DPRAW on (m 1100) and 1.1 of g with it off
  (m 540): the a step is not yet a stable number.
- Bug-2 pool key: DPRAW must be in the key for b (x 1.9-2.0) and also for a (x 1.03-1.04).
- U = 5 vs fixed gain at 51200: decided for fixed gain by the 51200 lit flat above (a ratio 1.091 vs 1.071).
- Scope (user, 2026-10-15): Dual Pixel RAW physics is dropped. What the project keeps: DPRAW frames have b x 1.9-2.0
  and a x 1.03-1.04, so DPRAW belongs in the noise pool key; b per frame from the Dark Strip already covers b.

## Series 1: exposure series, ISO 6400, f/4, mechanical (R52_8350..8400, 51 frames)

- Lossless, DPRAW Off, lit flat, 3 frames per speed. Pass A (8350-8361): 1/500-1/250. Pass B (8362-8400): 1/4000-1/250
  in third stops. The light was about 7.9x brighter in pass B (pass B / pass A at the common speeds 7.80-7.97).
- Prototype `notes/eagle/proto/2026-10-15-series1-linearity.py` (image b = strip b x 0.90; strip b 1157-1167 DN^2 in
  every frame). Outputs `$MAGPIE_DATA/_scratch/series1/series1_frames.csv`, `series1_tiles.csv`.
- Linearity of the mean (pass B, central half, 13 speeds, m 252-3472 DN):
  - Ratio per third stop: 1.219-1.245 at 1/4000-1/1600, 1.250-1.262 at 1/1250-1/250 (exact third 1.2599).
  - Against exact third-stop times, ln m vs ln t: gamma 0.948 (all), 0.988 (1/1000-1/250). The fast speeds give more
    exposure than nominal.
  - Model m = c (t + t0)^gamma (t0 = shutter offset): best gamma 1.010-1.015, t0 55-59 us, rms 0.38-0.40 %.
    gamma 1.000: t0 47 us, rms 0.55 %; gamma 1.042 (Gemini): rms 0.79 %, chi2 2227 vs 52 (dof 11).
  - So gamma 1.042 is refuted. gamma between 1.00 and 1.02 cannot be told apart from shutter timing errors with
    this series.
- a(m), pass B, all tiles (m 193-3488 DN): a 17.01 (m 237) to 17.82 (m 2857), +1.37 % per doubling, steady over
  the range. G1 is 1.5-3 % above G2.
  - Across exposure at a fixed tile: +1.40 % per doubling. Across tiles inside one pair: -1.04 % per doubling (the
    low-m tiles are the vignetted outer tiles, so location and m are mixed there).
  - Texture term (scene residue from a sub-pixel shift): coefficient -0.38 on tex x m, the wrong sign for scene
    residue. Scene residue is not the cause.
  - A superlinear response with gamma 1.020 would give +1.4 % per doubling, so a mild superlinearity is still
    consistent with both the mean and the a slope here. Gemini's +2.8 % basis came from session 5 (m 1277-2413).
- To separate gamma from the shutter: series 2 (proposed) at long mechanical times, where a 59 us offset is under
  0.4 %: ISO 6400, f/4, 1/60-1/4 s (or 1/125-1/8), dimmer light so that the longest time stays near 4000 DN, 3 frames
  per third stop. Kill superlinearity if the slope is 1.000 +- 0.003 there.

## Series 2: long exposures, ISO 6400, f/4, mechanical (R52_8401..8433, 33 frames)

- Lossless, DPRAW Off, lit flat dimmed by folded paper (some unevenness in the field, the same in every frame), 3
  frames per third stop, 1/4 s down to 1/40 s in that order (about 28 s in all). m 176-1867 DN, central half.
- Same prototype with `SERIES="8401 8433 8400" TAG=series2`; outputs `series2_frames.csv`, `series2_tiles.csv`.
- Strip b rises with exposure time: 1158-1162 DN^2 at 1/40, 1183-1191 at 1/4 (+2.6 %; subtracted per frame).
- Linearity against exact third-stop times (a 59 us shutter offset is under 0.25 % here):
  - Per-third ratios 1.249-1.275 (exact 1.2599).
  - gamma 1.0094 +- 0.0021 (fit), frame bootstrap 95 % [1.0059, 1.0133]; 1.0072 without 1/4 s.
  - Dark offset sensitivity: gamma moves 0.006 per 3 DN of image dark offset. At ISO 6400 mechanical the image dark
    level sits about 0.1 DN above the file black (session 1 cap-on: strip 2.9 DN below black, image 3.0 DN above the
    strip; another session, inferred to hold here), so the offset error is about +-1 DN, +-0.002 in gamma.
  - gamma 1.042 (Gemini): rms 1.32 % vs 0.46 % for the free fit. Refuted.
  - The kill rule (1.000 +- 0.003) is not met either: gamma is 1.006-1.013. Not separated from lamp drift: both series
    ran from the longest to the shortest time, and a lamp that dims by about 2 % over 28 s gives the same slope.
- a(m), all tiles: 16.77 (m 185) to 17.68 (m 1803), +1.58 % per doubling; at a fixed tile +1.61 %. Across tiles
  inside one pair +0.13 % (series 1: -1.04 %; the field differs). Texture term negative again (-0.43).
- What the two numbers say together (derived): for y = f(x) the a slope per doubling is about (s - 1) ln 2 plus a
  curvature term, s = d ln f / d ln x. gamma 1.009 gives +0.6 % per doubling; the measured +1.6 % needs gamma 1.023.
  So a response non-linearity explains at most about 40 % of the a rise, and less if part of gamma is lamp drift.
- Next: done as series 3-4 and the cap-on frames (next section).

## Series 3-4 and cap-on: lamp drift separated (R52_8434..8502, 69 frames)

- Same set-up as series 2, shot about 15 minutes later (lamp about 10 % dimmer). Series 3 (8434-8466): 1/40 -> 1/4 s;
  series 4 (8467-8496): 1/5 -> 1/40 s, straight after. Cap-on: 8497-8499 at 1/40 s, 8500-8502 at 1/4 s.
- Copied with series 1-2 to the SSD folder `2026-October-15-linearity` (R52_8350..8502, 153 files, checksums
  verified).
- Prototype `notes/eagle/proto/2026-10-15-series-joint.py` (needs the series2/3/4 frame tables of
  `2026-10-15-series1-linearity.py`); output `series_joint_frames.csv`.
- Dark offset of the image area (central half, cap-on): +0.55 DN at 1/40 s, -0.99 DN at 1/4 s (frame scatter about
  +-0.7 DN). Negligible: it moves gamma by 0.002.
- Joint fit ln(m - delta) = gamma ln t + c_block + drift x time, exact third-stop times:
  - Series 3 + 4 (up then down, so drift and gamma separate): gamma 1.0135 +- 0.0011 (linear drift), 1.0140 +-
    0.0047 (quadratic drift). Lamp drift +0.020 % per s (brightening, about 0.8 % over the block).
  - Series 2 alone cannot separate drift from gamma (0.97 +- 0.015 with a drift term).
  - Series 4 / series 3 at the same speed: 0.997-1.004 at 1/5-1/20 s; 1.012 and 1.021 at 1/30 and 1/40 s (the
    darkest frames, m about 200, and the end of the block).
- Verdict on linearity: the mean response is slightly superlinear, gamma about 1.013 over m 160-1650 DN, unless the
  mechanical shutter's slow times deviate from exact third stops by a matching 3 % over 1/40-1/4 s (not excluded by
  this design; an electronic-shutter sweep or a light-level sweep at fixed time would separate them). Gemini's 1.042
  is refuted; the kill rule (1.000 +- 0.003) is not met.
- a at a fixed tile: +1.72 % (series 3) and +1.92 % (series 4) per doubling. gamma 1.0135 predicts +0.93 %. So the
  response non-linearity explains about half of the a rise; the other half (about +0.8-1.0 % per doubling) has no
  identified cause. Texture term negative in all four series: not scene residue.
- For the noise model: over a 16x range of m, a changes by about 6-7 %. var = a m + b with one a per ISO is off by
  up to about 3 % at the ends of the range when a is fitted mid-range.

## Files

- Prototypes (PROTOTYPE, not runtime code), in `notes/eagle/proto/`:
  - `2026-10-15-aperture-ab-measure.py`: per-frame strip, image, tile and comb statistics.
  - `2026-10-15-aperture-ab-analyse.py`: cell ratio tables, bootstrap CIs, drift fit.
  - `2026-10-15-aperture-ab-drift.py`: revisits, XYX contrasts, settling, tile maps, C-RAW vs RAW.
  - `2026-10-15-aperture-ab-comb.py`: histogram comb spectra at ISO 51200.
- Outputs in `$MAGPIE_DATA/_scratch/aperture-ab/`: `exif.csv`, `quality.csv`, `dark.csv`, `merged.csv`,
  `analyse.txt`, `drift.txt`, `comb.txt`, `comb51200.csv`.
