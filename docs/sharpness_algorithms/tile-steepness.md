# Tile Steepness (`fa_tile75`) and the No-Edge Rule

[Index](README.md) · code: `field/diffraction.py` (`tile75`), `field/rawgate.py` (`box_features`), `field/cppbox.py` (`box_edges_2p`), `field/merged.py` (`no_edge`, `cap_why`) · version constants `GATE_V` = `g23`, `MODEL_V` = `merged32`

*Tile Steepness* is a working name on this page for the second Box Edges input; [ALGORITHMS.md](../viewer/ALGORITHMS.md) lists it under Box Edges.

## Two-pass reading (`merged32`, 2026-10-26)

Since `merged32` (owner: "Two boxes - okay"; spec `notes/eagle/2026-10-26-box-edges-dof.md`) the stored input is the two-pass Box Edges, `es_q75_2p` = 2^mean(log2 q75): the 75th percentile of the tile steepness at the 120 px tile and at the 240 px tile, combined as a geometric mean and stored as a linear steepness (columns `rb_es_q75_2p` for the RAW Box, `lib_es_q75_2p` for the JPEG box of a J5 frame), so `diffraction.tile75` corrects it unchanged. The library export `sharp_measure_tile` takes the tile size; its floors for a qualifying tile (candidate pixels, edge pixels) scale with the tile area, (tile/160)^2, and the 160 px call is bit for bit the old `sharp_measure`. A pass with no qualifying tile drops out and the other pass stands alone; both missing means no reading (the No-Edge Rule is unchanged). The reading is about twice the library time of one pass. The old single-pass `rb_es_q75` stays stored (parity, heat map). Level v3 reads the two-pass value of the RAW Box at every noise level since `merged33` (owner, 2026-10-27: "Alright, retire the JPEG path."; until then the JPEG box below `sn_ref` 1.70); its Box Edges lines `BE` and `BE_ONE` were refitted on it, leave-one-scene-out, on the u_geo stacks only, with a JPEG offset that no CR3 frame uses any more. The tables below were measured on the single-pass reading (history) and are not recomputed.

## What it measures

The steepness of the sharpest edge tiles of the RAW Box: the 75th percentile (`es_q75`) of the edge steepness over the tiles that contain a measurable edge, corrected for the blur the aperture alone puts on the frame (Diffraction Correction, [diffraction-correction.md](diffraction-correction.md)). It answers "is there a really steep edge in this box", and it needs one. When the box has no tile with a measurable edge the value is missing, and the **No-Edge Rule** applies: since `merged12` the frame is still ranked (the standardised median stands in for the tile) but its level is capped at *likely*, never withheld and never *noedge* (`field/merged.py:374-400`, `no_edge`, `cap_why`; see the [Noise Ceiling](noise-ceiling.md) page for the second cap). Before `merged12` the level *noedge* (or *overnoise*) was withheld.

## Inputs and code

The `rb_es_q75` and tile columns of the RAW Box from the C++ library, corrected in `diffraction.tile75`. Output column `fa_tile75`; missing means no edge tile.

## Where it enters the score

An input of the [Fusion Score](fusion-score.md) (`merged12n`), standardised with mean 0.2044 and sd 0.0479 (`MAIN['z']`, `field/merged.py:208-217`). It enters three ways: the stage-A burst-centred terms `z_fa_tile75` (weight +0.8363) and `z_fa_tile75 x Ln` (+0.0546), and in stage B the burst median of `z_fa_tile75` directly (-0.2674) plus the `Ln x z_fa_tile75` term of the absolute part (`STAGE_A`, `STAGE_B`, `PHI`, `merged.py:220-256`). The total weight (the stage-A weight times the stage-B slope, plus the interaction with `Ln`; the helper `merged.weight_at` that printed it was removed 2026-10-26) is about **1.20 logit per unit of z at `Ln` -0.21, 1.16 at `Ln` 1.0 and 1.12 at `Ln` 2.09**: it no longer shrinks to zero at the top of the noise range (before `merged12` the interaction nearly cancelled it there). When the value is missing the rest of the model still runs (the median fills the value) and the level is capped at *likely* (`merged.py:374-380`).

## Strengths and weaknesses

- **Very good on card stacks.** 90.4 % on C and 88.6 % on P (35 scored pairs), 79.0 % below ISO 1600 and 78.3 % from 1600 to 5000; 2.8 points under the Fusion Score on C (paired -2.8 [-5.5, +0.0]).
- **Silent at high noise.** On the high-ISO set H only 326 of the 1108 pairs have the reading (69.0 %), and 806 of the 1600 pairs at ISO 6400 and above (66.5 %); until `merged35` the cap at *likely* kept the frames without it from a top level; since `merged35` (owner, 2026-10-28) level v3 scores them from their other readings with no cap.
- **Weaker on field bursts**: 66.7 % on R (851 scored pairs) against 70.0 % for the Fusion Score on all of R's pairs, 67.7 % on V2 (62 pairs, wide interval).
- **Over all sets 72.5 %** on the 1607 pairs where it exists.
- **Needs a clean edge in the box.** A box on fur, feathers or foliage often has none. That is a limit of the rule, not of the tile measurement.

## By set

| Set | Pairs / bursts | fa_tile75 agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| H | 1108 / 21 | 69.0 [63.0, 76.4] (n 326) | 93.2 [91.7, 94.7] (n 1108) | -22.4 [-27.0, -15.8] |
| C | 323 / 38 | 90.4 [87.0, 93.3] (n 323) | 93.2 [90.3, 95.9] (n 323) | -2.8 [-5.5, +0.0] |
| P | 47 / 9 | 88.6 [79.4, 96.8] (n 35) | 97.9 [93.9, 100.0] (n 47) | -8.6 [-20.0, +3.2] |
| V1 | 10 / 2 | 70.0 [60.0, 80.0] (n 10) | 70.0 [60.0, 80.0] (n 10) | +0.0 [+0.0, +0.0] |
| V2 | 62 / 18 | 67.7 [57.4, 78.7] (n 62) | 64.5 [51.7, 77.9] (n 62) | +3.2 [-5.1, +11.8] |
| R | 903 / 44 | 66.7 [61.3, 72.2] (n 851) | 70.0 [64.9, 75.6] (n 903) | -4.9 [-8.9, -0.9] |
| all sets | 2453 / 132 | 72.5 [68.6, 76.5] (n 1607) | 83.9 [80.1, 87.1] (n 2453) | -7.8 [-10.9, -4.5] |

## By ISO band

| ISO band | Pairs / bursts | fa_tile75 agreement % [95 % CI] | Fusion Score agreement % [95 % CI] | Paired difference vs Fusion Score (points) |
|---|---|---|---|---|
| <1600 | 301 / 41 | 79.0 [72.9, 85.2] (n 267) | 78.7 [69.6, 87.0] (n 301) | -3.0 [-5.9, -0.4] |
| 1600-5000 | 552 / 40 | 78.3 [71.3, 85.7] (n 534) | 79.5 [72.4, 86.9] (n 552) | -2.1 [-6.8, +2.3] |
| >=6400 | 1600 / 51 | 66.5 [61.6, 71.4] (n 806) | 86.4 [82.0, 89.8] (n 1600) | -13.2 [-17.9, -8.1] |

Recomputed 2026-10-18 from the owner picks (protocol in [README.md](README.md)). The Fusion Score column is in-sample on H, C, P and R. Content-type tables were removed: the tags were agent tags and cannot be recomputed from the picks.

## Evidence

Owner pair picks, scored only where `fa_tile75` exists; the pair counts above are smaller than the sets because of the missing edge tiles. Protocol: [README.md](README.md). The share of H frames without an edge tile (326 of 1108 pairs have the reading, n in the table) is counted from the table.

## Open questions and history

Resolved by the owner on 2026-10-28 (`merged35`): the cap is lifted for level v3 with no new gate; the Texture Width Gate *(proposed)* of `notes/eagle/2026-10-27-texture-ladders-result.md` is the follow-up if false Sharps show. Earlier question: whether a frame the cap holds at *likely* could be rescued by a texture reading. Two variants that fill the missing edge were tried in the overnoise spike (at `merged11u`) and gave false-sharp rates of about 16 to 28 % above the old Noise Ceiling (agent physical labels, not pairs; see [noise-ceiling.md](noise-ceiling.md)). Sources: [../../notes/2026-10-14-overnoise-spike.md](../../notes/2026-10-14-overnoise-spike.md), [../../notes/eagle/2026-10-18-refit-design.md](../../notes/eagle/2026-10-18-refit-design.md).
