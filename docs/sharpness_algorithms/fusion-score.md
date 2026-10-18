# Fusion Score (`merged12`)

[Index](README.md) · code: `field/merged.py` (`score`, `logit`, `which`), `field/rawgate.py` (`score_frames`) · version constant `MODEL_V` = `merged12n`

> **Older figures.** The tables and agreement numbers on this page are from the 2026-10-17 pilot (2382 pairs, `merged11z`, the old set split). The recomputed 2026-10-18 figures (2453 pairs, `merged12b`) are in the summary tables of [README.md](README.md) and on the pages of the other readings; this page was not yet redone.

## Current model: `merged12` (2026-10-18)

Code: `field/merged.py` (`burst_explain`, `explain`, `logit`, `STAGE_A`, `STAGE_B`), `field/rawgate.py` (`score_frames`); `MODEL_V` = `merged12n` (`Ln` from `sn_ref`, stage B refitted; `merged12b`, the v2 stage B on the box noise, was before it; `merged12` was a first draft that never shipped). It replaces `merged11z` outright (owner: "New model replaces the old one"). Two stages. **Stage A** forms a burst-centred term $C = \sum_j w_j(\phi_j - \mathrm{median}_{burst}\,\phi_j)$ over eleven terms: `z_fa_p`, `z_fa_tile75`, `z_x_E`, their $L_n$ interactions, Green Detail `xrel` = ln(max(`gd_z`, 0) + 0.1), Burst Octaves `bl` = `bl_rel` / 5 and its $L_n$ interaction, edge spread `les` = ln(`es_n50`) and its $L_n$ interaction. A missing reading contributes 0; a single frame has $C = 0$. **Stage B** gives the blur width in log2 sensor px, $\hat u = 1.4117 + 0.4569 L_n - 0.2773 C - 0.2006\,\mathrm{med}\,z_{fa\_tile75} - 0.3384\,\mathrm{med}\,z_{x\_E}$ (`merged12n`; med: the median over the burst's frames with a RAW reading; a frame scored alone is its own median; the burst medians of `z_fa_p` and `les` have weight 0; `merged12b` read $L_n$ from `rb_sn` with 1.4712, 0.3353, -0.2599, -0.2674, -0.3878), and $p = P(D < 3\,\mathrm{px}) = \sigma(2.405(\log_2 3 - \hat u))$. RAW Detail has no weight (see [raw-detail.md](raw-detail.md)). `J5` still scores a frame with no RAW noise. Levels: [blur-scale-and-levels.md](blur-scale-and-levels.md); the noise rule: [noise-ceiling.md](noise-ceiling.md). Fit evidence of `merged12b` (owner pair ratings, leave one scene out): 85.5 % [80.8, 88.8], +11.4 [+4.5, +16.2] against `merged11z`. Pair agreement of the shipped ordering, full fit, 2382 decided pairs (`analysis-scripts/pairval/validate.py`): all 86.3 %, H 93.2, C 92.9, P 97.9, R 74.8, ISO below 1600 88.5, ISO 6400 and above 87.3; stage A (C alone) 86.0, H 93.2, R 74.1. Spec: `notes/eagle/2026-10-18-merged12-spec.md` (section 9, v2). Everything below this section describes `merged11z` and is kept as history.

## What it measures

The probability that the frame is sharp, given five RAW box readings, the frame's own noise, and (for complete bursts) two burst-relative terms. It is one logistic model: each reading is standardised, weighted, and its weight shifts with the noise level, so that the model leans on edge steepness where the frame is clean and on burst-relative detail where it is noisy. No JPEG pixel enters the score, except the fallback described below.

## Inputs and code

The logit is `bias + w_noise * Ln + sum over inputs of (w + w' * Ln) * z`, where `z = clip((x - mu) / sd, -6, 6)` and a missing reading is replaced by its median. Constants of the main model:

| Constant | Value |
|---|---|
| bias | 0.2804 |
| w_noise | 0.4315 |
| s0 | 2.1004 |
| Ln range (lo, hi) | -0.2109, 2.0895 |

| Input | w | w' (times Ln) | median | mu | sd | Page |
|---|---|---|---|---|---|---|
| `fa_p` | 0.4185 | 0.1574 | 0.2615 | 0.3265 | 0.2524 | [detail-contrast.md](detail-contrast.md) |
| `fa_tile75` | 1.3291 | -0.6722 | 0.2068 | 0.2044 | 0.0479 | [tile-steepness.md](tile-steepness.md) |
| `lum_r2post` | 1.1642 | 0.0836 | -0.6454 | -0.7495 | 0.3965 | [raw-detail.md](raw-detail.md) |
| `lum_z2_log10` | 0.1397 | 0.2819 | 2.2086 | 2.0480 | 0.7762 | [raw-detail.md](raw-detail.md) |
| `x_E` | 0.0655 | 0.0272 | -0.3930 | -0.3621 | 0.5552 | [raw-edge-width.md](raw-edge-width.md) |

`Ln = clip(log2(sn_ref / s0), lo, hi)` with `sn_ref` the reference-exposure noise of the frame since `merged12n` (`rb_sn`, the RAW noise of the box, before; [raw-noise-term.md](raw-noise-term.md)). A two-feature JPEG model (J5) runs only when no RAW Box noise exists: a file that is not a CR3, a failed decode, or a box under 32 px.

## Where it enters the score

It is the score. On top of the logit, for complete bursts, two burst terms are added (Burst Registration): the Registered Green Detail term (weight 2.19, [green-detail.md](green-detail.md)) and the Burst Octaves term (weight 5.27, ramped in from Ln 0.60, [band-ladder.md](band-ladder.md)). A frame's level comes from the probability: sharp at 0.82 or more, likely at 0.45 or more, else unsure ([blur-scale-and-levels.md](blur-scale-and-levels.md)). Withheld levels: *noedge* (no edge tile, [tile-steepness.md](tile-steepness.md)), *overnoise* (no edge and noise above the [Noise Ceiling](noise-ceiling.md)), *nodata*. An optional user overlay (`uw`, User Fusion) re-weights four noise bands; it is off by default and is not covered here.

## Strengths and weaknesses

- **Strong at low ISO and on field bursts.** 87.8 % below ISO 1600 and 74.8 % on field set R. It is the highest reading below ISO 1600, but on R the single reading `lum_z2_log10` (77.2 %) is higher.
- **Strong where a hard edge exists.** On `outline-sky` it reaches 80.4 % and on C-range gap pairs 98.0 %.
- **Weak on high-ISO stacks.** 69.0 % on set H. Its base logit alone is at chance there (50.2 %): the five box inputs carry almost no information at ISO 6400 and above. The lift from 50.2 % to 69.0 % comes from the burst terms, and the Burst Octaves term in them is clipped to a small range.
- **The sharp end is blunt.** On sharp-pair sets C-sharp and P-sharp (frames within 1 to 2 px of focus) it reaches 85.4 % and 90.5 %; no reading separates those pairs reliably.
- **`lum_r2post` costs it accuracy.** The input is anti-informative on stacks with outlines (see [raw-detail.md](raw-detail.md)); dropping it, with no refit, adds 9.2 points overall.
- **Field bursts at 64 to 77 % for every reading** cap it too; the owner's own repeat agreement there is 77 %.
- **R is in-sample.** The burst-term weights were fitted on the picks behind set R, so 74.8 % on R is optimistic.

## By set

| Set | Pairs / clusters | `logit_crop` agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| H | 1108 / 6 | 69.0 [66.7, 72.4] | 69.0 [66.7, 72.4] | - |
| C-full | 128 / 6 | 79.7 [73.1, 83.9] | 79.7 [73.1, 83.9] | - |
| C-range | 99 / 9 | 98.0 [94.8, 100.0] | 98.0 [94.8, 100.0] | - |
| C-sharp | 96 / 9 | 85.4 [78.0, 93.3] | 85.4 [78.0, 93.3] | - |
| P-range (few) | 24 / 6 | 95.8 [83.3, 100.0] | 95.8 [83.3, 100.0] | - |
| P-sharp (few) | 21 / 7 | 90.5 [81.0, 100.0] | 90.5 [81.0, 100.0] | - |
| R | 903 / 43 | 74.8 [70.4, 79.4] | 74.8 [70.4, 79.4] | - |
| C+P held out | 371 / 16 | 87.6 [82.9, 93.8] | 87.6 [82.9, 93.8] | - |
| all sets | 2382 / 65 | 74.1 [71.1, 78.2] | 74.1 [71.1, 78.2] | - |

## By ISO band

| ISO band | Pairs / clusters | `logit_crop` agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| <1600 | 262 / 16 | 87.8 [82.7, 93.0] | 87.8 [82.7, 93.0] | - |
| 1600-5000 | 562 / 31 | 80.1 [74.6, 85.3] | 80.1 [74.6, 85.3] | - |
| >=6400 | 1558 / 28 | 69.6 [67.2, 72.7] | 69.6 [67.2, 72.7] | - |
| >=6400 without H | 450 / 22 | 71.1 [64.8, 77.0] | 71.1 [64.8, 77.0] | - |

## By content type (agent tags)

| Content tag (agent tag) | Pairs / clusters | `logit_crop` agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| lines | 293 / 15 | 79.5 [76.1, 86.0] | 79.5 [76.1, 86.0] | - |
| outline-sky | 112 / 6 | 80.4 [72.6, 86.2] | 80.4 [72.6, 86.2] | - |
| texture | 473 / 13 | 68.3 [63.3, 74.3] | 68.3 [63.3, 74.3] | - |
| flat-lowcontrast | 155 / 4 | 68.4 [66.2, 70.4] | 68.4 [66.2, 70.4] | - |
| bird-twigs | 135 / 19 | 87.4 [81.6, 92.9] | 87.4 [81.6, 92.9] | - |
| busy-depth | 277 / 4 | 66.8 [59.8, 74.9] | 66.8 [59.8, 74.9] | - |
| feathers (few) | 12 / 2 | 100.0 [100.0, 100.0] | 100.0 [100.0, 100.0] | - |
| field-animal | 903 / 43 | 74.8 [70.4, 79.4] | 74.8 [70.4, 79.4] | - |
| field-bird (few) | 22 / 5 | 100.0 [100.0, 100.0] | 100.0 [100.0, 100.0] | - |

Motion and feathers: untested or too few pairs. The tag `field-animal` is set R.

## Evidence

Protocol, sets and label source: [README.md](README.md) and [pair-ratings.md](pair-ratings.md). Human pair picks only; the 854 set is retired. The tag rows are agent tags.

**Refit pilot (not shipped).** Leave-one-scene-out refit of a burst-centred model on pooled H, C, P and R, paired against the shipped Fusion Score on the same pairs (agreement in points):

| Set | Burst-Relative Refit (F4) minus shipped |
|---|---|
| all sets | +11.2 [+4.3, +15.9] (85.3 against 74.1) |
| H | +22.7 [+18.5, +25.5] |
| C-full | +13.3 [+7.0, +22.1] |
| held-out C+P | +5.4 [-0.3, +10.8] |
| C+P sharp | -0.9 [-6.6, +4.5] |
| R | -0.6 [-3.0, +2.1] |
| ISO below 1600 | +0.8 [-2.6, +4.7] |

All-data weights of the pilot refit (raw units, not shipped): `z_fa_p` -0.18, `z_fa_tile75` +0.76, `z_r2post` -0.05, `z_z2` +1.09, `z_x_E` -0.55; `Ln` times those five: +0.10, -0.01, 0.00, -0.50, +0.37; `x_rel` +2.78, `bl` +3.76, `Ln` times `bl` +0.49, `ln es_n50` +1.46, `Ln` times `ln es_n50` -0.87; the shipped base logit gets 0.04. Within a burst the base logit carries almost nothing once the other terms are in.

No-fit fixes: dropping `lum_r2post` gives +9.2 [+2.8, +13.9] overall (H +20.0, C-full +14.8) but loses on R (-2.3 [-4.2, -0.3]) and below ISO 1600 (-1.5 [-3.1, -0.3]); removing the clips of the burst terms and the Burst Octaves gate gives +5.7 [+1.7, +8.4] (R -1.3 [-2.8, +0.1]). A shuffled-label control of the refit gives 50.3 [48.2, 52.0]. Per-ISO-band weights lose on R and at low ISO and were rejected.

**Difficulty on set R.** Agreement by the size of the owner-implied sharpness gap |du| (log2 px, 884 pairs): at gaps below 0.25 every reading is at 53 to 60 %; at 1.0 to 2.0 (214 pairs) the Fusion Score is at 79.0 [69.3, 89.4], Burst Octaves 68.2, Green Detail 79.0 and `lum_z2_log10` 86.7. Burst Octaves's loss on field bursts is therefore not a near-tie effect.

## Open questions and history

`merged10` was fitted by L2 logistic regression (lambda 5) on the retired 854 set (leave-one-burst-out AUC 0.914 [0.884, 0.938]); `merged11` refit on the Box Shrink grey and moved the Noise Ceiling to about 8.9. The burst terms were added from the owner's pair picks (see [green-detail.md](green-detail.md) and [band-ladder.md](band-ladder.md)). Open: whether to ship the burst-centred refit, which needs a held-out test on newly rated bursts first (a 40-burst validation set is prepared for that); how to gate Burst Octaves on field bursts; and the absolute level, which the pair fit cannot see (the intercept and `w_noise` are not identified by pairs). On set R, the shipped logit places frames across bursts best (leave-one-burst-out Spearman 0.693 [0.563, 0.800], against 0.652 [0.492, 0.787] for a two-part model and 0.361 [0.174, 0.579] for a pure pair-strength). Sources: [../../notes/eagle/2026-10-18-refit-design.md](../../notes/eagle/2026-10-18-refit-design.md), [../../notes/2026-10-10-fusion-calibration-spike.md](../../notes/2026-10-10-fusion-calibration-spike.md), [../../notes/2026-10-14-r1-weights-final.md](../../notes/2026-10-14-r1-weights-final.md).
