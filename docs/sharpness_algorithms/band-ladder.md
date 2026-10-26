# Burst Octaves (`bl_rel`, `bl_term`)

Formerly Band Ladder (renamed 2026-10-18; the file name, the code ids and the `bl_*` columns keep the old name).

[Index](README.md) · code: `field/bandladder.py` (`tile_features`, `window_tile_features`, `rb_x`, burst term), columns `bl_x`, `bl_rel`, `bl_term` · version constant `BL_V` = `rb1` (Region-Balanced), switch `MAGPIE_BL=0`

## What it measures

How the in-band energy of the scene is spread across scales, and how a frame compares with the rest of its burst. It reads the G1 x G2 cross of the two green planes (so the noise cancels), and the energy is read in five difference-of-Gaussian octaves (sigma 0.5 to 16 plane px). A sharp frame has energy in the fine octaves; a blurred one has it only in the coarse ones. The Region-Balanced version (`rb1`) reads 2 x 2 tiles of 72 plane px over a 144 plane-px zone. `bl_x` is the frame's reading and `bl_rel` is `bl_x` minus the burst median: it is **burst-relative by design**, and a frame alone has no meaning.

## Inputs and code

The RAW Bayer window of the judged zone. The pair tables on this page score `bl_rel` over the judged frames only; the runtime centres on the burst median of every registered frame of the burst, which changes a pair difference only through the median.

## Where it enters the score

As an input of the [Fusion Score](fusion-score.md) (`merged12n`), not as a logit shift. The model reads `bl = bl_rel / 5` (`TERM_SCALE`, `field/regdetail.py:49-52`), ungated (no noise ramp) and unclipped, as two terms of the burst-centred term C of stage A: `bl` with weight 3.9406 and `bl x Ln` with weight 0.4205 (`STAGE_A` and `PHI`, `field/merged.py:220-256`). Stage B puts C into the blur estimate with -0.2599, so the effective weight is about **2.52 + 0.27 Ln logit per unit of `bl`** (the stage-A weight times the stage-B slope, plus the interaction with `Ln`; the helper `merged.weight_at` that printed it was removed 2026-10-26): 2.46 at `Ln` -0.21, 3.08 at `Ln` 2.09. A frame with no Burst Octaves reading contributes 0 to C. The weights were fitted on the owner's pair picks (`merged12`), which include the picks behind sets H and R, so **H and R are in-sample for this term**, and the tile size was chosen partly on H. The old shift `bl_term x W_TERM` (5.27, ramped in above `Ln` 0.60 by `GATE_LN0`, `TERM_MIN`/`TERM_MAX` -0.6/0.5, `field/bandladder.py:48-51`) is legacy; `bl_term` is a display column only. Notes: [../../notes/2026-10-15-bl-weight-fit.md](../../notes/2026-10-15-bl-weight-fit.md), [../../notes/2026-10-15-bl-weight-refit.md](../../notes/2026-10-15-bl-weight-refit.md).

In Subject mode the ladder is read on the registered zone crops of the burst's frames (the registration of Green Detail, centred on each frame's own zone) with each frame's noise line, and the burst median is taken over the frames that have a zone reading; frames the subject is not in are left out. The numbers on this page are AF-box numbers; the zone readings are not evaluated separately here.

## Strengths and weaknesses

- **The best single reading on the static focus stacks.** 93.7 % on set H, 94.7 % on C, 91.5 % on P (47 pairs). Two caveats, both in the biases of the sets: H is partly in-sample, and the gap-mode pairs of C and P were chosen by Burst Octaves itself.
- **The best single reading at high ISO.** 86.2 % at 6400 and above (Fusion Score 86.4 %, paired difference -0.2 [-1.5, +1.0]); the band is mostly set H (1108 of 1600 pairs).
- **Below 5000 it is not the best**: 74.1 % below ISO 1600 and 71.4 % from 1600 to 5000, 4.7 and 8.2 points under the Fusion Score on the same pairs.
- **The weakest of the burst readings on field bursts**: 62.9 % on set R, 7.1 points below the Fusion Score (paired -7.1 [-10.6, -3.8]), and 54.8 % on V2 (62 pairs, wide interval). A moving subject, or a registration that does not follow it, is the suspected cause; that is a guess, not a result.
- **It has no absolute meaning.** It is relative to the burst, so a frame alone, or a burst of one, gets nothing. It cannot replace the absolute level.
- **Not noise-limited the way the box readings are**: on the ISO 6400 to 51200 stacks of set H it is at 93.7 %, where the box readings are lower (see their pages).

## By set

| Set | Pairs / bursts | bl_rel agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| H | 1108 / 21 | 93.7 [92.2, 95.1] (n 1108) | 93.2 [91.7, 94.7] (n 1108) | +0.5 [-0.8, +1.6] |
| C | 323 / 38 | 94.7 [91.8, 97.0] (n 323) | 93.2 [90.3, 95.9] (n 323) | +1.5 [-0.6, +3.8] |
| P | 47 / 9 | 91.5 [81.4, 98.1] (n 47) | 97.9 [93.9, 100.0] (n 47) | -6.4 [-14.3, +0.0] |
| V1 | 10 / 2 | 70.0 [40.0, 100.0] (n 10) | 70.0 [60.0, 80.0] (n 10) | +0.0 [-40.0, +40.0] |
| V2 | 62 / 18 | 54.8 [40.6, 69.6] (n 62) | 64.5 [51.7, 77.9] (n 62) | -9.7 [-18.8, +0.0] |
| R | 903 / 44 | 62.9 [58.1, 68.2] (n 903) | 70.0 [64.9, 75.6] (n 903) | -7.1 [-10.6, -3.8] |
| all sets | 2453 / 132 | 81.4 [77.1, 85.2] (n 2453) | 83.9 [80.1, 87.1] (n 2453) | -2.6 [-4.5, -0.9] |

## By ISO band

| ISO band | Pairs / bursts | bl_rel agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| <1600 | 301 / 41 | 74.1 [64.6, 84.7] (n 301) | 78.7 [69.6, 87.0] (n 301) | -4.7 [-10.9, +1.2] |
| 1600-5000 | 552 / 40 | 71.4 [63.6, 80.4] (n 552) | 79.5 [72.4, 86.9] (n 552) | -8.2 [-12.7, -3.8] |
| >=6400 | 1600 / 51 | 86.2 [81.4, 90.0] (n 1600) | 86.4 [82.0, 89.8] (n 1600) | -0.2 [-1.5, +1.0] |

Recomputed 2026-10-18 from the owner picks (protocol in [README.md](README.md)). The Fusion Score column is in-sample on H, C, P and R. Content-type tables were removed: the tags were agent tags and cannot be recomputed from the picks.

## Evidence

Owner pair picks; protocol in [README.md](README.md). Rows: all pairs where `bl_rel` exists (it is nearly always defined). High-ISO background: [../../notes/eagle/2026-10-14-extreme-noise-readings.md](../../notes/eagle/2026-10-14-extreme-noise-readings.md), [../../notes/2026-10-14-extreme-iso-dpraw-bandladder.md](../../notes/2026-10-14-extreme-iso-dpraw-bandladder.md).

## Open questions and history

`rb1` replaced the earlier ladder. `merged12` moved the term into the burst-centred term C, with a positive `Ln` interaction and without the noise gate or the clip (see above). The open lever for field bursts is a label-free gate that lowers the term's weight when a burst registers badly or the subject moves; it is untested. Stale text in the code, not fixed here (docs only): the docstring of `field/bandladder.py` (line 7) still says "its bl_term enters the Fusion logit ... (W_TERM, ramped in above GATE_LN0)", and `W_TERM`, `GATE_LN0`, `GATE_LNW` (lines 48-51) are legacy constants that the model no longer reads.
