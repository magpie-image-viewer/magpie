# RAW v3n spike: v1 structure with the v2 noise model, a pattern fix, a floor and a best-subtile form (2026-10-06)

Branch `rawnoise-v3n`. Spike code, numpy only, in `analysis-scripts/rawnoise/v3n/` (throwaway headers). No runtime change, no version constant bumped. Labels are the user's own human grades (854 frames) and human picks (round 2). No agent labels are used.

## What was built

All five variants are one function (`v3n.compute_v3n`); every constant was frozen before scoring.

- n0: RAW Detail v1 as shipped (four-plane G x (R+B) cross spectrum, v1 EDGES, REF = bins 2-3, B2 = bins 6-9, r2 = log10 B2/REF, shrink to -1.5). Reproduces `field/rawfeat.py` exactly (checked on the 854 and tile boxes).
- n1: n0 plus the v2 noise model: per-frame measured gain `a` and high-band factor `nf` (from `rawdetail_v2.prepare`), z divided by the Hann cell-correlation factor `HANN_F = 1.94` (white-noise calibration, `calibrate_v3n.py`, 300 sims per size 64-384 px: 1.84-2.05, no trend). Axes kept.
- n2: n1 plus a pattern-noise fix that keeps the axes. Row offsets: measured on the masked dark strip at the left of the window rows, times a row gain. The gain is the regression slope of the strip's row offsets against the area to its right, measured on the masked top rows (0.2-0.4 over ISO 1600-12800 on the R5 II, about 0 below ISO 1600; `check_rows.py`). Column offsets: measured on the masked top rows (decoded in `read_top`, Wiener weight); if a body has fewer than 24 usable top rows, estimated from the window itself (robust median of its horizontal high-pass). Column offsets on the R5 II are about 0, so on this body n2 is a row correction.
- n3: n2 plus an REF floor: `r2 = log10(max(S_B2, 1e-3 S_REF') / S_REF')`, `S_REF' = max(S_REF, 3 sd_REF)` (`K_FLOOR = 3`, a priori).
- n4: n3 as a best-subtile form: r2 per 128 px sensor subtile at hop 64, subtiles with reference z >= 3, 75th percentile, shrunk like a window; the prior if no subtile qualifies. (Subtile 128 px of the 64-128 px range allowed.)

Module API (`v3n.py`): `reading(path, box) -> float` (score of `CHOSEN`, posterior log10 B2/REF, larger = sharper, NaN if unreadable; box in embedded-JPEG px as the viewer's AF box) and `cellmap(path, box) -> 2-D array` (posterior r2 of each 64 px sensor tile at hop 32 over the window, i.e. the box plus its margin). `CHOSEN = 'n1'` (rule below).

## Data and protocol

- 854 graded frames: `merged_v2.csv` rows kept as `v3lib.load854` keeps them: 839 rows (pos 515 sharp, neg 324 not sharp for target a). Univariate AUC of each posterior (higher = sharper), and the same score inside the Fusion Score form (5 JPEG inputs + posterior + z2 log10, Ln interactions, LOBO ridge by burst, lambda 5). Burst bootstrap 2000 draws (seed 20261006), paired differences against v1 on the same rows. ISO bands <1600 (50 rows, all sharp, so no AUC), 1600-5000 (601), >=6400 (188).
- Round-2 tiles (296 picks: J 160, v1 49, v2 87; 153 bursts). Common reference: 2010 random 256 px grid tiles of 201 frames outside the 854 and the round-2 picks (67 frames and 670 tiles per ISO band), `select_ref.py`, seed 20261007. Every reading (J5 `j5_tot`, v1 `v1_tot`, v2 `r2post_v2`, n0-n4 posteriors) of a tile is ranked in the reference scores of its ISO band. Verdict: rank >= 0.67 sharp, <= 0.33 soft, else mid; mid counts wrong. J-picked accuracy: of the 159 J-picked tiles where J's verdict is sharp or soft, the share where the variant's verdict equals J's. v1/v2-picked agreement: verdict equals the picked reading's verdict (126 tiles with non-mid verdict). The tile `label` is not used as an outcome.
- FB: 77 tiles (pick J, J rank >= 0.67, v1 and v2 tile ranks < 0.3 in the round-2 picker ranks). The brief's "false-sharp out of 77" is ambiguous: the user picked J on these tiles, so a sharp verdict agrees with the pick. The table gives sharp / soft / mid counts out of 77; a reading is "wrong" on FB when it is not sharp.
- Scripts: `calibrate_v3n.py`, `check_rows.py`, `select_ref.py`, `feat_v3n.py` (modes 854, tiles, ref), `eval_v3n.py`. Features, the reference file list and tiles, and the tables are in `$MAGPIE_SCRATCH/rawnoise/v3n/`: `feat854_v3n.csv`, `tiles_v3n.csv`, `ref_v3n.csv` (reference tile values: J5, v1, v2, n0-n4 and their parts), `ref_frames.csv` and `ref_tiles.csv` (file list and tile boxes for the rater), `eval_v3n.md`, `eval_v3n.json`.

## 854 results (target a, sharp vs rest; AUC with burst bootstrap 95 % CI; difference vs v1 on the same rows)

Univariate:

| score | pooled | pooled - v1 | ISO 1600-5000 | - v1 | ISO >=6400 | - v1 |
|---|---|---|---|---|---|---|
| v1 | 0.879 [0.847, 0.908] | | 0.889 [0.858, 0.914] | | 0.877 [0.804, 0.935] | |
| v2 | 0.856 [0.812, 0.893] | -0.023 [-0.052, -0.002] | 0.879 [0.841, 0.910] | -0.009 [-0.025, 0.006] | 0.821 [0.634, 0.914] | -0.056 [-0.232, 0.026] |
| J5 | 0.834 [0.739, 0.913] | -0.045 [-0.143, 0.045] | 0.889 [0.845, 0.921] | -0.000 [-0.035, 0.027] | 0.601 [0.494, 0.904] | -0.275 [-0.386, 0.040] |
| n1 | 0.880 [0.847, 0.908] | +0.001 [-0.000, 0.003] | 0.889 [0.858, 0.915] | +0.000 [-0.001, 0.001] | 0.881 [0.808, 0.938] | +0.004 [-0.001, 0.011] |
| n2 | 0.879 [0.847, 0.908] | +0.001 [-0.000, 0.002] | 0.889 [0.858, 0.915] | +0.000 [-0.001, 0.001] | 0.879 [0.806, 0.937] | +0.002 [-0.001, 0.006] |
| n3 | 0.879 [0.847, 0.908] | +0.001 [-0.000, 0.002] | 0.889 [0.858, 0.915] | +0.000 [-0.001, 0.001] | 0.879 [0.806, 0.937] | +0.002 [-0.001, 0.006] |
| n4 | 0.839 [0.782, 0.883] | -0.040 [-0.074, -0.014] | 0.866 [0.819, 0.901] | -0.022 [-0.052, -0.000] | 0.778 [0.702, 0.867] | -0.099 [-0.159, -0.007] |

n0 is v1 (difference 0). Fusion Score form (pooled, 1600-5000, >=6400; v1: 0.903, 0.910, 0.861): n1 -0.004 [-0.008, -0.000], -0.001, -0.013 [-0.027, -0.003]; n2 and n3 the same to three digits; n4 -0.019 [-0.041, -0.003], -0.010 [-0.025, 0.003], -0.057 [-0.105, 0.006]. Target b (sharp or slight vs soft; v1 pooled 0.918 [0.880, 0.956]): n1-n3 pooled differences +0.001 [-0.001, 0.003]; n4 +0.004 [-0.021, 0.018] (ISO >=6400: -0.096 [-0.175, 0.089]); the other cells are in `eval_v3n.md`. Rows per condition: pooled 839, 1600-5000 601 (332 sharp, 269 not), >=6400 188 (133, 55), <1600 50 (all sharp).

## Round-2 tile results (common reference, ranked within ISO band, 2000 bursts bootstrap)

| reading | J-picked: verdict = J (n 159) | v1/v2-picked agreement (n 126) | v1-picked (40) | v2-picked (86) | FB sharp / soft / mid of 77 |
|---|---|---|---|---|---|
| J5 | 1 by construction | 0.421 [0.323, 0.516] | 0.475 | 0.395 | 76 / 0 / 1 |
| v1 | 0.396 [0.307, 0.488] | 0.841 [0.762, 0.915] | 1.000 | 0.767 | 30 / 7 / 40 |
| v2 | 0.843 [0.771, 0.903] | 1 by construction | 1 | 1 | 73 / 2 / 2 |
| n0 | 0.377 [0.290, 0.469] | 0.857 [0.779, 0.924] | 0.800 | 0.884 | 26 / 8 / 43 |
| n1 | 0.415 [0.318, 0.516] | 0.873 [0.804, 0.936] | 0.825 | 0.895 | 29 / 8 / 40 |
| n2 | 0.409 [0.313, 0.512] | 0.873 [0.804, 0.936] | 0.825 | 0.895 | 28 / 8 / 41 |
| n3 | 0.220 [0.145, 0.300] | 0.738 [0.642, 0.838] | 0.750 | 0.733 | 8 / 10 / 59 |
| n4 | 0.673 [0.582, 0.760] | 0.952 [0.911, 0.985] | 0.975 | 0.942 | 51 / 1 / 25 |

Paired differences vs n0 on the same tiles (J-picked / v1-v2-picked): n1 +0.038 [+0.012, +0.068] / +0.016 [+0.000, +0.041]; n2 +0.031 [+0.006, +0.060] / +0.016; n3 -0.157 [-0.225, -0.097] / -0.119 [-0.197, -0.055]; n4 +0.296 [+0.216, +0.379] / +0.095 [+0.039, +0.162].

Choice rule (n1-n4, 854 pooled paired difference vs v1 with CI lower bound > -0.02 and point >= -0.01): n1, n2, n3 pass, n4 fails (-0.040 [-0.074, -0.014]); by J-picked accuracy n1 (0.415) is first. The Fusion-form difference gives the same pass set and pick. So the rule picks n1 and `CHOSEN = 'n1'`.

## Caveats and things the numbers say

- The rule's pick n1 hardly changes v1 on tiles: J-picked accuracy 0.415 vs v1 0.396 (0.377 for n0 on the common reference). Neither the v2 noise model nor the row fix covers the J-picked tiles. n2 and n3 move the 854 numbers by less than 0.002.
- The n4 best-subtile form is the only variant that reads the J-picked and FB tiles (J-picked 0.673, FB sharp 51 of 77) and also raises v1/v2-picked agreement, but it loses 0.040 AUC on the 854 (pooled univariate), 0.099 at ISO >=6400. magpie decides.
- The floor (n3) does nothing on the FB and sharp-texture tiles (kill check: r2 identical to n0 on all 77 FB tiles and on 4 of 4 sharp-texture tiles; S_REF is 160-2000 noise sd there, so the floor never binds). It changes the reference distribution instead: n0's r2 is undefined on 262 of 2010 reference tiles (they get the prior), n3 gives them finite floored r2, which shifts the reference distribution and so the ranks of all tiles; hence n3's verdicts drift to mid (135 mid of 296) and its J-picked accuracy falls. That drop is a property of the common reference, not a cleaner reading of the tiles.
- FB tiles are not weak-REF tiles: v1 reads them soft because r2 is low (median -1.27) with REF strong, so a floor under REF cannot help; the bokeh and flat-background failure sits in the whole-window ratio, which is what n4's best subtile addresses.
- The common reference is random grid tiles over whole frames, mostly flat or empty (v2 state: nodetail 1103, lowsnr 522, detail 385 of 2010), while the round-2 picks are all v2 detail tiles. Against it every reading ranks the picks high (v2 291 of 296 sharp, n4 249, J 192, v1 189). This saturation makes the v2 J-picked agreement (0.843) mostly "both say sharp"; read the J-picked table with that in mind. A sensitivity pass, not the protocol, ranks against the 385 reference tiles that RAW v2 calls detail: J verdicts 167 sharp / 68 soft / 61 mid, v1 and n0-n3 have 0.075-0.082 J-picked accuracy (they say soft or mid on almost all J-picked tiles), v2 0.101, n4 0.258 [0.190, 0.331]; FB sharp 76 for J, 0 for n0-n3, 1 for v1 and v2, 11 for n4. The ordering n4 > rest holds in both.
- Pattern fix: the row gain is measured on the top strip and assumed to apply to the window rows. Only the R5 II was examined; the column fallback (body with too few top rows) is untested on a real file. The J5 `es` used for tile J scores is the frame's AF-box value (approximate), as in `feat_tiles.py`.
- Reference tiles use per-frame `a_frame` and `nf_frame` for n1-n4, v2 uses the pooled noise of its table; n0 and v1 are the same code.
- 15 of the 854 rows are dropped by `load854` (missing tile-75 or v1 features), as in the earlier v3 spike.

## Timings (one thread, `time.perf_counter`, median over 30 random items, second warm call, `OMP/OPENBLAS_NUM_THREADS=1`)

Prepare (raw decode, v2 gain and noise, masked top rows, shared by all variants): AF box 169 ms, 256 px tile 141 ms (decode dominates; the same decode v1 and v2 pay). Compute per variant, ms (median, p90):

| variant | AF box compute | 256 px tile compute |
|---|---|---|
| n0 | 5 (29) | 3 (4) |
| n1 | 4 (29) | 2 (3) |
| n2 | 5 (32) | 4 (5) |
| n3 | 5 (28) | 4 (8) |
| n4 | 11 (77) | 11 (17) |

Prepare plus compute for n0: 180 ms per AF box, 148 ms per tile; for the chosen n1: 179 and 144; for n4: 196 and 155. The 10-worker feature run took longer per box (CPU contention, cold files): those `ms_*` columns in the feature CSVs are not the timings above.

## Unverified

- Row gain on the lit window rows, other bodies, the column fallback.
- Whether the common reference (random frame tiles) is the right rank basis for tiles the picker chose from detail areas; the sensitivity pass gives a different absolute accuracy and the same order.
- J-picked tiles where J's own verdict is mid (1 of 160) are left out of the J-picked accuracy; ties in rank use the average rank.
