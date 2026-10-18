# Band Ladder (`bl_rel`, `bl_term`)

[Index](README.md) · code: `field/bandladder.py` (`tile_features`, `window_tile_features`, `rb_x`, burst term), columns `bl_x`, `bl_rel`, `bl_term` · version constant `BL_V` = `rb1` (Region-Balanced), switch `MAGPIE_BL=0`

## What it measures

How the in-band energy of the scene is spread across scales, and how a frame compares with the rest of its burst. It reads the G1 x G2 cross of the two green planes (so the noise cancels), and the energy is read in five difference-of-Gaussian octaves (sigma 0.5 to 16 plane px). A sharp frame has energy in the fine octaves; a blurred one has it only in the coarse ones. The Region-Balanced version (`rb1`) reads 2 x 2 tiles of 72 plane px over a 144 plane-px zone. `bl_x` is the frame's reading and `bl_rel` is `bl_x` minus the burst median: it is **burst-relative by design**, and a frame alone has no meaning.

## Inputs and code

The RAW Bayer window of the judged zone. The pair tables on this page score `bl_rel` over the judged frames only; the runtime uses every registered frame of the burst, which changes a pair difference only through the clip.

## Where it enters the score

As a burst term added to the logit of the [Fusion Score](fusion-score.md): `bl_term = clip(bl_rel / 5, -0.6, 0.5)` (`TERM_SCALE` 5.0), times the weight 5.27 (`bandladder.W_TERM`). It is gated by noise: ramped from 0 at `Ln` 0.60 (`GATE_LN0`) to full weight at `Ln` 0.85 (`GATE_LNW` 0.25), so below `Ln` 0.60 the score is exactly the one without the term. The weight was fitted on the owner's pair picks of 2026-10-15 (1219 pairs, 39 bursts, ISO 400 to 12800; of those, the high-ISO series at ISO 6400 to 51200 gave 340 picks). Those picks overlap sets H and R, so **H and R are in-sample for this term**; and the tile size was chosen partly on H. Notes: [../../notes/2026-10-15-bl-weight-fit.md](../../notes/2026-10-15-bl-weight-fit.md), [../../notes/2026-10-15-bl-weight-refit.md](../../notes/2026-10-15-bl-weight-refit.md).

In Subject mode the ladder is read on the registered zone crops of the burst's frames (the registration of Green Detail, centred on each frame's own zone) with each frame's noise line, and the burst median is taken over the frames that have a zone reading; frames the subject is not in are left out. The numbers on this page are AF-box numbers; the zone readings are not evaluated separately here.

## Strengths and weaknesses

- **The best reading on every static focus stack.** 93.7 % on set H, 94.5 % on C-full, 100.0 % on C-range and P-range, 87.5 % on C-sharp. Two caveats, both in the biases of the sets: H is partly in-sample, and the C-gap and P gap pairs were chosen by Band Ladder itself.
- **The best reading at high ISO.** 86.6 % at 6400 and above; and on the sets that are not H (`>=6400` without H) it is 69.3 %, which is a little below the Fusion Score there (71.1 %) and about level with the other readings. Most of its high-ISO advantage is set H.
- **The best reading on every content tag except the field sets**: 93 to 95.5 % on `lines`, `texture`, `flat-lowcontrast`, `outline-sky`, `bird-twigs` and `busy-depth`. The tags are agent tags and several rest on one to four clusters.
- **The weakest on field bursts**: 64.2 % on set R, 10.5 points below the Fusion Score (paired), and 79.4 % below ISO 1600, mostly R. The gap is not a near-tie effect: at an owner-implied gap of 1 to 2 log2 px the reading is at 68.2 % against 79.0 % for the Fusion Score. A moving subject, or a registration that does not follow it, is the suspected cause; that is a guess, not a result.
- **It has no absolute meaning.** It is relative to the burst, so a frame alone, or a burst of one, gets nothing. It cannot replace the absolute level.
- **Not noise-limited the way the box readings are**: on the ISO 6400 to 51200 stacks of set H it is at 93.7 % where the box readings sit at 46 to 69 %.

## By set

| Set | Pairs / clusters | `bl_rel` agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| H | 1108 / 6 | 93.7 [93.0, 94.6] | 69.0 [66.7, 72.4] | +24.7 [+21.2, +27.4] |
| C-full | 128 / 6 | 94.5 [90.4, 97.8] | 79.7 [73.1, 83.9] | +14.8 [+9.7, +21.6] |
| C-range | 99 / 9 | 100.0 [100.0, 100.0] | 98.0 [94.8, 100.0] | +2.0 [+0.0, +5.2] |
| C-sharp | 96 / 9 | 87.5 [84.9, 91.9] | 85.4 [78.0, 93.3] | +2.1 [-3.6, +9.7] |
| P-range (few) | 24 / 6 | 100.0 [100.0, 100.0] | 95.8 [83.3, 100.0] | +4.2 [+0.0, +16.7] |
| P-sharp (few) | 21 / 7 | 85.7 [66.7, 100.0] | 90.5 [81.0, 100.0] | -4.8 [-19.0, +9.5] |
| R | 903 / 43 | 64.2 [59.6, 69.0] | 74.8 [70.4, 79.4] | -10.5 [-14.3, -6.7] |
| C+P held out | 371 / 16 | 93.8 [91.7, 95.4] | 87.6 [82.9, 93.8] | +6.2 [+0.0, +11.8] |
| all sets | 2382 / 65 | 82.5 [75.0, 87.0] | 74.1 [71.1, 78.2] | +8.5 [-1.2, +14.7] |

## By ISO band

| ISO band | Pairs / clusters | `bl_rel` agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| <1600 | 262 / 16 | 79.4 [68.7, 89.3] | 87.8 [82.7, 93.0] | -8.4 [-15.8, -1.2] |
| 1600-5000 | 562 / 31 | 72.6 [64.6, 81.1] | 80.1 [74.6, 85.3] | -7.5 [-13.2, -1.3] |
| >=6400 | 1558 / 28 | 86.6 [78.4, 90.8] | 69.6 [67.2, 72.7] | +17.1 [+7.9, +22.0] |
| >=6400 without H | 450 / 22 | 69.3 [61.2, 78.0] | 71.1 [64.8, 77.0] | -1.8 [-8.1, +5.0] |

## By content type (agent tags)

| Content tag (agent tag) | Pairs / clusters | `bl_rel` agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| lines | 293 / 15 | 93.9 [91.4, 96.4] | 79.5 [76.1, 86.0] | +14.3 [+7.7, +17.4] |
| outline-sky | 112 / 6 | 95.5 [90.7, 99.0] | 80.4 [72.6, 86.2] | +15.2 [+8.9, +22.2] |
| texture | 473 / 13 | 93.9 [91.3, 96.5] | 68.3 [63.3, 74.3] | +25.6 [+20.4, +29.6] |
| flat-lowcontrast | 155 / 4 | 92.3 [90.1, 95.3] | 68.4 [66.2, 70.4] | +23.9 [+22.3, +25.3] |
| bird-twigs | 135 / 19 | 93.3 [90.2, 96.4] | 87.4 [81.6, 92.9] | +5.9 [+0.7, +12.0] |
| busy-depth | 277 / 4 | 93.5 [90.6, 96.0] | 66.8 [59.8, 74.9] | +26.7 [+19.3, +34.8] |
| feathers (few) | 12 / 2 | 91.7 [83.3, 100.0] | 100.0 [100.0, 100.0] | -8.3 [-16.7, +0.0] |
| field-animal | 903 / 43 | 64.2 [59.6, 69.0] | 74.8 [70.4, 79.4] | -10.5 [-14.3, -6.7] |
| field-bird (few) | 22 / 5 | 95.5 [75.0, 100.0] | 100.0 [100.0, 100.0] | -4.5 [-25.0, +0.0] |

## Evidence

Owner pair picks; protocol in [README.md](README.md). Rows: all pairs where `bl_rel` exists (it is nearly always defined). Tags are agent tags. High-ISO background: [../../notes/eagle/2026-10-14-extreme-noise-readings.md](../../notes/eagle/2026-10-14-extreme-noise-readings.md), [../../notes/2026-10-14-extreme-iso-dpraw-bandladder.md](../../notes/2026-10-14-extreme-iso-dpraw-bandladder.md).

## Open questions and history

`rb1` replaced the earlier ladder. In the refit pilot, with the noise gate and the clip removed, the term gains H and C-full and loses a little on set R; the pilot's ungated, unclipped variant is part of the +5.7 no-fit gain (R -1.3 [-2.8, +0.1]) and the burst-centred refit (F4) keeps the term with a weight of +3.76 and a positive `Ln` interaction (+0.49). The open lever for field bursts is a label-free gate that lowers the term's weight when a burst registers badly or the subject moves; it is untested. Two stale texts to fix elsewhere: the docstring of `field/bandladder.py` still says the reading "never moves mg_p" (it now does), and the ALGORITHMS.md row of Green Detail still says the Band Ladder weight is 0.0. The shipped value is 5.27.
