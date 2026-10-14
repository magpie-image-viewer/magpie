# Band Ladder in the runtime (2026-10-14)

Branch `band-ladder-runtime`. `field/bandladder.py` computes the five-octave Band Ladder on the decoded window of Burst
Registration (no extra decode, about 5.7 ms per frame), stored in the registration cache (`RGD_V` rgd3, `BL_V` bl1), with columns
`bl_x`, `bl_rel` and `bl_term = clip(bl_rel / 5, -0.6, 0.5)`. The clip is the 1st to 99th percentile range of `bl_rel / 5` on set P
(-0.51 .. +0.40), widened. The Fusion Score logit gains `bandladder.W_TERM x bl_term` next to `regdetail.W_TERM x gd_rel`.

## Fit on set P (human Pair Rating picks; offset logistic, 377 frames, 40 bursts, 1337 pairs with |du| > 0.28)

Pair accuracy of mg_p, paired difference against the current score (merged11 + Green Detail 2.19), burst bootstrap 95 % CI:

- merged11 alone: 0.760 (-0.019 [-0.033, -0.007])
- current (GD 2.19): 0.779
- joint in-sample (GD 2.011, BL 0.091): 0.780 (+0.001 [-0.002, +0.003])
- joint leave-one-burst-out: 0.777 (-0.002 [-0.006, +0.001]); fold weights GD 1.72..2.69, BL -0.31..1.42
- Band Ladder only (2.239): 0.767 (-0.013 [-0.030, +0.003])

The joint weight is not different from 0 and leave-one-burst-out accuracy fell, so `W_TERM` is 0.0 and `MODEL_V` is not bumped
(mg_p is unchanged bit for bit). Whoever sets a non-zero weight bumps `MODEL_V` in `field/merged.py`.

## Held-out: high-ISO human picks (6 stacks, 114 pairs, 110 without a tie)

`analysis-scripts/bandladder/06_hiiso_check.py`. The card was not mounted, so this is a proxy: mg_p_base and gd_rel from the earlier
runtime runs, Band Ladder from the spike's fixed 288 px AF-box zone (not the registered crop).
Current 0.764; joint 2.011/0.091 0.764 (same); Band Ladder only 0.755 (-0.009 [-0.051, +0.026]); GD 2.19 + BL 0.5 (illustration,
not a fit) 0.773 (+0.009 [0.000, +0.027]). Tiny set, no verdict.

Scripts: `04_p_features.py` (runtime read on set P's registered crops), `05_fit_weights.py` (joint fit), `06_hiiso_check.py`.
