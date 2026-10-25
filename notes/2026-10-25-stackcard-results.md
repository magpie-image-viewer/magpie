# Stack card 2026-10-25: per-algorithm falloff with the owner labels (results, no verdict)

Author: sparrow (agent). Branch `sparrow-stackcard-x0`. Analysis only: no runtime file and no version constant changed.
Score version of every number: `ps12|t34|merged27|g22|rgd7` (AF zone) and `...|c480` (centre 480 ROI), recomputed from the RAWs of the card by `score_card.py`.

## Label sources

1. Primary: per stack x0 = the peak frame of Burst Octaves (`bl_rel`). Owner, 2026-10-25: "I agree with Band Octaves in all if not most of these stacks so you can use that as a frame of reference. I see that some of the sharpest frames land on frames 0 to 3." A peak beyond frame 3 flags the stack and keeps it out of the primary tables. Burst Octaves is the label source, so it has no statistics in the primary tables. Per-stack x0 and flags: `analysis-scripts/stackcard/labels.json`, key `x0_bl_rel` (written by `xzero_card.py`). Burst Octaves is identical in both ROIs (read on the 480 px square at the box centre; max |AF - c480| = 0).
2. Secondary: the fixed owner label, frames 1 and 2 (owner: "Frames 1-2 are actually consistently the sharpest of the bunch, perhaps Canon focus stacking does a step back of the autofocus before the stack begins?"). Same columns, all 45 kept stacks.
3. Exclusion: the 15 stacks with ISO < 800 (owner: "We should probably skip the ISO <800 stacks, motion smear."): stacks 1, 2, 3, 4, 5, 11, 12, 18, 24, 31, 32, 38, 46, 47, 54, ISO 100 and 400, shutter 1/6 to 1/90. Listed in `labels.json` under `excluded`. Stack 4 (2 frames) was already out.

## Stacks

- 45 kept stacks (900 frames), 44 in the primary tables. Flagged: stack 37 (S4, ISO 51200), Burst Octaves peak at frame 4.
- Kept per ISO band: all 45, `<1600` 3 (ISO 800 only, wide CIs), `1600-5000` 9, `>=6400` 33 (32 in the primary tables).
- Kept per scene (agent-inferred scenes): S0 5, S1 5, S2 5, S3 6, S4 5, S5 7, S6 6, S7 6.
- Primary x0 histogram (44 stacks): frame 0: 4, frame 1: 13, frame 2: 23, frame 3: 4. No ties.

## Primary table (x0 = Burst Octaves peak), 44 stacks, AF zone / centre 480, bootstrap unit the stack, 400 draws, 95 % CI

peak in G = the reading's maximum is on the stack's x0 frame; within 1 = within 1 frame of x0; rho = Spearman vs minus index from x0 on (median); AUC = P(x0 value > frame >= 6 value), pooled, fixed threshold; range = median first frame after x0 within 10 % of the stack min-max range above its floor.

| reading | peak in G AF | peak in G c480 | within 1 AF | within 1 c480 | rho AF | rho c480 | AUC AF | AUC c480 | range AF / c480 |
|---|---|---|---|---|---|---|---|---|---|
| Burst Octaves | reference | reference | | | | | | | |
| Detail Contrast | 0.37 [0.21, 0.52] | 0.35 [0.21, 0.51] | 0.51 [0.36, 0.65] | 0.58 [0.43, 0.73] | 0.51 [0.31, 0.75] | 0.56 [0.23, 0.64] | 0.707 [0.609, 0.805] | 0.720 [0.623, 0.817] | 5.0 / 4.0 |
| Box Edges | 0.62 [0.44, 0.82] | 0.67 [0.45, 0.88] | 0.92 [0.79, 1.00] | 0.90 [0.75, 1.00] | 0.85 [0.78, 0.96] | 0.76 [0.53, 0.93] | 0.984 [0.960, 1.000] | 0.989 [0.960, 1.000] | 7.0 / 6.0 |
| Edge Steepness | 0.52 [0.37, 0.68] | 0.61 [0.45, 0.76] | 0.57 [0.44, 0.73] | 0.63 [0.49, 0.79] | 0.40 [0.20, 0.65] | 0.55 [0.43, 0.70] | 0.614 [0.485, 0.766] | 0.630 [0.497, 0.782] | 6.0 / 6.0 |
| RAW Edge Width | 0.11 [0.02, 0.23] | 0.18 [0.09, 0.30] | 0.23 [0.11, 0.34] | 0.25 [0.14, 0.39] | -0.31 [-0.39, -0.05] | -0.07 [-0.16, 0.09] | 0.745 [0.653, 0.822] | 0.761 [0.676, 0.835] | 8.0 / 7.0 |
| RAW Edge Width (posterior) | 0.11 [0.02, 0.21] | 0.18 [0.07, 0.32] | 0.25 [0.11, 0.39] | 0.25 [0.11, 0.39] | -0.37 [-0.54, -0.16] | -0.40 [-0.54, -0.11] | 0.711 [0.617, 0.796] | 0.679 [0.577, 0.774] | 8.0 / 6.0 |
| Spectral Cutoff | 0.66 [0.52, 0.80] | 0.66 [0.52, 0.80] | 0.93 [0.84, 1.00] | 0.93 [0.84, 1.00] | 0.96 [0.93, 0.97] | 0.96 [0.93, 0.97] | 0.947 [0.914, 0.979] | 0.947 [0.914, 0.979] | 14.0 / 14.0 |
| Detail SNR fine | 0.73 [0.59, 0.86] | 0.77 [0.64, 0.89] | 0.95 [0.89, 1.00] | 0.91 [0.82, 0.98] | 0.71 [0.66, 0.74] | 0.65 [0.54, 0.71] | 0.960 [0.934, 0.984] | 0.945 [0.907, 0.977] | 10.0 / 8.0 |
| Detail SNR mid | 0.73 [0.59, 0.84] | 0.68 [0.55, 0.82] | 0.98 [0.93, 1.00] | 0.98 [0.93, 1.00] | 0.93 [0.88, 0.95] | 0.86 [0.78, 0.92] | 0.927 [0.890, 0.966] | 0.920 [0.883, 0.960] | 14.0 / 11.0 |
| Band Ratio | 0.02 [0.00, 0.07] | 0.05 [0.00, 0.11] | 0.02 [0.00, 0.07] | 0.05 [0.00, 0.11] | -0.71 [-0.77, -0.60] | -0.66 [-0.70, -0.56] | 0.317 [0.239, 0.399] | 0.302 [0.214, 0.392] | 4.0 / 4.0 |
| RAW Detail | 0.45 [0.34, 0.61] | 0.45 [0.32, 0.61] | 0.89 [0.80, 0.98] | 0.77 [0.66, 0.89] | 0.55 [0.41, 0.63] | 0.47 [0.36, 0.58] | 0.871 [0.815, 0.924] | 0.866 [0.809, 0.924] | 10.0 / 8.0 |
| Green Detail | 0.75 [0.61, 0.89] | 0.75 [0.61, 0.89] | 0.91 [0.82, 0.98] | 0.91 [0.82, 0.98] | 0.63 [0.51, 0.77] | 0.63 [0.51, 0.77] | 0.883 [0.827, 0.943] | 0.883 [0.827, 0.943] | 6.0 / 6.0 |
| Empty Target L | 0.68 [0.54, 0.82] | 0.55 [0.41, 0.71] | 0.95 [0.89, 1.00] | 0.91 [0.82, 0.98] | 1.00 [1.00, 1.00] | 1.00 [0.99, 1.00] | 0.801 [0.762, 0.863] | 0.774 [0.731, 0.837] | 18.0 / 18.0 |
| Empty Target U | 0.68 [0.55, 0.80] | 0.55 [0.39, 0.70] | 0.95 [0.89, 1.00] | 0.89 [0.79, 0.98] | 1.00 [0.97, 1.00] | 0.99 [0.96, 1.00] | 0.806 [0.764, 0.864] | 0.781 [0.738, 0.844] | 17.0 / 16.5 |

Green Detail and Burst Octaves are read on the centre 480 square in both ROIs, so their two columns are the same by construction. Spread, separation (k = 2, 4, 8) and the other columns: `x0_table_ref.md` / `.csv`.

## Secondary table (frames 1-2), 45 stacks: peak in G / within 1 / rho median, AF zone (centre 480 in the file)

Detail Contrast 0.48 / 0.57 / 0.47; Box Edges 0.76 / 0.92 / 0.85; Edge Steepness 0.49 / 0.58 / 0.27; RAW Edge Width 0.24 / 0.29 / -0.35; Spectral Cutoff 0.69 / 0.98 / 0.96; Detail SNR fine 0.82 / 0.96 / 0.68; Detail SNR mid 0.84 / 1.00 / 0.92; Band Ratio 0.02 / 0.04 / -0.71; RAW Detail 0.69 / 0.82 / 0.51; Green Detail 0.78 / 0.91 / 0.64; Burst Octaves 0.80 / 0.98 / 0.99 (here a ranked row: the label is not its own); Empty Target L and U 0.84 / 1.00 / 1.00. CIs: `x0_table_g12.md`.

## Per-band highlights (primary label, AF zone / centre 480; full table in `x0_table_ref.md`)

- Box Edges: peak in G 0.67 / 0.67 at `<1600` (n 3), 0.57 / 0.57 at `1600-5000` (n 9), 0.64 / 0.73 at `>=6400` (n 32); AUC 1.000, 1.000, 0.982 / 0.988.
- Edge Steepness: AUC 1.000 and 1.000 at `<1600` and `1600-5000`, 0.537 / 0.560 at `>=6400`; peak in G 0.39 / 0.46 at `>=6400`.
- Spectral Cutoff: AUC 1.000, 0.976, 0.946 over the three bands (same in both ROIs); range 14, 14, 13 frames.
- Detail SNR fine: rho median 0.69 / 0.54 and AUC 0.958 / 0.934 at `>=6400`.
- Detail SNR mid: rho median 0.90 / 0.82 at `>=6400`; range 13 / 10 frames at `>=6400`, 17 / 17 at `1600-5000`.
- RAW Edge Width: rho median negative at `>=6400` (-0.33 / -0.12); AUC 0.736 / 0.730.
- Band Ratio: AUC 0.704 at `<1600`, 0.473 at `1600-5000`, 0.244 at `>=6400` (AF zone).
- Empty Target L/U: rho median 1.00 in every band; range 17-18 frames (end of the stack).

## Range per reading

Median frames after x0 until the reading is within 10 % of its own min-max range above its floor, AF zone / centre 480: Detail Contrast 5 / 4, Box Edges 7 / 6, Edge Steepness 6 / 6, RAW Edge Width 8 / 7, Spectral Cutoff 14 / 14, Detail SNR fine 10 / 8, Detail SNR mid 14 / 11, Band Ratio 4 / 4, RAW Detail 10 / 8, Green Detail 6 / 6, Empty Target L 18 / 18, U 17 / 16.5. These are frame indices (index of the first frame at the floor), not frames after x0. Reach share is 72-100 % depending on the reading (RAW Edge Width posterior 77 / 75 %); never-reached stacks are counted in the "never counted" column of the band table.

## Combined with the old clean 42 stacks (primary label on the card)

`combined_x0_ref.md` (and `combined_x0_g12.md` for the fixed label). Old rows use the geometric labels (`ugeo.json`), card rows the Burst Octaves peak; the peak columns are comparable in size only. Card AF zone, all kept: peak error median / within 1 / rho median: Box Edges 0.00 / 0.917 / 0.85 (old 0.19 / 0.821 / 1.00); Spectral Cutoff 0.00 / 0.932 / 0.96 (old 0.72 / 0.714 / 0.95); Detail SNR mid 0.00 / 0.977 / 0.93 (old 0.38 / 0.810 / 1.00); Detail SNR fine 0.00 / 0.955 / 0.71 (old 0.18 / 0.810 / 0.81); Edge Steepness 0.00 / 0.571 / 0.40 (old 0.17 / 0.667 / 0.85); RAW Edge Width 6.00 / 0.227 / -0.31 (old 0.50 / 0.639 / 0.90); Band Ratio 14.00 / 0.023 / -0.71 (old 0.45 / 0.595 / 0.40). Burst Octaves has the old row only (old within 1 0.881, rho 1.00).

## Flags and caveats

- Circularity: the primary label is a reading's own peak. Burst Octaves is excluded from the ranked rows; every other reading is scored against the frame where Burst Octaves peaks. A reading correlated with Burst Octaves gains by construction. The label is the owner's endorsement, not an independent measurement.
- Stack 37 flagged (peak at frame 4) and left out of the primary tables; the explorer shows it with a red dashed line.
- The `<1600` band is ISO 800 only (3 stacks): CIs are wide. Scenes are agent-inferred.
- The centre-480 box is shown in the explorer as an overlay; the crops are the AF-zone images (the `img` folder is a link to the earlier explorer).
- Old-stack and card labels differ in kind (geometric steps vs frame index).
- Not run: no new rating data, no held-out fit; the tables are descriptive.

## Paths

- Scripts (tracked): `analysis-scripts/stackcard/score_card.py` (`--roi c480`), `xzero_card.py`, `explorer_x0.html`, `labels.json`.
- Outputs (not tracked), `<magpie-data>/sparrow-stackcard-falloff/`: `x0/x0_table_ref.md|csv`, `x0/x0_table_g12.md|csv`, `x0/x0_by_scene_{ref,g12}_{af,c480}.csv`, `x0/combined_x0_{ref,g12}.md|csv`, `x0/explorer/index.html` (open from file; ROI toggle, x0 line, light 1-2 band, flagged and excluded stacks), `x0/shots/` (screenshots), `c480/scores/` (centre-480 per-stack scores), `scores/` (AF zone).
- Run: `run_x0`-style command: `$MAGPIE_PY analysis-scripts/stackcard/xzero_card.py --af <FD>/scores --c480 <FD>/c480/scores --stacks <data>/sparrow-stackcard/stacks.csv --out <FD>/x0 --old <FD>/old-rescored --geo <data>/eagle-pushpull/ugeo.json --explorer-src <FD>/explorer` (about 17 s). Centre-480 scoring: about 5 s per stack.

## magpie reading (2026-10-25, for the owner's review; not a decision)

Labels: Band Octave peak per stack (owner: "I agree with Band Octaves in all if not most of these stacks"), so every
other reading is scored against it; readings that correlate with it gain by construction. The <1600 band is 3 stacks.

1. The frame 1-2 shift is not a box-depth artefact: the AF zone and the centre-480 square give nearly the same peaks.
2. Two readings carry sharp vs soft on this card at every ISO band:
   - Box Edges (`fa_tile75`): AUC 0.98-0.99 (in-focus vs frames >= 6), peak within 1 frame 0.92, range about 6-7 frames
     (near-focus only). Caveat: it has a value on only 299 of 880 frames (185 of 640 at >= 6400); a missing value mostly
     means "no edge tile", which is itself a soft sign, but coverage on the sharp frames must be checked before it
     carries a level.
   - Spectral Cutoff (`raw_cut`): AUC 0.95, rho 0.96, range 14 frames (sees far into defocus), full coverage.
3. Detail SNR fine / mid: AUC 0.93-0.96 and long range on this card, but earlier work found them exposure-dependent
   across scenes (an SNR magnitude, not a focus measure): rank use only.
4. Edge Steepness: AUC 1.00 up to ISO 5000, 0.54 at >= 6400. RAW Edge Width: peak in group 0.11, rho -0.31 (33 of 45
   stacks are >= 6400, where it already failed on the old stacks).
5. Retire candidates confirmed a third time: Band Ratio (AUC 0.30, rho -0.71), RAW Edge Width (posterior) (duplicate).
   Empty Target L and U are identical again: a bug check is still open.

Next proposed step: check Box Edges coverage on the in-focus frames per band, then test a Box Edges + Spectral Cutoff
pair on the owner field sets (cards, BIF, N grades) as a check only, against the current Fusion Score.
