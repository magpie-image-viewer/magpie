# Review: "Accel/decel tracking has no measurable effect" (R5 II, bird takeoff test)

Independent review, 2026-09-24. I re-read `AF-FINDINGS.md`, `AF-VALIDATION.md`, the last two sections of `AF-THEORIES.md`, `AF-TESTS.md`, `bird-sim2.html`, `af_bird.py` and `af_sim2.py`, and recomputed everything below from `cr3/batch7`, `cr3/batch10`–`batch12/bird_frames.csv` with numpy only. Scripts: `<scratch>/fable/an1.py`–`an5.py`.

## 1. Verdict on the claim

**"A/D has no measurable effect, even between −2 and +2" is overstated.** What the data support is narrower:

> At TS 0, on this screen, A/D −2/0/+2 gives the same **share of stills inside the depth of field** (differences within about ±10 points on erratic flights and ±25 points on straight takeoffs), the same **steady-state focus lag** (15–25 ms erratic, 53–57 ms straight) and the same **box lag** (20–24 ms). The test was not designed to see, and mostly could not see, the thing A/D is documented to change: the lens's response to an abrupt change of depth speed.

Four reasons, in order of weight.

### 1.1 The one nominal A/D difference is a depth-of-field artefact

The erratic runs were shot as three consecutive sessions, and the camera-to-screen distance drifted. A/D +2 (mostly `batch12`) was shot about 14% closer than A/D −2 (`batch10`):

| A/D | Takeoffs | Median head distance | Median DOF | Turn | In focus (±DOF/2) | In focus (\|err\| ≤ 15 mm) | Mean \|err\| |
|---|---|---|---|---|---|---|---|
| −2 | 18 | 1038 mm | 36.2 mm | −34.5° | 72% [64, 79] | 64% [56, 71] | 15.2 mm [12.6, 18.1] |
| 0 | 42 | 962 mm | 31.1 mm | −34.0° | 67% [62, 71] | 65% [61, 70] | 14.4 mm [12.8, 16.1] |
| +2 | 42 | 898 mm | 27.1 mm | −32.4° | 65% [61, 69] | 68% [64, 72] | 13.2 mm [11.8, 14.5] |

- The DOF bins of −2 and +2 don't overlap at all (all −2 takeoffs have DOF 33–45 mm, all +2 takeoffs 20–33 mm). "In focus" is `|focus_err| ≤ dof/2`, so +2 is judged against a 25% tighter tolerance.
- **In absolute millimetres the sign reverses.** +2 minus −2: in-focus (DOF) −7.4 points [−15.5, +1.0]; in-focus (|err| ≤ 15 mm) **+4.2 points [−4.2, +12.6]**; mean |err| **−2.1 mm [−5.3, +0.9]**.
- So the "only nominal difference favours A/D −2" sentence in `AF-THEORIES.md` should go. The honest statement is "no difference in either direction, once geometry is equalised". The per-type table in AF-THEORIES inherits the same bias.

### 1.2 The in-focus metric can't see differences of the size A/D plausibly makes

- At f/1.4 the tolerance is ±13–18 mm. The steady-state lag error is 3–9 mm at the depth speeds used (`|vz|` median 230 mm/s, 90th percentile 460 mm/s, × 15–25 ms lag). Whatever A/D does to the transient after a speed change has to exceed ~15 mm before a single still flips from "in focus" to "soft". Nothing in the erratic flights is that violent for long: `|az|` median 1.4 m/s², 90th percentile 5.8 m/s²; a stop-go deceleration lasts 64–96 ms (2–3 stills).
- The straight-takeoff windows (batch 7) are dominated by box loss: 20–30% of stills at 200–300 ms and 30–50% at 300–400 ms have a frozen box, at every A/D. In-focus share there measures when the tracker let go, not what the lens did.
- Even for a well-behaved metric the CIs are too wide: per-takeoff SD of in-focus share is 0.15, so 80% power for a 10-point difference needs 35 takeoffs per arm (138 for 5 points). Batch 7 had 11 takeoffs at +2.

### 1.3 The metrics that did move with A/D were not in the summary

I looked for what A/D is supposed to change: response to abrupt speed changes. The stop-go and hover flights contain 11 / 27 / 25 usable mid-air stops (bird decelerates from ~400–500 mm/s of depth speed to zero within 2–3 stills, then dwells 0.15–0.6 s). Focus error along the arrival direction (positive = the lens ran past the stopping point), box on the bird:

| A/D | Stops | −100…0 ms | **0–200 ms after stop** | peak 0–200 ms | 200–400 ms | Settle time (last still outside ±DOF/2, ms) | Approach depth speed |
|---|---|---|---|---|---|---|---|
| −2 | 11 | −2.1 [−13, +6] | **+4.5 [−0.1, +9.0]** | 14.5 [7.5, 21.7] | −7.0 [−14.5, +0.1] | 315 [188, 439] | 522 mm/s |
| 0 | 27 | −2.1 [−8, +3] | **+3.6 [−1.3, +8.3]** | 15.0 [9.6, 20.1] | −4.8 [−9.4, −0.2] | 464 [388, 530] | 459 mm/s |
| +2 | 25 | +3.4 [−2, +8] | **+9.8 [+5.7, +14.6]** | 19.8 [15.0, 24.6] | +1.6 [−2.4, +5.7] | 519 [474, 558] | 424 mm/s |

- +2 vs −2 (per-stop bootstrap): overshoot 0–200 ms **+5.3 mm [−1.4, +11.7]**; 200–400 ms **+8.6 mm [+0.1, +16.9]**; settle **+204 ms [+73, +341]**.
- Within one session (`batch11`, A/D 0 then +2, same distance): +2 vs 0 overshoot 0–200 ms **+12.2 mm [+5.4, +19.2]**, but only 4 stops at +2.
- The two A/D +2 parts agree (batch11 +15.8 mm, batch12 +8.7 mm), and the approach speed is *lower* at +2, so speed doesn't explain it.
- Direction: higher A/D → the lens carries more momentum through an abrupt stop and takes longer to settle. That is the expected signature of a predictor with a higher gain on the velocity/acceleration estimate, and it is exactly what Canon's blurb describes from the other side ("responds to abrupt changes, at some cost in stability").
- **Caveats, and they are real:** consecutive sessions, 11–27 stops per arm, 5 mm floor, and the settle metric is truncated by the next departure (dwell 150–600 ms). This is a lead, not a finding. It also cannot separate "A/D changes the lens loop" from "A/D changes where the box is predicted to be" (the box lag is 20–24 ms at every A/D, so probably the former).
- Focus lag behind the head on erratic flights (cross-correlation on on-bird stills, 1 ms grid): 21 / 19 / 16 ms for −2 / 0 / +2, +2 vs −2 **−5.8 ms [−16.7, +4.6]**. Same ordering, not significant. The lens leads the *box* by 10–15 ms at every A/D, so prediction exists and is roughly one third of a frame at 30 fps.
- Nothing else moved: perched focus jitter SD 2.8 / 2.9 / 2.1 mm (at the ±5 mm floor; only 3–14 takeoffs have enough pre-takeoff stills), high-frequency focus jitter in flight 5.8 / 6.1 / 5.3 mm, velocity gain 0.88 / 1.03 / 1.07, error while accelerating −3 / −4 / −3 mm and while decelerating −9 / −7 / −7 mm, error after depth reversals at 100–200 ms −24 / −22 / −19 mm mean.

### 1.4 The stimulus is in the wrong regime for A/D and the analysis in the wrong units

- **Depth speed is low and rarely changes abruptly.** 71% of flight time is below 300 mm/s of depth speed, 89% below 450 mm/s. A speed step from 150 to 450 mm/s with a 20 ms lag changes the steady-state error by 6 mm. The *transient* is what A/D governs, and it scales as Δv × τ, where τ is how long the camera's velocity estimate takes to update. For Δv = 300 mm/s, τ = 33 ms gives 10 mm, τ = 100 ms gives 30 mm. The current paths contain few clean steps (the spline speed limiter smooths everything except the inserted stops), so the transient is only measurable at the stops, where it does show up.
- **The reversals are the wrong probe.** A depth reversal on this page is a curve: the depth speed goes through zero smoothly over 150–300 ms (median depth speed 190–210 mm/s in the 150 ms before the turn). Any predictor with a lag of 15–25 ms lands 5–20 mm behind for the same reason at every A/D, which is what the reversal table shows. It measures lag, not acceleration tracking.
- **The straight takeoffs are too fast.** Head depth speed peaks at 780–840 mm/s and the box freezes in 20–50% of stills by 200–400 ms. The lens starts to move 38–62 ms after the head does (198–213 ms after takeoff vs 150–165 ms), identically for all A/D. Box tracking masks the lens loop here; anything A/D does is inside that noise.
- **Units.** A/D-sized effects (5–15 mm) are smaller than DOF/2 at f/1.4, so a binary in-focus share dilutes them to a few points and then loses them in the ±15–30 point CIs. The strip gives focus position to ±5 mm per still; use it.
- **Order and session.** Every A/D contrast is between consecutive blocks or sessions. Distance drifted 14% (1.1), turn 3°, f/1.6 vs f/1.4 in batch 7. Interleaving was planned in `AF-TESTS.md` (ABCCBA) and then not done.

### What can and cannot be concluded

Can:
- At TS 0, A/D −2 … +2 doesn't change the share of sharp stills on this screen by more than ~10 points on curving 1–2 H/s flights, nor by more than ~25 points on straight fast takeoffs.
- A/D doesn't change how the box tracks (lag 20–24 ms, on-bird 86–94%, freezes 19–38% with no order).
- A/D doesn't change steady-state focus lag at constant or slowly changing depth speed (15–25 ms).
- For the user's actual question (birds taking off, pre-capture): the sharp/soft outcome is decided by whether the box stays on the bird and by launch speed; A/D is a second-order knob. Recommendation 2 in `AF-FINDINGS.md` ("whatever you prefer") is fine as advice.

Cannot:
- That A/D "does nothing". There is a suggestive, correctly ordered 5–12 mm overshoot difference at abrupt stops with a 200 ms longer settle at +2, and a 5 ms lag ordering, both from unreplicated consecutive sessions.
- Anything about A/D at depth speeds above ~600 mm/s while the box is still on the bird, or about behaviour when speed changes abruptly along one direction (never tested).
- Anything about field-scale depth changes (metres). The screen offers 325 mm of depth at 33°; the lens moves tens of millimetres of focus. Whether the VCM 50 mm and the RF 100–500 have the same A/D response is outside the setup.

Two corrections to the write-ups: (a) drop "the only nominal difference favours A/D −2" and the −8 points [−15, +1] line, or state that it reverses when the DOF is equalised; (b) add the distance/DOF per series to every table, since batch 10 → 12 drifted 1038 → 898 mm.

## 2. A better stimulus

Design goal: make the lens loop, not the box tracker, the thing under test; make the quantity that A/D changes (the transient after a depth-speed change) large compared with the ±5 mm floor; measure it in millimetres and milliseconds per still; and pair settings on identical paths.

### Geometry (turn 33°, 27" screen, 50 mm at ~1 m, f/1.4)

- Screen height H = 336 mm. A sideways speed of 1 H/s is 183 mm/s of depth speed at 33° (336 × sin 33°) and 282 mm/s across the frame. Full screen width = 325 mm of depth.
- Box tracking holds at ≤ 2.2 H/s (dart type: on-bird 86–94%, lag 20 ms) and lets go at the 3–5 H/s the straight takeoffs reach by 200 ms. **Keep sideways speed ≤ 2.5 H/s** (≤ 460 mm/s depth). Above that we are back to testing the tracker.
- Stay at f/1.4. The strip peak is sharpest there, so the mm floor is lowest, and the decision metric is in mm anyway. (f/2.8 would double DOF and broaden the strip peak, buying nothing.)
- Keep the camera and monitor untouched for the whole session. Log median `z_head_mm` per flight and refuse to compare series whose medians differ by more than 3%.
- Steeper turn (38–40°) gives ~15–20% more depth per sideways mm if the perch still fits; optional, not required.

### Design A: sinusoidal depth oscillation (transfer-function probe)

Path: the bird takes off normally (medium straight, 0.3 s), then flies a horizontal line at y ≈ 0.45 H: x(t) = x_c + A·sin(2πf·t), for 3.0 s, then exits right. One frequency per flight, cycled 0.5 → 1.0 → 1.5 Hz. Amplitude chosen so the peak sideways speed is 2.2 H/s at every frequency (A = 740/(2πf) mm):

| f | Sideways amplitude | Depth amplitude at 33° | Depth ±DOF | Peak depth speed | Peak depth accel | Cycles per flight |
|---|---|---|---|---|---|---|
| 0.5 Hz | ±200 mm (0.33 W) | ±109 mm | ±3.2 | 340 mm/s | 1.1 m/s² | 1.5 |
| 1.0 Hz | ±118 mm (0.20 W) | ±64 mm | ±1.9 | 400 mm/s | 2.5 m/s² | 3 |
| 1.5 Hz | ±79 mm (0.13 W) | ±43 mm | ±1.3 | 405 mm/s | 3.8 m/s² | 4.5 |

Same peak speed, rising acceleration: exactly the axis A/D is supposed to act along. Sideways displacement per still ≤ 0.07 H = 0.7 body heights, well within what the tracker follows.

Metric: per flight, least-squares fit of z_focus(t) = g·z_head(t − τ) + c on on-bird, non-frozen stills (I already do this per takeoff; the 1 ms grid resolves τ to ~3 ms per flight because ~90 stills contribute). Report τ and g per frequency and per A/D, plus the same fit against z_box (the box loop) so the lens loop is τ_focus − τ_box. Secondary: RMS residual (jitter), and the error at the turning points (where speed reverses and acceleration peaks).

Decision: A/D matters if τ(+2) − τ(−2) at 1.0 or 1.5 Hz is outside ±4 ms with the CI clear of zero and the same sign at both frequencies, or if g differs by more than 10%. Interpretation: a predictor with a higher velocity gain has less phase lag at high frequency (and, if it overshoots, g > 1 at 1.5 Hz).

Why it isolates A/D from box tracking: the box position is measured independently in every still, so its lag is subtracted, and the motion is slow enough that the box stays on (test: on-bird ≥ 90%, as in the dart flights). The sinusoid never exceeds the tracker's comfort zone while still driving 3.8 m/s² of depth acceleration.

Cost: 3 frequencies × 8 flights × 3 settings = 72 flights of ~100 stills, about 15 s per flight including 8 s rest → 20 min of shooting, 7,000 stills. Interleave: blocks of 3 flights (one per frequency) in the order −2 / +2 / 0 / 0 / +2 / −2, repeated 4 times; `r` before each block so paths are identical across settings (they're already deterministic in `seed`/`rep`/type). Two settings only (−2, +2) halve it.

Risk: the camera's predictor may be a short linear extrapolator that behaves identically for any smooth motion, in which case A/D would show only at discontinuities. Design B covers that.

### Design B: speed-step shuttle (stop, step-up, step-down along one line)

Path: horizontal line at y ≈ 0.45 H, direction chosen so the bird recedes first (mirrored page, as now). Speed profile, with acceleration limited to 60 H/s² so every change completes within one still:

1. takeoff, reach 0.8 H/s (146 mm/s depth), hold 0.5 s (0.40 H travelled);
2. **step up** to 2.4 H/s (440 mm/s depth) in ≤ 30 ms, hold 0.3 s (0.72 H);
3. **hard stop** (≤ 50 ms), dwell 0.4 s with the existing ±0.004 H wobble;
4. depart **back** at 2.4 H/s, hold 0.3 s;
5. **step down** to 0.8 H/s, hold 0.5 s;
6. hard stop, dwell 0.4 s;
7. exit at 1.5 H/s.

Total ≈ 3.1 s, ~95 stills, 1.15 W of travel folded into 0.76 W. Each flight yields one up-step, one down-step, two stops and two restarts, all at known times (the page already codes `hover`; add a code bit or use the known profile for "step" events).

Metric, per event, from the strip: error along travel in the 3 stills after the event minus the mean error in the 3 stills before it (excess transient, mm), and the number of stills until |err| ≤ 5 mm again. For stops: peak overshoot and settle time, as in 1.3. Expected size: Δv = 294 mm/s of depth speed; a 33 ms update lag gives ~10 mm of transient, a 100 ms lag ~30 mm; the stop overshoot already measured is 5–20 mm. All of these are above the 5 mm floor and most are inside DOF/2, which is why the in-focus share never saw them.

Decision: A/D matters if the excess transient after up-steps and stops differs between −2 and +2 by more than 5 mm with the CI clear of zero, or settle time by more than 2 stills (67 ms). Direction expected from Canon's description and from 1.3: +2 smaller transient after steps, larger overshoot after stops.

Power: per-stop SD ≈ 11 mm (from the CIs in 1.3). 5 mm at 80% power needs ~80 events per arm; with 2 stops + 2 steps per flight that is 20 flights per setting for stops alone, 10 if steps and stops are pooled. Plan 20 flights per setting, three settings, ABCCBA blocks of 5, `r` per block → 60 flights, ~5,700 stills, ~15 min shooting.

Why it isolates A/D: the sideways speed never exceeds 2.4 H/s and every event happens with the bird mid-screen where the tracker is at its best; the box lag is measured per still and is 20 ms flat, so a 10–30 mm transient can't be a box artefact (20 ms × 294 mm/s = 6 mm). The paired identical paths cancel the path variance.

### Design C (cheap add-on): constant-speed depth sweeps at three speeds

Straight horizontal traverses at 1.0, 1.8 and 2.5 H/s (183, 330, 460 mm/s depth), no acceleration after the first 0.2 s, receding and approaching alternately. Metric: steady-state focus lag τ vs speed per A/D. This is the null reference for A and B: if A/D changes τ even at constant speed, it isn't an accel/decel parameter at all. 6 flights per speed per setting, ~10 min. Low expected information (the erratic data already says τ is 15–25 ms at every A/D) but it makes the step results interpretable.

### TS, briefly

The TS twig result is order-confounded and the fix in `AF-FINDINGS.md` (interleaved ABCCBA, `twigs=1&seq=12`) is right. One improvement from the sim2 machinery: put the twig on the Design B line so the bird crosses it at 0.8 H/s during the slow hold, when the box is reliably on the bird. That removes the "twig arrives when the box was lost anyway" ambiguity that swallowed the fast takeoffs in batch 7. Same metric as before (box on the bird at the first clear still after the crossing), 15 crossings per TS, TS −2 / 0 / +2 interleaved.

## 3. Ranking by information per hour of shooting

1. **Design A (sinusoids).** Every still contributes to a two-parameter fit; one flight gives τ to ~3 ms and g to ~3%; 24 flights per setting give a definitive answer on lag and gain versus acceleration in ~25 min. It is the only design whose decision metric is immune to the DOF/distance drift that produced the current "−8 points". Its blind spot is a predictor that only reacts to discontinuities.
2. **Design B (steps and stops).** Directly the behaviour Canon describes and where the existing data already show a 5–12 mm ordered effect. Slightly lower yield per still (four events per flight, 11 mm per-event SD) and its settle-time metric depends on dwell length, but it answers the user's question in the form they asked it: "does A/D change what happens when the bird's speed changes abruptly?" 20 flights per setting, ~20 min.
3. **Design C (constant-speed sweeps)** as a 10-minute control, or the **interleaved TS twig replication** if the TS recommendation is going to be acted on. The current erratic and straight-takeoff pages should not be re-shot for A/D: their in-focus metric cannot see effects smaller than DOF/2, and their box losses dominate.

Do A and B in one session without touching camera or monitor, three settings interleaved, paths pinned by `r`. Total about 50 minutes and ~12,000 stills for a result that either shows an A/D response (in mm and ms, with direction) or bounds it below 5 mm / 4 ms, which is at the level where it can't matter for a sharp still.
