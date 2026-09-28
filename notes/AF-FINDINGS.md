# Canon R5 Mark II: Servo AF on a bird taking off (findings and recommendations)

Revised 2026-09-23 after an independent re-analysis (`AF-VALIDATION.md`). Revised again 2026-09-24 with batches 10–15 and the wobble study (F23–F29; F3, F13 and F18 changed). Each finding carries its validation status. The full working notes are in `AF-THEORIES.md`, and the test method is in `AF-TESTS.md`.

Reports behind the 2026-09-24 revision, each with an independent validation: `AF-FABLE-REVIEW.md` (batches 7, 10–12), `AF-BATCH13-ANALYSIS.md` / `-VALIDATION.md`, `AF-BATCH14-ANALYSIS.md` / `-VALIDATION.md`, `AF-BATCH15-ANALYSIS.md` / `-VALIDATION.md`, `AF-WOBBLE-OUTLIERS.md` / `AF-WOBBLE-VALIDATION.md`, and `AF-FIELD-TOOLS.md` (tools for real-life CR3s). The near-side reversal analysis (F24) is in `analysis-scripts/review-fresh/`.

## Setup in one paragraph

A bird taking off from a perch is simulated on screen (`bird-sim.html`) and shot as 30 fps electronic-shutter bursts with pre-capture. Each still carries a screen code with the bird's true position, time since takeoff and takeoff type (slow, medium, fast, looks-away, looks-away fast). `af_bird.py` reads the AF box from the CR3 metadata and compares it with the bird. On a 27" monitor turned 25–38° to the camera, with an RF 50 mm f/1.4 at about 0.9–1 m, the bird also moves in depth by 80–120 mm against a depth of field of about 30 mm. A random-dot strip on the screen shows where the lens actually focused. `af_compare.py` compares settings per takeoff with bootstrap intervals. Whole-area tracking is on throughout, so the AF area only affects the first acquisition.

## Data

12,375 decoded stills, 446 takeoffs. Takeoff grouping and screen-to-camera timing were checked (timing residual about 18 ms, no takeoff-ID collisions).

| Folder | Stills | What |
|---|---|---|
| `cr3/batch3` | 2,185 | Flat screen, pinned second bird, twigs. TS −1/A/D +1 (40 takeoffs), TS +1/A/D +2 (35) |
| `cr3/batch_tmp_displaytilt` | 1,516 | First turned-monitor trial, old layout with twigs, bird approaching, mixed on-screen speeds (0.35–0.86) |
| `cr3/batch4` | 3,589 | Turned −25°, current layout, twigs off. Approaching: TS −1/+1, TS +1/+2, Case Auto Standard. R52_2714–3816: Case Auto Standard flying away |
| `cr3/batch4_more_tilt` | 258 | Case Auto Standard flying away at 38° |
| `cr3/batch5` | 1,332 | Flying away: TS −1/A/D +1, TS +1/A/D +2 |
| `cr3/batch6` | 584 | Flying away: TS −1/A/D +2 |
| `cr3/batch7` | 2,947 | Flying away, 107 takeoffs. A/D −2/0/+2 at TS 0, no twigs, turned about −27°. Then TS −2 → 0 → +2 at A/D 0 with twigs, turned about −31°, shot back to back |

The first twig scene (batch 2, 3,640 stills) and the flat-screen M 0/0 and Case Auto Standard series (R52_4860–6525) are no longer on disk. Claims resting only on them come from the notes and can't be re-checked.

Added 2026-09-24. All mirrored (bird recedes at takeoff), RF 50 mm f/1.4, TS/A/D read from EXIF. For batches 7 and 10–13, `bird_edgefix_frames.csv` carries the strip near-end clip fix; `bird_frames.csv` is the original decode.

| Folder | Stills | What |
|---|---|---|
| `cr3/batch10`–`batch12` | 9,594 | `bird-sim2.html` erratic flights, TS 0, A/D −2 (b10), 0 and +2 (b11), +2 (b12). Consecutive sessions; distance drifted 1,043 → 894 mm. Turn −32° to −35° |
| `cr3/batch13` | 5,100 | Erratic, 55 takeoffs, A/D −2 / 0 / +2 (26 / 11 / 18) in interleaved blocks, ~910 mm, turn −27° |
| `cr3/batch14` | 5,653 | Darts only (`?test=dart`), 89 analysed: A/D −2 44, +2 45, blocks of 5 in 2 sessions, turn −38° |
| `cr3/batch15` | 2,484 | **In-camera M JPEGs.** Old page with twigs, slow + medium takeoffs, TS −2 vs +2 at A/D 0, switched every 2 flights; 84 flights, turn −37° |
| `field/gdrive0924` | 541 | Real-life CR3s (Drive archive, 2–16 Sep): culled keepers, not bursts (see F29) |

## Findings

Status key:
- **✔** confirmed by the independent re-analysis;
- **✔\*** confirmed with corrected numbers;
- **~** weak (right direction, not statistically solid, or confounded);
- **✘** refuted as first stated;
- **?** data no longer available.

### How the camera fails

- **F1 ✔\*. The limit is subject tracking, not the Servo settings.**
  - Every setting fails the same way: the AF box trails the bird by 24–50 ms (61–64 ms on the flat screen).
  - In 30–88% of takeoffs it later freezes.
  - On clean turned-monitor takeoffs the box leaves the bird at about 275–335 ms after takeoff (speed 1.0).
- **F2 ✔\*. The box freezes, and it's real.**
  - The AF box stays pixel-identical while the bird flies on, in the maker notes and in the timed metadata alike.
  - While frozen, the lens (read from the dot strip) moves a median 7.5 mm while the head moves 80 mm, so the camera has really lost the bird rather than reporting stale boxes.
  - Freeze onset follows time since takeoff (slope 1.01), not position in the burst, so the full press doesn't cause it.
  - A frozen box almost never recovers (3 of 253).
- **F3 ✔ (qualified 2026-09-24). The lens focuses on the box, not on the bird.** Focus minus box depth is 0 to −9 mm in every series. The two are measured independently (box through the screen geometry, focus from the dot strip). The strip's own bias is about ±5 mm, so differences of a few mm between settings mean nothing.
  - **Exception: sharp depth reversals** (bird flying towards the camera turns and flies away; darts, zigzags). There the lens runs on its own prediction: it overshoots nearer than the turning point and then sits a median 25–35 mm behind the box for 100–300 ms, at both A/D −2 and +2, while the box itself is only 10–20 mm behind the head. On fast erratic flight the lens predictor, not only the box, limits focus (see F24).
- **F4 ✔\*. The miss changes sign with direction.**
  - Approaching, focus lands 19–32 mm behind the head; receding, 23–50 mm in front (all stills, including frozen ones).
  - It's a fixed time lag: at 38° the miss is 1.34–1.42× the 25° miss, against a 1.46× faster change of distance.
- **F5 ✔\*. The bird goes soft within about 150–290 ms of takeoff,** depending on how "soft" is defined: 148–221 ms by first soft still, 167–287 ms by two in a row. It depends mostly on launch speed: about 140 ms for fast takeoffs, about 350 ms for slow ones.
- **F6 ✔. Takeoff type matters far more than any setting.**
  - Slow takeoffs are 62–84% in focus at 200–400 ms; fast ones 0–5%.
  - Box loss: slow 540–557 ms, fast 157–184 ms.
  - Freezing: slow 26–27% of takeoffs, fast 85–94%.
- **F7 ✔. A head box keeps focus better than a body box.**

  | Direction | Box | In focus 100–300 ms | Box − head |
  |---|---|---|---|
  | Receding | Head | 57% | −6 mm |
  | Receding | Body | 31% | −20 mm |
  | Approaching | Head | 82% | +6 mm |
  | Approaching | Body | 69% | +14 mm |

- **F8 ✔. Frozen boxes cause the late soft stills:** during a freeze, focus is a median 81 mm from the head, far outside the depth of field.

### What each setting does

- **F9 ✔ (partly ?). On a flat screen the presets don't change sideways tracking.** TS −1/A/D +1 vs TS +1/A/D +2: −14 ms [−46, +15], same lag. The M 0/0 and Case Auto Standard half is from the notes only.
- **F10 ✔. Approaching, no preset differed** in loss time, box lag, focus lag or share in focus. All p ≥ 0.08, with wide intervals.
- **F11 ✔. Accel/decel tracking showed no effect** from −2 to +2, flying away at TS 0.
  - In focus 200–400 ms: 26% / 16% / 30% (scenario-balanced 25% / 15% / 24%).
  - Focus lag: 55 / 54 / 53 ms.
  - A/D +2 − A/D −2: +4 points [−23, +33], so effects under about ±25 points can't be ruled out.
  - Superseded for erratic flight by F23 (equivalence within ±5 points) and F24 (a lead at sharp reversals).
- **F12 ✔. The earlier A/D +1 → +2 gain (batch 6, +11 points, p = 0.14) was noise.** Batch 7 shows no A/D trend.
- **F13 ✘ (2026-09-24: not replicated, see F25). Higher tracking sensitivity drops the bird at a twig.** The batch 7 numbers below stand as data, but an interleaved retest (batch 15) found no TS effect and excludes an effect of this size. What caused the batch 7 pattern is unknown: the camera-move explanation fails (TS +2 held 0/6 before the move, 0/9 after it).
  - Batch 7, A/D 0: box on the bird right after the twig in 6/16 crossings at TS −2, 4/18 at TS 0, 0/16 at TS +2.
  - Per takeoff, stratified by takeoff type: TS −2 vs +2 p = 0.010; trend across the three levels p = 0.0016. This is the only setting contrast in the whole study that survives correction for about 25 contrasts.
  - **It is one session with TS in time order** (TS −2, then 0, then +2, two minutes apart), so TS can't be separated from drift.
  - **The effect sits in slow and medium takeoffs.** In fast ones the twig arrives when the box is lost anyway, at every TS; without the slow takeoffs it's 2/11 vs 0/12 (p = 0.22).
  - **The older twig data are not independent support:**
    - the old TS +2 group was the turned-monitor trial at speed 0.36;
    - on the flat screen, TS −1 and TS +1 kept the bird equally often (9/12 vs 12/16);
    - old data alone give p = 0.20.
- **F14 ✔. With nothing crossing the bird, no preset or TS change made a difference** (batches 4–6). Power is low (±25 points), and these presets change TS and A/D together.
- **F15 ~. Twigs cost tracking at every TS.** Clean takeoffs predict about 10 of 16–18 crossings kept; 0–6 were. The simple TS 0 comparison (46% → 26% box on bird at 300–400 ms, p = 0.22) is weak and confounded with a turn change from −27° to −31°.
- **F16 ✔ (partly ?). Case Auto Standard is no different from the manual presets** flying away (in focus 23% vs 25–30%, cross-session). The flat-screen M 0/0 comparison is from the notes only.
- **F17 ✔. TS +1 / A/D +2 is not "erratic":** perched box jitter 0.008 body heights per still vs 0.027 for TS −1/A/D +1, and head/body flips 0.86 vs 0.97 per takeoff. The most jittery series anywhere was TS +2 with twigs (0.042).
- **F18 ✔\* (partly ?). Occlusion makes the lag jump in every setting.**
  - The head → body box switch at the twig isn't universal: TS 0 in batch 7 kept mostly head boxes.
  - In that session, TS −2 and +2 dropped to body boxes (TS +2: 93% → 0% head boxes after the twig).
  - Not reproduced in batch 15: the head → body switch at the twig happened at both TS (−2: 93 → 37 → 46%, +2: 91 → 43 → 48% head boxes before / at / after).

### Setup and method

- **F19 ✔\*. Depth geometry.**
  - The dot-strip focus follows the lens-reported focus distance (r = 0.90) with a constant offset of −67 mm, likely sensor plane vs lens centre.
  - Correct in relative terms (focus − head, focus − box); absolute mm are about 67 mm off the camera's numbers.
  - (First stated as "agrees within 5 cm steps": refuted.)
  - See F27 for a lens focus distance with ~1 mm steps.
- **F20. The flight pose doesn't matter to the question:** the user's ruling.
- **F21 ✔. The approaching layout mostly gave the perched bird a body box** (head box 12–39%, against 86–100% receding). The camera sometimes held focus 50–60 mm in front of the stationary bird (R52_1309–1335, R52_0358–0361). Approaching and receding results aren't directly comparable for that reason.
- **F22 ✔. The second bird never took the box in the turned-monitor layout** (0–2% of takeoffs). On the flat pinned scene it did in 85–89%, and 42–51% of flat-screen box losses happened while the main bird was still in frame.

### Batches 10–15, the wobble study and field tools (2026-09-24)

- **F23 ✔. On erratic flights, A/D −2 and +2 give the same sharpness** (batch 13, interleaved, TS 0, ~910 mm).
  - In focus with the box on the bird: +2 − −2 = −0.0 points, 90% CI [−3.9, +4.3]. Mean |error|: −1.9 mm, 90% CI [−3.9, −0.2]. Both are equivalent within ±5 points / ±5 mm.
  - A/D 0 is not established as equivalent (11 takeoffs).
  - The earlier "A/D −2 is 8 points better" (batches 10–12) was a depth-of-field artefact: the sessions sat at different camera distances. In mm there is no difference.
  - The batch 11 lead "+12 mm more overshoot after mid-air stops at +2" did not replicate (+2.6 mm [−3.4, +9.0]). An effect of ≤ 5 mm is not excluded.
  - Settle time after stops can't be measured on this page: the stops end before focus settles. Both earlier settle claims are withdrawn.
- **F24 ~ (lead). A/D −2 lets the lens hang back longer after a sharp near-side depth reversal.**
  - **Stalls** = box on the bird while the lens sits ≥ 40 mm behind the head for ≥ 5 stills (≥ 157 ms). Batch 13: −2 4/26 vs +2 0/18; this is where the hypothesis came from. Batch 14 (darts): 14/44 (32%) vs 7/45 (16%).
    - Risk difference −16 points [−33, +1.5], Fisher p = 0.085.
    - Tests that respect the 5-flight blocks give p ≈ 0.09–0.2. With the strip clip handled as in batch 13 (gap-fixed floor rule): 14/44 vs 8/45, p = 0.146. Bayesian P(−2 worse) ≈ 0.9.
    - 10 of the 14 −2 stalls sit in 3 of 9 blocks. With the one valid outlier exclusion: 13/43 vs 7/45, p = 0.13.
    - Given a stall, its size is the same at both settings: about 60 mm behind for about 200 ms. The camera's own lens distance confirms the stalls.
  - **Mechanism:**
    - 15 of 21 batch 14 stall onsets fall 0–180 ms after a sharp near-side reversal (the bird flying towards the camera turns and flies away), and 2 more by eye.
    - The lens keeps moving nearer after the turn, then lags. That is the "abrupt change of speed" Canon says A/D governs.
  - **Continuous measure:** focus − head along the new direction of travel, 100–400 ms after each near-side turn, per takeoff (+ = +2 closer to the bird).

    | Batch | Contrast | Dot strip | Lens distance (F27) |
    |---|---|---|---|
    | 14 | +2 vs −2 | +18.5 mm [+2.5, +33.6] (block permutation p = 0.125) | +16.6 [+2.2, +30.0] |
    | 13 | +2 vs −2 | +16 [−3, +38] | +10.9 [−6.3, +32.5] |
    | 11 | +2 vs 0 | +10 [−5, +23] | +4.3 [−15.4, +21.2] |

    - Far-side turns (receding → approaching) show nothing: +0.7 mm [−6.3, +7.5].
    - A/D −2 has the largest lag in every batch where it was shot.
  - **Everything else is the same at both settings:** box on the bird, freezes, box lag, box-loop lag, the overshoot size itself.
  - **Status:** exploratory, and measured on the same flights that raised the question, so this is a lead, not a finding. It fits Canon's description, and no screen metric shows a cost for +2.
- **F25 ✔. TS −2 and TS +2 hold the bird through a same-plane twig equally, and TS −2 costs nothing at launch** (batch 15, the interleaved retest of F13).
  - Primary test, fixed before shooting (first twig crossing with the box on the bird): TS −2 27/38 (71%) vs TS +2 26/42 (62%). RD +7.0 points [−11.5, +25.5], exact stratified p = 0.60. Slow 18/20 vs 17/20, medium 9/18 vs 9/22.
  - This excludes TS effects above about 25 points, including batch 7's +38. Every robustness variant is null (p 0.28–1.0), and the sign isn't stable.
  - Launch, before the first twig: the box was on the bird in 80/80 flights. Box lag −1.4 ms, first loss +3 ms, the same at both TS.
  - Limit: the screen twigs are drawn in the same plane as the bird. TS's documented use, an obstacle at a different distance pulling focus, is untested.
- **F26 ✔. In-flight lens wobble is real lens motion, and glare or moiré on the monitor doesn't cause it.**
  - **Perched:** no wobble. Strip SD 2.4–3.8 mm is the noise floor, and there were 0 zig-zags in 720 four-still windows. Caveat: the pre-capture windows are only about 0.2 s long, so slow hunting on a perched bird is untested.
  - **In flight** on `bird-sim2`:
    - how often: back-and-forth episodes in 31–62% of takeoffs depending on the threshold, about 0.36 distinct episodes per second with the box on the bird;
    - it's real: the lens's own focus distance alternates in 63% [56, 72] of fast zig-zag windows vs 11% elsewhere, and none of the episodes is a strip artefact;
    - cost: 52% of wobble stills are outside the DOF vs 40% of controls.
  - **Old page** (batches 7 and 15): 6 of 191 takeoffs, because the box stays on the bird for only 0.2–0.4 s per takeoff there.
  - **Moiré shows only where the screen plane is in focus** (monitor grid energy ×44 vs defocused). In a focus-matched test, wobble starts from defocus: the onset hazard is lower in focus (0.51 [0.40, 0.66]), and moiré before onset isn't raised (+9% [−7, +26]). The moiré flashing in the viewfinder is the in-focus band sliding across the screen as the lens steps. It's a symptom, not a cause.
  - **Glare:** none found in median-rectified screen images, but the glare index is blind to IPS glow, so glare is not properly tested.
  - **Head ↔ body box flicker:** about 7 times a second. The box depth jumps 9–12 mm and the lens follows 35–45% of it. It coincides with wobble only about 10 points more often than chance, so it's not shown to drive it.
  - **Settings:** no TS or A/D effect on wobble (MDE ≈ a doubling).
  - **Outliers are few and change nothing:** batch 13 equivalence and batch 15's primary are unchanged under every exclusion rule; for batch 14, see F24.
- **F27 ✔. The camera records the lens focus distance per frame with ~1 mm resolution.**
  - Canon maker-note tag 0x4058, word 1, as float32 = focus distance in mm. It's in CR3 and in-camera JPEG, and `field/meta.py` reads it. It correlates r ≈ 0.99 with the dot strip, which sits 55–67 mm nearer (consistent with F19).
  - It lags the image by 2.5 stills (~83 ms at 30 fps). The FocusDistanceLower/Upper bracket lags by 2.0. The same in every batch, CR3 = JPEG.
  - For frame-to-frame zig-zags, use an integer lag of 2: interpolating to 2.5 averages two stills and cancels the alternation.
- **F28 ✔ (cross-session). In-camera M JPEGs (6000×4000 Fine) are good enough for these tests.**
  - All AF maker notes are present and every still decoded. Strip ok 96.3%, perched focus SD 2.2–2.5 mm, AF box scaling correct.
  - Files are 6.9 MB vs ~25 MB for a CR3.
  - Not checked on the same shot as RAW + JPEG.
- **F29 ✔. Real-life CR3s: `af_field.py` works on box and lens data. Its sharpness score only works within a burst.**
  - Speed: 65–85 files/s at `-j16`, about 3× `af_bird.py`, by decoding only the area around the AF box on the CPU. The iGPU (VA-API JPEG) is slower than one CPU thread, and OpenCL/ROCm aren't usable here.
  - Blind on 31,286 screen stills:
    - in vs out of focus AUC 0.93 (0.97 within a takeoff), with the monitor pixel grid removed as well;
    - head/body box 97.7% right;
    - frozen box recall 0.78, precision 0.39–0.64.
  - The ring (focus on the background) and motion-blur flags can't be validated on a flat screen.
  - The Drive set (541 files, 2–16 Sep) is culled keepers: 452 single frames, 8 bursts of ≥ 3. Settings go with subject and lens (Case Auto on people with the 70-200; TS ±1 / A/D +2 on birds with the 100-500), so it can't compare settings.
    - The absolute sharpness score across unrelated frames agreed with a blind eye check at chance. Picture style, f/12–16 diffraction and noise reduction dominate it.
    - Real verdicts need unculled bursts, from pre-capture to where AF loses the bird.

## Recommendations

1. **Tracking sensitivity: no preference from the screen tests** (revised 2026-09-24).
   - The interleaved retest (F25) found TS −2 and +2 equal at twigs, with no launch cost at TS −2. The earlier "lean to low TS" rested on F13, which didn't replicate.
   - TS's documented job, ignoring an obstacle at a *different distance* (a branch in front pulling focus), is untested. If focus jumps to foreground branches in the field, lowering TS is Canon's remedy, but that's unverified here.
2. **Accel/decel tracking: 0 to +2; avoid −2 for birds that jink.** This is a cheap hedge, not a demonstrated effect.
   - Sharpness on ordinary erratic flight is equivalent at −2 and +2 (F23).
   - After sharp reversals in depth, −2 lagged more in every batch (F24, a lead).
   - No screen metric showed a cost for +2. Its documented cost, instability with obstacles at other distances, is also something the screen can't draw.
3. **Case Auto Standard is a reasonable default for clean takeoffs:** no worse than the presets tested, not shown better. It wasn't tested with twigs.
4. **Expect the camera to lose a fast launch within about 150 ms, and a slow one within about 300+ ms, whatever the Servo settings.**
   - The miss is a fixed lag of about 50 ms times how fast the bird's distance changes.
   - More depth of field directly buys margin: a smaller aperture or more distance.
   - A camera that keeps a head box keeps focus better. Anything that helps it see the head (clear view, bird large in the frame) helps.
5. **"Erratic" TS +1 / A/D +2 in the field is probably something the screen can't reproduce,** such as backgrounds or branches at other distances pulling focus. Nothing erratic was measured. If it happens, lowering TS is worth trying, with recommendation 1's caveat.
6. **Some focus dither in flight is normal at every setting** (F26): the lens steps back and forth by a few to ~15 mm while the box flickers between head and body. It isn't caused by the scene's moiré, and no Servo setting changed it. Whether eye detection or the subject setting changes the flicker is untested.

## Limits

- **Depth range:** on the screen, the bird moves tens of millimetres, not metres.
- **Obstacles at the same distance:** every obstacle is at nearly the same distance as the bird, so twigs can take the box but can't pull focus to a different distance.
- **Noise:** with 11–41 takeoffs per series, differences in in-focus share have 95% intervals of ±15–30 points, and loss-time differences ±30 ms (flat) to ±60–100 ms (turned monitor).
- **Few differences survive:** after correcting for the about 25 contrasts tested, only the direction effect (F4) and the batch 7 TS twig trend (F13) survived. F13 then failed its interleaved retest (F25), so as of 2026-09-24 no setting contrast is established. The one open setting lead is F24.
- **Culled field keepers can't compare settings** (F29). Only full bursts can.
- **Takeoff mix:** it dominates every in-focus measure, so small series must be compared balanced by takeoff type.
- **Sessions:** contrasts between series come from consecutive blocks or different sessions (turn −25° to −38°, f/1.4 vs f/1.6).

## Tests that would firm this up (monitor, camera and simulator only)

Revised 2026-09-24. The old item 1 (interleaved TS twig replication) was done as batch 15 (F25). Shoot M JPEG (F28), and switch settings with custom modes C1/C2, never on a fixed per-block schedule longer than 2 flights.

1. **Real obstacle at another distance, TS −2 vs +2.**
   - Setup: a leafy twig or dowel on a clamp 20–30 cm in front of the monitor, clear of the markers, strip and barcode. `bird-sim.html?seq=1&flip=1&twigs=0` (slow takeoffs, baseline hold ~88%).
   - Procedure: C1 = TS −2, C2 = TS +2, alternating every flight. 10-flight pilot first, then about 60 flights per TS over 2 sessions with the starting setting counterbalanced. About 9 minutes per session.
   - Pre-declared primary: focus pulled to the obstacle, i.e. the lens distance (F27) nearer than the bird by more than 3 DOF from the crossing to +150 ms.
   - *Decides:* the case TS is designed for.
2. **A/D on sharp reversals** (F24).
   - Setup: a zigzag at dart speed with ~6 waypoints, near-side turns kept clear of the strip's near end; the page needs a `test=rev` preset.
   - Procedure: C1 = A/D −2, C2 = A/D +2, alternating every flight (one flight type, so no confound), about 80 flights.
   - Primary: post-reversal lag 100–400 ms from the lens distance, paired over consecutive flights.
   - *Decides:* F24.
3. **Perched moiré / hunting check.**
   - Setup: `bird-sim2.html?mode=hold&holds=5&fidget=0`, alternating `flip=0/1`. Hold the shutter about 4 s per hold, 10 holds per side.
   - Pre-declared: ≥ 0.1 lens reversals/s = a moiré link, ≤ 0.03/s = none.
   - *Decides:* the viewfinder impression that moiré or glare makes AF wobble (F26 covers only ~0.2 s perched windows).
4. **AF hold / "saturation"** (never shot): `bird-sim2.html?mode=hold&holds=4,30&flip=1`, 16 takeoffs at the field setting.
   - *Decides:* whether a long pre-capture wait on a fidgeting bird hurts the takeoff.
5. **Eye detection Auto vs Off**, blocks of 5, about 40 takeoffs per arm (exploratory).
   - *Decides:* whether the head/body flicker and its dither (F26) can be controlled.
6. **Field:** unculled full bursts of real takeoffs (pre-capture through loss) at two settings, analysed with `af_field.py`.
   - *Decides:* whether the within-burst sharpness score, and the background and motion flags, work on real scenes.
7. **Birds in clutter, from the park results and the Canon guide review (`CANON-AF-GUIDE-NOTES.md`):**
   - Case Special vs Case Manual TS −2 / A/D +2;
   - padlock (tracking-off) Expand AF vs whole-area tracking + detection.
   - Metric: lens excursions away from a perched bird with the box on it, plus blind sharpness.