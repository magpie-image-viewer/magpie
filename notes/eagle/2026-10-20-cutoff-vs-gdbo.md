# The G1 x G2 cutoff against Green Detail and Burst Octaves, in-burst, static vs moving (eagle, 2026-10-20)

Brief (magpie, for the owner): should the cross-spectrum cutoff come in as a burst-relative reading, and how does it compare
with Green Detail (`gd_z`) and Burst Octaves (`bl_rel`), above all on moving birds where GD and BO lose their registered
reference?

Labels: pair picks are the owner's (**human**), scratch copies of the merged14 inputs (H, C, P, R, V1 + V2). Content
Stability is **agent-made** and label free (median NCC of the registered JPEG pair crops with the burst median, 8 px blocks,
static >= 0.9; the merged14 note's definition and proto).

## 1. Verdict

- **Cutoff as a Stage-A term: a candidate for the next refit, not shipped now.** Held out, merged14 + cutoff vs the merged14
  refit: +1.2 [+0.0, +2.3] overall (2453 pairs, 132 bursts). No set or ISO band has a CI entirely below 0. V (never fitted)
  +2.8 [-2.7, +7.9]. The gain sits on H (+2.3 [+0.8, +3.7]) and on ISO >= 6400 (+2.0 [+0.3, +3.7]). Field bursts with moving
  content gain +0.9 [-1.9, +4.2]. Kill rule for the refit: drop it if the grown validation set gives +cut minus merged14
  with a CI entirely below 0 in any set or ISO band, or if the overall held-out gain is below +0.5 point.
- **Does it beat GD/BO on moving content? No. It holds level with them.** The test set is the field bursts R + V with
  moving content (35 bursts, 533 pairs). As single readings on the pairs both order, the cutoff vs `gd_z` is -5.1 [-10.9,
  +0.4], and vs `bl_rel` +4.8 [-5.1, +12.8]. As add-ons to merged14, cutoff vs GD/BO is -0.6 [-4.9, +3.4]. On the
  never-fitted V the cutoff add-on beats the GD/BO add-on by +6.9 [+0.0, +12.9] (V moving +4.9 [-4.3, +13.9]), because GD/BO
  hurts there (-4.2 [-8.7, +0.0]).
- **Advisory row: not useful.** The cutoff ties the two frames of a pair on 25 % of pairs (44 % on R). That is the
  40-bin first run pinned at the green Nyquist at low ISO. With the z = 3 crossing interpolated (`cut_i`), ties fall to
  18 %. A reading that cannot order a quarter of the pairs is a poor thing to show alone. Inside Stage A the ties do not
  matter.
- **Cost:** the cutoff alone, with the decode excluded, on one core:

  | ROI | time |
  |---|---|
  | 490 px AF box | 8.6 ms (p90 11.0) |
  | 300 px eye ROI | 2.7 ms |
  | 240 px | 1.3 ms |
  | 160 px | 0.6 ms |

  The Empty Target reading (`field/emptytarget.py measure`) already computes the same phase-corrected G1 x G2 spectrum of
  the target window. Binned again into 40 radial bins it costs 0.03-0.2 ms more (measured on the binning; derived: no new
  FFT needed).

## 2. Protocol

- Cache: `2026-10-20-cgd-score.py` = the merged14 scorer (`m14-score.py`, `track.measure` on the judged 480 px crop) plus
  the cutoff of the research note on the same mosaic window. That is the half plane, 40 bins, z = S / sqrt(V) >= 3 first
  run from bin 2 (the Hermitian-halves fix). All 132 bursts scored (H 21, C 38, P 9, R 44, V 20). No burst missing. Every
  merged14 frame has cut, gd_z and bl_rel (1382 frames).
- Single readings have a fixed sign and no fit. Every set is therefore held out for them, and burst-centring does not
  change an in-burst order.
  - `dsnr` = the tdf / tdm part of the shipped merged14 Stage A.
  - `m14` = merged14 as shipped (JPEG box below ISO 1600; in-sample on H, C, P, R).
- Add-ons: Stage A and Stage B are refit leave one scene out (sqrt row weights, JPEG box below 1600). `m14_ho` is the same
  refit without an add-on (the fair base). `+gdbo` = xrel, bl, Lx_bl, as merged13 used them. V is scored with the all-rows
  fit.
- A tie or a missing reading is no verdict. The bootstrap resamples bursts (2000 draws). Differences are paired on the
  pairs both arms order.

**Caveat on the stability split.** NCC labels all 21 H stacks and 10 of 38 C stacks "moving". These are tripod focus
stacks. Their NCC drops with defocus and high-ISO noise, not with motion (the merged14 note warned that NCC mixes the two).
So "moving" means subject motion only on the field sets R and V. The rows below keep H and C apart.

## 3. Tables

Single readings, in-burst agreement % (pairs / bursts). The cut column counts decided pairs only, so it is selection-biased
upward; the paired columns are the fair comparison.

| group | cut | gd_z | bl_rel | dsnr | m14 | cut - gd_z | cut - bl_rel | cut - m14 |
|---|---|---|---|---|---|---|---|---|
| R static | 75.8 (223/16) | 80.3 (411/21) | 69.1 | 70.3 | 77.9 | -10.8 [-16.1, -4.0] | +0.4 [-8.0, +7.8] | -8.5 [-14.3, -2.4] |
| R moving | 68.9 (286/20) | 68.1 (492/23) | 60.2 | 66.7 | 68.9 | -4.9 [-10.8, +1.1] | +5.2 [-7.0, +16.8] | -4.5 [-14.0, +4.0] |
| V static | 85.7 (7/4) | 67.7 (31/8) | 38.7 | 45.2 | 61.3 | +14.3 [+0.0, +23.1] | +14.3 [+0.0, +23.1] | +14.3 [+0.0, +23.1] |
| V moving | 76.0 (25/8) | 63.4 (41/12) | 70.7 | 63.4 | 78.0 | -8.0 [-24.0, +16.7] | -4.0 [-18.5, +16.0] | -8.0 [-24.0, +16.7] |
| **R+V static** | 76.1 (230/20) | 79.4 (442/29) | 67.0 | 68.6 | 76.7 | -10.0 [-15.4, -3.5] | +0.9 [-7.0, +8.1] | -7.8 [-13.8, -1.6] |
| **R+V moving** | 69.5 (311/28) | 67.7 (533/35) | 61.0 | 66.4 | 69.6 | -5.1 [-10.9, +0.4] | +4.5 [-7.5, +14.5] | -4.8 [-13.8, +2.9] |
| H (static by construction) | 87.3 (1001/21) | 76.1 | 93.7 | 84.3 | 83.8 | +9.1 [+4.9, +13.8] | -7.4 [-10.4, -4.6] | +1.4 [-0.7, +3.5] |
| C static | 93.7 (159/26) | 92.2 | 94.1 | 90.9 | 91.8 | -3.1 [-5.8, +0.9] | -3.8 [-6.0, -0.9] | -2.5 [-5.0, +1.6] |
| C "moving" | 91.9 (86/9) | 85.6 | 96.2 | 91.3 | 93.3 | +7.0 [-9.5, +18.8] | -5.8 [-11.1, -2.6] | -1.2 [-6.9, +2.2] |
| P static | 88.6 (35/7) | 89.5 | 89.5 | 92.1 | 100.0 | +0.0 [-11.5, +7.5] | +0.0 | -11.4 [-23.5, -2.6] |
| ISO < 1600 static | 89.6 (77/20) | 88.3 | 81.6 | 81.0 | 88.8 | -3.9 [-13.3, +5.3] | -6.5 [-14.4, +0.0] | -6.5 [-14.5, +0.0] |
| ISO < 1600 moving | 81.7 (60/13) | 75.0 | 69.7 | 71.2 | 81.8 | -6.7 [-17.5, +4.9] | +6.7 [-7.1, +22.4] | -8.3 [-16.9, +3.2] |
| ISO 1600-5000 static | 82.3 (271/23) | 84.2 | 73.9 | 75.6 | 81.9 | -8.5 [-12.5, -3.8] | +1.5 [-4.4, +7.5] | -7.0 [-11.0, -3.0] |
| ISO 1600-5000 moving | 80.2 (116/10) | 76.5 | 68.3 | 73.8 | 80.3 | -2.6 [-9.7, +2.6] | +10.3 [-4.1, +19.0] | -2.6 [-8.2, +1.6] |
| ISO >= 6400 static | 82.9 (76/10) | 77.0 | 78.7 | 74.6 | 76.2 | -2.6 [-10.4, +6.5] | -3.9 [-13.0, +4.7] | -2.6 [-12.5, +7.6] |
| ISO >= 6400 moving (H dominates) | 84.2 (1231/37) | 73.9 | 87.2 | 80.8 | 79.9 | +7.1 [+2.9, +11.4] | -6.6 [-9.8, -3.3] | +0.5 [-2.5, +3.0] |

Add-ons to merged14, held out (leave one scene out). m14 = shipped weights, for reference.

| group | m14 | m14_ho | +cut | +gdbo | +cut - m14_ho | +gdbo - m14_ho | +cut - +gdbo |
|---|---|---|---|---|---|---|---|
| all (2453 / 132) | 80.8 | 80.0 | 81.2 | 84.5 | +1.2 [+0.0, +2.3] | +4.4 [+2.7, +6.1] | -3.3 [-4.8, -1.6] |
| H (static by construction) | 83.8 | 82.9 | 85.2 | 91.1 | +2.3 [+0.8, +3.7] | +8.1 [+5.7, +10.3] | -5.9 [-7.8, -3.7] |
| C static | 91.8 | 90.4 | 90.0 | 93.2 | -0.5 [-2.8, +1.3] | +2.7 [+1.0, +4.9] | -3.2 [-6.8, -0.7] |
| P | 100.0 | 95.7 | 100.0 | 97.9 | +4.3 [+0.0, +9.8] | +2.1 [-4.4, +9.3] | +2.1 [+0.0, +6.4] |
| R static | 77.9 | 78.1 | 76.9 | 79.6 | -1.2 [-4.1, +1.3] | +1.5 [-1.4, +4.2] | -2.7 [-5.8, +0.6] |
| R moving | 68.9 | 67.7 | 68.7 | 69.5 | +1.0 [-1.9, +4.5] | +1.8 [-1.5, +5.6] | -0.8 [-5.6, +3.6] |
| V static (never fitted) | 61.3 | 61.3 | 67.7 | 58.1 | +6.5 [+0.0, +13.2] | -3.2 [-9.5, +0.0] | +9.7 [+3.2, +15.8] |
| V moving (never fitted) | 78.0 | 78.0 | 78.0 | 73.2 | +0.0 [-6.7, +7.3] | -4.9 [-11.4, +0.0] | +4.9 [-4.3, +13.9] |
| **R+V static** | 76.7 | 76.9 | 76.2 | 78.1 | -0.7 [-3.3, +1.8] | +1.1 [-1.7, +3.9] | -2.0 [-5.2, +1.6] |
| **R+V moving** | 69.6 | 68.5 | 69.4 | 69.8 | +0.9 [-1.9, +4.2] | +1.3 [-1.8, +4.9] | -0.6 [-4.9, +3.4] |
| ISO < 1600 static | 88.8 | 87.2 | 88.8 | 88.8 | +1.7 [+0.0, +3.4] | +1.7 [-0.6, +4.5] | +0.0 [-3.0, +2.5] |
| ISO < 1600 moving | 81.8 | 81.8 | 81.8 | 80.3 | +0.0 [-3.1, +3.1] | -1.5 [-4.0, +0.0] | +1.5 [-2.5, +6.0] |
| ISO 1600-5000 static | 81.9 | 81.7 | 80.2 | 83.4 | -1.5 [-4.0, +0.5] | +1.8 [-0.6, +4.0] | -3.3 [-6.1, +0.0] |
| ISO 1600-5000 moving | 80.3 | 80.3 | 81.4 | 79.2 | +1.1 [-1.5, +3.2] | -1.1 [-3.9, +1.9] | +2.2 [-1.8, +5.4] |
| ISO >= 6400 static | 76.2 | 76.2 | 77.0 | 77.9 | +0.8 [-5.6, +7.4] | +1.6 [-4.4, +9.7] | -0.8 [-8.5, +2.9] |
| ISO >= 6400 moving (H dominates) | 79.9 | 78.8 | 80.8 | 85.8 | +2.0 [+0.3, +3.7] | +7.0 [+4.6, +9.2] | -5.0 [-7.2, -2.8] |

`cut_i` (z = 3 crossing interpolated) changes no conclusion: overall single 81.5 on 2015 pairs, add-on +1.1 [-0.0, +2.3].

## 4. Reading the tables

- **Everything loses on moving field content, GD included.** From static to moving R+V, single-reading agreement falls by:

  | reading | fall (points) |
  |---|---|
  | GD | 11.7 |
  | cutoff | 6.6 |
  | merged14 | 7.1 |
  | BO | 6.0 |

  GD's registered reference costs it more than the others, but on the same pairs the cutoff still does not beat it
  (-5.1). The "moving" pairs are harder for every reading (an AF pulse lowers NCC as well, so moving is mixed with
  defocused).
- **GD/BO's add-on gain is H.** +8.1 on H, +1.3 on R+V moving, -4.2 on V. Band Ladder and GD were partly fitted on pairs
  that overlap H, and GD's W and BO's weights on R. So the H and R numbers of +gdbo are not clean held-out numbers. V is
  the only clean field test, and there GD/BO hurts.
- **The cutoff overlaps Detail SNR.** As single readings, cutoff vs dsnr is -1.0 [-3.3, +0.9] overall (same spectrum, read
  as a frequency instead of a band SNR). Its add-on gain is small for that reason. Where it helps (H, ISO >= 6400) the band
  z of dsnr may saturate or floor while the cutoff frequency still moves (inferred, not tested).
- **Small samples.** V moving is 41 pairs in 12 bursts; V static is 31 pairs in 8 bursts. Every V CI is wide.

## 5. Checked, derived, guessed

- Checked numerically: every table (protos below); full coverage; the timing numbers (one core, numpy pocketfft, random
  mosaics, 35 runs after 5 warm-ups).
- Derived: the marginal cost when the Empty Target FFTs are reused (only the radial binning was timed).
- Not separated: motion vs AF-pulse defocus inside "moving" (NCC confounds them).

## 6. Prototypes (PROTOTYPE, not runtime code)

- `notes/eagle/proto/2026-10-20-cgd-score.py`: the merged14 scorer plus the half-plane 40-bin cutoff per frame; `--bench`
  times the cutoff per ROI size.
- `notes/eagle/proto/2026-10-20-cgd-eval.py`: the single readings, the add-on refits, the stability split, the tie counts.
- Content Stability: `notes/eagle/proto/2026-10-19-m14-stability.py`, unchanged.

Rerun (scratch cleaned after this run):

1. Set `MAGPIE_REPO` to the worktree. The m14 protos compute the repository root one level short.
2. Run `cgd-score.py` with the m14-score arguments (scoped roots as in the merged14 note), on two cores.
3. Run `m14-stability.py`.
4. Run `cgd-eval.py`.
