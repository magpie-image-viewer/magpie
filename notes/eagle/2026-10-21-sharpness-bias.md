# Sharpness bias: every score reading on EDGE + TEXTURE tiles only (eagle, 2026-10-21)

Brief (magpie, for the owner): "We want there to be a bias towards sharpness, so if the segment of the crop is completely
blurred - it gets rejected, and we focus on where the actual texture/edges lie." Every merged14n reading (Box Edges fa_p,
fa_tile75, es_n50, RAW Edge Width x_E, Detail SNR tdf / tdm, the cutoff as a candidate) is read only on EDGE + TEXTURE tiles of
the 5az class map; FLAT, DEFOCUS, COARSE and SAT tiles are rejected. Measure the absolute score and level, the pairs, and the
backfocus risk, on the AF box and on the Subject ROI.

Labels:

- **Human:** the owner's pair picks (H, C, P, R, V1 + V2, scratch copies); the near-miss grades N and the local part of the 854
  set G (revived as supplementary labels, owner 2026-10-20); the owner's level words W on stack 9641-9670.
- **Human-derived:** u_geo, a geometric through-focus fit to the owner's picks (`ugeo.json`, 5ak). The brief calls these stacks
  agent-derived. The record (5ak, 5ao) labels this file human-derived; the agent-derived card-sweep u (0x4058 tag) is not used
  here.
- **Not labels:** the class maps and the subject masks (YOLO11m-seg, a model). The content words are **agent** descriptions.
- The low-ISO state's picks were not read.

## 1. Answer

- **R52_0501: the background drags the crow by about 10 points, but the class map cannot remove the drag; the subject mask
  can.** Shipped merged14n, camera AF box: S 66.4, *likely*. With the readings on EDGE + TEXTURE only, the frame alone reads
  S 67.7 (+1.3), still *likely*. On the crow's subject mask (merged14n readings, no bias) it reads S 76.9, *sharp*. The
  difference comes from out-of-focus branch edges inside the box. The class map keeps them as EDGE, because DEFOCUS needs a
  blur of at least twice the target's own sharpest content. The subject mask leaves them out.
- **On the AF box the bias is unsafe, and the failure is in the owner's own burst.** In R52_0491-0517 the focus sweeps through
  the scene. On R52_0495-0497 the focus sits in front of the crow: a twig in the box top right is sharp and the crow is soft
  (u_geo 3.5-4.1 log2 px against 1.7 at the burst best). The class map correctly calls the crow DEFOCUS and the twig EDGE /
  TEXTURE. The biased reading then reads the twig: R52_0497 goes from S 24.6 *very soft* to S 79.7 *sharp* and becomes the
  burst's best frame, and R52_0501 drops to S 63.6.
- **Absolute level against the owner (N + G, 230 frames, 162 owner-sharp, camera AF box):** the bias moves nothing beyond
  noise. Shipped weights: AUC +0.008 [-0.031, +0.046], level accuracy +5.7 [-1.5, +15.4] points, owner-sharp at soft or below
  -2.5 [-9.2, +2.4] points. The Subject ROI alone does move it: level accuracy +11.3 [+1.4, +25.4] (shipped weights), AUC
  +0.057 [+0.007, +0.095] (refit). Inside the mask the bias costs: AUC -0.028 [-0.048, -0.009] against the plain ROI (refit).
- **Pairs: the full bias fails the pre-registered kill on the judged crops.** Set P: -6.4 [-13.9, -2.0] by scene. Its Detail
  SNR part is the loser (H -2.3, P -4.3); the per-area SNR rises when flat area leaves, as in 5az. The box-terms-only variant
  is neutral: crops +0.3 [-0.9, +1.5], AF box +0.0 [-2.3, +2.2].
- **Backfocus guard (u_geo stacks, frames at least 1 log2 off the stack best, 109 frames, 36 stacks):**
  - AF box: the bias lifts S by 10 or more on 15 frames (13.8 %, 5 stacks), and puts 33 frames above their u_geo level against
    25 for merged14n.
  - FLAT-only rejection is no cure. It lifts 14 frames (4 stacks); removing the sky raises the per-area readings of a
    sky-dominated ISO 25600 stack (R52_9768: S 41 -> 97).
  - The Subject ROI alone lifts no frame by 10 and cuts the over-rated frames from 25 to 13. The bias inside the mask adds 3
    lifts (1 stack, a 192 px box at ISO 25600).
- **Recommendation: do not ship the sharpness bias, on either target.** What the owner wants on R52_0501 is the Subject target,
  already shipped: it reads the crow, not the branches, and needs no tile rejection. Keep the class map as a display layer (5az).
  Section 7 gives the "not in focus here" rule, the constants and the kill rules, for the record and for a re-test.

## 2. The measurement problem

Target: a camera AF box (or a subject mask) on a Bayer window. Per green plane, in DN above black, on the G1 grid:
G1 = h_t * scene + n1 and G2 = (h_t * scene)(x + d) + n2. The noise is var = a m + b, and n1 and n2 are independent. h_t
differs from tile to tile: the subject at blur u, the background at its own depth, a twig in front at a third.

The score wants u, the blur at the subject. The sharpness bias assumes that the sharpest content in the target is the subject.
That holds when the subject is the nearest-to-focus thing in the box. It fails when something else in the box is closer to the
focus plane:

- a twig in front: front focus;
- a background behind: back focus.

Then the rejection keeps the wrong content. It is the selection rule's failure (5d, sharpest region), now on tiles. A second
mechanism: Detail SNR and fa_p are per-area readings. Removing FLAT tiles raises them on every sky-heavy box, a content-
dependent offset that the stage-B fit (made on whole-target readings) does not know.

## 3. The readings (`notes/eagle/proto/2026-10-21-sb-readings.py`)

Each box term is moved by the change the class mask makes through one code path. The control (mask = the whole box) then
reproduces the shipped value exactly:

| reading | biased value | control parity (mask = whole box) |
|---|---|---|
| fa_p | logit p' = logit p + logit p_foc - logit p_full (subject-mode mask features `sharp_mask_ex`, all tiles, no occluder rejection, through the box contrast model with the Diffraction Correction) | by construction |
| fa_tile75 | t' = t + t_foc - t_full (heatbox 160 px tiles covered at least half by the set, q75, Diffraction Correction) | t_full = t_box to 2.2e-8 |
| es_n50 | n' = n x n_foc / n_full (subject-mode es_n50) | n_box = shipped exactly |
| x_E | x' = x + x_foc - x_whole (RAW Edge Width, core re-chosen inside the set) | x_whole = shipped to 5.7e-14 |
| tdf, tdm | the Detail SNR inside the set (absolute, as the 5az F arm) | - |

On the JPEG box (below sn_ref 1.70) the box terms take the same moves measured on the embedded JPEG grey of the same region.
The mask path and the box path differ by a level (R52_0501: p_full 0.369 against p_box 0.348). Hence the deltas: an arm that
mixes the paths would carry that offset into the score.

Sets: SB = EDGE + TEXTURE; SB-NF = every class but FLAT and SAT (FLAT-only rejection); -ROI = inside the subject mask
(subject.segment_box on the AF box, subject_cpu.full_mask, roi.candidates: the runtime's Subject ROI). The mask is cut to the
AF-box window that pass 1 saved; the runtime's Subject target reads the ROI's own bounding box. m14n-ROI moves every term from
the whole box to the whole mask; SB-ROI to the mask's EDGE + TEXTURE tiles.

"Not in focus here" state per frame, from the target's n tiles:

- k(n) = max(4, n p0 + 3.1 sqrt(n p0) + 1), with p0 = 0.01. This is the 99.9 % quantile of the EDGE + TEXTURE count that
  noise alone gives; the measured per-tile false rate is 0.4-0.9 % (5az).
- focus: n_et3 >= k(n), where n_et3 counts the EDGE + TEXTURE tiles not proven 3 px or wider (2^y_lo < S_ABS).
- nif: n_et3 < k(n) and n_blur3 >= k(n), where n_blur3 counts the detected tiles (z_m >= 3) proven 3 px or wider. The target
  is ranked on its whole-target readings and its level is capped at soft (S <= 44.9).
- noev: neither. Whole-target readings, no cap; the Empty Target rule decides emptiness.

The class map's own DEFOCUS rule is relative (at least max(3 px, 2 s_ref)). A fully blurred target therefore has almost no
DEFOCUS tiles: its blurred content reads EDGE / TEXTURE. With the relative counts the state never fired on 3177 frames. The
absolute 3 px counts fire on 1 of 1011 new frames, 1 of 1380 crops, 10 of 786 AF boxes and 8 of 725 Subject ROIs. The cap's
own effect was not run as a separate arm (it touches at most 10 frames per cache); a target with nothing narrower than 3 px
is expected to score S <= 30 anyway (derived, not checked).

## 4. Task 1: R52_0501 and its burst (card 2026-10-16, 101EOSR5, ISO 2500, f/5.6, 760 x 846 px AF box)

Burst = the af_field table's own (R52_0491-0517, 27 frames). Set C's pick window R52_0495-0506 lies inside it. Harness parity
with af_field merged14n on this burst: 0501 S 66.4 / 66.4.

R52_0501, the readings (camera AF box, pass 1 decode):

| reading | merged14n | EDGE + TEXTURE (SB) | subject mask (m14n-ROI) | mask EDGE + TEXTURE (SB-ROI) |
|---|---|---|---|---|
| fa_p | 0.347 | 0.418 | 0.601 | 0.583 |
| fa_tile75 | 0.2424 | 0.2380 | 0.2519 | 0.2453 |
| es_n50 | 0.1869 | 0.1892 | 0.1967 | 0.1982 |
| x_E | -0.246 | -0.117 | +0.058 | +0.037 |
| tdf / tdm | 2.65 / 3.80 | 2.87 / 4.06 | 2.85 / 4.07 | 2.83 / 4.07 |
| S, frame alone (shipped stage B, C 0) | **66.4 likely** | **67.7 likely** | **76.9 sharp** | 73.9 likely |

Tiles in the AF box: flat 165, defocus 72, coarse 88, edge 180, texture 138, sat 3. Inside the crow mask: flat 59, defocus 38,
coarse 50, edge 84, texture 85.

The burst (S and level; ship = shipped merged14n weights, fit = the AF-box refit held out by scene):

| frame | u_geo (log2 px) | m14n ship | SB ship | SB-NF ship | m14n-ROI ship | SB-ROI ship | m14n fit | SB fit |
|---|---|---|---|---|---|---|---|---|
| R52_0495 | 4.05 | 10.8 v | 28.4 s | 11.8 v | 5.6 v | 5.4 v | 18.8 v | 38.1 s |
| R52_0496 | 3.80 | 16.8 v | 49.9 L | 16.7 v | 6.3 v | 6.3 v | 22.4 v | 51.5 L |
| R52_0497 | 3.49 | 24.6 v | **79.7 S** | 23.1 v | 8.0 v | 8.2 v | 26.4 v | 65.4 L |
| R52_0498 | 3.09 | 23.5 v | 25.5 v | 25.1 v | 12.1 v | 12.6 v | 29.9 s | 29.9 s |
| R52_0499 | 2.56 | 25.9 v | 24.2 v | 27.4 v | 30.2 s | 29.4 s | 36.8 s | 31.7 s |
| R52_0500 | 1.74 | 44.2 s | 38.4 s | 43.8 s | 63.7 L | 59.9 L | 51.9 L | 42.8 s |
| R52_0501 | anchor | 66.4 L | 63.6 L | 67.3 L | **76.9 S** | 73.9 L | 64.3 L | 58.5 L |
| R52_0502 | 1.75 | 66.3 L | 65.5 L | 65.0 L | 48.9 L | 51.8 L | 59.8 L | 59.1 L |
| R52_0503 | 2.70 | 50.0 L | 50.4 L | 46.0 L | 21.5 v | 21.9 v | 48.2 L | 48.3 L |
| R52_0504 | 3.29 | 33.9 s | 33.8 s | 30.2 s | 16.7 v | 14.6 v | 37.6 s | 40.9 s |

The other 17 frames are very soft in every arm. R52_0501 is the window's reference frame: the owner's anchor picks compare
it, synthetically blurred, with the other frames, and the next-best frames by u_geo are 0500 and 0502 (1.74, 1.75). Overlays
(scratch `sb/shots/pp-crow-R52_0497.png`, `pp-crow-R52_0501.png`; **agent** description): on 0497 the bud and twig at the top
right are crisp and the crow and the thick branch are blurred.

## 5. Task 2: absolute level against the owner (camera AF box; HUMAN grades)

Frames: N 134 local (96 sharp, 34 slight, 4 soft; 10 bursts), G 96 local (66 sharp, 17 slight, 13 soft; 11 bursts), W 6.
They are scored in their af_field bursts. "fit" is the AF-box refit, with a burst that shares frames with a fit-set window
scored by the fit that leaves those scenes out. Level accuracy: sharp / slight / soft / very soft against sharp / likely / soft
/ very soft. V has no level answers: the validation set holds pair picks only, so there are no V levels.

| arm | weights | N AUC | G AUC | N+G AUC | N+G level acc % | owner-sharp at soft or below (of 162) | at very soft | W acc (6) |
|---|---|---|---|---|---|---|---|---|
| m14n (shipped) | ship | 0.722 | 0.704 | 0.704 | 42.2 | 41 | 21 | 5 / 6 |
| SB | ship | 0.763 | 0.689 | 0.712 | 47.8 | 37 | 20 | 4 / 6 |
| SB-box (fa_p, tile75, es_n50 only) | ship | 0.760 | 0.699 | 0.716 | 46.1 | 39 | 19 | 5 / 6 |
| SB-NF (FLAT-only rejection) | ship | 0.722 | 0.702 | 0.701 | 41.7 | 41 | 20 | 3 / 6 |
| m14n-ROI (subject mask) | ship | 0.752 | 0.679 | 0.696 | 53.5 | 32 | 21 | 3 / 6 |
| SB-ROI | ship | 0.737 | 0.682 | 0.689 | 52.6 | 33 | 21 | 4 / 6 |
| m14n | fit | 0.702 | 0.671 | 0.694 | 49.1 | 15 | 1 | 3 / 6 |
| SB | fit | 0.724 | 0.643 | 0.701 | 50.9 | 16 | 1 | 2 / 6 |
| m14n-ROI | fit | 0.772 | 0.689 | 0.750 | 48.3 | 21 | 1 | 3 / 6 |
| SB-ROI | fit | 0.744 | 0.657 | 0.722 | 43.5 | 18 | 2 | 1 / 6 |

Paired differences, N + G, burst bootstrap (21 bursts) 95 % CI:

| comparison | weights | AUC | level accuracy (points) | owner-sharp at soft or below (points) |
|---|---|---|---|---|
| SB - m14n | ship | +0.008 [-0.031, +0.046] | +5.7 [-1.5, +15.4] | -2.5 [-9.2, +2.4] |
| SB - m14n | fit | +0.008 [-0.028, +0.037] | +1.7 [-5.0, +8.5] | +0.6 [-1.5, +3.0] |
| SB-box - m14n | ship | +0.012 [-0.007, +0.042] | +3.9 [-0.6, +11.6] | -1.2 [-5.4, +1.6] |
| SB-NF - m14n | ship | -0.003 [-0.029, +0.011] | -0.4 [-3.8, +2.4] | +0.0 [-2.6, +3.5] |
| m14n-ROI - m14n | ship | -0.008 [-0.050, +0.041] | **+11.3 [+1.4, +25.4]** | -5.6 [-15.1, +2.7] |
| m14n-ROI - m14n | fit | **+0.057 [+0.007, +0.095]** | -0.9 [-7.5, +6.3] | +3.7 [-0.5, +8.4] |
| SB-ROI - m14n-ROI | ship | -0.008 [-0.029, +0.004] | -0.9 [-3.1, +1.6] | +0.6 [-1.7, +4.0] |
| SB-ROI - m14n-ROI | fit | **-0.028 [-0.048, -0.009]** | -4.8 [-9.8, +0.0] | -1.9 [-5.1, +0.0] |

What the table shows:

- **The bias does not fix merged14's weak spot.** On the full park tables the weak spot was 11 of 129 owner-sharp frames at
  very soft (5ao). On the local N it is 2 of 96 with shipped weights, before and after. On the local G, shipped merged14n puts
  19 of 66 owner-sharp frames at very soft, and the bias leaves 18. The cause is the absolute stage on AF boxes, not the
  background. The AF-box refit of stage B brings it to 1 of 162 (N + G), at an AUC of 0.694 and park shares of 5.7 % very
  soft. This is a separate question; it is noted here, not tested.
- **W (stack words):** shipped merged14n gets 5 of 6. The biased arms move R52_9655 (owner: sharp) to likely.

## 6. Tasks 3 to 5

### Pairs, held out by scene (task 3)

Agreement against the owner's picks (HUMAN), LOSO refit on H, C, P, R; V1 + V2 scored with the all-rows fit; the scene-
bootstrap 95 % CI of the paired difference. Full tables: scratch `sb/final2/pairs-*.md`.

| target, arm minus ref | fit sets | H | C | P | R | V | < 1600 | 1600-5000 | >= 6400 |
|---|---|---|---|---|---|---|---|---|---|
| crops, ref m14n 80.3 | | 82.9 | 91.6 | 95.7 | 72.2 | 70.8 | 87.4 | 81.3 | 78.7 |
| crops SB | -1.5 [-3.9, +0.7] | -2.4 [-7.9, +1.2] | +0.0 | **-6.4 [-13.9, -2.0]** | -0.6 | +1.4 | -2.3 | -1.1 | -1.5 |
| crops SB-box | +0.3 [-0.9, +1.5] | +0.1 | -0.3 | +4.3 [+0.0, +8.8] | +0.6 | +4.2 [+0.0, +10.0] | -0.8 | -1.1 | +1.0 |
| crops SB-td | -1.3 [-3.7, +0.7] | -2.3 | +0.3 | -4.3 [-10.7, +0.0] | -0.4 | +0.0 | +1.1 | -1.2 | -1.7 |
| crops SB-NF | -1.4 [-3.9, +0.6] | **-3.5 [-9.2, -0.4]** | -0.9 | -2.1 | +1.0 | +1.4 | -1.9 | +0.5 | -2.1 |
| AF box, ref m14n 73.0 | | - | 89.6 | 80.6 | 66.8 | 68.1 | 83.6 | 75.8 | 63.5 |
| AF SB | -0.3 [-3.3, +2.6] | - | -1.9 | +0.0 | +0.2 | -2.8 [-12.9, +5.1] | -1.6 | -1.1 | +1.4 |
| AF SB-box | +0.0 [-2.3, +2.2] | - | -2.8 [-9.0, +0.0] | +2.8 | +0.9 | -4.2 [-14.1, +4.0] | -0.8 | -1.5 | +2.3 |
| AF SB-NF | -0.9 [-2.7, +0.9] | - | **-1.3 [-3.1, -0.2]** | -5.6 | -0.6 | -1.4 | **-1.6 [-3.1, -0.4]** | **-2.8 [-5.7, -0.5]** | +1.8 |
| ROI, ref m14n-ROI 74.7 | | - | 91.5 | 83.3 | 68.4 | 66.7 | 82.8 | 78.2 | 65.8 |
| ROI m14n (AF box) | -1.7 [-4.4, +0.4] | - | -1.9 [-3.6, +0.0] | -2.8 | -1.6 | +1.4 | +0.8 | -2.4 | -2.3 |
| ROI SB-ROI | +0.2 [-1.0, +1.3] | - | +0.9 [+0.0, +2.1] | +0.0 | -0.1 | -4.2 [-14.3, +4.4] | -0.8 | -0.4 | +1.4 |

V per ISO band (pairs / bursts 49 / 13, 20 / 6, 3 / 1):

- AF SB: +4.1, -15.0 [-36.8, +0.0], -33.3.
- SB-ROI against m14n-ROI: +2.0, -10.0 [-19.0, +0.0], -66.7.

The V >= 6400 cell is one burst and three pairs: its bootstrap is degenerate, a point, and it is entirely below 0 for AF SB and
SB-ROI.

Kill rule (a scene CI entirely below 0 in any set or band):

- **killed:** crops SB (P); crops SB-NF (H); AF SB-NF (C, < 1600, 1600-5000).
- **formally killed on the degenerate one-burst cell:** AF SB, SB-ROI (V >= 6400).
- **not killed, no gain:** SB-box on both targets; SB-ROI otherwise.

The Subject ROI against the AF box (+1.7 overall, C +1.9) is the only consistent gain. It is merged14n's own readings on the
mask, the shipped Subject target.

### Backfocus guard (task 4)

u_geo stacks with a single camera AF box: 37 stacks, 242 frames, all in set C (H has no AF box). A frame counts as out of focus
when its u_geo is at least 1 log2 above the stack best (blur at least 2x). "Above u_geo level": the arm's level is better than
the level of S_geo = 100 x 2^-max(0, u_geo - u_lim). LOSO fits.

| frames >= 1 log2 off focus (109, 36 stacks) | S up >= 10 (frames, stacks) | S up >= 5 | above u_geo level: ref / arm | at sharp or likely: ref / arm |
|---|---|---|---|---|
| SB vs m14n (AF box) | 15 (13.8 %), 5 | 23 | 25 / 33 | 19 / 23 |
| SB-NF vs m14n (AF box) | 14 (12.8 %), 4 | 34 | 25 / 33 | 19 / 25 |
| m14n-ROI vs m14n | 0, 0 | 4 | 25 / 13 | 19 / 5 |
| SB-ROI vs m14n-ROI | 3 (2.8 %), 1 | 7 | 13 / 15 | 5 / 5 |

At >= 2 log2 off focus (45 frames): SB 3 lifts (2 stacks), SB-ROI 1, m14n-ROI 0.

The lifts come from two stacks and two mechanisms:

- **Front focus on the owner's crow (C window R52_0495):** 0495-0497 lift by 19-39 points. The subject mask reads them at
  S 10-13.
- **ISO 25600 card stack R52_9765-9776:** a dark bird on a perch against flat sky (**agent** description; overlay
  `sb/shots/pp-100EOSR5-R52_9768.png`). Removing the 367 FLAT tiles raises the per-area readings: whole-box tdf 0.58 against
  1.21 on EDGE + TEXTURE. Frames 1.2-1.9 log2 off focus then read S 60-85 (SB) and 74-97 (SB-NF), against 33-49. The subject
  mask reads 22-36. This is an existing blind spot (5ak: ISO 25600 C stacks score 100 on 4-8 px best frames), and the
  rejection widens it.

**So the AF-box version is unsafe, the FLAT-only version is unsafe, and only the subject mask removes the risk.** The bias adds
little on top of the mask, and that little is harm (absolute AUC -0.028).

### Level shares, local park frames (task 5; 758 frames of park1 / park30sep on the AF box; no labels)

| arm | ship: sharp / likely / soft / very soft % | fit |
|---|---|---|
| m14n | 29.8 / 29.6 / 18.5 / 22.2 | 33.6 / 46.2 / 14.5 / 5.7 |
| SB | 33.6 / 29.8 / 18.3 / 18.2 | 34.6 / 48.2 / 12.3 / 5.0 |
| SB-NF | 30.6 / 29.2 / 19.8 / 20.4 | 34.0 / 46.2 / 13.7 / 6.1 |
| m14n-ROI | 35.4 / 27.3 / 17.2 / 20.2 | 27.7 / 46.4 / 17.4 / 8.4 |
| SB-ROI | 31.8 / 29.8 / 20.1 / 18.3 | 24.8 / 50.8 / 17.0 / 7.4 |
| owner's expectation | about 30 / 41 / 14 / 15 | |

These are 758 of the 7958 park AF-box frames: the ones on the local disk, in partial bursts. The full-table merged14 shares
were 31.6 / 27.5 / 16.4 / 24.5 (5ao). The bias moves about 4 points from very soft to sharp with shipped weights. None of the
arms reaches the owner's likely share of 41 with shipped weights; that gap is in the stage-B calibration, not in the tile
selection.

## 7. Recommendation and constants

- **Ship: nothing in the score.** Not the AF-box bias, not the FLAT-only rejection, not the bias inside the subject mask.
- **For the owner's case:** the Subject target (T or AutoSubject, Subject mode) is the reading that removes the background:
  R52_0501 S 76.9 *sharp* in this prototype. Magpie should confirm it with the runtime's Subject mode on R52_0501. The
  prototype cuts the mask to the AF-box window; the runtime reads the ROI's own box.
- **Display:** keep the class map as a layer (5az section 6). It shows the owner tile by tile what the AF box holds.

"Not in focus here", for the record:

- Minimum in-focus tile count k(n) = max(4, 0.01 n + 3.1 sqrt(0.01 n) + 1): 9 tiles for a 224-tile window, 15 for 600.
- State nif when fewer than k(n) EDGE + TEXTURE tiles are narrower than 3 px and at least k(n) detected tiles are proven 3 px
  or wider.
- Reading: the whole-target readings, the level capped at soft.
- It fires on about 1 % of frames or less, where S should already be at most 30 (derived). So it is a guard, not a score
  change. The class
  map's relative DEFOCUS rule cannot serve as the not-in-focus test: a uniformly blurred target has no DEFOCUS tiles.

Version names (proposed, not to ship now):

- reading set: "Focus Tiles" *(proposed)*;
- score arms: `merged15sb` (AF-box bias), `merged15sbr` (inside the subject mask);
- class map: `SHARP_CLASSMAP_VERSION 2`, if the fields below are exported. Any stored reading needs GATE_V g20 and CACHE_V c21.

C++ classmap spec (5az section 7) coverage:

- It covers the class map, the edge, texture and defocus families, the push-pull, the masked Detail SNR (tdm_F, tdf_F) and the
  masked cutoff (cut_F).
- It does not cover:
  1. `focus` family: RAW Edge Width with the core re-chosen inside EDGE + TEXTURE (x_F, y_F, se_F; here xF). Also `nf` (every
     class but FLAT and SAT).
  2. the counts `n_et3`, `n_blur3`: per-tile `y_lo` exists in `sharp_classmap_tile`, so these are two sums.
  3. a raster of a class set onto the RAW Box grey and the JPEG grey (grey px x = ox + 2 j - crop_x - Rd_x0), so that the
     box terms can be read by `sharp_heatbox_edge_map` (tiles covered at least half) and `sharp_mask_ex` (es_c50, es_n50,
     ob_q25 into the contrast model). Also the same-path delta rule of section 3.
- Amendment: add items 1 and 2 to `sharp_classmap_result` (`sharp_classmap_family focus; int32_t n_et3, n_blur3;`). Add
  `sharp_classmap_paint(tiles, n, class_mask_bits, origin_xy, crop_xy, region_xy, uint8_t *mask, w, h, stride)`. Only needed if
  a re-test passes; the display layer needs version 1 only.

Pre-registered kill rules for the grown V (any re-test of SB-box, SB-ROI or another tile-selection arm; V scored with the all-
rows fit, never fitted):

1. Kill if the arm minus its reference (m14n on the same target; m14n-ROI for a mask arm) has a scene-bootstrap 95 % CI
   entirely below 0 in any set, or in any ISO band holding at least 3 V bursts.
2. Kill if V overall is below -2.0 points.
3. Kill if the u_geo backfocus count (S up by 10 or more on frames at least 1 log2 off focus) exceeds the reference's by more
   than 2 frames, or touches more than 1 stack.
4. Kill if N + G (or a grown graded set) gives an AUC or level-accuracy difference with a 95 % CI entirely below 0.
5. Ship only with a gain: fit sets +1.0 point or more, and N + G AUC +0.02 or more, with neither CI below 0.

## 8. Derived, checked, cited, guessed

- **Checked numerically:**
  - control parity (es_n50 exact; x_E 5.7e-14; tile q75 path 2.2e-8);
  - the harness against af_field merged14n on 1011 frames (median |dS| 0.14). Fifteen level mismatches come from one auto-ISO
    burst that straddles 1250 / 1600: the harness picks the box source per burst, the runtime per frame.
  - the crow's front-focus geometry from the EXIF focus distance (0495-0497 at 24.3-25.2 m against 26.9-27.9 m for
    0500-0502) and u_geo.
- **Derived:** k(n) from a binomial null with p0 = 0.01. Why the relative DEFOCUS rule cannot flag a uniformly blurred target:
  S_DEF scales with the target's sharpest content.
- **Measured, not label-checked:** the subject masks (YOLO; 711 of 772 AF-box frames and 964 of 1011 new frames got an ROI).
- **Guessed:** none of the numbers above. The C++ field list is a design.
- **Multiple comparisons:** 9 arms x 3 targets. The single significant gain is the ROI itself (accuracy +11.3, AUC +0.057 on
  refit); the significant losses are the kills listed.

## 9. Files

Prototypes (`notes/eagle/proto/`, PROTOTYPE, not runtime code):

| file | what it does |
|---|---|
| `2026-10-21-sb-score.py` | pass 1 for af_field bursts (crow, N, G, W, local park): the merged14 inputs on the AF box, the window .npz, the JPEG grey, the EXIF row |
| `2026-10-21-sb-prep-pairs.py` | JPEG greys and EXIF rows for the cached pair frames of 5az |
| `2026-10-21-sb-roi.py` | the runtime's Subject ROI on the plane grid of each AF-box window |
| `2026-10-21-sb-readings.py` | pass 2: every reading on the whole box, EDGE + TEXTURE, non-FLAT, and the ROI, with the parity controls and the 3 px counts |
| `2026-10-21-sb-eval.py` | pass 3: crow, absolute level (N, G, W, park shares), pairs, backfocus |

Rerun (local roots, `taskset -c 4-11`, scratch `<magpie-data>/eagle-pushpull/sb`; outputs in `final2/`):

1. Run af_field on the local park folders and the two symlink folders (crow R52_0491-0517, stack 9641-9670), with `--no-rgd`.
2. Run `sb-score.py` with `--dir` maps, then `sb-prep-pairs.py` on both pair caches.
3. Run `sb-roi.py` on the AF caches.
4. Run `sb-readings.py` on the five caches (with `--roi` for the two ROI runs).
5. Run `sb-eval.py --what crow|abs|pairs|backfocus` (`--target roi` for the ROI absolute table).
