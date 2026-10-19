# Spike: score without Green Detail and Burst Octaves (2026-10-19)

Branch spike-nogdbo, script `analysis-scripts/pairval/spike_nogdbo.py` (throwaway). Numbers only, no verdict.
Labels: pair picks are HUMAN (owner) picks, label copies of the refit sets H, C, P, R; u_geo is HUMAN-derived.
Bootstrap unit: burst for in-burst pairs, stack for cross-stack. Held-out (_ho) = leave one scene out. No agent labels used.

## Read this first: the arm C refit is NOT a faithful reproduction
- The park raws (shoots/park1, shoots/park30sep) are empty after the raw consolidation, so 40 of 44 R bursts could not be rescored on merged13 (scored: H 21, C 38, P 9, R 4). Same-number frames elsewhere were not substituted (not verified as the same shoot).
- Consequence: the fit has 1549 decided pairs with only 70 R pairs. The check refit of the 11 shipped terms on these rows does NOT reproduce the shipped weights (xrel +1.15 vs +2.90, Lx_bl +1.85 vs +0.42, z_fa_p +0.03 vs -0.13). Arm C stage A is therefore a refit on a different row set than merged13 had; arm C is not comparable with A in the way the brief wants.
- Stage B (refit on R rows) had 22 rows in 4 bursts instead of 283 in 37; it does not reproduce the shipped coefficients. The stage-B part of arm B/C and every R row below are not usable.
- Arm A reproduces the cached s_crop exactly (max |d| 0 over 900 frames), so arm A and arm B (stage A zeroing, H/C/P) are valid.
- Fit shim: refit-pilot's frame_feats needs merged.MAIN['terms'] (removed in merged12); the script supplies it.
- To finish: restore the park1 and park30sep raws (or point to the verified copies), rerun `score` then `eval`.

## Output of `eval` (as run)

## fit rows: 1549 decided pairs (eagle A.load; bursts missing from the cache: 985); per set {'H': 1108, 'C': 324, 'P': 47, 'R': 70}
## eval pairs (validate.read_picks): 1549; per set {'H': 1108, 'C': 324, 'P': 47, 'R': 70}
R bursts mapped to an item: 4 of 4

## stage A weights (raw units, ridge lambda 1, all decided pairs)
| term | shipped | refit 11 (check) | arm B (zeroed) | arm C (refit 8) |
|---|---|---|---|---|
| z_fa_p | -0.1335 | +0.0338 | -0.1335 | -0.7617 |
| z_fa_tile75 | +0.8363 | +0.6634 | +0.8363 | +0.2026 |
| z_x_E | -0.4461 | -0.3447 | -0.4461 | +0.1657 |
| Lx_z_fa_p | +0.0546 | -0.3104 | +0.0546 | +0.2660 |
| Lx_z_fa_tile75 | -0.0533 | -0.0659 | -0.0533 | +0.4499 |
| Lx_z_x_E | +0.3212 | +0.2492 | +0.3212 | -0.0887 |
| xrel | +2.9018 | +1.1535 | +0.0000 | +0.0000 |
| bl | +3.9406 | +4.3443 | +0.0000 | +0.0000 |
| Lx_bl | +0.4205 | +1.8468 | +0.0000 | +0.0000 |
| les | +1.3779 | +0.9058 | +1.3779 | +6.6718 |
| Lx_les | -0.7969 | +0.1860 | -0.7969 | -4.9335 |
stage B refit on [shipped stage A]: rows 22, bursts 4; b0 +1.0111 b_Ln +0.1201 b_C -0.4561 b_zt +0.8403 b_zx -0.3155; LOBO rms 90.1683 (k 0.020), Spearman 0.310
stage B refit on [refit 11]: rows 22, bursts 4; b0 +1.0161 b_Ln +0.0744 b_C -0.4243 b_zt +0.9083 b_zx -0.3198; LOBO rms 95.3543 (k 0.019), Spearman 0.328
stage B refit on [arm C]: rows 22, bursts 4; b0 +0.8533 b_Ln +0.4154 b_C -0.2232 b_zt +0.5426 b_zx -0.2586; LOBO rms 54.3800 (k 0.033), Spearman 0.724
shipped stage B (reference): +1.4117 +0.4569 -0.2773 -0.2006 -0.3384

arm A reproduces the cached s_crop: max |d| 0.00e+00 over 900 frames; None mismatches 0

## in-burst pair agreement %, burst bootstrap 95 % CI (n = pairs with a verdict / bursts)
A shipped (in-sample), B = A with the GD/BO weights zeroed, C = refit without GD/BO (in-sample); A_ho, C_ho = the same fits held out (leave one scene out)
### all sets
  A     92.9 [91.6, 94.1] n=1526/71b
  B     58.6 [54.2, 64.5] n=1485/68b
  C     68.3 [63.1, 73.8] n=1496/70b
  A_ho  92.5 [90.7, 94.2] n=1518/70b
  C_ho  62.8 [57.3, 69.7] n=1531/71b
  delta B-A        -34.7 [-39.3, -28.6] n=1482/68b
  delta C-A        -25.0 [-30.4, -19.1] n=1490/70b
  delta C_ho-A_ho  -29.5 [-35.9, -22.3] n=1513/70b
### H
  A     93.4 [92.1, 94.8] n=1108/21b
  B     49.3 [44.9, 53.8] n=1107/21b
  C     62.6 [56.1, 68.9] n=1108/21b
  A_ho  93.3 [92.2, 94.5] n=1102/21b
  C_ho  56.9 [49.3, 64.0] n=1108/21b
  delta B-A        -44.1 [-48.6, -39.2] n=1107/21b
  delta C-A        -30.8 [-37.8, -23.9] n=1108/21b
  delta C_ho-A_ho  -36.4 [-44.8, -28.5] n=1102/21b
### C
  A     93.1 [90.3, 95.6] n=318/38b
  B     87.3 [83.4, 91.0] n=316/37b
  C     86.4 [81.9, 90.2] n=323/38b
  A_ho  93.5 [90.7, 96.0] n=324/38b
  C_ho  84.3 [78.9, 88.9] n=319/38b
  delta B-A        -5.1 [-9.9, -0.8] n=313/37b
  delta C-A        -6.3 [-10.0, -2.8] n=317/38b
  delta C_ho-A_ho  -9.1 [-14.7, -4.9] n=319/38b
### P
  A     97.9 [93.6, 100.0] n=47/9b
  B     74.5 [60.4, 87.8] n=47/9b
  C     85.1 [75.7, 92.7] n=47/9b
  A_ho  100.0 [100.0, 100.0] n=46/9b
  C_ho  85.1 [75.7, 92.7] n=47/9b
  delta B-A        -23.4 [-38.2, -11.1] n=47/9b
  delta C-A        -12.8 [-22.5, -4.4] n=47/9b
  delta C_ho-A_ho  -15.2 [-25.0, -7.3] n=46/9b
### R
  A     75.5 [71.4, 80.0] n=53/3b
  B     86.7 [86.7, 86.7] n=15/1b
  C     50.0 [33.3, 53.3] n=18/2b
  A_ho  58.7 [26.7, 74.2] n=46/2b
  C_ho  38.6 [20.0, 46.9] n=57/3b
  delta B-A        +6.7 [+6.7, +6.7] n=15/1b
  delta C-A        -27.8 [-33.3, -26.7] n=18/2b
  delta C_ho-A_ho  -19.6 [-25.8, -6.7] n=46/2b
### ISO <= 3200
  A     94.4 [92.0, 96.8] n=270/36b
  B     85.4 [80.2, 89.6] n=268/35b
  C     89.7 [86.2, 92.8] n=273/36b
  A_ho  95.2 [92.7, 97.6] n=272/36b
  C_ho  89.0 [85.4, 92.1] n=273/36b
  delta B-A        -8.3 [-14.2, -3.5] n=265/35b
  delta C-A        -4.4 [-7.5, -1.5] n=270/36b
  delta C_ho-A_ho  -6.2 [-9.6, -3.5] n=272/36b
### ISO > 3200
  A     92.5 [90.8, 94.1] n=1256/35b
  B     52.7 [48.4, 57.9] n=1217/33b
  C     63.5 [57.4, 69.0] n=1223/34b
  A_ho  91.9 [89.4, 93.8] n=1246/34b
  C_ho  57.2 [50.4, 63.4] n=1258/35b
  delta B-A        -40.4 [-45.0, -34.7] n=1217/33b
  delta C-A        -29.5 [-35.9, -23.2] n=1220/34b
  delta C_ho-A_ho  -34.6 [-42.2, -27.2] n=1241/34b
### H, ISO > 3200
  A     93.4 [92.1, 94.8] n=1108/21b
  B     49.3 [44.9, 53.8] n=1107/21b
  C     62.6 [56.1, 68.9] n=1108/21b
  A_ho  93.3 [92.2, 94.5] n=1102/21b
  C_ho  56.9 [49.3, 64.0] n=1108/21b
  delta B-A        -44.1 [-48.6, -39.2] n=1107/21b
  delta C-A        -30.8 [-37.8, -23.9] n=1108/21b
  delta C_ho-A_ho  -36.4 [-44.8, -28.5] n=1102/21b
### C, ISO <= 3200
  A     93.9 [91.0, 96.5] n=229/28b
  B     87.2 [82.5, 91.9] n=227/27b
  C     90.1 [86.3, 93.4] n=232/28b
  A_ho  94.4 [91.4, 97.3] n=232/28b
  C_ho  89.2 [85.2, 92.4] n=232/28b
  delta B-A        -5.8 [-11.1, -0.6] n=224/27b
  delta C-A        -3.5 [-6.5, -0.5] n=229/28b
  delta C_ho-A_ho  -5.2 [-8.6, -2.2] n=232/28b
### C, ISO > 3200
  A     91.0 [85.6, 96.5] n=89/10b
  B     87.6 [79.0, 93.2] n=89/10b
  C     76.9 [71.9, 83.7] n=91/10b
  A_ho  91.3 [83.8, 95.8] n=92/10b
  C_ho  71.3 [64.2, 80.8] n=87/10b
  delta B-A        -3.4 [-13.8, +3.9] n=89/10b
  delta C-A        -13.6 [-20.3, -4.4] n=88/10b
  delta C_ho-A_ho  -19.5 [-29.3, -6.7] n=87/10b
### P, ISO <= 3200
  A     97.6 [93.3, 100.0] n=41/8b
  B     75.6 [59.0, 90.6] n=41/8b
  C     87.8 [80.0, 95.0] n=41/8b
  A_ho  100.0 [100.0, 100.0] n=40/8b
  C_ho  87.8 [80.0, 95.0] n=41/8b
  delta B-A        -22.0 [-39.1, -8.5] n=41/8b
  delta C-A        -9.8 [-18.8, -2.5] n=41/8b
  delta C_ho-A_ho  -12.5 [-21.1, -5.1] n=40/8b
### P, ISO > 3200
  A     100.0 [100.0, 100.0] n=6/1b
  B     66.7 [66.7, 66.7] n=6/1b
  C     66.7 [66.7, 66.7] n=6/1b
  A_ho  100.0 [100.0, 100.0] n=6/1b
  C_ho  66.7 [66.7, 66.7] n=6/1b
  delta B-A        -33.3 [-33.3, -33.3] n=6/1b
  delta C-A        -33.3 [-33.3, -33.3] n=6/1b
  delta C_ho-A_ho  -33.3 [-33.3, -33.3] n=6/1b
### R, ISO <= 3200
  A     -
  B     -
  C     -
  A_ho  -
  C_ho  -
  delta B-A        -
  delta C-A        -
  delta C_ho-A_ho  -
### R, ISO > 3200
  A     75.5 [71.4, 80.0] n=53/3b
  B     86.7 [86.7, 86.7] n=15/1b
  C     50.0 [33.3, 53.3] n=18/2b
  A_ho  58.7 [26.7, 74.2] n=46/2b
  C_ho  38.6 [20.0, 46.9] n=57/3b
  delta B-A        +6.7 [+6.7, +6.7] n=15/1b
  delta C-A        -27.8 [-33.3, -26.7] n=18/2b
  delta C_ho-A_ho  -19.6 [-25.8, -6.7] n=46/2b

## cross-stack agreement with u_geo (HUMAN-derived), frames of different stacks with |du_geo| >= 0.5, stack bootstrap, in-sample arms
### all ISO: 26 stacks, 633 frames, 149326 cross pairs
  A  85.8 [80.1, 91.8] n=149323
  B  57.9 [47.3, 68.1] n=149317
  C  59.3 [50.1, 68.1] n=149326
  delta B-A -27.9 [-42.0, -14.5] n=149317
  delta C-A -26.5 [-38.5, -14.7] n=149323
### ISO <= 3200: 3 stacks, 35 frames, 310 cross pairs
  A  89.7 [79.0, 97.7] n=310
  B  85.8 [80.0, 95.5] n=310
  C  81.6 [73.3, 98.9] n=310
  delta B-A -3.9 [-9.4, +1.0] n=310
  delta C-A -8.1 [-17.1, +1.1] n=310
### ISO > 3200: 23 stacks, 598 frames, 132083 cross pairs
  A  85.3 [78.5, 91.8] n=132080
  B  55.5 [44.3, 65.7] n=132074
  C  57.9 [48.1, 67.5] n=132083
  delta B-A -29.8 [-45.6, -14.2] n=132074
  delta C-A -27.4 [-40.3, -14.0] n=132080

## park sets (AF box, runtime tables): level shares %, sharp / likely / soft / verysoft, and the burst anchor u_one
### park1: 6811 frames, 349 bursts
  all ISO      arm A: n=6811  29.6 / 41.3 / 13.0 / 16.2
  all ISO      arm B: n=6811  43.4 / 47.8 / 6.8 / 2.1
  all ISO      arm C: n=6811  21.2 / 40.6 / 25.6 / 12.6
  ISO <= 3200  arm A: n=3526  22.6 / 47.5 / 11.4 / 18.5
  ISO <= 3200  arm B: n=3526  37.3 / 53.7 / 5.8 / 3.2
  ISO <= 3200  arm C: n=3526  27.1 / 41.2 / 20.0 / 11.7
  ISO > 3200   arm A: n=3285  37.0 / 34.6 / 14.7 / 13.7
  ISO > 3200   arm B: n=3285  50.0 / 41.4 / 7.8 / 0.9
  ISO > 3200   arm C: n=3285  14.9 / 40.0 / 31.7 / 13.5
  u_one of the burst: B-A max |d| 1.75e+00; C-A median +0.3554, max |d| 4.0855 (log2 px); best frame differs A/B 136, A/C 251 of 349 bursts
### park30sep: 1147 frames, 158 bursts
  all ISO      arm A: n=1147  31.4 / 40.8 / 17.6 / 10.2
  all ISO      arm B: n=1147  50.0 / 44.0 / 5.3 / 0.6
  all ISO      arm C: n=1147  21.9 / 39.7 / 24.3 / 14.1
  ISO <= 3200  arm A: n=375  42.1 / 25.3 / 12.3 / 20.3
  ISO <= 3200  arm B: n=375  58.1 / 34.4 / 5.6 / 1.9
  ISO <= 3200  arm C: n=375  40.8 / 33.3 / 15.5 / 10.4
  ISO > 3200   arm A: n=772  26.2 / 48.3 / 20.2 / 5.3
  ISO > 3200   arm B: n=772  46.1 / 48.7 / 5.2 / 0.0
  ISO > 3200   arm C: n=772  12.7 / 42.7 / 28.6 / 15.9
  u_one of the burst: B-A max |d| 1.10e+00; C-A median +0.1871, max |d| 4.0831 (log2 px); best frame differs A/B 42, A/C 75 of 158 bursts
