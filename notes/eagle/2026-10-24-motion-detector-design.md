# Motion in the final rating: review of the shipped rule, an always-on one-shot detector, validation plan

eagle, 2026-10-24. Uncommitted. Scripts and data: `<magpie-data>/eagle-motion/` (labels.py, measure*.py, analyse*.py,
scan*.py; results meas*.jsonl, analyse2.out). Prototypes: `notes/eagle/proto/2026-10-24-edge-rose.py` (the proposed
reading), `notes/eagle/proto/2026-10-24-directional-edge-width.py` (per-orientation RAW Edge Width, killed here).
Runtime state read: main at 973e50a (merged25, sparrow-rulefix merged). Nothing in the runtime was changed.

## 1. Answer

- The shipped rule (`merged.motion_smear`: `box_mb >= 0.20` and `min(box_es_dirs) < 0.135`, or `blur_px >= 30`) is a
  real motion signal but a weak cap: on 48 owner-marked motion rows (**human**) 40 read Sharp with no cap (one-frame S),
  and the rule leaves 27 of them at Sharp. It wrongly caps 10 of 360 non-motion frames that read Sharp (2.8 %).
- Three defects matter more than the constants: (a) the cap never fires on a user box, a subject zone or a Pair Rating
  crop (`track.measure` builds no `box_mb`; checked); (b) the Blur Meter arm adds 1 motion row for 115 false flags;
  (c) the JPEG input adds false flags at ISO 25600 that the same rule on the RAW grey does not make.
- Proposal, *Smear Check* (proposed name): one-shot, RAW only, always on, every target path. Two arms on the RAW Scoring
  Tone grey of the full-decode target window: the shipped steepness rule moved off the JPEG (arm S), OR the co-located
  Edge Rose (arm R: steepest edges per orientation compared only inside blocks that hold both orientations, ratio
  threshold DELTA = log2(100/74) from the Sharp band, bootstrap z >= 3, noise floor from the frame, states detected /
  not / undecidable / none, smear direction and an uncalibrated length). Measured: 19 of 40 motion rows left at Sharp
  (shipped 27), 11 of 360 non-motion Sharp frames capped (shipped 10).
- Limit, measured: no single-frame anisotropy reading saw any of the 8 owner motion rows at ISO >= 6400, and about half
  of the low-ISO marked rows show no significant anisotropy. "No motion frame reads Sharp" is not reachable by a
  motion detector alone. Those frames read S 92-100 (one-frame): that is the saturated level reading (parallel job,
  `2026-10-24-level-reading-study.md`), not missing motion detection.

## 2. Labels used (provenance)

| Group | Rows | Source | Kind |
|---|---|---|---|
| motion | 48 rows, 45 frames | owner Motion marks in the Pair Rating viewer (lowiso-raw-2026-10-20 23, validation-2026-10-18-v2 1; last mark per frame wins, pair crop 480 px, registered); owner key-5 Motion tags of 2026-10-11 still on the local disk (18 of 97, AF box); near-miss session `ratings_rate.csv` grade `motion` (5, rated box); diag `R52_0009` | **human** |
| motion-burst | 11 | near-miss session burst 03 (owner note: "rejected, motion blur"), AF box | **human**, burst-level |
| field-sharp / -slight / -soft | 96 / 35 / 4 | near-miss session grades, motion grade available and not given | **human** |
| static-sharp / -mid / -soft | 292 / 289 / 242 | frames of sets H and C (owner's tripod focus stacks), judged crop; sharp = owner pair win share >= 0.6, soft <= 0.3 | **human-derived** (static is the shoot, the order is the owner's picks) |
| unmarked | 54 | the other frames of the bursts with a motion mark | no claim |
| diag | 49 | `testsets/diag-2026-10/CASES.txt`: 0009 motion, 0010 sharp, 0004 no false motion | **human** |

- Picks read in place from the pair viewers' state dirs (read only). No ratings_user.csv, no viewer state was read.
- Caveat: "static" stacks at 400 mm can carry camera shake; their flags are counted as false here (conservative).
- Owner relation labels (`labels-todo.txt`, "more motion than X") do not exist yet.
- "Sharp" below is the one-frame S of `track.measure` on the row's box with `motion_smear` patched to False in the
  research process (a burst of one; the shown in-burst S can differ).

## 3. Review of the shipped rule: failure modes with evidence

What the inputs are (code): `fastsharp.measures` on the camera-JPEG grey of the AF box region (`fastframe.analyse`),
`es = |grad| / local range (21 px)` at the top 10 % gradients of the box (global, all orientations), local range >= 40
grey levels; `box_es_dirs` = median es per 45-degree gradient bin when the bin has >= 15 of those px;
`box_mb = 1 - min/max` over the bins.

| # | Failure mode | Evidence (measured unless marked) | Verdict |
|---|---|---|---|
| 1 | Absolute 0.135 | es is contrast-normalised (gradient over local range), so 0.135 is not a contrast threshold; it is an absolute worst-direction width (about 7 JPEG px of box-equivalent ramp), fixed in px of this body (derived). It does the specificity work: `mb >= 0.2` alone flags 28/48 motion but 10/96 field-sharp and 19/292 static-sharp; with `min < 0.135`, 19/48 and 0/96, 7/292. 9 motion rows are lost to it (mb >= 0.2, min >= 0.135, e.g. R52_1452/1453 min 0.185/0.192). | keep the idea (worst axis must be visibly soft), express it against the frame's own system limit (section 4.4) |
| 2 | Low-contrast smear | Edges with local range < 40 grey never enter; box_mb NaN on 1/48 motion and 13/823 static rows. The 40 grey floor is fixed: on the RAW grey at ISO >= 6400 the "edges" passing it are noise (max-bin es 0.40-0.46 vs 0.21-0.23 at ISO 1600-5000 on sharp frames). | floor must scale with the frame's noise |
| 3 | One-orientation content | Shipped rule needs >= 3 bins of >= 15 px, so a bar-only scene is NaN (R52_0004: NaN, uncapped: right for the wrong reason, the rule has no 'undecidable'). Static false flags 29/823 (3.5 %), many from content soft in one orientation (lamp rim, crow on soft background, twigs; contact sheet in scratch) and from JPEG artefacts (next row). | explicit undecidable state; co-located comparison |
| 4 | JPEG input | At ISO 25600 burst R52_9743 (5 static frames) reads one bin far steeper (0.23 vs 0.13): mb 0.33-0.46, flagged; the same rule on the RAW grey flags none of them. RAW-grey rule: static 16/823 vs JPEG 29/823 at equal motion recall (20 vs 19/48). Static box_mb median by ISO: 0.126 (< 6400), 0.055 (6400-25600), 0.027 (>= 25600): JPEG NR flattens anisotropy. box_mb grows with box contrast (static medians 0.030 / 0.055 / 0.111 by box_std tertile; rule hits 0 / 7 / 22). | move to the RAW grey |
| 5 | Defocus vs motion | Flag rate static-soft 4.5 % vs static-sharp 2.4 %; AUC box_mb motion vs static-soft 0.870 [0.791, 0.937], vs field-sharp 0.787 [0.623, 0.929] (burst-key bootstrap). Defocus is mostly separated: a ratio of widths is blind to isotropic blur. | fine |
| 6 | High ISO | 0/8 motion rows at ISO >= 6400 detected (every method tried). | physical limit of one frame (section 5) |
| 7 | Blur Meter arm (`blur_px >= 30`) | Flags 10/48 motion, 5/96 field-sharp (5 of 7 at ISO < 1600), 19/292 static-sharp, 49/289 mid, 48/242 soft. Union with the box rule adds 1 motion row and 115 false flags on the negatives. | remove from the cap |
| 8 | Target paths | `track.measure` (user box, T / AutoSubject zone, Pair Rating crop) builds its row from ROW_KEYS + `cpp_box_measure` + rawgate: no `box_mb`, so `motion_smear` is False there. Checked on R52_0472 (box_mb 0.27 on the same box, rule True on it; `row_out` has no box_mb). | bug: the cap only exists on the camera AF box |
| 9 | Global top-10 % selection | A smeared orientation has lower gradients, loses px in the global top share and can drop under 15 (NaN bin): R52_1143 static bin 0 NaN; the strongest smears hide themselves (derived, seen in rows with a NaN bin). Per-bin selection fixes that but reads content (rose global: static 44/823 flags). | keep global selection for arm S; arm R handles the rest |
| 10 | Constants set on one pair | 0.20, 0.135, 30 px hand-set (F6 of the Gemini review). A derived replacement for 0.20 is 1 - 2^-DELTA = 0.26 (the Sharp band width step): JPEG rule at 0.25 keeps 17/48 motion, static flags 22/823 (from 29). | derive, don't tune |

## 4. Design: Smear Check *(proposed)*

### 4.1 Problem

Quantity: whether a linear smear widens the target's edges along one direction enough to take the frame out of the
Sharp band, its direction and length. Model per orientation phi of the edge normal: edge width
w(phi)^2 = w0^2 + (L^2/12) cos^2(phi - u) (w0 isotropic: defocus, lens, diffraction, OLPF, demosaic). Defocus moves w0
only. Known per frame: noise line (a, b), black, white, tone, EXIF. Unknown: scene, w0, L, u. One frame only (owner
rule: no burst relativity in the score).

The physics that decides the estimator (derived; checked by the data below): a PSF bounds the steepest edge of each
orientation; the scene can only widen edges, never sharpen them. So the steepest edges per orientation read the PSF,
while mean or energy-weighted widths read content.

### 4.2 Approaches tried (measured on the labels of section 2)

| Approach | Motion caught | Static flags | AUC motion vs field-sharp | Verdict |
|---|---|---|---|---|
| A. Per-orientation RAW Edge Width (G1 x G2 cross energies, 4 bins, ellipse fit, joint jackknife; proto `directional-edge-width.py`) | 8/48 at z 3 | 58/823 | 0.51 [0.35, 0.66] | **killed**: energy-weighted widths read content; texture-state windows dominate; jackknife se under-reads at the table ends. Synthetic: recovers L >= 8 px at ISO 1600, not at 12800 |
| B. Edge Rose, global (per-bin top 10 %, orthogonal pair, bootstrap; RAW grey) | 16/48 | 44/823 | 0.77 [0.60, 0.91] | content anisotropy leaks in (static < 1600: 28 %) |
| C. Edge Rose, co-located (RAW grey) | 15/48 | 14/823 | 0.77 [0.57, 0.91] | lowest false rate of any reading |
| D. Shipped rule on JPEG grey | 19/48 | 29/823 | 0.79 [0.62, 0.93] | baseline |
| E. Shipped rule on RAW grey | 20/48 | 16/823 | 0.81 [0.66, 0.94] | better than D |
| E or C (pick) | see 4.5 | | | |

### 4.3 Input

The RAW Scoring Tone grey (`rawcrop.tone_m` of the camera-matrix luma) of the target window from the **full** decode
that `rawgate._noise_read` already makes for RAW Edge Width (`rawcrop.luma(..., mosaic=...)`: no second decode). Not
the RAW Box grey of the pruned decode (finest wavelet level dropped) and not the shrunk one: both remove the edge
steepness this reads. Same grey for every target path (AF box, user box, subject zone, pair crop); mask ROIs: the
candidates inside the mask only.

### 4.4 Arm S: steepness rule, repaired

- Statistic as shipped (global top 10 % gradients, median es per 45-degree bin, >= 15 px per bin).
- Noise floor: local range >= max(25, 8 sigma_g) and |grad| >= 4 sigma_g / sqrt 2, sigma_g the grey's noise at the
  window's level: from the frame's noise line through the tone curve slope, sigma_g = T'(y) g_luma sqrt(a m + b)
  (runtime; the prototype uses the robust Laplacian MAD of the window, a stated substitute).
- Anisotropy: mb >= 1 - 2^-DELTA = 0.26 (derived from the Sharp band), computed over the orthogonal pair of the widest
  bin, not over all four (avoids axis-vs-diagonal mixing; untested effect).
- Visibility: min es <= es_lim 2^-DELTA, es_lim = the steepness of an edge at the frame's system limit (disc
  2^u_lim, `merged.u_limit`) through the same grey pipeline, from a synthetic calibration table (as RAW Edge Width's
  CAL_L1; to build). Interim: 0.135, which matches sharp field frames on the RAW grey at ISO < 6400 (max-bin es median
  0.22-0.23, x 2^-DELTA = 0.16-0.17; measured); marked as a temporary assumption to replace.

### 4.5 Arm R: Edge Rose, co-located (proto `2026-10-24-edge-rose.py`, `edge_rose_local`)

1. Candidates in the box: local range (21 px) above the noise floor of 4.4, significant gradient, es noise-debiased
   (|grad|^2 - sigma^2).
2. 48 px blocks; per block and 45-degree bin the 90th percentile of es (>= 8 candidates).
3. Per orthogonal pair (0/90, 45/135), the log2 ratio in every block that holds both orientations; pair median over
   blocks (>= 4 blocks); A = hypot of the two pair medians (octaves of width, widest vs perpendicular); direction from
   the signs.
4. Block bootstrap (200 draws): se(A) and the max-min selection bias; A_db = A - bias.
5. States: detected if A_db >= DELTA and A_db / se >= 3; not if both pairs measured and A_db + 2 se < DELTA;
   undecidable otherwise (one orientation, one pair, too noisy); none if no candidate. Output also the direction (deg)
   and L = sqrt(12 (w_max^2 - w_perp^2)), w = 1/es (uncalibrated px).
- Content control: comparing orientations only where both exist in the same 48 px block removes most "soft in one
  orientation" scenes (shading, a lamp's rims vs its body): static flags 44 -> 14 of 823 against the global form.
- Synthetic (seeds 4 per cell, grey image, noise sd 2): L 0, defocus s 3 and 6: never detected; L 3: A 0.24-0.31, z 5
  (significant, below visibility: 'not'); L 6 and 12: 4/4 detected, direction 26-34 deg (true 30); bars: undecidable.
  Noise sd 8: 1/4 detected at L 6.

### 4.6 Cap and output

- Cap at likely (S <= 73.9) when arm S or arm R says detected. No penalty below the cap, no px credit, no burst input.
- Stored per target: `sm_state` (detected / not / undecidable / none), `sm_arm`, `sm_A`, `sm_z`, `sm_dir`, `sm_L`.
  The Details show the state; undecidable is shown as such (owner can see "could not tell"), never as "no motion".
- Cost: arm S is the shipped kernel on another grey (C, in the box pass); arm R is one more pass over the same
  candidates plus per-block percentiles and 200 bootstrap re-medians of at most a few hundred block values (ms in C;
  the numpy prototype takes about 1 s per 480 px box). The luma of the window costs one demosaic of the window already
  decoded. Fits a 7000-frame shoot (inferred, not timed in C).

### 4.7 Measured result of the pick (labels of section 2; NOT held out: arm R's co-located form was chosen after seeing
the global form's static flags)

| Detector (cap at likely) | Motion rows left at Sharp (of 40) | Non-motion Sharp frames capped (of 360: field 92 + 34, static 122 + 62 + 50) |
|---|---|---|
| none | 40 | 0 |
| shipped (JPEG) | 27 | 10 |
| arm S alone (RAW grey, interim constants) | 25 | 5 |
| arm R alone (DELTA, z 3) | 26 | 6 |
| **arm S or arm R** | **19** | **11** |
| shipped or arm R | 20 | 16 |
| arm R at DELTA 0.25, z 4 | 21 | 14 |

- Left at Sharp after the pick: 8 rows at ISO >= 6400 (no reading sees them), 11 at ISO < 1600 (A below DELTA or not
  significant, e.g. R52_3393 A 0.26 z 6.7, R52_3394 0.37 z 11: anisotropic but under the Sharp-band step).
- Diag (acceptance, not tuning): R52_0004 arm R 'not' (A 0.04), arm S NaN: not capped (Case 9 passes). R52_0010 'not'.
  R52_0009 (owner: motion, cap): arm S detected (RAW grey mb 0.25, min 0.100), arm R undecidable (A 0.39, z 4.1).
  Capped by the pick through arm S. DELTA was not moved to pass it.

## 5. What a motion detector cannot do (and where it goes)

- At ISO >= 6400 a smear of L px leaves the smeared edges a gradient C/L; the edge drops under the noise floor when
  L > C / (k sigma): with C/sigma about 2-6 there, smears beyond a few px make the smeared orientation vanish rather
  than widen (derived; synthetic noise sd 8: 'none' or undecidable). One frame cannot tell "no edges of that
  orientation" from "smeared edges".
- 2-D shake and rotation widen every orientation: that is blur, not anisotropy. Such frames must be caught by the width
  readings and the level, not by a motion cap. The 19 remaining rows read one-frame S 92-100 although the owner calls
  them motion-blurred: the level reading saturates (see `2026-10-24-level-reading-study.md`). Recommend: feed these 19
  rows (list in `analyse2.out`) to the level study as soft-by-motion negatives.

## 6. Validation protocol

Labels (human only, named in every table): owner motion marks (pair viewer), key-5 tags still local, near-miss
`motion` grades, the diag verdicts, and the coming relation labels in `labels-todo.txt`. Negatives: near-miss graded
non-motion frames (human); tripod stacks H and C (human-derived). Agent labels: none.

1. Sample first: 10 motion rows (5 caught by the pick, 5 left), 10 field-sharp, 10 static-sharp at ISO < 1600, run the
   runtime port next to this prototype; states, A, z and the per-target time must match within 0.05 octave / 1 z unit;
   contact sheet of the 30 crops with the detected direction drawn, for the owner's eye.
2. Full run on the section-2 rows through the real pipeline (in-burst S, not one-frame), plus `pairval/validate.py`
   for order stability (a cap changes levels, not the order inside a burst; expect 0 order flips; report the table).
3. Acceptance (pre-registered, owner rule "smear caps at likely"):
   - A1 (no regression): non-motion frames at Sharp that get capped <= 3.5 % overall and <= 5 % in each ISO band (pick:
     11/360 = 3.1 %).
   - A2 (gain): motion rows left at Sharp fewer than with the shipped rule on the same rows, paired (McNemar), and no
     more than 20 of 40 here.
   - A3: Case 9 (R52_0004) not capped; R52_0010 not capped; R52_0009 capped. Missing file = FAIL. Not tuned on them.
   - A4: on the relation labels when they exist: for "X more motion than Y" pairs where at least one frame is detected,
     A_db orders them as the owner in >= 70 % (scene bootstrap CI reported); held out (they did not exist at design).
   - A5: every target path caps (AF box, user box, subject zone, pair crop): a woodpecker check on one motion frame
     with a user box.
4. Kill: arm R is dropped if on fresh owner motion labels (relation labels or new marks) it adds fewer than 3 caught
   motion frames beyond arm S, or its false caps exceed 2 % of non-motion Sharp frames. Arm S is reverted to the shipped
   form if the RAW grey version loses motion rows against the JPEG version on fresh labels.
5. Not to be reported as validation: the numbers of section 4.7 (design-time, same rows).

## 7. Checked, derived, cited, guessed

- Measured on real frames: every number in sections 3, 4.2, 4.7 (scripts in `<magpie-data>/eagle-motion/`, 1120 rows;
  bootstraps over burst keys, 1000 draws). The user-box gap (track.measure has no box_mb) checked on R52_0472.
- Synthetic, checked: both prototypes' self-tests (4 seeds per cell: rates are coarse).
- Derived: the steepest-edge bound; DELTA from the S band (S = 100 2^-e, Sharp at 74); mb 0.26 = 1 - 2^-DELTA; the
  bin factor 0.900 of a 45-degree bin (prototype A); the high-ISO vanishing argument.
- Guessed / not measured: runtime cost in C; the tone-slope noise floor (prototype used a MAD substitute); es_lim
  calibration table (not built; 0.135 interim); camera shake in the tripod stacks (counted as false flags).
