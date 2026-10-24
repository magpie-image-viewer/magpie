# Eye-box conflict: why stacks + N and the owner's diag verdicts disagree, and what closes part of it (eagle, 2026-10-25)

Brief: magpie 2026-10-25. Owner decision "Diag wins" on the conflict in `2026-10-25-joint-level-v2.md` section 7.1: the small
low-contrast eye / face boxes (0031, 0032, 0348, 0491, 1145, 1343, 2193 sharp; 0522 "kinda soft but focused"; 0805 soft) are right.
Find a general mechanism; no constant set, swept or nudged against named frames.

Label sources:
- u_geo on the 59 H + C stacks (823 crops): **human-derived** (owner picks + anchors through the stack geometry).
- N near-miss grades (134 local frames, camera AF box): **human**.
- Pair picks H, C, P, R (2380 decided): **human**.
- Diag verdicts (`testsets/diag-2026-10/CASES.txt`, 50 frames) and the owner grades of card frames 0009-0014 and 0055 (memory /
  debug zips): **human**, checks only, never fitted or tuned to.
- Owner's card `<card EOS_DIGITAL1>/DCIM/101EOSR5` (2286 frames, read in place): **owner statement, card level** ("most shots
  sharp, some motion"), no per-frame grades. `Oct 21 saves` (69): **owner-saved**, not graded.
- Content descriptions of crops (faces, birds, glasses, ...), scenes, the co-focal window check: **agent**.

Code and data: `magpie-data/eagle-eyebox/` (scripts run by path, RAWs and the card read only, nothing copied). Steps: `a_profile.py`
(JL contributions and cross-spectrum descriptors per group), `b_shape.py` + `c_eval.py` (free-slope spectral shape fit), `d_scale.py`
(u_geo px scale from within-stack spectral ratios), `h_readings.py` (single readings incl. content-normalised), `collect_sub.py` +
`i_sub.py` + `j_slopes.py` (stack sub-windows: content floor and fixed-blur content slopes), `k_cnorm.py` (Content-SNR de-bias),
`n_bound.py` (Line Bound), `o_aug.py` (Content Augmentation), `collect_vlw.py` + `q_vlw.py` (Verified Line Width), `p_combo.py`
(candidate), `collect_card.py`, `m_card.py`, `s_cardtab.py` (card and saves), `r_pick.py` (grading list). Prototype:
`notes/eagle/proto/2026-10-25-verified-line-width.py`. Every acceptance table is fit2's harness (JL v2 run), held out by scene,
readings re-measured from the RAWs at main d5594b9 (eagle-jl2/frames2.json); u_ho of every arm in `u_ho_*.json`.

## 1. Answer

1. **Mechanism: content, not noise and not the limit.** The level readings that carry the Joint Level (raw_cut, es_n50, fa_tile75; also
   tdf / tdm) measure how much high-contrast fine structure a box holds, and an in-focus face box holds little: its low-band shared
   SNR is a decade below the stacks' in-focus crops, its spectrum is steep from the lowest band on (alpha 3.5 vs 2.4), and it has no
   thin high-contrast lines (twigs, rims, text). Proven on owner-anchored data without faces: **in-focus stack frames cut into
   160 px windows read 26 % as soft as the owner-sharp eye boxes** (JL u > 2.14), and the least-content third of those windows reads
   +0.6 octave blurrier than its own crop at the same blur. On the owner's card the JL v2 reads 50 % of 2285 frames very soft (owner:
   mostly sharp); the boxes it reads sharp are almost all glasses rims (agent visual check).
2. **The fit extrapolates (hypothesis 2, counts):** 0 of 59 stacks and 0 of 13 N bursts hold a face or skin (agent visual labels);
   stack crops are 480 px, N boxes median 943 px, the eye boxes 135-284 px. Small low-contrast face boxes are not represented.
3. **The most direct physical reading agrees with the owner.** Line Width (thinnest credible lines, a one-sided PSF bound) puts the
   owner-sharp eye boxes at in-focus stack level (verified q10 1.11-1.53 px vs in-focus stacks 1.30-1.47), 0805 at 1.98 (D 3-6 level),
   and the card at 1.36 median (57 % <= 1.4 px, as the in-focus stacks' 59 %; D 3-6 stacks 5 %).
4. **A general fix closes about half the gap; none reaches the target as a by-product.** Best candidate = **Content Augmentation**
   (co-focal stack sub-windows in the level fit) **+ Band Ratio + verified Line Bound**: stack criteria all pass, hard AUC 0.863, N AUC
   0.761 with N human-sharp 94/2/0/0, 0805 very soft (9), card very soft 50 % -> 11 %. Owner-sharp eye boxes rise from 16-32 to 28-46
   (2193 43 soft, 46 likely without the bound; 0348 / 0491 soft 43 / 44; 0031 28, 0032 36, 1145 34, 1343 34). Cost: H pairs -6.0 [-7.6, -4.6] (kill cell) if
   the same u ranks.
5. **Not explained, and the reason to ask the owner:** a residual ~0.5-1 octave on face boxes and on the card (candidate card: 9 / 32 /
   48 / 11 %; owner-graded card frames read one level below his grade: 0010 sharp -> likely 70, 0014 sharp -> likely 55, 0055 sharp ->
   likely 50). The stacks cannot say whether that is content the windows do not contain, or the owner's level for f/2.8 portraits.
   29 card frames for the owner to grade are listed in section 7.
6. **Recommendation:** do not merge a level change yet. Ask the owner to grade the 29 frames (section 7). Build the candidate for the
   LEVEL only (u_level), keep the JL v2 u for the rank, and accept or kill it on those grades with the criteria of section 6.

## 2. What pulls the eye boxes down (JL v2, de-biased, calibrated; ISO 1600-25600 medians)

JL contribution in octaves of u (+ = reads blurrier), all 59 stacks fitted:

| group | n | u | cut | fa_p | t75 | tdf | tdm | les | miss t75 |
|---|---|---|---|---|---|---|---|---|---|
| stack D < 2 | 32 | 0.97 | -0.82 | -0.06 | -0.25 | +0.17 | -0.08 | -0.61 | -0.42 |
| stack D 3-6 | 59 | 2.22 | -0.62 | +0.01 | -0.05 | +0.10 | -0.06 | +0.05 | -0.42 |
| N sharp (human) | 89 | 1.39 | -0.92 | -0.02 | -0.31 | +0.23 | -0.10 | -0.29 | -0.42 |
| diag owner-sharp eyes | 7 | 2.14 | -0.31 | +0.01 | +0.01 | +0.01 | +0.01 | -0.04 | -0.42 |
| diag 0805 (owner soft) | 1 | 3.21 | +0.19 | 0.00 | +0.12 | -0.11 | +0.05 | +0.24 | -0.42 |

The 1.17-octave gap to in-focus stacks: es_n50 0.57, raw_cut 0.51, fa_tile75 0.26.

Cross-spectrum descriptors (G1 x G2, 40 bins to 0.25 cy/px; medians): low-band SNR log10 3.79 (in-focus stacks) / 3.12 (N sharp) /
2.85 (eyes) / 1.89 (0805); low-band exponent alpha (bins 1-7, MTF-corrected) 2.39 / 2.46 / **3.52** / 2.86; fine-band transfer vs an
alpha-2 in-focus model through the frame's own low band, log10: -0.98 / -0.53 / -1.29 / -1.57.

## 3. Hypothesis 1: content-normalised readings (all measured)

| reading (larger = blurrier) | hard AUC [stack CI] | floor oct | within rho | N AUC [CI] | eyes: pct in D<2 / D3-6 | 0805 pct D<2 |
|---|---|---|---|---|---|---|
| raw_cut | 0.803 [0.75, 0.87] | 0.89 | +0.91 | 0.742 | 0.89 / 0.61 | 1.00 |
| es_n50 | 0.837 [0.73, 0.92] | 0.74 | +0.89 | 0.694 | 0.91 / 0.54 | 0.97 |
| fa_tile75 | 0.891 [0.83, 0.93] | 0.77 | +0.90 | 0.853 | 0.94 / 0.69 | 0.97 |
| Band Ratio (tdm - tdf, z_f >= 3; cover 50 %) | 0.810 [0.72, 0.89] | 1.02 | +0.80 | **0.831** | **0.35 / 0.09** | n/a (fine band undetected) |
| fine transfer vs alpha-2 model | 0.730 | 1.30 | +0.77 | 0.787 | 0.58 / 0.35 | 0.77 |
| low-band alpha | 0.717 | 0.84 | +0.88 | 0.621 | 0.94 / 0.85 | 0.59 |
| free-slope shape fit D (power law x Gaussian blur) | **0.626** | 3.67 | +0.30 | 0.681 | 0.00 / 0.00 | 0.81 |

- **Spectral shape with a free content slope: KILLED** (one frame cannot tell a steep in-focus spectrum from a blurred alpha-2 one on
  real content). It reads the eye boxes D 0 and 0805 D 5, but on the stacks it is nearly blind (hard AUC 0.63, within rho 0.30):
  past the cutoff a disc blur makes an alpha-2 scene look like an alpha-5 power law, and the fit puts defocus into alpha (median alpha
  2.75 -> 4.30 from D < 2 to D > 12). KB 5ac's "joint fit weakly identified" confirmed with numbers.
- **Band Ratio is the content-normalised reading that agrees with the owner** (eyes at the 35th percentile of in-focus stack crops; noise
  and contrast cancel), with the best N AUC of all single readings. Its coverage is the problem: it needs the fine band detected
  (z_f >= 3): 50 % of stack frames, 0805 has none. At ISO >= 6400 a frame without a detected fine band carries no shape reading.
- **Coverage at ISO >= 6400, explicit:** fine band detected (z_f >= 3) on 50 % of stack frames overall and mostly below 6400; Line
  Width (verified or not) is not a usable bound at >= 6400: 17 % of D > 12 px stack frames still have verified q10 <= 1.2 px
  (unverified 36 %); the cross-plane check removes noise ridges but those thin lines are shared by G1 and G2 (inferred: row / column
  pattern noise or other shared structure, KB section 0 rule 5; not tested). The empirical bound at >= 6400 therefore rises to 32-64 px
  (no effect), so the >= 6400 eye boxes (0031, 0032, 2193) get nothing from it.

## 4. Stack sub-windows: the content floor on owner-anchored data

10,699 windows (3 x 3 of 160 px and 2 x 2 of 240 px inside each 480 px crop, every frame of the 59 stacks), runtime code path.
Co-focal check (label-free): a window location counts when its own through-focus peak (fine-band G1 x G2 power) falls on the crop's
in-focus frame: 51 % of windows.
- In-focus (D < 2) co-focal windows (735): JL u minus crop u, median +0.25 (q90 +1.86) at 160 px, +0.08 (q90 +0.58) at 240 px;
  **32 % of 160 px windows read past the sharp band (u > log2 3) and 26 % above the eye boxes' 2.14**.
- By low-band content SNR tercile: +0.61 / +0.05 / +0.10 octave (z_lo: +0.67 / +0.07 / +0.09). The eye boxes sit below the lowest
  tercile edge (z_lo 145 vs 232). alpha >= 3.1 windows alone: u median 0.79 (alpha is not the driver; content SNR is).
- Fixed-blur slopes (frame fixed effects, 1080-1238 windows of 128 frames, frame-bootstrap CI), per decade of low-band content SNR /
  per doubling of window side: raw_cut +0.55 [0.44, 0.64] / +0.21 log2; tdf +0.65 / +0.26; tdm +0.85 / +0.26 log10 (derived +1 /
  +0.30); fa_p -0.05 / +0.03; fa_tile75 -0.02 / +0.01; es_n50 -0.03 / 0.00; Band Ratio -0.20 / 0.00.
- Within-frame spread across co-focal 160 px windows, octaves of blur: raw_cut 0.42, es_n50 0.45, Band Ratio 0.49, fa_tile75 0.52,
  JL u 0.56, tdf 0.77, tdm 1.12, fa_p 1.44.
- Hypothesis 3 (box size): the size part is +0.25 octave at 160 px and +0.08 at 240 px on stack content; it is a minor part of the
  1.17-octave gap. The content part dominates.

u_geo px scale (side finding, `d_scale.py`): the ratio of each frame's G1 x G2 spectrum to its stack's best frame (content cancels)
fitted with a disc MTF gives D_spec / D_geo medians 1.66 (D 1-2), 1.88 (2-3), 2.19 (3-6), 1.66 (6-12), 1.54 (12-24), **1.01 (> 24)**;
per-stack median +1.13 octaves for D 3-16 (q10 +0.03, q90 +1.92). A free gain changes nothing. Near focus the spectra say the defocus
steps are about twice what u_geo assigns; far from focus they agree. Not resolved (candidate causes, inferred: the stack's focus vertex,
a non-disc defocus PSF near focus, subject motion between frames). It does not explain the eye-box conflict (it would make the stacks'
near-focus frames blurrier, not the eyes sharper).

## 5. Fixes tested (held out by scene; fit2 harness; limit = Resolvable Blur ceiling)

| arm | stack criteria (D<3 sharp / s+l; D3-6 sharp; D>6 s+l; D>12 vsoft) | hard AUC | N AUC (human) | N sharp levels s/l/soft/vs | pairs all (vs merged25 81.3) | H >= 6400 cell |
|---|---|---|---|---|---|---|
| JL v2 | 59 / 77; 19; 5; 95 (1 fail) | 0.859 | 0.715 | 73/19/4/0 | 79.2 (-2.0 [-3.8, +0.2]) | -3.6 [-6.1, -0.1] |
| + Content-SNR de-bias (fixed-blur slopes above, replaces the Ln de-bias) | 53 / 73; 19; 5; 93 (1 fail) | 0.842 | 0.772 | 86/9/1/0 | **80.1 (-1.2 [-2.7, +0.4])** | -1.4 [-3.3, +1.2] |
| Line Bound (unverified q10, JL v2 base) | 59 / 78; 19; 5; 94 (1 fail) | 0.855 | 0.712 | 73/19/4/0 | 78.4 (-2.9) | |
| Content Augmentation (JL readings) | 65 / 83; 24; 7; 90 (pass) | 0.851 | 0.750 | 94/2/0/0 | 79.0 (-2.2 [-3.9, -0.3]) | -4.5 [-7.0, -1.5] |
| **Content Augmentation + Band Ratio** | 66 / 83; 22; 7; 88 (pass) | **0.865** | 0.761 | 94/2/0/0 | 78.6 (-2.7 [-4.3, -0.5]) | -6.0 [-7.6, -4.6] |
| ... + verified Line Bound (candidate) | 66 / 83; 22; 7; 88 (pass) | 0.863 | 0.761 | 94/2/0/0 | 78.3 (-2.9 [-4.6, -0.6]) | -6.0 [-7.6, -4.6] |
| Augmentation + Band Ratio + Content-SNR de-bias | 59 / 78; 23; 5; 92 (1 fail) | 0.847 | 0.777 | 94/2/0/0 | 79.2 (-2.1) | kill |

Kill cells (paired CI below 0): JL v2: H, H >= 6400. Content-SNR: C < 1600 (-2.7 [-6.2, -0.7]). Augmentation arms: H, H >= 6400 (+ C
1600-5000 for the candidate). Line Bound alone: P, P 1600-5000.

Ground Truth Order Stability (owner pairs H, C, P, R, 2380 decided; baseline merged25@k1 recomputed from the RAWs at main; held out by
scene; ranking u). The rules' 1478-pair table is void (frozen file, KB 5be).

| Adjustment Step | All Pairs Agreement | All Pairs Flips vs Baseline | Top-5 Pairs Agreement | Top-5 Flips vs Baseline |
| :--- | :--- | :--- | :--- | :--- |
| merged25@k1 (main, baseline) | 1934/2380 (81.26%) | 0 (0.00%) | 494/603 (81.92%) | 0 (0.00%) |
| JL v2 | 1886/2380 (79.24%) | 330 (13.87%) (+141, -189) | 494/603 (81.92%) | 66 (10.95%) (+33, -33) |
| JL + Content-SNR de-bias | 1906/2380 (80.08%) | 260 (10.92%) (+116, -144) | 483/603 (80.10%) | 75 (12.44%) (+32, -43) |
| JL + Content Augmentation + Band Ratio | 1870/2380 (78.57%) | 304 (12.77%) (+120, -184) | 496/603 (82.26%) | 48 (7.96%) (+25, -23) |
| ... + verified Line Bound (candidate, bound in the rank too) | 1864/2380 (78.32%) | 316 (13.28%) (+120, -196) | 496/603 (82.26%) | 48 (7.96%) (+25, -23) |

One-shot: every arm reads only the frame's own target (Content Augmentation changes the fit rows, not the inputs; the bound reads the
frame's own lines and a fixed table from the stacks).

Owner diag frames (human, checks only; S level; camera AF box):

| frame (owner) | merged25@k1 | JL v2 | Content-SNR | Augmentation + Band Ratio | candidate (+ verified Line Bound) |
|---|---|---|---|---|---|
| 0004 (no false motion) | 87 sharp | 77 sharp | 72 likely | 90 sharp | 91 sharp |
| 0009 (motion, prob. sharp) | 74 likely | 35 soft | 33 soft | 41 soft | 43 soft |
| 0010 (sharp) | 98 sharp | 53 likely | 47 likely | 68 likely | 70 likely |
| 0031 (sharp) | 77 sharp | 16 vsoft | 19 vsoft | 28 vsoft | 28 vsoft |
| 0032 (sharp) | 100 sharp | 21 vsoft | 26 vsoft | 34 soft | 36 soft |
| 0348 (sharp) | 87 sharp | 28 vsoft | 23 vsoft | 32 soft | 43 soft |
| 0491 (sharp) | 100 sharp | 33 soft | 30 soft | 38 soft | 44 soft |
| 0522 (focused, kinda soft) | 100 sharp | 34 soft | 34 soft | 42 soft | 46 likely |
| 0608 < 0609 (both sharp) | 100 / 100 | 43 / 52 | 36 / 40 | 52 / 55 likely | 54 / 59 likely |
| 0805 (soft) | 99 sharp | 15 vsoft | 23 vsoft | 9 vsoft | 11 vsoft |
| 1145 (sharp) | 61 likely | 27 vsoft | 29 soft | 32 soft | 34 soft |
| 1262 > 1261 | 59 > 42 | 75 > 59 | 86 > 78 | 77 > 60 | 82 > 64 |
| 1343 (sharp) | 100 sharp | 26 vsoft | 26 vsoft | 34 soft | 34 soft |
| 1966 / 1969 (not vsoft / sharp) | 100 / 100 | 88 / 100 | 100 / 100 | 97 / 100 | 100 / 100 |
| 2191 (sharp) | 100 sharp | 61 likely | 55 likely | 76 sharp | 71 likely |
| 2193 (sharp) | 100 sharp | 22 vsoft | 40 soft | 46 likely | 43 soft |

All order checks pass in every arm. Level checks: the candidate passes 0004, 0805, 1966, 1969, 0522 ("kinda soft": soft/likely
border), 1262; fails 0031, 0032, 0348, 0491, 1145, 1343, 2193 (soft 28-46), 0010 (likely), 0009 (soft vs probably sharp).

## 6. Card and Oct 21 saves (owner statement / owner-saved; no per-frame grades)

Camera AF box, merged25 with bursts by a 1.5 s capture gap (approximation of field/burst.group). Smear detector caps 154 of 2285 card
frames (93 of the 1426 small face boxes at ISO 3200-16000) and 4 of 69 saves.

| set | arm | n | sharp | likely | soft | very soft |
|---|---|---|---|---|---|---|
| card, all | merged25 (main) | 2229 | 69 % | 25 % | 6 % | 0 % |
| | JL v2 | 2285 | 4 % | 15 % | 31 % | 50 % |
| | JL + Content-SNR | 2285 | 5 % | 14 % | 36 % | 46 % |
| | Augmentation + Band Ratio | 2285 | 9 % | 27 % | 46 % | 18 % |
| | candidate (+ verified Line Bound) | 2285 | 9 % | 32 % | 48 % | 11 % |
| card, ISO 3200-16000, box <= 320 px | merged25 | 1389 | 69 % | 25 % | 6 % | 0 % |
| | JL v2 | 1426 | 3 % | 7 % | 28 % | 62 % |
| | candidate | 1426 | 6 % | 24 % | 57 % | 13 % |
| Oct 21 saves (birds, mice; 500 mm f/7.1) | merged25 | 67 | 93 % | 7 % | 0 % | 0 % |
| | JL v2 | 69 | 61 % | 28 % | 7 % | 4 % |
| | candidate | 69 | 77 % | 19 % | 4 % | 0 % |

Reading: on the saves (animal eyes and fur, the stacks' kind of content) every JL arm is close to the owner (no owner-saved frame very
soft under the candidate; 2 boxes are pure noise). On the portrait card the candidate still puts 59 % at soft or very soft, against
the owner's "mostly sharp": the conflict is specific to face content. merged25 reads the card "mostly sharp" but also 0805 sharp
(99) and 14 % of D > 12 px stack frames sharp: it is not evidence about content, it is burst relativity.

Owner-graded card frames (human): 0009 prob. sharp (smear) -> candidate 43 soft (motion cap); 0010 sharp -> 70 likely; 0011 prob. sharp
-> 72 likely (cap); 0012 heavier smear -> 22 vsoft; 0013 slight -> 44 soft (cap); 0014 sharp -> 55 likely; 0055 sharp -> 50 likely.

## 7. Grading list for the owner (29 frames, card read in place)

Questions for each: (a) sharp / probably sharp / soft / very soft, judged on the eye or face area the AF box is on (say if he judges a
different part); (b) for D frames: is there motion smear (yes / no); (c) overall: on this portrait card, does a "sharp" frame mean
pixel-sharp lashes at 100 %, or sharp at screen size? (this decides whether the residual gap is a level choice or a reading error).
Selection is agent-made from the readings; agent visual check: all are eye / face boxes; the 4 B controls are all on glasses rims
(the only face boxes every arm reads sharp).

Full table with every value (path, ISO, box, the three arms' S and level, question): `magpie-data/eagle-eyebox/r_pick.out`.

A, conflict zone (main sharp, candidate soft S 25-45, the owner-sharp eye boxes' zone): R52_0580, 0630, 2023, 1300, 0964, 1159, 0044,
0698, 0700, 0759, 0529, 2139, 0882. A2 (main sharp, candidate very soft): R52_2179, 2158, 1018. B controls (all sharp): R52_0306,
0307, 0566, 0567. C controls (all soft): R52_0237, 0954, 1702. D smear cap: R52_1703, 0918, 0273, 1777, 1293. F (main soft, candidate
likely): R52_0272. All under `<card EOS_DIGITAL1>/DCIM/101EOSR5/` (names repeat on other cards: use these full paths).

Pre-registered use (before any grade is seen): the candidate is accepted for the level if, on the A + A2 + B + C frames, its level is
within one step of the owner's on >= 80 % and it reads none of the owner-sharp frames very soft; it is killed if it reads >= 1/3 of the
owner-sharp frames soft or very soft. The same grades test JL v2 and merged25 (expected from the readings: merged25 passes A, fails
C / A2 if those are soft; JL v2 fails A). If the owner calls most A frames sharp at 100 %, the readings still carry face content and the
next step is face-type content in the fit (owner-graded face frames as level rows, held out by burst).

## 8. Bounded build plan (only after the grades accept it)

0. Parity step: `merged.joint_level` with the augmented coefficients (fit on crops + co-focal windows; export like
   `eagle-jl2/export_constants.py`), Band Ratio input (`tdf - tdm`, z_f >= 3, missing flag), Verified Line Width (port the prototype;
   numpy first, check vectors on 20 frames), Line Bound table (two noise groups, from the stacks). Compare to `p_card_v.json` / the
   fit2 run to 1e-9.
1. Split rank and level: rank by the JL v2 u (pairs as JL v2), level S from u_level = min(u_aug, B(q10)). Report the in-burst
   inversions between S order and rank order on the pair sets (not measured yet).
2. Verified Line Width in the analysis pass (CACHE_V bump): 132 kernels x 3 convolutions per target; 1.7-2.4 s per 250-320 px box in
   numpy; a C++ port is needed for a 7000-frame shoot.
3. Acceptance: validate.py --joint from the RAWs at the branch; the owner's 29 grades with the rule of section 7; diag table; card and
   saves distributions.

## 9. Checked, derived, inferred

- Checked numerically (real data): every table; the co-focal check; the fixed-blur slopes with frame-bootstrap CIs; the u_geo spectral
  ratio (with and without a free gain); VLW = Line Width on unverified pixels (0491 1.06, 0805 1.95 reproduce collect2).
- Synthetic (prototype `2026-10-25-verified-line-width.py`): thin lines kept (31 of 42 line px at ISO 5000), noise-only 1 line px at ISO
  25600, a D 6 edge reads 1.9-1.95 px (wide, correct), a D 12 edge at ISO 25600 gives 5 line px (no reading). The prototype reads a 0.5
  px line as 0.89-0.90 at q10 with noise (small-scale bias upward: conservative for a bound).
- Derived: tdf / tdm slope +1 per decade of content SNR and +0.30 per doubling of side (measured +0.65..0.85, +0.26); a disc blur past
  its cutoff turns an alpha-2 scene into an alpha-5 envelope (why the free-slope fit fails); bilinear lattice interpolation adds 0.67 px^2
  per axis (used only for verification).
- Inferred (agent): faces lack high-contrast fine lines (visual); the thin shared lines at ISO >= 6400 on far-defocused stack frames
  are pattern noise or other shared structure (not tested); the residual card offset is either untrained face content or the owner's
  level for f/2.8 portraits (the grades decide).
- Not tested: aperture (stacks all f/5.6, card mostly f/2.8); the split rank / level inversions; Subject-mode masks.

## 10. Remaining

- The owner's 29 grades (section 7); then the accept / kill decision.
- Orientation test of the shared thin lines at ISO >= 6400 (pattern noise?) and, if so, de-striping before Line Width; that is the only
  route found to a bound at >= 6400.
- The u_geo near-focus scale (section 4): a factor about 2 between the spectral ratio and the geometry near focus.
- Split-design inversions; a C++ port of Verified Line Width.

PIDs started in this run (all finished, none running): 3778565 (b_shape), 3786436 (collect_card), 3793585 (collect_sub), 3843249
(collect_vlw), plus foreground fit runs.
