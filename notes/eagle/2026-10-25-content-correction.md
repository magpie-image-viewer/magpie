# Level v3, option (b): the eye-box / card-peak over-read and a content correction (eagle, 2026-10-25)

## Decision sheet for the owner (rounds 2-3, 2026-10-25)

The best candidate, **C4**, passes two of the three acceptance sets and fails one diag case. No level ships without you.

What C4 does, in plain words:
1. **It fixes a v3 bug.** Below about ISO 1600, v3 reads edges from the camera JPEG, which the camera sharpens; it treated that as a
   constant. So every RAW frame read about 0.6 octave too soft near focus.
2. **It allows for low-detail subjects.** Skin, or a soft card scene, has little fine texture even when in focus. The cutoff reading
   is now compared with how much texture the frame has, measured on the frame itself.
3. **It lets the sharpest verified edge set the level.** RAW Edge Width measures the sharpest edge both green channels see (an eyelash,
   a lid edge). If it says sharp, the level can be sharp even when the textured parts look soft.
4. **It treats smear as smear.** A frame where the smear detector fires is held between Soft and Probably sharp. The smear caps it,
   and the smear-widened edges cannot push it below Soft.
5. **It does not guess on tiny noisy boxes.** A frame with no detectable fine detail, no RAW Edge Width and no cutoff reading (a box
   under 192 px at high ISO) is "not measurable" instead of Very soft.
6. **It fixes the diffraction units.** The diffraction term now uses the same pixel scale as the rest of the level.
7. **The burst order keeps merged27's own order, computed from the frame alone (round 3).** That order is already one-shot except for how it fills a missing reading. v3's u_abs order is no better (87.3 % against 87.1 %) and flips 24 top-5 pairs.

| check (owner's labels) | v3 as is | C4 |
|---|---|---|
| eye boxes: within one level (rule >= 80 %) | 4/26 (15 %) | **21/26 (81 %)**, 4 not measurable counted as misses |
| eye boxes: owner-sharp read Very soft (rule 0) | 12/15 | **0/15** |
| eye-box rule | KILL | **PASS** |
| card peaks: in focus read Very soft (rule 0) / controls Soft+ (rule all) | 5/12 / 4/4 | **0/12 / 4/4: PASS** |
| diag cases 2-9 | Cases 3, 9 and the 2, 4, 6 orders pass; levels of 2, 5, 6, 7, 8 fail | **all pass except Case 8** (R52_0031 reads 53 = Probably sharp; you graded it sharp) |
| burst order on the owner pairs (1478) | the shipped merged27 order: 86.8 % (top 5: 89.1 %) | **keep merged27's order in its one-shot form (round 3)**: 87.1 %, 10 flips (+7, -3), 0 top-5 flips. v3's u1 order: 87.3 %, but 156 flips and 24 top-5 flips |

What each part costs (numbers against v3; "card" = the stack card, Burst Octaves reference):

| decision | what you get | what it costs |
|---|---|---|
| D1 JPEG fix (part 1) | RAW frames no longer read 0.6 oct too soft | nothing measurable (pairs -0.07 points, card AUC equal) |
| D2 texture allowance (part 2) | card peaks pass (5 -> 0 Very soft); 1018-type eyes | 32 of 633 deep-defocus card frames (mostly ISO 12800-51200) read Probably sharp instead of Soft or Very soft (v3: 0; measured with D3 off) |
| D3 sharpest edge sets the level (part 3) | eyes pass (12 -> 0 owner-sharp Very soft); diag 2, 5, 7 | a box with a sharp feature at another depth reads sharp: card ISO 800 AUC 1.000 -> 0.953; 11 more card soft frames (all ISOs) read Probably sharp, 43 of 633 in total with D2; N: 7 of your "slight" frames move up a level, N AUC 0.735 -> 0.688 |
| D4 smear held at Soft..Probably sharp (part 4) | 3 smeared eyes move from Very soft to Soft (within one of your "slight") | the smear detector also fires on 30 deep-defocus card frames, which move from Very soft to Soft; card AUC at ISO 6400 -1.3 points (C4 in total 0.998 -> 0.977) |
| D5 "not measurable" for tiny noisy boxes (part 5) | 2179 (your sharp, ISO 12800, 184 px) is not called Very soft | 4 eye boxes have no level; nothing changes on card, N or pairs. The rule was written after I saw 2179 fail: treat it as post hoc |
| D6 diffraction units (part 6) | stopped-down frames no longer read sharper than the lens can be | none seen (N levels move up 0.35 oct, closer to your N grades) |
| D7 burst order (round 3) | **keep merged27's order, computed one-shot** (its own Stage-A sum; a missing reading filled with a fixed value, not the burst median): 87.1 %, top-5 89.1 % | 10 pairs change against what ships, none in the top 5. The alternative, v3's u_abs order (your earlier pick), scores 87.3 % (no gain inside the CI) but flips 24 top-5 pairs. With your rule "noise-limited pairs are ties" every order loses about 4 points (m27-1 83.5 %, u1 82.7 %) |

Still open:
- Case 8 (0031) fails.
- The stack-card AUC loses more than 2 points at ISO 800 (D3) and ISO 6400 (D4). That trips the pre-registered cost rule.
- The fix that settles the content-versus-lens question is a portrait-like through-focus stack shot with the 70-200 at f/2.8.

Research note for magpie. No runtime change; uncommitted. Labels: owner pairs H, C, P (**human**, 1478); N near-miss grades (**human**,
134); eye-box grades (**human**, 26 with a subject: 15 sharp, 11 slight); stack-card peak grades (**human**, 12 in focus, 4 soft);
diag verdicts (**human**); u_geo stacks (**human-derived** geometry, 42 clean stacks); card stacks = Burst Octaves peak (**agent
reference, owner-endorsed**, not per-frame ratings). Scenes are agent-inferred. **The eye boxes, the card-peak grades and the diag
frames are acceptance checks only: no constant in this note was fitted, swept or nudged on them.** Every constant is fitted on the
u_geo stacks (leave one scene out) or label-free on the card ISO ladder, or derived.

Prototypes: `notes/eagle/proto/2026-10-25-cc-boxedges.py` (numpy replay of Box Edges with its internals exposed),
`notes/eagle/proto/2026-10-25-content-correction.py` (the corrections: source split, cutoff content-SNR term, one-sided content
likelihood, RAW Edge Width bound). Scripts and outputs: `<magpie-data>/eagle-content-correction/` (a_collect .. k_final; tables
`eval.md`, `eval_w.md`, `eval_j.md`, `eval_final.md`; `img/` holds 2.4 GB of grey crops and green planes, delete when done).

## 1. Answer

1. **Mechanism, three parts, measured.**
   - (a) **A v3 defect, not content: the Box Edges source mix.** Below sn_ref 1.70 Box Edges comes from the camera JPEG box, which is
     sharpened: near focus it reads 0.55 log2 steeper than the RAW grey of the same frame, far from focus about the same (fit:
     o_jpeg(u) = -0.66 + 0.38 u). v3 fitted one constant (-0.06), so on its own calibration stacks the RAW-path in-focus crops read
     **e_be +0.60** (18 crops) and the JPEG-path ones -0.10 (32). Every eye box, diag frame, card frame and N frame is RAW path.
   - (b) **Content, shared by both readings.** At the same (nominal) true blur, Box Edges alone and the cutoff alone agree on the
     over-read: e_be / e_cut = +1.60 / +1.92 (diag eyes), +2.16 / +2.97 (owner-sharp eye boxes), +1.08 / +1.10 (owner in-focus card
     peaks), against -0.02 / +0.12 on in-focus u_geo crops (d_decomp). Two estimators with different physics agree, so it is in the
     target, not in one estimator. **The cutoff part is fully explained by content SNR**: the crossing frequency moves with the
     coarse-band content-to-noise ratio c_zc at fixed blur (u_geo fit -1.52 log2 per decade, LOSO -1.63..-1.23; derived -1.0..-1.5
     for alpha 2.5, checked numerically -1.21); eyes sit 0.6-0.7 decade and card scenes 0.6 decade below u_geo, which predicts x_cut
     +0.97..+1.25 (eyes) and +0.92..+1.02 (card): about 2 octaves of u, the whole cutoff over-read. **The Box Edges part is NOT
     explained** by any content descriptor (section 3): the q75 tile, tile count, box size, range contamination, edge amplitude and
     spectral slope predict at most +0.1..+0.2 of the ~0.3-0.5 log2 gap.
   - (c) **Aperture calibration** (confounded with content, stated as a hypothesis): e falls with f-number across every human-labelled
     in-focus group: f/2.8 eyes +1.6..+2.6, f/4 + 1.4x card +1.0..+1.3, f/5.6 u_geo 0 (the only calibrated aperture), f/7.1 N -0.1..-0.2,
     f/10 -0.35..-0.46, f/14-16 -0.6..-0.7. Diffraction costs the readings less than its equal-disc Airy (a Gaussian-like core vs a
     disc: LSF peak ratio 1.25 = 0.33 log2 in steepness, derived), and wide-open aberrations are not in u_lim. No f/2.8 stack exists
     to separate this from content.
2. **RAW Edge Width (owner's question): genuine on most eyes, and the one reading without the eye content floor.** Section 4.
3. **Best candidate (A4r): level from min(u2, u_ew), order from u1.** u1 = v3 with the source split; u2 = u1 with the cutoff
   content-SNR term; u_ew = RAW Edge Width through its own u_geo forward line, gated z_f >= 3 (the blank-frame pin cannot enter).
   Card peaks **pass** (0/12 in focus Very soft or Soft, AUC 1.000). Diag **6 of 7** (Case 8 fails: 0031 S 48). Eye boxes from
   4/26 to **18/26 within one level**, owner-sharp read Soft or Very soft from 12/15 to **2/15** (not killed), but **1 owner-sharp
   Very soft** (2179) and 69 % < 80 %: **does not pass** the pre-registered accept rule. Pairs (order from u1) 82.75 % vs v3 83.09 %,
   5 flips (all worse), 1 top-5 flip.
4. **Kill criterion: fires.** No arm passes the eye-box rule and the diag levels. A4r also loses **7.0 points of card AUC at ISO 800**
   (0.930 vs 1.000; one depth scene, 3 stacks) and 7 points of N AUC (0.671 vs 0.742): a best-feature reading finds a sharp edge at
   another depth inside the box. Measurements needed instead: section 7.
5. **Adopt now, whatever the level decision: the source split (A1).** It is a defect fix: pairs 82.75 vs 83.09 (5 flips, 1 top-5),
   card AUC equal (0.978), N AUC +0.008, u_geo calibration of JPEG-path frames corrected, diag Case 6 now passes.

## 2. Problem

Quantity: the frame's blur u (log2 equal-disc diameter, sensor px) and e = u_abs - u_lim, S = 100 x 2^-max(0, e). Observation per
reading r: x_r = a_r + b_r u + d_r(Ln) + content_r + noise. v3 assumed content_r = 0 at the in-focus end (fitted on u_geo stacks of
printed / natural targets at f/5.6, 400 mm). The acceptance sets are portraits at f/2.8 (70-200), a card at f/4 with a 1.4x
extender, and frames graded in the plain view. Unknown per frame: content (edge layout, contrast, spectral slope); known: noise line,
aperture, pitch, the target's own cross spectrum.

## 3. Mechanism, numerically (c_mech, d_decomp, e_content)

Box Edges replayed in numpy on the exact RAW Box grey the library reads (hook on rawcrop.box_grey / cppbox.measure_u8): equal to the
library's rb_es_q75 to 0.000 log2 median (eyes 29/29, diag 50/50, N 134/134, pairs 941, card 305). Medians per group, RAW grey:

| group (label) | n | side px | tiles | x_be | x_own (own step) | RG/A | edge step A | x_max (best tile) | x_cut | c_zc | f/ |
|---|---|---|---|---|---|---|---|---|---|---|---|
| u_geo in focus D <= 1 (human-derived) | 50 | 480 | 104 | 1.94 | 1.46 | 1.29 | 69 | 1.71 | 2.00 (pinned) | 2.72 | 5.6 |
| card peaks (agent ref.) | 37 | 940 | 461 | 2.11 | 1.42 | 1.55 | 52 | 1.94 | 2.35 | 2.12 | 4 |
| card peaks owner in focus (human) | 10 | 940 | 521 | 2.10 | 1.00 | 1.97 | 38 | 1.94 | 2.05 | 2.05 | 4 |
| N sharp (human) | 96 | 816 | 427 | 1.99 | 1.01 | 1.86 | 62 | 1.60 | 2.04 | 2.47 | 10 |
| eye boxes owner-sharp (human) | 15 | 206 | 16 | 2.46 | 1.66 | 1.81 | 35 | 2.37 | 2.97 | 1.99 | 2.8 |
| diag owner-sharp eyes (human) | 13 | 212 | 17 | 2.24 | 1.39 | 1.61 | 44 | 2.06 | 2.47 | 2.09 | 2.8 |

The brief's candidates:
- **Tile quantile (q75 vs best tile / top-k): not it.** The best tile shifts u_geo by -0.23 and the eyes by only -0.09 (diag -0.18):
  eye boxes have 9-17 heavily overlapping tiles that all cover the same pixels, so the best tile is the q75 tile. Refitted, the gap
  widens.
- **Tile count and box size: not it.** 5bm's co-focal stack sub-windows (10,699): fa_tile75 slope ~0 per doubling of side.
- **Edge contrast / range contamination: real, small.** Box Edges = |grad Y| / RG with RG the range over 22 x 22 px. A stronger feature
  than the edge inside that window (a catchlight beside the iris, lashes beside the lid) inflates RG. Synthetic (proto): an isolated
  blurred step reads RG/A 1.02; with a bright dot 6 px away 1.99 and the reading drops by x 0.62 (+0.69 log2, about +1.8 octaves of u).
  Real targets: RG/A 1.6-2.0 on eyes, card and N vs 1.29 on u_geo; but at fixed blur on u_geo the slope is only +0.24 log2 per log2
  RG/A (LOSO +0.21..+0.28), predicting +0.08..+0.14 for the eyes. The own-step steepness (x_own) is not usable as a fix: on lines and
  ridges the step is ~0 and it explodes (card-own 1.00 -> 0.00 as the step distance grows from 4 to 8 px).
- **Content spectrum slope for the cutoff: yes, through the content SNR.** Model x_cut = a + b u + g c_zc on unpinned u_geo rows near
  focus (33): g -1.52, residual sd 0.46 -> 0.32 (LOSO), the noise term falls from +0.53 to +0.12 (c_zc is noise-referenced, so it also
  carries the noise and exposure effect the ladder drift approximated). The low-band exponent alpha predicts the wrong sign for eyes.
- **Support / edge type: RAW Edge Width** (section 4) reads the eyes at the u_geo floor; Box Edges, a tile median of steepness relative
  to a 22 px range, does not.

Card peaks: v3 reads 5 of the 12 owner in-focus peaks Very soft, including ISO 1600 and 3200 (R52_2954, R52_3815): cutoff (scene S0
content SNR) and the source split explain them (A2: 0/12 Soft).

## 4. RAW Edge Width on eyes (owner's question, answered explicitly)

1. **Pinned or genuine?** Owner-sharp eye boxes (15): pinned at the 0.40 px floor on 5 (0306, 0307, 0529, 0630, 0698; 0759 at
   0.415), genuine 0.51-1.56 px on 9 (0044 0.51, 2023 0.76, 1159 0.84, 2139 0.93, 0580 1.21, 1018 1.32, 0964 1.32, 2179 1.40, 0566
   1.56). Owner-slight (11): 0567 and 0700 at the floor, 0882 1.13, 0272 2.62, 0954 3.45 / 2158 2.17 on the graded box (1.18 / 0.40 on
   the camera AF box), motion-tagged 1.97-3.39. Diag owner-sharp: 0608 / 0609 pinned (0491 0.40 with se 0.83), the rest genuine:
   1969 0.92, 2191 0.95, 0032 0.97, 1966 1.05, 1343 1.16, 0348 1.25, 2193 1.25, 0031 1.45, 1262 1.75, 1145 1.87; 1261 (owner softer)
   2.47; 0805 (owner soft) 1.37 but its fine band is not detected (z_f 2.2), so the gate withholds it. **Every pinned owner-sharp eye has z_f >= 10**
   (tdf >= 1.0; pinned slights >= 4.9): these are not the blank-frame artefact of 5bx (that pin needs z_f < 3); the pin is still a censored value ("at or
   below 0.40"), not a width.
2. **Units and placement.** ew_s is the sd of a fitted edge profile on the green planes, not the PSF sd: in-focus u_geo crops read
   1.33 px (4 x 1.33 = 5.3 px "disc") against D_lim 1.22 px, so the raw value cannot be compared with u_lim (merged27 did, which was
   its ~2-octave leniency). Through its own u_geo forward line (x_ew = log2 ew_s = 0.067 + 0.46 u, sd 0.63, floor censored; Tobit, 216
   rows): in-focus floors are u_geo 1.33 px, N sharp 1.08, **owner-sharp eyes ~1.2 (genuine median)**, diag eyes 1.15, card peaks 1.83
   (q10-q90 1.29-2.33). Owner-sharp eyes therefore read e -0.9..+0.9 by RAW Edge Width, against +1.6..+2.6 by Box Edges and the cutoff.
3. **As a gated level-only input: yes, with one caveat.** Gated z_f >= 3 and used as the sharp-side bound (min) of the level, with no
   rank use (A3r / A4r): eyes 18/26 within one, card peaks pass, diag 6/7, pairs untouched. Caveat: it is a best-feature reading, so
   any sharp shared edge in the target bounds the level: on the card's ISO-800 depth scene 13 of 103 gated soft frames (4-6 steps past
   the peak) read Sharp from a feature at another depth (card AUC at ISO 800 1.000 -> 0.930). It needs the subject ROI to be the eye
   or the head, not a box with background. In a product of likelihoods (W2, W4) it is outvoted (sd 0.63) and changes little.

## 5. Corrections tested (all constants from u_geo / ladder; acceptance sets untouched)

| arm | level u / burst order u | what it adds |
|---|---|---|
| A0 | u0 / u0 | v3 as is (reproduced: card AUC 0.978, pairs on S 82.37 % vs 82.17 % in the v3 note) |
| A1 | u1 / u1 | Box Edges JPEG offset o0 + o1 u (source split) |
| A2 | u2 / u2 | A1 + cutoff g (c_zc - 2.5), cutoff ladder drift dropped (V2d: drift kept, refitted on the residual) |
| A2r | u2 / u1 | content SNR in the level only |
| A3r | min(u1, u_ew) / u1 | RAW Edge Width as the sharp-side bound |
| A4r | min(u2, u_ew) / u1 | both |
| W3 / W4 | EMG / EMG + ew | one-sided content excess as a likelihood (x = mu + c + eps, c ~ Exp): fitted lambda 5.7 (Box Edges), 3.4 (cutoff): the stacks carry almost no one-sided spread, so the eyes stay where v3 put them (eye rule KILL) |
| A4c | A4r + content-aware Level Evidence (no fine band and an in-focus frame of this content would show none -> not measurable) | my quick z_f_exp over-flags: 0805 and 3 card controls become "not measurable", pairs -9.8 (ties); rejected as implemented |

Burst order is scored on u_abs (owner decision), noise-limited = tie. Order Stability on u_abs ranking (1,478 pairs):

| Adjustment Step | All Pairs Agreement | All Pairs Flips vs Baseline (merged27 S) | Top-5 Pairs Agreement | Top-5 Flips vs Baseline (merged27 S) | Flips vs v3 (A0) | Top-5 flips vs v3 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| Baseline merged27 S | 1008/1478 (68.20%) | 0 | 276/348 (79.31%) | 0 | 282 (+47, -235) | 28 |
| A0 v3 as is | 1228/1478 (83.09%) | 282 (19.08%) (+235, -47) | 305/348 (87.64%) | 28 (8.05%) (+22, -6) | 0 | 0 |
| A1 source split | 1223/1478 (82.75%) | 285 (19.28%) (+234, -51) | 304/348 (87.36%) | 29 (8.33%) (+22, -7) | 5 (0.34%) (+0, -5) | 1 (+0, -1) |
| A2 + content SNR | 1165/1478 (78.82%) | 279 (18.88%) (+202, -77) | 298/348 (85.63%) | 27 (7.76%) (+18, -9) | 103 (6.97%) (+20, -83) | 15 (+4, -11) |
| A2r / A3r / A4r (order from u1) | 1223/1478 (82.75%) | 285 (19.28%) (+234, -51) | 304/348 (87.36%) | 29 (8.33%) (+22, -7) | 5 (0.34%) (+0, -5) | 1 (+0, -1) |

On S ranking instead (the v3 note's table; eval_j.md): A0 82.37 %, A1 82.37 % (5 flips vs A1-as-baseline 0), A2 78.35 %, A3 (min, S
order) 79.63 %, W2 82.00 %.

Pair agreement by band (u_abs order; scene CI): A0 <1600 92.0, 1600-5000 93.3, 6400-12800 85.0, >=25600 76.5; A1/A4r 91.2 / 92.7 /
84.5 / 76.5 (differences -0.8 / -0.6 / -0.5 / 0.0, within 2 points); A2 91.2 / 90.9 / 78.8 / 72.9 (6400-12800 -6.2 [-9.2, -3.5]: the
content SNR term costs order when it ranks, because the coarse band itself falls with heavy blur and noise in the H stacks).

Other sets (card and u_geo held out as in v3; N, eyes, card peaks, diag never fitted):

| arm | card AUC S [CI] | card AUC by ISO 800 / 1600 / 3200 / 6400 / 12800 / 25600 / 51200 | card within-1 | u_geo AUC S | N AUC sharp v rest | N graded pairs | eye boxes within one / sharp read Soft+ / sharp Very soft (rule) | card peaks in focus Very soft / Soft+ (AUC) | diag cases passed |
|---|---|---|---|---|---|---|---|---|---|
| A0 v3 | 0.978 [0.96, 0.99] | 1.000 / 0.997 / 1.000 / 0.996 / 0.987 / 0.962 / 0.861 | 0.93 | 0.977 | 0.742 | 72.8 % | 4/26, 12/15, 12 (KILL) | 5/12, 6/12 (0.938) | 1 (Case 3) |
| A1 | 0.978 | 1.000 / 0.997 / 1.000 / 0.996 / 0.988 / 0.962 / 0.866 | 0.93 | 0.976 | 0.750 | 72.6 % | 4/26, 12/15, 12 (KILL) | 5/12, 5/12 (0.958) | 2 (3, 6) |
| A2 | 0.981 | 1.000 / 0.986 / 0.996 / 0.992 / 0.987 / 0.966 / 0.957 | 0.86 | 0.983 | 0.679 | 69.3 % | 10/26, 10/15, 5 (KILL) | 0/12, 0/12 (1.000) | 3 (3, 4, 6) |
| A2r | 0.981 | as A2 | 0.93 | 0.983 | 0.679 | 69.3 % | 10/26, 10/15, 5 (KILL) | 0/12, 0/12 (1.000) | 3 (3, 4, 6) |
| A3r | 0.967 | 0.907 / 1.000 / 0.930 / 0.980 / 0.981 / 0.988 / 0.861 | 0.93 | 0.976 | 0.694 | 69.3 % | 16/26, 2/15, 2 (neither) | 0/12, 3/12 (1.000) | 5 (2, 3, 5, 6, 7) |
| **A4r** | 0.969 [0.95, 0.98] | **0.930** / 0.986 / 0.987 / 0.983 / 0.983 / 0.964 / 0.905 | 0.93 | 0.977 | **0.671** | 67.5 % | **18/26, 2/15, 1 (neither)** | **0/12, 0/12 (1.000)** | **6 (2-7)** |

Diag orders are judged on the burst-order estimator (S saturates at 100); the level on S. A4r per case: 0608 / 0609 100 / 100 (order
0609 first by u1), 0805 14, 1262 94 > 1261 88 by rank and 1262 not Soft, 1343 76, 1969 100 / 1966 100, 2193 85 / 2191 100, **0031 48**
/ 0032 100. In-sample vs held out: every pair, N, eye, card-peak and diag number is held out of every fit; u_geo numbers are LOSO;
card stacks are held out except the label-free ladder drift (refitted without the evaluated scene). The pair crops' u_geo labels derive
from H and C picks (LOSO by scene softens, does not remove, that overlap); pair readings are the stored Box Edges of the v3 first check
(two-pass only on card, u_geo, diag, eye boxes).

Eye-box misses of A4r (8): 5 motion-tagged owner-slight frames read Very soft (0237 10, 0273 23, 1702 9, 1703 7, 1777 28; the smear
question, not content); 0954 and 2158 (graded box differs from the camera AF box; on the graded box RAW Edge Width reads 3.45 / 2.17
px with an undetected fine band); 2179 (owner-sharp, ISO 12800, 184 px: fine band undetected, z_f 2.4, no cutoff under 192 px, Box
Edges only: S 14). Without the motion-tagged frames: 18/21 (86 %), still one owner-sharp Very soft.

## 6. Proposed correction (for the decision; not ready to ship)

1. **Source split** (ship with v3 when v3 ships): Box Edges forward mean + J (o0 + o1 u), J = 1 for the JPEG box; o0 -0.66, o1 +0.38
   (u_geo Tobit, 271 rows). MODEL_V bump only.
2. **Cutoff content-SNR term, level only**: mu_cut + g (c_zc - 2.5), g -1.52 fitted on u_geo; c_zc = log10 of the coarse-band
   (< 0.03 cycles per sensor px) G1 x G2 detection z of the target's own cross spectrum (already computed: raw_cx S and V). Replaces
   the cutoff's ladder drift (c_zc is noise- and exposure-referenced; the 2706 underexposure case is the same physics). Not in the
   order: it costs 6 points of pairs at ISO 6400-12800 when it ranks.
3. **RAW Edge Width bound, level only**: u_level = min(u2, u_ew) when z_f >= 3, u_ew from its u_geo forward line; requires a target
   that is the subject (eye / head ROI), because it reads the sharpest shared edge anywhere in the target.
4. Burst order stays u1 (v3 + source split). S and the order can then disagree inside a burst only where S is saturated or where
   RAW Edge Width binds.

For each method: predicted wins = soft-content in-focus targets (skin, soft card scenes; RAW Edge Width: eyes with lashes or a lid
edge); losses = targets that contain a sharp feature at another depth (RAW Edge Width), heavy defocus at high noise where the coarse band
itself falls (content SNR term, hence level only). Kill criteria as the brief: >= 1/3 owner-sharp eyes Soft or Very soft, any
owner-sharp eye or in-focus card peak Very soft, any diag case failing, > 2 points loss of card AUC or pair agreement in any band below
25600. A4r fails two of them (eye accept rule, card AUC at ISO 800).

## 7. What measurement would settle it

1. **A through-focus stack of a portrait-like low-contrast target with the 70-200 at f/2.8** (and f/4 with the 1.4x), focus steps
   logged, 3-4 ISOs. It gives (a) the readings' in-focus floor on the acceptance content type, fitted instead of extrapolated, and (b)
   the aperture term of u_lim at wide apertures (wide-open aberrations, the diffraction mapping), which the f/5.6-only u_geo set cannot.
   This is the one measurement that can tell content from lens from owner tolerance.
2. **Owner grades of the eye-box set's neighbours** (`testsets/card-eyebox-bursts-2026-10-21`) on the camera AF box, so the graded box
   and the measured box are the same (two of 26 differ today).
3. **A calibrated expected-fine-band estimator** (5by stage 2): which small high-ISO boxes (2179) are "not measurable" rather than soft.
   My quick version (Gaussian system sd 0.8 px, alpha_max 3.5) over-flags; it needs the u_geo in-focus crops to calibrate sd and alpha.
4. The levelcheck harness (`sparrow-levelcheck`, not merged when this ran) should replace my scorers for the three acceptance sets.

## 8. Decisions needed

1. Adopt the source split with v3 (recommended: a defect fix, neutral on pairs and card).
2. Accept a rank / level split (order from u1, level from min(u2, u_ew))? It is the only form in this study that moves eyes and card
   peaks without costing pairs.
3. Accept RAW Edge Width's best-feature meaning for the level, with the eye / head ROI as the target (Subject mode), knowing it reads
   a box with a sharp background feature as sharp (card ISO 800: AUC -7 points; N owner-soft 4 frames read Sharp / Probably sharp)?
4. Motion-tagged owner-slight eyes read Very soft under every arm: is "smeared at most Probably sharp, never below Soft" (owner 2026-10-25)
   meant as a floor too? That is a smear-rule decision, not a content one.
5. Shoot the stack of section 7.1 before any level ships.

## 9. Derived, checked, cited, guessed

- Checked numerically: the numpy Box Edges replay = library (0.000 log2 median, all sets); the range-contamination synthetic (dot at 6
  px: x 0.62); the cutoff crossing vs content amplitude (numerical slope -1.21, closed form -0.9..-1.5); EMG CDF / pdf vs Monte Carlo
  (CDF to 0.0003, pdf to 0.02 of 0.84); v3 reproduced by A0 (card AUC 0.978; pairs 82.37 vs 82.17 % on S, the 0.2 points not traced).
- Derived: the source-split mechanism (unsharp masking adds a fixed-radius overshoot); the content-SNR slope; the Gaussian vs disc LSF
  peak ratio 1.25; why the own-step steepness fails on lines.
- Fitted (u_geo, LOSO): o0, o1, g, the RAW Edge Width line, EMG lambdas. Label-free: ladder drifts.
- Guessed / unverified: the aperture term (confounded with content); whether the pinned eyes are genuinely below 0.40 px; the expected
  fine-band constants.

## 10. Round 2 (2026-10-25, owner away): pre-registered rules, written before any round-2 run

Starting point A4r (level min(u2, u_ew), burst order u1). All constants refitted on the **stored** Box Edges arm (what the runtime and
the levelcheck harness read), u_geo stacks only (LOSO), card ladder label-free. Acceptance sets: levelcheck (eye, card peaks, diag, N);
card stacks / u_geo / pairs: my scripts on the same runtime readings (current main). Nothing is tuned on eyes, card peaks, diag or N.

- **R1 Not measurable.** A frame whose fine band is undetected (z_f = 10^tdf < 3) has no gated edge reading (RAW Edge Width needs
  z_f >= 3). It is **not measurable** (unrated in the level, a tie in pairs) unless its own coarse band says an in-focus version would
  have shown the fine band: z_f_exp = T_ref (S_c / nb_c) nb_f / sd_f >= 3, from the Empty Target bands of the frame (coarse < 0.03,
  fine 0.08-0.25 cycles per green-plane px; sd_f the noise-only sd of the fine sum from the frame's own noise line). T_ref = the 5th
  percentile over the u_geo in-focus crops (D <= 1 px) of their fine/coarse per-bin power ratio (an in-focus frame of the smoothest
  stack content). Applies at every sn_ref (replaces option A's sn_ref 8.94 boundary for these frames). Check, pre-set: card soft
  frames (>= 4 past the peak) turned unrated <= 10 %; report changed states on card, N and pairs.
- **R2 Motion.** Owner rules: motion in the rating, Probably sharp at most; heavy smear may drop to Soft. Implied rule tested: a
  smear-detected frame (merged.motion_smear) gets its level clamped to [Soft, Probably sharp]: the smear caps it at Probably sharp and,
  since the edge readings are widened by the smear itself, they cannot take it below Soft. No length constant; nothing tuned on the 5
  motion-tagged eyes. Checked on card2 and card3 owner grades as well.
- **R3 N guard.** First diagnose which N frames move between A1 and A4r (content term vs RAW Edge Width vs S saturation at 100). Any
  guard must be physical and fitted on u_geo / card only.
- **R5 Aperture units.** u_lim = log2 max(D_PIX, airy): D_PIX (0.9) is the u_geo floor in u_geo px, airy (0.958 um x N / pitch) is an
  equal-variance Gaussian-core disc in physical px. Tested fix: u_lim = log2 hypot(D_PIX, k_d airy) + BETA Ln with k_d profiled on the
  u_geo stacks (f/5.6, f/6.3, f/16: Tobit log-likelihood of Box Edges + cutoff with u_t = log2 hypot(D_PIX, k_d airy, D_def)), compared
  with the derived k_d = (LSF-peak-equivalent disc of an Airy core, 3.19 sigma / 4 sigma = 0.80) / (u_geo px scale, D_spec / D_geo
  ~1.9, 5bm) ~ 0.42. Kept only if the u_geo fit supports it.
- Kill / accept rules unchanged: eye rule (>= 80 % within one, no owner-sharp Very soft; KILL at >= 1/3 owner-sharp Soft+), card-peak
  rule (no in-focus peak Very soft, every control Soft+), diag cases (harness verdicts), no band below 25600 losing > 2 points of card
  AUC or pair agreement against v3.
- **R1 result, registered check: FAIL** (written here before the next run). With T_ref from the u_geo in-focus crops, 411 of 633 card
  soft frames and 274 of 861 pair targets turn not measurable (pre-set limit 10 %); pairs fall 11 points. R1 as registered is dropped.
- **R1b (registered after R1 failed and after seeing that 2179 is the last owner-sharp Very soft; post hoc with respect to the eye
  set, flagged).** The coordinator's literal rule, with "readings that can evidence blur when the fine band is undetected" = the
  content-referenced cutoff (u2's cutoff) or RAW Edge Width: a frame with z_f < 3, no RAW Edge Width (gated out by construction) and
  no cutoff reading (window under the cutoff's minimum side) is **not measurable**; Box Edges alone does not rate it (its small-box
  content floor is the unexplained part of section 3). A smear-detected frame is rated by R2 first (the smear is its evidence).
  Pre-set check: card soft frames turned unrated <= 10 %; report changed states on card, N, pairs.

## 11. Round 2 results

Readings: re-collected at main 18bcf6e with the runtime path the harness uses (stored Box Edges; Empty Target bands and cross
spectrum kept), `<magpie-data>/eagle-content-correction/rows_*_r2.json`. Constants refitted on the stored arm (`constants_r2.json`).
Adapter: `analysis-scripts/levelcheck/cand_a4r.py` (records every arm per frame; `r_split.py` splits them for `--scores`). Harness
outputs: `<magpie-data>/eagle-content-correction/lc/{C3,C4}.md` (measured runs) and `lc/{A1,A4r,C2,C3,C3n,C3c}.md` (re-judged).
Card / u_geo / pairs / N tables: `round2.md` (q_round2.py). Arms: A1 source split; A4r level min(u2, u_ew); C2 = A4r + R2;
C3 = C2 + R5; C4 = C3 + R1b; C3n = C3 without RAW Edge Width; C3c = C3 without the content term; B1 = A4r + R1 (registered, failed).

### 11.1 The S27 mismatch (R52_3875: 18.4 in eval_rows vs 62.7 at runtime)

One input differs: **fa_tiles**. The v3 / eagle card rows took it from the sparrow card_A score files, where it is 0 for R52_3875;
the runtime (rawgate.parity_inputs) gives 2. merged27 takes its edge path only when `fa_tiles > 0` or `fa_tile75 > 0`
(merged.py 749-761); with 0 and no fa_tile75 the frame falls to its own u_hat (S 18.4). In the card_A files fa_tiles is a different count
(e.g. 17 vs 276 on R52_2953) and equals 0 on 11 of 900 card frames where the runtime count is > 0; those 11 frames' S27 in eval_rows,
key.csv and my round-1 card-peak "merged27" row are not the runtime merged27 (use `sparrow-levelcheck/merged27.md`). v3 and every
arm here do not read fa_tiles: no v3 number moves.

### 11.2 Levelcheck (owner labels; eye boxes on the graded boxes, card peaks, diag, N local 134)

| arm | eye within one | eye owner-sharp Very soft / Soft+ | eye rule | card peaks in focus Very soft / controls Soft+ | card rule | diag levels failing | N AUC sharp v rest | N graded pairs |
|---|---|---|---|---|---|---|---|---|
| v3 (sparrow baseline) | 4/26 | 12 / 12 of 15 | KILL | 5/12 / 4/4 | FAIL | 2, 5, 6, 7, 8 | 0.735 | 72.3 % |
| A1 | 4/26 | 12 / 12 | KILL | 5/12 / 4/4 | FAIL | 2, 5, 7, 8 | 0.749 | 72.6 % |
| A4r | 17/26 | 1 / 2 | FAIL | 0/12 / 4/4 | PASS | 8 | 0.671 | 67.5 % |
| C2 (+R2) | 20/26 | 1 / 2 | FAIL | 0/12 / 4/4 | PASS | 8 | 0.671 | 67.5 % |
| C3 (+R5) | 21/26 | 1 / 1 | FAIL (2179) | 0/12 / 4/4 | PASS | 8 | 0.688 | 70.7 % |
| **C4 (+R1b)** | **21/26** (4 unrated) | **0** | **PASS** | **0/12 / 4/4** | **PASS** | **8** (0031 S 53) | 0.688 | 70.7 % |
| C3n (no RAW Edge Width) | 14/26 | 4 / 8 | KILL | 0/12 / 4/4 | PASS | 5, 7, 8 | 0.714 | 73.4 % |
| C3c (no content term) | 20/26 | 2 / 2 | FAIL | 0/12 / 4/4 | PASS | 8 | 0.701 | 71.1 % |

Diag orders (2, 4, 6) pass on every arm (order from u1). Case 9 passes (candidate-independent). C4 eye misses: 0237 (slight, motion
tag, smear not detected: Very soft), 0954 and 2158 (slight; graded box differs from the camera AF box), 1702 (slight, motion tag) and
2179 (sharp) not measurable; the motion-tagged 0273 / 1703 / 1777 read Soft through R2. 65 N frames of the 199 are not on this machine
(the harness counts them as missing); N is reported on the local 134.

### 11.3 Card stacks, u_geo, pairs (stored arm; card held out, u_geo LOSO)

| arm | card AUC S | ISO 800 / 1600 / 3200 / 6400 / 12800 / 25600 / 51200 | card within-1 | u_geo AUC S | card soft read Probably sharp+ |
|---|---|---|---|---|---|
| A0 v3 | 0.961 | 1.000 / 0.997 / 1.000 / 0.998 / 0.986 / 0.966 / 0.873 | 0.93 | 0.983 | 0/633 |
| A1 | 0.961 | 1.000 / 0.997 / 1.000 / 0.998 / 0.988 / 0.963 / 0.868 | 0.93 | 0.981 | - |
| A4r | 0.952 | 0.930 / 0.986 / 0.987 / 0.983 / 0.982 / 0.964 / 0.878 | 0.93 | 0.982 | - |
| C2 | 0.948 | 0.930 / 0.972 / 0.987 / 0.970 / 0.972 / 0.964 / 0.878 | 0.93 | 0.982 | - |
| C3 / C4 | 0.954 | 0.953 / 0.981 / 1.000 / 0.977 / 0.984 / 0.961 / 0.878 | 0.93 | 0.986 | 43/633 |
| C3n | 0.961 | 1.000 / 0.981 / 1.000 / 0.979 / 0.987 / 0.963 / 0.896 | 0.93 | 0.988 | 32/633 |

Pairs (order from each arm's burst-order estimator, unrated / noise-limited = tie; C4 - A0 by band: < 1600 -0.8 [-2.5, 0.0], 1600-5000
0.0, 6400-12800 -0.2 [-0.4, 0.0], >= 25600 +0.2 [0.0, +0.5]; B1 -11.3 overall).

Ground Truth Order Stability (1,478 pairs; order from u1; noise-limited = tie):

| Adjustment Step | All Pairs Agreement | All Pairs Flips vs Baseline | Top-5 Pairs Agreement | Top-5 Flips vs Baseline |
| :--- | :--- | :--- | :--- | :--- |
| Baseline merged27 S | 1008/1478 (68.20%) | 0 (0.00%) | 276/348 (79.31%) | 0 (0.00%) |
| v3 as is (A0) | 1223/1478 (82.75%) | 281 (19.01%) (+232, -49) | 304/348 (87.36%) | 29 (8.33%) (+22, -7) |
| A1 / A4r / C2 / C3 / C4 (order from u1) | 1222/1478 (82.68%) | 282 (19.08%) (+232, -50) | 304/348 (87.36%) | 29 (8.33%) (+22, -7) |
| same, vs v3 as is | | 3 (0.20%) (+1, -2) | | 2 (0.57%) (+1, -1) |
| B1 (R1 as registered) | 1056/1478 (71.45%) | 98 (6.63%) (+74, -24) | 297/348 (85.34%) | 27 (7.76%) (+20, -7) |

State changes (frames turned not measurable): B1 card 434/880 (soft 411/633), pairs 274/861 targets; C4 (R1b) card 0, N 0, pairs 0,
eye boxes 4 (2179, 2158, 1702, 0954), diag 0.

### 11.4 The five asks

1. **Not measurable.** R1 (expected fine band from the coarse band, T_ref from u_geo) failed its registered check: 65 % of the card soft
   frames turned unrated. R1b (no fine band, no RAW Edge Width and no cutoff: Box Edges alone) changes no card, N or pair frame and
   unrates 4 eye boxes, 2179 among them. It is post hoc with respect to the eye set (written after 2179 was the last failure).
2. **Motion.** On the 5 motion-tagged slight eyes the smear detector fires on 3 (0273 box_mb 0.31, 1703 0.29, 1777 0.22; min direction
   0.107-0.121 < 0.135); 0237 (0.11) and 1702 (0.10) are not detected. Their Very soft under A4r comes from the widened edges: the
   along-smear direction (max of box_es_dirs 0.151-0.164) still reads below in-focus eyes (0.19-0.20), and their fine band is undetected
   (z_f 1.5-3.9). R2 (smear-detected frames held between Soft and Probably sharp, implied by the owner's rule, no length constant):
   0273 / 1703 / 1777 to Soft; card2: one owner-soft motion frame Very soft -> Soft, no owner-graded frame moves up past its grade; card3
   none (smear not detected on the owner-smeared frames there). Cost: the detector also fires on 30 deep-defocus card frames, which go from
   Very soft to Soft (card AUC at 6400 -1.3, at 12800 -1.0).
3. **N loss.** Movers A1 -> C4 (local 134): owner-sharp up 3 (via RAW Edge Width), owner-slight up 7 (RAW Edge Width 6, content term 1)
   and down 2, owner-soft up 1 (content term). Mostly RAW Edge Width reading some owner-slight N frames sharp: the best-feature meaning
   again, against N grades made in the stricter Band Octave view (5br). The rest is saturation: with the corrections N frames read below the
   limit (owner-sharp e -1.13 under C2), so sharp and slight tie at S 100 (owner-slight at 100: 15 in A1, 25 in C2, 22 in C3). R5 recovers
   part (AUC 0.671 -> 0.688; e +0.35 on every N grade). No physical guard on RAW Edge Width was found that keeps the eyes: the sd-respecting
   form (u_ew + 1.645 sd, round 1 W7) loses them (12/15 -> 7/15 owner-sharp Soft+).
4. **ISO-800 depth scene.** After R5: card AUC at ISO 800 0.953 (v3 1.000); 1 card soft frame reads Sharp and 4 Probably sharp at 800.
   It is the best-feature meaning: the level reads the sharpest edge in the box, so a box that holds a sharp feature at another depth
   reads sharp. The other remaining card cost is the content term at high ISO (32 soft frames Probably sharp, mostly 12800-51200, where the
   coarse band itself falls with heavy defocus and noise).
5. **Aperture.** Units, checked:
   - AIRY_UM 0.958 um per f-number = 4 x 0.42 lambda N (lambda ~0.57 um): an equal-variance disc of the Airy core. It is in the same
     equal-disc units as D_PIX and u: not the first-zero diameter (2.44 lambda N, 1.4x larger) and not an edge sigma (4x smaller).
   - l_lens is 0 on every frame here, and v3's u_limit does not read it. It does not enter at f/2.8.
   - The scale is mixed, though: D_PIX (0.9) is the u_geo floor in u_geo px, which 5bm measured at ~1/1.9 of physical px (spectral ratio),
     while airy is in physical px; and max() instead of hypot() makes diffraction take over too early.
   - u_geo profile of k_d in u_lim = log2 hypot(D_PIX, k_d airy): best 0.6, log-likelihood +2.5 over v3's max form, flat 0.3-0.8.
     Derived: (3.19 sigma / 4 sigma = 0.80 LSF-peak equivalence) / 1.9 = 0.42.
   - Predicted e shift against the max form at k_d 0.6: f/2.8 -0.11, f/4 -0.21, f/10 +0.45, f/16 +0.62. Measured on N: +0.35 to +0.41.
   - A units fix therefore explains most of the narrow-aperture side (f/7.1-f/16 read -0.1 to -0.7), and only 0.1-0.2 of the
     +1 to +2.6 at f/2.8-4. The wide-aperture part stays the open hypothesis (lens or content) and needs the f/2.8 stack.

### 11.5 Kill criterion

C4 passes the eye-box rule (post hoc R1b flagged) and the card-peak rule, and fails Case 8. Card AUC loses more than 2 points against
v3 at ISO 800 (-4.7, RAW Edge Width depth scene) and at ISO 6400 (-2.1, R2 smear false fires plus the content term); pairs lose nothing.
By the brief's rule the kill criterion still fires on Case 8 and on the card AUC; the remaining costs are meaning choices (sections
D2-D4 of the decision sheet), not estimator errors that a constant could fix.

## 12. Round 3: the burst order (rank half)

Script `<magpie-data>/eagle-content-correction/u_rank.py`, table `rank_r3.md`. Every order is recomputed from the same runtime readings
of the pair crops (this job's re-collection at main). Owner pairs H, C (full / gap), P (human, 1478); burst bootstrap, 2000 draws.
Top 5 = both frames in the burst's top 5 by the shipped merged27 logit. Recomputing the shipped merged27 order here gives 86.8 %
(validate.py at runtime: 86.74 %). Reproduced.

### 12.1 Where 87.5 % came from, and why the runtime gives 82.48 %

- 87.5 % (v3 note, f_pairs.py) is v3's u_abs order **with no noise-limited ties**. Recomputed on the runtime readings it is 87.4 %.
  u_abs vs u1 makes no difference (87.3 %), and neither do stored vs runtime readings.
- 82.48 % (validate.py, MAGPIE_LEVEL) counts every pair that touches a noise-limited or not-measurable frame as a tie (0.5), as the
  owner decided for validation. Recomputed: 82.7 %.
- About 170 pairs touch such a frame, almost all in H at ISO 6400 and above. Those pairs agree about 90 % when ordered, so the ties cost about 4.6 points.
- The comparison 82.48 % (v3 with ties) vs 86.74 % (merged27, which has no noise-limited state) is apples to oranges. With the same ties
  applied, merged27 scores 83.2 %.

### 12.2 Is merged27's rank logit one-shot? (field/merged.py `_stage_b`, `centre`, lines 609-700)

It reads the burst: u_hat = b0 + bN Ln + b_C C + w_z . median_burst(z) + w_les median_burst(les), with C = sum_j A_j (phi_j - median_burst
phi_j), and the logit is k (log2 3 - u_hat). Inside one burst, however, the medians are one constant and Ln is the frame's own
(sn_ref). So the **in-burst order is the order of the frame's own Stage-A sum bN Ln + b_C sum_j A_j phi_j**. It reads other frames only
through `centre`, which gives a missing burst-relative term (les, tdf, tdm) the burst median. Its one-shot form fills that term with a fixed
reference instead (the pooled median over all pair crops):
- **m27-1 (one-shot): 87.1 % [85.1, 89.5], 10 flips vs the shipped order (+7, -3), 0 top-5 flips**.
- So the shipped order is admissible as a one-shot order once the fill is fixed. Its 86.74 % stands as a baseline (87.1 % one-shot).
- The logit's value, p_blur3, is burst-relative and must not be shown as an absolute number.

### 12.3 One-shot orders compared (agreement [burst CI] (n), top-5 agreement, flips vs the shipped merged27 order)

| order | all | < 1600 | 1600-5000 | >= 6400 | top-5 (348) | flips (+, -) | top-5 flips |
|---|---|---|---|---|---|---|---|
| merged27 shipped (burst) | 86.8 [84.7, 89.3] | 92.8 | 94.5 | 85.1 | 89.1 | 0 | 0 |
| **m27-1, one-shot Stage A** | **87.1 [85.1, 89.5]** | 92.0 | 94.5 | 85.5 | 89.1 | 10 (+7, -3) | **0** |
| v3 u_abs | 87.4 [84.9, 90.0] | 92.0 | 93.3 | 86.1 | 89.1 | 157 (+83, -74) | 26 |
| u1 (v3 + source split) | 87.3 [84.5, 90.1] | 91.2 | 93.3 | 86.1 | 89.1 | 156 (+82, -74) | 24 |
| C4 level u | 81.7 [79.1, 84.2] | 88.8 | 87.9 | 80.1 | 87.1 | 224 (+74, -150) | 33 |
| with the owner's tie rule (noise-limited / not measurable = 0.5): m27-1 | 83.5 [78.6, 88.1] | 92.0 | 94.5 | 81.1 | 87.4 | 10 | 0 |
| tie rule: u1 | 82.7 [77.7, 87.5] | 91.2 | 93.3 | 80.3 | 87.4 | 126 (+59, -67) | 24 |
| tie rule: C4 level u | 77.9 [73.4, 82.3] | - | - | - | 85.6 | 190 | 32 |

Per set (no ties):

| set (band) | m27 shipped | m27-1 | u1 | C4 level u |
|---|---|---|---|---|
| H (>= 6400, 1108) | 84.5 | 85.0 (9 flips, 0 top-5) | 85.8 (142 flips, 18 top-5) | 79.5 |
| C-full 1600-5000 (70) / >= 6400 (51) | 92.9 / 96.1 | 92.9 / 96.1 | 91.4 / 92.2 | 82.9 / 88.2 |
| C-gap < 1600 (113) / 1600-5000 (66) / >= 6400 (23) | 92.9 / 93.9 / 82.6 | same | 90.3 / 92.4 / 87.0 | 88.5 / 92.4 / 87.0 |
| P < 1600 (12) / 1600-5000 (29) / >= 6400 (6) | 91.7 / 100 / 100 | 83.3 / 100 / 100 | 100 / 100 / 83.3 | 91.7 / 89.7 / 83.3 |

The C sets carry at most 6 inferred scenes per cell: read their CIs (in `rank_r3.md`) as wide.

### 12.4 Answer for the rank half

- The best one-shot order is a tie between m27-1 (87.1 %) and u1 / u_abs (87.3-87.4 %): the difference is inside the CI.
- u1 flips 24-26 top-5 pairs and loses 1.5 to 3.9 points in the C cells. It gains 0.8 in H.
- m27-1 changes 10 pairs and no top-5 pair against what ships.
- The owner chose "rank by v3's u_abs" on 87.5 % vs 86.7 %. Recomputed, that is 87.3 % vs 86.8 % (87.1 % one-shot): no gain, and 24 top-5 flips.
- **Recommendation: order bursts by m27-1** (merged27's own Stage-A sum with a fixed fill; one-shot).
  - The level comes from C4.
  - Rank and level are then different numbers, as they already are in merged27, where S and the logit differ.
  - C4's level u is not a usable order (81.7 %).
- The decision sheet is updated.
