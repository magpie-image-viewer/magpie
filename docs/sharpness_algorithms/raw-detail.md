# RAW Detail (`lum_r2post`, `lum_z2_log10`)

[Index](README.md) · code: `field/rawfeat_cpp.py` (C++), `field/rawfeat.py` (numpy reference, `posterior`), `field/rawgate.py` · version constant `GATE_V` = `g15`

> **Older figures.** The tables and agreement numbers on this page are from the 2026-10-17 pilot (2382 pairs, `merged11z`, the old set split). The recomputed 2026-10-18 figures (2453 pairs, `merged12b`) are in the summary tables of [README.md](README.md) and on the pages of the other readings; this page was not yet redone.

## Current role: retired (2026-10-18)

**Retired.** The analysis pass no longer computes or stores RAW Detail (`lum_*`, `raw_sums`, the Edge Gated Cross and its RAW Mask layer are gone from the runtime, and so is its Algorithms row); this page and the research code (`field/rawfeat.py`, `field/rawfeat_cpp.py`, `heatlib_box.detail_map`) stay as the record. Before that it was computed and stored per frame, but `merged.RAW = ()`: neither `lum_r2post` nor `lum_z2_log10` has a weight in `merged12`. Dropping it removes the largest source of *unsure* frames (24.1 % to 8.3 % on the 697-frame validation set). The text below describes the measurement and its use in `merged11z`.

## What it measures

Fine detail in the box, read from the RAW Bayer mosaic against the frame's own noise model (Frame Noise, `var = a * m + b`, no camera tables). Both readings use the cross spectrum of the two green planes, in which the noise is independent and cancels, so the signal power is measured with the noise taken out.

- **`lum_r2post`**: the posterior of the log10 ratio of fine-band signal power (0.15 to 0.25 cycles per pixel) to coarse-band power (0.05 to 0.10), shrunk toward a prior of -1.5 with a standard deviation of 0.5. It is corrected for Diffraction (`delta_r2`, [diffraction-correction.md](diffraction-correction.md)). A sharp frame has a high ratio.
- **`lum_z2_log10`**: the log10 of the fine-band detection statistic against the noise model, floored at 0.3. It asks "is there fine detail above the noise", not "how much compared with the outline". It is not diffraction corrected.

## Inputs and code

The Bayer window of the box (RAW Decode, Dark Strip, Frame Noise), cross-spectrum kernels in sharplib. Columns `lum_r2post` and `lum_z2_log10`. Both are inputs of the Fusion Score; both are also independent of the JPEG.

## Where it enters the score

`lum_r2post`: weight 1.1642, interaction 0.0836 times `Ln`, mean -0.7495, sd 0.3965. `lum_z2_log10`: weight 0.1397, interaction 0.2819 times `Ln`, mean 2.0480, sd 0.7762. So `lum_r2post` carries the larger share at low noise and `lum_z2_log10` takes over as the noise rises ([fusion-score.md](fusion-score.md)).

## Strengths and weaknesses

- **`lum_z2_log10` is the best single reading on field bursts** (77.2 % on set R) and at ISO 1600 to 5000 (83.6 %). At gap sizes of 1 to 2 log2 px on set R it reaches 86.7 %, the highest of the readings in the difficulty table of [fusion-score.md](fusion-score.md).
- **`lum_z2_log10` is mediocre on high-ISO stacks** (63.7 % on H) and on texture (60.9 %).
- **`lum_r2post` is anti-informative on stacks with outlines.** 40.6 % on C-full (below chance, with a confidence interval that excludes 50 %), 45.5 % on `outline-sky`, 51.8 % on `lines`, 50.0 % on `texture`. The refit design note calls the ratio area-diluted; the cause has not been tested further.
- **`lum_r2post` is useful only on field bursts** (72.9 % on R, and 81.2 % on `field-bird` pairs, which is few) and is at or near chance at ISO 6400 and above (51.6 %).
- **Both are noise-robust by construction** (cross-spectrum), yet neither separates the high-ISO stacks well.

## By set (`lum_r2post`)

| Set | Pairs / clusters | `lum_r2post` agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| H | 1088 / 6 | 48.3 [45.2, 51.6] | 69.0 [66.7, 72.4] | -20.3 [-24.9, -17.4] |
| C-full | 128 / 6 | 40.6 [31.7, 51.2] | 79.7 [73.1, 83.9] | -39.1 [-46.2, -28.0] |
| C-range | 67 / 9 | 71.6 [55.1, 80.9] | 98.0 [94.8, 100.0] | -25.4 [-40.0, -17.3] |
| C-sharp | 55 / 9 | 80.0 [68.6, 92.5] | 85.4 [78.0, 93.3] | -3.6 [-10.0, +0.0] |
| P-range (few) | 19 / 7 | 73.7 [38.5, 95.2] | 95.8 [83.3, 100.0] | -26.3 [-61.5, -4.8] |
| P-sharp (few) | 15 / 5 | 80.0 [66.7, 93.3] | 90.5 [81.0, 100.0] | -6.7 [-20.0, +0.0] |
| R | 759 / 37 | 72.9 [66.8, 79.2] | 74.8 [70.4, 79.4] | -2.9 [-7.0, +1.4] |
| C+P held out | 285 / 14 | 60.0 [50.0, 76.3] | 87.6 [82.9, 93.8] | -26.3 [-32.6, -14.4] |
| all sets | 2132 / 57 | 58.6 [54.1, 65.9] | 74.1 [71.1, 78.2] | -14.9 [-18.5, -10.0] |

## By ISO band (`lum_r2post`)

| ISO band | Pairs / clusters | `lum_r2post` agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| <1600 | 133 / 10 | 78.2 [70.2, 85.4] | 87.8 [82.7, 93.0] | -10.5 [-19.5, -2.6] |
| 1600-5000 | 496 / 27 | 74.6 [65.6, 83.2] | 80.1 [74.6, 85.3] | -6.7 [-17.1, +2.3] |
| >=6400 | 1503 / 27 | 51.6 [48.5, 57.2] | 69.6 [67.2, 72.7] | -18.0 [-21.3, -13.7] |
| >=6400 without H | 415 / 21 | 60.2 [53.3, 68.5] | 71.1 [64.8, 77.0] | -12.0 [-18.4, -4.5] |

## By content type (`lum_r2post`, agent tags)

| Content tag (agent tag) | Pairs / clusters | `lum_r2post` agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| lines | 257 / 13 | 51.8 [43.8, 60.4] | 79.5 [76.1, 86.0] | -26.5 [-35.1, -19.2] |
| outline-sky | 112 / 6 | 45.5 [34.3, 58.3] | 80.4 [72.6, 86.2] | -34.8 [-42.3, -23.0] |
| texture | 472 / 13 | 50.0 [46.4, 56.1] | 68.3 [63.3, 74.3] | -18.2 [-20.9, -14.4] |
| flat-lowcontrast | 155 / 4 | 54.2 [44.6, 62.2] | 68.4 [66.2, 70.4] | -14.2 [-21.5, -7.7] |
| bird-twigs | 78 / 13 | 60.3 [46.1, 83.3] | 87.4 [81.6, 92.9] | -25.6 [-39.0, -3.8] |
| busy-depth | 277 / 4 | 46.6 [40.3, 52.0] | 66.8 [59.8, 74.9] | -20.2 [-29.0, -10.6] |
| feathers (few) | 6 / 1 | 66.7 [66.7, 66.7] | 100.0 [100.0, 100.0] | -33.3 [-33.3, -33.3] |
| field-animal | 759 / 37 | 72.9 [66.8, 79.2] | 74.8 [70.4, 79.4] | -2.9 [-7.0, +1.4] |
| field-bird (few) | 16 / 4 | 81.2 [50.0, 100.0] | 100.0 [100.0, 100.0] | -18.8 [-50.0, +0.0] |

## By set (`lum_z2_log10`)

| Set | Pairs / clusters | `lum_z2_log10` agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| H | 1035 / 6 | 63.7 [58.8, 68.6] | 69.0 [66.7, 72.4] | -4.7 [-9.8, -0.2] |
| C-full | 127 / 6 | 80.3 [71.6, 87.4] | 79.7 [73.1, 83.9] | +0.8 [-4.0, +6.1] |
| C-range | 67 / 9 | 92.5 [78.4, 100.0] | 98.0 [94.8, 100.0] | -4.5 [-14.3, +0.0] |
| C-sharp | 55 / 9 | 80.0 [68.9, 95.6] | 85.4 [78.0, 93.3] | -3.6 [-6.5, +0.0] |
| P-range (few) | 19 / 7 | 89.5 [76.5, 100.0] | 95.8 [83.3, 100.0] | -10.5 [-23.5, +0.0] |
| P-sharp (few) | 15 / 5 | 80.0 [66.7, 93.3] | 90.5 [81.0, 100.0] | -6.7 [-20.0, +0.0] |
| R | 758 / 37 | 77.2 [72.5, 82.5] | 74.8 [70.4, 79.4] | +1.3 [-1.6, +4.7] |
| C+P held out | 284 / 14 | 83.8 [78.0, 92.2] | 87.6 [82.9, 93.8] | -2.5 [-8.2, +0.5] |
| all sets | 2077 / 57 | 71.4 [67.0, 77.2] | 74.1 [71.1, 78.2] | -2.2 [-5.1, +0.9] |

## By ISO band (`lum_z2_log10`)

| ISO band | Pairs / clusters | `lum_z2_log10` agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| <1600 | 133 / 10 | 86.5 [79.3, 93.2] | 87.8 [82.7, 93.0] | -2.3 [-5.8, +0.7] |
| 1600-5000 | 495 / 27 | 83.6 [78.1, 89.3] | 80.1 [74.6, 85.3] | +2.4 [-0.3, +4.7] |
| >=6400 | 1449 / 27 | 65.8 [61.6, 70.6] | 69.6 [67.2, 72.7] | -3.8 [-7.6, +0.1] |
| >=6400 without H | 414 / 21 | 71.0 [65.2, 77.4] | 71.1 [64.8, 77.0] | -1.4 [-6.8, +4.6] |

## By content type (`lum_z2_log10`, agent tags)

| Content tag (agent tag) | Pairs / clusters | `lum_z2_log10` agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| lines | 239 / 13 | 70.3 [63.7, 80.6] | 79.5 [76.1, 86.0] | -7.9 [-12.9, -1.9] |
| outline-sky | 111 / 6 | 79.3 [70.6, 85.7] | 80.4 [72.6, 86.2] | -0.9 [-4.0, +4.8] |
| texture | 445 / 13 | 60.9 [53.3, 70.5] | 68.3 [63.3, 74.3] | -6.5 [-12.6, +0.6] |
| flat-lowcontrast | 152 / 4 | 64.5 [57.8, 73.7] | 68.4 [66.2, 70.4] | -4.6 [-13.6, +5.1] |
| bird-twigs | 78 / 13 | 83.3 [65.2, 93.5] | 87.4 [81.6, 92.9] | -2.6 [-18.9, +5.5] |
| busy-depth | 272 / 4 | 68.0 [64.5, 72.5] | 66.8 [59.8, 74.9] | +0.7 [-6.3, +8.5] |
| feathers (few) | 6 / 1 | 100.0 [100.0, 100.0] | 100.0 [100.0, 100.0] | +0.0 [+0.0, +0.0] |
| field-animal | 758 / 37 | 77.2 [72.5, 82.5] | 74.8 [70.4, 79.4] | +1.3 [-1.6, +4.7] |
| field-bird (few) | 16 / 4 | 100.0 [100.0, 100.0] | 100.0 [100.0, 100.0] | +0.0 [+0.0, +0.0] |

## Evidence

Owner pair picks; protocol in [README.md](README.md). The `field-bird` tag has 22 pairs and the feathers tag 12: hints only. Tags are agent tags. Spectral readings on the RAW were studied in [../../notes/2026-10-12-raw-signal-for-algos.md](../../notes/2026-10-12-raw-signal-for-algos.md) and [../../notes/2026-10-06-rawnoise-v3.md](../../notes/2026-10-06-rawnoise-v3.md).

## Open questions and history

Dropping `lum_r2post` from the logit with no refit is the largest single no-fit gain of the pilot (+9.2 [+2.8, +13.9] overall, H +20.0, C-full +14.8) but costs 2.3 points on field set R (CI [-4.2, -0.3]) and 1.5 below ISO 1600; the refit pilot gives it a weight near zero (-0.05) once the burst terms are in. Open: replace the ratio with one that is not diluted by smooth area, or keep it only for field bursts. History: both features entered the RAW-only score of 2026-10-11 (see [../../notes/2026-10-11-rawonly-high-noise.md](../../notes/2026-10-11-rawonly-high-noise.md)); their standardisation constants come from the retired 854 set.
