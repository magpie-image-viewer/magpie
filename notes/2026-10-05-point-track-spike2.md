# Point tracker spike, round 2 (2026-10-05)

Research spike, numbers only, no verdict. Prototype code, throwaway:
`analysis-scripts/track/point_eval2.py` (stages `run`, `report`, `timing`, `strips`; imports `point_eval.py`).
`point_eval.py` gained an `M3.predict` hook (default identical to round 1) and the peak ratio in `M3.step`.

## Data and protocol

- Labels: snapshot of the user's `points.csv`, 982 rows, 19 targets (dots and boxes), 8 bursts. Bulk output stays in the scratch folder (`point-spike2/`).
- `src` meaning (from `label_points.py`): only `user` rows are human anchors (879). `prop` (74) and `prop_ok` (29) rows hold Pan Diff proposals the user did not move or only confirmed, so they are circular and biased toward M1. Headline rows: `src=user`. The `all rows` tables are secondary.
- Row counts per burst, kind and src are in the first block of the report (scratch `report2.txt`). User rows per burst: crow-ground 89, crow-sky 87, reeds-two-birds 190, sky-birds 104, soccer 177, tern 79, tit 62, wagtail 91.
- Methods on identical rows (paired): M0 (pan only, zero local motion), M1 (pan + KLT local vector), M2_r2 / M2_r4 (KLT carry, radius 2 or 4), M3 (NCC patch tracker on the half-resolution grey, drift correction d), H1 (KLT prediction then patch refinement), H2 (pan-cancelled subject path with KLT residual and constant-velocity prior), H3 (patch refinement around the H2 prediction). 27 configs in total, listed in the "EVERY CONFIG" block of the report.
- Horizons: h=1,3,5 pooled (short), and a long run seeded at the first labelled frame, both directions, scored on `vis` frames.
- Parameters picked leave-one-burst-out (LOBO, `[L]`) by pooled short-horizon hit@1; in-sample picks `[I]` beside. Held-out `[O]` = measured rows not in `points.final-oldtool.csv` or box targets; picks chosen on the other rows. Caveat: for user rows the held-out set is 562 box rows plus 2 dots, so it is a box test in practice.
- CIs: 95 % cluster bootstrap over bursts (and over targets for paired differences). 1 % of width = 82 px of 8192 px.
- Boxes: the centre is carried. Centre error, IoU (fixed size and KLT-scaled size) and share IoU >= 0.5.

## LOBO picks (user rows)

- M2: M2_r4 (M2_r2 when tern was held out). M3: p128_s96_d (p256_s64_d when soccer was held out). H1: H1_r4_s32 (s64 for tern). H2: H2_r4_f_n3. H3: H3_r4_b4_n3 with s32 or s64. H (best of H1/H2/H3 by LOBO): H1_r4_s32, H3 for tern.
- Fixed M3 column in the first tables is M3_p128_s64_d (round 1 config); the LOBO M3 pick is p128_s96_d.

## Short horizon, src=user, pooled dots + boxes (n=4050), hit@1 % [CI over bursts] / hit@3 %

- M0: 52.2 [31.8, 70.7] / 72.8
- M1: 41.6 [26.1, 56.8] / 67.8
- M2_r4 (fixed): 72.8 [59.6, 81.7] / 87.2
- M2[L]: 70.9 [56.0, 81.2] / 84.7
- M3[L]: 64.2 [42.7, 82.2] / 75.7
- H1[L]: 73.7 [59.7, 83.5] / 87.4
- H2[L]: 71.1 [57.0, 81.1] / 85.0
- H3[L]: 72.2 [57.0, 83.0] / 86.9
- H[L]: 72.5 [57.2, 83.3] / 86.1
- In-sample: M2 72.8, M3 66.3, H1 74.6, H2 72.9, H3 73.6.

Paired differences, hit@1 pp [CI over bursts], user rows, pooled:
- M3[L] - M2[L]: -6.7 [-18.3, +3.4]; hit@3 -9.1 [-17.4, -2.3]
- H[L] - M2[L]: +1.6 [-0.5, +3.5]; hit@3 +1.4 [-0.5, +4.1]
- H1[L] - M2[L]: +2.8 [+0.0, +6.4]; hit@3 +2.6 [-0.5, +8.6]
- H2[L] - M2[L]: +0.2 [-0.3, +0.9]
- H3[L] - M2[L]: +1.2 [-1.0, +3.3]; hit@3 +2.2 [+0.6, +4.7]
- H[L] - M3[L]: +8.3 [-0.4, +18.5]; hit@3 +10.4 [+3.1, +20.3]
- M2[L] - M1: +29.4 [+16.6, +40.3]; M2[L] - M0: +18.7 [+8.4, +31.8]

Dots only (n=3488): M2[L] 73.9, M3[L] 67.5, H1[L] 76.7, H3[L] 75.3, H[L] 75.3 (hit@1 %). H[L] - M2[L] +1.4 [-0.9, +4.1]; M3[L] - M2[L] -6.4 [-19.3, +5.9].

Per horizon (user rows, hit@1 %): h=1 M2[L] 83.5, M3[L] 71.5, H[L] 84.4; M3 - M2 -12.0 [-23.0, -2.4]; H - M2 +0.9 [-1.0, +5.1].

Per burst hit@1 % (user rows, M2[L] / M3[L] / H[L]): crow-ground 70/70/75, crow-sky 66/66/66, reeds 81/86/86, sky-birds 83/92/86, soccer 75/47/73, tern 36/6/38, tit 100/100/100, wagtail 18/9/18. M3 wins sky-birds and reeds, collapses on soccer and tern.

## Box targets, src=user (n=562 rows, 3 targets in 3 bursts: crow-ground, reeds, wagtail)

- Centre hit@1 %: M0 42.3, M1 16.2, M2[L] 52.5, M3[L] 43.8, H1[L] 55.3, H2[L] 52.7, H3[L] 52.5.
- Median centre error % width: M2 0.90, M3[L] 1.57, H1 0.81.
- IoU >= 0.5 (fixed size): M0 62.6, M1 28.6, M2 77.2, M3[L] 60.0, H1 77.4, H3 77.2. KLT-scaled size does not help (M2 75.8, H1 76.7).
- Paired IoU hit: M3[L] - M2[L] -17.3 [-34.2, -10.9] (CI over 3 bursts only); H[L] - M2[L] +0.2 [-1.7, +1.8].
- The CIs here are very wide because only 3 bursts contribute.

## Held-out (box rows, src=user, n=564)

- M2[O] hit@1 52.7 [13.3, 65.2], M3[O] 44.0, H[O] 55.5 [12.5, 76.8].
- Paired: M3[O] - M2[O] -8.7 [-10.8, -8.0]; H[O] - M2[O] +2.8 [-4.1, +11.6].
- Held-out with all rows (n=1210; 418 dot rows, mostly `prop` rows, so circular): M2[O] dots hit@1 16.0, H2[O] 16.5, M3[O] 9.3; all methods are poor there.

## Long run from the first labelled frame, src=user (n=1496 vis rows, 38 runs)

hit@1 % [CI over bursts] / hit@3 % / median % width:
- M0: 18.0 [6.5, 31.6] / 33.7 / 5.48
- M1: 15.6 [5.5, 27.8] / 31.8 / 6.05
- M2[L]: 27.9 [13.6, 45.8] / 45.1 / 3.82
- M3[L]: 39.2 [16.9, 62.8] / 45.7 / 5.28
- H1[L]: 37.1 [21.4, 54.1] / 48.9 / 3.29
- H2[L]: 26.7 [13.0, 44.9] / 46.6 / 3.70
- H3[L]: 40.8 [20.6, 60.8] / 56.1 / 1.66
- H[L]: 36.7 [20.6, 53.9] / 48.8 / 3.31

Paired hit@1 pp vs M2[L]: M3 +11.2 [+0.2, +23.3]; H1 +9.2 [+3.0, +14.1]; H3 +12.9 [+1.5, +21.9]; H2 -1.2 [-4.9, +1.1]; H[L] +8.8 [+2.5, +13.9]. H[L] - M3[L] -2.5 [-15.8, +7.9].

Survival (frames before the first frame above 3 % of width; median [CI over bursts]; share of runs reaching the end): M1 3.0 [2.0, 15.0], 16 %; M2[L] 8.0 [6.5, 33.0], 21 %; M3[L] 7.5 [2.0, 41.0], 26 %; H1[L] 9.0 [7.0, 30.0], 29 %; H2[L] 8.0, 21 %; H3[L] 14.0 [7.0, 51.0], 37 %.

## Lost-flag AUC (155 occl vs 1496 vis user rows of the long runs; CI over bursts)

M2_r4 forward-backward error 0.654 [0.571, 0.803]; M3 peak ratio 0.673 [0.564, 0.804]; M3 NCC score 0.531; H1_r4_s32 peak ratio 0.678 [0.616, 0.826]; H3_r4_b4_n3_s32 forward-backward error 0.684 [0.609, 0.876], score 0.673, ratio 0.680. All are weak (0.5 to 0.68).

## Timing (ms per frame step, warm cache, single process, perf_counter)

M0 0.00; M2_r2 0.25; M2_r4 0.27; M3_p128_s64_d 3.04; M3_p128_s32_d 1.76; H1_r2_s32 6.91; H1_r4_s64 10.42; H2_r2_b4_n3 0.28; H2_r4_g_n3 0.29; H3_r2_b4_n3_s32 6.17; H3_r4_b4_n3_s64 8.87. Excludes the KLT and pan computation (read from the cache). The full run took 134 s on 8 processes.

## Flags

- The short-horizon gain of anything over M2_r4 is small: H1 +2.8 pp with a CI touching zero; M3 is worse at short range on soccer and tern. Only the long run shows a clear gain for patch refinement (H1, H3, M3 vs M2).
- H2 (constant-velocity prior) adds nothing over M2 at any horizon; the residual-from-history modes (b4, b12, g) were worse than the plain local residual (f) in the config table.
- Box and held-out conclusions rest on 3 bursts; the user-row dot held-out set is empty (2 rows).
- Label circularity: `prop` and `prop_ok` rows favour M1 (a Pan Diff proposal is a pan-derived position); they are excluded from the headline.
- Strips (scratch, `strips2/`): wagtail-flight-0503-t3 (box), wagtail-flight-0503-t2 (dots), soccer-0613-t2, tern-flight-0807-t2. In the wagtail box strip the long-run predictions leave the crop within a few frames after the seed, matching the poor long-run wagtail numbers.
- Strip picks (in-sample, user rows): H1_r4_s32, H2_r4_f_n3, H3_r4_b4_n3_s32.
- Labels are human user labels (src=user) except where marked prop; nothing here is an agent rating.
