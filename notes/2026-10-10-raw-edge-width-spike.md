# RAW Edge Width spike (proposed algorithm), 2026-10-10

Research spike of eagle's RAW Edge Width design (`notes/eagle/2026-10-10-raw-edge-input-design.md`, prototype
`notes/eagle/proto/2026-10-10-raw-edge-input.py`). No runtime change, no verdict: the numbers and the mechanical adoption and
kill checklist are given for magpie to decide. All labels are **human** grades or **human** picks (the 854 graded AF boxes,
the round-2 tile picks, the round-6 picks). No agent labels are used. D8 (rescue labels) is out of scope.

Code: `analysis-scripts/rawnoise/edgewidth/` (throwaway, numpy only). Bulk output: `<scratch>/edgewidth/`.

- `ew.py`: port of the prototype plus the saturation rule (SAT_K 3.0, SAT_R 9.0, ZONE_MARGIN 8).
- `d0_synth.py`: D0. `extract.py`: readings of real zones. `common.py`: data join, Fusion forms, metrics.
- `analyze854.py`: D1, D2-D3, D5, D6. `analyze_tiles.py`: D4. `analyze_r6.py`: D7. `checklist.py`: adoption and kill rules.
- `make_images.py`: side-by-side images.

Eagle's constants are unchanged: SD 1.5, scales 0.6 / 1.5 / 3.0, band 5, COS_MIN 0.87, T_GRID (3.0 ... 5.0), FDR_MAX 0.05,
MIN_CORE 20, MIN_BLOCKS 4, MAX_CORE_SHARE 0.5, block 16, mu0 log2(1.6), tau0 1 (p0 prior). Primary prior: EB from the 854 set,
mu0 0.365, tau0 0.609 (log2 sensor px). Bootstrap: by burst, 2000 resamples, seed 20261006 (`v3lib.resamples`).

## Job 1 (separate commit): black level in the edge mask

`field/rawgate.py` `detect_edge_mask` now subtracts the frame's own black level (R and B planes) before the noise variance.
`GATE_V` suffix `+gx` became `+gx2`. Mask pixels (half-res px, core / mask) before and after:

| frame | ISO | before | after |
|---|---|---|---|
| R52_7703 | 1600 | 3914 / 8993 | 7854 / 12163 |
| R52_7823 | 1600 | 4187 / 9446 | 8171 / 12155 |
| R52_7587 | 3200 | 2977 / 11704 | 9876 / 17949 |
| R52_7990 | 2500 | 2366 / 5530 | 4581 / 8236 |
| R52_8552 | 5000 | 108196 / 241736 | 194704 / 360855 |
| R52_7670 | 5000 | 7318 / 19434 | 13752 / 27449 |
| R52_6491 | 8000 | 1718 / 7709 | 7320 / 27737 |
| R52_6490 | 8000 | 24 / 181 | 201 / 1317 |
| R52_8525 | 12800 | 1668 / 6543 | 6316 / 25407 |
| R52_6466 | 12800 | 0 / 0 | 9 / 195 |

## D0 synthetic reproduction

`d0_synth.py` against eagle's `run3.txt`: 28 of 28 result lines match in state and s_hat to within 0.02 sensor px; the d' table
is reproduced. 32 of 32 flat zones are state none, 30 of 32 with exactly 0 core px (two zones have 1 and 2 core px, below
MIN_CORE). The noise-free calibration table and the type-invariance rows (step, 2 px line, texture) agree with the prototype.

## D1 mask census (854 set, 835 usable rows)

- States by ISO band (edge: core share <= 0.5; texture: core share > 0.5, still a valid reading; none; lowsnr):
  - ISO < 1600: n 50, none 0, texture 13, edge 37, lowsnr 0.
  - ISO 1600-5000: n 601, none 0, texture 559, edge 42, lowsnr 0.
  - ISO >= 6400: n 184, none 0, texture 80, edge 104, lowsnr 0.
- False share (opposed / aligned pixel pairs at the chosen t): median 0.0000 in all bands; p95 0.0002 / 0.0004 / 0.0007; max
  0.0011 / 0.0070 / 0.0026. Core px median 2778 / 8162 / 8702.
- Orientation of the core gradient axis (18 bins; uniform 0.167 per 3-bin group). Vertical axis = row pattern noise signature:
  - ISO < 1600 0.140; ISO 1600-5000 0.203; ISO >= 6400 0.192. Horizontal axis 0.192 / 0.157 / 0.148.
  - Round 6 featureless stratum (81 zones): vertical 0.199, horizontal 0.139; all items vertical 0.187, horizontal 0.159.
- Reading: almost every ISO 1600-5000 zone is state texture (core share > 0.5), so the reading there is a texture reading,
  not a clean edge reading. The edge-state-only AUC is given in D2.

## D2-D3 univariate AUC and within-burst pair accuracy (854 set; target a = sharp; bursts bootstrapped)

AUC target a [95 % CI]. v1 = stored `lum_r2post`, tile75 = `fa_tile75`, higher = sharper. xE = x_E (EB prior).

| subset | rows (pos, bursts) | xE | v1 | tile75 | xE - v1 | xE - tile75 |
|---|---|---|---|---|---|---|
| pooled | 835 (511, 47) | 0.811 [0.770, 0.848] | 0.882 [0.850, 0.910] | 0.820 [0.731, 0.895] | -0.071 [-0.112, -0.032] | -0.009 [-0.095, +0.087] |
| ISO 1600-5000 | 601 (332, 32) | 0.789 [0.739, 0.837] | 0.889 [0.858, 0.914] | 0.869 [0.829, 0.904] | -0.100 [-0.144, -0.057] | -0.080 [-0.127, -0.030] |
| ISO >= 6400 | 184 (129, 12) | 0.828 [0.766, 0.877] | 0.889 [0.840, 0.945] | 0.576 [0.461, 0.890] | -0.061 [-0.129, -0.000] | +0.252 [-0.079, +0.360] |

ISO < 1600 (50 rows) has one class only. EB against p0 prior: pooled difference -0.000 [-0.003, +0.003].

- Target b (sharp or slight), xE: pooled 0.873 [0.828, 0.914]; ISO 1600-5000 0.857 [0.811, 0.908]; ISO >= 6400 0.804
  [0.703, 1.000]. v1: 0.919 / 0.925 / 0.870. xE - v1 pooled -0.047 [-0.085, -0.007].
- State edge only (real edge mask), target a: pooled 183 rows xE 0.798 [0.684, 0.864], v1 0.865; ISO >= 6400 104 rows xE
  0.814 [0.726, 0.871], v1 0.904.
- Coverage (state edge or texture, finite reading): 1.000 in all bands; state edge share 0.740 / 0.070 / 0.565.
- Within-burst pair accuracy, xE [CI]: pooled 0.808 [0.761, 0.844] (6922 pairs; v1 0.868, tile75 0.832); ISO 1600-5000 0.803
  [0.753, 0.830] (5958 pairs); ISO >= 6400 0.835 [0.604, 0.903] (951 pairs; v1 0.858, tile75 0.683).

## D4 round-2 tiles (egc-fb protocol; 296 tiles, 2010 reference tiles ranked within the ISO band; FB 77)

Verdict sharp >= 0.67, soft <= 0.33, else mid (counted wrong). E = x_E; Ru = ungated RAW Detail Fusion v1 form.

| reference | reading | J-picked agree (n 159) | v1/v2-picked agree | FB sharp / soft / mid | FB sharp share |
|---|---|---|---|---|---|
| common | E | 0.553 [0.466, 0.637] | 0.627 [0.528, 0.715] (126) | 36 / 1 / 40 | 0.468 [0.333, 0.600] |
| common | Ru | 0.296 [0.213, 0.384] | 0.746 [0.645, 0.843] (126) | 18 / 4 / 55 | 0.234 [0.125, 0.354] |
| detail-only | E | 0.440 [0.355, 0.529] | 0.567 [0.469, 0.667] (127) | 20 / 12 / 45 | 0.260 [0.159, 0.361] |
| detail-only | Ru | 0.069 [0.031, 0.113] | 0.890 [0.825, 0.946] (127) | 1 / 34 / 42 | 0.013 [0.000, 0.045] |

- E - Ru, FB sharp share: common +0.234 [+0.064, +0.396]; detail-only +0.247 [+0.145, +0.350].
- E - Ru on J-picked tiles: common +0.258 [+0.130, +0.377]; on v1/v2-picked tiles -0.119 [-0.213, -0.028] (E is worse
  where the user picked a RAW reading; detail-only -0.323 [-0.436, -0.212]).
- Direct tile AUC of x_E against the picked-reading label (sharp vs soft verdict of the reading the user picked; mid dropped;
  284 tiles, 262 sharp, 149 bursts): common 0.999 [0.996, 1.000]; detail-only 0.987 [0.955, 1.000]. Ru 0.336 / 0.363. Caveat:
  all 22 soft tiles (28 detail-only) are J-picked tiles where J says soft; J's verdict comes from JPEG edge width, which x_E also
  measures, so the label is partly the same measurement. The contrast is easy (median s_hat 7.1 against 1.3 sensor px). On the
  RAW-picked tiles only (127, 121 sharp, detail-only reference) xE 0.955 [0.839, 1.000] against Ru 0.888 [0.681, 0.996], difference
  +0.066 [-0.125, +0.304].
- Median s_hat (sensor px, unshrunk): FB tiles 1.38 (q25 1.22, q75 1.58, n 77); other user-sharp 1.28 (n 60); user-soft 7.12
  (n 22, common) or 6.00 (n 28, detail-only); user-sharp 1.30 (n 262). One tile of 296 is state none.

## D5 leave-one-burst-out Fusion fits (ridge 5; fit on ISO >= 1600; target a; paired differences)

M0 = fa_p, fa_tile75, lum_r2post, lum_z2_log10 (x 1, Ln) plus Ln. F1 = M0 + x_E with its own Ln interaction. F2 = one edge
slot blending z_tile75 to z_E by alpha(Ln) (D picked in each fold: 0.1 in 19 folds, 0.25 in 10, 0.5 in 18; L0 median 0.68).

| subset | rows (bursts) | M0 | F1 | F2 | F1 - M0 | F2 - M0 |
|---|---|---|---|---|---|---|
| 785 pooled | 785 (43) | 0.894 [0.864, 0.922] | 0.899 [0.867, 0.926] | 0.898 [0.870, 0.923] | +0.004 [-0.003, +0.011] | +0.004 [-0.006, +0.013] |
| 785 ISO 1600-5000 | 601 (32) | 0.908 | 0.909 | 0.906 | +0.001 [-0.006, +0.006] | -0.002 [-0.008, +0.002] |
| 785 ISO >= 6400 | 184 (12) | 0.876 [0.800, 0.950] | 0.885 [0.822, 0.953] | 0.883 [0.831, 0.933] | +0.009 [-0.009, +0.036] | +0.007 [-0.041, +0.051] |
| 835 pooled | 835 (47) | 0.905 [0.874, 0.933] | 0.909 [0.878, 0.936] | 0.908 [0.878, 0.933] | +0.004 [-0.003, +0.010] | +0.003 [-0.006, +0.012] |

The 835 set adds the 50 ISO < 1600 rows (scored by models fitted on ISO >= 1600).

- Target b ISO >= 6400: F1 - M0 +0.011 [-0.001, +0.025]; F2 - M0 +0.013 [+0.000, +0.025].
- Within-burst pair accuracy: pooled M0 0.903, F1 0.906, F2 0.900 (F1 - M0 +0.003 [-0.002, +0.008]); ISO >= 6400 (951 pairs) M0
  0.887, F1 0.899, F2 0.880 (F1 - M0 +0.012 [+0.005, +0.025]; F2 - M0 -0.007 [-0.063, +0.003]).
- Balanced accuracy over four grades at the level cuts (0.78, 0.31, 0.14), 785 pooled: M0 0.534 [0.464, 0.618], F1 0.530, F2
  0.522; ISO >= 6400: M0 0.490, F1 0.505, F2 0.487 (all CIs overlap).
- Effective weights (z units, median over 47 folds, at Ln = lo and hi): x_E in F1 +0.319 at lo, +0.525 at hi (positive in all
  47 folds, hi - lo +0.206). fa_tile75 in M0 +1.284 at lo, +0.617 at hi; in F1 +1.293 and +0.622. F2 edge slot +1.232 at lo and
  +1.219 at hi (the blend moves weight from tile75 to x_E as Ln rises; the net weight stays flat). Fit on all ISO >= 1600 rows:
  M0 bias +0.194, F1 bias +0.244, F2 L0 0.69, D 0.25.

## D6 FB-like subset of the 854 set

Defined before scoring: `fa_tile75` rank >= 0.67 and `lum_r2post` rank < 0.30 within the ISO band. Size 19 of 835 rows, 10
bursts; human grade mix sharp 13, slight 4, soft 1, verysoft 1. **Only 6 non-sharp frames (< 15): weak evidence.**

- AUC target a, pooled 19 rows (13 sharp): M0 0.679 [0.250, 0.985], F1 0.731 [0.379, 1.000], F2 0.705, xE 0.641, v1 0.731;
  F1 - M0 +0.051 [-0.046, +0.241].
- ISO >= 6400, 10 rows (6 sharp): M0 0.875, F1 0.875, F2 0.917, xE 0.708, v1 0.875; F1 - M0 +0.000 [-0.333, +0.333].
- Pairs: 6 pooled (5 at ISO >= 6400): F1 0.833 against M0 0.500, v1 0.500; CIs span 0 to 1.
- Median x_E by grade: sharp -0.545 (n 13), slight -0.753 (n 4), soft -0.933 (n 1), verysoft +0.147 (n 1).

## D7 round-6 picks (human picks of the reading that matches what the user sees)

159 scored items, 75 bursts (picks: ungated 29, jpeg 47, gated 83). The items are not a random sample (strata chosen for
gated-versus-ungated disagreement or featureless frames). A reading agrees when its rank is on the same side of 0.5 as the
label, taken from the picked reading's rank. Items' states: texture 82, edge 77. Check: Pearson r between the runtime
ungated score and the refit M0u over the items 0.887.

Two rank references for the Fusion forms. ...u ranks against the LOBO values of the 854 set. ...p ranks the logit against the
M0u logits of the round-6 pool frames in the same band (the same reference as `ungated`; M0p exact in kind, F1p and F2p an
approximation). The p version is the fair one for the comparison against `ungated`. x_E is ranked against the 854 set only
(the pool has no zone boxes).

Agree share [95 % CI], burst bootstrap:

| subset | items | ungated | xE | M0p | F1p | F2p | F1p - ungated | F1p - M0p | F1u - M0u |
|---|---|---|---|---|---|---|---|---|---|
| pooled | 159 | 0.893 [0.842, 0.937] | 0.667 [0.582, 0.747] | 0.849 | 0.843 [0.764, 0.909] | 0.862 | -0.050 [-0.132, +0.019] | -0.006 [-0.029, +0.014] | +0.019 [-0.014, +0.058] |
| ISO >= 6400 | 78 | 0.846 [0.761, 0.915] | 0.782 [0.684, 0.877] | 0.859 | 0.846 [0.725, 0.934] | 0.872 | +0.000 [-0.104, +0.098] | -0.013 [-0.063, +0.029] | +0.038 [-0.029, +0.119] |
| ISO 1600-5000 | 61 | 0.934 [0.869, 0.985] | 0.525 [0.388, 0.662] | 0.885 | 0.885 | 0.902 | -0.049 [-0.119, +0.000] | +0.000 | +0.000 |
| ISO < 1600 | 20 | 0.950 [0.786, 1.000] | 0.650 [0.381, 0.917] | 0.700 | 0.700 | 0.700 | -0.250 [-0.588, +0.000] | +0.000 | +0.000 |
| featureless | 81 | 0.864 [0.787, 0.931] | 0.679 [0.566, 0.789] | 0.852 | 0.864 [0.774, 0.939] | 0.901 [0.829, 0.963] | +0.000 [-0.078, +0.076] | +0.012 | +0.037 [+0.000, +0.100] |

- x_E alone agrees less than ungated: pooled -0.226 [-0.318, -0.137]; ISO >= 6400 -0.064 [-0.174, +0.044]; featureless -0.185
  [-0.297, -0.071].
- With the 854-set reference (...u) the Fusion forms look worse than ungated (F1u - ungated pooled -0.126 [-0.212, -0.046]);
  that gap is mostly the rank reference: M0u falls to 0.748 while M0p is 0.849 on the same logits.
- Strict agreement (also within 0.15 rank of the picked reading), pooled: ungated 0.799, xE 0.434, M0p 0.723, F1p 0.723, F2p 0.723.
- Featureless stratum strict: ungated 0.790, xE 0.457, M0p 0.728, F1p 0.765, F2p 0.790; F2p - M0p +0.062 [+0.000, +0.139].

## Adoption rule and kill criteria (mechanical output of `checklist.py`; magpie decides)

Adoption (all four conditions):

- A1 F1 - M0 at ISO >= 6400: +0.009 [-0.009, +0.036]; need point >= -0.005 and CI lower >= -0.02: PASS (785 and 835 rows).
- A2 F1 - M0 pooled: +0.004 [-0.003, +0.011]; need point >= -0.005: PASS.
- A3 FB sharp share E - Ru, common reference: +0.234 [+0.064, +0.396]; need CI lower > 0: PASS (detail-only +0.247 [+0.145, +0.350]).
- A4 D4 tile AUC of x_E, common reference: 0.999 [0.996, 1.000]; need >= 0.85: PASS (see the caveat in D4).

Kill criteria:

- K1 xE AUC pooled 0.811 and ISO >= 6400 0.828; met if pooled < 0.80 and ISO >= 6400 < 0.75: not met.
- K2 F1 - M0 at ISO >= 6400 +0.009 [-0.009, +0.036]; met if point < -0.01 with the CI excluding 0: not met.
- K3 FB sharp share E - Ru CI excludes 0 on both references: not met.

## Images

Six side-by-side images (window G1 plane, core mask in red with the zone border in cyan, state, s_hat, x_E, v1 verdict) in
`<scratch>/edgewidth/img/`: `ewimg_fb0..2.png` (every k-th of the 77 FB tiles) and `ewimg_hi0..2.png` (every k-th frame of
ISO >= 6400 of the 854 set; no choice by value). `index.txt` lists the sources. In the inspected examples the mask follows the
edge boundaries (a foreground edge with dilation) and, at ISO 12800, also covers fine texture of the feather pattern.

## Deviations and caveats

- Saturation rule (A2 step 8) added in `ew.py` (SAT_K 3.0, SAT_R 9.0), as briefed. Constants of the prototype are unchanged.
- `load_set` rows: the stored noise dicts predate the `contam` field; it is set to 1.0 (all rows). For ISO >= 1600 the chain
  steps match `fusion.log`; for ISO < 1600 the chain gives 45 frame / 5 pool instead of 13 frame / 37 slope. The fitted rows
  (ISO >= 1600) are not affected; the 50 ISO < 1600 rows are scored only.
- D7: Fusion forms are refit on the stored, uncorrected inputs of the 854 set and scored on the round-6 `af_ungated` frames
  table; two rank references are shown (see D7). x_E has no pool reference.
- D4 tile AUC label overlaps with J (JPEG edge width) in construction; only 22 soft tiles, all J-picked.
- The "texture" state is a valid reading but not an edge reading. ISO 1600-5000 shows 559 of 601 frames in state texture; in
  the 2010 reference tiles none 424, texture 510, edge 1027, lowsnr 49 (the common-reference verdicts of x_E there use the prior
  for none and lowsnr).
- 854 set: 850 of 854 zones were read; 4 raw files were not found (card not mounted: R52_4012, 4013, 4014, 4057). 835 rows
  have a reading, all four M0 inputs and a grade and are the usable set.

## Unverified

- No scratch viewer was used; there is no runtime change in Job 2.
- The images were inspected for two examples only (fb0, hi1).
- Timing of the reading: median 0.14 s per zone (`ms` column of `ew_854.csv`, 12 workers in parallel), not benchmarked further.
