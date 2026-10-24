# Protocol audit, Content Router and per-path Joint Level (eagle, 2026-10-24)

Brief: owner 2026-10-24, "Joint Level sounds good ... overview of the currently utilized protocols ... complete re-tune ... start
with something that tells what dominates in the frame, texture vs edges (vs completely unreadable: mark it as soft); the model then
picks the readings most attuned to that path". Two later inputs folded in: the Wiener review (Box Shrink k = 1 at every ISO; use the
k = 1 RAW Box readings) and the owner's noise rule ("noise is not a measure of focus; it should limit the max sharpness considered
100 %, not affect the score directly").

Label sources:
- u_geo (stack geometry fitted to the owner's picks and anchors): **human-derived**. 59 H + C stacks, 823 frames, pair crops.
- N near-miss grades: **human** (134 local frames, camera AF box).
- Pair picks H, C, P, R: **human** (scratch copies `_scratch/algo-help-b/picks`; 2380 decided pairs: H 1108, R 902, C 323, P 47).
- Owner diag verdicts (`testsets/diag-2026-10/CASES.txt`): **human**, checks only, never fitted, never tuned to.
- Contact-sheet content labels (section 2): **agent** (eagle, visual, blind to the router).
- Scenes: **agent**-inferred (stacks: 7 H + 11 C; P 7 and R 34 by capture-time chains, `validate.assign_scenes`).

Data and code: `magpie-data/eagle-audit/` (scripts run by path, RAWs read only). `collect.py` (all runtime readings + the RAW tile
class map per frame, main checkout; readings equal the level study's to 0), `collect_k1.py` (Box Shrink k 1 / k 2 RAW Box arms for P,
R, diag with the Wiener review's own `arms.all_arms`; stacks and N from `eagle-wiener/arms.json`), `audit.py`, `router_check.py`,
`montage.py` + `montage_eval.py`, `sizetest.py` + `size_an.py` + `sizebias.py`, `nbias.py`, `shape.py`, `fit.py`. Outputs: `audit*.out`,
`router_check.out`, `nbias.out`, `fitk1-*.out` (final), `fit-*.out` (HEAD-k runs, superseded). Router prototype:
`notes/eagle/proto/2026-10-24-content-router.py`.

## 1. Answer

1. **Content routing does not pay on the owner's data. Do not build the Content Router into the score.** Every routed form loses
   pair order against the single joint model, and none improves the level:
   - hard switch (RJL) -3.2 [-5.2, -0.6] points against merged25 (single JL -1.7 [-3.5, +0.7]); soft blend (RJLb) -2.9; partial
     pooling (RJLp) -3.7; kill cells in H and H >= 6400 for all three (section 4).
   - The per-path audit shows why: the readings that work on edge targets and on texture targets are the same ones, in the same
     order (section 3, table 2). The path changes the weights a little, not the reading set. Splitting the data halves the rows per
     model, and a hard switch makes frames of one stack jump between models.
   - **Noise, not content, is what changes which reading works.** Below ISO 6400 the box readings (es_n50, fa_tile75, fa_p) reach a
     hard AUC of 0.91-0.98; at ISO >= 6400 they drop to 0.56-0.76 and only raw_cut and tdm keep the in-stack order. The single
     joint model already carries that split (noise de-biasing, section 5).
2. **The router is still useful as a description and as the "unreadable" test.** It is cheap, one-shot, ISO-invariant (noise-line
   SNRs) and stable inside a stack (median 100 % of a stack's frames on one path; 48 of 59 stacks >= 80 %). Its edge/texture call
   agrees with my visual labels on only 36 of 60 boxes (kappa 0.34, agent labels): it calls texture where I see outlines. It
   should not decide which reading scores a frame.
3. **"Unreadable" exists, and on these data it is only far defocus at extreme ISO.** 57 + 2 frames, all ISO >= 6400, all at u_geo
   D > 6 px (none in focus). "Mark it as soft" is safe there. Empty Target is a different state (nothing there: unrated) and stays as
   it is. One owner decision is needed (section 2.3).
4. **Recommended model: one Joint Level (no routing) on the k = 1 box readings, classical calibration of the level, no direct noise
   term in u, readings de-biased for noise, limit BETA as shipped (0.12) until the owner picks the BETA from the stacks (0.47).**
   On held-out scenes (arm `JL`, de-biased, BETA 0.12):
   - stack levels pass all four share criteria: D < 3 px 59 % sharp / 80 % sharp-or-likely; D 3-6 px 19 % sharp; D > 6 px 6 %
     sharp-or-likely; D > 12 px 93 % very soft. merged25 fails three of them (40 % sharp at D 3-6 px; 38 % sharp-or-likely past
     6 px; 55 % very soft past 12 px).
   - N: AUC 0.713 [0.61, 0.86] (K2 threshold 0.74 missed; with the direct noise term 0.737); 0 of 96 human-sharp frames at very soft.
     merged25: AUC 0.546.
   - Pair order: 79.4 % vs merged25 81.3 % (-1.9 [-3.7, +0.4]); no kill cell. Arm 2 (pair rows in the fit) does not recover it under
     the noise rule (-1.9 [-3.3, -0.2], kill cell R >= 6400); with the direct noise term arm 2 is -0.7 [-2.2, +1.1].
   - One-shot test: u alone = u in its burst on every frame (max difference 0). merged25's ranking u_hat differs alone vs in burst
     on 1226 of 1283 frames.
5. **What no one-shot model here can do: the owner's diag frames.** Every Joint Level arm puts owner-sharp frames 0031, 0032, 0348,
   1145, 1343 at soft or very soft, and 0491, 0608, 2193 at soft (section 4.4). Their readings (fine-band SNR, cutoff, contrast) look
   like defocused stack frames at the same ISO: small, low-contrast bird boxes at ISO 3200-6400. This is the content floor of the
   level study (0.75 octave per frame, shared by every reading) seen on field frames. merged25 rates them sharp because its S comes
   from the edge width floor, the same mechanism that makes it rate 14 % of D > 12 px stack frames sharp and, at k = 1, R52_0805
   (owner: soft) sharp at S 99. **The two kinds of human evidence disagree about the level of these frames; the owner must see this
   before any model ships.**

## 2. The Content Router *(proposed)* and its validation

### 2.1 Design (`proto/2026-10-24-content-router.py`)

Input: the RAW tile class map of the target (5az: 32 px tiles; G1 x G2 cross-gradient energies at sigma 0.6 / 1.5 / 3 half px over
their own noise-only SD from the frame's noise line; classes flat / coarse / defocus / edge / texture / sat) and the Empty Target state.
All thresholds are noise statistics, none fitted:
1. **empty**: Empty Target says empty or noisy: unrated, as today.
2. **readable**: n_edge + n_texture >= k(n) = max(4, 0.01 n + 3.1 sqrt(0.01 n) + 1) (more detected tiles than noise alone makes).
3. **unreadable** otherwise; kind *blurred* when n_defocus >= k(n) (structure proven >= 3 px wide), else *faint* (coarse only).
4. **path**: share_E = I_E / (I_E + I_T), I_c the sum of max(z_f, z_m, 0) over the tiles of class c; edges when share_E >= 0.5.

### 2.2 Validation

| Check | Result |
|---|---|
| Coverage, pair crops (edges / texture / unreadable / empty) | H >= 6400: 172/346/57/0; C: 146/102/0/0; P: 16/28/2/0; R: 113/301/0/0 |
| Coverage, N (AF box) and diag | N 45/89/0/0; diag 39/11/0/0 |
| Unreadable frames | 59, all ISO >= 6400, kind *faint*; on the stacks all at u_geo D > 6 px (D 6-12: 8, D > 12: 49) |
| Stability in static stacks | median share of a stack's frames on its majority path 1.00 (D < 6 px) and 1.00 (D < 12 px); 48/59 stacks >= 0.8 |
| Path by u_geo band (edges / texture / unreadable) | D < 2: 27/46/0; 2-3: 23/37/0; 3-6: 56/43/0; 6-12: 71/59/8; > 12: 141/263/49 |
| Agreement with my blind visual labels (60 boxes, **agent**) | 36/60; kappa 0.34; confusion (label, router): E-E 21, E-T 14, E-U 1, T-E 6, T-T 8, U-U 7, U-T 2, U-E 1 |
| Share_E distribution (readable) | median 0.42; deciles 0.12 ... 0.72; tile-count share and signal share disagree at 0.5 on 230 of 1408 |
| N grades by path (sharp; slight; soft) | edges 27/14/4, texture 69/20/0 |

The router leans texture: outlines with curvature, thin branches and leaf contours often fail the per-tile coherence test (>= 8 core
px, coherence >= 0.6), so their signal counts as texture. A threshold below 0.5 would match my labels better, but that would be
tuning to agent labels; I left it at 0.5.

### 2.3 Unreadable vs Empty Target (owner decision)

- **Empty Target** (nothing there): no shared structure above 1 % modulation, or too noisy to tell. Unrated, as today; the router
  does not change it. Its *noisy* state is "cannot tell if anything is there".
- **Unreadable** (structure there, blur not measurable): the Empty Target finds detail, but the detail lives only at the coarse
  scale. On these data that is always heavy defocus at ISO >= 6400, so "soft" is right for all 59 frames, and the joint model already
  puts 58 of them at very soft.
- **Decision for the owner:** "unreadable -> soft" as *at most soft* (a frame the model calls very soft stays very soft; my
  implementation) or *exactly soft*. And whether a *faint* unreadable frame of a small, low-contrast target at high ISO (not seen in
  these data, but likely on field frames) should be soft or unrated like Empty Target *noisy*. My recommendation: at most soft for
  *blurred*, unrated with the Empty Target *noisy* reason for *faint*, because faint can mean "too noisy", not "blurred".

## 3. Protocol audit (job 1)

Protocol: per reading, signed larger = blurrier; stacks on the pair crops, N on the AF box; Box Shrink k 1 for the RAW Box readings
(fa_p, fa_tile75, es_n50); hard AUC = in-focus (D < 2 px) of one stack vs D 3-8 px of the other stacks (stack bootstrap CI); floor =
SD across stacks of the in-focus median after a log2 sn_ref regression, divided by the near-focus slope (octaves of blur); N AUC =
sharp vs rest (burst bootstrap). Full tables: `auditk1.out` (all, per content path, per ISO band, per frame path).

### 3.1 Reliability ranking (most reliable first)

| # | Reading (unit) | Hard AUC [CI] | Floor, oct | N AUC | Cover | < 1600 / 1600-5000 / >= 6400 hard AUC | Noise bias d/dLn at fixed blur [CI] | Size slope per doubling of side | Failure modes (evidence) | Cost |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | fa_tile75, Detail Contrast q75 tile (box grey, k 1) | **0.891** [0.83, 0.94] | **0.70** | **0.853** | 59 % (HEAD k 40 %) | 0.965 / 0.936 / 0.758 | +0.024 [+0.009, +0.039] | +0.004 | missing when no steep tile: 41 % of stack frames, 53 % at >= 6400 at k 1; the missing flag is a hidden debit (+0.2-0.34 sd of u) | sharplib, box grey (decode dominates) |
| 2 | raw_cut, Spectral Cutoff (log2 cy/px) | 0.803 [0.75, 0.87] | 0.92 | 0.742 | 100 % | 0.807 / 0.815 / 0.643 | -0.343 [-0.70, -0.09] | +0.03 (+0.11 at >= 6400) | best full-coverage floor; pinned at 0.25 cy/px on sharp low-ISO frames (ties); the only box reading with in-stack order at >= 6400 (rho 0.92) | sharplib, mosaic |
| 3 | es_n50, edge steepness (box grey, k 1; JPEG box below sn_ref 1.70) | 0.837 [0.72, 0.92] | 0.91 | 0.694 | 91 % | **0.976 / 0.925** / 0.684 | +0.256 [+0.13, +0.45] | -0.001 | best reading below ISO 6400, noise-dominated above (floor 3.0 oct); Gemini k cost -0.12 AUC at >= 6400 (Wiener review) | sharplib |
| 4 | Band Ratio *(new)*, tdf - tdm when z_f >= 3 (log10 fine/mid shared power) | 0.810 [0.72, 0.88] | 1.03 | **0.831** | 50 % | 0.924 / 0.860 / 0.706 | +0.116 (selection) | n/a | contrast- and noise-invariant by construction (noise line cancels); undefined when the fine band is not detected (63 % of >= 6400 frames); within-stack order weak (0.80) | free (from raw_td) |
| 5 | fa_p, Detail Contrast p (box grey) | 0.815 [0.73, 0.89] | 1.25 | 0.742 | 90 % | 0.947 / 0.914 / 0.559 | -0.022 [-0.08, +0.02] (none) | 0.000 | saturates at 0 on large or noisy boxes (N boxes: 0.000-0.05 on sharp frames) | sharplib |
| 6 | ew_s / x_E, RAW Edge Width (log2 px) | 0.815 / 0.811 | 1.28 / 1.36 | 0.725 | 90 % | 0.906 / 0.906 / 0.619 | **-0.317** [-0.59, -0.21] (reads sharper with noise) | -0.008 | 0.40 px table floor (no sharpness proof); slope 0.23 per octave; in-focus floor 1.35 px median; cannot carry the level (5bf); noise makes edges read narrower | numpy/C++, mosaic |
| 7 | tdm / tdf, Detail SNR (log10 detection SNR) | 0.734 / 0.785 | 1.35 / 1.36 | 0.646 / 0.728 | 100 % | 0.744-0.855 / 0.671-0.774 / 0.597-0.625 | -0.564 [-0.90, -0.31] / -0.346 [-0.58, -0.15]; derived -0.602 | **+0.14 / +0.20 log10** (derived +0.30) | best in-stack order (tdm 48/59 stacks >= 0.8; inside a stack 0.97 AUC) but a poor level: an SNR grows with box area and contrast and falls with noise; fine band floored at z 0.3 at high ISO | free (raw_td) |
| 8 | class-masked yE / yT / yPP / tdfT / tdfF (5az) | 0.77-0.80 | 1.06-1.44 | 0.71-0.77 | 81-97 % | | yE -0.19, yT -0.36, tdfT/F -0.5 | tdfT/F +0.27 | none beats its whole-box parent on the level; yE best N (0.768) | class map 0.19-0.25 s numpy |
| 9 | lum_z2, RAW Detail (retired; still computed) | 0.810 | 1.70 | 0.787 | 100 % | 0.866 / 0.792 / 0.683 | | | large floor; no weight since merged12 | free |
| 10 | Empty Target L / U (log2 modulation) | 0.589 | 3.48 | 0.599 | 100 % | | | +0.05 | tracks contrast change within a stack (rho 0.96), no level information: a content gate, not a blur reading | free |
| 11 | ew_se, edge jackknife SE | 0.445 | 4.95 | 0.531 | 90 % | | | | no blur information (within rho 0.09); used by merged25 as a discount: a credit that rises with noise | free |
| 12 | Masked cutoffs cutT / cutF (5az prototype) | 0.57-0.59 | 4.0-4.4 | 0.45 | 96 % | | | | within-stack rho 0.24-0.29 vs 0.91 for raw_cut: a defect of the prototype on 480 px crops; not used | |
| - | sn_ref, Exposure Noise (8-bit SD at reference exposure) | control 0.649 | | 0.542 | 100 % | | | 0.000 | not a blur reading; enters the limit (BETA) and the de-biasing only | free |
| - | Green Detail, Burst Octaves | burst-relative, not one-shot | | | | | | | advisories (5bc: GD -4.0, BO -13.5 points vs J on strict low-ISO pairs; no tie-breaker value) | registration |
| - | motion (box_mb + min es; Smear Check proposal) | 40 of 48 owner motion rows read Sharp uncapped; shipped rule leaves 27, Smear Check 19 (10 / 11 of 360 false) | | | | | | | 0 of 8 motion rows at >= 6400 found by any one-frame anisotropy reading (5bg) | sharplib box grey |
| - | merged25 S (in burst) | u_hat 0.765; u_abs N 0.546 | | | | | | | lenient past 6 px (38 % sharp-or-likely), 55 % very soft past 12 px; at k 1 R52_0805 (owner: soft) S 99 | |

### 3.2 Per content path (stack majority path; N per frame)

| Reading | Edges path: hard AUC / floor / N AUC | Texture path: hard AUC / floor / N AUC |
|---|---|---|
| fa_tile75 (k 1) | 0.847 / 0.86 / **0.881** | **0.928** / 0.57 / 0.841 |
| es_n50 (k 1) | 0.850 / 0.95 / 0.770 | 0.811 / 0.76 / 0.637 |
| raw_cut | 0.788 / 0.93 / 0.704 | 0.812 / **0.71** / 0.773 |
| fa_p | 0.793 / 1.26 / 0.667 | 0.825 / 1.11 / 0.764 |
| ew_s | 0.774 / 1.07 / 0.786 | 0.829 / 1.27 / 0.668 |
| yE (edge tiles) | 0.760 / 0.90 / 0.854 | 0.819 / 1.14 / 0.695 |
| tdf | 0.785 / 0.85 / 0.751 | 0.777 / 1.22 / 0.771 |
| tdfT (texture tiles) | 0.717 / 1.30 / 0.693 | 0.787 / 0.80 / 0.761 |
| Band Ratio | 0.702 / 0.91 / 0.897 | 0.849 / 0.82 / 0.786 |

The top readings are the same on both paths; the differences sit inside the bootstrap CIs (27 and 32 stacks, 16 and 24 with an
in-focus frame). Content routing cannot pick a different reading set from this.

### 3.3 Two new facts the audit found

- **Box size**: a detection SNR grows with the box. Within-frame slope per doubling of the box side (138 frames, label free): tdf +0.20,
  tdm +0.14, tdfT/tdfF +0.27 log10 (derived +0.30 for uniform content); raw_cut +0.03 (+0.11 at >= 6400); box readings and ew_s ~0.
  The fitted models' own size bias is small (<= +0.16 octave at 192 px against 480 px), so box size is not what fails the diag frames.
- **Noise bias at fixed blur** (`nbias.py`; scene fixed effects + piecewise u_geo + Ln; 18 scenes, Ln range up to 2.2 inside a scene):
  table 3.1 column 8. Detail SNR falls with noise as derived (SNR ~ 1 / sigma^2: -0.602 log10 per Ln unit; tdm measured -0.56). RAW
  Edge Width reads *sharper* with noise (-0.32 log2 per Ln) and raw_cut lower (-0.34). These are reading biases the model must
  remove; they are not evidence about focus.

## 4. Per-path Joint Level (job 3)

Protocol: ridge (lambda 3) on standardised own-frame readings, absolute rows = u_geo (target min(u_geo, 4), each stack weight 1, half on
its D < 6 px frames); arm 2 adds the owner's decided picks (Bradley-Terry on u differences, K 2.52, 1 / sqrt(pairs per burst), gamma from
{0.3, 1, 3} by inner 8-fold scene CV on the training scenes). Leave one scene out (59 scenes; P and R are never fitted in arm 1). Classical
calibration of the level: u = (u_pred - c0) / c1 from the training rows (monotone: it changes the level only, never the order).
S = 100 x 2^-max(0, u - u_lim), u_lim = log2 hypot(0.9, airy) + BETA Ln, bands 74 / 45 / 28, motion cap (merged.motion_smear) and SN_MAX at
likely; the routed arms drop the no-edge cap (the router replaces it) and apply "unreadable -> at most soft". RAW Box readings at k 1;
merged25 baseline recomputed on the same readings (merged25 at HEAD's Gemini k shown as m25h: 81.4 %, +0.2 [-0.4, +0.8]).

Arms: **JL** single joint (level-study inputs: cut, fa_p, fa_tile75, tdf, tdm, les); **JLw** the wider set (+ ew_s, yE, yT, tdfT, tdfF);
**RJL** routed, hard switch; **RJLb** routed, soft blend by share_E; **RJLp** shared model + share_E x path delta (partial pooling);
**JLs** JLw + Band Ratio; suffix **2** = arm 2 (pair rows). Noise: *direct* = Ln and Ln x reading terms in u (the old way);
*de-biased* = no Ln in u, readings corrected by their noise bias (derived -0.602 for the SNRs, measured in-fold for cut, fa_tile75,
es_n50, ew_s, yE, yT, Band Ratio; fa_p none).

### 4.1 Results (held out; k 1; calibrated)

| Arm | Noise | BETA | D < 3: sharp / s+l | D 3-6 sharp | D > 6 s+l | D > 12 vsoft | Stack criteria | hard AUC | N AUC [CI] | N sharp at vsoft | Pairs all (diff vs m25 [CI]) | K1 kill cells | Top-5 agreement, flips (+/-) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| merged25 (k 1) | burst-relative | 0.12 | 71 / 93 | 40 | 38 | 55 | 3 fail | 0.765 | 0.546 [0.44, 0.65] | 0/96 | 81.3 | | 494/603 |
| **JL** | **de-biased** | **0.12** | 59 / 80 | 19 | 6 | 93 | **all pass** | 0.859* | 0.713 [0.61, 0.86] | 0/96 | 79.4 (-1.9 [-3.7, +0.4]) | none | 494/603, 66 (+33, -33) |
| JLw | de-biased | 0.12 | 59 / 81 | 18 | 6 | 94 | all pass | 0.858 | 0.736 [0.64, 0.87] | 0/96 | 78.5 (-2.7 [-4.5, -0.5]) | H, H >= 6400 | 489/603, 67 (+31, -36) |
| JL2 | de-biased | 0.12 | 59 / 80 | 18 | 6 | 93 | all pass | 0.862 | 0.768 [0.67, 0.88] | 0/96 | 79.4 (-1.9 [-3.3, -0.2]) | R >= 6400 | 487/603, 67 (+30, -37) |
| RJLp2 | de-biased | 0.12 | 56 / 81 | 20 | 7 | 92 | all pass | 0.858 | 0.771 [0.67, 0.89] | 0/96 | 79.7 (-1.6 [-3.2, +0.3]) | none | 483/603, 73 (+31, -42) |
| JL | de-biased | 0.47 (stacks) | 65 / 86 | 22 | 12 | 79 | 2 fail | 0.859 | 0.713 | 0/96 | 79.4 (-1.9) | none | |
| JL2 | de-biased | 0.47 | 62 / 85 | 25 | 12 | 83 | 2 fail | | 0.768 | 0/96 | 79.4 (-1.9) | R >= 6400 | |
| RJL2 | de-biased | 0.47 | 59 / 84 | 23 | 13 | 83 | 1 fail | 0.857 | 0.771 | 0/96 | 80.2 (-1.1 [-2.7, +0.7]) | none | 488/603, 68 (+31, -37) |
| RJL / RJLb / RJLp | de-biased | 0.47 | 59-64 / 84-86 | 21-24 | 11-13 | 79-81 | 1-2 fail | | 0.73-0.76 | 0/96 | 78.1-78.9 (-2.3..-3.2) | H, H >= 6400 (+ C < 1600) | |
| JL | direct | 0.12 | 59 / 80 | 19 | 6 | 94 | all pass | 0.845 | 0.737 [0.64, 0.87] | 0/96 | 79.5 (-1.7 [-3.5, +0.7]) | none | 494/603, 54 (+27, -27) |
| JL2 | direct | 0.12 | 59 / 80 | 20 | 6 | 94 | s+l 79.6 % (borderline) | 0.856 | 0.769 [0.68, 0.88] | 0/96 | 80.6 (-0.7 [-2.2, +1.1]) | none | 494/603, 58 (+29, -29) |
| JLs2 | direct | 0.12 | 59 / 80 | 20 | 6 | 93 | all pass | 0.859 | 0.775 | 0/96 | 80.4 (-0.8 [-2.3, +0.8]) | C 1600-5000 | 491/603, 63 (+30, -33) |
| RJL / RJLb / RJLp | direct | 0.12 | 50-55 / 78 | 20-24 | 5-6 | 92-94 | s+l fails | 0.82-0.85 | 0.745-0.771 | 0/96 | 77.6-78.4 (-2.9..-3.7) | H, H >= 6400, C < 1600 or P | 476-488/603 |

\* hard AUC is a property of u; BETA moves only S, so it is the same for both BETA rows of an arm.
Uncalibrated fits fail D < 3 px (29-38 % sharp): ridge shrinks the extremes toward the mean, so in-focus frames read about 0.3 octave
too blurred; classical calibration is the fix (it cannot change the order).

### 4.2 Pair agreement per set x ISO band (arm JL de-biased BETA 0.12, and JL2 direct, against merged25 k 1)

| Cell | n (scenes) | merged25 | JL de-biased | JL2 direct |
|---|---|---|---|---|
| H >= 6400 | 1108 (7) | 84.6 | 81.2 (-3.3 [-5.9, +0.5]) | 83.5 (-1.1 [-3.5, +2.1]) |
| C all | 323 (11) | 92.9 | 92.0 (-0.9 [-2.6, +1.1]) | 92.3 (-0.6 [-1.8, +1.2]) |
| P all | 47 (7) | 97.9 | 97.9 (0.0) | 95.7 (-2.1 [-4.1, 0.0]) |
| R < 1600 | 116 (6) | 79.3 | 81.0 (+1.7 [-3.4, +5.5]) | 80.2 (+0.9 [-3.4, +3.8]) |
| R 1600-5000 | 417 (16) | 76.0 | 77.2 (+1.2 [-3.3, +6.0]) | 77.7 (+1.7 [-2.4, +5.8]) |
| R >= 6400 | 369 (13) | 65.6 | 62.3 (-3.3 [-8.6, +1.2]) | 63.1 (-2.4 [-6.0, +0.6]) |

The one-shot cost is concentrated at ISO >= 6400 (H and R): burst relativity helps order there, and the owner's rule forbids it.

### 4.3 Ground Truth Order Stability (owner pairs H, C, P, R, 2380 decided pairs; baseline merged25 recomputed from the RAWs at main, RAW Box at k 1; held out)

| Adjustment Step | All Pairs Agreement | All Pairs Flips vs Baseline | Top-5 Pairs Agreement | Top-5 Flips vs Baseline |
| :--- | :--- | :--- | :--- | :--- |
| merged25, Box Shrink k 1 (baseline) | 1934/2380 (81.26%) | 0 (0.00%) | 494/603 (81.92%) | 0 (0.00%) |
| merged25 at HEAD's Gemini k | 1938/2380 (81.43%) | 64 (2.69%) (+34, -30) | 494/603 (81.92%) | 20 (3.32%) |
| JL, de-biased, BETA 0.12 (candidate) | 1889/2380 (79.37%) | 327 (13.74%) (+141, -186) | 494/603 (81.92%) | 66 (10.95%) |
| JL2, de-biased, BETA 0.12 | 1889/2380 (79.37%) | 313 (13.15%) (+134, -179) | 487/603 (80.76%) | 67 (11.11%) |
| RJLp2, de-biased, BETA 0.12 | 1896/2380 (79.66%) | 320 (13.45%) (+141, -179) | 483/603 (80.10%) | 73 (12.11%) |
| JL, direct noise | 1893/2380 (79.54%) | 267 (11.22%) (+113, -154) | 494/603 (81.92%) | 54 (8.96%) |
| JL2, direct noise | 1918/2380 (80.59%) | 254 (10.67%) (+119, -135) | 494/603 (81.92%) | 58 (9.62%) |
| RJL (routed, hard), direct | 1857/2380 (78.03%) | 327 (13.74%) (+125, -202) | 483/603 (80.10%) | 83 (13.76%) |

The 1478-pair table of the rules came from a frozen merged11z file (KB 5be) and is void; this table is recomputed. Every one-shot arm
flips 9-12 % of the top-5 pairs against the burst-relative baseline, about evenly (+27..+33 / -27..-42). Kill rule K6 (> 5 % flipped
with a net loss) is met by every routed arm and by JL2 / JLw de-biased; JL de-biased and JL / JL2 direct flip with no net loss.

### 4.4 Owner diag frames (checks only; camera AF box; S and level)

| Frame (owner verdict) | merged25 k 1 | merged25 HEAD | JL de-biased 0.12 | JL2 direct | RJLp2 de-biased |
|---|---|---|---|---|---|
| 0004 (no false motion) | 87 sharp | 87 sharp | 75 sharp | 68 likely | 71 likely |
| 0009 (motion: cap at likely) | 74 likely | 74 likely | 34 soft (motion) | 33 soft | 32 soft |
| 0010 (sharp) | 98 sharp | 98 sharp | 51 likely | 55 likely | 54 likely |
| 0031 / 0032 (both sharp) | 77 / 100 sharp | same | 16 / 20 vsoft | 16 / 19 vsoft | 16 / 21 vsoft |
| 0348 (sharp; empty-corner box) | 87 sharp | 87 sharp | 28 vsoft | 28 vsoft | 28 soft |
| 0491 (definitively sharp) | 100 sharp | 100 sharp | 32 soft | 36 soft | 37 soft |
| 0522 (focused, kinda soft) | 100 sharp | 100 sharp | 31 soft | 29 soft | 32 soft |
| 0608 < 0609 (both sharp) | 100 / 100 | same | 41 soft < 49 likely | 40 < 46 | 44 < 52 |
| 0805 (soft) | **99 sharp** | 17 vsoft | 13 vsoft | 11 vsoft | 12 vsoft |
| 1145 (sharp) | 61 likely | 61 likely | 26 vsoft | 26 vsoft | 24 vsoft |
| 1262 > 1261 (quite sharp / softer) | 59 > 42 | same | 71 > 55 likely | 62 > 51 | 58 > 45 |
| 1343 (sharp) | 100 sharp | 100 sharp | 26 vsoft | 23 vsoft | 25 vsoft |
| 1966 (not very soft) / 1969 (sharp) | 100 / 100 | same | 79 / 100 sharp | 81 / 100 | 77 / 100 |
| 2191 / 2193 (sharp) | 100 / 100 | same | 64 likely / 24 vsoft | 67 / 40 soft | 74 / 34 soft |

Order checks pass in every arm (0609 > 0608, 1262 > 1261, 1969 >= 1966). Level checks: the Joint Level arms pass 0805, 1966, 1969
and 0004 and fail most owner-sharp frames. R52_0009: the motion cap is applied, but the readings themselves already put it at soft,
below the owner's "cap at probably sharp, not lower". Under the rule "never tune to a diag frame" I changed nothing for them.

## 5. The owner's noise rule (folded in)

- **What the old prior was buying.** Removing the direct Ln term (de-biased arms) leaves the stack levels and the hard AUC unchanged,
  costs about 0.02 of N AUC (JL 0.737 -> 0.713; JL2 0.769 -> 0.768) and costs arm 2 about 1.2 points of pair order (JL2 80.6 -> 79.4;
  the R >= 6400 cell turns into a kill cell). A plausible confound: in field data (R, N) high ISO means low light, slower shutter and
  more shake, so noise predicts softness there without measuring focus. The tripod stacks cannot show shake. The de-biased form is
  the clean one and is my candidate.
- **Reading biases (measured at fixed blur, table 3.1):** the SNR readings (tdf, tdm, tdfT, tdfF) need the correction; they are
  unbiased in shared *power*, not as SNRs. The derived slope -0.602 log10 per Ln matches tdm (-0.56 [-0.90, -0.31]); tdf is flatter
  (-0.35) because the fine band hits its z floor. Only fa_p needs none. RAW Edge Width and raw_cut are noise-biased too.
- **BETA.** The stacks' human-derived in-focus floor F grows with noise: log2 F = 0.04 + 0.47 Ln, CI [0.16, 0.81] (59 stacks): the
  owner's pair picks at high ISO cannot see finer than this. The shipped 0.12 (field best-frame slope, no labels) lies just below this CI. With BETA 0.47 the de-biased arms become lenient past 6 px (12 % sharp-or-likely, 79-83 % very soft past 12 px:
  2 criteria fail) and better near focus (65 % sharp at D < 3 px). **Owner decision:** BETA 0.47 (noise sets the 100 % limit, as the
  owner described, measured on his own picks) or 0.12 (stricter at high ISO, passes the share criteria).

## 6. Wiener / Box Shrink dependency (job 4)

- k-dependent readings: only the RAW Box grey readings fa_p, fa_tile75, es_n50, fa_tiles (no-edge state) above sn_ref 1.70, and box_mb
  / box_es_dirs where read on the RAW grey. Not dependent: ew_*, tdf / tdm / raw_td, raw_cut, lum_*, the class map, the router, sn_ref.
- All final numbers above use k 1 (the review's recommendation). k 1 vs HEAD's Gemini k on the audit: fa_tile75 coverage 40 -> 59 %,
  hard AUC 0.866 -> 0.891, N AUC 0.735 -> 0.853; es_n50 hard 0.753 -> 0.837; merged25 order unchanged (81.4 vs 81.3 %), but at k 1
  merged25 turns R52_0805 (owner: soft) sharp at S 99 because it gains an edge tile.
- k 2 for es_n50 at >= 6400: collected for P, R, diag (`k1_extra.json`), stacks and N in the review's `arms.json`; not run through the
  fits (the review found +0.04 AUC for es_n50 and -0.03 for fa_tile75 on the same frames: no clear win). Re-run: `MAGPIE_EAGLE_K=k2`.

## 7. Bounded build plan (job 5; for magpie to brief sparrow)

Scope: the candidate only (single Joint Level, de-biased, calibrated). No router in the score.

**Step 0, sample first (stop and report):** sparrow extends `analysis-scripts/pairval/validate.py` with a `--joint` option that calls
the new runtime function on the stored readings of 3 H, 3 C stacks and 2 P bursts and checks u equal to `fit.py`'s full model to
1e-9; requires the Box Shrink revert (k 1) to be merged first.

1. **Python, `field/merged.py`** (new function, `MODEL_V` bump, e.g. `merged27`): `joint_level(features)` -> u from the frame's own
   readings: median fill + missing flags, standardise (mu, sd from the fit), de-bias (fixed slopes from the fit: SNR -0.602 derived,
   the rest measured), ridge weights, calibration (c0, c1). Constants exported by `fit.py` as one JSON block pasted into the module.
   `burst_explain` keeps its interface; u_abs = u, rank by u, S and bands as today; caps: motion, SN_MAX; no-edge cap kept (single
   model). One-shot test in the commit.
2. **Python, `field/rawgate.py` / `pairscore.py`**: pass raw_cut, ew_s / ew_state, fa_tiles and the Detail SNR to the joint input
   everywhere (fixes the Pair Rating mismatch of 5bf).
3. **sharplib**: nothing new for the candidate (all inputs exist). If the owner wants the router as a display layer: port
   `sharp_raw_classmap` (C++ spec and vectors in `proto/2026-10-20-pp-vectors.py`) and the router rule (a dozen lines) to C++;
   that is optional and separate.
4. **Docs**: ALGORITHMS.md row Joint Level *(proposed)*; STATUS.md.
5. **Acceptance before merge (owner rule)**: woodpecker reruns `validate.py` from the RAWs at the branch (fresh, no frozen file): the
   tables of section 4 plus the diag list, and the owner sees section 4.4 before the merge.

## 8. Checked, derived, inferred

- Checked numerically: every number above, from readings recomputed from the RAWs (collector reproduces the level study's readings to
  0); one-shot equality (0 difference) for every Joint Level arm; the k 1 arm replaced the RAW Box readings on 1274 of 1467 frames.
- Derived: the SNR noise slope -0.602 log10 per Ln (checked against tdm -0.56); the SNR size slope +0.30 log10 per doubling (measured
  +0.14..+0.27 on centred shrinks of non-uniform content); that the Band Ratio cancels noise and contrast.
- Inferred (agent): scene grouping; the cause of the diag failure (low-contrast content floor, not box size, not noise); the field
  confound behind the direct Ln term (shake at high ISO); that the router's texture lean comes from the coherence test.
- Not tested: aperture (all stacks f/5.6); motion on stacks; the 66 non-local N frames; Subject-mode masks.

## 9. Remaining

- The router's coherence rule against owner labels (needs owner content labels, not mine).
- Band Ratio as a proper unbiased ratio from raw_td (S_f / S_m with its SE) instead of tdf - tdm with the z floor.
- A level test on field frames with owner levels at ISO 3200-6400 on small boxes (the diag disagreement): more owner grades of that
  kind are the only way to resolve it.
