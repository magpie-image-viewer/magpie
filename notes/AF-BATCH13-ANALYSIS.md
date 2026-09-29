# Batch 13: A/D −2 vs +2 (and 0) on erratic flights, interleaved (`bird-sim2.html`)

Analysis of 2026-09-24. Data: `cr3/batch13/` (decoded by `af_bird.py`). Scripts: `<scratch>/opus13/` (`lib.py`, `inv.py`, `a13.py`, `a13b.py`, `a13c.py`, `a13d.py`, `a13e.py`; outputs `inv13.txt`, `sim2_13.txt`, `a13*.txt`). Every number below comes from those outputs; the section headers say which.

## 1. Verdict

**At TS 0 on this screen, A/D −2, 0 and +2 give the same tracking and focus.** This batch is the first A/D test with interleaved blocks at a constant camera distance, and nothing survives:

- **In focus, box on bird, box loss and freezing:** no difference. A/D +2 − A/D −2, in focus with the box on the bird: −0.2 points [−4.8, +4.9], p = 0.95.
- **The earlier lead (more overshoot and a ~200 ms longer settle after mid-air stops at A/D +2) does not replicate.** Overshoot 0–200 ms after a stop: +0.4 mm [−4.9, +6.2], p = 0.92 (event level); +0.1 mm [−5.6, +5.5] with takeoffs as the unit. Settle time within the dwell: +1 ms [−111, +110]. With the Fable review's own settle definition: +33 ms [−159, +226].
  - Pooled with batch 11 (the only earlier session holding two A/D values) and stratified by session, the overshoot is +1.3 mm [−4.8, +7.5].
  - The settle difference only appears when sessions are compared with each other (+142 ms [+35, +261] without a session term). Batches 11 and 12 simply settled slower at every A/D (A/D 0: 473 ms, A/D +2: 513 ms). **The lead was a session artefact.**
- **A/D −2 seemed to lag a little more in depth.** Error along the direction of travel at 200–400 mm/s: −4.2 mm vs −0.7 mm, +2 − −2 = +3.7 mm [0.0, +8.1], p = 0.13. It went the same way in 4 of 5 adjacent −2/+2 block pairs.
  - The whole effect comes from **two dart takeoffs in block 1** (R52_3978, R52_4495). In both, the box stayed on the bird while the lens trailed by 30–33 mm (fitted lag 68 ms).
  - Without them: +1.5 mm [−1.4, +4.2], p = 0.39. Without darts at all: +1.7 mm [−1.3, +4.5].
  - Such "lens-stall" takeoffs appear at every A/D in batches 10–13: A/D −2 6/44, A/D 0 9/53, A/D +2 5/60 (Fisher p = 0.52 for −2 vs +2). In batch 13 alone it's 4/26 vs 0/18, p = 0.13.
  - **This is not an A/D effect.** At most it is a weak lead that A/D −2 lets the lens stall more on fast darts.
- **None of about 100 contrasts (35 metrics × 3 pairs) survives a multiplicity correction.** The smallest p values are 0.039 and 0.051, both on subsets or secondary metrics.

**Minimum detectable effects** (80% power, batch 13, −2 vs +2, n = 26/18 takeoffs):

| Metric | MDE |
|---|---|
| In focus | ±11 points |
| Mean \|error\| | ±4.4 mm |
| Signed lag along travel | ±3.1 mm |
| Fitted lens lag | ±16 ms |
| Stop overshoot | ±8 mm (24 stops) |
| Stop settle time | ±190 ms |

**Effects smaller than these are not excluded.** The old "+10 mm overshoot at A/D +2" is outside the batch 13 interval (upper bound +6 mm).

## 2. What was actually shot (EXIF, `inv.py`)

All 5,100 files decoded (status ok, code_fmt 5, no files without a screen code).

- **Settings, identical throughout apart from A/D and aperture:** Case Manual, TS 0, Flexible Zone AF 1, subject Animals, eye detection Auto, whole-area tracking on, Continuous High+, RF 50 mm, mirrored page, erratic mode.
- **No hold-mode (AF saturation) stills and no straight takeoffs** are in this batch, so the hold-mode question can't be answered from it.
- **The first 382 stills (4 takeoffs, A/D −2) were shot at f/1.6,** the rest at f/1.4.
- **Timing:** camera time runs from 2026-09-24 00:51:03 to 01:04:40 (+02:00); file mtimes run from 03:51 to 04:04 (+03:00). That is **13.6 minutes of shooting**, not the 23:03–04:xx window in the brief.
- **Takeoffs:** 5,100 stills is only **55 takeoffs** (about 93 stills per takeoff, because of the long bursts). "Tested extensively" means many stills, not many flights.
- **Missing reps:** the rep sequence runs 0–31 and wraps. Reps 14 and 9 (after the wrap) are missing, so each was one takeoff not shot or not decoded.

| Block | TS | A/D | f | Takeoffs | Stills | Files | Camera time | wa zz sg da ho st | Median z_head (mm) | DOF (mm) | Turn |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 0 | −2 | 1.6 | 4 | 382 | R52_3197–3578 | 00:51:03–00:51:49 | 1 1 1 1 0 0 | 891 | 30.5 | −28.8° |
| 1 | 0 | −2 | 1.4 | 11 | 1087 | R52_3579–4665 | 00:52:01–00:54:46 | 3 2 2 2 2 0 | 910 | 27.8 | −28.0° |
| 2 | 0 | +2 | 1.4 | 8 | 676 | R52_4666–5341 | 00:54:59–00:56:40 | 1 2 2 2 1 0 | 930 | 29.0 | −27.1° |
| 3 | 0 | −2 | 1.4 | 5 | 453 | R52_5342–5794 | 00:56:50–00:57:50 | 1 1 1 1 1 0 | 910 | 27.9 | −27.1° |
| 4 | 0 | +2 | 1.4 | 6 | 604 | R52_5795–6398 | 00:58:02–00:59:22 | 1 1 1 1 2 0 | 907 | 27.6 | −27.5° |
| 5 | 0 | −2 | 1.4 | 6 | 504 | R52_6399–6902 | 00:59:33–01:00:49 | 2 1 1 1 1 0 | 940 | 29.7 | −27.0° |
| 6 | 0 | 0 | 1.4 | 10 | 908 | R52_6903–7810 | 01:01:15–01:03:28 | 2 2 2 2 2 0 | 916 | 28.2 | −27.2° |
| 7 | 0 | +2 | 1.4 | 3 | 297 | R52_7811–8107 | 01:03:38–01:04:11 | 0 0 1 1 1 0 | 920 | 28.4 | −27.4° |
| 8 | 0 | 0 | 1.4 | 1 | 98 | R52_8108–8205 | 01:04:22–01:04:25 | 1 0 0 0 0 0 | 929 | 29.0 | −27.4° |
| 9 | 0 | +2 | 1.4 | 1 | 91 | R52_8206–8296 | 01:04:37–01:04:40 | 0 1 0 0 0 0 | 924 | 28.7 | −27.0° |

(wa wander, zz zigzag, sg stop-go, da dart, ho hover, st straight.)

**Totals:** A/D −2 has 26 takeoffs (22 at f/1.4), A/D +2 has 18, A/D 0 has 11. The −2/+2 blocks alternate (−2, +2, −2, +2, −2, 0, +2, 0, +2), so the design is interleaved, which the earlier A/D tests never were.

**Geometry:**
- **Stable within the batch:** median head distance 906 / 909 / 916 mm, DOF 28.2 / 27.8 / 28.2 mm (per-takeoff means for A/D −2 / 0 / +2). No distance or DOF confound.
- **Different from batches 10–12:** the turn is about −27° here against −32° to −35° there. At the same sideways speed, depth speeds are therefore about 20% lower (stop approach speed median 250–270 mm/s, against 290–410 mm/s in batches 10–12).

## 3. Method

- **Unit = takeoff** (flight stills with `bird_in` = 1, t ≥ 0). Stills are put in camera-time order. Stills whose screen time doesn't advance are dropped (109 of about 19,000 in batches 10–13; duplicate or mis-decoded `t_ms` would otherwise give infinite speeds).
- **"Box on"** = `af_overlap` ≥ 0.25 and not frozen. The focus metrics use box-on stills only, so they measure the lens, not box loss.
- **Depth metrics, in mm** (from `lib.py: takeoff_metrics`):
  - signed error along travel = sign(v_z) · (z_focus − z_head), overall and per |v_z| bin;
  - fitted lag and gain from z_focus(t) = g · z_ref(t − τ) + c on a 1 ms grid, with z_ref = the head (z_head), or the box depth (z_box, to isolate the lens loop), and the box against the head (the box loop);
  - error after a depth reversal (hysteresis 1 DOF), with settle = last still with |err| > 15 mm;
  - hover |err|;
  - share of box-on stills with |focus − box| > 30 mm.
- **Stops:** hover-flag segments of 3 or more stills, with at least 15 mm of depth motion in the 250 ms before. Measured along the arrival direction:
  - error at −100–0, 0–200 and 200–400 ms, and the peak in 0–200 ms (the Fable review's `stop0` definition, reproduced: batch 10–12 values 4.5 / 3.6 / 9.8 mm match `AF-FABLE-REVIEW.md`);
  - settle within the dwell (last still with |err| > 7.5 or > 15 mm);
  - the Fable settle (last still outside ±DOF/2 in 0–600 ms, truncated by the departure).
- **Contrasts:** a type-stratified difference in means, weighted by stratum size.
  - **CI:** an unconditional bootstrap over takeoffs in each arm (2,000 resamples). The within-stratum bootstrap gave intervals that were too narrow with 2–7 takeoffs per stratum, so it was dropped.
  - **p:** a permutation test with labels shuffled within strata (2,000 permutations).
  - **Robustness checks:** type × epoch strata (E1 blocks 0–2, E2 blocks 3–4, E3 blocks 5–9); OLS with type fixed effects plus z_head plus an f/1.6 dummy; f/1.4 only; adjacent-block pairs; leave-one-block-out; takeoff-clustered stops.

## 4. Results, batch 13

### 4.1 Box and coarse focus (`af_sim2.py`, `a13.txt`)

| Metric | A/D −2 (26) | A/D 0 (11) | A/D +2 (18) | +2 − −2 (type-strat.) | p |
|---|---|---|---|---|---|
| Box on bird | 91% | 90% | 87% | −3.1 pts [−14.8, +7.3] | 0.67 |
| First loss (ms, 4000 = never) | 2834 | 3177 | 2570 | −126 [−972, +665] | 0.79 |
| Froze | 19% | 36% | 39% | +18 pts [−5, +44] | 0.23 |
| Box lag (ms) | 23.8 | 18.4 | 20.9 | −2.2 [−8.5, +4.4] | 0.64 |
| In focus, all stills (±DOF/2) | 67.8% | 69.2% | 67.1% | −1.2 pts [−10.9, +7.5] | 0.82 |
| In focus, box on bird | 74.7% | 77.2% | 75.2% | −0.2 pts [−4.8, +4.9] | 0.95 |
| \|err\| ≤ 15 mm, box on | 76.6% | 79.3% | 79.5% | +2.2 pts [−2.1, +7.6] | 0.46 |
| Mean \|err\|, box on (mm) | 11.9 | 9.9 | 9.9 | −1.9 [−4.4, 0.0] | 0.17 |
| Hover, in focus | 83% | 81% | 84% | −0.7 pts [−15, +15] | 0.92 |
| Hover \|err\| (mm) | 9.3 | 10.8 | 7.9 | −1.2 [−4.6, +2.2] | 0.49 |

- **Freezing:** batches 10–12 had the opposite order (28 / 38 / 19%), so no A/D pattern.
- **In focus by type** (box on bird, −2 / 0 / +2):

  | Type | A/D −2 | A/D 0 | A/D +2 |
  |---|---|---|---|
  | Wander | 77% | 81% | 72% |
  | Zigzag | 72% | 71% | 65% |
  | Stop-go | 84% | 78% | 86% |
  | Dart | 53% | 74% | 64% |
  | Hover | 88% | 80% | 87% |

  Two to seven takeoffs per cell, all within noise.

### 4.2 Depth lag and gain (`a13.txt`, `a13b.txt`)

| Metric (box on bird) | A/D −2 | A/D 0 | A/D +2 | +2 − −2 | p |
|---|---|---|---|---|---|
| Signed error along travel, median (mm) | −1.9 | −0.4 | −0.9 | +1.0 [−0.7, +2.7] | 0.34 |
| Along travel, \|v_z\| 50–200 mm/s | −0.1 | −0.2 | −0.9 | −0.8 [−3.0, +1.2] | 0.54 |
| Along travel, 200–400 mm/s | −4.2 | −1.1 | −0.7 | +3.7 [0.0, +8.1] | 0.13 |
| Along travel, > 400 mm/s | −9.5 | −4.8 | −5.3 | +3.5 [−0.5, +7.7] | 0.15 |
| While accelerating | −4.6 | −0.7 | −2.8 | +2.0 [−2.0, +6.4] | 0.44 |
| While decelerating | −6.2 | −2.8 | −4.5 | +1.4 [−2.6, +4.8] | 0.51 |
| Lag τ, focus vs head (ms) | 21.9 | 11.1 | 17.9 | −5.3 [−17.0, +5.5] | 0.38 |
| Gain, focus vs head | 1.015 | 1.008 | 1.031 | +0.013 [−0.032, +0.058] | 0.67 |
| Lag τ, focus vs box (ms; − = lens leads box) | −7.2 | −11.6 | −12.6 | −6.1 [−16.1, +4.0] | 0.28 |
| Gain, focus vs box | 1.030 | 1.031 | 1.051 | +0.017 [−0.027, +0.065] | 0.51 |
| Lag τ, box vs head (ms) | 32.4 | 28.3 | 31.0 | −1.6 [−7.9, +4.7] | 0.62 |
| Focus − box (mm) | +3.4 | +4.5 | +4.4 | +1.1 [−0.6, +3.1] | 0.27 |
| Share of box-on stills with \|focus − box\| > 30 mm | 6.0% | 3.0% | 4.6% | −1.5 pts [−4.7, +1.2] | 0.38 |

- **Gain is 1.0 at every A/D.** The lens tracks the full depth amplitude and does not overshoot it.
- **The box loop (box vs head, about 30 ms) is identical.** In every setting the lens leads the box by 7–13 ms, so some prediction exists at every A/D.
- **The lag-type metrics favour +2 and 0 over −2 by 2–5 mm or 5–10 ms, with p = 0.13–0.38.**
  - **Robustness checks that hold up:** type × epoch strata give the same point estimates. OLS with z_head and f/1.6: 200–400 mm/s +5.1 mm [+0.8, +9.8], focus vs box τ −11 ms [−22, −2]. Adjacent block pairs: mean |err| is lower at +2 in 5/5, fitted lag lower at +2 in 5/5, the 200–400 mm/s error in 4/5.
  - **Leave-one-block-out:** dropping block 1 shrinks every lag difference by 60–70% (200–400 mm/s: +3.7 → +1.2 mm; τ: −5.4 → −3.2 ms; |err|: −1.9 → −0.9 mm).
  - **Per type:** the effect sits almost entirely in dart flights (200–400 mm/s: −15.1 mm at −2 against −3.6 at +2; the other types are within ±3 mm).
  - **Per takeoff (`a13d.txt`, `a13e.txt`):** two block-1 dart takeoffs, R52_3978 and R52_4495, hold the lens 30–33 mm behind the head for most of the flight (fitted lag 68 ms) with the box on the bird 98–100% of the time. In R52_3978 at 1.1–1.6 s the box sits on the bird at about 905–1000 mm while the lens stays at about 800–886 mm; the lens-reported distance moves the same way, so this is a real lens stall, not a strip misread.
  - **Without those two takeoffs:** 200–400 mm/s +1.5 mm [−1.4, +4.2] p = 0.39; τ −1.7 ms [−12, +9] p = 0.76; mean |err| −0.5 mm [−1.8, +0.7] p = 0.52.
  - **Such stall takeoffs** (along-travel error < −15 mm at 200–400 mm/s, or τ > 50 ms) occur at every A/D:

    | Session | A/D | Stall takeoffs |
    |---|---|---|
    | Batch 10 | −2 | 2/18 |
    | Batch 11 | 0 | 9/42 |
    | Batch 11 | +2 | 0/9 |
    | Batch 12 | +2 | 5/33 |
    | Batch 13 | −2 | 4/26 |
    | Batch 13 | 0 | 0/11 |
    | Batch 13 | +2 | 0/18 |

    Pooled: −2 6/44 vs +2 5/60, Fisher p = 0.52. Batch 13 alone: 4/26 vs 0/18, p = 0.13. Darts are over-represented in every setting.

### 4.3 Depth reversals (`a13.txt`)

Error along the new direction (mm), box on bird:

| Time after the turn | A/D −2 | A/D 0 | A/D +2 | +2 − −2 |
|---|---|---|---|---|
| −100–0 ms | −5.2 | −0.3 | −4.2 | +0.7 [−3.4, +6.6] |
| 0–100 ms | −12.2 | −9.0 | −13.9 | −0.8 [−5.1, +4.5] |
| 100–200 ms | −18.7 | −12.3 | −16.2 | +2.7 [−2.5, +9.1], p = 0.44 |
| 200–300 ms | −8.6 | −5.2 | −2.4 | +5.3 [−2.9, +16.4], p = 0.30 |
| 300–500 ms | −0.2 | +4.1 | +5.5 | +4.7 [−2.4, +13.6], p = 0.25 |
| Settle (\|err\| ≤ 15 mm), ms | 373 | 367 | 363 | −4 [−78, +75], p = 0.94 |

- **The same 150–200 ms dip on the old side at every A/D.** A/D +2 crosses to the new side slightly earlier and ends 5 mm ahead at 300–500 ms, the same direction as in batches 10–12 (DOF units). It is not significant.
- **Reversals remain a lag probe, not an acceleration probe** (the Fable review, section 1.4).

### 4.4 Abrupt mid-air stops: the lead, re-tested (`a13.txt`, `a13b.txt`)

| Batch 13 stops | A/D −2 | A/D 0 | A/D +2 | +2 − −2, events | +2 − −2, takeoff-clustered |
|---|---|---|---|---|---|
| Events / takeoffs | 14–15 / 9 | 5 / 4 | 10–11 / 8 | | |
| Error −100–0 ms (mm, + = ahead) | +0.4 | +1.4 | +5.8 | +5.5 [−0.4, +11.7], p = 0.10 | +4.5 [−1.2, +10.7], p = 0.17 |
| **Overshoot 0–200 ms (mm)** | **+7.8** | +4.0 | **+8.1** | **+0.4 [−4.9, +6.2], p = 0.92** | **+0.1 [−5.6, +5.5], p = 0.98** |
| Peak 0–200 ms | 14.3 | 16.6 | 14.4 | +0.2 [−8.3, +7.7] | −0.5 [−9.1, +7.7] |
| 200–400 ms | +0.7 | +3.3 | +0.7 | 0.0 [−5.7, +5.6] | +1.0 [−5.7, +6.8] |
| Settle, \|err\| ≤ 7.5 mm, within dwell (ms) | 296 | 299 | 302 | +1 [−111, +110] | +5 [−116, +107] |
| Settle, \|err\| ≤ 15 mm, within dwell (ms) | 153 | 129 | 147 | −5 [−151, +144] | |
| Settle, Fable definition (ms) | 351 | 423 | 392 | | +33 [−159, +226], p = 0.76 |
| Approach depth speed (mm/s) | 308 | 385 | 280 | | |
| Dwell (ms) | 359 | 379 | 375 | | |

- **Stratifying by approach-speed bin or by epoch changes nothing:** overshoot +1.8 [−5.1, +8.6] and +0.2 [−5.4, +5.5].
- **The one hint** is that at A/D +2 focus already runs about 5 mm ahead in the 100 ms before the stop (p = 0.10–0.17). The overshoot after the stop is then the same.

**Per session** (`a13b.txt`, event level):

| Session | A/D | Stops | Approach speed, median (mm/s) | Overshoot 0–200 (mm) | Settle, Fable (ms) | z_head (mm) |
|---|---|---|---|---|---|---|
| Batch 10 | −2 | 11 | 289 | +4.5 | 315 | 1030 |
| Batch 11 | 0 | 26 | 314 | +4.6 | 473 | 972 |
| Batch 11 | +2 | 4 | 276 | +15.8 | 513 | 936 |
| Batch 12 | +2 | 21 | 410 | +8.6 | 514 | 900 |
| Batch 13 | −2 | 14 | 267 | +7.8 | 351 | 908 |
| Batch 13 | 0 | 5 | 352 | +4.0 | 423 | 929 |
| Batch 13 | +2 | 10 | 250 | +8.1 | 392 | 930 |

**Pooled regression** (overshoot or settle ~ A/D + approach speed [+ session], bootstrap over takeoffs):

| Model | Overshoot 0–200, +2 vs −2 | Settle (Fable), +2 vs −2 |
|---|---|---|
| Batches 11 + 13, session term (within-session contrasts only) | +1.3 mm [−4.8, +7.5] | +55 ms [−122, +257] |
| Batches 10–13, session term | +1.4 mm [−4.4, +7.5] | +55 ms [−134, +252] |
| Batches 10–13, no session term (confounded) | +3.1 mm [−2.0, +8.8] | **+142 ms [+35, +261]** |

**Reading:**
- **The earlier +12 mm within-batch-11 overshoot rests on 4 stops** (+15.8 mm). No other +2 set comes close: batch 12 gives +8.6 and batch 13 +8.1, against +7.8 at −2 in batch 13.
- **The "200 ms longer settle" is session-level.** Batches 11 and 12 settle in about 470–515 ms whatever the A/D; batches 10 and 13 in 315–420 ms. It only shows as an A/D effect when sessions are compared with each other.
- **Limitation:** batch 13's stops are milder (approach speed about 250–310 mm/s, because of the −27° turn). A/D effects that only appear at a higher speed change (Δv ≥ 400 mm/s) are not tested here. MDE for overshoot is about ±8 mm.

### 4.5 Hold mode, straight takeoffs, TS

None in this batch (hold_mode = 0 in all 5,100 stills, no type 16, TS 0 throughout).

## 5. Pooling with batches 10–12

| Session | A/D | Takeoffs | τ head (ms) | τ box (ms) | Along travel, 200–400 mm/s | \|err\| (mm) | \|err\| ≤ 15 mm | z_head (mm) | DOF (mm) |
|---|---|---|---|---|---|---|---|---|---|
| Batch 10 | −2 | 18 | 17.3 | −15.6 | −4.7 | 15.2 | 64% | 1044 | 36.7 |
| Batch 11 | 0 | 42 | 20.7 | −17.3 | −4.3 | 14.4 | 65% | 967 | 31.5 |
| Batch 11 | +2 | 9 | 17.0 | −18.7 | −2.8 | 15.8 | 62% | 949 | 30.3 |
| Batch 12 | +2 | 33 | 25.5 | −2.6 | −3.2 | 12.4 | 70% | 895 | 27.0 |
| Batch 13 | −2 | 26 | 21.9 | −7.2 | −4.2 | 11.9 | 77% | 906 | 28.2 |
| Batch 13 | 0 | 11 | 11.1 | −11.6 | −1.1 | 9.9 | 79% | 909 | 27.8 |
| Batch 13 | +2 | 18 | 17.9 | −12.6 | −0.7 | 10.0 | 79% | 916 | 28.2 |

- **Pooling is justified only with a session term.**
  - Batch 10 (the only other A/D −2 data) sat at 1,044 mm and −35°, against batch 13 at 906 mm and −27°.
  - Batch 12 (A/D +2) matches batch 13 in distance but not in turn (−32° vs −27°).
  - A/D −2 vs +2 is therefore identified only within batch 13. A/D 0 vs +2 is identified within batches 11 and 13.
- **Session-stratified pooled contrasts** (`a13b.txt`) are essentially the batch 13 numbers: +2 − −2 τ −5.4 ms [−15.7, +5.8], along travel at 200–400 mm/s +3.7 mm [0.0, +8.5], |err| −1.9 mm [−4.5, +0.1]. A/D 0 vs +2 (batches 11 + 13): τ −1.5 ms [−14.6, +9.9], 200–400 mm/s +1.3 mm [−1.0, +3.8].
- **Cross-session pooling without a session term is confounded:** +2 − −2 τ +1.5 ms, 200–400 mm/s +2.2 mm (p = 0.09), |err| −1.2 mm (p = 0.16), in focus within 15 mm 0.0 pts.
- **The same setting (A/D +2) differs as much between batch 12 and batch 13** (|err| 12.4 vs 10.0 mm, box τ −2.6 vs −12.6 ms) **as the settings do within a session.** Session effects are the same size as any candidate A/D effect, which is why only interleaved data can decide.

## 6. Confounds checked

- **Distance and DOF:** matched within batch 13 (906–916 mm, 28 mm). Adding z_head to the regression changes nothing (its coefficients are about 0.3 mm |err| per 10 mm).
- **Aperture:** block 0 was shot at f/1.6. Excluding it leaves the conclusions unchanged (f/1.4 only, +2 − −2: in focus +0.9 pts, |err| −2.4 mm p = 0.09, box τ −10 ms p = 0.04, the one nominal p < 0.05 of about 100 tests).
- **Time order:** interleaved. Type × epoch strata, adjacent block pairs and leave-one-block-out are all reported. The only order-sensitive result is the lag lead, driven by block 1.
- **Flight-type mix:** −2: wa 7, zz 5, sg 5, da 5, ho 4; +2: wa 2, zz 4, sg 4, da 4, ho 4; 0: 3/2/2/2/2. Every contrast is type-stratified.
- **Box vs lens:** the box loop is the same at every A/D. All focus metrics are on box-on, non-frozen stills.
- **Paths:** reps run continuously (0–31, then wrap), so no two settings flew the same path. Paths are random draws per setting, not paired.

## 7. Leads vs findings

**Findings (tested, interleaved, powered as stated):**
- A/D −2 / 0 / +2 do not change box tracking, the share of sharp stills, or focus lag and gain on erratic flights at TS 0, within the MDEs above.
- The "A/D +2 overshoots more and settles about 200 ms slower after stops" lead is **not replicated** (overshoot +0.4 mm [−4.9, +6.2], settle +1 ms [−111, +110]). The settle part is explained by session differences.

**Leads (not established):**
- A/D −2 may let the lens stall behind a fast dart more often: 4/26 vs 0/18 stall takeoffs in batch 13 (p = 0.13), not seen across batches 10–13 (p = 0.52).
- A/D +2 may carry focus about 5 mm ahead just before an abrupt stop (p = 0.10–0.17).

**Not testable here:** hold mode, straight takeoffs, stops with a speed change above about 400 mm/s, and step changes of speed (the Fable review's designs A and B).

## 8. Reproduce

```
cd <repo>
python3 af_bird.py $MAGPIE_DATA/batch13 --out cr3/batch13/bird > cr3/batch13/run.log 2>&1
python3 af_sim2.py cr3/batch13/bird_frames.csv
cd <scratch>/opus13
python3 inv.py batch13        # inventory, section 2
python3 a13.py                # per-takeoff and stop contrasts, sections 4.1-4.4 (writes xs13.pkl)
python3 a13b.py               # blocks, OLS, clustered stops, pooling, MDE, sections 4.2, 4.4, 5
python3 a13c.py               # per type, leave-one-block-out (needs xs13.pkl)
python3 a13d.py               # without the two outlier darts
python3 a13e.py               # stall takeoffs per batch
```

No repo scripts were edited. `af_bird.py` ran as-is (all 5,100 files decoded). The bootstrap seed is fixed (13), so reruns give identical intervals.
