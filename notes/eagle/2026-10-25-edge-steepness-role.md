# Edge Steepness: where it disagrees, eyes, and what it adds (eagle, 2026-10-25)

**Owner decision (2026-10-25):** "Alright, edge steepness can stay an advisory." Edge Steepness leaves the level and the rank; it is shown in Details as an advisory.

Analysis for magpie, answering the owner's point of 2026-10-25 ("Edge Steepness has its place, it's a good algo. Are there places where it
disagrees with the other two? How does it fare against eyes?"). No model build; uncommitted.

Labels: owner pair picks H, C, P (**human**, 1478); u_geo stacks (**human-derived** geometry, 42 stacks, 447 frames); card stacks (Burst
Octaves reference: **agent reference, owner-endorsed**, not per-frame ratings; 44 stacks, 880 frames); eye boxes (**human** grades, 26 of 28
with a subject: 15 sharp, 11 slight); diag verdicts (**human**, acceptance only). Scenes are agent-inferred. Nothing here is fitted on the
eye boxes or the diag frames.

Scripts: `notes/eagle/proto/2026-10-25-es-role-collect.py` (re-measures the eye boxes and diag frames),
`notes/eagle/proto/2026-10-25-es-role.py` (all tables). Output: `<magpie-data>/eagle-es-role/` (`analysis.md` full tables, `eye_frames.md`
per eye-box frame, `stored.json` / `two.json` readings, `es_constants.json`, `pairs_votes.json`).

## 1. Answer

1. **Edge Steepness is a good reading below ISO 6400, but there it agrees with Box Edges.** Owner pairs: 95 % right where it gives an order
   below 1600 (Box Edges 96 %), 94 % at 1600-5000 (Box Edges 94 %); u_geo 99 %. Where Box Edges and Spectral Cutoff split below 6400 it
   sides with Box Edges, and Box Edges is right 11 of 13 times. It does not add a vote Box Edges does not already give.
2. **At ISO 6400 and above it orders wrongly whenever it disagrees with the other two.** Edge Steepness against both Box Edges and the
   cutoff: right 4 of 80 times on owner pairs, 0 of 99 on u_geo, 10 of 179 on card. With no Box Edges reading, against the cutoff: right 30 of 238
   (owner), 39 of 743 (u_geo), 35 of 521 (card). Its own forward slope (blur response) is 0.42 at low noise, 0.19 at ISO 6400, about 0 at 12800
   to 25600 and **negative (-0.17) at 51200**: there it reads a blurrier frame as sharper.
3. **No regime was found where Edge Steepness is right and the other two are wrong**, except one small cell: pairs where neither of the
   other two gives an order. That is 21 owner pairs (es right 12 of 21) and 106 card pairs, mostly at ISO 25600 and above (80 of 106). The two
   regimes the brief named do not hold:
   - Box Edges missing: at ISO 6400 and above Edge Steepness is the worst reading there. Below 6400, Edge Steepness is missing on the same
     frames.
   - Cutoff pinned below 6400: Edge Steepness ties Box Edges (46 of 52 against 46 of 51).
4. **Eyes: every reading fails the eye boxes at the level, Edge Steepness included.**
   - Within one level of the owner grade: Edge Steepness alone 6 of 26 (23 %), Box Edges 5 of 23, cutoff 1 of 20, v3 4 of 26.
   - Owner-sharp eyes read Soft or Very soft: 12 of 15 by Edge Steepness, 10 of 13 by Box Edges.
   - Sharp v slight AUC (n 15 against 11): Edge Steepness 0.62 [0.36, 0.84], Box Edges 0.73 [0.47, 0.93].
   - On the diag eyes Edge Steepness reads higher than the others. Alone it passes Cases 4 and 6, and adding it (A2) passes 4 and 6
     too. It fails Case 7 harder than the others (2191 S 27) and fails 2, 5 and 8. **Not a fix for the eye-box conflict.**
5. **Conditional gain of adding it to Box Edges + Spectral Cutoff: zero within the CIs, on every test.**
   - Owner pairs, all: -0.2 [-0.7, +0.2] points (own fit, every frame); -0.1 [-0.3, +0.2] (only when Box Edges is missing).
   - Owner pairs below 1600: -2.0 [-4.4, +0.0].
   - Card AUC 0.976 with and 0.976 without; u_geo 0.993 against 0.991.
   - Against v3: 17 flips (+8 / -9), 4 of them in the top-5 pairs.
6. **Recommendation: advisory, not a level or rank input.** Show it in the Details as the edge reading at low noise. Do not gate it in by
   regime: the one gate that is safe (ISO < 6400) is where Box Edges already reads the same. Keep it on the list for the eye-box content-floor
   study (option (b) of the v3 note), as one hypothesis to test on new owner grades, not on the diag frames.

## 2. Method

- Readings as blur-like log2 numbers: x_be = -log2 fa_tile75, x_es = -log2 es_n50, x_cut = -log2 raw_cut (pinned at 2.0 = green Nyquist).
- **Each reading is forward-mapped to u on its own fit**, so the three scales are comparable. u = log2 equal-disc blur in sensor px; each
  reading's u is the posterior median of that reading alone, censored at its pins.
  - Box Edges and Spectral Cutoff: the level v3 forward models (`<magpie-data>/eagle-level-v3/constants.json`).
  - Edge Steepness: its own Tobit fit on u_geo with a noise interaction, because its noise bias depends on the blur. Far frames read sharp
    with noise; near frames hardly move. The model is x = a + (b + d p) u + c p + o_jpeg, sd = sqrt(s0^2 + (s1 p)^2), p = max(0, log2(sn_ref /
    2.10)), censored at its 97th percentile.
  - Two-pass arm: a 2.038, b 0.420, c 0.219, d -0.226, o_jpeg -0.093, s0 0.359, s1 0.148, 429 rows. The stored arm agrees within 0.04.
- Held out:
  - u_geo frames: leave one scene out.
  - Card frames: forward fits from the old stacks only, ladder drift without the frame's scene.
  - Pair frames: leave the scene out where it is in u_geo.
- Arms of the combined posterior (v3 caps and Level Evidence unchanged):
  - A0: Box Edges + cutoff (v3).
  - A1: A0 + es with the v3 constants and the sn_ref 4 gate.
  - A2: A0 + es, own fit, every frame.
  - A3: A0 + es only when Box Edges is missing.
  - A4: A0 + es only when the cutoff is pinned.
  - A3 and A4 are the brief's two hypotheses, set before any result. Five arms: read single CIs with that in mind.
- Ordered pairs (a single reading votes when |du| >= 0.05 octave):
  - Owner picks (human).
  - u_geo stack pairs with |du_t| >= 0.5.
  - Card pairs on the same side of the Burst Octaves peak, at least one step apart (agent reference).
- Readings:
  - Card and u_geo: two-pass Box Edges / es from frames.json.
  - Pair crops: stored readings (eagle-jl2 frames2 at d5594b9; only stored readings exist for them).
  - Eye boxes and diag frames: re-measured from the RAWs at main 9f7478a on the camera AF box. Stored arm via eagle-audit
    `collect.measure`; two-pass arm via `analysis-scripts/boxedges_ab/probe_box.py` on the spike sharplib build.
  - **Parity of the re-measurement: diag readings equal frames2 and sparrow's two-pass diag.json to 0 on every reading.**
- Below ISO 1600 (sn_ref < 1.70) Box Edges and Edge Steepness come from the embedded JPEG box on the pairs and card (box_src jpeg); the
  JPEG offset is in each forward fit.

## 3. Disagreement table (who is right against the label)

Ordered pairs, all ISO bands pooled unless stated; cells = right / pairs. Full per-band table in `analysis.md`.

| class | owner pairs (human) | u_geo (human-derived) | card (agent reference) |
|---|---|---|---|
| es alone against Box Edges + cutoff agreeing | es 4/80, others 76/80 | es 0/99, others 99/99 | es 10/179, others 169/179 |
| - of which >= 25600 | es 2/69 | es 0/90 | es 1/122 |
| Box Edges v cutoff split, es sides with Box Edges | 21/65 (Box Edges right), cutoff 44/65 | 6/8 | 13/52 |
| - below 6400 | 11/13 (es with Box Edges, right) | 5/5 | 6/22 |
| Box Edges v cutoff split, es sides with cutoff | 20/24 | 4/4 | 83/84 |
| no Box Edges vote, es v cutoff disagree | es 30/238, cutoff 208/238 | es 39/743, cutoff 704/743 | es 35/521, cutoff 486/521 |
| no Box Edges vote, es and cutoff agree | 316/355 | 906/932 | 1144/1157 |
| no cutoff vote (pinned / tied), es v Box Edges disagree | es 0/3 | es 1/2 | es 5/14 |
| no cutoff vote, es and Box Edges agree | 54/60 | 57/59 | 23/29 |
| es the only reading voting | es 12/21 | es 8/17 | es 80/106 (47/60 at >= 25600) |
| all three agree | 342/367 | 413/414 | 774/805 |

Single-reading accuracy where each reading votes (owner pairs):

| band | pairs | Box Edges | Spectral Cutoff | Edge Steepness | A0 | A2 |
|---|---|---|---|---|---|---|
| < 1600 | 125 | 108/113 (96 %) | 68/72 (94 %) | 109/115 (95 %) | 96 % | 96 % |
| 1600-5000 | 165 | 146/155 (94 %) | 137/152 (90 %) | 149/158 (94 %) | 93 % | 94 % |
| 6400-12800 | 593 | 183/258 (71 %) | 490/569 (86 %) | 286/484 (59 %) | 86 % | 86 % |
| >= 25600 | 595 | 111/145 (77 %) | 505/572 (88 %) | 255/456 (56 %) | 89 % | 89 % |

On u_geo at 6400-12800 Edge Steepness is right on **34 %** of the pairs where it gives an order (160/464), i.e. it orders backwards. On
card it is right on 68 % (6400-12800) and 73 % (>= 25600) of its votes.

Content splits (owner pairs; Content Router signal share from the tile class map, edge-rich >= 0.5):

| regime | pairs | Box Edges | Spectral Cutoff | Edge Steepness |
|---|---|---|---|---|
| edge-rich, >= 6400 | 349 | 147/198 | 304/341 | 142/283 (50 %) |
| texture, >= 6400 | 839 | 147/205 | 691/800 | 399/657 (61 %) |
| stored tiles min 1-9 | 42 | 15/21 | 36/39 | 14/35 (40 %) |
| stored tiles min >= 50 | 525 | 441/492 | 404/450 | 359/465 (77 %) |

- Edge Steepness is weakest exactly where an edge reading should help most: few tiles, and edge-rich content at high ISO.
- Box size cannot be split on the pair sets: every pair crop is 480 px. The small-box test is the eye boxes (128-312 px, section 4). On
  those, Spectral Cutoff is missing on 6 of 29 boxes (<= 192 px) and on diag 2192-2195.

Frame level (|u_es - u_X| >= 1 octave), u_geo:
- Against the cutoff, es is closer to the geometry on 65 of 194 disagreeing frames. At >= 6400, es reads sharper on 111 of 143 of them and
  is right on 33.
- Against Box Edges: es is right on 18 of 40.
- Error of the u reading on far frames (u_t >= 2.5) at >= 25600: es median -1.33, rms 2.17 (145 frames); Box Edges -0.43 / 0.90 (36);
  cutoff -0.52 / 1.29 (149).

Card / u_geo sharp v soft AUC of u per ISO band (stack bootstrap):

| reading | card 800-6400 | card 12800 | card 25600 | card 51200 | u_geo < 6400 | u_geo 6400-12800 | u_geo >= 25600 |
|---|---|---|---|---|---|---|---|
| Box Edges | 1.00 (coverage 96/305) | 1.00 (27/141) | 1.00 (24/121) | 0.91 (14/110) | 1.00 / 0.99 | 1.00 (24/73) | 0.89 (44/163) |
| Spectral Cutoff | 0.95-1.00 | 0.97 | 0.93 | 0.91 | 0.82 / 0.93 | 1.00 | 0.97 |
| Edge Steepness | 0.98-1.00 (133/305) | 0.71 [0.33, 0.98] | 0.36 [0.10, 0.70] | 0.72 * | 1.00 / 0.99 | 0.77 [0.46, 1.00] | 0.48 [0.24, 0.74] |

\* At 51200 the own fit has a negative slope, so it maps "reads sharper" to "is blurrier". The 0.72 is the inverted reading (raw es_n50
AUC 0.26, as found earlier this session), right for the wrong reason.

Why it collapses (inferred, not measured directly):
- es_n50 is the median of the noise-subtracted per-tile steepness on the Box Shrink grey (an rb_* reading).
- At high noise, the tiles that qualify on a defocused frame are shrink-residue noise texture. Their steepness does not depend on the
  blur, and the noise subtraction leaves a residue that grows with noise.
- Box Edges keeps reading because its q75 tile still needs real contrast. Where no tile has it, Box Edges gives no reading instead of a
  wrong one.
- Consistent with the Box Shrink study (5bi): es_n50 rises more on defocused than on in-focus frames (a noise credit).

## 4. Eyes

### Eye boxes

26 owner-graded camera AF boxes at ISO 3200-12800, 128-312 px. Two-pass Box Edges arm; the stored arm gives the same picture.
- Single readings: no caps.
- Arms: v3 caps.
- Owner grades: sharp = 0, slight = Probably sharp = 1.

| reading / arm | read | exact | within one level | owner-sharp read Soft / Very soft | median e = u - u_lim, owner-sharp | AUC sharp v slight [boot CI] |
|---|---|---|---|---|---|---|
| Box Edges | 23/26 | 2 | 5 (22 %) | 10 of 13 read | +2.32 | 0.73 [0.47, 0.93] |
| Spectral Cutoff | 20/26 | 0 | 1 (5 %) | 12 of 13 read | +2.97 | 0.58 [0.32, 0.84] |
| Edge Steepness | 26/26 | 3 | 6 (23 %) | 12 of 15 | +2.69 | 0.62 [0.36, 0.84] |
| A0 (v3) | 26/26 | 0 | 4 (15 %) | 12 of 15 | +2.62 | 0.66 [0.41, 0.89] |
| A2 (+ es) | 26/26 | 3 | 5 (19 %) | 12 of 15 | +2.69 | 0.68 [0.44, 0.90] |
| merged25 main (eye-box note, same frames) | 26 | 18 | 26 (100 %) | 0 of 15 | - | - |

- Every RAW reading, Edge Steepness included, puts owner-sharp eye boxes 2.3 to 3 octaves above the limit. This is the content floor of the
  v3 note, not a property of one reading.
- Edge Steepness gives a reading on every box. On boxes with no Box Edges tile (0630, 0759, 1777) or no cutoff (six boxes) it is the
  second voice, but it reads them very soft too.
- On three boxes es_n50 sits past its ceiling (x_es >= 3.70, es_n50 ~0.06): 0044 and 1018 (owner-sharp, ISO 6400) and 0237 (slight,
  motion). On the other owner-sharp boxes x_es is 2.6-3.6.

### Diag cases

Two-pass, AF box. S per reading alone (no caps) / arms (with caps).

| check | Box Edges | Cutoff | Edge Steepness | A0 | A1 | A2 | A3 | A4 |
|---|---|---|---|---|---|---|---|---|
| Case 2: 0609 > 0608, both Sharp | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL |
| Case 3: 0805 Soft | PASS | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| Case 4: 1262 > 1261, 1262 not Soft | PASS | FAIL | PASS | FAIL | FAIL | PASS | FAIL | FAIL |
| Case 5: 1343 Sharp | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL |
| Case 6: 1969 > 1966, both Sharp | FAIL | FAIL | PASS | FAIL | FAIL | PASS | FAIL | PASS |
| Case 7: 2193, 2191 Sharp | FAIL | n/a (no cutoff on 2193) | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL |
| Case 8: 0031, 0032 Sharp | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL |

S (Box Edges / cutoff / es / A0 / A2):
- 0608 28/23/48/25/31; 0609 29/36/53/33/39; 0805 9/4/12/6/7.
- 1261 44/21/72/31/41; 1262 57/23/81/37/51; 1343 19/12/33/15/18.
- 1966 50/76/77/68/81; 1969 70/75/93/83/100.
- 2191 65/57/27/65/67; 2193 40/-/13/40/39.
- 0031 16/9/7/12/11; 0032 32/9/16/17/17.

Reading of this:
- Edge Steepness reads most diag eyes sharper than the other two (0608, 0609, 1261, 1262, 1343, 1966, 1969), but not all (2191, 2193, 0031).
- Adding it moves the v3 level to pass Cases 4 and 6. The kill rule (any diag case failing) still fires on 2, 5, 7, 8.
- The diag frames are acceptance checks: the A2 pass on 4 and 6 is not evidence for building it in, because the same arm is flat or worse
  on the pairs.

## 5. Conditional gain (paired against A0 = Box Edges + Spectral Cutoff; held out)

Owner pairs: S ranking with noise-limited pairs as ties (0.5). Scene bootstrap; burst bootstrap given for A2 as a check.

| set | band | pairs | S A0 | A2 - A0 | A3 - A0 | A1 - A0 | A4 - A0 | u A2 - A0 | A2 - A0 burst CI |
|---|---|---|---|---|---|---|---|---|---|
| all | < 1600 | 125 | 88.8 [84.9, 93.8] | -2.0 [-4.4, +0.0] | +0.0 | -0.8 [-3.3, +1.1] | -0.8 [-2.0, +0.0] | +1.6 [+0.0, +3.5] | -2.0 [-4.8, +0.0] |
| all | 1600-5000 | 165 | 93.0 [88.8, 96.8] | -0.3 [-1.4, +0.0] | +0.0 | +0.0 [-1.6, +2.0] | +0.0 | +0.0 | -0.3 [-1.2, +0.0] |
| all | 6400-12800 | 593 | 84.2 [78.0, 89.6] | +0.5 [+0.0, +1.3] | +0.2 [-0.4, +0.7] | +0.0 [-0.6, +1.0] | +0.0 | +0.5 [+0.0, +1.2] | +0.5 [-0.3, +1.5] |
| all | >= 25600 | 595 | 75.7 [71.4, 83.4] | -0.5 [-1.3, +0.0] | -0.3 [-0.9, +0.0] | +0.0 | +0.0 | -0.7 [-1.6, +0.3] | -0.5 [-1.3, +0.0] |
| all | all | 1478 | 82.2 [78.3, 88.3] | -0.2 [-0.7, +0.2] | -0.1 [-0.3, +0.2] | -0.1 [-0.5, +0.5] | -0.1 [-0.2, +0.0] | +0.1 [-0.3, +0.7] | -0.2 [-0.8, +0.3] |
| H | all | 1108 | 79.7 | +0.0 [-0.4, +0.6] | -0.1 | +0.0 | +0.0 | -0.1 | +0.0 [-0.6, +0.6] |
| C | all | 323 | 88.4 | -0.8 [-2.4, +0.0] | +0.0 | -0.2 | -0.3 | +0.6 | -0.8 [-2.1, +0.0] |
| P | all | 47 | 97.9 | -1.1 [-4.2, +0.0] | +0.0 | -1.1 | +0.0 | +0.0 | -1.1 [-3.5, +0.0] |

The per-set by band rows are in `analysis.md`.

Inside the regimes (owner pairs, S A2 - A0 / A3 - A0):

| regime | pairs | A2 - A0 | A3 - A0 |
|---|---|---|---|
| Box Edges missing, 6400-12800 | 316 | +0.6 [+0.0, +1.2] | +0.3 [-0.8, +1.2] |
| Box Edges missing, >= 25600 | 443 | -0.5 [-1.4, +0.0] | -0.5 [-1.4, +0.0] |
| cutoff pinned in both, < 6400 | 58 | -1.7 [-3.6, +0.0] | +0.0 (A4 -1.7) |
| tiles 1-9 | 42 | +0.0 | -2.4 [-9.3, +0.0] |
| edge-rich, >= 6400 | 349 | +0.9 [+0.0, +1.3] | +0.3 [+0.0, +0.6] |
| texture, >= 6400 | 839 | -0.4 [-1.2, +0.4] | -0.2 [-0.8, +0.3] |

The largest cell (edge-rich at >= 6400, +0.9) is under one point. With five arms and twelve cells it is noise-sized.

Card / u_geo AUC of S (held out):
- card all 0.978 (A0) v 0.979 (A2) v 0.978 (A3); card 51200 0.861 v 0.884 v 0.880.
- u_geo all 0.977 v 0.978 v 0.976; u_geo >= 25600 0.909 v 0.897 v 0.898.
- Within-1: card 0.93 v 0.95 v 0.95; u_geo 0.83 v 0.81 v 0.83.

### Ground Truth Fusion Order Stability

Owner pairs H, C, P, S ranking, ties 0.5. Baseline merged27 S recomputed at main as in the v3 note; first check on stored readings, not
the two-pass build.

| Adjustment Step | All Pairs Agreement | All Pairs Flips vs Baseline | Top-5 Pairs Agreement | Top-5 Flips vs Baseline |
| :--- | :--- | :--- | :--- | :--- |
| Baseline Fusion (merged27 S) | 1008/1478 (68.20%) | 0 (0.00%) | 276/348 (79.31%) | 0 (0.00%) |
| A0 v3 Box Edges + cutoff | 1214.5/1478 (82.17%) | 278 (18.81%) (+231, -47) | 295.5/348 (84.91%) | 26 (7.47%) (+21, -5) |
| A1 + es gated at sn_ref 4 | 1213.5/1478 (82.10%) | 279 (18.88%) (+231, -48) | 294.5/348 (84.63%) | 27 (7.76%) (+21, -6) |
| A2 + es own fit | 1211.5/1478 (81.97%) | 277 (18.74%) (+230, -47) | 293.5/348 (84.34%) | 26 (7.47%) (+21, -5) |
| A3 + es when Box Edges missing | 1213.5/1478 (82.10%) | 279 (18.88%) (+231, -48) | 295.5/348 (84.91%) | 26 (7.47%) (+21, -5) |
| A4 + es when cutoff pinned | 1213.5/1478 (82.10%) | 278 (18.81%) (+231, -47) | 294.5/348 (84.63%) | 26 (7.47%) (+21, -5) |

Flips against A0 directly:
- A1: 11 (+5 / -6), top-5 1 (-1).
- A2: 17 (+8 / -9), top-5 4 (+2 / -2).
- A3: 11 (+5 / -6), top-5 0.
- A4: 0 (only ties move), top-5 0.

## 6. Recommendation on its role

- **Not a level input.**
  - Below 6400 it says what Box Edges says.
  - At 6400 and above it is biased sharp on defocused frames, by up to 2 octaves at 51200, and its blur response goes to zero, then
    negative.
  - On the eye boxes it reads owner-sharp eyes as soft like the others.
- **Not a rank input.** Adding it to v3 changes pair agreement by -0.2 [-0.7, +0.2] overall and by -2.0 [-4.4, +0.0] below 1600. When it
  disagrees with the other two at high ISO it is wrong more than 9 times in 10.
- **Not a regime-gated input.**
  - The safe regime (ISO < 6400, sn_ref < ~4) is where Box Edges reads and agrees with it. Box Edges is missing on 7 owner pairs below
    6400, and Edge Steepness is missing on those frames too.
  - The regime where Box Edges is missing (>= 6400) is where Edge Steepness is worst.
  - The only cell where it alone carries information (no other reading voting) is 21 owner pairs.
- **Advisory.** Show it in the Details as the edge-spread reading, labelled as reliable at low noise (sn_ref below about 4; ISO 6400 is
  sn_ref 4.2 on the R5 Mark II).
- **Open, for the content-floor study.** Edge Steepness reads diag eyes 1-2 levels higher than Box Edges on 7 of the 11 owner-sharp diag eye
  frames, and lower on the other 4. Whether that is
  a content-floor signal (a median over tiles is less dependent on the best-tile contrast than q75) is a hypothesis to test on new owner
  grades (card2 / eye grades held out), never on the diag frames.
- Kill criterion for any future level use: on held-out owner eye grades, Edge Steepness alone must reach >= 80 % within one level. Today it
  reaches 23 %.

## 7. What is checked, derived, cited, guessed

- Checked numerically:
  - Every table, from the stored readings (pairs) and the two-pass readings (card, u_geo, eyes, diag).
  - The re-measurement parity (0 difference).
  - The eye AUC bootstrap.
  - The script output is reproducible: two runs, identical.
- Fitted (u_geo, LOSO): the Edge Steepness forward model with the noise interaction.
- Derived / inferred: the collapse mechanism (Box Shrink residue texture in the qualifying tiles, noise-subtraction residue). It fits the
  forward slope and 5bi; not measured tile by tile.
- Limits:
  - Pairs use stored Box Edges, not two-pass.
  - The u_geo stacks derive from H and C picks (LOSO softens the overlap).
  - Card is an agent reference.
  - Eye grades are 26 frames (wide CIs).
  - Box size could not be split on the pair sets (all 480 px).

## 8. Proposed KNOWLEDGE entry (for the eagle owning KNOWLEDGE.md)

```
## 5ca. Edge Steepness role: disagreements, eyes, conditional gain (eagle 2026-10-25; `notes/eagle/2026-10-25-edge-steepness-role.md`,
protos `2026-10-25-es-role.py`, `2026-10-25-es-role-collect.py`, scripts/output `<magpie-data>/eagle-es-role/`)

Labels: pairs H/C/P **human** (1478); u_geo **human-derived** (42 stacks, 447 fr); card = Burst Octaves **agent reference** (44 stacks);
eye boxes **human** (26 graded, 15 sharp / 11 slight); diag **human** (acceptance). Eye + diag re-measured at 9f7478a, parity 0 vs frames2.
- es own forward fit (u_geo Tobit, x = a + (b + d p) u + c p): slope 0.42 (p 0), 0.19 (ISO 6400), ~0 (12800-25600), -0.17 (51200):
  inverted at 51200 (raw es_n50 card AUC 0.26).
- Owner pairs, accuracy where it votes: < 1600 95 % (Box Edges 96), 1600-5000 94 (94), 6400-12800 59 (be 71, cut 86), >= 25600 56 (77, 88).
  u_geo 6400-12800 34 % (backwards). es alone vs be+cut: right 4/80 owner, 0/99 u_geo, 10/179 card. Box Edges missing, es v cutoff: es right
  30/238 owner, 39/743 u_geo, 35/521 card. Below 6400, be-v-cut splits: es sides with be, be right 11/13. Only cell where es alone votes:
  owner 12/21, card 80/106. Few tiles (1-9) es 40 %; edge-rich >= 6400 es 50 %.
- Conditional gain on v3 (be + cut): owner pairs -0.2 [-0.7, +0.2] (own fit, every frame), -0.1 [-0.3, +0.2] (only when be missing),
  < 1600 -2.0 [-4.4, +0.0]; card AUC 0.976 v 0.976; u_geo 0.993 v 0.991; 17 flips (+8/-9), top-5 4.
- Eye boxes: es alone within-1 6/26 (be 5/23, cut 1/20, v3 4/26; merged25 main 26/26); owner-sharp read soft 12/15; AUC sharp v slight 0.62
  [0.36, 0.84] (be 0.73). Diag: es alone passes Cases 3, 4, 6; + es (A2) passes 3, 4, 6 vs v3 only 3; 2, 5, 7, 8 fail in every arm.
- Verdict: advisory (low-noise edge reading). Not a level / rank / regime-gated input. Open: is the median-tile reading a content-floor signal
  for eye boxes? Test on new held-out owner grades only.
```
