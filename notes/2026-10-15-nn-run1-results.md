# NN sharpness run1: results on the human test sets (verdict: kill as a runtime candidate)

Design: `notes/2026-10-14-nn-sharpness-design.md` (architecture A, synthetic quincunx blur on sharp RAW windows, auxiliary
loss on machine blur readings, weight 0.3). Training: the user's Windows laptop (RTX 4070), 20000 steps, 644.6 s, best
validation NLL 0.608 (synthetic labels; last val pairacc 0.777, machacc 0.740). Evaluation: sparrow, 2026-10-15, with
`analysis-scripts/nn/eval.py` and `ladder.py`; outputs under `$MAGPIE_DATA/_scratch/nn-design/` (eval-run1, eval-linear2,
ladder-run1, ladder-linear, paired). Labels are HUMAN only: P = the user's pair picks (377 frames, 40 bursts, 1381 pairs),
G = the user's grades (854 frames, 47 bursts), N = the near-miss grades (208 frames, 14 bursts). Burst-bootstrap 95 % CIs.

## Bars (design section 5.5) and results

- P pair accuracy >= 0.854 (Green Detail on the pair crop): net 0.824 [0.739, 0.894] on the pair crop, 0.798 on the
  registered crop. Not met.
- Beat the linear control by +0.02 on the same pairs: net - linear -0.019 [-0.053, +0.013] (pair crop), -0.012
  [-0.031, +0.005] (registered crop); at ISO >= 6400 on the registered crop -0.041 [-0.071, -0.010]. Not met.
- No loss against merged11 on G: AUC 0.896 vs 0.929, -0.033 [-0.058, -0.014]; fails in the 1600-5000 and >= 6400 bands.
  Not met.

## Other numbers

- P, net - merged11: +0.064 [-0.002, +0.129] (pair crop); +0.022 [-0.012, +0.057] (registered crop).
- P, net - (merged11 + Registered Green Detail): +0.003 [-0.031, +0.035]. LOBO combination merged11 + S1 + net adds
  +0.000 [-0.028, +0.022].
- P, net - Green Detail (pair crop): -0.052 [-0.107, -0.003].
- N: net 0.856 vs merged11 0.846, +0.009 [-0.060, +0.060].
- G, net - linear: +0.042 [+0.016, +0.069] (the net generalises to the graded set better than the linear control, but
  both lose to merged11 there).
- Inference (onnxruntime CPU, synthetic input): 480 px crop 24.9 ms on 1 thread, 7.4 ms on 8 threads.

## Verdict (magpie)

Kill run1 as a runtime candidate: it fails all three bars, it is no better than its own linear control on the pair
picks, and it adds nothing to merged11 + Registered Green Detail. Training on synthetic blur alone does not reproduce
what the user's picks rank, most visibly at ISO >= 6400. The kit and run stay in scratch for a later run only if a new
idea changes the training data (for example real defocus ladders from the focus-stack shoots or DPRAW frames as labels).
