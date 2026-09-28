# Batch 14: dart-only A/D −2 vs +2 stall test (`bird-sim2.html?test=dart`)

Analysis of 2026-09-24. Data: `cr3/batch14/bird_frames.csv` (decoded earlier by `af_bird.py`; not re-run).
Scripts and outputs: `<scratch>/opus14/`
(called `opus14/` below). The stall definition and the metric code come from the batch-13 validator
(`scratchpad/val13/met.py`, `stall.py`), imported unchanged. No repo script was edited.

## 1. Verdict

**The lead got stronger, but it is still not established.** A/D −2 stalled on darts about twice as often as A/D +2.
This is the same direction as in batch 13.

- **Primary (pre-registered), unpaired:**
  - Stall rate: A/D −2 **14/44 = 31.8 %** [Wilson 20.0, 46.6] vs A/D +2 **7/45 = 15.6 %** [7.7, 28.8].
  - Risk difference (+2 − −2): **−16.3 points**, Newcombe 95 % CI [−32.9, +1.5]; bootstrap [−34.2, +1.7].
  - Fisher exact p = **0.085**. Exact block-label permutation (18 blocks) p = **0.197**; session-stratified p = 0.194.
- **Paired (true matched pairs):** 34 pairs of takeoffs, each pair flying the same path in adjacent blocks of the same session.
  - Stalls: −2 13/34 vs +2 3/34. Discordant pairs: 12 stalled only at −2, 2 only at +2. McNemar exact p = **0.013**.
  - Risk difference −29 points [−47, −9].
  - With block pairs as the unit (7 clusters), the exact sign-flip p is **0.094**.
- **Fragility:**
  - The very first block of the day (A/D −2) stalled in 4 of 5 takeoffs. Without that block: −2 10/39 vs +2 7/45, RD −10 points, Fisher p = 0.29.
  - Stall counts are over-dispersed across blocks: at −2 the dispersion test gives p = 0.084, so the blocks cluster. The block-level tests (p = 0.09–0.20) are the honest ones.
- **Edge sensitivity:** the near-end strip clip is now flagged `edge`. If an `edge` still counts whenever its reading is a valid floor on the error, two more +2 takeoffs become stalls. This is the closest match to how batch 13 behaved.
  - Result: 14/44 vs **9/45**, RD −11.8 points [−29.1, +6.4], Fisher p = 0.23; McNemar p = 0.077.
- **Magnitude, given a stall, is the same at both settings:**
  - Median run 6–7 stills, about 200–230 ms.
  - Lens about 60–65 mm behind the head (worst still about 78 mm).
  - Onset about 1.1–1.2 s after takeoff.
  - The EXIF lens distance confirms the stall in a median of 100 % of stall stills.
- **Continuous lag metrics:** the paired analysis favours +2. Along travel at 200–400 mm/s: +5.1 mm [+1.9, +8.2]; fitted lag τ: −11.8 ms [−23.5, −1.1]. As in batch 13, this comes from the stall takeoffs. In pairs without a stall, every lag contrast is small and not significant (+2 to +3 mm).
- **Everything else is the same at both settings:**
  - box on the bird 88.8 vs 88.3 %;
  - freezes 34 vs 33 %;
  - box loop τ 27.5 vs 28.1 ms;
  - in focus with the box on 46 vs 48 %.
- **First-loss lead:** the box first left the bird 583 ms earlier at +2 (p = 0.033). It disappears when the loss must last 2 or more stills (−127 ms [−740, +487]), so it is single-still overlap dips, not box loss.
- **Stop overshoot:** untestable. Darts have no stops (3 hover stills in the whole batch).

**Practical reading (lead, not finding):** on fast erratic flights at TS 0, A/D −2 may let the lens hang back about
60 mm (≈ 2.3 DOF at 0.89 m, f/1.4) for about 0.2 s roughly twice as often as A/D +2. No metric in batch 13 or 14 shows a cost for
+2. So "avoid A/D −2 for erratic birds" is a cheap hedge, but it is not demonstrated.

## 2. Pre-registration

The definitions were written to `opus14/prereg14.txt` after the inventory and the path check. That was before
any stall label or A/D split had been computed. The coarse per-setting table in `bird_summary.txt` had already been seen.

- **Primary stall (batch-13 validator, code imported verbatim from `val13/met.py` and copied from `val13/stall.py`):**
  - at least 5 consecutive flight stills (validator `drop` dedupe, camera-time order);
  - `af_overlap` ≥ 0.25, not frozen, `focus_state == 'ok'`;
  - error along travel e = sign(v)·(z_focus − z_head) ≤ −40 mm, with |v| > 50 mm/s (v from a ±2-still central difference).
- **Check that the code reproduces batch 13:** `python3 stall14.py batch13` gives −2 4/26 and +2 0/18, the same four takeoffs as the validator (`val13/stall.txt`).
- **Pre-declared variants:**

  | Variant | Change from primary |
  |---|---|
  | S_floor | An `edge` still counts when the clip direction makes its recorded error a floor: near-end clip while receding, or far-end clip while approaching. |
  | S_upper | Every box-on `edge` still counts. |
  | S_ahead | e ≥ +40 mm (lens ahead). |
  | S_either | Behind or ahead. |
  | S_len3 | At least 3 stills. |
  | S_60 | −60 mm threshold. |
  | S_an13 | The batch-13 analyst's rule: along travel at 200–400 mm/s < −15 mm, or τ > 50 ms. |
  | S_qc | Include the QC-excluded takeoff. |

- **Why S_floor matters:** in batch 13, near-end clipped stills were `ok` and counted. In batch 14 they are `edge`, so the literal primary rule is slightly stricter than it was in batch 13. The strip's high-u end is the near end (u vs z_focus r = −0.98; clipped at u ≈ 0.94 → z ≈ 745 mm).

## 3. Inventory (`inv14.py`, `lib14.py`, `blocks14.py`, `balance14.py`, `paths14.py`, `exif14.tsv`)

**Files and settings:**
- Files: 5,653 CR3 files on the SSD.
  - 5,613 decoded as fmt 5. One stray fmt-4 still (R52_3918, a misdecode inside a takeoff) and 39 stills with no code, mostly at burst ends and in the corrupt takeoff below.
- Settings from exiftool, re-read independently from every raw into `exif14.tsv`:
  - A/D −2: 2,879 files; +2: 2,774 files. 0 mismatches against the CSV.
  - Constant throughout: Case Manual, TS 0, f/1.4, Flexible Zone AF 1, Animals, eye Auto, WAT on, Continuous High+, electronic shutter, 1/1250 s, ISO 1600.
- Page and geometry: mirrored page, no hold mode. Screen turn −37.5° (median; range −39.1 to −36.2), stable across blocks.
- Shooting time: camera clock 02:12:43–02:34:58 (+02:00), i.e. 22.3 min. File names wrap from R52_9999 to R52_0001; everything here is ordered by capture time.

**Takeoffs:**
- 91 takeoff ids, which are 90 real flights:
  - **Takeoffs 45 and 47 are one flight** (rep 27, split by R52_3918 plus two no-code stills; t_ms continuous). They were merged.
  - **Takeoff 11** (R52_0149–0200, the first flight after the restart) has garbage t_ms: 19 non-advancing values and 17 jumps > 120 ms. It was excluded by a QC rule fixed before the stall labels. Including it changes nothing (S_qc).
- Analysed: **A/D −2 44 darts, +2 45 darts**. `af_sim2.py` reports 46/45 because it counts the split and the corrupt takeoff.

**Sessions and path reconstruction:**
- Session 1 has page reps 0–29. The rep then jumps back to 0 after a 61 s gap (an 'r' restart), so session 2 has page reps 0–59; its rep 31 → 0 is a normal wrap.
- block = rep // 5; pathRep = (block // 2)·5 + rep % 5.
- **The reconstructed paths were checked against the flights themselves:**
  - Eye trajectories relative to the perch, in bird sizes over 0.05–1.2 s: RMS difference 0.23 (median) within a pathRep vs 3.12 between pathReps.
  - Each flight's nearest neighbour is a flight with the same pathRep in 86/87 cases.

**Time order and settings (A = A/D −2):**

| Session | Actual block sequence | ABBA prompt |
|---|---|---|
| 1 | A B A B B B | A B B A A B |
| 2 | A B A A A B B A A B B A | A B B A A B B A A B B A |

The user deviated from the prompt in 3 blocks of session 1 and 1 block of session 2.

**Balance:**
- −2: 10 takeoffs in session 1 and 34 in session 2; mean time 11.7 min.
- +2: 20 and 25; mean time 10.8 min.
- The first quarter holds 10 vs 14 takeoffs and the last quarter 13 vs 10. Session 1 is +2-heavy and had a higher stall rate at both settings.

**Matched pairs:**
- Every one of the 30 pathReps was flown at both settings somewhere in the session.
- **True matched pairs** (same session, adjacent blocks 2j/2j+1 with different A/D, same path): 34 pairs in 7 block pairs, namely S1 pairs 0–1 and S2 pairs 0, 2, 3, 4, 5.
- Not matched within a session: S1 pair 2 (both blocks +2) and S2 pair 1 (both −2).

**Per block** (`blocks14.py`):

| Block | Session | Page reps | Path pair (pathReps) | A/D | Takeoffs | Files R52_ | Minutes | Median z_head (mm) | DOF (mm) | Turn | Stalls P / S_floor |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 1 | 0–4 | 0 (0–4) | −2 | 5 | 8297–8640 | 0.0–0.9 | 878 | 25.9 | −37.7° | 4 / 4 |
| 1 | 1 | 5–9 | 0 (0–4) | +2 | 5 | 8641–8991 | 1.2–2.1 | 884 | 26.2 | −37.3° | 0 / 0 |
| 2 | 1 | 10–14 | 1 (5–9) | −2 | 5 | 8992–9291 | 2.4–3.3 | 910 | 27.8 | −38.5° | 1 / 1 |
| 3 | 1 | 15–19 | 1 (5–9) | +2 | 5 | 9292–9595 | 3.6–4.5 | 905 | 27.5 | −38.3° | 2 / 2 |
| 4 | 1 | 20–24 | 2 (10–14) | +2 | 5 | 9596–9871 | 4.8–5.7 | 910 | 27.9 | −37.8° | 2 / 2 |
| 5 | 1 | 25–29 | 2 (10–14) | +2 | 5 | 9872–0148 | 6.0–6.9 | 902 | 27.3 | −37.4° | 2 / 2 |
| 6 | 2 | 0–4 | 0 (0–4) | −2 | 4 (+1 QC) | 0149–0494 | 7.9–8.8 | 820 | 22.6 | −38.4° | 1 / 1 |
| 7 | 2 | 5–9 | 0 (0–4) | +2 | 5 | 0495–0833 | 9.1–10.0 | 842 | 23.8 | −37.3° | 0 / 0 |
| 8 | 2 | 10–14 | 1 (5–9) | −2 | 5 | 0834–1142 | 10.3–11.2 | 885 | 26.4 | −37.2° | 0 / 0 |
| 9 | 2 | 15–19 | 1 (5–9) | −2 | 5 | 1143–1481 | 11.5–12.3 | 887 | 26.5 | −37.5° | 1 / 1 |
| 10 | 2 | 20–24 | 2 (10–14) | −2 | 5 | 1482–1761 | 12.6–13.5 | 898 | 27.1 | −37.7° | 0 / 0 |
| 11 | 2 | 25–29 | 2 (10–14) | +2 | 5 | 1762–2038 | 13.8–14.6 | 907 | 27.6 | −36.5° | 0 / 0 |
| 12 | 2 | 30–34 | 3 (15–19) | +2 | 5 | 2039–2351 | 15.4–16.3 | 873 | 25.6 | −37.8° | 1 / 2 |
| 13 | 2 | 35–39 | 3 (15–19) | −2 | 5 | 2352–2682 | 16.5–17.5 | 877 | 25.8 | −36.8° | 3 / 3 |
| 14 | 2 | 40–44 | 4 (20–24) | −2 | 5 | 2683–2983 | 17.7–18.6 | 928 | 29.0 | −37.2° | 3 / 3 |
| 15 | 2 | 45–49 | 4 (20–24) | +2 | 5 | 2984–3286 | 18.9–19.8 | 930 | 29.0 | −37.7° | 0 / 0 |
| 16 | 2 | 50–54 | 5 (25–29) | +2 | 5 | 3287–3621 | 20.1–20.9 | 894 | 26.9 | −37.4° | 0 / 1 |
| 17 | 2 | 55–59 | 5 (25–29) | −2 | 5 | 3622–3950 | 21.3–22.2 | 895 | 26.9 | −37.7° | 1 / 1 |

**Geometry:**
- **The distance shifted at the restart.** Blocks 6–7 fly the same paths as blocks 0–1 but about 50 mm closer (820/842 vs 878/884 mm). Session 2's pair 1 is about 20 mm closer than session 1's. The camera or monitor was probably moved during the 61 s break.
- Within a block pair, distances match: the z_head gap inside a matched pair is median +2 mm (IQR −5 to +9).
- Per arm (`secondary14.py`):
  - A/D −2: median z_head **887 mm** (IQR 867–917), DOF **26.4 mm**.
  - A/D +2: median z_head **892 mm** (IQR 870–926), DOF **26.8 mm**.
  - Peak depth speed per flight: median 554 vs 529 mm/s.

## 4. Primary result (`primary14.py` → `primary14.txt`; `paired14.py`; `robust14.py`; `blockpair14.py`)

| Test | Result |
|---|---|
| Rate −2 | 14/44 = 31.8 % [20.0, 46.6] |
| Rate +2 | 7/45 = 15.6 % [7.7, 28.8] |
| RD (+2 − −2) | −16.3 pts, Newcombe [−32.9, +1.5], bootstrap [−34.2, +1.7] |
| Fisher exact | p = 0.085 |
| Exact block-label permutation (48,620 assignments of 9 +2 blocks among 18) | p = 0.197 |
| Session-stratified block permutation (11,880) | p = 0.194 |
| Takeoff permutation within path pair / within pathRep / within time tercile | p = 0.080 / 0.073 / 0.098 |
| Mantel-Haenszel RD, stratified by session | −21.7 pts [−37.7, −5.1], OR 0.24 |
| Logistic regression, AD + session + z_head | OR 0.25, log-OR −1.38 [−2.92, −0.33] |
| Paired, all 30 paths (per-path mean difference) | −21.1 pts [−42.2, −0.6], sign-flip p = 0.069 |
| **Matched pairs (34), McNemar exact** | −2 13/34 vs +2 3/34; discordant 12 vs 2; **p = 0.013**; RD −29.4 pts [−47.1, −8.8] |
| Matched pairs, block pair = cluster (7), exact sign-flip | p = 0.094 (smallest possible p = 0.016) |
| Distance-matched, z_head 850–940 mm | −2 11/35 vs +2 6/33, p = 0.27 |
| Session 1 / session 2 | 5/10 vs 6/20 (p = 0.43) / 9/34 vs 1/25 (p = 0.034) |
| First half / second half of the session | 6/18 vs 6/25 / 8/26 vs 1/20 |
| Without block 0 | 10/39 vs 7/45, RD −10.1, p = 0.29 |
| Without the first block of each session | 9/35 vs 7/45, p = 0.28 |

**Minimum detectable effect** (80 % power, Fisher, n = 44/45; simulated in `primary14.py`):
- from a base rate of 10 % → 37.5 % (+28 pts);
- from 20 % → 50 % (+30 pts).

The observed −16 pts is about half the MDE. Detecting 32 % vs 16 % unpaired at 80 % power needs about 110 darts per arm.

**How to read this:**
- **Unpaired tests:** the pre-registered unpaired tests all point the same way, but none reaches 0.05. Those that respect block clustering give p ≈ 0.2.
- **Matched-pair test:** the brief asked for this analysis. It uses the design best (same path, adjacent in time, distance matched within 2 mm) and gives p = 0.013.
  - It drops the two unmatched block pairs, which held 4 of the 7 +2 stalls (S1 blocks 4–5), so it is not a neutral subset.
  - With the block pair as the unit it is p = 0.094.
- **Block 0:** one block carries a lot of weight (4/5 stalls, the very first block of the day). Whether that is a warm-up effect or chance can't be told apart.
- **Path:** the path does not predict a stall. After a stall, other flights of the same path stalled 19 % of the time; after no stall, 25 % (`list14.py`). Stalls look stochastic, not path-determined, so pairing buys less than hoped.

**Sensitivity variants** (`primary14.txt`):

| Variant | −2 | +2 | RD (pts) [95 % CI] | Fisher p | Block perm p | Matched pairs McNemar p |
|---|---|---|---|---|---|---|
| P (primary) | 14/44 | 7/45 | −16.3 [−32.9, +1.5] | 0.085 | 0.197 | 0.013 |
| S_floor (edge = floor) | 14/44 | 9/45 | −11.8 [−29.1, +6.4] | 0.233 | 0.351 | 0.077 |
| S_upper | 14/44 | 9/45 | −11.8 [−29.1, +6.4] | 0.233 | 0.351 | — |
| S_len3 (≥3 stills) | 20/44 | 20/45 | −1.0 [−20.8, +18.9] | 1.000 | 1.000 | 0.359 |
| S_60 (≤ −60 mm) | 4/44 | 1/45 | −6.9 [−19.1, +4.0] | 0.203 | 0.453 | 0.125 |
| S_ahead (lens ahead) | 2/44 | 1/45 | −2.3 [−13.1, +7.6] | 0.616 | 0.576 | — |
| S_either | 14/44 | 9/45 | −11.8 [−29.1, +6.4] | 0.233 | 0.367 | — |
| S_an13 (analyst rule) | 13/44 | 11/45 | −5.1 [−23.0, +13.1] | 0.638 | 0.730 | 0.070 |
| S_qc (with takeoff 11) | 14/44 | 7/45 | −16.3 | 0.085 | 0.197 | — |

- **Short excursions:** at the 3-still length (≥ 100 ms) the rates are identical (45 % vs 44 %). The difference is only in sustained stalls (≥ 5 stills, ≥ 157 ms).
- **Clipped strip readings:**
  - +2 has more near-end clipped flight stills than −2 (53 in 16 takeoffs vs 43 in 10).
  - In the primary rule a clipped still breaks a run, so the primary slightly favours +2. S_floor corrects this: 2 more +2 stalls (R52_2227 in block 12, R52_3544 in block 16).
  - The difference then shrinks to −12 points.

## 5. Stall magnitude (`mag14.py`, `list14.py`)

| | A/D −2 (14 stalls) | A/D +2 (7 stalls) |
|---|---|---|
| Run length (stills) | 7 (5–12) | 6 (5–15) |
| Duration | 229 ms (157–405) | 193 ms (157–501) |
| Mean error in the run | −60 mm (−52 to −90) | −65 mm (−48 to −83) |
| Worst still | −78 mm (−60 to −145) | −79 mm (−65 to −174) |
| Onset after takeoff | 1,184 ms | 1,136 ms |
| EXIF lens-distance agreement | median 1.00 (min 0.67) | median 1.00 (min 0.67) |

- **EXIF check:** the batch-14 fit is fd ≈ 0.856·z_focus + 179 mm (residual SD 29.8 mm). In every stall, 67–100 % of stall stills have an EXIF distance bin closer to the strip than to the head, so the stalls are real lens behaviour, not strip misreads.
- **Size compared with batch 13:** batch-14 stalls are smaller than the two big batch-13 ones. There, the 3 A/D −2 dart stalls had a median of 10 stills, 341 ms and −92 mm mean error.
- **Largest batch-14 stalls:**
  - R52_8297 (−2, block 0): 12 stills, 405 ms, down to −145 mm.
  - R52_2039 (+2, block 12): 15 stills, 501 ms.
  - R52_9453 (+2, block 3): worst still −174 mm.

## 6. Secondary metrics (`secondary14.py` → `sec14.txt`, `sec14_edge.txt`; `paired14.py`; `blockpair14.py`; `loss14.py`)

Box-on, non-frozen stills, strip `ok` only. Differences are +2 − −2. "Unpaired" is a bootstrap over takeoffs with
p from a permutation within pathRep. "Paired" is the 34 matched pairs, with p from a sign-flip test over pairs.

| Metric | −2 | +2 | Unpaired diff [95 % CI], p | Paired diff [95 % CI], p | Block-pair exact p |
|---|---|---|---|---|---|
| Box on bird (%) | 88.8 | 88.3 | −0.5 [−7.0, +5.7], 0.88 | −2.3 [−9.6, +5.3], 0.57 | — |
| First loss, ≥1 still off (ms) | 2,248 | 1,665 | −583 [−1,241, +63], 0.033 | −674 [−1,319, −18], 0.048 | 0.031 |
| First loss, ≥2 stills off (ms) | 2,915 | 2,788 | −127 [−740, +487] | −157, p = 0.70 | — |
| Froze (% of takeoffs) | 34.1 | 33.3 | −0.8 [−20.9, +17.4], 1.00 | −3.3 [−26, +19] | — |
| Freeze onset (ms) | 1,119 | 1,023 | −96 [−322, +138] | — | — |
| Box lag (ms) | 26.8 | 25.0 | −1.8 [−4.5, +1.2], 0.16 | −1.3 [−4.3, +1.7], 0.42 | — |
| In focus, box on (%) | 46.0 | 47.6 | +1.5 [−5.0, +7.8], 0.77 | +5.1 [−0.3, +10.5], 0.080 | 0.16 |
| Mean \|err\|, box on (mm) | 20.0 | 18.7 | −1.3 [−3.8, +1.1], 0.36 | −3.2 [−5.7, −0.8], 0.015 | 0.16 |
| Along travel, \|v\| > 50 (mm) | −8.7 | −6.4 | +2.3 [−1.3, +5.8], 0.24 | +4.2 [+1.3, +7.0], 0.008 | 0.094 |
| Along travel, 200–400 mm/s | −9.1 | −6.5 | +2.6 [−1.3, +6.4], 0.29 | +5.1 [+1.9, +8.2], 0.003 | 0.062 |
| Along travel, > 400 mm/s | −13.4 | −10.8 | +2.6 [−4.1, +9.3], 0.34 | +5.4 [−1.0, +11.6], 0.10 | — |
| Along travel, accelerating | −8.3 | −7.4 | +0.9 [−3.1, +5.2], 0.70 | +3.0 [−1.1, +7.1], 0.16 | — |
| Along travel, decelerating | −9.0 | −4.7 | +4.4 [+0.3, +8.5], 0.042 | +6.1 [+2.9, +9.3], 0.001 | 0.047 |
| 90th percentile of the behind error (mm) | 38.5 | 32.9 | −5.6 [−12.5, +1.4], 0.13 | −11.1 [−18.2, −4.9], 0.002 | 0.047 |
| Box-on stills ≥ 40 mm behind (%) | 10.0 | 8.1 | −1.9 [−5.5, +1.8], 0.35 | −4.9 [−8.4, −1.5], 0.011 | — |
| τ, focus vs head (ms) | 29.8 | 23.6 | −6.2 [−20.3, +7.4], 0.36 | −11.8 [−23.5, −1.1], 0.049 | 0.016 |
| Gain, focus vs head | 1.0 | 1.0 | 0.00 | 0.00 | — |
| τ, focus vs box (lens loop, ms) | +1.6 | −3.5 | −5.1 [−16.6, +5.5], 0.46 | −9.0 [−20.4, +0.9], 0.11 | — |
| τ, box vs head (box loop, ms) | 27.5 | 28.1 | +0.6 [−5.6, +7.3], 0.79 | −0.8 [−5.3, +3.8], 0.76 | — |
| Focus − box (mm) | +2.1 | +3.9 | +1.7 [−1.5, +5.0], 0.26 | +3.1 [−0.7, +6.7], 0.12 | — |

**Reading:**

- **Box level: the same at both settings.** Box on the bird, freezes, box lag and the box loop τ (27.5 vs 28.1 ms) all match.
  - The first-loss difference comes entirely from single-still overlap dips; with 2 consecutive stills off it is gone.
  - How the box first left, −2 vs +2: never 20 vs 13, unfrozen 17 vs 25, frozen 7 vs 7.
  - The never-lost share is 45 % vs 29 % (diff −0.2 [−0.4, 0.0], paired p = 0.18). That is at most a lead.
- **Lens level: the paired analysis favours +2 by 4–6 mm along travel and 9–12 ms of lag.**
  - The unpaired estimates point the same way but are half the size and not significant.
  - **It is the stall effect again.** Restricted to the 19 matched pairs with no stall at either setting, the contrasts shrink: along travel +1.8 mm (p = 0.30), 200–400 mm/s +2.9 (p = 0.14), decelerating +3.4 (p = 0.12), 90th percentile −1.0 (p = 0.64), τ −6.7 ms (p = 0.38).
  - Unpaired without stall takeoffs, all are within ±1.6 mm.
  - This is the same pattern as batch 13 (validator §2: without the stall takeoffs every lag contrast ≈ 0).
- **Multiplicity:**
  - About 20 secondary metrics × 3 analyses. With Holm over the 17 paired metrics, "decelerating" (p = 0.001), 90th percentile (p = 0.002) and 200–400 mm/s (p = 0.003) survive. All three are stall-tail measures.
  - At the block-pair level (7 clusters) nothing gets below p = 0.016, the smallest value possible, and only τ reaches it.
- **Edge stills kept as readings** (`sec14_edge.txt`): every contrast moves by at most 1.3 mm or 1.2 ms.
- **In focus:** the in-focus share is low at both settings (46–48 %, against 74–75 % in batch 13), because darts at a −38° turn are fast (median peak 540 mm/s).

**Stops:** darts have no dwell (the page's dart type has `dwell: null`). There are 3 hover stills among 5,103 stills after takeoff, so stop overshoot cannot be tested. The decelerating-phase error (+4.4 mm unpaired, +6.1 paired, driven by stalls) is the nearest proxy.

## 7. Batch 13 comparison (descriptive only; `mag14.py`)

| Batch, A/D | Darts | Stalls (P) | Median z_head | DOF | Peak depth speed | In focus, box on | Along travel 200–400 |
|---|---|---|---|---|---|---|---|
| 13, −2 | 5 | 3 | 885 mm | 27.0 mm | 414 mm/s | 53 % | −17.4 mm |
| 13, 0 | 2 | 0 | 888 | 26.6 | 410 | 73 % | −10.0 |
| 13, +2 | 4 | 0 | 912 | 27.9 | 402 | 65 % | −5.1 |
| 14, −2 | 44 | 14 | 887 | 26.4 | 554 | 46 % | −9.1 |
| 14, +2 | 45 | 7 (9 S_floor) | 892 | 26.8 | 529 | 48 % | −6.5 |

- **Same direction in both batches:** all flights 4/26 vs 0/18 in batch 13; darts 3/5 vs 0/4.
- **Why not pooled:** batch 13 generated the hypothesis, so a pooled test would count its data twice.
- **Setup differences:** batch 14 has a steeper turn (−38° vs −27°) and 30 % faster depth speeds, and its stalls are shorter and smaller.

## 8. Confounds checked

- **Settings from EXIF only:** checked for every file (`exif14.tsv`). The page prompt was not followed in 4 of 18 blocks. That doesn't matter, because the setting comes from EXIF.
- **Time trend:**
  - The settings are roughly balanced over time (mean 11.7 vs 10.8 min).
  - Session 1 had a higher stall rate at both settings and more +2. Stratifying by session enlarges the effect (MH −21.7 pts).
  - A time-adjusted logistic regression gives OR 0.36, log-OR [−2.29, −0.04].
  - The first block of the day (−2, 4/5 stalls) is the main source of fragility.
- **Distance:**
  - Arm medians are 887 vs 892 mm and matched pairs differ by 2 mm.
  - Stall rate does not rise with distance (z_head terciles: 0.20 / 0.25 / 0.26).
  - The session-2 restart shifted distance by up to −50 mm for about 2 blocks. Within-pair contrasts are immune to this.
- **Flight type:** darts only (scen 14 in all 5,613 decoded stills).
- **Path:** identical paths are verified from the flights. Matched pairs control for the path; it doesn't predict stalls anyway.
- **Strip clipping:** handled by S_floor / S_upper and the `edge` sensitivity run. It reduces the effect from −16 to −12 points.
- **Box vs lens:** the box loop is identical at both settings, so the stall is a lens behaviour with the box on the bird.

## 9. Leads vs findings

**Findings:**
- On darts at TS 0, A/D −2 and +2 give the same box tracking: box on the bird, freezes, box lag and box-loop τ, within the CIs above.
- Given a stall, its size is the same at both settings: about 60 mm behind for about 200 ms.
- The "earlier first loss at +2" is a metric artefact from single-still dips.

**Leads (not established):**
- **A/D −2 roughly doubles the rate of sustained lens stalls on darts:** 32 % vs 16 %, RD −16 pts [−33, +1.5].
  - Same direction in batches 13 and 14.
  - Matched-pair p = 0.013, but block-level p = 0.09–0.20, and it depends on block 0 and on how clipped strip readings are handled.
- The paired lag and tail metrics favouring +2 by 4–6 mm or about 10 ms are the same stall effect, not a general lag difference.

**Not testable here:** stop overshoot and settle (no stops in darts), A/D 0, TS, and hold mode.

## 10. Next step, if the question is still worth answering

- **Size:** about 110 darts per arm unpaired, or about 60 matched pairs, to detect 32 % vs 16 % at 80 % power. That is about 45–50 minutes of shooting at about 13 s per takeoff.
- **Design fixes:**
  - discard or counterbalance the first block of each session (start one session with +2);
  - avoid restarts mid-session (the page rep restart also moved the camera);
  - keep the block pairs complete (AB or BA in every pair), so all flights are matched.
- **Page prompt:** the page now prompts ABAB, which is what the user actually did, so prompts and practice agree.
- **Pre-register S_floor as primary:** the `edge` flag now exists, and S_floor is the batch-13-equivalent rule.

## 11. Reproduce

```
cd <scratch>/opus14
python3 inv14.py > inv14_raw.txt         # per-takeoff inventory in capture order
python3 paths14.py > paths14.txt         # pathRep reconstruction checked against the flights
python3 blocks14.py; python3 balance14.py   # block table, balance, prompt vs actual
python3 stall14.py batch14; python3 stall14.py batch13   # stall labels + validator metrics -> stall_*.pkl
python3 primary14.py > primary14.txt     # primary + variants, block/stratified permutations, MDE
python3 list14.py > list14.txt           # stall takeoffs, per-path table
python3 secondary14.py > sec14.txt; python3 secondary14.py edge > sec14_edge.txt   # writes sec14.pkl
python3 paired14.py > paired14.txt       # matched pairs: McNemar, paired continuous metrics
python3 robust14.py > robust14.txt       # MH by session, leave-one-block-out, logistic, time/distance
python3 blockpair14.py > blockpair14.txt # 7-cluster exact tests, dispersion, stall-free pairs
python3 loss14.py > loss14.txt           # first-loss lead dissected
python3 mag14.py > mag14.txt             # stall magnitude, batch-13 dart comparison
python3 distmatch14.py > distmatch14.txt # distance-matched primary
cd <repo> && python3 af_sim2.py cr3/batch14/bird_frames.csv   # -> opus14/sim2_14.txt
```

Seeds are fixed (14, 141–145). `exif14.tsv` was made with
`exiftool -fast -T -FileName -SubSecDateTimeOriginal -ServoAFCharacteristics -AFTrackingSensitivity -AFAccelDecelTracking -FNumber ... <ssd>/r52/batch14`.
