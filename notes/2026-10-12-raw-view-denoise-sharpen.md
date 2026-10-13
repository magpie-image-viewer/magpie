# RAW view: light denoise and sharpening pass (eagle, 2026-10-12)

Research and prototype only. No runtime code changed. Scratch: `magpie-data/_scratch/eagle-viewpass/`.
Prototype: `notes/eagle/proto/2026-10-12-viewpass.py` (numpy, with a synthetic test) and
`notes/eagle/proto/2026-10-12-viewpass-bench.cpp` (C++17 timing model).

## Recommendation

Add a second phase to the crxfast RAW-view render. It runs on the finished RGB8 frame, after the tone LUT and before the
JPEG encode. It works in JPEG YCbCr (BT.601, full range):

1. **Chroma NR: a fast guided filter.** Filter Cb and Cr with Y as the guide (He and Sun 2015, arXiv:1505.00996).
   - Compute the box statistics and the coefficients a, b on the quarter grid (2 x 2 means of the half-resolution
     planes).
   - Upsample a and b bilinearly and apply q = A * Y_half + B at half resolution. This is the resolution that a 4:2:0
     JPEG keeps.
   - Box radius `c_r` = 1 quarter px when s < 5 and 2 when s >= 5. Regulariser eps = (3 s)^2.
2. **Very light luma NR (optional).** Use a self-guided filter of Y with radius 1 and eps = s^2, blended at
   w = 0.25. It is on only when s >= 3 and off below.
3. **Cored unsharp mask on Y.** Gaussian sigma 0.8 px (5 taps), amount 0.5. The detail band d is cored as
   d' = d^3 / (d^2 + (2 s)^2).

The noise scale s comes from the frame. It is the robust high-pass luma noise in 8-bit units:
`estimate_noise_scale`, which takes the MAD of Y minus the mean of its 4 neighbours at distance 2, on every 8th row.
s is not read from a body table.

Pruned mode gets chroma NR only, with no luma NR and no USM. The pruned decode has no high band, so s cannot be
measured there. Pruned mode uses the fallback s = 1.8 (ISO/400)^0.53, which is fitted on the R5 Mark II.

Parameters by band (R5 Mark II, current tone LUT; the measured s is given in brackets):

| ISO band | s (8-bit) | chroma | luma NR | USM |
|---|---|---|---|---|
| <= 1250 | < 3 (400: 1.8) | fast GF r 1, eps (3s)^2 | off | sigma 0.8, amount 0.5, core 2s |
| 1600-3200 | 3-5 (2000: 3.8) | fast GF r 1 | w 0.25, eps s^2 | same |
| >= 4000 | >= 5 (3200: 5.3, 6400: 7.4, 8000: 8.8, 12800: 11.5) | fast GF r 2 | w 0.25 | same |

## Why this design

- **Gamma space.** In the output gamma, shot noise is nearly flat over the mid tones: sigma_lin ~ sqrt(x), and the
  slope of x^(1/2.4) goes as x^-0.58. One s per frame is therefore a fair noise model, and the thresholds mean the
  same thing in every tone. This is derived, not measured per tone.
- **Two phases rather than a fused render.** The chroma filter needs about 24 halo rows. Fusing it into the 32-row
  render bands would recompute those mosaic rows, which is the failure of the fused render + encode in the perf note.
  A second phase reads its halo rows from the already-rendered frame.
- **Chroma at half resolution is free in quality.** The JPEG is 4:2:0. The chroma noise of the Malvar-He-Cutler
  demosaic is low-frequency, with blotches of 3-5 px.
- **Guided rather than a plain blur.** Where Y has an edge, a = cov/var lets the chroma follow that edge, so colour
  does not bleed across a luma edge. Isoluminant colour edges are softened. 4:2:0 already does that.
- **The USM cannot create a band that is not there.** Its linear part is H(f) = 1 + A(1 - exp(-2 pi^2 sigma^2 f^2)).
  The gain rises with f, so it multiplies an in-focus frame's high band more than a soft frame's, and the sharp/soft
  contrast widens.
- **Coring.** Coring stops the USM from amplifying noise-level texture. It only reduces the boost and never
  attenuates detail.

## Results

Testset frames: f100 ISO 400, 2000, 3200, 6400, 8000; f300 ISO 12800. Whole frame, final parameters.

Noise is the median detrended std on the flattest 32 px tiles of the RAW-now render (about 1000-1300 tiles per
frame), in 8-bit units. C is the rms of Cb and Cr. D is the gradient energy above noise on the 2 % most detailed
64 px tiles.

| ISO | mode | Y now -> pass | C now -> pass | D gain | q92 MB now -> pass | camera JPEG MB, Y / C |
|---|---|---|---|---|---|---|
| 400 | full | 1.90 -> 2.06 | 1.62 -> 0.25 | 1.07x | 6.50 -> 6.31 (-2.9 %) | 3.76, 1.87 / 0.42 |
| 2000 | full | 3.87 -> 3.71 | 3.87 -> 0.49 | 1.17x | 11.11 -> 9.53 (-14.2 %) | 4.67, 2.21 / 0.49 |
| 3200 | full | 5.12 -> 4.88 | 4.63 -> 0.29 | 1.15x | 14.39 -> 11.80 (-18.0 %) | 4.95, 2.88 / 0.45 |
| 6400 | full | 7.02 -> 6.63 | 7.03 -> 0.39 | 1.15x | 18.16 -> 14.37 (-20.9 %) | 6.49, 4.35 / 0.73 |
| 8000 | full | 8.44 -> 8.00 | 9.33 -> 0.49 | 1.12x | 20.41 -> 15.72 (-23.0 %) | 6.50, 4.37 / 0.79 |
| 12800 | full | 10.33 -> 9.71 | 10.82 -> 0.54 | 1.08x | 24.55 -> 18.93 (-22.9 %) | 8.22, 5.88 / 0.67 |
| 400 | pruned | 0.85 -> 0.87 | 1.03 -> 0.25 | 1.00x | 3.53 -> 3.04 (-13.7 %) | |
| 2000 | pruned | 1.75 -> 1.76 | 2.45 -> 0.48 | 1.00x | 6.04 -> 5.09 (-15.7 %) | |
| 3200 | pruned | 2.24 -> 2.24 | 2.94 -> 0.29 | 1.00x | 7.67 -> 6.17 (-19.6 %) | |
| 6400 | pruned | 3.08 -> 3.09 | 4.33 -> 0.38 | 0.99x | 9.89 -> 7.89 (-20.2 %) | |
| 8000 | pruned | 3.69 -> 3.70 | 5.78 -> 0.48 | 0.99x | 11.38 -> 8.99 (-21.0 %) | |
| 12800 | pruned | 4.32 -> 4.33 | 6.61 -> 0.52 | 1.00x | 13.91 -> 10.90 (-21.7 %) | |

- **Chroma noise** falls 6-20x, to the level of the camera JPEG (0.25-0.54 against 0.42-0.79).
  - Mean chroma is kept: on 64 px tiles of a 12800 frame the change is median -0.01, p1/p99 +-0.6 levels, also in
    the shadows.
  - Deep shadows look greyer because the coloured speckle is gone, not because the colour mean moved.
- **Luma noise** changes by +8 % at ISO 400 (USM, no luma NR) and by -4 to -6 % from ISO 2000. The camera JPEG is
  still 1.7-2x cleaner in luma. That gap is deliberate: closing it means erasing texture near noise level.
- **Size.** Most of the size saving comes from the chroma. Full-decode files are still 2.0-2.4x the camera JPEG at
  ISO >= 2000. A lower RAW-view JPEG quality is the remaining size lever (not measured here).
- **Variants on the 1024-row stripes** (`sweep.py`, `sweep2.py`):
  - The fast guided filter (quarter-grid r 1) matches the half-resolution r 3 filter in chroma noise (0.25-1.24
    against 0.23-1.04).
  - It differs from the half-resolution filter by only 0.3-0.5 levels rms at the 2 % strongest luma edges.
  - Without coring (t = 0), luma noise rises by about 30 %, so coring is required.
  - Luma NR at w 0.5 removes 20 % of the luma noise. It was rejected as more than "very light".

### Synthetic edges and texture (prototype `__main__`, checked numerically)

The test image is a slanted grey edge 60 -> 180, with Gaussian blur sigma and correlated noise s. The 10-90 % width
in px is measured before -> after, 4 seeds:

- s 1:
  - sigma 0.7: 1.82 -> 1.48
  - sigma 1.4: 3.60 -> 3.41
  - sigma 3.0: 7.68 -> 7.65
  - width ratio sigma 1.4 / sigma 0.7: 1.98 -> 2.30
- s 3: width ratio 1.99 -> 2.32.
- s 6:
  - sigma 0.7: 1.79 -> 1.61
  - sigma 1.4: 3.59 -> 3.56
  - width ratio 2.01 -> 2.21
- Overshoot stays at or below 0.013 of the step, so there is no visible halo.

The pass narrows sharp edges much more than soft ones. A slightly missed edge never comes near the in-focus width.

Fine texture: a sinusoid of amplitude 3 levels, measured as the amplitude kept.

- At s 1 it is 1.00-1.13 for f 0.05-0.3 cyc/px.
- At s 3 it is 1.00.
- At s 6 it is 0.99 / 0.97 / 0.93 / 0.92 at f 0.05 / 0.1 / 0.2 / 0.3.

The only loss comes from the luma NR, on texture at half the noise amplitude.

### In-focus versus near miss (real frames, full decode)

Set A is park30sep bursts 23, 34 and 45, the AF-pulsing and near-miss bursts the user named. The burst numbers are
from the scratch frames table `rawnoise/base/af/park30sep/frames.csv`; that this table numbers bursts the same way
as the viewer is assumed, not checked. These frames have no user grades. Frames are ranked by D, an automatic proxy.

Set B is 10 sharp vs slight pairs graded by the user (**human** labels, ratings scratch copy 2026-10-07). The pairs
are adjacent frames of one burst, ISO 320-12800.

D is the gradient energy in the AF box minus the noise term from flat tiles of the same region.

- **b45 (ISO 3200, 3 frames, D/N 4.3):** max/min spread 2.49 -> 2.57, rank kept. The softest frame after the pass,
  D 46.5, is far below the sharpest before it, D 109.
- **b23 (ISO 10000, 5 frames, D/N 1.0):** Spearman rho 1.00, spread 1.180 -> 1.168.
- **b34 (ISO 12800, 25 frames, D/N 0.35):** rho 0.990, spread 1.428 -> 1.401. The softest frame after the pass,
  D 44.8, stays below the sharpest before it, D 55.8.
- **Set B:** the change of the sharp/slight D ratio has median x1.007 (range 0.954-1.052). The median gain is 1.128
  on sharp frames and 1.133 on slight ones.
  - The ratio widens on every pair with D/N >= 1.5: ISO 320, 400, 1600 and the ISO 3200 pair.
  - The largest compression is 1.028 -> 1.007, on a pair with D/N 0.19.
  - Caveat: box D agrees with the user's label on only 6 of 10 pairs. D is a weak focus proxy, and at D/N < 1 its
    change is within the error of the noise-term subtraction, because the pass itself lowers N by 7-15 %.
- **Reading:** where the box holds detail above noise, the pass widens the in-focus vs near-miss contrast, as the
  synthetic test predicts. Where the box is noise-dominated, the proxy cannot resolve a 1-3 % change either way.
  The visual check is the deciding test.

### Crops (100 %, PNG; columns: camera JPEG | RAW now | RAW + pass)

- `magpie-data/_scratch/eagle-viewpass/crops/testset_<frame>_ISO<iso>.png`: three rows. Row 1 is the full decode at
  the most detailed tile, row 2 is pruned, row 3 is a flat area at full decode.
- `magpie-data/_scratch/eagle-viewpass/crops/b23_*.png`, `b34_*.png`, `b45_*.png`: the sharpest (top) and softest
  (bottom) frame of each burst by D.
- `magpie-data/_scratch/eagle-viewpass/crops/iso<band>_<k>_<sharp>_vs_<slight>.png`: user-graded pairs, sharp on top.
- `crops_v1/` holds the same crops for the earlier half-resolution chroma variant, for comparison.

## C++ cost

Timing model: `notes/eagle/proto/2026-10-12-viewpass-bench.cpp`, full 8192 x 5464, Zen 5, 16 logical CPUs. It runs as
a second phase in tasks of 64 rows x 512 columns; tiles keep the working set in L2/L3. Full-width bands were 4x slower,
because they are memory-bound.

- **As written** (plain loops, not tuned, median of 11, the machine was not quiet):
  - chroma + USM: 46-67 ms at 16 threads, 54 ms at 8, 238 ms on one thread;
  - with luma NR: 72-81 ms;
  - with the half-resolution guided filter instead of the fast one: 88-92 ms.
- **Where the time goes** (perf, one thread): per-pixel clamps and index arithmetic, the interleaved RGB8 reads and
  writes, and the output colour conversion. The box filters themselves are under 10 %.
- **Estimate for a tuned version** (no per-pixel clamps, SIMD RGB de-interleave, chroma statistics shared between Cb
  and Cr, as the bench already does):
  - about 55-60 flop/px, roughly the render's own work. The render takes 18 ms, so chroma + USM should take about
    12-20 ms;
  - luma NR adds about 6-10 ms;
  - this is an estimate from the operation count and the measured render, not a measurement.
- **To fit +20 ms:**
  1. Emit Y (full resolution) and Cb, Cr (half resolution, already computed) straight to libjpeg-turbo's raw-data
     input (`jpeg_write_raw_data`, 4:2:0). This drops the pass's YCbCr -> RGB step and the encoder's RGB -> YCbCr
     and chroma downsample. Expected about -3 to -6 ms, and the restart-segment encoder can keep one MCU row
     (16 rows) per task.
  2. Ship luma NR off at first, if the tuned pass misses the budget. Without it, luma noise is +5-8 % above RAW now,
     and files are about 5 % larger than with it.

## Risks

- **Sharpening bias in viewing.** USM makes every frame look crisper. The in-focus vs near-miss contrast widens in
  the synthetic test and in the detailed boxes, but a user who compares the RAW view with memories of RAW-now renders
  may move the threshold.
  - Test: a blind A/B pick on near-miss pairs, with and without the pass, scored against the user's labels.
  - Kill criterion: if the user's slight-vs-sharp accuracy with the pass is lower than without it on 30 or more
    pairs, turn the USM off (amount 0) and keep the chroma NR.
- **The noise estimate fails on frames that are mostly fine texture** (foliage filling the frame). s reads high, the
  coring and luma NR get stronger, and texture is softened slightly.
  - Mitigation: a cap of s at 1.3x the ISO fallback.
  - The pruned mode depends on the ISO fallback, which is fitted on the R5 Mark II only (6 frames). Other bodies
    (R1 has about 0.55x the R5 Mark II noise slope) get a stronger chroma NR than needed. This is harmless for chroma.
- **Isoluminant colour detail** (red eye-ring on a mid-grey feather, coloured fringes) is softened over about 4-8 px,
  more than 4:2:0 alone does. The guided filter keeps colour edges that coincide with luma edges.
- **Deep shadows look less colourful** after the pass. The colour mean is unchanged (checked); the RAW-now render has a
  blue cast in shadows (Cb +6 against the camera JPEG), which is a colour and tone item, not part of the pass.
- **Not measured:** other bodies, Windows/MSVC builds, a real C++ implementation (the timing is a model), JPEG
  quality below q92, and the visual verdict of the user.

## Files

- `notes/eagle/proto/2026-10-12-viewpass.py`: the pass (`view_pass`, `params_for`, `estimate_noise_scale`,
  `s_from_iso`, `guided_filter_fast`) and the synthetic test (`python <file>`).
- `notes/eagle/proto/2026-10-12-viewpass-bench.cpp`: the C++ timing model (`VPMODE=fast|fastl|half`, `VPBAND`,
  `VPTILE`).
- Scratch (`magpie-data/_scratch/eagle-viewpass/`):
  - `probe_s.py`: the noise-scale probe;
  - `sweep.py` and `sweep2.py`: the parameter and filter-variant stripes;
  - `testsets.py`, giving `testsets.txt`;
  - `pairs.py`, giving `rows.csv` and `crops/`;
  - `*_v1.*`: the half-resolution chroma variant.
