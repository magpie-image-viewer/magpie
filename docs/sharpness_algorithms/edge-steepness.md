# Outline Steepness (`es_n50`)

[Index](README.md) · code: the library's `SHARP_MODEL_CONTRAST` feature set through `field/cppmodel.py` and `field/rawgate.py` (`box_features`, column `rb_es_n50`) · version constants `cppmodel.MODEL_V` = `lib3g16h` (the reading) and `merged.MODEL_V` = `merged12b` (its use in the score)

*Outline Steepness* is a working name on this page. [ALGORITHMS.md](../viewer/ALGORITHMS.md) has no row for it: it is the second feature of Detail Contrast, and its sibling Edge Steepness (`es`, `field/sharp.py`) is the older measure behind the Info panel's "Old" rows.

## What it measures

The edge steepness of the RAW Box at the coarse, outline scale: the steepness of the big edges of the subject, as against the fine edges that `es_c50` reads. The refit design note calls it the RAW-box median-tile steepness. It is an input of the Fusion Score as `les = ln(es_n50)` (`field/merged.py:10-15`, `merged.py:430-439`, `rb_es_n50`, else `lib_es_n50`), a burst-centred term of stage A, and it also enters inside `fa_p` ([detail-contrast.md](detail-contrast.md)), where it has a negative weight so that the model measures fine detail relative to the outline.

## Inputs and code

Column `rb_es_n50` of the RAW Box features.

## Where it enters the score

As the burst-centred term `les` (and `les x Ln`) of stage A of the [Fusion Score](fusion-score.md) (`merged12n`): weights +1.3779 and -0.7969 (`STAGE_A[9]`, `[10]`, `PHI` at `field/merged.py:220-256`). Stage B puts C into the blur estimate with -0.2599 and has no direct `les` weight (0.0), so the effective weight is about **0.88 - 0.51 Ln logit per unit of `les`** (the stage-A weight times the stage-B slope, plus the interaction with `Ln`; the helper `merged.weight_at` that printed it was removed 2026-10-26): +0.99 at `Ln` -0.21, +0.37 at `Ln` 1.0 and -0.18 at `Ln` 2.09, positive at low noise and negative at the top of the noise range. A frame with no `es_n50` reading contributes 0 to C. The weights were fitted on the owner's pair picks (`merged12`), so the Fusion Score is in-sample on the sets that fit used.

## Strengths and weaknesses

- **Good on card stacks and pulses.** 91.0 % on C and 94.7 % on P (38 scored pairs), 2.2 and 2.6 points under the Fusion Score; 78.7 % below ISO 1600 and 76.4 % from 1600 to 5000.
- **Reverses on the noisy stacks.** 45.7 % on set H and 51.2 % at ISO 6400 and above (the interval spans 50 %). The design note reads this as noise steepening the edges, so the sharper frame of a noisy pair is often the one with the lower steepness; that explanation was not tested here.
- **Field bursts**: 64.0 % on set R (859 scored pairs), 7.2 points under the Fusion Score on the same pairs, and 61.3 % on V2 (62 pairs, wide interval).
- **Over all sets 60.2 %**, 23.9 points under the Fusion Score; the reading is useful at low noise and is weighted down by `Ln` in the model (above).

## By set

| Set | Pairs / bursts | es_n50 agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| H | 1108 / 21 | 45.7 [35.2, 56.4] (n 1023) | 93.2 [91.7, 94.7] (n 1108) | -47.2 [-58.2, -37.3] |
| C | 323 / 38 | 91.0 [88.4, 93.4] (n 323) | 93.2 [90.3, 95.9] (n 323) | -2.2 [-4.7, +0.6] |
| P | 47 / 9 | 94.7 [87.8, 100.0] (n 38) | 97.9 [93.9, 100.0] (n 47) | -2.6 [-11.4, +6.5] |
| V1 | 10 / 2 | 90.0 [80.0, 100.0] (n 10) | 70.0 [60.0, 80.0] (n 10) | +20.0 [+20.0, +20.0] |
| V2 | 62 / 18 | 61.3 [48.4, 75.0] (n 62) | 64.5 [51.7, 77.9] (n 62) | -3.2 [-13.8, +6.4] |
| R | 903 / 44 | 64.0 [58.3, 69.8] (n 859) | 70.0 [64.9, 75.6] (n 903) | -7.2 [-11.8, -3.4] |
| all sets | 2453 / 132 | 60.2 [53.7, 66.6] (n 2315) | 83.9 [80.1, 87.1] (n 2453) | -23.9 [-31.2, -16.6] |

## By ISO band

| ISO band | Pairs / bursts | es_n50 agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| <1600 | 301 / 41 | 78.7 [71.7, 85.6] (n 268) | 78.7 [69.6, 87.0] (n 301) | -3.4 [-6.8, +0.0] |
| 1600-5000 | 552 / 40 | 76.4 [69.6, 83.7] (n 534) | 79.5 [72.4, 86.9] (n 552) | -3.9 [-6.9, -1.0] |
| >=6400 | 1600 / 51 | 51.2 [43.0, 59.1] (n 1513) | 86.4 [82.0, 89.8] (n 1600) | -34.6 [-43.4, -25.0] |

Recomputed 2026-10-18 from the owner picks (protocol in [README.md](README.md)). The Fusion Score column is in-sample on H, C, P and R. Content-type tables were removed: the tags were agent tags and cannot be recomputed from the picks.

## Evidence

Owner pair picks; protocol in [README.md](README.md). The shipped weights are the `merged12` stage-A fit on the owner's pair picks.

## Open questions and history

Open: whether the noise-aware use of the outline steepness (a positive weight with a negative `Ln` interaction) is real or an artefact of the few noisy scenes; the gain on set H rests on a few scenes. Source: [../../notes/eagle/2026-10-18-refit-design.md](../../notes/eagle/2026-10-18-refit-design.md).
