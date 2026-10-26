# Green Detail and Burst Registration (`gd_z`, `x_rel`)

[Index](README.md) · code: sharplib export `sharp_raw_mosaic_green_detail` through `field/rgdlib.py`; `field/regdetail.py` (`read_gd`, `region_gd`, `plan_burst`, `register_frame`, `burst_term`, `apply`), export `sharp_match_part` · version constant `RGD_V` = `rgd7`, switch `MAGPIE_RGD=0`

## What it measures

**Green Detail** is the fine-detail power of the two green planes above their noise on a 480 px crop. G2 is shifted onto the G1 positions (half-pixel Lanczos shift), the two are summed, and a high-pass (sigma 1 plane px) keeps the in-band detail of about 0.1 to 0.25 cycles per sensor pixel. The expected noise power, from the frame's own noise line (Frame Noise and Dark Strip), is subtracted and the rest divided by it, over the pixels free of clipping. It is dimensionless, about 0 on noise, and falls with blur. `gd_z` is that value.

**Burst Registration** finds the same 480 px of scene in every frame of a burst, so that a burst-relative reading measures blur and not a change of content. The reference is the frame with the highest Fusion Score p before this step; every other frame is matched to it by low-passed normalised correlation (accepted at score 0.7 or more and correlation 0.5 or more; the crop moves by an even number of sensor pixels, with no resampling). **Registered Green Detail** is then `x_rel = ln(max(gd_z, 0) + 0.1)` minus the burst median over the registered frames, clipped to [-2, +1].

## Inputs and code

The RAW Bayer window of the registered crop; the frame noise model; the burst's other frames. Columns `gd_z` and (per burst) `x_rel`, cached in `regdetail-<hash>.json`. The registration pass runs after the first pass of a folder.

## Where it enters the score

As an input of the [Fusion Score](fusion-score.md) (`merged12n`), not as a logit shift. The reading is turned into `xrel = ln(max(gd_z, 0) + 0.1)` (`field/merged.py:432-439`, `PHI` at `merged.py:220-256`), centred on its median over the frames of the burst that have a reading, and enters the burst-centred term C of stage A with the fitted weight `STAGE_A[6] = 2.9018`. Stage B puts C into the blur estimate with -0.2599, so the effective weight is -K_SLOPE x -0.2599 x 2.9018, about **1.85 logit per unit of xrel** (the stage-A weight times the stage-B slope, plus the interaction with `Ln`; the helper `merged.weight_at` that printed it was removed 2026-10-26). There is no interaction with the noise coordinate `Ln` (the other two Detail readings have one; xrel has none in `PHI`), no clip, no noise gate and no minimum burst count: a missing reading contributes 0 and a single reading is its own median (`field/regdetail.py:40-47`). A frame that does not register has no reading; a burst that is not yet fully registered keeps the score without it. The old logit shift `2.19 * x_rel` (`regdetail.W_TERM`, `regdetail.py:87`) and the clip to [XREL_MIN, XREL_MAX] are legacy: `gd_rel` is a display column only (`regdetail.py:45-47`).

The weights of `merged12` were fitted on the owner's pair picks (set R and earlier sets), so the Fusion Score is in-sample there.

In Subject mode the same registration runs on the subject zone crops (Target ROI): each zone frame's crop is centred on its own zone, up to 480 px or the zone's size, the reference is the zone frame with the highest p, the thresholds are the same, and the readings are cached under their own zone key, so the AF-box readings are kept. The numbers on this page are AF-box numbers; the zone readings are not evaluated separately here.

## Strengths and weaknesses

- **Steady everywhere, never the best.** 73.8 % to 78.1 % in the three ISO bands (all sets 75.2 %); it does not lead on stacks (Burst Octaves does: 93.7 % on H against 76.1 %).
- **Field bursts: 68.8 % on set R**, 1.2 points under the Fusion Score on the same pairs (70.0 %; paired difference -1.2 [-4.5, +1.8], not different), and above Burst Octaves there (62.9 %).
- **High-ISO stacks: 76.1 % on set H and 73.8 % at 6400 and above**, where the box readings are mostly lower (see the tables of the other pages).
- **Card stacks and pulses: 90.1 % on C, 91.5 % on P (47 pairs).** V1 has 10 pairs and V2 62 (69.4 %); read those as small samples.
- **Needs registration.** Without a matched crop the term is absent; a burst whose frames cannot be registered has no Green Detail.
- **In-sample on R.** The weight was fitted partly on the picks behind set R, so R is not a clean test of the term.
- **The table is the raw reading.** The tables compare `gd_z` of the two frames of a pair; the term in the score is relative to the burst median and takes the log, which does not change which frame of a pair is higher.

## By set

| Set | Pairs / bursts | gd_z agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| H | 1108 / 21 | 76.1 [72.3, 79.7] (n 1108) | 93.2 [91.7, 94.7] (n 1108) | -17.1 [-20.9, -13.5] |
| C | 323 / 38 | 90.1 [86.3, 93.5] (n 323) | 93.2 [90.3, 95.9] (n 323) | -3.1 [-7.2, +0.0] |
| P | 47 / 9 | 91.5 [83.7, 100.0] (n 47) | 97.9 [93.9, 100.0] (n 47) | -6.4 [-12.0, -1.8] |
| V1 | 10 / 2 | 40.0 [20.0, 60.0] (n 10) | 70.0 [60.0, 80.0] (n 10) | -30.0 [-60.0, +0.0] |
| V2 | 62 / 18 | 69.4 [56.9, 81.2] (n 62) | 64.5 [51.7, 77.9] (n 62) | +4.8 [-2.2, +12.7] |
| R | 903 / 44 | 68.8 [63.2, 74.6] (n 903) | 70.0 [64.9, 75.6] (n 903) | -1.2 [-4.5, +1.8] |
| all sets | 2453 / 132 | 75.2 [72.3, 78.1] (n 2453) | 83.9 [80.1, 87.1] (n 2453) | -8.7 [-11.5, -5.6] |

## By ISO band

| ISO band | Pairs / bursts | gd_z agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| <1600 | 301 / 41 | 77.4 [68.7, 85.5] (n 301) | 78.7 [69.6, 87.0] (n 301) | -1.3 [-5.6, +3.0] |
| 1600-5000 | 552 / 40 | 78.1 [70.4, 86.3] (n 552) | 79.5 [72.4, 86.9] (n 552) | -1.4 [-3.5, +0.8] |
| >=6400 | 1600 / 51 | 73.8 [70.3, 77.0] (n 1600) | 86.4 [82.0, 89.8] (n 1600) | -12.6 [-16.2, -8.7] |

Recomputed 2026-10-18 from the owner picks (protocol in [README.md](README.md)). The Fusion Score column is in-sample on H, C, P and R. Content-type tables were removed: the tags were agent tags and cannot be recomputed from the picks.

## Evidence

Owner pair picks; protocol in [README.md](README.md). The pairs here use `gd_z` of each frame of the pair. The table is not the burst term itself; the term's own evidence from the weight fit is on the Pair Rating picks (human, 40 bursts): within-burst pair accuracy 0.760 to 0.779 with the term (+0.019 [+0.007, +0.033], leave-one-burst-out weight, burst-level bootstrap), as stated in the ALGORITHMS.md row, a figure from the fit of 2026-10-15 that was not recomputed here.

## Open questions and history

`RGD_V` `rgd7` is the current registration version. Until `merged11z` the term was a logit shift `2.19 * x_rel` with the clip [-2, +1] and, for Burst Octaves, a noise gate; `merged12` moved both readings into the burst-centred term C, unclipped and ungated (`field/regdetail.py:40-52`). The refit history is in [../../notes/2026-10-15-registered-green-detail-spec.md](../../notes/2026-10-15-registered-green-detail-spec.md) and [../../notes/2026-10-15-bl-weight-fit.md](../../notes/2026-10-15-bl-weight-fit.md). Open: Green Detail has no `Ln` interaction in the model; whether one helps was not tested here.
