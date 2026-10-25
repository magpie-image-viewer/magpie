# Level v3, option (b): the eye-box / card-peak over-read and a content correction (eagle, 2026-10-25)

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
