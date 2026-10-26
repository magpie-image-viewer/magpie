# Edge-anchored Box Edges and RAW Edge Areas (eagle, 2026-10-26)

Owner, 2026-10-26: "Can we maybe tie raw edge width with boxes? Raw edge width finds the 'sharp' pixels, box edges samples around
them with a small intersect. Boxes can be freeform then ... we won't have to do the percentile thing then." Reframed the same day:
"try the width + boxes approach, if it's promising - we promote the raw edge width to be raw edge width areas (?) and refine the
shapes, maybe use circles, and let it use more info for rating. Box edges can then go back to being box based."

Prototype: `notes/eagle/proto/2026-10-26-edge-anchored-box-edges.py`. Scripts and outputs: `<magpie-data>/eagle-box-anchor/`
(`b_collect.py`, `f_eval.py` -> `eval.md`, `i_extra.py` -> `extra.md`, `h_case2.py`, `g_counts.py`, `rows_*.json`; no images kept).

Labels:

- **Human:** eye boxes (26 graded, owner), the owner's card peaks and controls (12 + 4), N (owner grades), the H/C/P pairs, diag.
- **Human-derived:** the u_geo stacks.
- **Agent reference, owner-endorsed:** the card Burst Octaves peaks.
- Eyes, card peaks and diag are acceptance checks only.
- One constant was estimated: the steepness-to-width offset of EA_c, -0.374 log2, the median over 9024 u_geo in-focus areas.

## 1. Answer

1. **The anchored Box Edges (the first idea) is killed.** The freeform union of windows around RAW Edge Width's core px, read with
   Box Edges' own px value v = |grad Y| / RG:
   - puts 55 of 633 soft card frames in the in-focus range (Box Edges q75: 1; kill threshold 3);
   - u_geo AUC 0.790 vs 0.947;
   - pairs, reading alone: -4.9 points [-10.4, -1.3] vs q75.

   It is Box Edges again: its residuals at fixed true blur correlate with q75 at +0.81 / +0.98 (in focus / soft) and with ew_s at only
   +0.20. It also brings in a best-feature bias: on deep-defocus frames the anchors land on the few edges still standing.
2. **RAW Edge Areas, the pure width form, is killed.** EA_med is the median over circles of RAW Edge Width's own G1 x G2 estimator:
   - card AUC 0.668 vs ew_s 0.831;
   - 217 of 633 soft card frames in range;
   - pairs -12.9 points [-18.3, -4.4] vs ew_s;
   - 17 of 24 pinned blank frames pin again.

   An area of about 450 plane px is too small for the G1 x G2 integration (green-pair rule 2), and the anchor-conditioned noise products
   that cause the pin are still inside every circle. Summing over the full circle (EAf) changes nothing.
3. **One combination is promising, but it is not RAW Edge Width any more.** EA_c is, per area, the mean of the G1 x G2 width and the
   Box Edges steepness width, then the median over areas.

   | | EA_c | ew_s (today) |
   |---|---|---|
   | soft card frames in range /633 (ungated) | 7 | 113 |
   | soft card frames in range /633 (z_f >= 3) | 2 | 23 |
   | owner controls in range /4 | 0 | 2 |
   | card AUC | 0.989 | 0.831 |
   | card AUC, gated | 0.983 | 0.952 |
   | pairs alone | +7.0 points [+1.2, +11.1] vs ew_s | - |
   | pairs alone, ISO >= 6400 | 0.723 | 0.639 |

   Against q75, EA_c is +1.0 [-3.4, +3.5] on the pairs.

   Three things argue against it:
   - **Not independent.** Half of it is Box Edges: residual correlation with q75 is +0.52 / +0.92. In level v3's min(u2, u_ew) it would
     not be an independent second opinion.
   - **Coverage, not width.** On frames that both read, ew_s alone already separates as well (card 0.994, u_geo 0.986, vs EA_c 0.995 /
     0.990). EA_c's gain is coverage and the removal of the pin, not a better width.
   - **Diag.** It fails Case 6 (diag, acceptance only).
4. **Case 2 (R52_0608 vs R52_0609, acceptance only).**
   - The areas do not lift the pair off the floor. More than half of the areas sit at the 0.40 px table end (57 of 101 and 66 of 104),
     so EA_med = EA_q25 = 0.40 on both frames.
   - This is the estimator's resolution ceiling (z_f 46-50, genuine edges finer than the narrowest calibrated step), not the blank-frame
     pin.
   - Only EA_c moves them: 0608 reads 0.98 px, 0609 0.83 px, which is the owner's order (0609 sharper, +0.24 log2). The order comes
     entirely from the steepness half.
5. **Recommendation: drop**, both as a Box Edges replacement and as a RAW Edge Width replacement, in the form tested.
   - Keep Box Edges box-based (the owner's plan).
   - Keep u_ew as the z_f >= 3 gated ew_s.
   - The defect the areas exposed is worth a spike of its own. ew_s at the table floor is a censored value ("<= 0.40 px"), not a
     reading. The step table (rawedge.py S_GRID / CAL_L1, smallest step 0.40 px) is clipped (rawedge.py 297-300, rawedge.cpp
     133-137). Extending the table below 0.40 px, or carrying the floor as a censored bound into the level likelihood, fixes Case 2's
     tie and the 5/15 pinned owner-sharp eyes without importing Box Edges.

## 2. What RAW Edge Width exposes as anchors (question 1)

- **Selection**:
  - `field/rawedge.py` 198-253 (`edge_mask`). The core is the px where both green planes pass the per-plane z threshold t (the lowest of
    T_GRID with opposed / aligned <= 0.05) and their gradients agree within 30 degrees (line 238). The band is the core dilated by 5
    plane px (247).
  - C++: `../sharplib/src/rawedge.cpp` 400-414.
- **Already exported**:
  - `sharp_raw_mosaic_heat_edge` (`include/sharp/heatedge.h` 14-80, `src/heatedge.cpp`) returns every core px as its window sensor
    position (x = 2 j + origin_x), its 32 px block, and the per-block log2 s. The trace is the scored computation bit for bit
    (`edge_width_traced`, `src/heat_internal.h` 23-34).
  - Python binding: `field/heatlib_eg.py` `heat_edge`, used by the Library View heat (`field/libheat.py` 154-190).
  - So the anchors cost nothing new. A scored call with a non-null trace returns them.
- **Counts** (core px are G1-plane px, half resolution; `g_counts.py`):

| set | box side (median) | anchors median [q10, q90] | areas (R 24 px) median [q10, q90] | states |
|---|---|---|---|---|
| eye boxes (29) | 206 | 2968 [1103, 5055] | 55 [20, 85] | edge 26, texture 3 |
| u_geo / pair crops (1283) | 480 | 12764 [291, 39091] | 203 [44, 381] | edge 942, texture 292, none 49 |
| stack card (900) | 940 | 7020 [0, 107127] | 274 [0, 1290] | edge 609, texture 84, none 207 |
| N (134) | 820 | 88040 [5177, 260878] | 1049 [62, 4000 cap] | edge 82, texture 52 |

- **Replay**: the numpy edge_mask replay equals the stored C++ ew_s on every checked row, and the q75 replay equals the library's
  rb_es_q75.

## 3. Design (question 2)

- **Anchor window radius** r = 2 sqrt(s^2 + (2 SD)^2) sensor px:
  - s is the frame's ew_s, clipped to [0.4, 8]. SD = 1.5 plane px is the detection scale, so 2 SD = 3 sensor px.
  - A core px passes the threshold anywhere on the detection-smoothed profile (sigma sqrt(s^2 + 9)), so the crest is within about two
    of those sigmas.
  - Measured r median 6.3-8.1 px.
  - Pitch enters through s: the same optical blur in um is fewer px on a coarser sensor. Disks and squares give the same numbers
    (AU_d vs AU_s within 0.01 AUC).
  - Fixed radii 4 / 16 px were run as sensitivity checks only. Smaller is better on card (0.962 / 0.924), the sign of a crest-selection
    effect rather than a physical optimum.
- **Area radius** R = max(24, 4 sqrt(s^2 + 9)) sensor px:
  - SC = 3 plane px needs about +-3 SC of profile.
  - The floor of 24 px keeps about 450 plane px per area.
  - Measured R is 24 px nearly everywhere. Every area was too small (section 1, item 2).
- **Weighting.** ew_se is a frame-level jackknife, so there is no per-anchor quality to weight by. All anchors count equally, and
  the median over areas weights by edge length. Weighting by z would favour high-contrast edges, which v = MG / RG is meant to be
  blind to.
- **Statistic.** A median over areas is not a percentile trick only while every area is in focus.
  - On a depth scene the median follows the majority depth.
  - The sharp quartile (EA_q25) behaves like the best tile: on card it reads +0.59 log2 above the peak six frames after it (section C of
    `eval.md`), the same mechanism as max / DOF in the Box Edges DOF study.
- **Too few anchors.** No reading: fewer than MIN_CORE core px in the box, fewer than 3 solved areas, or a state of none.
  - The runtime does not compute RAW Edge Width when the noise line is untrusted. Those frames stay unread here too.
  - 207 of 900 card frames have no anchors at all.

## 4. The traps, measured (question 3)

- **Selection bias, imported?**
  - Not into the error of the anchored steepness: its u_geo residual correlation with ew_s is +0.20 (in focus) and +0.53 (soft), vs
    q75 +0.40 / +0.70.
  - The real trap is the other way. The anchored steepness becomes Box Edges with best-feature anchors, and EA_c becomes half Box
    Edges. Synthetic T4 (16 noise draws, s 1.2, fixed scene): corr(ew error, AU_d error) -0.56 (shared), q75 -0.11.
  - On real frames, the shared part is with Box Edges, not with ew_s (section F of `eval.md`, `extra.md`).
- **Blank-frame pin** (ew_s <= 0.41):
  - card soft 24 frames (23 with z_f < 3): EA_med pins again on 17.
  - u_geo soft 10 (all z_f < 3): pins again on 7.
  - owner-sharp eyes 5 (z_f 10-760): EA_med 0.94 px [0.78, 1.03]. Genuine fine edges come off the floor; noise does not.
  - Synthetic T2 (white noise): the FDR rule leaves no core at all. The real-frame pin needs structured or shared noise.
- **z_f >= 3 gate.** Soft card frames with z_f < 3 (513) that land in the in-focus range:

  | reading | in range /513 |
  |---|---|
  | ew_s | 90 |
  | EA_med | 187 |
  | AU_d | 43 |
  | EA_c | 5 |
  | q75 | 0 |

  With the gate, ew_s drops to 23/633 soft in range and EA_c to 2/633.
- **High ISO, anchors as noise.**
  - Card AUC at ISO >= 6400 (32 sharp / 461 soft): ew_s 0.847, EA_med 0.674, AU_d 0.926, EA_c 0.987, q75 0.872.
  - Pairs at ISO >= 6400 (1188 pairs): ew_s 0.639, EA_med 0.477, AU_d 0.649, EA_c 0.723, q75 0.693.

## 5. Results (`eval.md`, readings alone, higher = sharper)

| reading | eyes sharp in range /15 | slight /11 | controls /4 | card soft in range /633 | u_geo AUC | card AUC | card <1600 / 1600-5000 / >=6400 | eye AUC | N AUC | pairs alone | vs ew_s [CI] |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ew_s (today) | 15 | 3 | 2 | 113 | 0.770 | 0.831 | 0.729 / 0.810 / 0.847 | 0.818 | 0.725 | 0.679 | 0 |
| ew_s z_f >= 3 | 13 | 3 | 0 | 23 | 0.880 | 0.952 | 0.884 / 0.967 / 0.955 | 0.758 | 0.725 | 0.700 | +2.1 [-3.5, +5.3] |
| Box Edges q75 | 4 | 2 | 0 | 1 | 0.947 | 0.903 | 1.000 / 1.000 / 0.872 | 0.782 | 0.856 | 0.738 | +6.0 [+2.4, +9.8] |
| AU_d (anchored, disk) | 9 | 3 | 0 | 55 | 0.790 | 0.940 | 1.000 / 0.997 / 0.926 | 0.764 | 0.805 | 0.690 | +1.1 [-6.2, +6.6] |
| AU_s (anchored, square) | 9 | 3 | 0 | 62 | 0.779 | 0.930 | 1.000 / 0.997 / 0.913 | 0.764 | 0.804 | 0.689 | +1.0 |
| AC_d (crests) | 9 | 4 | 0 | 98 | 0.558 | 0.901 | | 0.685 | 0.849 | 0.648 | -3.1 |
| EA_med (areas) | 15 | 6 | 3 | 217 | 0.640 | 0.668 | 0.481 / 0.706 / 0.674 | 0.964 | 0.745 | 0.550 | -12.9 [-18.3, -4.4] |
| EAf_med (full circle) | 15 | 6 | 3 | 219 | 0.636 | 0.666 | | 0.982 | 0.754 | 0.551 | -12.8 |
| EA_q25 | 15 | 9 | 3 | 264 | 0.590 | 0.600 | | 0.906 | 0.763 | 0.522 | -15.6 |
| EA_v (area steepness) | 3 | 2 | 0 | 18 | 0.786 | 0.976 | 1.000 / 0.999 / 0.972 | 0.739 | 0.847 | 0.721 | +4.3 [-3.1, +9.3] |
| EA_c (width + steepness) | 13 | 2 | 0 | 7 | 0.840 | 0.989 | 1.000 / 0.998 / 0.987 | 0.848 | 0.796 | 0.748 | +7.0 [+1.2, +11.1] |
| EA_c z_f >= 3 | | | 0 | 2 | 0.885 | 0.983 | | | | | |

Notes on the table:

- **Rows.** u_geo 447 (53 sharp / 290 soft); card 880 (44 / 633; ISO bands 3/43, 9/129, 32/461, so the < 1600 AUC rests on 3 sharp
  frames); pairs 1478 in 24 scenes (H 1108, C 323, P 47; < 1600 125, 1600-5000 165, >= 6400 1188), scene bootstrap.
- **Pairs are readings alone**: no reading loses, equal readings count 0.5. This is not the Fusion Order Stability table. A runtime
  change would go through `validate.py` at its commit.
- **Kill criterion as briefed** (card soft in range > 1 + 2, controls > 0 + 2, card AUC at ISO <= 1600 < 0.99):
  - fires for AU_d (55), AU_s, AC_d, EA_med, EAf, EA_q25, EA_v (18) and EA_c ungated (7);
  - EA_c gated passes (2/633, 0/4, 1.000 on 3/43);
  - against today's ew_s (113/633, 2/4) every area variant except EA_med / EAf / EA_q25 is better.
- **Coverage.** Many low readings are no-readings: Box Edges reads 298 of 880 card frames, AU_d 398, EA_c 397, ew_s 670. On frames read
  by both (card 37 / 119, u_geo 41 / 119) the AUCs are close:

  | reading | card | u_geo |
  |---|---|---|
  | q75 | 0.985 | 0.966 |
  | ew_s | 0.994 | 0.986 |
  | AU_d | 0.972 | 0.953 |
  | EA_c | 0.995 | 0.990 |

- **Diag order, readings alone** (acceptance only):
  - Case 2: tie for ew_s / EA_med / EA_q25; AU_d +0.04, EA_c +0.24 right; q75 -0.04 wrong.
  - Case 4: right under every reading.
  - Case 6: ew_s +0.18, q75 +0.55, AU_d +0.40 right; EA_med -0.07, EA_q25 -0.90, EA_c -0.08 wrong.
- **Eyes** (`eval.md` section H). ew_s's 15/15 includes 7 frames at the 0.40 px floor. EA_c keeps 13/15 owner-sharp in range with 2/11
  slight (the motion-tagged slight eyes all read below the floor).

## 6. More information per frame (owner's "use more info"; section G of `eval.md`)

- **Spread of per-area widths** (IQR of log2 s_a): this is content, not focus.
  - Owner-sharp eyes have the widest spread of any class: 2.14 log2 [1.79, 2.42], because half the areas pin at the table end and the
    rest sit on skin.
  - Card in-focus 0.64 vs soft 1.59 (AUC of -IQR 0.922), but u_geo 0.608.
  - Using it would mark the eyes as mixed or soft.
- **In-focus share** (areas within 0.5 log2 of the sharp quartile): card AUC 0.822, u_geo 0.502. Not a focus cue.
- **Steepness / width agreement per area** (rank r over areas): card 0.874, u_geo 0.768. The two per-area readings agree a little
  better in focus, where both are signal-limited.
  - Weak (median r 0.12-0.49), and noisy on small boxes.
  - It is useful as a diagnostic, not as a term.
- **Conclusion.** None of the descriptors earns a place in the level without a fitted credit, and the strongest (spread) has the wrong
  sign on the eyes.

## 7. Cost (question 5)

- **Anchors**: already exported (`sharp_raw_mosaic_heat_edge`). The scored call would return them through its trace at no extra cost.
- **Per-area G1 x G2 widths**: rawedge.cpp sums the cross-gradient maps per 16 x 16 block (424-470). Area sums would replace the block
  grid with circles around greedy anchor centres. That is a moderate change to one function, with a jackknife per area if kept.
- **Per-area steepness**: needs Box Edges' per-px maps (MG, RG, HA; kernels_impl.inl 888-1011), which live in a different call on the
  grey image. It would need a new export that takes the points, or both readings in one call. That ties the RAW mosaic call to the
  RAW Box grey.
- **numpy prototype time per target** (RAW Edge Width replay + Box Edges maps + anchored readings + areas):

  | box side | n | median | q90 |
  |---|---|---|---|
  | <= 300 px | 110 | 119 ms | 244 ms |
  | 300-600 px | 1296 | 297 ms | 541 ms |
  | >= 600 px | 988 | 1363 ms | 2254 ms |

  The C++ increment over the existing two calls is O(box px) and should be a few ms (inferred, not measured).

## 8. Derived, checked, cited, guessed

- **Derived:**
  - the window radius from the detection-smoothed profile;
  - the area radius from the SC support;
  - v -> sigma_v = 1 / (sqrt(2 pi) v) for a Gaussian step.
- **Checked numerically:**
  - the numpy RAW Edge Width and Box Edges replays against the stored readings;
  - synthetic T1:
    - EA_med 1.00 / 1.24 / 1.76 / 2.83 / 4.39 px vs ew_s 0.95 / 1.21 / 1.73 / 2.74 / 4.29 at true s 0.7 / 1.0 / 1.5 / 2.5 / 4.0;
    - AU_d compresses at large s (4.85 at s 4);
    - crest median AC_d broken (3.26 px at s 0.7: weak noise crests);
  - synthetic T2: blank white noise gives no core;
  - synthetic T3: depth split, true in-focus 0.8 px:
    - EA_q25 1.20, EA_med 1.8, ew_s 2.12, q75 2.09-2.90;
    - IQR 1.45 flags the mixture;
  - synthetic T4: shared error;
  - every table above.
- **Cited:**
  - KNOWLEDGE 5bx (pin mechanism, z_f gate), 5ca / 5cb (eye floor, ew at the table end), 5cd (Box Edges tile statistic);
  - the RAW Edge Width code (rawedge.py, rawedge.cpp, heatedge.h).
- **Guessed:**
  - the C++ cost;
  - that table extension below 0.40 px separates Case 2 (untested).
  - Area cap: 4000 areas in raster order, which affects some N texture frames (q90 at the cap). It biases those frames to the top of
    the box. N is not decisive here.

## 6. EA_c inside the real level (owner, 2026-10-26: "Let's investigate it.")

Scripts and outputs: `<magpie-data>/eagle-box-anchor/level/`:

- `cand_eac.py`: the levelcheck adapter. It reads the frame with the runtime (`readings.read_frame`), computes the areas of the same read,
  and gives the baseline `levelv3.level_of` with all six parts.
- `inputs.md`: the baseline levelcheck.
- `k_level.py`: the variants -> `pairs.md`, `var_*.scores.json`.
- `lc_{base,A,B,C}.md`: levelcheck per variant.

Baseline:

- Main fbf1737, merged30, rank = S, ties 0.5.
- On the levelcheck sets the adapter reproduces sparrow's merged30 levelcheck (`sparrow-v3-on/lc/v3on.md`) row for row.
- On the pairs, S was recomputed from today's RAW reads (`rows_pair.json`; c_zc from the stored cross spectrum of `eagle-box-dof`). It
  matches sparrow's merged30 validate run on 792 frames with S (|dS| < 0.5 on all, none rated on one side only). The rows carry every
  input `level_of` reads.

Forward lines of EA_c (x = log2 width, blur-like):

- Fitted on u_geo only (human-derived), leave-one-scene-out over 13 scenes. A frame outside u_geo uses the all-scene line.
- A (z_f >= 3): x = 0.295 + 0.362 u, sd 0.474 (+0.208 max(0, Ln)), n 215.
- B / C (all): x = 0.484 + 0.242 u, sd 0.514 (+0.226 max(0, Ln)), n 294.
- For comparison, EW is 0.088 + 0.458 u, sd 0.623, and Box Edges is 1.973 + 0.311 u, sd 0.313.
- No noise drift was fitted (c = 0, as EW).
- No constant was set on eyes, diag or card peaks.

Variants:

- **A.** EA_c replaces u_ew, gated z_f >= 3.
- **B.** EA_c replaces Box Edges in u1 / u2; the "no Box Edges" cap reads "no EA_c".
- **C.** EA_c is a third Gaussian reading in the posterior.

### Ground Truth Order Stability (1478 pairs; top 5 = both frames in the baseline top 5 of their burst, 316 pairs)

| Adjustment Step | All Pairs Agreement | All Pairs Flips vs Baseline | Top-5 Pairs Agreement | Top-5 Flips vs Baseline |
| :--- | :--- | :--- | :--- | :--- |
| Baseline (main fbf1737, merged30) | 1133.5/1478 (76.69%) | 0 (0.00%) | 260.5/316 (82.44%) | 0 (0.00%) |
| A: EA_c replaces u_ew | 1137.5/1478 (76.96%) | 54 (3.65%) (+30, -24) | 259.5/316 (82.12%) | 27 (8.54%) (+14, -13) |
| B: EA_c replaces Box Edges | 1101/1478 (74.49%) | 72 (4.87%) (+19, -53) | 251/316 (79.43%) | 21 (6.65%) (+5, -16) |
| C: EA_c as a third reading | 1134/1478 (76.73%) | 24 (1.62%) (+12, -12) | 258/316 (81.65%) | 7 (2.22%) (+2, -5) |

The RULES.md table's 258 top-5 pairs belong to the merged11z order. Under the merged30 S order the baseline top-5 set has 316 pairs.

### Paired difference vs baseline (points, scene bootstrap 95 % CI, 2000 draws)

| variant | all (1478) | H (1108) | C-full (121) | C-gap (202) | P (47) | <1600 (125) | 1600-5000 (165) | >=6400 (1188) |
|---|---|---|---|---|---|---|---|---|
| baseline agreement % | 76.7 | 74.2 | 81.8 | 85.6 | 84.0 | 88.4 | 84.8 | 74.3 |
| A | +0.3 [-0.5, +1.3] | +0.1 [-0.8, +0.9] | -1.2 [-3.6, -0.5] | +0.0 [-1.7, +1.9] | +9.6 [+0.0, +15.9] | +0.0 [-3.1, +3.7] | +1.8 [-1.1, +7.8] | +0.1 [-0.8, +0.9] |
| B | -2.2 [-3.9, -1.0] | -1.5 [-3.3, -0.4] | -4.5 [-4.8, -3.6] | -4.2 [-8.1, +0.0] | -3.2 [-8.8, +3.7] | -6.0 [-13.1, +0.0] | -4.8 [-8.7, +0.6] | -1.4 [-2.9, -0.3] |
| C | +0.0 [-0.7, +0.6] | +0.0 [-1.2, +0.8] | +0.8 [+0.0, +1.1] | -0.2 [-0.9, +0.0] | +0.0 [+0.0, +0.0] | -0.4 [-1.5, +0.0] | +0.0 [+0.0, +0.0] | +0.1 [-1.0, +0.8] |

Pairs with S = 100 on both frames: base 38, A 29, B 36, C 39.

### Levelcheck (owner labels; eyes, card peaks and diag acceptance only)

| check | base (merged30) | A | B | C |
|---|---|---|---|---|
| eyes within one level (4 unrated = misses) | 21/26 PASS | **17/26 FAIL** | 21/26 PASS | 21/26 PASS |
| owner-sharp eyes Soft or Very soft / Very soft | 0 / 0 | 4 / 0 | 0 / 0 | 0 / 0 |
| eye AUC sharp v slight | 0.809 | 0.733 | 0.803 | 0.809 |
| card peaks Very soft / controls Soft+ | 0/12 / 4/4 | 0/12 / 4/4 | 0/12 / 4/4 | 0/12 / 4/4 |
| diag Case 2 (0609 > 0608 needed) | tie 100 = 100 | tie 100 = 100 (u -1.56 v -0.89: right) | tie 100 = 100 | tie 100 = 100 |
| diag Cases 3, 4, 6 (tie ok), 9 | pass | pass | pass | pass |
| diag Case 5 (1343 Sharp) | 84 pass | **61 FAIL** | 92 pass | 84 pass |
| diag Case 7 (2191 / 2193 Sharp) | 100 / 90 pass | 100 / **59 FAIL** | 100 / 90 pass | 100 / 90 pass |
| diag Case 8 (0031 / 0032 Sharp) | 53 / 100 FAIL | 43 / 68 FAIL | 53 / 100 FAIL | 53 / 100 FAIL |
| N AUC sharp v rest (96/38) | 0.688 | 0.757 | 0.659 | 0.689 |
| N within-burst graded pairs | 70.7 % | 74.5 % | 68.9 % | 71.1 % |
| frames at S = 100 (of 188 rated) | 139 | 120 | 140 | 137 |

The 65 N files missing at their listed path are the same in every run, as in sparrow's merged30 levelcheck; N is scored on the local
copies.

**Case 2.** No variant separates the pair on S.

- In base, B and C, u = min(u2, u_ew), and u_ew reads the 0.40 px table floor (u -3.08) on both frames.
- In A the order is right on u (0609 -1.56 vs 0608 -0.89), but both are below u_lim, so S = 100 on both.
- u2 orders the pair correctly in every variant (base 0.146 vs 0.308).
- The tie is S saturating at the limit plus the ew floor, not a missing reading. Passing Case 2 on S needs the floor fix and an order
  that does not saturate below u_lim.

### Independence (u_geo crops; residual = the reading's own u estimate minus u_geo; Pearson r, in focus / soft)

| readings combined | in focus | soft |
|---|---|---|
| today: u2 v u_ew | +0.46 (44) | +0.68 (83) |
| A: u2 v u_EA_c | +0.62 (44) | +0.63 (82) |
| B: EA_c v cutoff (posterior) | +0.52 (18) | +0.47 (152) |
| B: u2(EA_c + cut) v u_ew | +0.50 (44) | +0.67 (83) |
| C: EA_c v Box Edges (posterior) | +0.47 (41) | +0.73 (119) |
| C: EA_c v cutoff | +0.52 (18) | +0.47 (152) |
| today: Box Edges v cutoff (posterior) | +0.54 (17) | +0.54 (116) |

The posterior multiplies the readings as if independent. In C, EA_c's error moves with Box Edges' (+0.47 / +0.73), so C counts the
Box Edges steepness twice.

### Recommendation per variant

- **A, EA_c as u_ew: drop.**
  - Pairs +0.3 [-0.5, +1.3], with 27 top-5 flips (+14, -13).
  - It fails the eye rule (17/26) and two diag acceptance cases that pass today (5, 7). Its u_ew reads more in-focus frames as blurrier
    than RAW Edge Width does, and the min() then pulls them down.
  - It is also more correlated with u2 in focus (+0.62 vs +0.46).
  - Its N gain (AUC 0.757 vs 0.688) does not outweigh the eye and diag failures.
- **B, EA_c in place of Box Edges: drop (kill rule).** The paired CI is entirely below 0 overall (-2.2 [-3.9, -1.0]), in H, C-full and
  ISO >= 6400, with 53 worse flips.
- **C, EA_c as a third reading: drop.**
  - No measurable effect: +0.0 [-0.7, +0.6], 24 flips (+12, -12), 7 top-5 flips (+2, -5).
  - Levelcheck is unchanged.
  - It double-counts a reading half made of Box Edges.
- The table-floor fix (`notes/eagle/2026-10-26-ew-floor.md`) had not landed when this section was written, so no variant was re-run
  with it. Variant C, the only one that does not fail a check, has no gain to carry to that run. The floor fix is better tested on its
  own against merged30.
