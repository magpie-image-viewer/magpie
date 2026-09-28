# Raw Defocus spike (negative result)

Question: can a coarse defocus measure on the Wiener-denoised RAW separate foreground from background better than the JPEG Defocus Map (`sharp_defocus_map_u8`, `field/defocus.py`)? The user's complaint about the JPEG map was that it seems to measure hairs, not defocus.

Verdict: no. On the labelled foreground/background proxy the raw measure is clearly worse than the JPEG map, also at equal spatial resolution and with textureless cells removed from both. It is not wired into the viewer and no algorithm-map entry was added.

## What the JPEG map measures on fur, eye and plumage

Per pyramid level it takes the finest level whose range ratio S lies in [0.3, 2.2]. On fur and feathers the finest valid level is the hair or JPEG-detail scale, so the value follows texture scale, not blur scale. Measured on a cat frame (ISO 12800): the map is speckled, 12 to 15 percent of neighbouring cells differ by more than a factor of two, and textureless regions (chest, wall) are either unmeasured or read a large sigma. Overlay sheets are in scratch (`<scratch>/defocus-raw/cat_*.jpg`, `sheet_gdrive.jpg`), not in the repository.

## The raw measure (prototype)

C++ in r52-sharplib (`sharp_defocus_raw_map`, throwaway prototype, branch `defocus-raw`): Wiener-denoised grey mosaic, 2x2 bin and square-root variance stabilisation, two box-filter Gaussian approximations (s1 = 6, s2 = 18 input px), per-cell gradient energies pooled over 3x3 cells, noise taken as a low quantile of the cell energies, blur from the energy ratio with model E ~ (b^2 + s^2)^(-pexp/2), confidence from the signal to noise of the wide-scale energy. Default pexp is 2, pool 1, cell 32 px. A Python wrapper (`field/defocus_raw.py`) is off by default and unused.

## Protocol

- Frames: 719 frames of 72 bursts with a YOLO mask of confidence 0.5 or more. Labels are proxies: mask core = subject, outside the dilated mask = background. They are not human ratings.
- AUC pooled over cells with weight 1/n per frame and region. ISO bands under 1600, 1600 to 5000, 6400 and up. Paired burst-bootstrap 95 percent CIs (B = 100) on the burst-stratified subset of every third frame per burst (247 frames in common, 68 bursts).
- Cells of 32 px (guard one cell). JPEG map pooled to the same cells by the median with missing cells counted as blurred. Raw cells below confidence 0.3 are counted as blurred unless stated.
- Region-pool fill: low-confidence cells take a confidence-weighted average of confident neighbours with similar cell luminance.

## Results

Full set, JPEG map at native 4 px cells (reproduces the earlier 0.7653): pooled 0.7634, under 1600 0.7929, 1600 to 5000 0.7596, 6400 and up 0.7528. Raw default, 32 px: pooled 0.6563.

Subset of 247 frames, pooled AUC (bands: under 1600 / 1600 to 5000 / 6400 and up), difference against the JPEG map at 32 px:

| Variant | AUC | Diff vs JPEG 32 px [95 % CI] |
|---|---|---|
| JPEG map pooled to 32 px | 0.7747 (0.8016 / 0.7578 / 0.7836) | |
| Raw s1=6, s2=30, 32 px | 0.6504 (0.6795 / 0.6386 / 0.6483) | -0.123 [-0.153, -0.088] |
| JPEG, raw-confident cells only | 0.7591 | -0.015 [-0.023, -0.008] |
| Raw s1=6, s2=30, raw-confident cells only | 0.5689 | -0.203 [-0.249, -0.159] |
| JPEG pooled to 64 px | 0.7846 | +0.009 [+0.005, +0.013] |
| Raw s1=6, s2=30, 64 px | 0.7137 | -0.060 [-0.088, -0.030] (the base here is the 32 px JPEG map; raw minus JPEG at 64 px is about -0.071, CI not computed) |

Other checks (270-frame subset, JPEG 32 px = 0.7878): raw default 0.6529, raw s1=6/s2=30 0.6652; fill lowers raw to 0.6303 and the JPEG map to 0.7551. Screening on 247 frames (JPEG native = 0.7513): pool 3 gives 0.6965, cell 64 px 0.7038, pexp 1 0.6635, pool 0 0.5835, skipping instead of counting low-confidence cells 0.5764.

Findings:

- Resolution does not explain the gap: pooling the JPEG map to 32 px raises it (0.7747), the raw map stays far behind at every scale.
- Textureless subject cells do not explain the gap: removing them from both maps widens the difference.
- Region-pool fill does not help either map.
- Within a burst (per-frame AUC, raw minus JPEG at the same cells): raw wins 9 of 72 bursts at 32 px (21.5 percent of frames, mean -0.109), 7 of 72 on raw-confident cells (16.3 percent, mean -0.169), 18 of 68 at 64 px (30.8 percent, mean -0.061).
- More spatial pooling and a wider scale pair help the raw map but never close the gap.

Not done because of the loss: the raw floor calibration per lens and f-number (no raw floor exists, so no depth classes were evaluated; the near/far thresholds in the wrapper are unvalidated placeholders) and fur/feather close-up overlays beyond the cat frames. The proxy labels favour any map that follows subject texture; a test with human focus-band ratings on fur close-ups could still be worth doing before dropping the idea for good.

## Cost per frame (1238 px crop, 4 frames)

RAW decode 50 to 66 ms, Wiener denoise 39 to 41 ms, raw map 5.6 to 5.8 ms.

## Where the code is

Branch `defocus-raw` in r52 (`field/defocus_raw.py`, this note) and r52-sharplib (`include/sharp.h`, `src/defocus_raw.cpp`, `CMakeLists.txt`). Evaluation scripts were throwaway and live in scratch. Recommendation: do not merge the sharplib export unless a later spike needs it.
