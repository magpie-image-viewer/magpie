# Batch 13 validation: A/D −2 / 0 / +2, erratic flights, interleaved

Review of `AF-BATCH13-ANALYSIS.md`, 2026-09-24. I re-derived every number used here with my own code in
`<scratch>/val13/`
(`load.py`, `met.py`, `stats.py`, `main13.py`, `tms.py`, `tms2.py`, `stall.py`, `stall2.py`, `blocks.py`,
`nostall.py`, `settle.py`, `stopprof.py`, `stops_all.py`; outputs `out_*.txt`, `stall.txt`). I used the analyst's
`lib.py` / `xs13.pkl` only to diff results. I did not run `af_bird.py` and did not touch `cr3/`.

My implementation differs from the analyst's on purpose: the velocity comes from a ±2-still central difference
(not `np.gradient` on one step), `focus_state` ≠ `ok` stills are excluded, the stop window starts 200 ms before
the hover flag (not 250 ms), settle is "first time after which |err| stays under the threshold", the bootstrap
uses a different seed, and I add a block-level permutation.

## 1. Verdict table

| Claim | Ruling | Why |
|---|---|---|
| Design: 55 takeoffs (26 / 11 / 18), interleaved blocks, Case Manual, TS 0, mirrored, ~910 mm, turn −27° | **CONFIRMED** | Takeoff counts, settings, per-arm z_head 906 / 909 / 916 mm, DOF 28.2 / 27.8 / 28.2 mm, turn −27.4° (batches 10–12: −34.6°, −33.6°, −32.4°). |
| "A/D −2, 0 and +2 performed the same" | **WEAKENED** | Equivalence within ±5 points / ±5 mm holds for −2 vs +2 on in-focus share and mean \|err\|, and for the lag metrics once the stall takeoffs are removed. It does **not** hold for the lag metrics on all takeoffs, for fitted lag τ against a ±4 ms margin, for box-on share, or for most A/D 0 contrasts. The honest wording is "equivalent on sharpness and mean error; the stall rate is unresolved". |
| +2 stop-overshoot lead did not replicate (+0.4 mm [−4.9, +6.2]) | **CONFIRMED for the large version, not for the small one** | Mine: +2.6 mm [−3.4, +9.0], 90% CI [−2.5, +7.9]. That excludes the +12 mm batch-11 figure but not the +5 mm cross-session one. The transient on top of the approach error is the same at both settings (about +6 mm). |
| Settle gap is a session artefact | **WEAKENED → settle is UNTESTABLE with these definitions** | Both settle metrics mostly measure the dwell or the departure, not settling (section 5). "Session artefact" is plausible, but no valid settle number exists on either side. |
| −2 depth-lag hint comes from 2 dart stalls (R52_3978, R52_4495) | **CONFIRMED, with a correction** | It comes from **4** stall takeoffs, all A/D −2, in blocks 1 **and** 3 (3 darts and 1 wander), not from 2 in block 1. Without the 4, every lag contrast is ≈ 0 and equivalent within ±5 mm. |
| The stalls are real, not strip misreads | **CONFIRMED** | The EXIF lens focus-distance bins agree with the strip in 83–100% of stall stills. In R52_4495 the strip reading is additionally **clipped** at the near end, so the stall is larger than recorded (section 6). |
| Stalls occur at every A/D across batches 10–13 | **CONFIRMED but beside the point** | With my definition: −2 7/44, +2 4/60 (Fisher p = 0.20). Within batch 13, the only unconfounded comparison, it is 4/26 vs 0/18, p = 0.13, difference in stall rate 15 points, 95% CI [−4, +34]. A/D does not "not matter" for stalls; the data cannot tell. |
| Dropping 109 stills with non-advancing t_ms | **CONFIRMED harmless** | 109 of 12,265 flight stills (not ~19,000). They are one-quantum glitches, and results are unchanged by the alternatives (section 3). |
| f/1.6 first four takeoffs don't matter | **WEAKENED** | Dropping them **strengthens** the −2 lag deficit (along-travel error all speeds +3.6 mm [+0.9, +6.6]; mean \|err\| −2.4 mm [−5.1, −0.2]). The f/1.6 block happens to have the best lag of any −2 block. The analyst mentioned the f/1.4 numbers but kept the diluted all-aperture figures in the headline. |
| Mild stops make the overshoot test uninformative | **PARTLY** | The stop speed is only mildly lower, and mostly at −2 (section 7). The test is informative against a ≥8 mm effect and uninformative against 3–5 mm. |
| ~100 contrasts, none survive correction | **CONFIRMED** | Nominal. The block-level permutation (8 −2/+2 blocks) gives p = 0.29–0.77 for every headline metric. |

## 2. Equivalence (TOST via 90% bootstrap CI, takeoff = unit, type-stratified)

Takeoffs are resampled within arm, 3,000 resamples. A claim of equivalence needs the 90% CI inside ±margin.
Margins: 5 points for in-focus share, 5 mm for mm metrics, 4 ms for τ (the Fable review's decision rule),
0.05 for gain, 67 ms (2 stills) for settle.

**A/D +2 − A/D −2, n = 18 / 26** (`out_drop.txt`):

| Metric | −2 | +2 | Diff | 95% CI | 90% CI | Equivalent? |
|---|---|---|---|---|---|---|
| In focus, box on (%) | 74.6 | 75.3 | −0.0 | [−4.6, +5.3] | [−3.9, +4.3] | yes (±5 pts) |
| Mean \|err\|, box on (mm) | 12.0 | 10.0 | −1.9 | [−4.4, +0.1] | [−3.9, −0.2] | yes (±5 mm) |
| Along travel, 200–400 mm/s (mm) | −6.5 | −3.6 | +3.3 | [−1.4, +8.1] | [−0.7, +7.4] | **no** |
| Along travel, all \|v\| > 50 (mm) | −3.8 | −1.4 | +2.6 | [+0.1, +5.4] | [+0.5, +4.9] | yes, but CI excludes 0 |
| Lag τ vs head (ms) | 21.8 | 18.1 | −5.1 | [−16.2, +5.7] | [−14.5, +3.8] | **no** (±4 ms); would need ±15 |
| Gain | 1.02 | 1.03 | +0.01 | [−0.03, +0.06] | [−0.03, +0.05] | borderline |
| Box on bird (%) | 91.0 | 87.4 | −3.1 | [−16.4, +8.9] | [−14.2, +6.6] | **no** |

**The same without the 4 stall takeoffs (22 / 18)** (`nostall.py`): mean \|err\| +0.0 [−0.9, +0.9],
200–400 mm/s −0.4 [−3.0, +1.9], all speeds +0.6 [−0.7, +1.9] (90% CIs), all equivalent within ±5 mm.
In-focus share becomes −2.5 [−5.9, +1.3] (90%), so it just fails ±5 points. τ is still not equivalent within ±4 ms,
because the per-takeoff τ is too noisy (SD ≈ 15 ms).

**A/D 0 (n = 11) against either setting:** only mean \|err\| and the along-travel metrics reach ±5 mm equivalence.
In-focus share (90% CI up to +8.0 / −7.2 points), τ and box-on share do not. "0 is the same" rests on 11 takeoffs.

**Stops, +2 − −2, bootstrap over takeoffs (8 / 6 takeoffs, 11 / 8 events in my stricter set):**
- Overshoot 0–200 ms: +2.6 [−3.4, +9.0]; 90% CI [−2.5, +7.9]. **Not equivalent** within ±5 mm.
- Settle, 7.5 mm: +55 ms, 90% CI [−69, +164]. Not equivalent within ±67 ms, and invalid anyway (section 5).

**Reading:** 55 takeoffs support "equivalent within 5 points / 5 mm" for the sharpness outcomes a photographer
sees (in-focus share, mean error). They do not support "same" for lag timing (τ), for box retention, for stop
overshoot at a 5 mm margin, or for anything involving A/D 0.

My per-takeoff values match the analyst's exactly for in-focus share, mean \|err\|, τ, gain and z_head
(max |Δ| 0.4 mm, 2 ms). The 200–400 mm/s bin metric differs per takeoff by up to 16 mm, because a one-step
gradient at 33 ms with 4 ms t_ms quantisation misassigns stills to speed bins. The contrast survives
(+3.3 vs +3.7 mm), but treat speed-binned numbers as estimator-dependent.

## 3. The 109 dropped stills

`tms.py` / `tms2.py`:

- **Counts:** 15 / 12 / 9 / 73 in batches 10 / 11 / 12 / 13, out of 1,414 / 3,995 / 2,551 / 4,305 **flight** stills
  (12,265 in total, not ~19,000). In camera-time order, each is either an exact repeat of the previous t_ms
  (54 cases) or a step back of 4–8 ms, one or two barcode quanta (54 cases). No large jumps, and almost no cascade (108 glitches → 109 drops):
  the analyst's running-max rule drops only the glitch still itself.
- **What they are:** the camera clock advanced 30–40 ms (one frame at ~33 fps) while the barcode did not, so
  the barcode on those stills is stale by one screen refresh. Dropping them is correct: z_head is computed from
  the barcode position, so it would be stale too.
- **Imbalance:** batch 13 has 5× the rate of batches 10–12, and it is uneven by A/D (+2: 38/1352 = 2.8%;
  −2: 24/2042 = 1.2%; 0: 10/856). Its cause is unknown (probably browser or monitor frame pacing).
- **Sensitivity:** dropping both stills of every bad pair (`dropall`) changes every contrast by ≤ 0.4 units.
  Keeping all stills on a camera-clock time axis (`cam`) moves the lag metrics slightly *toward* a −2 deficit
  (200–400 mm/s +4.8 [+0.4, +9.4]). The drop does not create or hide the headline result.

## 4. Stop definition

- **Alignment is fine.** The hover flag marks the stop well. Mean depth speed along the arrival direction falls
  from ~120–200 mm/s at −133…−66 ms to ~40–75 mm/s at −66…0 ms (the central difference smears it) and to
  ≈ 0 after the flag (`stopprof.py`).
- **The 250 ms "≥15 mm of motion" criterion admits some slow drifts,** and the "approach speed" (max \|v\| over
  250 ms from a one-step gradient) is inflated by noise. With a ±1-still difference, the peak approach speed is
  220–290 mm/s in **every** batch (batch 13: −2 250, 0 266, +2 219; batches 10–12: 258–288). That is not the
  250–310 vs 290–410 contrast the report gives, nor the Fable review's 424–522.
- **Excess transient is equal.** +2 runs ahead of the head by ~4–7 mm during the whole approach (from
  −300 ms on, not just −100…0), and −2 by ~0–3 mm. Relative to that level, the peak after the stop is about
  +6 mm at both settings. The "+2 is 5–7 mm ahead just before the stop" hint (mine: +6.9 [+1.3, +12.0], clustered)
  is a steady approach offset, not a deceleration transient. The same sign appears in the Fable table for
  batches 10–12 (pre-stop −2.1 vs +3.4), so it is the most reproducible stop feature, but it is post-hoc and
  on 6–8 takeoffs per arm.

## 5. Settle definitions are not measuring settle

`settle.py`:

- **Within-dwell settle** (last still with \|err\| > 7.5 mm before the dwell ends): 36–62% of events never settle
  before the dwell ends (censored), and settle correlates 0.6–0.9 with the dwell length in every session.
  It is mostly a dwell-length measurement.
- **Fable settle** (last still outside ±DOF/2 in 0–600 ms): it is ≥ the dwell in 55–100% of events per session
  (batch 11 +2: 4/4; batch 12: 76%). It therefore counts the lag error after the bird departs again. Its pooled
  correlation with dwell is ~0.
- **Consequence:** the "200 ms longer settle at +2" (Fable) and its "session artefact" rebuttal are both about the
  departure lag and the dwell mix. The batches 11–12 "slow settle" is more likely the steeper turn (faster depth
  speed on departure) than a settling property. **Settle is untestable with either definition.** A valid metric
  needs dwells longer than ~600 ms, or a survival analysis that treats unsettled-at-departure as censored.

## 6. Are the stalls real?

`stall.py` / `stall2.py`:

- **My definition:** ≥5 consecutive box-on stills (overlap ≥ 0.25, not frozen, strip `ok`) with focus ≥ 40 mm
  behind the head along travel. It flags the same batch-13 takeoffs as the analyst plus two more:
  R52_3983 (≈3978), R52_4501 (≈4495), R52_5449 and R52_5726. All four are A/D −2: blocks 1, 1, 3, 3;
  3 darts and 1 wander.
- **Independent check against the lens:** I fitted the EXIF FocusDistance bin centre to the strip z_focus over
  all batch-13 stills (fd ≈ 0.833·z_focus + 205 mm, residual SD 21.5 mm, mostly bin quantisation). In stall
  stills the EXIF bin is closer to the strip prediction than to the head prediction in 83%, 100%, 100% and 100%
  of stills. Example: R52_3978 at 1.32–1.65 s, head 912→1023 mm, strip 802–910 mm, EXIF 0.92–0.97 m (the head
  would give 1.02–1.09). **The lens really stayed behind.**
- **The magnitude is underestimated.** In R52_4495 at 1.00–1.35 s the strip reads a constant u = 0.947–0.948
  (z_focus 778–785 mm, error down to −139 mm) while the state stays `ok`. This is a clipped reading at the near
  end of the strip.
  - Cause, from reading `af_bird.py:focus_on_ruler`: `v[0], v[-1] = v[1], v[-2]` followed by `np.argmax`
    (first maximum) means the last index can never win. The near end is therefore never flagged `edge`: in batch
    13, edge-state u values are only 0.044–0.046.
  - 84 of 5,018 batch-13 stills are `ok` with u ≥ 0.94. They are spread evenly across A/D in flight
    (25 / 21 / 32), so the contrasts are not biased, but near-end errors are floors.
  - This is a pipeline bug worth fixing; I did not edit the script.
- **Across batches** (my definition): −2 7/44, 0 4/53, +2 4/60. The stalls are dart-dominated at every A/D
  (darts: −2 4/8, 0 2/10, +2 4/12). The cross-batch pooling is confounded by distance and turn, so the batch-13
  4/26 vs 0/18 (p = 0.13, 95% CI on the rate difference [−4, +34] points) is the only fair comparison, and it is
  unresolved. The analyst's "this is not an A/D effect" is too strong; "not shown to be an A/D effect" is right.

## 7. The f/1.6 block and the mild stops

**f/1.6** (block 0: 4 takeoffs at A/D −2, one each of wander, zigzag, stop-go and dart; z_head 883 mm, DOF 30 mm):
- It has the best lag of any −2 block: τ 8 ms vs 24.5 ms, along-travel error all speeds +0.5 vs −4.5 mm.
- f/1.4 only, +2 − −2: along travel at all speeds +3.6 [+0.9, +6.6], 200–400 mm/s +4.5 [−0.7, +10.2],
  mean \|err\| −2.4 [−5.1, −0.2], τ −7.8 [−18.9, +3.5].
- So including block 0 dilutes the lag deficit at −2. It is still fully explained by the 4 stalls: f/1.4 without
  stalls gives mean \|err\| −0.2, 200–400 mm/s +0.3, all speeds +1.4 [+0.1, +2.5] (90% CI).
- Aperture and DOF barely matter for mm metrics. It is simply a 4-takeoff block with no stall.

**Mild stops:**
- The stops are ~15–30% slower than in batches 10–12 in mean approach speed (−2: 121–141 mm/s in the last
  200 ms vs 147–199), but **+2 stops in batch 13 (137–167 mm/s) are close to batch 12's (147–173)**.
- If overshoot scales with Δv, the old leads shrink to ~0.7–0.85× in batch 13: +5 mm → ~4 mm, +12 mm → ~9 mm.
- The batch-13 90% CI upper bound (+7.9 mine, +6.2 analyst) excludes the ~9 mm version and cannot exclude the
  ~4 mm version.
- So the overshoot test is **informative against the batch-11 +12 mm claim and uninformative about a 3–5 mm
  effect**, which is the size of the cross-session lead. The MDE of ~8 mm stated in the report is consistent
  with this.

## 8. Other checks

- **Block level:** permuting A/D labels over the 8 −2/+2 blocks (70 permutations, type-adjusted block means)
  gives p = 0.71 (in focus), 0.29 (mean \|err\|), 0.57 (200–400 mm/s), 0.77 (τ). Blocks 7 and 9 hold only 3 and
  1 takeoffs, so this test has little power, but nothing is order-driven beyond the stalls.
- **Flight-type mix** differs (−2 has 7 wanders; +2 has 2). All contrasts are type-stratified. Unstratified
  numbers would not be safe.
- **Case, TS and mirror** are constant. There are no hold-mode stills and no straight takeoffs, so those
  questions are untestable here, as the report says.

## 9. What to write into the findings

- **Finding:** at TS 0, Case Manual, ~910 mm, erratic flights, A/D −2 and +2 give **equivalent** in-focus share
  (within ±5 points) and mean focus error (within ±5 mm). A/D 0 is not established as equivalent (n = 11).
- **Finding:** the batch-11 "+12 mm overshoot at +2" does not replicate. A ≤5 mm overshoot difference is not
  excluded.
- **Retract:** any settle-time statement, for or against A/D. Neither settle metric measures settling.
- **Lead:** lens stalls on darts (focus 50–140 mm behind the head for 200–400 ms, with the box on the bird).
  In batch 13: 4/26 at −2 vs 0/18 at +2, p = 0.13. They are real (confirmed by EXIF focus distance), happen at
  every A/D across sessions, and are the only candidate A/D effect with a visible photographic cost.
- **Pipeline:** `focus_on_ruler` cannot flag near-end saturation (u ≈ 0.948 stays `ok`).

## 10. Most informative next test

**Dart-only, interleaved A/D −2 vs +2 stall-rate test.** It is the one open question with a practical cost.
- **Setup:** same setup, TS 0, Case Manual, the same distance and turn, and scenario 14 only if the page can be
  forced to one scenario. Shorten the bursts to about 2.5 s: 93 stills per takeoff is wasted file count.
  Alternate A/D every 5 takeoffs (ABBA).
- **Size:** dart stall rates so far run 25–60% at every A/D. Detecting 50% vs 25% at 80% power needs about
  60 darts per arm. At ~15 s per takeoff that is 120 takeoffs ≈ 30–35 minutes of shooting, in one session.
- **Metrics:** stall = ≥5 consecutive box-on stills ≥40 mm behind along travel, plus the EXIF check, plus the
  continuous along-travel error at 200–400 mm/s. Fix the near-end `edge` flag first, or treat u ≥ 0.94 as clipped.
- **If darts can't be forced:** 40 erratic takeoffs per arm, interleaved, gives ~8 darts per arm. That is not
  enough, so it is better to spend the time on Fable design B (steps and stops at Δv ≥ 400 mm/s with dwells
  ≥ 700 ms, so that settle becomes measurable).
