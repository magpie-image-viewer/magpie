# RAW Noise (`rb_sn`, `Ln`)

[Index](README.md) · code: `field/rawgate.py` (`box_features`, column `rb_sn`), `field/merged.py` (`noise_term`, `ln`), `field/framenoise.py` · version constants `GATE_V` = `g15`, `MODEL_V` = `merged12b`

## What it measures

How noisy the frame is inside the box. `rb_sn` is the noise sigma of the RAW grey of the box, from the frame's own noise model (Frame Noise: `var = a * m + b` per green plane, computed for every body with no table). It is not a sharpness reading: it sets the noise level of the blur estimate and how much the other readings count. `Ln = clip(log2(rb_sn / s0), lo, hi)` is the noise coordinate of the Fusion Score, with `s0` 2.1004, `lo` -0.2109 and `hi` 2.0895.

## Inputs and code

The box's grey (RAW Box with Box Shrink) and the Frame Noise model. Column `rb_sn`; the fitted range of `Ln` is set by `merged.MAIN`.

## Where it enters the score

Three ways ([fusion-score.md](fusion-score.md), `field/merged.py:220-256`, `merged.py:417-422`). As the direct noise term of stage B: `u_hat = 1.4712 + 0.3353 Ln - ...` (`STAGE_B`), a blur estimate that rises with noise. As the interaction coordinate of the burst-centred terms: `z_fa_p x Ln`, `z_fa_tile75 x Ln`, `z_x_E x Ln`, `bl x Ln` and `les x Ln` (the `Lx_` terms of `PHI`), so each input's weight is `w + w' * Ln` and the model moves its trust between readings as the noise rises (Green Detail has no such term). And through `SN_MAX` 23.23, above which a frame is capped at *likely* ([noise-ceiling.md](noise-ceiling.md)). The old gate of the Band Ladder term (`Ln` 0.60 to 0.85) is legacy and no longer read.

## Strengths and weaknesses

- **As a ranking reading it is at chance.** 52.3 % over all sets (50.8 % below ISO 1600, 49.5 % from 1600 to 5000, 53.5 % from 6400), 51.9 % on R, 53.2 % on H, 48.9 % on C. Every owner pair is inside one burst, where the noise is nearly the same on both frames, so this is the expected result for a noise reading.
- **Its value is in the interactions.** Noise shifts the weight between the edge readings and the burst-relative ladder (see the refit weights in [fusion-score.md](fusion-score.md)).
- **The direct term and the intercept cannot be learned from pairs.** A pair fit sees only within-burst differences, so the intercept and the direct `Ln` weight of stage B are not identified by the owner's pairs; the pair-based check of the absolute level is open ([blur-scale-and-levels.md](blur-scale-and-levels.md)).
- **No box, no noise.** A box under 32 px, a failed RAW decode, or a non-CR3 file has no `rb_sn`, and the JPEG fallback (J5) scores the frame.

## By set

| Set | Pairs / bursts | rb_sn agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| H | 1108 / 21 | 53.2 [43.0, 64.1] (n 1108) | 93.2 [91.7, 94.7] (n 1108) | -40.0 [-50.1, -30.0] |
| C | 323 / 38 | 48.9 [42.2, 57.5] (n 323) | 93.2 [90.3, 95.9] (n 323) | -44.3 [-51.9, -35.0] |
| P | 47 / 9 | 68.1 [51.9, 82.9] (n 47) | 97.9 [93.9, 100.0] (n 47) | -29.8 [-45.0, -16.1] |
| V1 | 10 / 2 | 60.0 [40.0, 80.0] (n 10) | 70.0 [60.0, 80.0] (n 10) | -10.0 [-20.0, +0.0] |
| V2 | 62 / 18 | 43.5 [27.6, 62.7] (n 62) | 64.5 [51.7, 77.9] (n 62) | -21.0 [-38.0, -1.9] |
| R | 903 / 44 | 51.9 [47.6, 55.7] (n 903) | 70.0 [64.9, 75.6] (n 903) | -18.1 [-25.7, -11.7] |
| all sets | 2453 / 132 | 52.3 [47.4, 57.0] (n 2453) | 83.9 [80.1, 87.1] (n 2453) | -31.7 [-37.8, -25.3] |

## By ISO band

| ISO band | Pairs / bursts | rb_sn agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| <1600 | 301 / 41 | 50.8 [43.4, 58.6] (n 301) | 78.7 [69.6, 87.0] (n 301) | -27.9 [-39.2, -17.0] |
| 1600-5000 | 552 / 40 | 49.5 [44.0, 55.3] (n 552) | 79.5 [72.4, 86.9] (n 552) | -30.1 [-42.0, -18.9] |
| >=6400 | 1600 / 51 | 53.5 [46.2, 60.9] (n 1600) | 86.4 [82.0, 89.8] (n 1600) | -32.9 [-40.8, -24.7] |

Recomputed 2026-10-18 from the owner picks (protocol in [README.md](README.md)). The Fusion Score column is in-sample on H, C, P and R. Content-type tables were removed: the tags were agent tags and cannot be recomputed from the picks.

## Evidence

Owner pair picks; protocol in [README.md](README.md). A reading near 50 % is the expected result for a noise reading. Noise model background: [../../notes/2026-10-06-rawnoise-v3.md](../../notes/2026-10-06-rawnoise-v3.md), [../../notes/2026-10-11-rawonly-high-noise.md](../../notes/2026-10-11-rawonly-high-noise.md).

## Open questions and history

Open: the coefficients of stage B, `s0` and the clip range of `Ln` stay as fitted until the owner rates anchored sharp-end data. The cap that the noise range implies is on [noise-ceiling.md](noise-ceiling.md). The body-constant noise fallbacks were removed on 2026-10-17: per-frame noise only.
