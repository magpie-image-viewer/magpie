# Probabilistic sharpness score: Timestral-123M and a numpy ordered-probit baseline (eagle, 2026-10-20)

Prototype and held-out comparison against merged14. Labels: the owner's pair picks (HUMAN) for H, C, P, R, V; pair-fit u and u_geo are derived from those picks. No agent labels anywhere. Protos: `proto/2026-10-20-prob-{lib,extract,timestral,eval}.py` (all "PROTOTYPE, not runtime code").

## Verdict

Neither route beats merged14 on accuracy. The numpy ordered-probit baseline (c) reproduces merged14's pair agreement exactly (it keeps the same ordering; the EXIF mean term is a = 0.014 log2 px) and adds calibrated pair probabilities plus a "cannot tell" call. Its per-frame spread adds almost nothing beyond |du| (AUC of the cannot-tell detection +0.005; risk-coverage area +0.1 [-0.1, +0.3]), and interval width alone is anti-predictive of the owner's "cannot tell" (AUC 0.412). Timestral-123M, framed as a leave-one-frame-out burst-context forecast, is worse than a neighbour-mean control and lowers pair agreement by 8.2 points. Recommendation: do not ship Timestral; a "cannot tell" call from |du| (or z) is the useful part and needs no model. Hidden-state route (b) was not run: `timestral/model.py` exposes no ready hidden-state API, and the forecast route had already failed, so the time-box rule applied.

Timestral sizes: the README lists four (5M, 28M, 123M, 209M); only 123M was run.

## Setup

- Harness: merged14 jpeg arm (T8+td, JPEG box below ISO 1600), scene-held-out stages A and B, V1/V2 with the all-rows fit. 131 bursts, 1380 scored frames, 2733 pairs with both frames scored (281 owner "cannot tell"). merged14 reproduces: all 80.0 %, H .829, C .916, P .957, R .722.
- Baseline c: ordered probit on d = u_b - u_a, sigma^2 = s_a^2 + s_b^2, tie half-width tau, middle class "cannot tell"; m_f = u_hat + a.x (scale fixed at 1, so log2 px), log s_f = th.z (Ln, log2 ISO, motion, softness); pairwise likelihood with ridge, Nelder-Mead, row weights 1/sqrt(pairs per burst). c0 constant spread, c1 heteroscedastic, c2 c1 plus EXIF mean term.
- Timestral: variates u_hat, log fa_p, log es_n50, x_E, Ln; covariates log2 ISO, f-number, focal length, log2 shutter, log2 shutter x focal, fd_mm relative to the burst median, frame number. One-step forecast forward and on the time-reversed burst (the model cannot fill a mid-series hole), 21 quantiles to Gaussians (sd = (q90 - q10)/2.5631), product of the two. The prior cannot see the readings of frame t, so it is combined with the frame's own reading. Circular: target and inputs are the same readings, so its interval measures consistency, not error against the truth.
- Control `nbr`: mean of the two neighbouring frames' u_hat, constant spread.
- The 854 retired set: not used. The main evaluation is pair-based; V is held out and untrained; `pairs-lowiso-state/picks.csv` was not read.

## Results (held out by scene, burst bootstrap; full output in the scratch `eval.md`)

Pair agreement, decided pairs (owner picks), %:

| group | m14 | c0/c1/c2 | nbr control | Timestral | ts - m14 |
|---|---|---|---|---|---|
| all fit sets (2380/111) | 80.3 | 80.3 | 79.5 | 72.1 | -8.2 |
| H | 82.9 | 82.9 | 82.2 | 80.4 | -2.5 [-4.0, -1.1] |
| C | 91.6 | 91.6 | 89.8 | 70.9 | -20.7 |
| P | 95.7 | 95.7 | 95.7 | 76.6 | -19.1 |
| R | 72.2 | 72.2 | 71.5 | 62.1 | -10.1 |
| V (held out, 72/20) | 70.8 | 70.8 | 69.4 | 52.8 | -18.1 |
| ISO < 1600 | 87.4 | 87.4 | 85.9 | 71.4 | -16.0 |
| ISO 1600-5000 | 81.3 | 81.3 | 80.4 | 69.0 | -12.3 |
| ISO >= 6400 | 78.7 | 78.7 | 78.0 | 73.3 | -5.4 |

Calibration:

- Three-class log loss (held out): c0 0.7095, c1 0.7028, c2 0.7028 (V: 1.049, 1.044). c1 - c0 -0.007 [-0.014, +0.003]. Reliability of P(a sharper | decided) is within a few points per bin (e.g. predicted 0.58 observed 0.61; 0.81 vs 0.87; 0.98 vs 0.94); the extremes are over-confident (0.02 predicted, 0.06 observed).
- Owner "cannot tell" rate 10.3 % (H 5.1, C 7.2, P 0, R 15.9, V2 28.7). It is driven by |du|: by |du| tercile 18-22 %, 7-12 %, 0-5 %. Width tercile has no clean effect once |du| is fixed.
- 80 % interval of the reading (c1): covers the in-burst blur differences of u_geo 70.4 % [64.0, 76.2] (823 frames, 59 bursts), of R pair-fit u 93.3 % (270 frames). In absolute level against u_geo it covers 25 %: the interval has no stage-B level error or scene offset in it, so it is a within-burst measurement interval only.
- Timestral's own 80 % interval covers 69.2 % of 1140 frames; median absolute error 0.60 log2 px against 0.53 for the neighbour mean.

"Cannot tell" share (called when max(P a, P b) < 0.5): about 24 % of pairs for c1; precision 20 %, recall 47 %; agreement on the rest 85.8 %. m14 abstaining at the same share, smallest |du| first, gives 86.3 %, precision 19.8 %, recall 50.5 %. Same thing.

Cross-stack (u_geo, |du_geo| >= 0.5, 26 stacks, 149326 pairs): m14 76.9 [71.5, 81.6], c1/c2 identical. c1 "confident" (95 % answered) 78.1; m14 at the same coverage 78.1. c1 z >= 1 (71 % answered) 85.0 [79.0, 89.5]; m14 top 71 % by |du| 84.9. No difference.

Cost: baseline readout 0.02 microseconds per frame (vectorised over 1380 frames, one core) after the readings exist; fitting takes about 1 s. Timestral: 144 ms per one-step forecast, about 288 ms per frame (forward plus reverse) under `taskset -c 0-3`, load 0.3 s. merged14 scoring itself is dominated by the readings (not re-measured here).

## What shipping would need

- Baseline c: numpy only, a handful of parameters (a, th, tau); it can ship as a calibration layer over merged14 (pair probability and a "cannot tell" call), but it adds no accuracy, and an |du| threshold gives the same call.
- Timestral: torch plus 490 MB of weights, not numpy-only, and it fails the kill criterion, so no.

## Status of claims

- Checked numerically: merged14 reproduction, all tables above (computed on the held-out harness), the normal CDF approximation (error about 7e-8).
- Derived: the product-of-Gaussians combination and the quantile-to-sd conversion.
- Cited: Timestral API and sizes from its README and `model.py`.
- Guess: why Timestral fails (a causal forecaster on a 10-40 frame series with no view of frame t's own readings).
- Not done: hidden-state head (b); the retired 854 set (not needed).
