# Round 5 rater: reading check and corrected numbers (2026-10-07)

Labels are the user's human grades (soft / mid / sharp, skips left out). Code: `analysis-scripts/rawnoise/rater5/` (throwaway research code). Report only: no verdict, no adoption.

## Scope

- Recomputed with current main and the prebuilt sharplib and crxfast, for the items under the local raw root only: 85 items, 84 of them graded (10 soft, 19 mid, 55 sharp, in 43 bursts). The 98 items on the external SSDs were not read and not recomputed.
- Bootstrap: 2000 draws over burst ids, seed 20261006. Tertile cuts are the original ones (zone SNR of the first run, which did not change).
- With 10 soft items in 84, every soft-vs-sharp AUC has a wide CI. Tertile 1 has no soft item and tertile 2 has no mid item.

## Causes of the four red flags

### 1. v1 correlates negatively (Spearman -0.158, AUC 0.428)

- Cause: a reading bug in the first builder, not a property of v1. `rawfeat_cpp.lum_features` takes the Frame Noise slope `a` as its fifth argument (it took the ISO before commit e936ba6). The builder `analysis-scripts/rawnoise/picker/measure.py` kept passing the ISO. The slope on the 85 local items has median 8.4 (range 0.3 to 33.7); the ISO has median 3200 (range 100 to 12800); the median ratio ISO / a is 379. The noise-corrected luminance sums were therefore wrong by two to three orders of magnitude and ordered by ISO, not by sharpness.
- Evidence: with a = ISO the old strata v1 is reproduced to 5e-6 on all 85 items (`max |old v1 - v1 with a = ISO| = 4.97e-06`); with a = the Frame Noise slope the old value is not reproduced (the difference is up to 7.95, median 1.02). Old versus new v1 has Spearman -0.347 on the 85 local items.
- Fix: `read_job` of `build_rater5.py` resolves the slope the way the runtime does (frame, pool, slope, none; `chain_slope`) and `measure.py` passes it to `lum_features` (`bundle['a_lum']`). On 7 frames where the noise gate is off and no slope resolves, v1 was NaN; the chain extension gives them a value (a forced extension, see unverified items).
- Slope steps used on the 85 frames: frame 75, pool 7, slope 3. Noise gate: on 57, off 28.

### 2. mg_p equals fa_p on every row

- Cause: by design of the pipeline, not a RAW failure. `af_field.rescore_merged` overwrites the `fa_p` column of `frames.csv` with the merged p. The first builder read that column as the JPEG p, so both columns were the same number.
- Evidence: old mg_p == old fa_p on 73 of 73 rows with a value (12 rows had none). Recomputed, the library box-only p (`cppmodel.lib_level(row)[0]`) differs from mg_p on all 73 rows with both (Spearman of old versus new fa_p +0.755, max difference 0.66). The merged model form used for mg_p: `main` (RAW terms and the noise term) on 46 rows, `J5` (JPEG only, noise gate off) on 27, none on 12. mg_p equals the recomputed `mg_main` on the 46 `main` rows.
- Fix: `fa_p` is now the library box-only p; `mg_p` stays the merged p; `mg_main` and `mg_model` columns tell which form was used.

### 3. Within-burst pair accuracy with CIs [1 1] and [0 0]

- Cause: there are almost no pairs. The user graded one grade for nearly all frames of a burst. In stratum burst (63 graded items in 15 bursts, whole set) only 2 bursts hold pairs with different grades, 8 pairs in total: burst b001:224 has grades mid mid mid mid sharp (4 pairs) and b036:314 has mid sharp mid mid mid (4 pairs). The bootstrap redraws the 15 bursts; a draw without those two bursts has no pair (NaN, dropped from the percentiles), a draw with them gives a share built from 4 to 16 pairs, so the CI collapses to the same few values.
- Pairs per reading (whole set, 8 pairs, no reading ties): v1 right 4 wrong 4; v2 5/3; n1 6/2; n4 8/0; e1 3/5; mg_p 8/0; fa_p 8/0. The same 8 pairs are in the local set, so the local recompute gives the same counts: v1 7/1, v2 5/3, n1 6/2, n4 8/0, e1 3/5, mg_p 8/0, fa_p 7/1, mg_main 7/1, lum_r2post 6/2.
- Tertile cells have 0 to 3 pairs; the numbers there carry no information. `analyse5.py` now prints the pair table (bursts with pairs, pairs with different grades, right, wrong, ties).

### 4. Selection bias

- Strata of the whole set (graded): burst 63 items in 15 bursts (soft 5, mid 8, sharp 50), disagree 59 in 37 bursts (soft 22, mid 5, sharp 32), middle 40 in 34 bursts (soft 0, mid 5, sharp 35), anchor 18 in 18 bursts (soft 5, mid 5, sharp 8).
- Soft items per stratum in the whole set: burst 5, disagree 22, middle 0, anchor 5 (32 in all); 22 of the 32 sit in the disagree stratum. The burst stratum has soft items only on the SSDs (0 locally). A pooled AUC therefore mixes populations: with the old strata v1 AUC is 0.020 inside burst and 0.533 inside disagree.
- Local strata after the fix are in the table below. The disagree stratum was built from the old (wrong) v1 and old fa_p, so its membership depends on the bug; it was not rebuilt.

## Old versus recomputed readings (85 local items)

- v1: Spearman(old, new) -0.347, max |d| 7.95, median |d| 1.02. Sign flipped against the grades (see table).
- v2, n1, n4, e1, zone_snr: Spearman +1.000, max |d| about 5e-6 (zone_snr 5e-4). Unchanged, as expected: they never used the slope.
- mg_p: Spearman +1.000, max |d| 4.9e-5. fa_p (library box-only p, 77 finite versus 73): Spearman +0.755.
- Pooled-ISO noise_a fallback: called once per item for a diagnostic, never used in a score.

## Corrected results (84 graded local items, human grades, 43 bursts, 2000 bootstrap draws over bursts)

All items: soft 10, mid 19, sharp 55. 95 % CI in brackets; a nan means no soft or no sharp item (or no pair) in the cell.

| reading | Spearman | AUC soft-vs-sharp | within-burst pair acc (8 pairs, 2 bursts) |
|---|---|---|---|
| v1 | +0.527 [+0.257 +0.731] | 0.756 [0.388 0.959] | 0.875 [0.750 1.000] |
| v2 | +0.556 [+0.288 +0.745] | 0.852 [0.655 0.960] | 0.625 [0.250 1.000] |
| n1 | +0.524 [+0.276 +0.701] | 0.765 [0.443 0.947] | 0.750 [0.500 1.000] |
| n4 | +0.580 [+0.337 +0.757] | 0.885 [0.687 0.985] | 1.000 [1.000 1.000] |
| e1 | +0.516 [+0.243 +0.727] | 0.915 [0.740 1.000] | 0.375 [0.250 0.500] |
| mg_p (merged) | +0.646 [+0.479 +0.764] | 0.926 [0.838 0.989] | 1.000 [1.000 1.000] |
| fa_p (library box p) | +0.397 [+0.117 +0.637] | 0.830 [0.634 0.975] | 0.875 [0.750 1.000] |
| mg_main | +0.616 [+0.373 +0.777] | 0.853 [0.543 0.984] | 0.875 [0.750 1.000] |
| lum_r2post | +0.430 [+0.173 +0.628] | 0.684 [0.340 0.880] | 0.750 [0.500 1.000] |

Paired differences to v1 (same draws), all items:
- v2 minus v1: Spearman +0.029 [-0.131 +0.232], AUC +0.095 [-0.068 +0.429]
- n1 minus v1: Spearman -0.003 [-0.060 +0.052], AUC +0.009 [-0.032 +0.088]
- n4 minus v1: Spearman +0.053 [-0.152 +0.268], AUC +0.129 [-0.041 +0.470]
- e1 minus v1: Spearman -0.011 [-0.236 +0.248], AUC +0.158 [-0.025 +0.526]

Per zone-SNR tertile (Spearman of v1 / v2 / n1 / n4 / e1 / mg_p; the full table with CIs is in the saved report):
- tertile 0: 23 items (soft 6, mid 11, sharp 6), 15 bursts: +0.499 / +0.299 / +0.345 / +0.580 / +0.611 / +0.787
- tertile 1: 34 items (soft 0, mid 8, sharp 26), 16 bursts: +0.325 / +0.361 / +0.318 / +0.466 / +0.233 / +0.429
- tertile 2: 27 items (soft 4, mid 0, sharp 23), 14 bursts: +0.402 / +0.475 / +0.468 / +0.455 / +0.625 / +0.625

Per stratum, local items (Spearman of v1 / v2 / n1 / n4 / e1 / mg_p):
- burst: 39 items (soft 0, mid 8, sharp 31), 8 bursts: +0.581 / +0.547 / +0.570 / +0.598 / +0.485 / +0.609
- disagree: 14 items (soft 5, mid 3, sharp 6), 7 bursts: +0.419 / -0.200 / +0.149 / +0.274 / -0.507 / +0.289 (CIs span zero)
- middle: 13 items (soft 0, mid 3, sharp 10), 11 bursts: +0.439 / +0.390 / +0.488 / +0.244 / +0.683 / +0.732
- anchor: 18 items (soft 5, mid 5, sharp 8), 18 bursts: +0.521 / +0.762 / +0.532 / +0.572 / +0.694 / +0.643; blind-again agreement with the old ratings: equal 0.667, within one level 1.000

## Files

- Code: `analysis-scripts/rawnoise/rater5/build_rater5.py` (new `fix` stage and columns), `analyse5.py` (`--strata`, `--picks`, per-stratum reports, pair table, extra readings), `analysis-scripts/rawnoise/picker/measure.py` (slope instead of ISO).
- Scratch (not tracked): `<scratch>/rawnoise/rater5fix/` holds `strata_fix.csv`, `analysis5_fix.txt` (full report of the table above) and `analysis5_old_all.txt` (the old strata over all 180 items with the pair table and strata).
- Run: `python analysis-scripts/rawnoise/rater5/build_rater5.py read --out <dir> --jobs 8`, then `... fix --out <dir>`, then `python analysis-scripts/rawnoise/rater5/analyse5.py --strata <dir>/strata_fix.csv --picks <picks_final csv>`.

## Not verified

- The 98 SSD items were not recomputed; the whole-set numbers above for the old strata still carry the slope bug in v1.
- The tertile cuts are the original ones; the disagree stratum membership (chosen with the old v1 and fa_p) was not rebuilt.
- v1 on gate-off frames is a forced extension of the slope chain, not a runtime value.
- The mg_p of gate-off items is the JPEG-only form J5.
- Only 10 soft items are local, so no AUC soft-vs-sharp difference between readings is resolved by these data.
