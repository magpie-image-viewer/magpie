# RAW Noise (`rb_sn`, `Ln`)

[Index](README.md) · code: `field/rawgate.py` (`box_features`, column `rb_sn`), `field/merged.py` (`noise_term`, `ln`), `field/framenoise.py` · version constants `GATE_V` = `g15`, `MODEL_V` = `merged11z`

## Current input: `merged12n` (2026-10-18)

`Ln` reads `sn_ref`, the frame's Frame Noise line (`a`, and the Dark Strip read variance `b_G`) evaluated at a fixed reference exposure in `rb_sn`'s 8-bit units (`rawgate.sn_ref_of`, column `rb_sn_ref`), in place of `rb_sn`. It does not depend on the content of the box, so it is flat inside a burst and rises with ISO. `rb_sn` stays as a display column. The text below describes `rb_sn` and the constants before `merged12n`.

## What it measures

How noisy the frame is inside the box. `rb_sn` is the RAW noise of the RAW Box, from the frame's own noise model (Frame Noise: `var = a * m + b` per green plane, computed for every body with no table). It says nothing about sharpness by itself; it says which readings to trust. `Ln = clip(log2(rb_sn / s0), lo, hi)` is the noise coordinate of the Fusion Score, with `s0` 2.1004, `lo` -0.2109 and `hi` 2.0895.

## Inputs and code

The box's grey (RAW Box with Box Shrink) and the Frame Noise model. Column `rb_sn`; the fitted range of `Ln` is set by `merged.MAIN`.

## Where it enters the score

Three ways ([fusion-score.md](fusion-score.md)). As a direct term with weight `w_noise` 0.4315 times `Ln`, a positive offset that rises with noise, on top of the five weighted z-scores. As the interaction coordinate of the five inputs: each input's weight is `w + w' * Ln`, so the model moves its trust between readings as the noise rises. And as the gate of the Band Ladder term, which ramps in from `Ln` 0.60 to 0.85 ([band-ladder.md](band-ladder.md)). It also decides *overnoise* together with the [Noise Ceiling](noise-ceiling.md).

## Strengths and weaknesses

- **It is a control, not a judge.** As a ranking reading it sits near chance: 53.2 % on H, 50.9 % on R, 52.0 % on all sets. Every owner pair is inside one burst, where the noise is nearly the same on both frames.
- **Below chance on C-full** (37.5 %): in those stacks the sharper frame tends to have a slightly lower measured noise, probably because the box content changes with focus (this is an inference, not a test).
- **Its value is in the interactions.** The refit keeps strong `Ln` interactions: noise shifts weight from edge steepness to the burst-relative ladder (see the refit weights in [fusion-score.md](fusion-score.md)).
- **The direct term and the intercept cannot be learned from pairs.** A pair fit sees only within-burst differences, so `bias` and `w_noise` are not identified by the owner's pairs. They come from the retired 854 set; the pair-based check of the absolute level is open ([blur-scale-and-levels.md](blur-scale-and-levels.md)).
- **No box, no noise.** A box under 32 px, a failed RAW decode, or a non-CR3 file has no `rb_sn`, and the JPEG fallback (J5) scores the frame.

## By set

| Set | Pairs / clusters | `rb_sn` agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| H | 1108 / 6 | 53.2 [36.8, 72.8] | 69.0 [66.7, 72.4] | -15.7 [-33.5, +4.2] |
| C-full | 128 / 6 | 37.5 [31.2, 45.3] | 79.7 [73.1, 83.9] | -42.2 [-50.6, -29.1] |
| C-range | 99 / 9 | 53.5 [30.1, 84.8] | 98.0 [94.8, 100.0] | -44.4 [-67.4, -13.6] |
| C-sharp | 96 / 9 | 56.2 [45.0, 64.6] | 85.4 [78.0, 93.3] | -29.2 [-46.3, -15.9] |
| P-range (few) | 24 / 6 | 66.7 [38.9, 87.5] | 95.8 [83.3, 100.0] | -29.2 [-61.1, +0.0] |
| P-sharp (few) | 21 / 7 | 71.4 [57.1, 85.7] | 90.5 [81.0, 100.0] | -19.0 [-28.6, -4.8] |
| R | 903 / 43 | 50.9 [46.6, 55.2] | 74.8 [70.4, 79.4] | -23.8 [-30.9, -17.3] |
| C+P held out | 371 / 16 | 50.7 [41.9, 69.2] | 87.6 [82.9, 93.8] | -36.9 [-44.9, -21.8] |
| all sets | 2382 / 65 | 52.0 [43.7, 60.3] | 74.1 [71.1, 78.2] | -22.1 [-31.8, -13.0] |

## By ISO band

| ISO band | Pairs / clusters | `rb_sn` agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| <1600 | 262 / 16 | 51.1 [42.0, 60.4] | 87.8 [82.7, 93.0] | -36.6 [-48.7, -25.5] |
| 1600-5000 | 562 / 31 | 48.9 [42.6, 55.6] | 80.1 [74.6, 85.3] | -31.1 [-40.8, -20.8] |
| >=6400 | 1558 / 28 | 53.2 [40.9, 66.3] | 69.6 [67.2, 72.7] | -16.4 [-29.3, -3.1] |
| >=6400 without H | 450 / 22 | 53.1 [46.9, 60.2] | 71.1 [64.8, 77.0] | -18.0 [-26.4, -10.2] |

## By content type (agent tags)

| Content tag (agent tag) | Pairs / clusters | `rb_sn` agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| lines | 293 / 15 | 47.8 [31.0, 68.2] | 79.5 [76.1, 86.0] | -31.7 [-48.4, -13.5] |
| outline-sky | 112 / 6 | 38.4 [29.4, 53.1] | 80.4 [72.6, 86.2] | -42.0 [-54.7, -23.5] |
| texture | 473 / 13 | 67.7 [59.8, 77.1] | 68.3 [63.3, 74.3] | -0.6 [-9.8, +8.7] |
| flat-lowcontrast | 155 / 4 | 75.5 [68.1, 83.1] | 68.4 [66.2, 70.4] | +7.1 [-2.0, +16.9] |
| bird-twigs | 135 / 19 | 43.7 [35.3, 54.5] | 87.4 [81.6, 92.9] | -43.7 [-55.1, -30.4] |
| busy-depth | 277 / 4 | 28.2 [24.4, 31.2] | 66.8 [59.8, 74.9] | -38.6 [-45.3, -31.6] |
| feathers (few) | 12 / 2 | 50.0 [33.3, 66.7] | 100.0 [100.0, 100.0] | -50.0 [-66.7, -33.3] |
| field-animal | 903 / 43 | 50.9 [46.6, 55.2] | 74.8 [70.4, 79.4] | -23.8 [-30.9, -17.3] |
| field-bird (few) | 22 / 5 | 68.2 [37.5, 93.3] | 100.0 [100.0, 100.0] | -31.8 [-62.5, -6.7] |

## Evidence

Owner pair picks; protocol in [README.md](README.md). A reading near 50 % is the expected control result. Tags are agent tags. Noise model background: [../../notes/2026-10-06-rawnoise-v3.md](../../notes/2026-10-06-rawnoise-v3.md), [../../notes/2026-10-11-rawonly-high-noise.md](../../notes/2026-10-11-rawonly-high-noise.md).

## Open questions and history

Open: the coefficients `w_noise` and `s0`, and the clip range of `Ln`, were fitted on the 854 set and stay on it until the owner rates anchored sharp-end data. The Noise Ceiling, which the upper clip implies, is on [noise-ceiling.md](noise-ceiling.md). The body-constant noise fallbacks were removed on 2026-10-17: per-frame noise only.
