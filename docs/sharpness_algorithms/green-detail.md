# Green Detail and Burst Registration (`gd_z`, `x_rel`)

[Index](README.md) · code: sharplib export `sharp_raw_mosaic_green_detail` through `field/rgdlib.py`; `field/regdetail.py` (`read_gd`, `region_gd`, `plan_burst`, `register_frame`, `burst_term`, `apply`), export `sharp_match_part` · version constant `RGD_V` = `rgd7`, switch `MAGPIE_RGD=0`

## What it measures

**Green Detail** is the fine-detail power of the two green planes above their noise on a 480 px crop. G2 is shifted onto the G1 positions (half-pixel Lanczos shift), the two are summed, and a high-pass (sigma 1 plane px) keeps the in-band detail of about 0.1 to 0.25 cycles per sensor pixel. The expected noise power, from the frame's own noise line (Frame Noise and Dark Strip), is subtracted and the rest divided by it, over the pixels free of clipping. It is dimensionless, about 0 on noise, and falls with blur. `gd_z` is that value.

**Burst Registration** finds the same 480 px of scene in every frame of a burst, so that a burst-relative reading measures blur and not a change of content. The reference is the frame with the highest Fusion Score p before this step; every other frame is matched to it by low-passed normalised correlation (accepted at score 0.7 or more and correlation 0.5 or more; the crop moves by an even number of sensor pixels, with no resampling). **Registered Green Detail** is then `x_rel = ln(max(gd_z, 0) + 0.1)` minus the burst median over the registered frames, clipped to [-2, +1].

## Inputs and code

The RAW Bayer window of the registered crop; the frame noise model; the burst's other frames. Columns `gd_z` and (per burst) `x_rel`, cached in `regdetail-<hash>.json`. The registration pass runs after the first pass of a folder.

## Where it enters the score

As a burst term added to the logit of the [Fusion Score](fusion-score.md): `2.19 * x_rel` (`regdetail.W_TERM`). A frame that does not register, a burst with fewer than two registered frames, and a burst not yet fully registered keep the Fusion Score alone. The weight was fitted on the owner's pair picks of 2026-10-15 (1219 pairs in 39 bursts, ISO 400 to 12800; [../../notes/2026-10-15-registered-green-detail-spec.md](../../notes/2026-10-15-registered-green-detail-spec.md)), and those picks include the pairs of set R.

In Subject mode the same registration runs on the subject zone crops (Target ROI): each zone frame's crop is centred on its own zone, up to 480 px or the zone's size, the reference is the zone frame with the highest p, the thresholds are the same, and the readings are cached under their own zone key, so the AF-box readings are kept. The numbers on this page are AF-box numbers; the zone readings are not evaluated separately here.

## Strengths and weaknesses

- **Robust everywhere, never the best.** Between 73.6 % and 100 % on every set with enough pairs; it never leads on stacks (Band Ladder does).
- **Good on field bursts**: 73.6 % on set R, close to the Fusion Score (74.8 %), ahead of every box reading and behind only `lum_z2_log10` (77.2 %) among the single readings.
- **Good on high-ISO stacks**: 76.1 % on set H and 74.2 % at 6400 and above, where the box readings are at 50 to 69 %.
- **Strong on C-range gap pairs** (100.0 %) and on bird with twigs and `lines` (88.9 % and 80.2 %); weaker on `texture` (74.2 %) and `busy-depth` (76.9 %).
- **Needs registration.** Without a matched crop the burst term is absent. A burst whose frames cannot be registered gets no Registered Green Detail.
- **In-sample on R.** The weight 2.19 was fitted partly on the picks behind set R, so R is not a clean test of the term.
- **The table is the raw reading.** The tables compare `gd_z` of the two frames of a pair; the term in the score is relative to the burst median, which a pair difference does not change except through the clip.

## By set

| Set | Pairs / clusters | `gd_z` agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| H | 1108 / 6 | 76.1 [71.0, 80.9] | 69.0 [66.7, 72.4] | +7.1 [+1.3, +13.2] |
| C-full | 128 / 6 | 86.7 [78.4, 92.6] | 79.7 [73.1, 83.9] | +7.0 [+2.4, +12.6] |
| C-range | 99 / 9 | 100.0 [100.0, 100.0] | 98.0 [94.8, 100.0] | +2.0 [+0.0, +5.2] |
| C-sharp | 96 / 9 | 84.4 [77.8, 91.3] | 85.4 [78.0, 93.3] | -1.0 [-8.3, +5.2] |
| P-range (few) | 24 / 6 | 95.8 [91.7, 100.0] | 95.8 [83.3, 100.0] | +0.0 [-8.3, +16.7] |
| P-sharp (few) | 21 / 7 | 85.7 [66.7, 100.0] | 90.5 [81.0, 100.0] | -4.8 [-19.0, +9.5] |
| R | 903 / 43 | 73.6 [68.6, 79.0] | 74.8 [70.4, 79.4] | -1.1 [-4.5, +2.1] |
| C+P held out | 371 / 16 | 90.0 [87.2, 94.2] | 87.6 [82.9, 93.8] | +2.4 [-2.1, +5.7] |
| all sets | 2382 / 65 | 77.3 [73.6, 81.0] | 74.1 [71.1, 78.2] | +3.3 [-0.5, +6.4] |

## By ISO band

| ISO band | Pairs / clusters | `gd_z` agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| <1600 | 262 / 16 | 85.9 [80.1, 91.1] | 87.8 [82.7, 93.0] | -1.9 [-4.7, +0.9] |
| 1600-5000 | 562 / 31 | 82.0 [75.2, 88.7] | 80.1 [74.6, 85.3] | +2.0 [-1.4, +5.1] |
| >=6400 | 1558 / 28 | 74.2 [69.2, 78.5] | 69.6 [67.2, 72.7] | +4.6 [-0.8, +9.1] |
| >=6400 without H | 450 / 22 | 69.6 [63.0, 76.5] | 71.1 [64.8, 77.0] | -1.6 [-7.8, +3.7] |

## By content type (agent tags)

| Content tag (agent tag) | Pairs / clusters | `gd_z` agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| lines | 293 / 15 | 80.2 [74.8, 87.3] | 79.5 [76.1, 86.0] | +0.7 [-4.1, +6.3] |
| outline-sky | 112 / 6 | 87.5 [77.5, 94.6] | 80.4 [72.6, 86.2] | +7.1 [+2.0, +13.6] |
| texture | 473 / 13 | 74.2 [67.6, 82.2] | 68.3 [63.3, 74.3] | +5.9 [-1.5, +14.4] |
| flat-lowcontrast | 155 / 4 | 81.9 [76.6, 87.9] | 68.4 [66.2, 70.4] | +13.5 [+6.2, +19.7] |
| bird-twigs | 135 / 19 | 88.9 [85.2, 92.6] | 87.4 [81.6, 92.9] | +1.5 [-2.9, +6.0] |
| busy-depth | 277 / 4 | 76.9 [75.1, 79.4] | 66.8 [59.8, 74.9] | +10.1 [+0.8, +18.2] |
| feathers (few) | 12 / 2 | 91.7 [83.3, 100.0] | 100.0 [100.0, 100.0] | -8.3 [-16.7, +0.0] |
| field-animal | 903 / 43 | 73.6 [68.6, 79.0] | 74.8 [70.4, 79.4] | -1.1 [-4.5, +2.1] |
| field-bird (few) | 22 / 5 | 100.0 [100.0, 100.0] | 100.0 [100.0, 100.0] | +0.0 [+0.0, +0.0] |

## Evidence

Owner pair picks; protocol in [README.md](README.md). The pairs here use `gd_z` of each frame of the pair. The table is not the burst term itself; the term's own evidence from the weight fit is on the Pair Rating picks (human, 40 bursts): within-burst pair accuracy 0.760 to 0.779 with the term (+0.019 [+0.007, +0.033], leave-one-burst-out weight, burst-level bootstrap), as stated in the ALGORITHMS.md row. Tags are agent tags.

## Open questions and history

`RGD_V` `rgd7` is the current registration version. The refit pilot gives `x_rel` the weight +2.78 (raw units) with its clip removed, and the removal of the clips together with the Band Ladder gate helped sets H and C-full (the +5.7 no-fit gain) but cost 1.3 points on R. Open: whether the clip [-2, +1] should stay. See [../../notes/2026-10-15-registered-green-detail-spec.md](../../notes/2026-10-15-registered-green-detail-spec.md) and [../../notes/2026-10-15-bl-weight-fit.md](../../notes/2026-10-15-bl-weight-fit.md).
