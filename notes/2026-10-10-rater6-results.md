# Round 6 (Edge Gated Cross) results, 2026-10-10

Human labels: the user's own picks on the round-6 phone rater (166 items, 159 scored, 75 bursts; picks in
`<scratch>/rater6/picks.csv`, analysis `analysis-scripts/rawnoise/rater6/analyse6.py`, output `<scratch>/rater6/analysis.txt`).
A pick is a zone label (sharp side if the picked reading's rank >= 0.5); every agreeing reading is credited.
CIs: burst bootstrap 95 %.

## Agreement with the user (pooled, 159 items)

- RAW ungated 0.893 [0.843, 0.937]; JPEG 0.786 [0.717, 0.851].
- Gated at floor 0.01 / 0.02 / 0.05: 0.855 / 0.868 / 0.899. Minus ungated: -0.038 [-0.088, +0.006], -0.025 [-0.062, +0.006],
  +0.006 [0.000, +0.021]. At 0.05 the gated reading mostly falls back to ungated.
- ISO >= 6400 (78 items): ungated 0.846, JPEG 0.769, gated 0.02 0.808, 0.05 0.859.
- Featureless (<= 2 JPEG edge tiles, 81 items): ungated 0.864, JPEG 0.778, gated 0.02 0.827 (diff -0.037 [-0.082, 0.000]).
- Disagree stratum (47): ungated 0.851, gated 0.02 0.766 (-0.085 [-0.188, 0.000]).
- Pulse runs (37): gated 0.02 1.000 vs ungated 0.973 (+0.027 [0.000, +0.081]).

Reading: on frames that get a level, Edge Gated Cross does not beat ungated RAW Detail; ungated RAW beats JPEG.

## The target case was not covered

Edge Gated Cross was meant for thin subjects on blurred backgrounds, where the tiles find no detail. In the round-6 pool
(8021 frames, home folders) those are the `noedge` frames: 537 frames with 0 JPEG edge tiles (335 at ISO 12800). They
were outside the round (the pool required a level). On the 394 of them with the RAW gate on:

- the level stays `noedge` with or without gating: the Fusion Score needs JPEG edge tiles, so RAW never scores them;
- the gated pass falls back on 366 of 394 (`raw_gated` False). Correction (eagle, 2026-10-10): the mask is EMPTY there,
  not full. `raw_mask_px` is the library's count of evaluated pixels, which on fallback is the whole zone (median 39 204 px).
  `field/rawgate.py` `detect_edge_mask` computes the noise variance on raw DN with the black level still in, so at
  ISO 12800 the variance is 3-8 times too large and z >= 5 acts as 9-14 sigma: the mask is under-sensitive at every ISO.
  Eagle's visual check of 6 random noedge crops (agent view, not labels): defocused backgrounds, so JPEG noedge was right.

So the problem the algorithm targets is not reached by it today. Fixing it needs (1) a RAW path that scores frames the
JPEG calls `noedge`, (2) a noise-robust RAW edge mask at high ISO, and (3) labels on such frames.
