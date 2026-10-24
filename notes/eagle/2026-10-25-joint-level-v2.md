# Joint Level v2: Line Width in JL, a per-frame noise ceiling, unreadable at most soft (eagle, 2026-10-25)

Brief: magpie 2026-10-24, owner decisions 1-4 (Line Width in JL, a per-frame ceiling instead of a fixed noise number, unreadable
at most Soft, Content Router out of the reading selection). Builds on `notes/eagle/2026-10-24-protocol-audit.md`,
`2026-10-24-eyelash-debug.md`, `2026-10-24-wiener-review.md`.

Label sources:
- u_geo on the 59 H + C focus stacks (823 frames, pair crops): **human-derived** (owner picks + anchors through the stack geometry).
- N near-miss grades (134 local frames, camera AF box): **human**.
- Pair picks H, C, P, R (2380 decided pairs: H 1108, R 902, C 323, P 47; scratch copies `_scratch/algo-help-b/picks`): **human**.
- Owner diag verdicts (`testsets/diag-2026-10/CASES.txt`, 50 frames): **human**, checks only, never fitted, never tuned to.
- Scenes (59 for the hold-out): **agent**-inferred. The Content Router is a noise-statistics rule (no labels).

Code and data: `magpie-data/eagle-jl2/` (scripts run by path; RAWs read only; picks read where they live). `collect2.py` (re-measure
of every frame at main + cross spectrum + Line Width), `check_sample.py` (parity), `fit2.py` (all arms, all tables; output
`fit2.out`), `ceil_bins.py`, `floor_check.py`, `lw_dist.py`, `unread_proxy.py`, `ceil_example.py`, `export_constants.py`
(`jl-v2-constants.json`: constants and 20 check vectors for the port). Prototypes: `notes/eagle/proto/2026-10-25-resolvable-blur.py`
(the ceiling, with synthetic checks), `notes/eagle/proto/2026-10-25-point-width.py` (catchlight width; not used, see 2.3).

## 1. Answer

1. **Line Width does not earn a place in the Joint Level. Killed by the rule set in advance.** Paired hard AUC JL + Line Width minus JL
   +0.0006 [-0.008, +0.008] (rule: CI above 0); its own in-focus floor spread 1.45 octaves (rule: below 0.64). Pair order -0.5 points
   against JL, with kill cells R and C < 1600. It does not lift the owner-sharp eye boxes (0491 drops from 32 to 27). At ISO >= 6400
   noise makes false thin lines, so far-defocused frames read thinner than in-focus ones (1.34 vs 1.45 px).
2. **Per-frame ceiling: Resolvable Blur *(proposed)*, from physics, no fitted number.** It is the smallest extra blur that the frame's
   own shared green structure and its own noise line could show at d' = 1 if the frame were in focus (section 3). On the pair crops it
   is 0.12 / 0.23 / 0.49 px (disc diameter) at < 1600 / 1600-5000 / >= 6400, so it adds 0 to 0.15 octave to the limit. It matches
   the owner's in-focus floor per ISO band without a fit: predicted 0.91 / 0.93 / 1.00 px, measured 0.90 / 0.92 / 0.96 px.
3. **The "0.47 noise trend" of the floor is not real.** It comes from 10 stacks whose fitted floor is 3.5-12 px (9 of them H stacks at
   >= 6400). Those stacks pass the focus point, and the floor there does not follow noise: the same scene shot at ISO 51200 has a
   0.92 px floor, at ISO 6400 12.3 px. A robust (Theil-Sen) slope is 0.01 [scene CI -0.02, 0.21]. Without those 10 stacks the slope
   is 0.00. The ceiling predicts a slope of 0.08 (Theil-Sen) / 0.10 (OLS). Neither 0.47 nor the fixed 0.12 has support in the robust
   data.
4. **Unreadable -> at most Soft, as the owner decided.** 59 pair frames (58 at >= 6400, all far defocused), 0 N, 0 diag. The Joint
   Level already puts all 57 stack frames among them at Very soft, so the rule changes no frame on these data. It guards field frames.
5. **The diag disagreement stands.** No one-shot arm (JL, JL + Line Width, either limit) moves the owner-sharp eye boxes 0031, 0032,
   0348, 1145, 1343, 2193 out of soft / very soft. 0491 reads soft. merged25@k1 reads them sharp, but it also reads the owner-soft
   0805 at 99 and 14 % of the D > 12 px stack frames sharp. The ceiling cannot close the gap: it is 0.26-0.56 px on those boxes. What
   separates them from in-focus stack frames is in the readings (content), not in the limit.
6. **Recommendation:** build JL (de-biased, calibrated) with the Resolvable Blur ceiling, unreadable at most Soft, and no Line Width.
   Show the owner the diag table (section 5.6) and the one-shot cost in H (section 5.4) before the merge (owner decisions, section 7).

## 2. Line Width in the Joint Level (owner decision 1)

### 2.1 What was added
- Reading (prototype `2026-10-24-line-width.py`, unchanged): full-res RAW green of the target window, 12 orientations x 11 scales
  (0.45-3 px), gamma 3/4 scale selection (sigma_sel = line sd), z >= 5 against the frame's own noise line at the 9 x 9 local level.
  Inputs: `lwq` = log2 q10 of sigma_sel over the line pixels (sensor px, Gaussian sd; missing under 20 line pixels, with a missing
  flag); `lwn` = log10(1 + line pixels per 10^4 px).
- Joint Level: the JL arm of the audit plus `lwq`, `lwn` (and their Ln interactions, which the de-biased mode drops). Noise
  de-biasing measured in-fold: dlwq/dLn -0.100, dlwn/dLn -0.335 at fixed blur.

### 2.2 Results (held out by scene; u_geo human-derived, N human)

| Measure | Line Width alone | JL | JL + Line Width |
|---|---|---|---|
| Coverage | 93 % | 100 % | 100 % |
| Hard AUC D < 2 vs D 3-8 px [stack CI] | 0.784 [0.65, 0.89] | 0.859 [0.79, 0.93] | 0.860 [0.80, 0.93] |
| Hard AUC < 1600 / 1600-5000 / >= 6400 | 0.878 / 0.916 / 0.588 | 0.964 / 0.908 / 0.633 | 0.954 / 0.908 / 0.640 |
| Paired hard AUC vs JL [CI] | | | **+0.0006 [-0.008, +0.008]** |
| In-focus floor spread (octaves; rule < 0.64) | **1.45** | 0.79 (of u) | 0.79 (of u) |
| N AUC sharp vs rest [burst CI] | 0.811 [0.74, 0.93] | 0.715 [0.62, 0.86] | 0.715 [0.62, 0.85] |
| Pairs vs JL (all) [scene CI] | | | -0.5 [-1.7, +0.6]; kill cells R -2.1 [-3.9, -0.2], C < 1600 -2.7 [-5.3, -0.7] |

Line Width q10 (px, median [q10, q90]) by u_geo band: < 1600: D < 2 1.24, D 2-3 1.56, D 3-6 1.89, D 6-12 2.34. 1600-5000: 1.26, 1.55,
2.20, 2.32, D > 12 3.00. **>= 6400: 1.45, 1.45, 1.47, 1.69, D > 12 1.34** (noise lines on blurred frames). N grades: sharp 0.95, slight
1.28, soft 1.76. Owner-sharp diag eye boxes: 1.04-1.39; owner-soft 0805: 1.95.

Reading: Line Width orders frames well below ISO 6400 and inside bursts (the eyelash note's 6 / 6 owner orders hold), but its
absolute level spreads by 1.45 octaves across stacks (content: thick feathers, hair, branches), and at >= 6400 the z >= 5 test lets
noise ridges through. The JL already holds what it knows below 6400 (es_n50, fa_tile75). **Verdict: killed.**

### 2.3 Catchlight width
The prototype `2026-10-25-point-width.py` (Hessian scale selection on bright, round, unclipped points) cannot read points narrower
than about 1 px sd on the pixel grid (synthetic: s 0.4 and 0.7 px missed or read at the smallest scale; s 1.0 / 1.5 px read 1.15 /
1.58). A PSF reading from catchlights needs a sub-pixel 2-D moment fit, and the stacks have almost no catchlights to fit it on. Not
used; not built.

## 3. Resolvable Blur: the per-frame ceiling (owner decision 2)

### 3.1 Definition (derived; prototype `proto/2026-10-25-resolvable-blur.py`)
- Data per frame (already measured by the runtime as `raw_cx`): the phase-corrected G1 x G2 cross spectrum in 40 radial bins j up to
  0.25 cycles per sensor px; S_j = sum Re X, V_j = sum Im^2 X over n_j Fourier bins (n_j follows from the window side).
- Model per bin: E S_j = n_j s_j (shared power), var S_j = n_j (s_j N + N^2 / 2), with N the noise power per bin and plane. N comes
  from the frame's own noise line: N = sum over the Tukey window of w^2 (a m + b) (a, b the Frame Noise line, m the green level).
  Check: N from V (data, no model) / N from the line = 1.02 at >= 6400, 1.09 at 1600-5000, 1.21 at < 1600 (texture and aliasing leak
  into V at low ISO; the line is the clean estimate).
- An extra Gaussian blur of variance theta (sensor px^2) multiplies the power by exp(-4 pi^2 f^2 theta). For two frames of the same
  scene (the owner's comparison), each with its own noise, the Fisher information about theta is
  I = sum_j 16 pi^4 f_j^4 n_j s_j^2 / (2 s_j N + N^2)  [px^-4],
  sigma_theta = 1 / sqrt(I) [px^2] (the blur difference seen at d' = 1, 76 % correct in a two-frame choice),
  D_n = 4 sqrt(sigma_theta) [px, equal-disc diameter by the LSF second moment, KB 5be].
- In-focus spectrum, so that a blurred frame does not get a lenient ceiling: s_j = c0 f_j^-2 M_sys(f_j)^2. The exponent 2 is the
  natural-scene power law (van der Schaaf and van Hateren 1996: 1.88-2.1; cited from memory, an assumption); M_sys = pixel aperture x
  4-spot OLPF (d 1 px, KB 5bh, a stated temporary assumption) x diffraction from the EXIF f-number and the pitch (pitch from the
  file's focal-plane tags through `merged.airy_px`). c0 from bins 1-2 (0.006-0.019 cy / px), where a defocus disc up to 16 px
  keeps >= 70 % of the power.
- Ceiling: u_lim = log2 hypot(D_PIX, airy, D_n). D_PIX = 0.9 (shipped). No other constant; no slope on Ln. Noise enters only here and
  in the readings' de-biasing (owner's noise rule).

### 3.2 Numeric checks (synthetic, 480 px scene with an f^-2 spectrum, system MTF, Bayer green sampling, Poisson-free white noise)
- d' calibration: an optimal estimator of the blur difference between two frames separated by sigma_theta gives d' 0.98 / 1.00 /
  0.69 at noise sd 10 / 40 / 120 DN (the last is past the small-theta linearisation: sigma_theta 0.075 px^2).
- Phase sign of the green offset: summed z of bins 10-39 is 1523 with the file's offset, -27 with the opposite sign.
- Slope d log2 D_n / d log2 sigma: 0.07, 0.19, 0.39, 0.58, 0.70, 0.84, 0.89 as sigma doubles from 2.5 to 320 DN. It is 0.5 where
  the per-bin SNR at 0.25 cy/px is near 0.3, as derived (I ~ c0 / N in the signal-rich regime, ~ c0^2 / N^2 in the noise-rich one).
- Blur independence (synthetic): D_n 0.430 / 0.425 / 0.417 / 0.420 px for an extra blur of 0 / 2 / 4 / 8 px disc. The variant that
  uses the frame's measured spectrum instead of the in-focus model grows from 0.49 to 1.02 px: it would be a credit to blurred frames.
- Area and contrast: halving the side raises D_n by 1.42-1.54 (A^-1/4 derived: 1.41); halving the contrast raises it by 1.5-1.7.

### 3.3 On the real frames
- Worked numbers (`ceil_example.py`): C stack ISO 100, 480 px, per-bin SNR at 0.25 cy/px 194 -> D_n 0.07 px. H stack ISO 51200: SNR
  0.028 -> D_n 1.01 px, u_lim +0.865 vs +0.850 with BETA 0.12. 0491 (ISO 5000, 316 px window): SNR 0.57 -> 0.42 px (+0.220 vs +0.203).
  2193 (ISO 16000, 230 px): 0.51 px (+0.586 vs +0.694: stricter than BETA 0.12).
- Coverage 1467 / 1467. Blur independence on the stacks: within-stack Spearman of D_n with u_geo +0.90 (D_n still rises a little with
  defocus: median D > 12 px / in focus 1.43 per stack; with bins 2-5 for c0 it was 3.8, which is why bins 1-2 are used). The rise
  only touches frames that are far past the ceiling anyway.

| Set, ISO band | n | D_n median (q10, q90), px | ceiling minus BETA 0.12 limit, octaves (median) |
|---|---|---|---|
| pair < 1600 | 181 | 0.12 (0.09, 0.21) | +0.03 |
| pair 1600-5000 | 299 | 0.23 (0.16, 0.35) | -0.01 |
| pair >= 6400 | 803 | 0.49 (0.23, 1.03) | -0.10 |
| N < 1600 / 1600-5000 / >= 6400 | 10 / 22 / 102 | 0.27 / 0.29 / 0.55 | +0.04 / -0.04 / -0.12 |
| diag 1600-5000 / >= 6400 | 30 / 18 | 0.44 / 0.59 | +0.04 / +0.05 |

### 3.4 Against the stacks' measured in-focus floor (human-derived F per stack; no fit)

| ISO band | stacks | median Ln | measured F, median (q10-q90) | predicted hypot(D_PIX, D_n) | shipped D_PIX 2^(0.12 Ln) |
|---|---|---|---|---|---|
| < 1600 | 19 | -0.21 | 0.90 (0.90-1.00) | 0.91 | 0.88 |
| 1600-5000 | 12 | 0.04 | 0.92 (0.90-1.00) | 0.93 | 0.90 |
| >= 6400 | 28 | 1.96 | 0.96 (0.82-9.94) | 1.00 | 1.06 |

- Slopes of log2 F on Ln: OLS 0.47 [scene CI 0.12, 0.71]; Theil-Sen **0.01 [-0.02, 0.21]**; OLS without the 10 stacks with F > 3 px
  0.00. Predicted: Theil-Sen 0.08, OLS 0.10 [0.07, 0.13].
- The 10 high-F stacks (F 3.5-12.3 px): the fitted focus vertex lies inside the sweep (nearest frame 0.02-0.39 steps away), and their
  F does not follow noise: scene H4 has F 12.3 at ISO 6400, 10.2 at 25600, 6.1 at 12800 and 0.92 at 51200. Other stacks at ISO
  25600-51200 have F 0.69-0.92. Inferred cause: those crops never reach the focus plane (a part of the subject off the sweep) or the
  anchors were judged on a blurred base; the picks cannot tell which. It is not a noise floor: the physics ceiling at their noise is
  about 1 px.
- Stack-to-stack spread of F that is not explained by Ln is also not explained by the ceiling (residual correlation -0.06).
- **Reading:** the ceiling reproduces the median floor and its small rise with noise without any fitted number. The rise is a weak
  test, because D_PIX was set to the median F; the strong statement is negative: no robust noise trend of the owner's floor exists
  that a 0.47 (or 0.12) slope would describe.

## 4. Unreadable (owner decision 3) and the Content Router (decision 4)

- Rule in every JL arm: Content Router path *unreadable* -> level at least Soft (S <= 44.9), Very soft kept; Empty Target unrated as
  on main (0 Empty Target frames in these sets). The router is not in the reading selection.
- Counts: pair 59 / 1283 (58 at >= 6400, 1 at 1600-5000; stacks: 49 at D > 12 px, 8 at 6-12 px), N 0 / 134, diag 0 / 50. All 57
  unreadable stack frames are Very soft under every JL arm: the rule changes no level here.
- A cheap proxy from stored readings (tdf and tdm both below SNR 3) does not reproduce the router: 56 of 59 found, 92 extra frames
  flagged. The rule needs the 5az tile class map (numpy 0.2 s per frame; C++ port optional, section 6).

## 5. Acceptance set (held out by scene; readings recomputed from the RAWs at main d5594b9, GATE_V g21)

Sample first: 111 frames (2 groups per set, 6 N, 3 diag) re-measured and checked before the full run: every reading equal to the
audit's k 1 arm to 0 (es_n50: equal where both exist; main has it on 40 more frames of 1467), numpy cross spectrum = library raw_cx
to 5e-11, N from V vs N from the line 1.00-1.04. Full run: 1467 frames, 0 errors.

Arms: merged25@k1 = main as it is (MODEL_V merged26, burst-relative, BETA 0.12, max(D_PIX, airy)); its ceiling variant replaces
only the limit's noise part (u_lim = log2 hypot(max(D_PIX, airy), D_n)). JL = audit spec (cut, fa_p, fa_tile75, tdf, tdm, les;
ridge 3; no Ln term; de-biased; classical calibration). JLL = JL + Line Width. Limits: BETA 0.12 (log2 hypot(D_PIX, airy) + 0.12 Ln)
or the ceiling. Caps on every JL arm: motion, SN_MAX, no edge tile (at most likely); unreadable at most soft.

### 5.1 Stack level shares by u_geo band (held out; u_geo human-derived)

Criteria (from the level study): D < 3 px sharp >= 50 % and sharp-or-likely >= 80 %; D 3-6 sharp <= 25 %; D > 6 sharp-or-likely
<= 10 %; D > 12 very soft >= 80 %.

| Arm, limit | D < 3 sharp / s+l | D 3-6 sharp | D > 6 s+l | D > 12 vsoft | criteria |
|---|---|---|---|---|---|
| merged25@k1, BETA 0.12 (main) | 71 / 93 | 40 | 39 | 54 | 3 fail |
| merged25@k1, ceiling | 74 / 93 | 37 | 38 | 51 | 3 fail |
| JL, BETA 0.12 | 59 / 80 | 19 | 6 | 92 | all pass |
| JL, ceiling | 59 / **77** | 19 | 5 | 95 | 1 fail (s+l) |
| JL + Line Width, BETA 0.12 | 56 / **79** | 19 | 7 | 91 | 1 fail (s+l) |
| JL + Line Width, ceiling | 56 / **77** | 18 | 5 | 93 | 1 fail (s+l) |

Per ISO band, sharp/likely/soft/vsoft counts (sharp %, s+l %), JL:

| Band, limit | D 0-2 | D 2-3 | D 3-6 | D 6-12 | D > 12 |
|---|---|---|---|---|---|
| < 1600, BETA 0.12 | 35/1/0/0 (97/100) | 19/7/0/0 (73/100) | 6/7/8/8 (21/45) | 0/0/4/11 (0/0) | - |
| < 1600, ceiling | 35/1/0/0 (97/100) | 19/7/0/0 (73/100) | 6/8/7/8 (21/48) | 0/0/5/10 (0/0) | - |
| 1600-5000, BETA 0.12 | 12/3/1/1 (71/88) | 3/8/4/2 (18/65) | 1/4/6/8 (5/26) | 0/1/5/11 (0/6) | 0/0/0/15 (0/0) |
| 1600-5000, ceiling | 12/3/1/1 (71/88) | 3/7/5/2 (18/59) | 1/4/6/8 (5/26) | 0/1/5/11 (0/6) | 0/0/0/15 (0/0) |
| >= 6400, BETA 0.12 | 6/5/4/5 (30/55) | 4/4/3/6 (24/47) | 12/9/18/12 (24/41) | 7/14/27/58 (7/20) | 1/11/22/404 (0/3) |
| >= 6400, ceiling | 6/3/6/5 (30/45) | 4/3/4/6 (24/41) | 12/7/14/18 (24/37) | 4/15/27/60 (4/18) | 0/8/16/414 (0/2) |

merged25@k1 per band (BETA 0.12): < 1600 D 0-2 83/100, D 3-6 17/52, D 6-12 0/33; 1600-5000 88/94, 21/58, 6/41; >= 6400 70/90,
D 3-6 61/92, D 6-12 43/78, D > 12 14/31 (full rows: `fit2.out`). Reading: at >= 6400 the JL is strict near focus (30 % sharp at
D < 2 px) with either limit; the ceiling makes that slightly stricter than BETA 0.12 (the ideal-observer allowance at Ln 2 is about
0.1 octave against 0.24 for 0.12 Ln). That is the readings' noise (hard AUC 0.633 at >= 6400), not the limit.

### 5.2 Hard AUC (held-out u; stack bootstrap CI)

| Arm | hard AUC [CI] | < 1600 / 1600-5000 / >= 6400 | within-stack rho (>= 0.8 / n) |
|---|---|---|---|
| merged25@k1 (u_hat, in burst) | 0.766 [0.682, 0.845] | 0.975 / 0.814 / 0.584 | +0.91 (56/59) |
| JL | 0.859 [0.793, 0.927] | 0.964 / 0.908 / 0.633 | +0.90 (47/59) |
| JL + Line Width | 0.860 [0.798, 0.927] | 0.954 / 0.908 / 0.640 | +0.90 (47/59) |

The limit does not enter u: the same for both limits.

### 5.3 N near-miss grades (human; camera AF box)

| Arm, limit | AUC of u [burst CI] | AUC of S | human-sharp at very soft | levels, sharp grade (s/l/soft/vs) | slight | soft |
|---|---|---|---|---|---|---|
| merged25@k1, BETA 0.12 | 0.546 [0.44, 0.65] | 0.516 | 0/96 | 92/4/0/0 | 32/2/0/0 | 4/0/0/0 |
| merged25@k1, ceiling | 0.546 | 0.500 | 0/96 | 92/4/0/0 | 32/2/0/0 | 4/0/0/0 |
| JL, BETA 0.12 | 0.715 [0.62, 0.86] | 0.689 | 0/96 | 77/15/4/0 | 20/9/3/2 | 1/1/2/0 |
| JL, ceiling | 0.715 | 0.695 | 0/96 | 73/19/4/0 | 18/10/3/3 | 1/0/3/0 |
| JL + Line Width, BETA 0.12 | 0.715 [0.62, 0.85] | 0.700 | 0/96 | 74/19/3/0 | 19/10/4/1 | 1/0/3/0 |
| JL + Line Width, ceiling | 0.715 | 0.708 | 0/96 | 66/26/4/0 | 18/11/3/2 | 1/0/3/0 |

### 5.4 Pair order (owner picks, human; ranking u; held out by scene; scene bootstrap CI of the paired difference)

The limit moves S, not u: the pair table by rank is the same for both limits.

| Cell | n (scenes) | merged25@k1 | JL (diff [CI]) | JL + Line Width (diff [CI]) | JLL vs JL |
|---|---|---|---|---|---|
| all | 2380 (59) | 81.3 | 79.2 (-2.0 [-3.8, +0.2]) | 78.8 (-2.5 [-4.1, -0.6]) | -0.5 [-1.7, +0.6] |
| H >= 6400 | 1108 (7) | 84.6 | 81.0 (**-3.6 [-6.1, -0.1]**) | 81.9 (-2.6 [-4.5, +0.1]) | +1.0 [-0.4, +2.5] |
| C < 1600 | 113 (7) | 92.9 | 93.8 (+0.9 [-2.1, +3.7]) | 91.2 (-1.8 [-5.0, +0.0]) | **-2.7 [-5.3, -0.7]** |
| C 1600-5000 | 136 (8) | 93.4 | 91.9 (-1.5 [-4.2, +0.0]) | 92.6 (-0.7 [-2.1, +0.0]) | +0.7 [+0.0, +3.3] |
| C >= 6400 | 74 (3) | 91.9 | 89.2 (-2.7 [-5.9, +8.3]) | 89.2 (-2.7 [-5.9, +8.3]) | +0.0 |
| P < 1600 | 12 (2) | 91.7 | 100.0 (+8.3 [+0.0, +16.7]) | 100.0 (+8.3) | +0.0 |
| P 1600-5000 | 29 (6) | 100.0 | 100.0 (+0.0) | 96.6 (-3.4 [-9.7, +0.0]) | -3.4 [-9.7, +0.0] |
| P >= 6400 | 6 (1) | 100.0 | 83.3 (-16.7, one scene) | 83.3 (-16.7) | +0.0 |
| R < 1600 | 116 (6) | 79.3 | 81.0 (+1.7 [-3.4, +5.5]) | 80.2 (+0.9 [-2.4, +4.7]) | -0.9 [-3.2, +2.4] |
| R 1600-5000 | 417 (16) | 76.0 | 77.5 (+1.4 [-3.1, +6.3]) | 75.1 (-1.0 [-5.5, +4.0]) | -2.4 [-5.3, +0.6] |
| R >= 6400 | 369 (13) | 65.6 | 62.1 (-3.5 [-8.7, +1.1]) | 59.9 (-5.7 [-11.2, +0.0]) | -2.2 [-4.5, +1.2] |

K1 kill cells (paired CI entirely below 0): JL: H and H >= 6400 (the same cell). JLL vs JL: R (all bands, -2.1 [-3.9, -0.2]) and
C < 1600. The audit had JL's H cell at -3.3 [-5.9, +0.5]; with main's own readings (es_n50 on 40 more frames) it is -3.6 [-6.1,
-0.1]: the one-shot cost at >= 6400 is now formally a kill cell against the burst-relative baseline.

Ground Truth Order Stability (owner pairs H, C, P, R; 2380 decided pairs; baseline merged25@k1 recomputed from the RAWs at main; held
out by scene; ranking u). The rules' 1478-pair table came from a frozen merged11z file and is void (KB 5be); this one is recomputed.

| Adjustment Step | All Pairs Agreement | All Pairs Flips vs Baseline | Top-5 Pairs Agreement | Top-5 Flips vs Baseline |
| :--- | :--- | :--- | :--- | :--- |
| merged25@k1 (main, baseline) | 1934/2380 (81.26%) | 0 (0.00%) | 494/603 (81.92%) | 0 (0.00%) |
| JL, de-biased (BETA 0.12 or ceiling: same rank) | 1886/2380 (79.24%) | 330 (13.87%) (+141, -189) | 494/603 (81.92%) | 66 (10.95%) (+33, -33) |
| JL + Line Width (either limit) | 1875/2380 (78.78%) | 329 (13.82%) (+135, -194) | 488/603 (80.93%) | 62 (10.28%) (+28, -34) |

Ranking by S instead (ties count 0.5): merged25@k1 69.35 % (813 ties), with the ceiling 68.53 % (878 ties); JL 77.52 % (0.12) /
75.71 % (ceiling); JLL 77.21 % / 75.53 %. The ceiling makes more near-focus frames reach S 100 together (ties), which lowers the
by-S agreement; the rank (u) is untouched.

Harness note: these pair numbers come from `fit2.py` (validate.read_picks and assign_scenes, the audit's code), because the
held-out fits need per-scene models; `validate.py --joint` is the build step that makes the same numbers from the runtime.

### 5.5 One-shot test
- JL and JLL: u of every pair frame alone equals u in its burst, max difference 0 (both arms).
- Ceiling: D_n reads only the frame's own cross spectrum, its noise line and its EXIF; no burst input.
- merged25@k1: the ranking u_hat alone differs from in-burst on 1228 of 1283 frames.

### 5.6 Owner diag frames (human verdicts; checks only, never fitted or tuned to; camera AF box)

| Frame (owner) | ISO | D_n px | LW q10 px | merged25@k1 0.12 | m25 ceiling | JL 0.12 | JL ceiling | JLL 0.12 | JLL ceiling |
|---|---|---|---|---|---|---|---|---|---|
| 0004 (no false motion) | 2500 | 0.30 | 1.12 | 87 sharp | 90 sharp | 75 sharp | 77 sharp | 72 likely | 73 likely |
| 0009 (motion, cap at likely) | 500 | 0.20 | 1.11 | 74 likely | 100 likely | 34 soft | 35 soft | 30 soft | 31 soft |
| 0010 (sharp) | 500 | 0.21 | 0.94 | 98 sharp | 100 sharp | 51 likely | 53 likely | 47 likely | 48 likely |
| 0031 (sharp) | 6400 | 0.44 | 1.12 | 77 sharp | 80 sharp | 16 vsoft | 16 vsoft | 15 vsoft | 15 vsoft |
| 0032 (sharp) | 6400 | 0.56 | 1.35 | 100 sharp | 100 sharp | 20 vsoft | 21 vsoft | 19 vsoft | 20 vsoft |
| 0348 (sharp) | 3200 | 0.26 | 1.04 | 87 sharp | 89 sharp | 28 vsoft | 28 vsoft | 24 vsoft | 24 vsoft |
| 0491 (definitively sharp) | 5000 | 0.42 | 1.06 | 100 sharp | 100 sharp | 32 soft | 33 soft | 27 vsoft | 28 vsoft |
| 0522 (focused, kinda soft) | 6400 | 0.70 | 1.38 | 100 sharp | 100 sharp | 31 soft | 34 soft | 30 soft | 33 soft |
| 0608 < 0609 (both sharp) | 3200 | 0.46 / 0.48 | 1.15 / 0.93 | 100 / 100 | 100 / 100 | 41 soft < 49 likely | 43 < 52 | 40 < 44 | 42 < 47 |
| 0805 (soft) | 6400 | 0.93 | 1.95 | **99 sharp** | 100 sharp | 13 vsoft | 15 vsoft | 12 vsoft | 15 vsoft |
| 1145 (sharp) | 4000 | 0.51 | 1.16 | 61 likely | 67 likely | 26 vsoft | 27 vsoft | 24 vsoft | 26 vsoft |
| 1262 > 1261 (quite sharp / softer) | 4000 | 0.52 / 0.54 | 1.05 / 1.29 | 59 > 42 | 65 > 47 | 70 > 55 | 75 sharp > 59 | 70 > 54 | 74 > 58 |
| 1343 (sharp) | 4000 | 0.38 | 1.39 | 100 sharp | 100 sharp | 26 vsoft | 26 vsoft | 26 vsoft | 27 vsoft |
| 1966 (not vsoft) / 1969 (sharp) | 5000 | 0.69 / 0.61 | 0.97 / 0.83 | 100 / 100 | 100 / 100 | 79 / 100 sharp | 88 / 100 | 77 / 100 | 85 / 100 |
| 2191 (sharp) | 16000 | 0.56 | 1.04 | 100 sharp | 100 sharp | 65 likely | 61 likely | 57 likely | 54 likely |
| 2193 (sharp) | 16000 | 0.51 | 1.30 | 100 sharp | 100 sharp | 24 vsoft | 22 vsoft | 26 vsoft | 24 vsoft |

All 50 frames: `magpie-data/eagle-jl2/fit2.out`, section 6. Order checks pass in every JL arm (0609 > 0608, 1262 > 1261, 1969 >= 1966).
Level checks pass for 0004 (JL), 0805, 1966, 1969; fail for 0031, 0032, 0348, 1145, 1343, 2193 (very soft), 0491,
0608 (soft), 0010, 2191 (likely), 0009 (soft, below the owner's "cap at probably sharp"); 0522 ("kinda soft") reads soft. merged25@k1 passes the owner-sharp
frames and fails 0805 (99 sharp at k 1). Nothing was changed for any of them.

### 5.7 Unreadable count
59 pair frames (58 at >= 6400, 1 at 1600-5000; 57 of them stack frames), 0 N, 0 diag; all 57 stack frames Very soft in every JL arm, so 0 level
changes.

## 6. Bounded build plan (for magpie to brief sparrow)

Scope: JL (de-biased, calibrated) + Resolvable Blur ceiling + unreadable at most Soft. No Line Width, no Point Width. sharplib:
nothing new is required (the cross spectrum is already `raw_cx`); the only C++ item is the optional class-map port.

0. **Step 0, parity (stop and report).** Sparrow writes `merged.joint_level(features)` and `merged.resolvable_blur(cx, n_line,
   fnum, pitch)` (pure numpy) and a check script that reads `magpie-data/eagle-jl2/jl-v2-constants.json` (20 vectors: inputs and
   expected u, D_n, u_lim, S, level, cap) and compares to 1e-9 (u, D_n, u_lim) and exactly (level, cap). The system MTF uses the
   orientation-averaged pixel x OLPF x polychromatic diffraction of `proto/2026-10-24-mtf-score.py` (9 angles 0-90 deg, the 19
   wavelengths there); the bin counts n_j come from the window side (`proto/2026-10-25-resolvable-blur.py` `bin_counts`) and must
   equal the library's n.
1. **Python, `field/rawgate.py`:** next to `cutofflib.read` in `features()`, store the noise power per bin from the frame's own line,
   `raw_nline` = sum over the cutoff square's Tukey window of w^2 (a m + b) with m the mean of the two green planes (numpy, the
   window is already in memory). The square must be the library's square (`cutofflib.square`); below the minimum side there is no
   raw_cx: then the ceiling falls back to D_n = 0 (no allowance) and the frame is marked. GATE_V and CACHE_V bump.
2. **Python, `field/merged.py` (MODEL_V merged27):** JL from the exported constants (median fill + missing flag of fa_tile75,
   standardise, de-bias with the exported slopes times Ln, ridge weights, calibration); u_abs = u (one-shot; rank by u); S = 100
   2^-max(0, u - u_lim) with **u_lim = log2 hypot(D_PIX, airy, D_n)** (note: hypot, not the shipped max(D_PIX, airy), as in the fits);
   caps: motion, SN_MAX, no edge tile; unreadable at most Soft. `burst_explain` keeps its interface. One-shot test in the commit.
3. **Content Router for the unreadable rule:** port the router rule (a dozen lines, `proto/2026-10-24-content-router.py`) on the 5az
   class map. The class map is numpy (0.19-0.25 s per frame); for a 7000-frame shoot port `sharp_raw_classmap` to sharplib C++
   (spec and vectors `proto/2026-10-20-pp-vectors.py`, `pp-lib.py`), step 0 parity against the numpy oracle. Bounded and separable:
   on the pair sets the rule changes no frame, so the score can merge before it, with the rule behind a switch until the port lands.
4. **Inputs everywhere:** pass raw_cut, tdf / tdm, raw_cx, raw_nline and the router state through `pairscore` (Pair Rating crops),
   user boxes and subject masks (for a mask ROI the cutoff square is the bounding box: mark it, as raw_cx's mask flag does).
5. **Docs:** ALGORITHMS.md rows Joint Level *(proposed)* and Resolvable Blur *(proposed)*; STATUS.md; the Noise Ceiling (SN_MAX)
   row unchanged.
6. **Acceptance before merge (owner rule):** woodpecker runs `analysis-scripts/pairval/validate.py --joint` from the RAWs at the
   branch (no frozen file) and reproduces sections 5.1-5.6 within rounding; the owner sees 5.4 (H cost) and 5.6 (diag) first.

## 7. Owner decisions left

1. **Which human evidence carries the level of small, low-contrast eye boxes at ISO 3200-16000.** The stacks and N (JL: owner-sharp
   eyes read soft / very soft) or the diag verdicts (merged25: sharp, at the price of 0805 sharp and 14 % of far-defocused stack
   frames sharp). Neither Line Width nor the ceiling resolves it. More owner grades of exactly that kind (eye boxes, ISO 3200-6400,
   near-miss style) are the only way to settle it.
2. **The one-shot cost in H (ISO >= 6400): -3.6 points [-6.1, -0.1] against burst-relative merged25**, now a formal kill cell. The
   owner's rule forbids burst relativity in the score; accepting JL means accepting this cost (or adding the burst ranking back as an
   advisory, not in S).
3. **Ceiling:** Resolvable Blur (physics, per frame; adds 0-0.15 octave; stricter than 0.12 at high ISO) or no noise allowance at
   all (the owner's robust floor is flat). My pick: Resolvable Blur, because it also scales with box size and contrast, which a slope
   on Ln cannot.
4. Unchanged from the audit: whether a *faint* unreadable frame of a small low-contrast target should be unrated (Empty Target
   *noisy*) instead of at most Soft; not seen in these data.

## 8. Checked, derived, inferred

- Checked numerically: every table above, from readings re-measured from the RAWs at main (parity with the audit's k 1 arm exact);
  oracle cross spectrum = library raw_cx (5e-11); N from V vs from the noise line; the ceiling's d' calibration, phase sign, slope,
  blur independence, area and contrast laws on synthetic data; one-shot equality (0) for JL and JLL; the floor-slope analysis
  (OLS, Theil-Sen with scene bootstrap, the high-F stacks' vertex position).
- Derived: the Fisher information of the cross spectrum on the blur variance; the slope regimes 1/2 and 1; D_n ~ A^-1/4; the noise
  power from the noise line; the low-bin choice from the disc MTF (a 16 px disc keeps >= 70 % of the power below 0.019 cy/px).
- Assumptions (stated, not fitted): natural-scene exponent 2 (sensitivity: alpha 1.6 / 2.0 / 2.4 -> in-focus D_n 0.14 / 0.19 /
  0.25 px); OLPF d 1 px (KB 5bh inferred 0.8-1.0); d' = 1; D_PIX 0.9 as shipped. The van der Schaaf citation is from memory.
- Inferred (agent): why the 10 high-F stacks have a large floor (focus plane missed or blurred anchor base); that Line Width fails at
  >= 6400 because the z >= 5 test lets noise ridges through.
- Not tested: aperture (all stacks f/5.6); the router on owner content labels; Subject-mode masks; a sub-pixel catchlight fit.

## 9. Remaining

- `validate.py --joint` (the runtime harness) is a build step; the numbers here come from `fit2.py`.
- A sub-pixel point-source fit for catchlights, if the owner wants a PSF reading on eyes (needs eye frames with owner grades).
- More owner level grades on small eye boxes at ISO 3200-6400 (decision 1).
