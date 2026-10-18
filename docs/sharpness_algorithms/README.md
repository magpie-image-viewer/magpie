# Sharpness algorithms: strengths and weaknesses by ISO and content

One page per algorithm that goes into, or sits beside, the Magpie sharpness score. Every page says what the algorithm measures, where it enters the score, and where it works or fails by ISO band and by content type, with the numbers behind each claim. The algorithm map ([../viewer/ALGORITHMS.md](../viewer/ALGORITHMS.md)) says what each algorithm is and what feeds into what; these pages say how well each one agrees with the owner's judgement. Where the two disagree on a number, the code and these pages follow the measurements and the map is the one to fix.

The summary tables below and the pages of Burst Octaves, Green Detail, Edge Steepness, Tile Steepness, Noise Ceiling and RAW Noise were recomputed on 2026-10-18; the pages of Detail Contrast, RAW Edge Width, RAW Detail and the Fusion Score still carry the 2026-10-17 pilot tables and say so at the top. The recomputed numbers were made with `analysis-scripts/pairval/validate.py` from the owner's pair picks as they stand that day (2453 decided pairs in 132 bursts), with the runtime functions of `merged12b` (the `rb_sn` rows are the box noise of that model; `merged12n` feeds the model the reference-exposure noise `sn_ref` instead, whose own rows are on [raw-noise-term.md](raw-noise-term.md): all sets 55.2 %, and the paired difference of the Fusion Score on the crop against `merged12b` is -0.6 [-1.6, +0.2] points over all sets). In the recomputed tables nothing is carried over from earlier ones.

## Ground truth and protocol

- **Ground truth is the owner's pair ratings** (decision of 2026-10-17). The 854-frame graded set is retired and is neither fitted nor reported here.
- **Pair agreement.** A pair is two frames of one burst or stack where the owner picked the sharper one. A reading agrees when it gives the higher score to the frame the owner picked. Higher score is read as sharper. Chance is 50 %.
- **Scores** come from `analysis-scripts/pairval/validate.py`: every frame is scored on the crop the owner judged, with the runtime functions (`field/pairscore.py`).
- **Confidence intervals** are 95 % intervals from a bootstrap over bursts (2000 draws). A paired difference is taken on the pairs both readings score. A set with few bursts has a wide interval; read the burst count next to every interval.
- **A reading is scored only where it is defined.** `fa_tile75`, for example, is missing on frames without an edge tile, so its pair count (the `n` in each cell) is lower than the set's. The Fusion Score column in every table is on all pairs of the row; the difference column is on the shared pairs.
- **The Fusion Score is not held out.** Its stage-A weights were fitted on the owner's pair picks (`merged12`), so its figures are in-sample for the sets the fit used (H, C, P and R; V1 and V2, the picks of 2026-10-18, came after the fit). The single readings are read alone and have no fit here. Compare a reading with the Fusion Score as a reference, not as a test.
- **Owner repeat consistency** (the same pair asked again, newest run): V2, 15 repeated pairs, 7 the same, 2 flipped, 6 answered cannot-tell. Earlier figures, not recomputed here: H 41 of 42, C 117 of 120, P 10 of 11, R 47 of 61 (77 %). A field-burst agreement near 77 % is near the ceiling the labels allow.

The sets, the read rules and the exclusions are on [pair-ratings.md](pair-ratings.md). In short:

| Set | Content | Decided pairs / bursts | ISO | Bias to know |
|---|---|---|---|---|
| H | high-ISO focus stacks | 1108 / 21 | 6400 to 51200 | Burst Octaves's weight and tile size were chosen partly on H, so H is not clean for Burst Octaves |
| C | card focus stacks (classic flow and the 6-answer gap mode) | 323 / 38 | 100 to 25600 | the gap-mode pairs were chosen by Burst Octaves, so they are biased toward it |
| P | AF-pulse field bursts, gap mode | 47 / 9 | 400 to 6400 | small; owner exclusions applied |
| V1 | validation windows of 12 frames (2026-10-18, earlier flow) | 10 / 2 | | very small |
| V2 | validation windows of 8 frames (2026-10-18, mode `gapval2`) | 62 / 18 | | small |
| R | field pairs from the 2026-10 picks | 903 / 44 | 400 to 12800 | Green Detail's and Burst Octaves's weights were fitted on these picks, so the Fusion Score is in-sample on R |

## ISO bands

Three bands, from the frame's EXIF ISO: **below 1600**, **1600 to 5000** (1600 up to 6399), and **6400 and above**. Set H is entirely in the top band (1108 of its 1600 pairs), so that band mostly speaks about high-ISO stacks. The noise a frame carries, not the ISO itself, drives most of the effects below; the fitted noise coordinate is `Ln` (see [raw-noise-term.md](raw-noise-term.md)).

## Content tags

Content tables are not on these pages. The tags were **agent tags** (made by the eagle agent from the set READMEs and a contact-sheet tally, never confirmed by the owner), `validate.py` does not read them, and a figure by tag could not be recomputed from the owner's picks, so the old tables by tag were removed instead of being kept stale. Where a page speaks of content, it says so as a reading of the set (a card stack, a field burst) and not as a measured class.

## Summary: every reading by set

Agreement %, higher score read as sharper. Column heads are sets; the last row gives pairs and bursts. Intervals are on each algorithm's page.

| Reading | H | C | P | V1 | V2 | R | all sets |
|---|---|---|---|---|---|---|---|
| `logit_crop` | 93.2 | 93.2 | 97.9 | 70.0 | 64.5 | 70.0 | 83.9 |
| `logit_alone` | 47.3 | 91.3 | 85.1 | 80.0 | 77.4 | 64.9 | 61.3 |
| `logit_af` | - | 89.6 | 68.4 | 70.0 | 71.0 | 63.7 | 70.4 |
| `fa_p` | 63.4 | 90.4 | 77.5 | 60.0 | 62.9 | 59.2 | 66.0 |
| `fa_tile75` | 69.0 | 90.4 | 88.6 | 70.0 | 67.7 | 66.7 | 72.5 |
| `es_n50` | 45.7 | 91.0 | 94.7 | 90.0 | 61.3 | 64.0 | 60.2 |
| `lum_r2post` | 48.3 | 58.2 | 77.1 | - | 83.3 | 68.5 | 57.7 |
| `lum_z2_log10` | 63.7 | 83.9 | 85.7 | - | 80.6 | 71.8 | 69.6 |
| `x_E` | 49.4 | 92.2 | 80.6 | - | 70.6 | 66.3 | 61.7 |
| `gd_z` | 76.1 | 90.1 | 91.5 | 40.0 | 69.4 | 68.8 | 75.2 |
| `bl_rel` | 93.7 | 94.7 | 91.5 | 70.0 | 54.8 | 62.9 | 81.4 |
| `rb_sn` | 53.2 | 48.9 | 68.1 | 60.0 | 43.5 | 51.9 | 52.3 |
| pairs / bursts | 1108 / 21 | 323 / 38 | 47 / 9 | 10 / 2 | 62 / 18 | 903 / 44 | 2453 / 132 |

`logit_crop` is the Fusion Score on the judged crop, in its burst as the viewer scores it, including the burst terms. `logit_alone` is the same logit on the crop of a burst of one (no burst centring). `logit_af` is the Fusion Score on the AF box instead of the crop (`-` where the set has no usable AF box). `rb_sn` is the RAW noise alone: it is a control and should sit near 50 %.

## Summary: every reading by ISO band

| Reading | <1600 | 1600-5000 | >=6400 |
|---|---|---|---|
| `logit_crop` | 78.7 | 79.5 | 86.4 |
| `logit_alone` | 77.6 | 76.3 | 53.1 |
| `logit_af` | 78.2 | 70.0 | 66.2 |
| `fa_p` | 72.8 | 69.5 | 63.2 |
| `fa_tile75` | 79.0 | 78.3 | 66.5 |
| `es_n50` | 78.7 | 76.4 | 51.2 |
| `lum_r2post` | 73.9 | 73.0 | 51.3 |
| `lum_z2_log10` | 79.5 | 80.7 | 65.0 |
| `x_E` | 74.8 | 76.0 | 55.5 |
| `gd_z` | 77.4 | 78.1 | 73.8 |
| `bl_rel` | 74.1 | 71.4 | 86.2 |
| `rb_sn` | 50.8 | 49.5 | 53.5 |
| pairs / bursts | 301 / 41 | 552 / 40 | 1600 / 51 |

## What the numbers say in one paragraph

No single reading is best everywhere. Burst Octaves is the best single reading on the static focus stacks and at high ISO (H 93.7 %, C 94.7 %, 86.2 % at 6400 and above) and the weakest of the burst readings on field bursts (R 62.9 %, V2 54.8 %). The box-based readings (Detail Contrast, tile steepness, edge steepness, RAW Edge Width) are good on card stacks (C 90 to 92 %) and at modest ISO (74 to 79 % below 5000), and fall toward chance on the noisy stacks (51 to 66 % at 6400 and above). `lum_r2post` is at chance at high ISO (51.3 %). Green Detail is the steadiest reading across the ISO bands (73.8 to 78.1 %). The Fusion Score, which combines them, is at 83.9 % over all sets and 70.0 % on the field bursts of set R, where every single reading is between 59 and 72 %. Field bursts are the unsolved regime. The Fusion Score's figures are in-sample (see the protocol). The pilot and its numbers are in [fusion-score.md](fusion-score.md).

## Pages

| Page | Algorithm (ALGORITHMS.md name) | Code name |
|---|---|---|
| [fusion-score.md](fusion-score.md) | Fusion Score | `merged12n`, `field/merged.py` |
| [detail-contrast.md](detail-contrast.md) | Detail Contrast (Box Edges) | `fa_p` |
| [tile-steepness.md](tile-steepness.md) | Box Edges, steep tiles; the No-Edge Rule | `fa_tile75` |
| [edge-steepness.md](edge-steepness.md) | Outline steepness (Detail Contrast feature) | `es_n50` |
| [raw-detail.md](raw-detail.md) | RAW Detail *(retired 2026-10-18)* | `lum_r2post`, `lum_z2_log10` |
| [raw-edge-width.md](raw-edge-width.md) | RAW Edge Width | `x_E` |
| [raw-noise-term.md](raw-noise-term.md) | RAW Noise | `rb_sn`, `Ln` |
| [noise-ceiling.md](noise-ceiling.md) | Noise Ceiling | `noise_max` |
| [empty-target.md](empty-target.md) | Empty Target | `tg_state`, `tg_l`, `tg_u`, `raw_td` |
| [green-detail.md](green-detail.md) | Green Detail, Burst Registration | `gd_z`, `x_rel` |
| [band-ladder.md](band-ladder.md) | Burst Octaves | `bl_rel`, `bl_term` |
| [absolute-focus-subject.md](absolute-focus-subject.md) | Absolute Focus (subject stage) | `focus_abs` |
| [diffraction-correction.md](diffraction-correction.md) | Diffraction Correction | `diff*` columns |
| [blur-meter.md](blur-meter.md) | Blur Meter | `blurmeter` |
| [blur-scale-and-levels.md](blur-scale-and-levels.md) | Blur Scale and the levels | `LIMITS_PX`, `LEVELS` |
| [pair-ratings.md](pair-ratings.md) | Pair Rating | the evidence behind every table |

Every algorithm page has the same sections: what it measures, inputs and code, where it enters the score, strengths and weaknesses, a table by set, a table by ISO band, evidence, and open questions with history.

## Where the sources are

Design and numbers: [../../notes/eagle/2026-10-18-refit-design.md](../../notes/eagle/2026-10-18-refit-design.md). Data and read rules: [../../notes/2026-10-17-nn-training-data-handoff.md](../../notes/2026-10-17-nn-training-data-handoff.md). Current versions and state: [../STATUS.md](../STATUS.md).
