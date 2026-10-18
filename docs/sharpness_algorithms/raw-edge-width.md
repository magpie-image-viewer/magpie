# RAW Edge Width (`x_E`)

[Index](README.md) · code: `field/rawedge.py` (`read`, `read_numpy`, `solve`), sharplib export `sharp_raw_mosaic_edge_width`; columns `raw_ew_x`, `raw_ew_s`, `raw_ew_se`, `raw_ew_state` · version constant `GATE_V` = `g15`

> **Older figures.** The tables and agreement numbers on this page are from the 2026-10-17 pilot (2382 pairs, `merged11z`, the old set split). The recomputed 2026-10-18 figures (2453 pairs, `merged12b`) are in the summary tables of [README.md](README.md) and on the pages of the other readings; this page was not yet redone.

## What it measures

The width of the edges in the box, read from the RAW mosaic. The two green planes (G1 and G2) see the same edge; the product of their gradients, `G1 x G2`, has the noise cancel the same way it does for the cross spectra, and its energy across an edge gives the edge width. A narrow edge is a sharp frame. The reading is an empirical-Bayes posterior: a noisy or sparse measurement is pulled toward the prior (mean 0.365, spread 0.609, fitted on the retired 854 set), so a frame with few edge pixels returns something near the prior, not a wild number. The result has one of four states: *edge*, *texture*, *none* or *lowsnr*.

## Inputs and code

The Bayer window of the box, an edge mask, cross-energy maps (`field/rawedge.py`). Column `x_E` (the posterior mean).

## Where it enters the score

The lightest of the five inputs: weight 0.0655, interaction 0.0272 times `Ln`, mean -0.3621, sd 0.5552 ([fusion-score.md](fusion-score.md)). In the refit pilot its weight turns negative once the burst terms are in (-0.55 standardised, with +0.37 times `Ln`), which means that it mostly adds a noise correction to the other readings.

## Strengths and weaknesses

- **Strong on outlines against sky** (93.8 %) and on card stacks C-full (91.4 %), where it equals the box readings.
- **Strong on bird with twigs** (85.9 %) and good below ISO 1600 (84.0 %).
- **Chance at high ISO.** 55.3 % at ISO 6400 and above and 49.4 % on set H: there are too few clean edge pixels, so the posterior stays near its prior (the refit design note gives the same cause).
- **Chance on texture and flat content** (45.2 % and 49.4 %) and weak on lines (60.6 %).
- **Field bursts at 69.5 %**, below the Fusion Score.
- **A sensible failure mode**: it states *lowsnr* or *none* instead of a confident number.

## By set

| Set | Pairs / clusters | `x_E` agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| H | 934 / 6 | 49.4 [41.7, 58.3] | 69.0 [66.7, 72.4] | -19.0 [-26.9, -11.5] |
| C-full | 128 / 6 | 91.4 [86.8, 95.6] | 79.7 [73.1, 83.9] | +11.7 [+5.0, +20.8] |
| C-range | 67 / 9 | 98.5 [95.8, 100.0] | 98.0 [94.8, 100.0] | +1.5 [+0.0, +6.0] |
| C-sharp | 51 / 9 | 84.3 [74.5, 100.0] | 85.4 [78.0, 93.3] | -2.0 [-10.7, +7.5] |
| P-range (few) | 15 / 7 | 86.7 [63.6, 100.0] | 95.8 [83.3, 100.0] | -13.3 [-36.4, +0.0] |
| P-sharp (few) | 15 / 5 | 73.3 [53.3, 93.3] | 90.5 [81.0, 100.0] | -13.3 [-26.7, +0.0] |
| R | 679 / 37 | 69.5 [64.7, 74.8] | 74.8 [70.4, 79.4] | -7.4 [-12.3, -2.4] |
| C+P held out | 277 / 14 | 90.6 [84.3, 94.8] | 87.6 [82.9, 93.8] | +4.0 [-5.9, +10.5] |
| all sets | 1890 / 57 | 62.6 [55.8, 72.4] | 74.1 [71.1, 78.2] | -11.4 [-16.6, -4.7] |

## By ISO band

| ISO band | Pairs / clusters | `x_E` agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| <1600 | 131 / 10 | 84.0 [74.8, 93.0] | 87.8 [82.7, 93.0] | -4.6 [-10.3, +0.0] |
| 1600-5000 | 460 / 27 | 77.4 [69.5, 84.7] | 80.1 [74.6, 85.3] | -5.4 [-13.0, +1.6] |
| >=6400 | 1299 / 27 | 55.3 [48.6, 65.5] | 69.6 [67.2, 72.7] | -14.2 [-20.5, -6.2] |
| >=6400 without H | 365 / 21 | 70.4 [62.0, 79.4] | 71.1 [64.8, 77.0] | -2.2 [-9.8, +5.1] |

## By content type (agent tags)

| Content tag (agent tag) | Pairs / clusters | `x_E` agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| lines | 216 / 13 | 60.6 [48.2, 80.3] | 79.5 [76.1, 86.0] | -17.6 [-29.6, -0.6] |
| outline-sky | 112 / 6 | 93.8 [89.4, 97.1] | 80.4 [72.6, 86.2] | +13.4 [+7.5, +22.3] |
| texture | 356 / 13 | 45.2 [38.7, 55.0] | 68.3 [63.3, 74.3] | -22.5 [-27.7, -13.8] |
| flat-lowcontrast | 154 / 4 | 49.4 [31.7, 66.7] | 68.4 [66.2, 70.4] | -19.5 [-39.7, +0.5] |
| bird-twigs | 78 / 13 | 85.9 [79.8, 92.2] | 87.4 [81.6, 92.9] | +0.0 [-7.8, +9.1] |
| busy-depth | 273 / 4 | 55.3 [50.7, 59.7] | 66.8 [59.8, 74.9] | -11.7 [-17.9, -4.7] |
| feathers (few) | 6 / 1 | 100.0 [100.0, 100.0] | 100.0 [100.0, 100.0] | +0.0 [+0.0, +0.0] |
| field-animal | 679 / 37 | 69.5 [64.7, 74.8] | 74.8 [70.4, 79.4] | -7.4 [-12.3, -2.4] |
| field-bird (few) | 16 / 4 | 93.8 [66.7, 100.0] | 100.0 [100.0, 100.0] | -6.2 [-33.3, +0.0] |

## Evidence

Owner pair picks; protocol in [README.md](README.md). Tags are agent tags. The spike that built the reading: [../../notes/2026-10-10-raw-edge-width-spike.md](../../notes/2026-10-10-raw-edge-width-spike.md).

## Open questions and history

Open: its pair performance matches the other box readings where an edge exists and falls with them where none does, so it adds little that `fa_tile75` does not; whether its state (*edge*, *texture*, *none*, *lowsnr*) should gate other readings is untested. History: introduced as the fifth input of the Fusion Score; the prior was fitted on the 854 set.
