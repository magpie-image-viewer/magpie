# Edge Spread, typical-edge pooling (spike, 2026-10-07)

Numbers only, no verdict. Labels: the user's human grades on the 854 set (fresh copy of 2026-10-07 for the headline). Code: `analysis-scripts/rawnoise/es/dump_contours.py` (per-contour dump) and `pool_eval.py` (offline poolings and evaluation). Bulk output: `<scratch>/rawnoise/es2/` (`pool_eval.md` has every table).

## Coverage (the main limit)

- The dump covers 208 of 839 rows (13 bursts, 130 sharp and 78 not-sharp rows; no ISO < 1600 row). The 20-minute wall budget ran out under heavy machine load. Bursts holding both classes were dumped first.
- The flagged frames R52_7996, R52_7998, R52_8053 and the neighbours R52_7997, R52_8054 are NOT in the dump, so their ranks are not reported.
- Picks test: 27 of 104 round-4 items were readable.
- Bootstrap unit: the burst (2000 resamples, seed 20261006). CIs rest on 13 bursts.

## Pooled AUC on the 208 rows (v1 = 0.918 [0.877, 0.970])

- rgb|best10|sig8|ex: 0.667 [0.524, 0.837]; paired diff vs v1 -0.251 [-0.391, -0.079]; coverage 0.99.
- rgb|best30|val3|ex: 0.651 [0.525, 0.831]; diff -0.267 [-0.376, -0.079].
- es|best10|sig8|ex: 0.648 [0.527, 0.822]; diff -0.269 [-0.389, -0.086].
- spike-1 s1|rgb_sigma: 0.625 [0.508, 0.795]; coverage 0.93. s1|es_sigma: 0.533 [0.439, 0.699]; coverage 0.76.
- plain medians: es|med|det1|raw 0.511 [0.425, 0.636]; rgb|med|det1|raw 0.593 [0.488, 0.741].
- Every variant has a paired diff vs v1 clear of 0 on the negative side. ISO band 1600-5000 and N bands are in `pool_eval.md` (wide CIs; one burst in some cells).
- Fresh labels (133 of 208 same rows, y changed on 3 rows): v1 0.921; best candidate 0.604 [0.495, 0.830] (es|best10|sig8|ex).

## Fusion add-on (LOBO ridge, candidate in the RAW slot)

- v1 in the slot: 0.936 [0.904, 0.972]; JPEG-only 0.907 [0.852, 0.951].
- Candidate replaces v1: all below v1 (for example rgb|best10|sig8|ex 0.897, diff -0.039 [-0.102, 0.001]).
- Candidate added next to v1 (gain over v1): es|med|det1|raw+v1 +0.004 [-0.001, 0.009]; s1|es_sigma+v1 +0.003 [-0.003, 0.008]; the best10 variants -0.005 to -0.008. No gain CI is clear of 0 on the positive side.

## Within-burst (12 bursts, 947 pairs)

- v1 0.894 [0.865, 0.964]; Fusion(v1) 0.919 [0.896, 0.977].
- Candidates 0.518 to 0.670; every diff vs v1 is clearly negative (best: rgb|med|det1|raw 0.670, diff -0.224 [-0.325, -0.102]).

## Picks agreement (27 items, rule / strict)

- v1 0.667 / 0.556; n4 0.741 / 0.741.
- rgb|best10|sig8|ex 0.519 / 0.407 (diff vs v1 -0.148 [-0.414, +0.104] / -0.148 [-0.407, +0.115]); es|best10|sig8|ex 0.481 / 0.370.
- Spike-1 and medians 0.26 to 0.37 / 0.15 to 0.22.
- The es variants are ranked inside the 854 zones of the same ISO band (stand-in reference), the other readings use the card ranks of the picks file.

## Timing

- Pooling alone: 11.2 us per zone per variant (`time.perf_counter`, mean over 25376 calls).
- `edge_spread` per zone: es mean 1443 ms, rgb 3011 ms in a 20-zone test; under the loaded full dump es mean 8497 ms, median 5834 ms, rgb mean 24201 ms (the latter is wall time on a busy machine).

## Unverified

- Selection of the best variants on the same labels (bias in the candidates' favour).
- Weight `t` is only a proxy for contrast over noise; the dump holds no amplitude or noise.
- The picks reference is a stand-in with different zone sizes. N_eff is not applied (plain N).
- Only 13 bursts; the full 839-row dump is not done. Step 0 zone-level medians and q25 on the full set were all about 0.49 to 0.54.
