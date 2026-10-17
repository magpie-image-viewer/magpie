# Sharpness algorithms: strengths and weaknesses by ISO and content

One page per algorithm that goes into, or sits beside, the Magpie sharpness score. Every page says what the algorithm measures, where it enters the score, and where it works or fails by ISO band and by content type, with the numbers behind each claim. The algorithm map ([../viewer/ALGORITHMS.md](../viewer/ALGORITHMS.md)) says what each algorithm is and what feeds into what; these pages say how well each one agrees with the owner's judgement. Where the two disagree on a number, the code and these pages follow the measurements and the map is the one to fix.

All numbers on these pages were measured on 2026-10-18 by the refit pilot (`notes/eagle/2026-10-18-refit-design.md` and the pilot outputs behind it), at runtime version `ps2|t21|merged11z|g15|rgd7`.

## Ground truth and protocol

- **Ground truth is the owner's pair ratings** (decision of 2026-10-17). The 854-frame graded set is retired and is neither fitted nor reported here, except where a page says that a constant was fitted on it long ago.
- **Pair agreement.** A pair is two frames of one burst or stack where the owner picked the sharper one. A reading agrees when it gives the higher score to the frame the owner picked. Higher score is read as sharper. Chance is 50 %.
- **Scores** come from `analysis-scripts/pairval/validate.py`: every frame is scored on the 480 px crop the owner judged, with the runtime functions. The Fusion Score rebuilt from the stored inputs reproduces the shipped logit exactly (800 frames, largest error 0).
- **Confidence intervals** are 95 % intervals from a cluster bootstrap with 2000 draws. The cluster is the scene, or the burst when a group has fewer than 6 scenes. A paired difference is taken on the pairs both readings score. With few clusters an interval can be narrow by accident (set H has 6 scenes), so read the cluster count next to every interval.
- **A reading is scored only where it is defined.** `fa_tile75`, for example, is missing on frames without an edge tile, so its pair count is lower than the set's. The Fusion Score column in every table is on all pairs of the row; the difference column is on the shared pairs.
- A cell marked *(few)* has fewer than 30 pairs or fewer than 3 clusters: read it as a hint, not a measurement. *untested* means no pair of that kind exists.
- Repeat consistency of the owner (the same pair rated twice): H 41 of 42, C 117 of 120, P 10 of 11, R 47 of 61 (77 %). A field-burst agreement near 77 % is therefore near the ceiling the labels allow.

The sets, the read rules and the exclusions are on [pair-ratings.md](pair-ratings.md). In short:

| Set | Content | Decided pairs / clusters | ISO | Bias to know |
|---|---|---|---|---|
| H | high-ISO focus stacks | 1108 / 6 scenes | 6400 to 51200 | Band Ladder's weight and tile size were chosen partly on H, so H is not clean for Band Ladder |
| C-full | card focus stacks, classic flow | 128 / 6 | 2000, 2500, 25600 | never used in a fit |
| C-range, C-sharp | card stacks, 6-answer gap mode | 99 and 96 / 9 scenes | 100 to 25600 | pairs were chosen by Band Ladder, so they are biased toward it |
| P-range, P-sharp | AF-pulse field bursts, gap mode | 24 and 21 / 7 | 400 to 6400 | small; owner exclusions applied |
| R | field pairs from the 2026-10 picks | 903 / 43 | 400 to 12800 | Green Detail's and Band Ladder's weights were fitted on these picks, so the Fusion Score is in-sample on R |

In all, 2633 pairs were read and 2382 were decided.

## ISO bands

Three bands, from the frame's EXIF ISO: **below 1600**, **1600 to 5000** (1600 up to 6399), and **6400 and above**. Set H is entirely in the top band, so that band is also reported without H. The noise a frame carries, not the ISO itself, drives most of the effects below; the fitted noise coordinate is `Ln` (see [raw-noise-term.md](raw-noise-term.md)).

## Content tags

The tags are **agent tags**, made by the eagle agent from the set READMEs and a contact-sheet tally. They are not human labels, and the owner has not confirmed them. Several tags rest on very few scenes.

| Tag | Meaning | Pairs / clusters |
|---|---|---|
| `lines` | thin lines, wires, architecture | 293 / 15 |
| `outline-sky` | a hard outline against sky | 112 / 6 |
| `texture` | fine texture, fur, foliage | 473 / 13 |
| `flat-lowcontrast` | flat, low-contrast surfaces | 155 / 4 (one scene in H) |
| `bird-twigs` | bird with twigs and branches | 135 / 19 |
| `busy-depth` | busy background at several depths | 277 / 4 |
| `feathers` | close-up feathers | 12 / 2 |
| `field-animal` | field bursts of animals (this is exactly set R) | 903 / 43 |
| `field-bird` | field bursts of birds (22 of the 47 pairs of set P) | 22 / 5 |

Motion blur is **untested**: only 24 pair rows carry a motion mark. The `field-animal` tag is set R under another name and `field-bird` is a part of set P, so they say "field burst", not a kind of subject. The meanings above are short readings of the tag names; the tag lists themselves live in the pilot script and the set READMEs.

## Summary: every reading by set

Agreement %, higher score read as sharper. Column heads are sets; the last row gives pairs and clusters of the Fusion Score. Intervals are on each algorithm's page.

| Reading | H | C-full | C-range | C-sharp | P-range | P-sharp | R | C+P held out | all sets |
|---|---|---|---|---|---|---|---|---|---|
| `logit_crop` | 69.0 | 79.7 | 98.0 | 85.4 | 95.8 | 90.5 | 74.8 | 87.6 | 74.1 |
| `logit_base` | 50.2 | 67.2 | 92.9 | 83.3 | 70.8 | 90.5 | 71.2 | 80.1 | 62.8 |
| `logit_af` | - | 68.8 | 90.6 | 80.6 | 70.8 | 66.7 | 68.0 | 77.5 | 70.8 |
| `fa_p` | 63.4 | 92.2 | 97.0 | 81.2 | 64.7 | 85.7 | 61.5 | 89.0 | 66.9 |
| `fa_tile75` | 69.0 | 92.2 | 98.0 | 80.2 | 84.6 | 90.0 | 70.0 | 90.3 | 74.4 |
| `es_n50` | 45.7 | 92.2 | 99.0 | 81.2 | 100.0 | 90.5 | 68.5 | 91.4 | 61.9 |
| `lum_r2post` | 48.3 | 40.6 | 71.6 | 80.0 | 73.7 | 80.0 | 72.9 | 60.0 | 58.6 |
| `lum_z2_log10` | 63.7 | 80.3 | 92.5 | 80.0 | 89.5 | 80.0 | 77.2 | 83.8 | 71.4 |
| `x_E` | 49.4 | 91.4 | 98.5 | 84.3 | 86.7 | 73.3 | 69.5 | 90.6 | 62.6 |
| `gd_z` | 76.1 | 86.7 | 100.0 | 84.4 | 95.8 | 85.7 | 73.6 | 90.0 | 77.3 |
| `bl_rel` | 93.7 | 94.5 | 100.0 | 87.5 | 100.0 | 85.7 | 64.2 | 93.8 | 82.5 |
| `rb_sn` | 53.2 | 37.5 | 53.5 | 56.2 | 66.7 | 71.4 | 50.9 | 50.7 | 52.0 |
| pairs / clusters | 1108 / 6 | 128 / 6 | 99 / 9 | 96 / 9 | 24 / 6 | 21 / 7 | 903 / 43 | 371 / 16 | 2382 / 65 |

`logit_crop` is the shipped Fusion Score on the judged crop, including the burst terms. `logit_base` is the same logit without the burst terms. `logit_af` is the Fusion Score on the AF box instead of the crop. `rb_sn` is the RAW noise alone: it is a control and should sit near 50 %.

## Summary: every reading by ISO band

| Reading | <1600 | 1600-5000 | >=6400 | >=6400 without H |
|---|---|---|---|---|
| `logit_crop` | 87.8 | 80.1 | 69.6 | 71.1 |
| `logit_base` | 86.3 | 76.2 | 54.0 | 63.6 |
| `logit_af` | 81.2 | 72.0 | 63.2 | 63.2 |
| `fa_p` | 79.6 | 70.7 | 62.9 | 61.8 |
| `fa_tile75` | 85.6 | 79.6 | 66.8 | 65.2 |
| `es_n50` | 84.1 | 80.0 | 51.2 | 63.8 |
| `lum_r2post` | 78.2 | 74.6 | 51.6 | 60.2 |
| `lum_z2_log10` | 86.5 | 83.6 | 65.8 | 71.0 |
| `x_E` | 84.0 | 77.4 | 55.3 | 70.4 |
| `gd_z` | 85.9 | 82.0 | 74.2 | 69.6 |
| `bl_rel` | 79.4 | 72.6 | 86.6 | 69.3 |
| `rb_sn` | 51.1 | 48.9 | 53.2 | 53.1 |
| pairs / clusters | 262 / 16 | 562 / 31 | 1558 / 28 | 450 / 22 |

## Summary: every reading by content tag (agent tags)

| Reading | lines | outline-sky | texture | flat-lowcontrast | bird-twigs | busy-depth | feathers | field-animal | field-bird |
|---|---|---|---|---|---|---|---|---|---|
| `logit_crop` | 79.5 | 80.4 | 68.3 | 68.4 | 87.4 | 66.8 | 100.0 | 74.8 | 100.0 |
| `logit_base` | 59.4 | 68.8 | 50.5 | 52.3 | 80.7 | 51.3 | 100.0 | 71.2 | 86.4 |
| `logit_af` | 83.6 | 70.5 | 93.1 | - | 78.5 | - | 91.7 | 68.0 | 63.6 |
| `fa_p` | 73.9 | 93.8 | 64.1 | 60.0 | 87.4 | 61.9 | 83.3 | 61.5 | 81.8 |
| `fa_tile75` | 71.5 | 94.6 | 82.5 | 60.3 | 85.9 | 75.0 | 91.7 | 70.0 | 90.9 |
| `es_n50` | 57.3 | 92.9 | 33.8 | 47.1 | 88.1 | 66.1 | 100.0 | 68.5 | 95.5 |
| `lum_r2post` | 51.8 | 45.5 | 50.0 | 54.2 | 60.3 | 46.6 | 66.7 | 72.9 | 81.2 |
| `lum_z2_log10` | 70.3 | 79.3 | 60.9 | 64.5 | 83.3 | 68.0 | 100.0 | 77.2 | 100.0 |
| `x_E` | 60.6 | 93.8 | 45.2 | 49.4 | 85.9 | 55.3 | 100.0 | 69.5 | 93.8 |
| `gd_z` | 80.2 | 87.5 | 74.2 | 81.9 | 88.9 | 76.9 | 91.7 | 73.6 | 100.0 |
| `bl_rel` | 93.9 | 95.5 | 93.9 | 92.3 | 93.3 | 93.5 | 91.7 | 64.2 | 95.5 |
| `rb_sn` | 47.8 | 38.4 | 67.7 | 75.5 | 43.7 | 28.2 | 50.0 | 50.9 | 68.2 |
| pairs / clusters | 293 / 15 | 112 / 6 | 473 / 13 | 155 / 4 | 135 / 19 | 277 / 4 | 12 / 2 | 903 / 43 | 22 / 5 |

Read the field-animal column as set R and the field-bird column as part of set P, not as content classes.

## What the numbers say in one paragraph

No single reading is best everywhere. Band Ladder is the best on every static focus stack and at high ISO, and the weakest on field bursts, where Registered Green Detail and `lum_z2_log10` do better. The box-based readings (Detail Contrast, tile steepness, edge steepness, RAW Edge Width) are excellent on outlines against sky and on card stacks at modest ISO, and fall to chance on noisy texture. `lum_r2post` is anti-informative on stacks with outlines. The Fusion Score combines them and is strongest at low ISO and on field bursts (87.8 % and 74.8 %), and weakest on the high-ISO stacks (69.0 %). Field bursts at 64 to 77 % for every reading are the unsolved regime. The refit pilot and its numbers are in [fusion-score.md](fusion-score.md).

## Pages

| Page | Algorithm (ALGORITHMS.md name) | Code name |
|---|---|---|
| [fusion-score.md](fusion-score.md) | Fusion Score | `merged11z`, `field/merged.py` |
| [detail-contrast.md](detail-contrast.md) | Detail Contrast (Box Edges) | `fa_p` |
| [tile-steepness.md](tile-steepness.md) | Box Edges, steep tiles; the No-Edge Rule | `fa_tile75` |
| [edge-steepness.md](edge-steepness.md) | Outline steepness (Detail Contrast feature) | `es_n50` |
| [raw-detail.md](raw-detail.md) | RAW Detail | `lum_r2post`, `lum_z2_log10` |
| [raw-edge-width.md](raw-edge-width.md) | RAW Edge Width | `x_E` |
| [raw-noise-term.md](raw-noise-term.md) | RAW Noise | `rb_sn`, `Ln` |
| [noise-ceiling.md](noise-ceiling.md) | Noise Ceiling | `noise_max` |
| [green-detail.md](green-detail.md) | Green Detail, Burst Registration | `gd_z`, `x_rel` |
| [band-ladder.md](band-ladder.md) | Band Ladder | `bl_rel`, `bl_term` |
| [absolute-focus-subject.md](absolute-focus-subject.md) | Absolute Focus (subject stage) | `focus_abs` |
| [diffraction-correction.md](diffraction-correction.md) | Diffraction Correction | `diff*` columns |
| [blur-meter.md](blur-meter.md) | Blur Meter | `blurmeter` |
| [blur-scale-and-levels.md](blur-scale-and-levels.md) | Blur Scale and the levels | `LIMITS_PX`, `LEVELS` |
| [pair-ratings.md](pair-ratings.md) | Pair Rating | the evidence behind every table |

Every algorithm page has the same sections: what it measures, inputs and code, where it enters the score, strengths and weaknesses, a table by ISO band, a table by content type, evidence, and open questions with history.

## Where the sources are

Design and numbers: [../../notes/eagle/2026-10-18-refit-design.md](../../notes/eagle/2026-10-18-refit-design.md). Data and read rules: [../../notes/2026-10-17-nn-training-data-handoff.md](../../notes/2026-10-17-nn-training-data-handoff.md). Current versions and state: [../STATUS.md](../STATUS.md).
