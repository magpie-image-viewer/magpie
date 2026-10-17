# Tile Steepness (`fa_tile75`) and the No-Edge Rule

[Index](README.md) · code: `field/diffraction.py` (`tile75`), `field/rawgate.py` (`box_features`, `level_withheld`), `field/merged.py` (`noedge_level`) · version constants `GATE_V` = `g15`, `MODEL_V` = `merged11z`

*Tile Steepness* is a working name on this page for the second Box Edges input; [ALGORITHMS.md](../viewer/ALGORITHMS.md) lists it under Box Edges.

## What it measures

The steepness of the sharpest edge tiles of the RAW Box: the 75th percentile (`es_q75`) of the edge steepness over the tiles that contain a measurable edge, corrected for the blur the aperture alone puts on the frame (Diffraction Correction, [diffraction-correction.md](diffraction-correction.md)). It answers "is there a really steep edge in this box", and it needs one. When the box has no tile with a measurable edge the value is missing, and the **No-Edge Rule** applies: the Fusion Score withholds the level *noedge*, or *overnoise* when the noise is also above the [Noise Ceiling](noise-ceiling.md), instead of scoring a frame it cannot measure.

## Inputs and code

The `rb_es_q75` and tile columns of the RAW Box from the C++ library, corrected in `diffraction.tile75`. Output column `fa_tile75`; missing means no edge tile.

## Where it enters the score

The heaviest input of the Fusion Score: weight 1.3291, with a noise interaction of -0.6722 times `Ln`, after standardising (mean 0.2044, sd 0.0479). The interaction nearly cancels the weight at the top of the fitted noise range (at `Ln` 2.09 the weight is about -0.08), so at high noise the input stops mattering. When it is missing the rest of the model still runs (the median fills the value) but the level is withheld.

## Strengths and weaknesses

- **Very good on outlines.** 94.6 % on `outline-sky`, 92.2 % on C-full, 85.6 % below ISO 1600; its paired difference to the Fusion Score on C-full is +12.5.
- **Silent at high noise.** On the high-ISO set H it is missing on about 70 % of frames (no edge tile), so only 326 of the 1108 pairs have it; the No-Edge Rule is what keeps those frames from being scored.
- **Fails on soft content.** 60.3 % on `flat-lowcontrast`, 75.0 % on `busy-depth`, 82.5 % on `texture`.
- **Weaker on field bursts** (70.0 % on R, against 74.8 % for the Fusion Score) and at 6400 and above (66.8 %).
- **Needs a clean edge in the box.** A box on fur, feathers or foliage often has none. That is a limit of the rule, not of the tile measurement.

## By set

| Set | Pairs / clusters | `fa_tile75` agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| H | 326 / 6 | 69.0 [61.8, 77.4] | 69.0 [66.7, 72.4] | -2.5 [-10.2, +7.1] |
| C-full | 128 / 6 | 92.2 [88.4, 95.5] | 79.7 [73.1, 83.9] | +12.5 [+6.0, +20.0] |
| C-range | 99 / 9 | 98.0 [94.8, 100.0] | 98.0 [94.8, 100.0] | +0.0 [+0.0, +0.0] |
| C-sharp | 96 / 9 | 80.2 [74.3, 88.2] | 85.4 [78.0, 93.3] | -5.2 [-9.2, +1.3] |
| P-range (few) | 13 / 5 | 84.6 [69.2, 100.0] | 95.8 [83.3, 100.0] | -15.4 [-30.8, +0.0] |
| P-sharp (few) | 20 / 7 | 90.0 [76.5, 100.0] | 90.5 [81.0, 100.0] | +0.0 [-14.3, +14.3] |
| R | 902 / 42 | 70.0 [65.0, 75.1] | 74.8 [70.4, 79.4] | -4.9 [-9.0, -0.6] |
| C+P held out | 359 / 16 | 90.3 [86.4, 93.4] | 87.6 [82.9, 93.8] | +2.8 [-3.9, +9.5] |
| all sets | 1587 / 64 | 74.4 [69.6, 78.9] | 74.1 [71.1, 78.2] | -2.6 [-6.6, +1.1] |

## By ISO band

| ISO band | Pairs / clusters | `fa_tile75` agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| <1600 | 257 / 16 | 85.6 [80.8, 90.5] | 87.8 [82.7, 93.0] | -2.3 [-4.8, +0.0] |
| 1600-5000 | 559 / 31 | 79.6 [73.1, 85.7] | 80.1 [74.6, 85.3] | -0.4 [-5.3, +4.6] |
| >=6400 | 771 / 27 | 66.8 [60.6, 73.0] | 69.6 [67.2, 72.7] | -4.4 [-10.6, +1.4] |
| >=6400 without H | 445 / 21 | 65.2 [56.9, 74.3] | 71.1 [64.8, 77.0] | -5.8 [-13.6, +2.1] |

## By content type (agent tags)

| Content tag (agent tag) | Pairs / clusters | `fa_tile75` agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| lines | 144 / 15 | 71.5 [62.7, 89.6] | 79.5 [76.1, 86.0] | -8.3 [-15.7, +6.2] |
| outline-sky | 112 / 6 | 94.6 [92.0, 96.7] | 80.4 [72.6, 86.2] | +14.3 [+9.4, +20.8] |
| texture | 97 / 12 | 82.5 [75.4, 87.0] | 68.3 [63.3, 74.3] | +4.1 [-5.4, +12.0] |
| flat-lowcontrast | 63 / 3 | 60.3 [52.8, 81.8] | 68.4 [66.2, 70.4] | +0.0 [-16.7, +54.5] |
| bird-twigs | 135 / 19 | 85.9 [80.7, 90.5] | 87.4 [81.6, 92.9] | -1.5 [-7.1, +2.9] |
| busy-depth | 100 / 4 | 75.0 [69.2, 86.7] | 66.8 [59.8, 74.9] | -1.0 [-15.4, +23.3] |
| feathers (few) | 12 / 2 | 91.7 [83.3, 100.0] | 100.0 [100.0, 100.0] | -8.3 [-16.7, +0.0] |
| field-animal | 902 / 42 | 70.0 [65.0, 75.1] | 74.8 [70.4, 79.4] | -4.9 [-9.0, -0.6] |
| field-bird (few) | 22 / 5 | 90.9 [84.0, 100.0] | 100.0 [100.0, 100.0] | -9.1 [-16.0, +0.0] |

## Evidence

Owner pair picks, scored only where `fa_tile75` exists; the pair counts above are smaller than the sets because of the missing edge tiles. Protocol: [README.md](README.md). Tags are agent tags. The share of H frames without an edge tile (about 70 %) is from the refit design note.

## Open questions and history

Open: whether a frame the rule withholds could be rescued by a texture reading. Two variants that fill the missing edge were tried in the overnoise spike and gave false-sharp rates of about 16 to 28 % above the Noise Ceiling (agent physical labels, not pairs; see [noise-ceiling.md](noise-ceiling.md)). The refit pilot gives `fa_tile75` the largest positive weight among the five inputs once the burst terms are in (+0.76 standardised). Sources: [../../notes/2026-10-14-overnoise-spike.md](../../notes/2026-10-14-overnoise-spike.md), [../../notes/eagle/2026-10-18-refit-design.md](../../notes/eagle/2026-10-18-refit-design.md).
