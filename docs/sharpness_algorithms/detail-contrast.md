# Detail Contrast (`fa_p`)

[Index](README.md) · code: `field/cppmodel.py` (`classify`, `lib_level`), the sharplib model `SHARP_MODEL_CONTRAST` · version constant `MODEL_V` = `lib3g16g`

> **Older figures.** The tables and agreement numbers on this page are from the 2026-10-17 pilot (2382 pairs, `merged11z`, the old set split). The recomputed 2026-10-18 figures (2453 pairs, `merged12b`) are in the summary tables of [README.md](README.md) and on the pages of the other readings; this page was not yet redone.

## What it measures

How much steeper the fine detail in the box is than its outlines. Edge steepness is the gradient across an edge divided by its local grey range, about 1 over the edge width in pixels. The library measures it at a fine scale (`es_c50`) and at the coarse outline scale (`es_n50`, see [edge-steepness.md](edge-steepness.md)). A sharp image has fine edges much steeper than its outlines; a blurred one has both low. A third feature, `ob_q25`, enters with a negative weight. The result is `p = logistic(b0 + b_es * es_c50 + b_es2 * es_n50 + b_ob * ob_q25)`, with `b0` -0.76648, `b_es` 122.11794, `b_es2` -127.6196, `b_ob` -0.81939, and a fixed term of -0.96942 when `ob_q25` is missing. There is no ISO term. `fa_p` is this p computed on the RAW Box (the box on a grey image made from the RAW mosaic with Box Shrink).

## Inputs and code

Inputs: the `lib_*` features of the RAW Box from the C++ library (`field/cppbox.py`, `field/rawgate.py` `box_features`). Output column `fa_p`. The model dates from before the pair ratings and has not been refitted on pairs.

## Where it enters the score

Standardised (mean 0.3265, sd 0.2524) and weighted 0.4185 plus 0.1574 times `Ln`: a small weight that grows with noise. It is the weakest of the five inputs on field bursts. The page [fusion-score.md](fusion-score.md) holds the full weights.

## Strengths and weaknesses

- **Excellent on outlines and thin lines on clean frames.** 92.2 % on card stacks C-full (against 79.7 % for the Fusion Score on the same pairs) and 93.8 % on `outline-sky`.
- **Good below ISO 6400 when the box contains a hard edge**.
- **Weak on texture and flat content.** 64.1 % on `texture`, 60.0 % on `flat-lowcontrast`, 61.9 % on `busy-depth`: with no clean outline the coarse feature has nothing to compare against.
- **Weak at high ISO.** 62.9 % at ISO 6400 and above, 63.4 % on set H: the refit design note reads this as noise steepening the edges.
- **Weakest input on field bursts.** 61.5 % on set R, 13.3 points below the Fusion Score (paired).
- **Not burst-aware.** It reads absolute steepness with no burst reference (a derived point, not a measured one).

## By set

| Set | Pairs / clusters | `fa_p` agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| H | 896 / 6 | 63.4 [58.9, 70.4] | 69.0 [66.7, 72.4] | -5.5 [-10.8, -0.1] |
| C-full | 128 / 6 | 92.2 [88.7, 94.7] | 79.7 [73.1, 83.9] | +12.5 [+7.5, +19.2] |
| C-range | 99 / 9 | 97.0 [92.4, 99.3] | 98.0 [94.8, 100.0] | -1.0 [-4.2, +0.0] |
| C-sharp | 96 / 9 | 81.2 [74.7, 87.9] | 85.4 [78.0, 93.3] | -4.2 [-7.0, -1.4] |
| P-range (few) | 17 / 6 | 64.7 [38.1, 92.9] | 95.8 [83.3, 100.0] | -35.3 [-61.9, -7.1] |
| P-sharp (few) | 21 / 7 | 85.7 [71.4, 95.2] | 90.5 [81.0, 100.0] | -4.8 [-19.0, +9.5] |
| R | 903 / 43 | 61.5 [56.1, 66.8] | 74.8 [70.4, 79.4] | -13.3 [-17.6, -9.3] |
| C+P held out | 364 / 16 | 89.0 [83.1, 92.1] | 87.6 [82.9, 93.8] | +1.4 [-7.7, +7.8] |
| all sets | 2163 / 65 | 66.9 [62.3, 72.3] | 74.1 [71.1, 78.2] | -7.6 [-11.4, -4.0] |

## By ISO band

| ISO band | Pairs / clusters | `fa_p` agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| <1600 | 260 / 16 | 79.6 [70.0, 87.8] | 87.8 [82.7, 93.0] | -8.5 [-15.7, -3.0] |
| 1600-5000 | 559 / 31 | 70.7 [62.0, 79.0] | 80.1 [74.6, 85.3] | -9.3 [-15.9, -3.1] |
| >=6400 | 1344 / 28 | 62.9 [58.1, 68.6] | 69.6 [67.2, 72.7] | -6.7 [-11.4, -2.2] |
| >=6400 without H | 448 / 22 | 61.8 [52.4, 71.5] | 71.1 [64.8, 77.0] | -9.2 [-17.3, -0.4] |

## By content type (agent tags)

| Content tag (agent tag) | Pairs / clusters | `fa_p` agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| lines | 245 / 15 | 73.9 [58.7, 89.1] | 79.5 [76.1, 86.0] | -6.1 [-22.0, +9.7] |
| outline-sky | 112 / 6 | 93.8 [89.5, 95.8] | 80.4 [72.6, 86.2] | +13.4 [+8.3, +20.0] |
| texture | 382 / 13 | 64.1 [55.4, 77.3] | 68.3 [63.3, 74.3] | -2.4 [-10.5, +7.1] |
| flat-lowcontrast | 155 / 4 | 60.0 [50.8, 70.0] | 68.4 [66.2, 70.4] | -8.4 [-15.4, +0.0] |
| bird-twigs | 135 / 19 | 87.4 [81.2, 92.4] | 87.4 [81.6, 92.9] | +0.0 [-5.3, +4.4] |
| busy-depth | 197 / 4 | 61.9 [56.3, 65.9] | 66.8 [59.8, 74.9] | -8.1 [-16.2, +0.0] |
| feathers (few) | 12 / 2 | 83.3 [83.3, 83.3] | 100.0 [100.0, 100.0] | -16.7 [-16.7, -16.7] |
| field-animal | 903 / 43 | 61.5 [56.1, 66.8] | 74.8 [70.4, 79.4] | -13.3 [-17.6, -9.3] |
| field-bird (few) | 22 / 5 | 81.8 [62.5, 100.0] | 100.0 [100.0, 100.0] | -18.2 [-37.5, +0.0] |

## Evidence

Owner pair picks; protocol and sets in [README.md](README.md). Rows are the pairs where `fa_p` exists (the "Pairs / clusters" column). Tags are agent tags. The Diffraction Correction is applied inside this reading ([diffraction-correction.md](diffraction-correction.md)).

## Open questions and history

Open: whether the model, fitted before the pair ratings existed, would do better refitted on pairs with an ISO term; the refit pilot gives it a weight of -0.18 on its standardised input once Burst Octaves and the other terms are in, so it adds little beyond them. History: `lib3g16f` is the current model version. Source: [../../notes/2026-10-10-fusion-calibration-spike.md](../../notes/2026-10-10-fusion-calibration-spike.md).
