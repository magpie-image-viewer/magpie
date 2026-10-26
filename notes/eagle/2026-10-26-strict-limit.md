# Stricter system limit for level v3 and the censored RAW Edge Width floor (eagle, 2026-10-26)

Owner decision (2026-10-26): "Stricter limit it is." Baseline: level v3 as shipped in merged30, main 06fa9a1.

- Prototype: `notes/eagle/proto/2026-10-26-strict-limit.py` (`level(f, smear, lim, floor)`; `selftest()` is synthetic).
- Scripts and outputs: `<magpie-data>/eagle-strict-limit/`:
  - `run_shoots.sh`: af_field at 06fa9a1 on the rated shoots and the BIF folder;
  - `c_shoots.py`: `rows_shoot_*.json`;
  - `a_floor.py`, `a2_quant.py`: in-focus floors;
  - `e_eval.py`: `eval.md`;
  - `cand_strict.py`, `run_lc.sh`, `lc/*.md`: levelcheck, measured once, then re-judged per arm;
  - `g_sens.py`: scale sensitivity.

Labels:

- **Human:** eye grades (26), the owner's card peaks and controls (12 + 4), N grades (134 local), BIF grades (116-frame folder), the
  H/C/P pairs (1478), diag. Eyes, card peaks and diag are acceptance checks only.
- **Human-derived:** u_geo stacks.
- **Agent reference, owner-endorsed:** card Burst Octaves peaks.
- **Agent measurement, no labels:** the rated-shoot shares.
- Nothing was fitted to a label. The one measured constant (DQ, the q16 floor) comes from the reference stacks.

## 1. Answer

1. **Today's shares** on the 4172-frame rated-shoot set (af_field at 06fa9a1, 4156 frames with an S):
   - all frames: 49 / 12 / 19 / 20 % (sharp / likely / soft / very soft), against the 5 / 15 / 35 / 45 target;
   - 1643 frames (40 %) read S = 100.
   Per band, section 2.
2. **What physics says about the limit.** No physical limit can be stricter at the calibration aperture.
   - Level v3's forward lines were fitted on the label u_t = log2 hypot(D_PIX, KD airy, D_def). So the shipped limit without its noise
     term *is* the calibration floor u_c: a frame in perfect focus reads u_c on average. Move D_PIX or KD in the labels and in the
     limit together, and S at focus does not change.
   - D_PIX 0.9 is not a measurement. The u_geo floor F is unidentified below the f/5.6 diffraction disc: 20 of 59 stacks sit at
     0.89-0.90, the optimizer's start region (section 3.1).
   - Physics brackets D_PIX at 0.49 (pixel box only) to 0.97 (pixel + low-pass filter sigma 0.5 px). D_PIX 0.9 implies a low-pass sigma of
     0.45 px, which is plausible. The "pixel + OLPF + diffraction" route therefore gives no stricter D_PIX; at f/2.8-4 it is slightly
     more lenient.
   - The measured in-focus floor of u (stack best + card peaks, 77 stacks) sits at the shipped limit: median e = +0.02 [0.00, +0.12].
3. **What physics does change: the diffraction scale.** The shipped KD 0.6 is a fit with a flat profile over 0.3-0.8. The derivation
   gives 0.42:
   - the LSF-peak disc of a Gaussian Airy core is 3.19 sigma = 0.80 x the equal-variance airy;
   - the u_geo px scale is 1.9 (KNOWLEDGE 5bm);
   - 0.80 / 1.9 = 0.42.
   KD 0.42 makes the limit stricter by 0.05 / 0.10 / 0.18 / 0.22 / 0.31 / 0.40 octaves at f/2.8 / 4 / 5.6 / 7.1 / 10 / 16. The owner's N
   grades (f/7.1-14, never fitted) support it: N AUC 0.688 -> 0.776, graded pairs 70.7 -> 77.9 %. So does BIF: AUC 0.692 -> 0.807.
4. **The ew floor defect.** Censor it in the posterior, not in the min.
   - The brief's literal meeting point is u = (log2 0.45 - 0.088) / 0.458 = -2.71. That is still 2.7 octaves under every limit, so it
     changes nothing.
   - The physically consistent point is u_c. A reading at the 0.40 px end says "at or below the reading's floor", and that floor
     (0.45 px optical sigma) lies under the system's own optical floor, so on the label scale it says "at the calibration floor".
   - **In the min** (u_ew_c = max(u_ew, u_c)), every pair of floor frames ties at the floor's S. Case 2 fails as a tie under every
     stricter limit (LQ 90 / 90, LK 99.1 / 99.1).
   - **In the posterior** (a floor reading multiplies the u2 posterior by Phi(b_ew (u_c - u) / sd_ew)), u2 orders the two frames.
     Case 2 passes (EpK 0609 97.4 > 0608 90.5).
5. **Recommendation: EpK.** The limit becomes u_lim = log2 hypot(D_PIX 0.9, 0.42 airy) + 0.12 Ln. RAW Edge Width is censored at u_c,
   in the posterior for floor readings and in the min (max(u_ew, u_c)) elsewhere. Results:

   | check | base | EpK |
   |---|---|---|
   | shoot shares (sharp / likely / soft / very soft) | 49 / 12 / 19 / 20 | 44 / 15 / 20 / 21 |
   | shoot frames at S 100 | 1643 | 873 |
   | levelcheck frames at S 100 | 139 / 188 | 88 / 188 |
   | pair ties at 100 / 100 | 38 | 12 |

   - Pairs: +0.30 [-0.08, +0.89] points, 23 flips (+16, -7), 20 top-5 flips (+15, -5).
   - Diag: Cases 2-7 pass, Case 8 fails as known.
   - Card-peak rule: pass.
   - Eyes: 20/26 within one, against today's 21/26. The one loss is 1018 (owner sharp, S 45.7 -> 44.0: a band-edge frame with a 1.1-octave
     u2 over-read and no edge reading). No owner-sharp eye reads Very soft.
6. **Not a fit to the shares.** Every candidate stays far from 5 % Sharp: the strictest, LQK, gives 40 %.
   - The owner's shoots read 64-85 % Sharp outside the card-101 portraits (32 %).
   - Bringing the share to 5 % would need a limit about 1.5-2 octaves under the calibration floor. That is not physics; it would be a
     band or policy change.
7. **Killed:**
   - LQ (q16 floor) and LQK: Case 5 at 73.6 / 70.9, and LQK also Case 7;
   - LP (derived D_PIX 0.97): Case 4 tie, and more lenient at f/2.8;
   - every min-form censor (E, LK, LQ, LQK) and ErK: Case 2 tie;
   - EpQ: eyes 18/26, three owner-sharp eyes Soft, Case 5.
8. **Runtime defect found** (separate fix; section 6). `level_of` caps on `f.get('fa_tile75') is None`, but a NaN Box Edges reading
   passes that test while the posterior skips it. It affects 190 of 4172 shoot frames, 18 of which change S.

## 2. Today's shares (task 1)

af_field at main 06fa9a1 on the six folders of the merged27 4172-frame set (`docs/viewer/ALGORITHMS.md`, merged27 row):

- card-101EOSR5 2348, park1 855, park30sep 314, card-100EOSR5 236, card-102EOSR5 240, cam0929-card1 179 main-model frames.
- Burst analysis and `rawgate.score_frames` as af_field main does them.
- Offline replay of `levelv3.level_of` = runtime S on 4172 / 4172 frames (with NaN kept; see section 6).

Shares are sharp / likely / soft / very soft in % of the frames with an S; n100 is the number of frames at S = 100. Target 5 / 15 / 35 / 45.

| cut | n | today | n100 | EpK | n100 |
|---|---|---|---|---|---|
| all | 4156 | 49 / 12 / 19 / 20 | 1643 | 44 / 15 / 20 / 21 | 873 |
| card-101EOSR5 (portraits, f/5.6) | 2348 | 32 / 11 / 27 / 30 | 574 | 29 / 12 / 28 / 31 | 266 |
| park1 (birds, f/7.1-10) | 854 | 73 / 14 / 9 / 4 | 518 | 67 / 19 / 9 / 6 | 284 |
| park30sep | 314 | 80 / 14 / 3 / 3 | 211 | 71 / 22 / 4 / 4 | 126 |
| card-100EOSR5 | 226 | 41 / 13 / 14 / 32 | 53 | 33 / 20 / 14 / 33 | 26 |
| card-102EOSR5 | 240 | 66 / 17 / 8 / 9 | 144 | 62 / 18 / 10 / 11 | 96 |
| cam0929-card1 (f/11-16) | 174 | 85 / 6 / 2 / 7 | 143 | 80 / 9 / 3 / 7 | 75 |
| ISO < 1600 | 2189 | 54 / 15 / 21 / 9 | 922 | 49 / 18 / 23 / 10 | 484 |
| ISO 1600-5000 | 1185 | 36 / 7 / 21 / 36 | 356 | 33 / 9 / 22 / 37 | 202 |
| ISO 6400-12800 | 617 | 62 / 11 / 6 / 21 | 328 | 56 / 15 / 6 / 23 | 171 |
| ISO >= 16000 | 165 | 25 / 9 / 13 / 52 | 37 | 22 / 8 / 14 / 55 | 16 |
| f/4.5-6.3 | 2515 | 35 / 11 / 26 / 28 | 643 | 31 / 12 / 27 / 29 | 293 |
| f/7.1-9 | 989 | 71 / 15 / 8 / 5 | 598 | 65 / 20 / 9 / 6 | 338 |
| >= f/10 | 652 | 71 / 11 / 5 / 13 | 402 | 64 / 15 / 7 / 14 | 242 |
| BIF folder (owner-graded, 101 main) | 101 | 78 / 17 / 2 / 3 | 67 | 73 / 20 / 4 / 3 | 52 |

- No frame of the set is at f/4 or wider.
- The f/7.1+ frames read Sharp twice as often as the f/5.6 frames. That is consistent with a limit that is too lenient at narrow
  apertures (KD 0.6), but it is confounded with content: the f/7.1+ frames are park birds, the f/5.6 frames card-101 portraits.

## 3. Deriving the limit (task 2)

### 3.1 Units and what is identified

- **u and its label.** u is log2 of the equal-disc diameter in u_geo px.
  - Every level v3 forward line (BE, CUT2, EW) was fitted on u_geo stacks, with label u_t = log2 hypot(D_PIX, KD airy, D_def) and
    D_PIX 0.9, KD 0.6 (constants_r2 'kd').
  - So u_c = log2 hypot(0.9, 0.6 airy) is where an in-focus frame reads, and `levelv3.limit` = u_c + 0.12 max(0, Ln). **The limit and
    the calibration floor are one number** (derived).
  - Change D_PIX or KD in both places (labels refit and limit) and S at focus stays where it is. Change it in the limit only, and the
    frame is asked to read sharper than the calibration's own "in focus".
- **D_PIX 0.9 is not measured.** It is quoted as "the median stack floor F" (KNOWLEDGE 5ak). In `ugeo.json` (59 stacks):
  - F sits at 0.89-0.90 on 20 stacks, and at 0.996-1.000 on 7 more.
  - The stack model D0 = hypot(airy 1.22, F) at f/5.6 is flat in F below about 1 px.
  - `2026-10-18-stack-geometry.py` starts log F at 0 (F = 1) under a zero-mean prior. The median is the optimizer's resting point, not
    a measured floor (checked: sorted F list).
- **Physics in the same units (derived).**
  - Box Edges reads the LSF peak. A Gaussian of sigma has the LSF peak of a uniform disc of D = 3.19 sigma (disc LSF peak 4 / (pi D);
    Gaussian 1 / (sigma sqrt(2 pi))).
  - The u_geo px scale is r = D_spec / D_geo = 1.9 [1.66, 2.19] (5bm, within-stack spectral ratio).
  - Hence D = 3.19 sigma / r:

    | term | physical sigma (px) | D in u_geo px |
    |---|---|---|
    | pixel box | 1/sqrt(12) = 0.289 | 0.485 |
    | pixel + OLPF 0.5 (Canon fits an OLPF; strength inferred) | 0.577 | **0.97** |
    | D_PIX 0.9 implies | sigma_olpf = 0.45 px | 0.9 |
    | diffraction (Airy core sigma = 0.42 lambda N = airy / 4) | airy / 4 | 0.80 airy / r = **0.42 airy** |

  - So the physical D_PIX is 0.9-0.97. It is not stricter; a pixel-only 0.49 would ignore the low-pass filter the body carries.
  - The physical KD is 0.42 [0.37, 0.48]. The shipped 0.6 is a fit whose profile is flat over 0.3-0.8 (u_geo stacks: 38 of 42 at
    f/5.6, so KD is barely identified).

### 3.2 The measured in-focus floor (candidate a)

e = u - u_lim (shipped), runtime readings (`a_floor.py`, `a2_quant.py`). Group sources: u_geo **human-derived**, card peaks agent
(owner-endorsed).

| group | n | e(u2) median [q10, q90] | e(u_ew) gated | e(min) | share e <= 0 |
|---|---|---|---|---|---|
| u_geo stack best | 33 | +0.07 [-0.21, +0.43] | +0.25 [-2.55, +0.68] | -0.06 | 0.64 |
| u_geo D_def <= 1 px | 53 | +0.12 [-0.17, +0.80] | +0.33 [-2.07, +1.22] | -0.03 | 0.55 |
| card peaks (f/4) | 44 | +0.12 [-0.24, +1.46] | +1.49 [+0.34, +2.33] | +0.12 | 0.33 |
| pooled best focus, ew censored at u_c | 77 | q16 -0.19 [-0.24, -0.07], median +0.02 [0.00, +0.12] (stack bootstrap) | | | |

- The shipped limit is the median best-focus floor.
- The low tail of e(min) is RAW Edge Width extrapolated below its support (q10 -2.07 on u_geo in focus), not resolved sharpness.
- Noise slope of in-focus e(u2) on max(0, Ln): u_geo +0.27 (Theil-Sen +0.32, n 53, mostly < 1600 plus 8 frames at >= 25600); card peaks
  0.00 (n 44, ISO 800-51200). BETA 0.12 lies between: unchanged.
- **The "lean strict" floor quantile** (LQ: limit = u_c + q16 = -0.19) is the only stricter limit the floor data give. It is a confidence
  policy (1 sd of the in-focus scatter), not physics.

### 3.3 Synthetic check of the mechanism (`selftest()`)

- In-focus frame, u2 sd 0.30, u_ew sd 1.36 octaves: one reading reads S 100 on 0.501 of the draws.
- min(u2, u_ew) reads S 100 on 0.751, and so does the min-censored form under the shipped limit.
- With the limit DQ below the floor, 0.261 read S 100 and the median S is 87.6.
- So under the shipped limit the floor censor changes no S (also confirmed on the real data: E = base on every frame). It bites only
  together with a limit below u_c, which is what the brief said.

## 4. The censored floor (task 3)

| form | rule | Case 2 (0608 / 0609) under L0 / LK / LQ | owner-sharp floor eyes 0529 / 0698 / 0630 under LK |
|---|---|---|---|
| shipped | u_ew = -3.08 at the floor | 100 / 100, 99.1 / 99.1, 100 / 100 | 100 / 100 / 100 |
| E: min | u = min(u2, max(u_ew, u_c)) | 100 / 100, 99.1 / 99.1, 90 / 90 (tie) | 100 / 100 / 100 |
| Ep: posterior at u_c | floor: u2 posterior x Phi(b_ew (u_c - u) / sd_ew); off the floor: as E | 93.9 / 100, 90.5 / 97.4, 82.2 / 88.5 | 49 / 45 / 61 |
| Er: posterior at 0.45 px | floor: x Phi((log2 0.45 - a_ew - b_ew u) / sd_ew) | 100 / 100, 100 / 100, 95.2 / 99.3 | 70 / 65 / 82 |

- The min form makes every pair of floor frames tie at the floor's S. That is physically honest, since the reading cannot separate s 0
  from 0.4 px (ew-floor note), but it fails Case 2 under every limit.
- The posterior form lets u2 order them. It costs the floor eyes: they go to Probably sharp, their u2 over-read being as large as 1.71
  octaves.
- Er (the steepest legitimate pull) keeps the eyes higher but ties Case 2 at 100 under LK.
- Recommended: Ep.

## 5. Candidates through the levelcheck path (task 4)

Arms: limit x floor rule.

- Limits: L0 shipped; LK = hypot(0.9, 0.42 airy); LP = hypot(0.97, 0.42 airy); LQ = u_c - 0.19; LQK = LK - 0.19. Every limit adds 0.12 Ln+.
- Floor rules: E = min; Ep = posterior at u_c; Er = posterior at 0.45 px.

The levelcheck is measured once (`cand_strict.py`, `readings.read_frame`), and each arm is re-judged with `--scores`. Base reproduces 139
/ 188 at S = 100.

| arm | eye within one (rule >= 80 %) | eye owner-sharp VS / Soft+ | card-peak rule | diag fails (Case 8 known) | extras 0348 / 0491 / 1145 sharp | N AUC | N graded pairs | levelcheck S 100 / Sharp of 188 |
|---|---|---|---|---|---|---|---|---|
| base | 21/26 PASS | 0 / 0 | PASS | 2 order (tie), 8 | 2/3 | 0.688 | 70.7 % | 139 / 161 |
| E | 21/26 PASS | 0 / 0 | PASS | 2 (tie), 8 | 2/3 | 0.688 | 70.7 % | 139 / 161 |
| Ep | 21/26 PASS | 0 / 0 | PASS | 8 | 2/3 | 0.685 | 70.2 % | 132 / 157 |
| LK | 20/26 FAIL (1018) | 0 / 1 | PASS | 2 (tie), 8 | 2/3 | 0.770 | 78.4 % | 88 / 156 |
| LP | 21/26 PASS | 0 / 0 | PASS | 2 (tie), 4 (tie), 8 | 2/3 | 0.776 | 78.4 % | 97 / 158 |
| LQ | 20/26 FAIL (1018) | 0 / 1 | PASS | 2 (tie), 5 (73.6), 8 | 1/3 | 0.727 | 76.8 % | 82 / 153 |
| LQK | 20/26 FAIL | 0 / 1 | PASS | 2, 5, 7, 8 | 1/3 | 0.797 | 83.0 % | 54 / 140 |
| **EpK** | **20/26 (1018)** | **0 / 1** | **PASS** | **8** | **1/3 (0491 72.8)** | **0.776** | **77.9 %** | **88 / 150** |
| EpP | 21/26 PASS | 0 / 0 | PASS | 4 (tie), 8 | 2/3 | 0.782 | 77.9 % | 97 / 154 |
| EpQ | 18/26 FAIL | 0 / 3 | PASS | 5, 8 | 0/3 | 0.744 | 76.4 % | 87 / 148 |
| ErK | 20/26 FAIL (1018) | 0 / 1 | PASS | 2 (tie), 8 | 2/3 | 0.790 | 79.5 % | 94 / 154 |
| ErQ | 20/26 FAIL | 0 / 1 | PASS | 5, 8 | 1/3 | 0.760 | 77.7 % | 91 / 151 |
| ErP | 21/26 PASS | 0 / 0 | PASS | 2 (tie), 4 (tie), 8 | 2/3 | 0.794 | 79.5 % | 101 / 157 |

### EpK diag (S; acceptance only)

| case | frames | S | verdict |
|---|---|---|---|
| 2 | 0608 / 0609 | 90.5 / 97.4 | PASS (strict) |
| 3 | 0805 | 18.5 | PASS |
| 4 | 1261 / 1262 | 93.3 / 100 | PASS |
| 5 | 1343 | 81.0 | PASS |
| 6 | 1966 / 1969 | 100 / 100 | tie allowed |
| 7 | 2191 / 2193 | 100 / 81.5 | PASS |
| 8 | 0031 / 0032 | 51.2 / 100 | FAIL (known) |

- Other owner-sharp diag frames: 0010 62.1 (base 100) and 0491 72.8 (base 100), both Probably sharp. Both are floor frames whose u2 reads
  them 0.5-0.7 octaves over the limit.
- Eye loss 1018: f/2.8, ISO 6400, u2 1.19 (no gated edge reading), u_lim 0.06 -> 0.01. S 45.7 -> 44.0 crosses the Soft cut at 45.
  Today it already reads one level under the owner. Any stricter limit moves it.
- N under EpK, by owner grade:
  - sharp: 94 / 2 / 0 / 0;
  - slight: 25 / 7 / 0 / 2 (two slight frames go Soft -> Very soft);
  - soft: 0 / 2 / 2 / 0.
- Reference stacks: card AUC 0.954 (base 0.954); card soft frames at Probably sharp or better 38 / 633 (base 43); card peaks Sharp 25 / 44
  (base 26); u_geo AUC 0.990; u_geo in focus Sharp 38 / 53 (base 44).

### Owner pairs H/C/P, ranked by S (ties and unrated 0.5)

Replay of the level on the runtime readings (`eagle-ew-floor` rows at 6dc4b17; base S = `merged.explain` at 06fa9a1 to 0 on the 213 diag /
eye / N frames). Top 5 = both frames in the burst's top 5 by base S among its pair crops: 443 pairs, not RULES.md's 258.

| Adjustment Step | All Pairs Agreement | All Pairs Flips vs Baseline | Top-5 Pairs Agreement | Top-5 Flips vs Baseline |
| :--- | :--- | :--- | :--- | :--- |
| Baseline (main 06fa9a1, merged30) | 1133.5/1478 (76.69%) | 0 (0.00%) | 324/443 (73.14%) | 0 (0.00%) |
| Ep (censor only) | 1133/1478 (76.66%) | 1 (0.07%) (+0, -1) | 323.5/443 (73.02%) | 1 (0.23%) |
| LK | 1138.5/1478 (77.03%) | 18 (1.22%) (+14, -4) | 329.5/443 (74.38%) | 15 (3.39%) |
| LQ | 1138.5/1478 (77.03%) | 18 (1.22%) (+14, -4) | 329.5/443 (74.38%) | 15 (3.39%) |
| **EpK** | **1138/1478 (77.00%)** | **23 (1.56%) (+16, -7)** | **329/443 (74.27%)** | **20 (4.51%) (+15, -5)** |
| EpP | 1138/1478 (77.00%) | 19 (1.29%) (+14, -5) | 328.5/443 (74.15%) | 19 (4.29%) |
| LQK | 1138.5/1478 (77.03%) | 32 (2.17%) (+22, -10) | 331.5/443 (74.83%) | 27 (6.09%) |

Paired differences vs base, in points [scene-bootstrap 95 % CI]:

| arm | all | H | C | P | < 1600 | 1600-5000 | >= 6400 |
|---|---|---|---|---|---|---|---|
| base % | 76.7 | 74.2 | 84.2 | 84.0 | 88.4 | 84.8 | 74.3 |
| Ep | -0.03 [-0.14, 0] | 0 | -0.15 [-0.71, 0] | 0 | -0.40 [-1.56, 0] | 0 | 0 |
| EpK | +0.30 [-0.08, +0.89] | -0.05 [-0.30, +0.17] | +0.93 [-0.65, +2.22] | +4.26 [0, +13.05] | 0.00 [-2.78, +2.60] | +2.12 [+0.82, +4.82] | +0.08 [-0.18, +0.54] |

- No CI lies entirely below 0 in any cell.
- Ties at 100 / 100: 38 under base, 12 under EpK.

### Scale sensitivity (`g_sens.py`; KD = 0.80 / r)

| r | KD | shoot shares | shoot n100 | Case 2 (0608 / 0609) | Case 5 | Case 7 (2193) | eye 1018 | N AUC |
|---|---|---|---|---|---|---|---|---|
| 1.66 | 0.48 | 46 / 13 / 20 / 21 | 1045 | 91.5 / 98.5 | 82.0 | 84.0 | 44.5 | 0.762 |
| 1.9 | 0.42 | 44 / 15 / 20 / 21 | 873 | 90.5 / 97.4 | 81.0 | 81.5 | 44.0 | 0.776 |
| 2.19 | 0.37 | 43 / 15 / 20 / 22 | 728 | 89.6 / 96.5 | 80.3 | 79.4 | 43.6 | 0.776 |

Every verdict is the same across the measured range of r.

### Kill criteria for the build

Fire at the commit, with `validate.py` and levelcheck recomputed from the RAWs:

- a paired CI entirely below 0 in any set or ISO band;
- any of diag Cases 2-7 failing;
- an owner-sharp eye reading Very soft;
- an eye within-one loss other than 1018;
- the card-peak rule failing.

## 6. What sparrow must build (task 5)

All in `field/levelv3.py`; one commit; `merged.MODEL_V` merged30 -> merged31. The pairscore cache key carries MODEL_V; no CACHE_V or
GATE_V bump, because no reading changes.

1. `KD_LIM = 0.80 / 1.9`, with the derivation in the comment: LSF-peak equivalence of a Gaussian Airy core, divided by the u_geo px scale
   of KNOWLEDGE 5bm.
   - `limit()` uses KD_LIM.
   - `KD` (0.6) stays: it is the forward lines' calibration constant. Rename its comment to "calibration floor of the forward lines".
   - New `u_floor(airy) = log2 hypot(D_PIX, KD airy)`.
2. RAW Edge Width censored at u_floor (part `ew`):
   - **(a) Off the floor:** `ue = max(ue, u_floor)`.
   - **(b) At the floor** (`ew_s <= 0.40 + 1e-9`, gated z_f >= 3): no min. Instead u = the median of the u2 posterior multiplied by
     `_norm_logcdf(EW['b'] * (u_floor - U_GRID) / _sigma(EW['sg'], ln))`. That is `posterior()` with one extra log term; reference code
     `posterior_with_floor(at='uc')` in the prototype.
   - With no BE / cutoff reading at all, u = u_floor.
3. **Fix the NaN cap bypass** (runtime defect; separate commit, same version bump or its own):
   - Today `capped = bool(smear) or f.get('fa_tile75') is None`. A NaN Box Edges reading is "present" for the cap but skipped by the
     posterior.
   - Use `_lg(f.get('fa_tile75')) is None`.
   - 190 / 4172 shoot frames carry NaN fa_tile75; 18 of them change S (each reads up to 100 today where the cap rule says 73.9).
   - This is an owner-visible level change. magpie or the owner decides whether it ships with EpK.
4. Docs:
   - ALGORITHMS.md, Level Posterior / Fusion Score rows: the limit formula, KD_LIM, the floor censoring;
   - STATUS.md, version table.
5. Acceptance at the commit:
   - levelcheck (`cand_runtime`);
   - `validate.py` H/C/P (the Order Stability table recomputed from the RAWs);
   - `tools/check_diagnostic_cases.py`;
   - af_field shares on the six shoot folders (expect 44 / 15 / 20 / 21).
   - Compare each against this note.

Cost:

- One extra 750-point posterior on gated floor frames only (237 of 4156 rated shoot frames, 5.7 %), well under 1 ms each.
- No C++ change and no cache rebuild of the readings. The level is recomputed from stored features.

## 7. Open, and what would settle it

- **A consistent refit.** The forward lines were fitted with KD 0.6 in u_t. With KD_LIM 0.42 only in the limit:
  - at f/5.6, about 0.18 octaves of EpK's strictness is a label-model offset, not a demand for sharper frames;
  - refitting BE / CUT2 / EW on u_t with KD 0.42 would return f/5.6 saturation to about today's level and keep the aperture slope.
  - Do it before any later refit of the forward lines, and decide then whether the owner wants the offset (strictness) kept explicitly.
- **D_PIX from a measurement.** It needs a stack whose floor is not hidden by diffraction: f/2.8-4, a static high-contrast target, fine
  steps. The 70-200 f/2.8 stack proposed in 5ca does both. Until then D_PIX 0.9 rests on physics with an inferred OLPF.
- **The shares target** (5 % Sharp) is not reachable by any physical limit on these shoots (section 1, item 6). If the owner wants it, it
  is a band or policy decision, for example a stated offset below the floor. That is the LQ family, and Case 5 kills LQ at -0.19.

## 8. Derived, checked, cited, guessed

- **Derived:**
  - limit = calibration floor;
  - the D = 3.19 sigma LSF-peak equivalence;
  - KD 0.42 and D_PIX 0.485 / 0.97;
  - the meeting point -2.71;
  - the min-of-two bias.
- **Checked numerically:**
  - selftest (0.501 / 0.751 / 0.751 / 0.261);
  - replay = runtime S on 4172 shoot frames and on 213 reference frames;
  - base levelcheck 139 / 188;
  - every table above;
  - the F pile in ugeo.json.
- **Cited:**
  - u_geo scale 1.9 [1.66, 2.19] (KNOWLEDGE 5bm);
  - the KD profile, flat 0.3-0.8 (5cb);
  - OLPF presence (KNOWLEDGE 7);
  - the ew floor mechanism (5cf).
- **Guessed / inferred:**
  - the OLPF strength (0.45-0.5 px);
  - that the u_geo scale ratio applies to diffraction the same way as to defocus.
