# Edge Gated Cross on flat-background tiles (spike, no verdict)

Question: does Edge Gated Cross (EGC, RAW Detail with the RAW edge mask, sharplib `raw_gated_cross` with the Hann-weighted coverage floor `kGammaFloor` from sharplib main e6b05c3) read the flat-background (FB) tiles the way the user does? Numbers only; no adoption is proposed here. All labels are the user's human picks and grades (no agent labels). Throwaway code: `analysis-scripts/rawnoise/egc_fb/` (`feat_egc.py`, `eval_egc.py`, `make_images.py`). Scratch outputs live under `<scratch>/egc-fb/`.

## Protocol

- Tiles: round-2 picker tiles, 296 tiles in 153 bursts (picks J 160, v1 49, v2 87). FB set: 77 tiles (J picked, J rank >= 0.67, v1 and v2 tile ranks < 0.3). JW: 136 tiles where the user took a RAW reading against J.
- Readings per tile and per graded frame: ungated (Ru, recomputed with the per-frame noise slope `a_frame`), EGC at floors 0, 0.01, 0.02, 0.05 (G0 ... G0.05), gamma, mask px. Two score families: the Fusion v1 form (RAW proxy built from `fa_sn`, `lum_r2post`, `lum_z2_log10`, as `readings.v1`) and the posterior alone (Pu, PG*). Stored picker values v1s, v2, v3n n0 and n4 appear for the reproduction check.
- Verdict: each reading is ranked among the 2010 common-reference tiles of its ISO band (v3n `select_ref.py`, seed 20261007). Rank >= 0.67 sharp, <= 0.33 soft, otherwise mid (mid counts as wrong). Sensitivity run (not the protocol): reference restricted to the 385 reference tiles RAW v2 calls detail.
- Floors: the library was built once with floor 0 (scratch build, never committed) to get the true gamma. Floors 0.01, 0.02, 0.05 are derived offline: gated value when the mask was used and gamma >= f, else the zone-ungated fallback the library computes (`mask=None` call). Checked against the real floor-0.02 library run on the 296 tiles: max |diff| 0, library gated 254 = derived 254.
- 854 graded frames: AF-box window, pooled and per-ISO AUC (bands < 1600, 1600-5000, >= 6400), paired difference against stored v1 (and against Pu), burst bootstrap 95 % CI (2000 draws, seed 20261006). Fusion form: LOBO ridge (lambda 5) by burst. Tile CIs are paired differences on the same tiles, burst bootstrap.

## Reproduction of the earlier numbers (FB sharp / soft / mid of 77, common reference)

- J 76 / 0 / 1; v1s 30 / 7 / 40; v2 73 / 2 / 2; n0 26 / 8 / 43; n4 51 / 1 / 25. These match the earlier values.
- Detail-only reference: n4 11, v1s 1, n0 0, J 76 sharp.
- Recomputed ungated (Ru, `a_frame`) reads FB lower than stored v1s (18 vs 30 sharp). The picker stored value used a different `a`; Ru is the production-like baseline and the paired differences below use it.

## FB tiles and picked-tile agreement (Fusion v1 form, common reference)

| reading | J-picked agree [CI] (n 159) | v1/v2-picked agree [CI] (n 126) | FB sharp / soft / mid of 77 | FB sharp share [CI] |
|---|---|---|---|---|
| J | 1.000 | 0.421 [0.323, 0.516] | 76 / 0 / 1 | 0.987 [0.951, 1.000] |
| v1s | 0.396 [0.307, 0.488] | 0.841 [0.762, 0.915] | 30 / 7 / 40 | 0.390 [0.268, 0.517] |
| n4 | 0.673 [0.582, 0.760] | 0.952 [0.911, 0.985] | 51 / 1 / 25 | 0.662 [0.528, 0.781] |
| Ru | 0.296 [0.213, 0.384] | 0.746 [0.645, 0.843] | 18 / 4 / 55 | 0.234 [0.125, 0.354] |
| G0 | 0.377 [0.291, 0.472] | 0.770 [0.681, 0.854] | 24 / 4 / 49 | 0.312 [0.195, 0.447] |
| G0.01 | 0.365 [0.276, 0.461] | 0.746 [0.644, 0.836] | 23 / 5 / 49 | 0.299 [0.179, 0.435] |
| G0.02 | 0.365 [0.276, 0.460] | 0.762 [0.667, 0.851] | 24 / 5 / 48 | 0.312 [0.197, 0.439] |
| G0.05 | 0.333 [0.247, 0.431] | 0.770 [0.674, 0.858] | 22 / 5 / 50 | 0.286 [0.168, 0.420] |

Paired differences against Ru (same tiles):

- G0: J-picked +0.082 [+0.031, +0.138]; v1/v2-picked +0.024 [-0.049, +0.096]; FB sharp share +0.078 [+0.013, +0.147]
- G0.01: +0.069 [+0.019, +0.126]; +0.000 [-0.058, +0.060]; +0.065 [+0.000, +0.134]
- G0.02: +0.069 [+0.019, +0.123]; +0.016 [-0.034, +0.072]; +0.078 [+0.025, +0.143]
- G0.05: +0.038 [-0.007, +0.088]; +0.024 [-0.024, +0.078]; +0.052 [+0.011, +0.107]

Posterior-only family (Pu vs PG*): FB sharp 11 (Pu), 17, 12, 13, 11 (PG0, PG0.01, PG0.02, PG0.05); paired FB sharp share differences all include 0.

Detail-only reference (sensitivity): FB sharp is 1 of 77 for Ru and for every floor (n4 11, J 76).

FB median rank (q25-q75) in the common reference: J 0.98 (0.94-0.99); v1s 0.61; v2 0.78; n4 0.70 (0.65-0.80); Ru 0.60 (0.51-0.66); G0 0.61; G0.02 0.61 (0.52-0.69); G0.05 0.61.

## Mask fill and fallback on FB tiles, by ISO band

| ISO band | FB n | mask fills zone (> 0.8) | no mask used (floor 0) | falls back at 0.01 | at 0.02 | at 0.05 | median gamma | median mask share |
|---|---|---|---|---|---|---|---|---|
| < 1600 | 11 | 0 | 0 | 0 | 0 | 1 | 0.325 | 0.247 |
| 1600-5000 | 45 | 0 | 0 | 0 | 0 | 1 | 0.350 | 0.290 |
| >= 6400 | 21 | 0 | 0 | 0 | 2 | 3 | 0.168 | 0.144 |
| all | 77 | 0 | 0 | 0 | 2 | 5 | 0.272 | 0.270 |

For comparison (floor-0 gamma, mask share of the zone, median): JW (n 136) gamma 0.454, share 0.361, mask > 0.8 of zone on 33; other J-picked (n 83) gamma 0.177, share 0.129, 1 filled; FB (n 77) gamma 0.272, share 0.270, 0 filled.

## 854 graded frames (835 usable)

Pooled, target a (stored v1 AUC 0.882 posterior form, 0.905 Fusion form):

- Posterior alone: PG0 -0.007 [-0.026, +0.012], PG0.01 -0.004, PG0.02 -0.005 [-0.018, +0.010], PG0.05 -0.005 [-0.018, +0.009] against v1; all CIs include 0.
- Target b, posterior alone: PG0 -0.023 [-0.038, -0.005], PG0.02 -0.019 [-0.029, -0.007], PG0.05 -0.018 [-0.027, -0.007]; CIs exclude 0.
- Fusion form, target a, ISO >= 6400 (n 184): PG0 -0.068 [-0.120, -0.025], PG0.01 -0.033 [-0.069, -0.009], PG0.02 -0.017 [-0.044, -0.005], PG0.05 -0.005 [-0.032, +0.014]. ISO 1600-5000 (n 601): -0.003 to -0.002, CIs include 0. ISO < 1600 has no negatives (AUC undefined).
- Gate on the 854 AF boxes: mask used on 832 of 835; gamma >= 0.02 on 773; mask fills the zone on 47 (all at ISO 1600-5000).
- Full tables: `<scratch>/egc-fb/eval_egc.md`.

## Caveats and unverified items

- Ru differs from stored v1s (different `a`); the FB baseline (18 sharp) is therefore lower than the earlier 30.
- 4 of the 854 frames sit on an unmounted external disk (four R52_40xx frames) and could not be decoded; 835 rows are used.
- Floors other than 0.02 are derived offline (exact check done at 0.02 only).
- Mask share is computed in Python at half resolution; the library mask px count agrees (0 FB fills).
- The common reference is mostly flat-background tiles of the same bursts; ranks saturate at the top for J, and verdict thresholds are rank based.
- The 854 side uses the AF-box window; the tile side uses tile windows. Diffraction shift is not applied.
- Single dataset, single day of labels; the FB set is selected on the pickers' own ranks.
- Side-by-side images: eight FB tiles chosen at even spacing in the FB list (`<scratch>/egc-fb/img/fb_00.png` ... `fb_07.png`, index in `index.txt`).
