# Band Ladder weight above a noise gate (fit, 2026-10-15)

Agent: sparrow. Branch `bl-noise-weight`. User decision 2026-10-15: wire up the Band Ladder where needed.

## Data and labels
- Set P: 1219 human Pair Rating pairs, 39 bursts (offset: the merged11 logit with Green Detail, from stored `mg_p`).
- High-ISO series S00-S07: 396 pairs (340 without S07), 8 series. Picks are human Pair Rating picks. S07's picks were made on the small plant at the back of the window, so every table has a without-S07 line. No `mg_p` exists for these series (multi-box AF), so the fit has no offset there: the gain is against Green Detail alone.
- 162 pairs dropped for a missing reading.

## Protocol
- `analysis-scripts/hiiso_rank/03_noise_features.py` (features), `04_fit_bl_weight.py` (fit; throwaway prototype). Offset logistic, numpy only; gate shapes always, step, sigmoid, ramp; leave-one-burst-out with the gate grid re-selected per fold; bootstrap 2000 draws at burst level and at pair level; paired difference against the shipped config (Green Detail only).
- Noise level Ln = log2(rb_sn / 2.10038), the Fusion Score's own, unclipped.

## Results (leave-one-burst-out accuracy, no-S07 fit, ramp; difference vs shipped, burst-bootstrap 95 % CI)
- pooled, 1559 pairs, 46 bursts: 0.810 vs 0.756, +0.055 [+0.017, +0.096]
- set P only, 1219 pairs, 39 bursts: +0.001 [-0.018, +0.022]
- high-ISO series, 340 pairs, 7 series: 0.835 vs 0.588, +0.247 [+0.188, +0.303]
- ISO < 1600, 202 pairs, 8 bursts: +0.000 [0, 0]
- ISO 1600-5000, 663 pairs, 17 bursts: +0.006 [+0.000, +0.013]
- ISO >= 6400, 694 pairs, 22 bursts: +0.117 [+0.036, +0.189]
- ISO >= 6400, set P rows only, 354 pairs, 15 bursts: -0.008 [-0.068, +0.058]
Other shapes, no-S07 fit, pooled difference: step +0.054, sigmoid +0.063, always-on (all rows, includes S07) +0.056. Always-on loses on set P in Ln 0..0.5 and below ISO 1600 (-0.010 [-0.054, +0.016], S07 included); step and sigmoid with S07 left in also lose or tie there.
Full tables: scratch `fit/fit.txt` (not tracked).

## Choice
Ramp, weight 5.27 x clip((Ln - 0.60) / 0.25, 0, 1). The ramp is exactly 0 below Ln 0.60, so frames below the gate keep bit-identical `mg_p`. The sigmoid scores higher (high-ISO 0.879) but is never exactly 0, so it cannot give that guarantee. In-sample ramp fit without S07: L0 0.60, width 0.25, W 5.270. Including S07 pulls L0 to 0.30.

## Kill criterion
Gain at ISO >= 6400 has a CI clear of 0 (+0.117 [+0.036, +0.189]); no loss with a CI clear of 0 on set P below ISO 1600. Not killed.

## Caveats
- The gate is weakly determined: leave-one-burst-out gate starts range 0.1 to 0.8; the series S03 (Ln about 0.87) and S07 (about 0.56) both gain.
- The ISO >= 6400 gain comes from the high-ISO series, which `regdetail.apply` cannot reach (it takes single-box AF frames only). On set P frames at ISO >= 6400 the gain is about 0 (CI about +-0.06). So the plumb changes few real frames until multi-box frames are covered.
- Not tried: a joint refit of Green Detail's weight, a burst-median Ln gate, the high-ISO rows with an offset.
- Also fixed on the way: `af_viewer.py` `merged_of` added only Green Detail's shift to the stored logit on the read path; it now adds the total shift.

## Versions
`MODEL_V` merged11u -> merged11v. `RGD_V`, `BL_V`, `CACHE_V` unchanged (stored features unchanged; `mg_p` is changed after scoring).
