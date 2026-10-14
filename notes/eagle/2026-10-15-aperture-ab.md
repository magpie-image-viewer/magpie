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

## Data and protocol

- Folder `2026-October-15-aperture-ab` (card copy, read only), 395 CR3, R52_6885..7279, one R5 Mark II body.
- Cells (all 1/125 s at mechanical, 1/160 s at electronic; Peripheral Illumination Correction ON in every frame;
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
- Peripheral Illumination Correction was ON in every frame. Capture: one cap-on pair (f/1.4, f/4) at 12800 with lens
  corrections off. If the ratio changes, the gain is tied to that menu setting, and the pool key needs it.
- Focal length and exit pupil: both lenses are 50 mm. One cap-on f/2.8 vs f/4 or f/5.6 pair on a zoom or tele lens
  (for example the 70-200 at 70 and 200 mm, with and without the 2x) tests whether the gain follows the f-number only.
  Mind: with a teleconverter the camera records the effective f-number.
- Other bodies (R1, R5): not tested.
- EFC: not shot.

## Files

- Prototypes (PROTOTYPE, not runtime code), in `notes/eagle/proto/`:
  - `2026-10-15-aperture-ab-measure.py`: per-frame strip, image, tile and comb statistics.
  - `2026-10-15-aperture-ab-analyse.py`: cell ratio tables, bootstrap CIs, drift fit.
  - `2026-10-15-aperture-ab-drift.py`: revisits, XYX contrasts, settling, tile maps, C-RAW vs RAW.
  - `2026-10-15-aperture-ab-comb.py`: histogram comb spectra at ISO 51200.
- Outputs in `$MAGPIE_DATA/_scratch/aperture-ab/`: `exif.csv`, `quality.csv`, `dark.csv`, `merged.csv`,
  `analyse.txt`, `drift.txt`, `comb.txt`, `comb51200.csv`.
