# Overnoise spike: can the Fusion Score be used above the Noise Ceiling?

Date 2026-10-14. Branch `spike-overnoise`. Research only: no runtime change, no version bump, no verdict.
Brief: the user has 25600 and 51200 stacks; check how the algorithms behave beyond the calibrated noise.

## Data and labels

- Two ladder cards (`old`, `new` = card-1014b, read only), 101 stacks, 4702 labelled frames, runtime merged11u.
- Labels are PHYSICAL blur-disc diameters |c| (px) from the lens focus distance. They are agent-made, not human ratings.
- Noise Ceiling C = 8.94 on `rb_noise_sigma`. Noise bins: below C, 1-1.5 C, 1.5-2 C, above 2 C.
- Frames per ISO: 12800: 916, 25600: 666, 51200: 100.

## Variants

- V0: today. A frame with no edge tile above C is `overnoise` (no p); a frame with a p keeps it, Ln held at hi.
- V1: overnoise frames get fa_tile75 = 0.0859 (the A_min fill of the No-Edge Rule spike), Ln held at hi.
- V2: as V1, and Ln unclipped above the ceiling for every frame (the noise interaction is extrapolated).
- V3_X: ceiling raised to sigma X = 11, 13.4, 17.9, 26.8. Below X as V2; above X as V0 with Ln clipped at log2(X / s0).
- The p formula reproduces mg_p on ok frames (max abs diff 9e-16).

## Can the test see it?

- Frames under 3 px above C: ref 1600-6400: 5; 12800: 9; 25600: 15; 51200: 2.
- Under about 15 for every band except 25600, so recovery rates are weak; 51200 has no power for recovery.
- Many cells rest on one or two stacks, so bootstrap CIs there are degenerate (a zero-width CI is not certainty).

## Numbers (stack bootstrap 95 % CI; n = frames)

- Reference below C (ISO 1600-6400): false sharp (>6 px read sharp or likely) 4.2 % [2.6, 5.9] n 1051; sharp alone 1.1 %; recovery (<3 px) 71.4 % [51.5, 88.6] n 35.
- Today (V0) above C, all ISO: false sharp 3.0 % at 1-1.5 C (n 332), 3.4 % at 1.5-2 C (n 145), 4.5 % above 2 C (n 112). Low by construction: overnoise frames have no level.
- V1 above C: false sharp 21.7 % [13.8, 31.3] (1-1.5 C), 23.4 % [11.9, 34.9] (1.5-2 C), 16.1 % [8.7, 23.3] (above 2 C).
- V2 above C: 22.9 %, 28.3 %, 25.0 % in the same bins.
- Recovery, frames above C, sharp or likely: V0 60.0 % (n 15) at 1-1.5 C; V1 and V2 93.3 % [75.0, 100.0] (n 15).
- 51200 is the worst band: V1 false sharp 53.8 % (1-1.5 C, n 39) and 40.0 % (1.5-2 C, n 55); 2 stacks only.
- 25600: V1 false sharp 23.1 % (1-1.5 C, n 173), V0 0.0 %.
- V3: the ceiling steps 11 and 13.4 keep false sharp at the reference rate only above 2 C (5.4 %, n 112), because the frames above X stay overnoise. At 1-1.5 C the rise already shows at X = 11 (15.1 %).
- Pair accuracy (mg_p, V0 / V1 / V2):
  - 12800, 1.5-2 C: 0.756 / 0.664 / 0.629 (4 stacks, 2920 pairs).
  - 25600, above 2 C: 0.792 / 0.573 / 0.505 (3 stacks, 3039 pairs); paired difference V1-V0 -0.218 [-0.238, -0.188].
  - 25600, 1-1.5 C: 0.545 / 0.584 / 0.585 (8 stacks); V1-V0 +0.038 [-0.098, +0.201].
  - 51200: about 0.50 for every variant (2 stacks); gd_z 0.59, box_std 0.96.
- Other readings (all pairs, above 2 C at 25600): gd_z 0.773, box_std 0.951, raw_ew_share 0.912, against mg_p V0 0.792.
- Pairs with both frames under 6 px: 2 to 24 pairs per cell above C, CIs span 0.4 to 1.0; nothing to read.

## Crops (agent-made |c| labels)

- 25600 stack old_34 (`crops_old_34.png`): a crisp edge gives a usable p even at 2.5 C.
- 51200 stack old_18 (`crops_old_18.png`): a textured scene without a clean edge gets a floor-filled p; V1 reads likely 0.75 and V2 sharp 0.88 on the peak frame; frames at 3.5 to 10 px read unsure.
- 25600 stack old_20 (`crops_old_20.png`): sigma about 9 (near the ceiling); not inspected.

## Human sets (user's grades)

- G (854 graded frames): 21 frames above C, 3 overnoise. All three overnoise frames are graded verysoft and stay low under V1 and V2 (p 0.00 to 0.05). A sharp-graded frame at ISO 10000 (sigma 9.2, overnoise today) is lifted to p 0.96 by V1 and V2.
- N (near-miss set, user grades): 31 frames above C, 1 overnoise (slight, ISO 12800, sigma 16.2; V1 p 0.07, V2 p 0.17).
- Highest ISO in these sets above C is 12800; none at 25600 or 51200. They cannot decide anything.
- The brief's set P was not located separately; the near-miss file is the one used.

## Choices the brief did not fix

- V2 also changes the p of ok frames above C, not only overnoise frames.
- A frame with a missing fa_p keeps the rank_inputs median fill.
- mg_rank of a variant is the variant p when it exists, else the original mg_rank.
- A pair belongs to the bin of the larger sigma of its two frames.
- V3 ceilings 11, 13.4, 17.9, 26.8; fa_tile75 floor fill 0.0859.

## Files and commands

- Scripts in `analysis-scripts/overnoise/` (throwaway): `01_table.py`, `02_report.py`, `03_crops.py`, `04_human.py`.
- Outputs in `$MAGPIE_DATA/_scratch/overnoise/`: `table_old.csv`, `table_new.csv`, `results_old_new.md`, `results_old.md`, `results_new.md`, `human.md`, `crops_*.png`.
- Run per card: `python analysis-scripts/overnoise/01_table.py <card dir> <name>`; then `02_report.py old new`; `03_crops.py old <card dir> <stack ids>`; `04_human.py`.

## Warnings

- Agent labels, not human ratings. The human check is 3 to 4 frames.
- 51200 rests on 2 stacks and 2 frames under 3 px.
- The card-1014b field-out rows were read while the sibling job might have been finishing.
