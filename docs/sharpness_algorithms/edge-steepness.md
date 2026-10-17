# Outline Steepness (`es_n50`)

[Index](README.md) · code: the library's `SHARP_MODEL_CONTRAST` feature set through `field/cppmodel.py` and `field/rawgate.py` (`box_features`, column `rb_es_n50`) · version constant `MODEL_V` = `lib3g16f`

*Outline Steepness* is a working name on this page. [ALGORITHMS.md](../viewer/ALGORITHMS.md) has no row for it: it is the second feature of Detail Contrast, and its sibling Edge Steepness (`es`, `field/sharp.py`) is the older measure behind the AF panel's "Old" rows.

## What it measures

The edge steepness of the RAW Box at the coarse, outline scale: the steepness of the big edges of the subject, as against the fine edges that `es_c50` reads. The refit design note calls it the RAW-box median-tile steepness. It is **not** an input of the shipped Fusion Score. It enters only inside `fa_p` ([detail-contrast.md](detail-contrast.md)), where it has a negative weight so that the model measures fine detail relative to the outline. It is listed here because the refit pilot added it as a term of its own (its logarithm, `ln es_n50`) and because it shows what outline steepness alone can and cannot tell.

## Inputs and code

Column `rb_es_n50` of the RAW Box features.

## Where it enters the score

Not at all as a separate term. In the refit pilot (not shipped) it is a term with weight +1.46 and a noise interaction of -0.87 times `Ln` (raw units, all-data fit): positive at low noise, and negative at the top of the noise range.

## Strengths and weaknesses

- **Ties the best readings on clean stacks.** 92.2 % on C-full and 99.0 % on C-range, equal to `fa_p` and `fa_tile75`.
- **Very good on outlines against sky** (92.9 %) and on bird with twigs (88.1 %), where the outline is the sharpness.
- **Reverses on noisy texture.** 33.8 % on `texture`, below chance: the design note reads this as noise steepening the edges, so the sharper frame of a noisy pair is often the one with the lower steepness. 51.2 % at ISO 6400 and above and 45.7 % on set H.
- **Weak on lines** (57.3 %) and on `flat-lowcontrast` (47.1 %).
- **Field bursts at 68.5 %**, below the Fusion Score.

## By set

| Set | Pairs / clusters | `es_n50` agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| H | 1023 / 6 | 45.7 [30.0, 58.8] | 69.0 [66.7, 72.4] | -22.9 [-39.3, -10.0] |
| C-full | 128 / 6 | 92.2 [89.7, 94.9] | 79.7 [73.1, 83.9] | +12.5 [+7.8, +17.9] |
| C-range | 99 / 9 | 99.0 [95.7, 100.0] | 98.0 [94.8, 100.0] | +1.0 [+0.0, +2.4] |
| C-sharp | 96 / 9 | 81.2 [76.1, 89.0] | 85.4 [78.0, 93.3] | -4.2 [-7.7, +1.4] |
| P-range (few) | 15 / 6 | 100.0 [100.0, 100.0] | 95.8 [83.3, 100.0] | +0.0 [+0.0, +0.0] |
| P-sharp (few) | 21 / 7 | 90.5 [81.0, 100.0] | 90.5 [81.0, 100.0] | +0.0 [-14.3, +14.3] |
| R | 903 / 43 | 68.5 [62.6, 74.6] | 74.8 [70.4, 79.4] | -6.2 [-11.3, -1.8] |
| C+P held out | 362 / 16 | 91.4 [89.2, 93.9] | 87.6 [82.9, 93.8] | +3.9 [-1.4, +9.0] |
| all sets | 2288 / 65 | 61.9 [52.5, 72.2] | 74.1 [71.1, 78.2] | -12.1 [-20.0, -4.1] |

## By ISO band

| ISO band | Pairs / clusters | `es_n50` agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| <1600 | 258 / 16 | 84.1 [78.0, 90.2] | 87.8 [82.7, 93.0] | -3.9 [-7.0, -0.6] |
| 1600-5000 | 559 / 31 | 80.0 [73.6, 86.5] | 80.1 [74.6, 85.3] | +0.0 [-3.7, +3.4] |
| >=6400 | 1471 / 28 | 51.2 [39.6, 62.4] | 69.6 [67.2, 72.7] | -18.1 [-28.9, -7.6] |
| >=6400 without H | 448 / 22 | 63.8 [53.9, 73.6] | 71.1 [64.8, 77.0] | -7.1 [-16.9, +1.8] |

## By content type (agent tags)

| Content tag (agent tag) | Pairs / clusters | `es_n50` agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| lines | 255 / 15 | 57.3 [40.1, 77.5] | 79.5 [76.1, 86.0] | -22.7 [-38.0, -9.3] |
| outline-sky | 112 / 6 | 92.9 [90.6, 94.8] | 80.4 [72.6, 86.2] | +12.5 [+8.1, +18.4] |
| texture | 420 / 13 | 33.8 [23.0, 52.8] | 68.3 [63.3, 74.3] | -33.6 [-44.2, -18.0] |
| flat-lowcontrast | 155 / 4 | 47.1 [26.6, 64.7] | 68.4 [66.2, 70.4] | -21.3 [-43.8, -1.4] |
| bird-twigs | 135 / 19 | 88.1 [83.2, 92.6] | 87.4 [81.6, 92.9] | +0.7 [-4.4, +5.4] |
| busy-depth | 274 / 4 | 66.1 [64.1, 68.1] | 66.8 [59.8, 74.9] | -0.7 [-7.1, +4.5] |
| feathers (few) | 12 / 2 | 100.0 [100.0, 100.0] | 100.0 [100.0, 100.0] | +0.0 [+0.0, +0.0] |
| field-animal | 903 / 43 | 68.5 [62.6, 74.6] | 74.8 [70.4, 79.4] | -6.2 [-11.3, -1.8] |
| field-bird (few) | 22 / 5 | 95.5 [88.0, 100.0] | 100.0 [100.0, 100.0] | -4.5 [-12.0, +0.0] |

## Evidence

Owner pair picks; protocol in [README.md](README.md). Tags are agent tags. The refit weights are from the pilot (`pilot-b2`), a leave-one-scene-out fit that is not shipped.

## Open questions and history

Open: whether a noise-aware use of the outline steepness (the refit's positive weight with a negative `Ln` interaction) is real or an artefact of the few noisy scenes; the refit's gain on set H rests on six scenes. Source: [../../notes/eagle/2026-10-18-refit-design.md](../../notes/eagle/2026-10-18-refit-design.md).
