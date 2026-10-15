# Band Ladder weight refit on the final human picks (2026-10-15)

Agent: sparrow. Branch `bl-weight-refit` (from main). Result: constants kept (W_TERM 5.27, GATE_LN0 0.60, GATE_LNW 0.25), `MODEL_V` stays merged11v, no version bump.

## Data and protocol
- Human Pair Rating picks (final, user's own; not agent labels): scratch copy of the state4 `picks.csv` (1855 rows, 159 with note `top`). The file is replayed as in `02_eval.py` (last pick of a pair wins, undo pops, ties and marks and anchors skipped); each final pair keeps its `top` note.
- Pairs: set P 1219 (39 bursts, offset = stored merged11 logit, as in the first fit) plus high-ISO series S00-S11, 773 pairs, 159 of them top pairs. Series 12 has no features and the bursts after it in the file are not scored. 162 pairs dropped for a missing reading (all set P, as before).
- Base logit: for set P the stored merged11 `mg_p` logit (`off`) plus 2.19 x gd_rel; for the high-ISO series no `mg_p` exists (multi-box AF), so off = 0 and the base is 2.19 x gd_rel (Green Detail alone). No `lib_p` is used as a base.
- Features: the cached `feat-all` / `feat-c` csvs have no `rb_sn` (the noise level Ln needs it), so `03_noise_features.py` was rerun on series 0-11 (30 s; scratch `bl-refit/feat/features.csv`). The S00-S07 values equal the first fit's.
- `analysis-scripts/hiiso_rank/09_refit.py` (throwaway; imports 04): ramp gate only (the shipped shape), grid as in 04 (L0 -0.4..3.6 step 0.1, width 0.25/0.5/1/2), weighted logistic Newton for W, leave-one-burst-out with the grid re-selected per fold, bootstrap 2000 draws over bursts (series = burst) and over pairs, paired differences. Variants: `all` (weight 1), `topx3` (top pairs weight 3), `toponly` (fit on top pairs only; held-out rows stay all pairs), each with and without S07. Arms on the same held-out pairs: shipped (Green Detail only), the current constants (not refit), the refit.
- Full output: scratch `bl-refit/refit.txt`.

## Fits (in-sample, and leave-one-burst-out fold ranges)
- all, with S07: L0 0.20, w 0.50, W 5.63; folds L0 0.10..0.60, w 0.25..1.00, W 5.43..6.65.
- all, no S07 (the first fit's setting): L0 0.60, w 0.25, W 5.81; folds L0 0.20..0.70, w 0.25 (all), W 5.51..6.35. Gate start and width are unchanged from the shipped values; W moves 5.27 -> 5.81, outside the fold range of its own fit but 0.5 away on a ridge of near-equal likelihood.
- topx3, with S07: L0 0.10, w 1.00, W 6.18 (folds L0 0.00..0.70, W 5.44..6.74). no S07: L0 0.70, w 0.25, W 6.18 (folds L0 0.20..0.70, W 5.63..6.80).
- toponly: L0 2.60, w 0.25, W 18.17 (folds L0 0.70..2.60, W 12.06..18.17). Degenerate, see below.
- The shipped 0.60 / 0.25 lie inside the fold ranges of the all and topx3 fits, except L0 0.60 in `all, with S07` (fold range 0.10..0.60, edge). The shipped W 5.27 is below every fold range (low by 0.2-0.5). The gate start stays weakly determined (fold starts 0.0 to 0.7 in the weighted fits, 0.7 to 2.6 in toponly).

## Leave-one-burst-out accuracy (half credit for a tie), paired difference with burst-bootstrap 95 % CI
Refit minus current constants (the kill criterion), then refit minus shipped (Green Detail only):
- all, no S07, pooled 1913 pairs, 50 bursts: refit 0.817, current 0.817; -0.001 [-0.004, +0.002]; refit-shipped +0.061 [+0.025, +0.097].
- all, with S07, pooled 1992 pairs, 51 bursts: 0.813 vs 0.815; -0.002 [-0.007, +0.004]; vs shipped +0.057 [+0.023, +0.089].
- all, with S07, ISO >= 6400, 1127 pairs, 27 bursts: 0.799 vs 0.800; -0.001 [-0.009, +0.009]. Set P only, 1219 pairs, 39 bursts: -0.006 [-0.011, -0.002] (the refit is slightly worse than the current constants on set P; pair CI as well).
- all, with S07, high-ISO series 773 pairs, 12 series: 0.834 vs 0.829; +0.005 [-0.002, +0.016].
- topx3, with S07: pooled -0.002 [-0.008, +0.006]; high-ISO +0.006 [-0.003, +0.022]; set P -0.007 [-0.014, -0.001]. No S07: pooled -0.002 [-0.005, +0.001].
- toponly, with S07: pooled -0.032 [-0.060, -0.006] (worse); high-ISO -0.073 [-0.132, -0.013]; top pairs +0.019 [+0.000, +0.064] (6 informative pairs, see below).
- The current constants were fit on S00-S07, which are part of the held-out rows here; they have a small in-sample edge on those series. The refit never beats them by more than +0.008 anywhere, and no CI is clear of 0 on the positive side.

## Top pairs (159 pairs, 12 series; 146 without S07)
- Band Ladder alone 0.519 [0.500, 0.553]; Green Detail alone 0.827 [0.739, 0.897]; current combination 0.827 [0.742, 0.895]; refit combination (all) 0.827 [0.739, 0.897]. Without S07: 0.521, 0.822, 0.822, 0.822.
- Why: the Band Ladder term is `clip(bl_rel / 5, -0.6, 0.5)`. In 153 of the 159 top pairs both frames sit on the 0.5 cap (bl_rel >= 2.5), so the term is equal and the pair is a tie (half credit, hence 0.519). The best frames of a series all saturate the term; the top round cannot see the Band Ladder at all. 86 % of the top frames have Ln >= 0.85 (gate fully open), so the gate is not the cause.
- The same cap ties 179 of the 614 non-top high-ISO pairs at ISO >= 6400.
- The `toponly` fit is therefore driven by the 6 non-tied top pairs: it picks a gate start of 2.6 and W 18 (grid edge), which wrecks the other pairs. Not usable.

## Decision (kill criterion)
The refit is not better than the current constants on leave-one-burst-out paired accuracy with a CI clear of 0 in any variant (best: high-ISO +0.006 [-0.003, +0.022]; set P and pooled lean negative). Constants kept. No change to `field/bandladder.py`, `MODEL_V` stays merged11v; no doc edits.

## For follow-up (not done)
- The cap at 0.5 (bl_rel 2.5) is the real limit for the top frames: a wider cap or a different saturation would let the Band Ladder rank the best frames, but that is a feature change, not a weight refit. Not tested here.
- The shipped W 5.27 sits 0.2-0.5 below every refit W (5.6-6.2), but the accuracy gain is nil; leave it unless the cap changes.
