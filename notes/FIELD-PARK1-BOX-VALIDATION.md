# Validation of FIELD-PARK1-BOX.md (park field test 1, subject detection and AF box)

**Status:** written 2026-09-25 by an adversarial validator. It covers every headline claim of `FIELD-PARK1-BOX.md` §11 (F-B1…F-B7, L-B1…L-B6) and guide checks a–c.

**How:**
- Every number was re-derived with my own code. It reads `field/park1/frames.csv`, the blind keys and the stage-1 main-rater files directly, and imports nothing from `box/bx_*.py`.
- The analyst's scripts were only read, to find definitions and to diff results. No analyst file, `af_*.py`, `field/*.py`, `park_blind/`, `park_blind2/` or `park/phaseB/` was written to.
- Scripts and outputs: `$MAGPIE_RAWS/park1-work/val-box/`, copied to `analysis-scripts/val-park1-box/` (without `keyed/`, see §8).

## 0. Verdicts in brief

| Claim | Verdict | One-line reason |
|---|---|---|
| F-B1 detection of perched birds (95 % / 99 %, 260/269 at frame 0) | **CONFIRMED** | Reproduced exactly. The S4 "points on leaves" sub-claim was not re-rated |
| F-B2 square box on eye/head in ~70 % | **CONFIRMED** | Blind second rating agrees 16/16 on eye-or-head vs not. The S2 jump census was not re-rated |
| F-B3 KM S(3) 0.58, S(5) 0.46, S(10) 0.29, S(14) 0.25; flights median frame 3; hops 52 % never lost | **CONFIRMED** (CIs added) | Reproduced to 2 decimals. "Fails sooner than the screen" is **WEAKENED** (different loss rule and origin) |
| F-B4 loss modes (perch 33 %, clutter 20 %, trail 11 %), "not a jump", "not a pixel freeze", rare recovery | **WEAKENED** | Perch share is robust. The clutter vs trail split is rater-dependent (κ 0.45 overall). "Not a jump" holds (2–4/57). "Not a freeze" holds literally, but the post-loss box is *more* static than a box on a perched bird |
| F-B5 takeoff type is the only driver surviving multiplicity | **CONFIRMED** | Within-run permutation p 0.00015 |
| F-B6 lens > 1 DOF from the perch distance: 42 % with the box off vs 13 % on | **CONFIRMED** | Holds in every time-since-takeoff bin and within takeoffs. "The lens follows the box" is an inference |
| F-B7 flicker 1.7 /s perched, 4.1 /s in flight, "same behaviour as the screen" | **REFUTED as stated** | 4.1 /s is an artefact of af_field's 2 % squareness tolerance; the exact-square rule gives 2.84 /s. In the same takeoffs perched = flight (2.90 vs 2.84 /s) |
| L-B1 TS −2 keeps the box better (−0.18, p 0.082), carried by run 4, "not supported" | **CONFIRMED** (as a non-finding) | Reproduced and agrees with §8.5. "Zero without run 4" is partly a crow-composition effect, so read it as *untestable*, not as zero |
| L-B2 dense clutter lowers square share and retention | **WEAKENED** | The takeoff coefficient depends on the reference category: vs "some" −0.25, vs "clear" −0.11 [−0.36, +0.13] |
| L-B3 larger bird → more head boxes (5/5 species) | **WEAKENED** (still a lead) | Blue tit r ≈ 0.00; the sign pattern is 5/6 |
| L-B4 perched phase of takeoff bursts: fewer squares, more flicker | **CONFIRMED** (lead) | −20 points and +1.2 /s within runs, exact-square rule |
| L-B5 body box → lens > 1 DOF more often | **CONFIRMED** (lead, smaller) | +5.2 points [+0.6, +11.4] |
| L-B6 jay: WAT off + Flexible Zone held the near branch | **CONFIRMED** (one burst) | Metadata and my own 1:1 crop agree |
| Guide (a) Spot vs FZ1, dark birds 0/27 and 0/34 | **CONFIRMED**, uninformative by design | Frame 0 is pre-capture; area ≡ distance |
| Guide (b) nearest-subject reading of the jay | **CONFIRMED** (one burst) | |
| Guide (c) SubjectSwitching constant "On Subject" | **CONFIRMED** | 7,389/7,389; exiftool's Canon.pm maps 0/1/2 = Initial / On Subject / Switch |

**Blind second ratings:**

| Set | Agreement | κ | Note |
|---|---|---|---|
| S3 loss class, 29 of 58 panels | 62 % (18/29) | 0.45 | Perch vs moved off the spot: 76 %, κ 0.53. Class 3 frames later: 81 %, κ 0.75 |
| S1 square-box position, 16 of 40 panels | 15/16 | 0.91 | Eye-or-head vs not: 16/16 |
| `box_on_bird`, 113 frames of 8 takeoffs | 98 % (109/111) | 0.96 | The two disagreements are both "touching" frames |

## 1. What reproduces and what doesn't

**Reproduced exactly** (my code; the commands are in §8):
- **Sets:** 238 rated bursts (129 no takeoff / 101 takeoff / 8 unclear). Takeoffs: 53 fly, 45 hop, 3 unclear; 10 airborne at frame 0.
- **`af_on_bird_pre`:** yes 85, na 10, no 5, unclear 1.
- **The fate sample:** 85 takeoffs, 15 runs, 1,178 frames in t0…t0+14, of which 1,158 carry a call.
- **Box-on-bird curve by frame:** 0.94, 0.85, 0.75, 0.58, 0.55, 0.50 … 0.42.
- **KM, all takeoffs:** S(0…14) = 0.94 / 0.86 / 0.72 / 0.58 / 0.51 / 0.46 / 0.41 / 0.35 (S8) / 0.29 (S10) / 0.27 / 0.25.
- **KM by type:** flights S3 0.47, S10 0.07, S14 0.02; hops S3 0.70, S14 0.52.
- **Never lost:** 22 takeoffs (1 flight, 21 hops).
- **Per-takeoff share:** mean 0.506, median 0.40; 22 takeoffs at 1.0 and 27 at ≤ 0.2.
- **Fly / hop share:** 0.35 / 0.68.
- **Sensitivities:** 0.51 / S14 0.25 with the unclear takeoffs added; 0.48 / 0.24 without the `af_on_bird_pre` rule.
- **Recovery:** 12 of 63 lost takeoffs have a later on-bird frame.
- **Jumps at first loss:** 2 of 58 first-loss frames are reached by a jump. The box size ratio at the loss frame is 1.00 [0.98, 1.00].
- **Box movement:** it moved > 0.5 box from its t0−1 spot in 69 of 85 takeoffs, and already at t0 in 29.
- **af_field `frozen` vs the rater:** TP 110, FP 27, FN 340, so precision 0.80 and recall 0.24.
- **Lens > 1 DOF from the perch distance:** 13.2 % with the box on the bird, 42.0 % with it off.
- **Detection:** a subject box in 0.952 [0.91, 0.99] of no-takeoff frames and 0.992 [0.96, 1.00] of pre-takeoff frames, and in the first saved frame of 260 of 269 bursts.
- **The rater's "none"** is metadata "multi" in 111 of 111 frames.
- **TS endpoint:** 35 vs 24 takeoffs, 0.595 vs 0.416, −0.179. Run-level exact p is 0.421 (takeoff-weighted) and 0.527 (run means). Leave-one-run-out gives −0.14 to −0.29, and +0.056 without run 4. Bare lens only: +0.011.
- **Fly coefficient in the OLS:** −0.29.

**Do not reproduce, or reproduce only under a questionable definition:**

| Report number | Validator | Why |
|---|---|---|
| In-flight flicker with the box on the bird: 4.1 /s (§3.1, F-B7) | **2.84 /s** (47 flips / 497 pairs, the analyst's own pair set) | af_field calls any box with \|w − h\| ≤ 2 % of its size "head". Canon's head box is exactly square: 2,829 frames, median 192 px. The 207 near-square boxes are large body boxes (median 738 px, min 390). The 2 % rule gives 4.10 /s on the same pairs, so it is the whole difference |
| Pre-t0 flicker 3.1–3.3 /s | 2.90 /s (t0−8…t0−1, same pairs); 2.70 /s over all j < t0 | Same rule |
| Square share in t0…t0+14: 27 %; after t0+14: 32 % (§3 table) | **20 % / 20 %** (burst means) | Same rule. Perched values barely move: 0.66 vs 0.68 no-takeoff, 0.40 vs 0.43 pre-t0 |
| "On the bird at t0+14: 6 of 63" (§4, F-B4) | 6 of the **36** lost takeoffs that have a t0+14 call | 6 of 63 is the count "on the bird at the last called frame", not at t0+14 |
| Takeoff OLS, dense clutter −0.27, p 0.04 (§5, L-B2) | −0.25 vs "some"; **−0.11 [−0.36, +0.13] vs "clear"** | The analyst's reference level is "some". After adjustment "clear" is below "some" (−0.14), so the clutter effect is not monotone |
| L-B3 within-species sign pattern 5/5 | 5/6 (blue tit r −0.00 with the exact rule, +0.02 with 2 %) | The size proxy is focal length / distance, independent of the species-length table. The sign test is fragile |
| L-B5 +6.9 points [+0.1, +15.7] | +5.2 [+0.6, +11.4] | Same sign; slightly different pairing |
| Monte Carlo noise: p 0.082 (my 0.087, §8.5 0.081); CI edges ±0.01; 55 vs 54 in-flight jump pairs; 42 vs 41 on → on | | Not material |

## 2. Blind second ratings

### 2.1 Rules (pre-declared in `val-box/PLAN.md` before any panel was opened)

- **S3:** 29 of the 58 panels. S1: 16 of the 40 square-box panels.
  - Draw with `numpy.random.default_rng(5150924)` over panel IDs sorted alphabetically (`val_sample.py`).
  - I used the analyst's own panels, cut out of the sheets by position (`val_cut.py`). The stimulus is therefore identical, and any disagreement is a rater difference.
  - Label sets are those of `box/eye/PLAN.md`.
  - My label files were written and hashed (`labels_val.sha256`) before `labels_S*.csv` was opened.
  - I did not read the `fate` column of `key_S3.csv`.
- **A perch / trail tie-break had to be added after 6 panels,** before any analyst label was seen (`PLAN.md` addendum):
  - trail needs the box to have moved ≥ ~0.3 box in the flight direction, with the bird touching it or within ~0.5 box;
  - a box that is essentially unmoved is "perch" even if a tail still touches it.
  - One panel (LBVE) used an extra 4,000 px raw view.
- **`box_on_bird`** (addendum 2, written before any stage-1 sheet was opened):
  - 8 takeoffs drawn with `default_rng(5150925)`;
  - every frame t0…t0+14 rated from the stage-1 sequence and per-frame sheets (read only), using the stage-1 rule;
  - I knew t0 but no per-frame call.

### 2.2 Results (`agree.txt`, `v_bob_agree.txt`)

**S3, class at the first-loss frame (n 29):**
- Exact agreement 18/29 = 62 % [44, 77], κ 0.45 [0.21, 0.68].
- Lenient agreement (the analyst's label equals my first or second choice): 24/29.
- Perch vs moved off the spot (clutter + trail + background) vs other: 22/29 = 76 %, κ 0.53.
- Class 3 frames later: 22/27 = 81 %, κ 0.75.
- By my confidence: "sure" panels agree 10/11, "borderline" panels 8/18.

**Marginals on the same 29 panels:**

| | Perch | Near clutter | Trail | Background | Unclear |
|---|---|---|---|---|---|
| Analyst | 13 | 8 | 6 | 1 | 1 |
| Validator | 13 | 4 | 10 | 2 | 0 |

- The perch share is identical at the margin, and 10 of the 13 perch panels are the same ones.
- The clutter/trail split is not reproducible: among the 12 panels we both call "moved off", we agree on clutter vs trail in 8.
- Four of the analyst's `near_clutter` panels are my `trail`. The analyst's notes say "not touching", while my rule counts a bird within half a box. The boundary is definitional, as the analyst's own §1 note anticipated.
- **A plain metadata rule reproduces the perch / not-perch split in 48 of 58 (83 %):** box centre > 0.5 × the larger of the t0−1 and loss-frame boxes from the t0−1 box. That is better than the two raters agree with each other.

**S1, square-box position (n 16):**
- 15/16, κ 0.91, once the analyst's `part_body` is read as `body`. The analyst used the body-box word for square boxes on body parts.
- The only real difference is DEJH, a woodpecker eye behind needles: eye (me) vs head (analyst).
- Eye-or-head vs not: 16/16.
- 3 of the 40 S1 "square" panels are near-square body boxes (the 2 % rule). With exact squares only, eye-or-head is 27/37 = 73 %.

**`box_on_bird` (113 frames, 8 takeoffs):**
- yes vs no/none 109/111 = 98 %, κ 0.96.
- Per-takeoff share difference: mean 0.02, max 0.07.
- Both disagreements are frames where a claw or wing tip touches the box edge. I said yes, the rater said no.
- **The main endpoint is reliable.** This closes the report's open issue 2 at κ 0.96 on 4× the calibration sample.

## 3. Claim by claim

### F-B1: the camera finds perched birds. **CONFIRMED**

- `v_detect.py`: subject box in 0.952 [0.91, 0.99] of no-takeoff frames and 0.992 [0.96, 1.00] of pre-t0 frames (two-stage run-cluster bootstrap); in the first saved frame of 260 of 269 WAT-on bursts.
- My burst split of all 7,389 frames (gap > 1 s) gives 294 bursts, 25 WAT-off and 0 mixed, as in phase A.
- **Caveat:** no-takeoff and takeoff bursts are different scenes (wagtails and crows on grass vs tits in foliage), so the 95 % vs 99 % difference says nothing.
- The S4 claim ("in-focus points on leaves next to the bird in 50 %") was not re-rated.

### F-B2: the square box is on the eye or head in ~70 %. **CONFIRMED**

- Blind re-rating: 16/16 on eye-or-head vs not, 15/16 on the 4-way class (§2.2).
- Exact squares only: 73 % (27/37).
- **Scope:** one frame per burst, drawn from this session's mix of wagtails, crows, tits and woodpeckers.
- **The 97.7 % screen figure is a different quantity:** it is "square vs relative box size", not "on the eye". The report words this correctly.
- The perched-jump census (S2, 91 % same bird) was not re-rated.

### F-B3: after takeoff the box leaves the bird fast. **CONFIRMED** (numbers); **WEAKENED** ("sooner than the screen")

`v_fate.py` and `v_km_sens.py` reproduce the whole KM table. The report gives no intervals; run-cluster bootstrap CIs (3,000 reps):

| | S(3) | S(5) | S(10) | S(14) | Median first-loss frame |
|---|---|---|---|---|---|
| All (85) | 0.58 [0.46, 0.73] | 0.46 [0.33, 0.63] | 0.29 [0.18, 0.44] | 0.25 [0.14, 0.41] | 5 [3, 9] |
| Flights (43) | 0.47 [0.33, 0.64] | 0.33 [0.19, 0.48] | 0.07 [0.00, 0.14] | 0.02 [0.00, 0.08] | 3 [3, 4] |
| Hops (40) | 0.70 [0.55, 0.93] | 0.62 [0.45, 0.90] | 0.55 [0.34, 0.83] | 0.52 [0.33, 0.79] | not reached |

**t0 uncertainty** (the rater's t0 is ±1 frame in calibration):
- Shifting the origin by −1 or +1 frame moves the flight median to frame 4 or 2 (133 or 67 ms).
- S(3) for all takeoffs moves to 0.72 or 0.51.
- The ms figures are ±33 ms.

**The frame clock is uniform:** the median frame interval in the window is 30 ms, 98.7 % of intervals are ≤ 45 ms, and only 5 takeoffs contain a > 70 ms re-press gap.

**Censoring:** never-lost takeoffs have ≥ 9 called frames (median 15), so early censoring doesn't carry the hop result.

**"Field flights lose the box sooner than the screen's fast takeoffs (157–184 ms)" is not like for like:**
- The field loss is the rater's "no overlap at all", which is lenient. The screen loss is `af_overlap` < 0.25, which is stricter.
- The field origin is "visibly off the perch", later than the screen's barcode takeoff.
- The two differences push in opposite directions. The lenient loss rule makes field losses look *later*, and the late origin makes them look *earlier* (by up to ~1 frame).
- The field's ~100 ms [67–133] vs the screen's 157–184 ms is therefore directionally plausible, but the margin is 1–2 frames and not established.
- The birds also move far more pixels per frame than the screen bird does.

### F-B4: how the box loses the bird. **WEAKENED**

**The loss-mode shares:**
- **Robust:** the share where the box stays at the perch spot. Two raters give 13/29 each, and the metadata rule gives 30/58 at the spot vs the analyst's 28/58 perch.
- **Not robust:** "clutter 20 % [9, 32]" vs "trail 11 % [3, 21]". On the same panels the split was 8 : 6 for the analyst and 4 : 10 for me.
- **Report instead:**
  - the box stays at the perch spot in about a third of takeoffs (28/85), which is half of the losses with a box;
  - in another third (29/85) it moves off the spot onto adjacent texture, just behind the bird, or to the background, and those can't be told apart reliably.
- **The lens-by-class numbers move with the rater** (`v_focus.txt`):
  - with the analyst's labels, the clutter class has a lens median of +1.26 DOF and 78 % of frames behind;
  - with mine, clutter is +0.55 and trail is +1.16.
  - The pooled "moved off" lens figure is stable: > 1 DOF in 55–63 % of frames.

**"Not a jump" (2 of 58 first losses): CONFIRMED for frame-to-frame jumps** (`v_jumps.py`).
- It doesn't mean the box stays put. At the loss frame the box centre is > 0.5 × the larger box from its t0−1 spot in 28 of 58 takeoffs.
- Median displacement by eye class: perch 0.18 box sizes, clutter 1.02, trail 1.33.
- So "the bird leaves a box that doesn't follow" describes the perch half only. In the other half the box drifts after the bird for a few frames and then stops.
- **The jump rule is loose when the box changes size.** Three of my re-rated panels looked like jumps (LBVE, REMQ, UCVS):
  - in REMQ a 256 px box lands 674 px away, on an eye-like leaf-miner spot, and the sum-of-sizes threshold is 729 px, so the rule misses it;
  - LBVE and UCVS moved over several frames.
  - With a threshold of "more than the smaller of the two boxes", 4 of 57 first losses are jumps instead of 2.
  - "Rarely a jump" survives: ≤ 7 %.

**"Not a pixel freeze": literally CONFIRMED, the interpretation WEAKENED.**
- After a loss, 36 % of off-bird single-box frames are pixel-identical to the previous frame (27 % in the perch class). On a perched bird the figure is 17 %.
- **The post-loss box is *more* static than a box on a perched bird:**
  - median step 13 px vs 20 px;
  - 44 % of steps ≤ 4 px vs 22 %;
  - median step 0.012 vs 0.031 box sizes.
- "The camera keeps re-positioning the box on the perch or foliage" is therefore not shown. A stuck box plus hand-held jitter at 500–700 mm (in image coordinates) fits equally well.
- The screen-vs-field difference in identical coordinates may simply be tripod vs hand-held.

**Recovery is rare: CONFIRMED** (12/63 later on-bird). The t0+14 denominator is 36, not 63 (§1).

### F-B5: takeoff type dominates. **CONFIRMED**

- `v_drivers.py`: fly − hop = −0.33 pooled and −0.28 within runs (11 runs hold both types). The within-run permutation gives p 0.00015, which survives the report's Bonferroni 0.0007.
- OLS fly −0.29 [−0.46, −0.15] with run-cluster bootstrap.
- **Caveat on the definition:** "hop" means "lands again within the burst" (`RATING-INSTRUCTIONS.md`). Hops are therefore short displacements by construction, and the result is close to "birds that move less keep the box".
- It is still the field analogue of F6 and the only driver that survives.

### F-B6: box off the bird → lens off the perch distance. **CONFIRMED**

- `v_focus.py`: > 1 DOF from the perch distance in 13.2 % [6, 20] of box-on frames and 42.0 % [28, 62] of box-off single-box frames. Median |Δ| is 0.31 vs 0.77 DOF.
- **Time since takeoff is not the explanation.** The off > on gap holds in every window:

  | Frames after t0 | Off | On |
  |---|---|---|
  | 0–2 | 0.21 | 0.01 |
  | 3–5 | 0.33 | 0.19 |
  | 6–9 | 0.47 | 0.24 |
  | 10–14 | 0.49 | 0.17 |

  Within the 26 takeoffs that have both states, the difference is +23 points.
- **Caveats:**
  - The metric is lens movement relative to the perch distance, not focus error. With the box on the bird, deviation is expected when the bird changes depth.
  - "The lens follows the box" is an inference: the depth of what the box covers is not measured.

### F-B7: head ↔ body flicker. **REFUTED as stated**

`v_flicker_rule.py`, `v_detect.py`, `v_square_share.py`, `v_screen_flicker.py`:
- **Canon's head box is exactly square in this data.**
  - 2,829 single-box frames have w = h, median 192 px.
  - The aspect-ratio distribution above 0 is continuous: 45 frames within 0.5 %, 31 at 0.5–1 %, 131 at 1–2 %, 94 at 2–3 %.
  - The 207 near-square (≤ 2 %) non-exact boxes are large, median 738 px, i.e. body boxes.
- **af_field's 2 % tolerance** (`field/burst.py` line 128) counts them as head boxes. A body box whose aspect crosses 2 % then registers as a head ↔ body flip.
- **The effect is concentrated in flight:**

  | Takeoffs, analyst's pair set | Pairs | Exact-square rule | 2 % rule |
  |---|---|---|---|
  | Flight, box on the bird (t0+1…t0+14) | 497 | 2.84 /s | 4.10 /s |
  | Perched, t0−8…t0−1 | 517 | 2.90 /s | 3.25 /s |

- No-takeoff perched flicker is unaffected: 1.76 vs 1.71 /s.
- **On the screen the rule barely matters** (5.7–9.0 /s exact vs 5.7–8.3 /s at 2 %, batches 10–15), because screen body boxes are rarely near-square.
- **So:**
  - in the same takeoffs, flicker in flight is **not** higher than perched: 2.84 vs 2.90 /s;
  - the analyst's own §3 within-burst post − pre contrast (+0.10 /s [−1.20, +1.37]) already showed that;
  - "more flicker in flight than perched" rests on comparing flight with *no-takeoff* bursts (1.7 /s), which are different scenes;
  - field in-flight flicker is about 1/3 to 1/2 of the screen's, not "somewhat slower".
- The perched figure of 1.7 /s stands.

### L-B1: TS −2 keeps the box better, carried by run 4. **CONFIRMED as "not supported"**

`v_ts.py`, `v_ts_extra.py`:
- The pre-declared numbers reproduce: 0.595 vs 0.416, −0.179, permutation p 0.087 (Monte Carlo; the report says 0.082).
- Run-level exact p: 0.421 with takeoff weights, 0.527 with each run weighing 1.
- Leave-one-run-out, 1.4× vs bare lens (−0.41 vs +0.01), time-block (p 0.099) and extender (p 0.143) strata all reproduce.

**Three additions:**
1. **TS ≡ species ≡ extender.**
   - Great tits are 10 of the 24 TS +2 takeoffs (all run 4) against 2 of 35 at TS −2.
   - The 1.4× is on 13 of 24 vs 5 of 35 (runs 5 and 19).
   - Without run 4, half of the 10 TS +2 takeoffs are crows (runs 13 and 18; run 18 at ~64 m has a share of 0.98).
   - Among small birds only, TS +2 without run 4 is a single run (run 9, n 5): 0.41 vs 0.50 at TS −2, −0.09. Among crows: −0.02.
   - So "zero without run 4" is partly composition. The honest reading is *untestable in this data*, not "zero".
2. **A forking path:**
   - A permutation stratified by takeoff type (post hoc, takeoff-level) gives −0.197, p 0.044.
   - Stratified by stage-1 rater: p 0.085.
   - Neither is pre-declared, and the takeoff-level unit ignores the runs (ICC 0.39 per §8.5), so neither changes the verdict. It is listed so that nobody rediscovers it as a result.
3. **The within-species contrasts are across runs too:**
   - blue tit −0.23 (runs 5, 7, 11 vs 4, 9);
   - crow −0.02.

### L-B2: dense clutter. **WEAKENED**

- The takeoff OLS depends on coding (`v_drivers.py`):
  - dense vs "some" −0.25 [−0.42, −0.07];
  - dense vs rest −0.22;
  - **dense vs "clear" −0.11 [−0.36, +0.13]**;
  - clear vs some −0.14.
- The univariate gradient (clear 0.75 > some 0.51 > dense 0.30) is not monotone once fly, tone and distance are adjusted for.
- The perched half (square share −0.25, p 0.047) was not re-derived under alternative coding. It is one of ~70 tests.
- Keep it as a weak lead at most.

### L-B3: larger bird → more head boxes. **WEAKENED, still a lead**

- `v_leads.py` uses r(log(focal length / distance), square share) within species, which needs no species-length table.

  | Species | r |
  |---|---|
  | Hooded crow | +0.53 |
  | White wagtail | +0.33 |
  | Great tit | +0.25 |
  | Tree sparrow | +0.24 |
  | Woodpecker | +0.21 |
  | Blue tit | −0.00 |

- The 2 % rule changes each r by ≤ 0.03. The report's 5/5 sign test is fragile: blue tit is about zero, and the crow and wagtail correlations carry the lead.

### L-B4: perched phase of takeoff bursts. **CONFIRMED (lead)**

- Within the 15 runs holding both kinds, with the exact-square rule: square share −0.20 and flicker +1.17 /s (2 % rule: −0.21, +1.27).

### L-B5: body box → lens off more often. **CONFIRMED (lead, smaller)**

- +5.2 points [+0.6, +11.4] over 89 bursts with the exact-square rule; +5.7 with the 2 % rule.

### L-B6 and guide checks

- **(b) Jay B190** (`v_guide.py`, `val-box/panels/jay_R52_1176_val.jpg`):
  - body box at x 3800–4468; pixel-identical from R52_1175; af_field `frozen` from R52_1177;
  - lens at lag 2 between 24.0 and 25.6 m over R52_1170–1180;
  - my own 1:1 crop of R52_1176 shows the jay blurred and two sharp mossy branches in front, one touching the box's top-left corner.
  - **CONFIRMED, one burst.** The report's caveat (zone vs box can't be told apart) stands.
- **(a) Spot vs FZ1:**
  - no subject box at frame 0 in 0 of 27 dark Spot bursts and 0 of 34 dark FZ1 bursts (light birds: 4/87 and 2/56).
  - **CONFIRMED**, but the test can't see acquisition time: frame 0 is pre-capture, and Spot's dark bursts were the far crows.
- **(c) SubjectSwitching:** "On Subject" in 7,389 of 7,389 files, and exiftool's `Canon.pm` maps 0/1/2 = Initial Priority / On Subject / Switch Subject. **CONFIRMED.**

## 4. New confounds and metric issues

1. **af_field's 2 % squareness tolerance** misclassifies near-square body boxes as head boxes: 207 frames, 3.4 % of single boxes and 7 % of af_field "head" frames.
   - It inflates in-flight flicker by ~45 % and the post-takeoff square share by 7–12 points.
   - It changes the F-B7 conclusion.
   - The screen validation (97.7 %) never exposed it, because screen body boxes are rarely near-square.
   - **Recommendation for the tool owner, not applied:** treat Canon's head box as |w − h| ≤ 1 px, or carry both flags.
2. **Between-scene comparisons presented as phase effects.** "Flight > perched" flicker (F-B7) compares takeoff bursts with no-takeoff bursts. Within the same bursts the difference vanishes.
3. **The loss-mode class boundary (clutter vs trail) is rater-dependent.** Any per-class downstream number inherits the noise: lens by class, TS by class ("clutter destination 17 % vs 25 %").
4. **The post-loss box is quasi-stationary** (§3 F-B4), so "not a freeze" is not a mechanism. Hand-held camera motion is an untested alternative.
5. **The loss definition is lenient** ("any overlap"), and the origin is "visibly off the perch". Screen comparisons of loss times are not like for like.
6. **Composition behind the TS contrast:** species and extender are tied to runs. "Zero without run 4" swaps a great-tit run for a crow-heavy remainder.
7. **Coding choices in the multivariable model** (clutter reference level) change a p 0.04 lead into p 0.31.
8. **KM points were given without CIs,** so the intervals are added here. The t0 ±1 sensitivity moves the flight median by ±1 frame.
9. **Checked and found clean:**
   - `box_on_bird` reliability (κ 0.96, §2);
   - the frame-index ↔ file mapping (all 1,178 window frames joined one-to-one);
   - unclear frames dropped consistently;
   - censoring not informative for the hop result;
   - frame clock uniform;
   - the "first two takeoffs" rule (B1 dropped, B2 already out at t0 = 0; dropping B1 + B3 instead gives −0.167, p 0.10);
   - rater balance by TS arm (R1 12/10, R2 13/9, R3 10/5);
   - rater stratum p 0.085.

## 5. The TS box endpoint vs FIELD-PARK1-ANALYSIS §8.5

§8 appeared while this validation ran. **§8.5 agrees with the box report and with me** on the declared test: 35 vs 24 takeoffs, 0.595 vs 0.416, −0.179 [−0.372, +0.018], p 0.081.

Two apparent differences are choices of statistic, not errors:

| Item | Box report | §8.5 | Explanation |
|---|---|---|---|
| Run-level exact p | 0.42 ("run means 0.53") | 0.527 | Both are exact over the same 330 splits. 0.42 keeps takeoff weights (difference −0.179); 0.527 gives each run weight 1 (difference −0.128). I reproduce both |
| Time-block stratum | p 0.10 | −0.109, p 0.374 | The box report permutes TS within blocks but tests the pooled difference (−0.18). §8.5 tests a block-weighted within-block difference (−0.11) |

- Both documents' bare-lens (+0.011) and 1.4× numbers match.

## 6. What AF-FINDINGS may say

Proposed wording. §8.11's F30 already covers TS, so this is a separate entry and nothing is applied here:

> - **F31 ✔ (field, one session, descriptive). In a real park the AF box, not the lens, is what fails at takeoff** (`FIELD-PARK1-BOX.md`, validated in `FIELD-PARK1-BOX-VALIDATION.md`).
>   - Perched birds: a subject box in 95–99 % of frames. The square box is on the eye or head in ~70 % of perched frames (a blind second rater agreed 16/16), so "square = eye found" is optimistic in the field.
>   - Box still on the bird after takeoff (Kaplan–Meier, 85 takeoffs, 15 runs): S(3) 0.58 [0.46, 0.73], S(10) 0.29 [0.18, 0.44]. Flights: median first loss at frame 3 (≈ 100 ms, ±1 frame for t0), 93 % lost by 330 ms. Hops: about half never lose it.
>   - Takeoff type is the only robust driver (within runs p < 0.001), as on the screen (F6).
>   - Loss is rarely a frame-to-frame jump (2–4 of 57). In about a third of takeoffs (half of the losses) the box stays at the perch spot. Otherwise it drifts after the bird for a few frames onto adjacent texture; whether that is "clutter" or "trailing" is rater-dependent. Recovery is rare (12/63).
>   - With the box off the bird, the lens is > 1 DOF from the perch distance in 42 % of frames, against 13 % with it on, at every time since takeoff.
>   - Head ↔ body flicker: 1.7 /s perched and ~2.9 /s in takeoff bursts, in flight or not. That is about half the screen's in-flight rate (F26), and field flight shows no increase over the same birds perched.

- **F29:** add a limit. af_field's head/body rule (square within 2 %) counts near-square body boxes as head boxes on real birds (7 % of "head" frames). Use exact squares for Canon's head box.
- **Not for AF-FINDINGS as findings:** dense clutter, bird size, body-box focus (leads), Spot vs FZ1 acquisition (untestable in these files), and anything by TS or A/D (F30).

## 7. The single most informative next test

**A strictly interleaved TS −2 vs TS +2 (A/D +2) takeoff session:**
- bare RF100-500 only;
- one scene type: a busy feeder or bush with small passerines at ~8–15 m;
- C1 ↔ C2 flipped after *every* takeoff; electronic shutter, H+, pre-capture, WAT on, as in park 1.

**Why:**
- In this session every TS contrast is confounded with run, scene, species and extender (ICC by run 0.39). Interleaving within a scene removes that.
- The box endpoint is the cheapest reliable one: κ 0.96 by an independent re-rating. The per-takeoff SD within run × type is ~0.27 (`v_power.txt`).

**What it takes:**
- About 60 usable takeoffs per setting for a 15-point difference at 80 % power, or ~35 for 20 points, stratified by fly/hop.
- Park 1 produced 101 takeoffs in 2 h 10 min, about 85 of them usable. So ~140 takeoffs means **~3 h of shooting, one or two visits**.
- Analysis from the CR3s: af_field plus a stage-1-style blind `box_on_bird` pass, about 1–2 sheets per takeoff.
- Pre-declare two things:
  - the geometric "box stayed at the spot" rule of §2.2 as a secondary endpoint, since it reproduces the eye class in 83 %;
  - exact-square head boxes.

## 8. Files and commands

Working folder `$MAGPIE_RAWS/park1-work/val-box/`, repo copy `<repo>/analysis-scripts/val-park1-box/`.
- `keyed/` holds everything that carries stage-1 blind IDs. It is **not** copied to the repo.
  - `v_fate_takeoffs.csv`, `v_ts_takeoffs.csv` and `v_frames.pkl` pair IDs with settings; `run_all.sh` regenerates them.
  - `bob_val.csv` and `sample_bob.csv` are my `box_on_bird` re-rating and its sample, by blind ID. `panels_bob/` holds the crops of stage-1 sheets.
  - The repo gets `bob_val_B.csv` (the same calls keyed by burst `B`) and `v_bob_agree.txt` (by `B`).
- Everything re-runs with `./run_all.sh` in about 2.5 min.

| Script | Output | Section |
|---|---|---|
| `PLAN.md` | pre-declarations (samples, seeds, tie-break addendum, `box_on_bird` addendum) | §2 |
| `val_sample.py`, `val_cut.py`, `val_extra.py` | `sample_S1/S3.csv`, `panels/` | §2 |
| `labels_S1_val.csv`, `labels_S3_val.csv` (+ `_q` quoted copies), `keyed/bob_val.csv` (repo: `bob_val_B.csv`), `labels_val.sha256` | my blind labels (inputs; hashes checked with `sha256sum -c labels_val.sha256`) | §2 |
| `val_agree.py > agree.txt`; `v_bob_agree.py > v_bob_agree.txt` | agreement | §2 |
| `v_load.py` | own loader (main-rater mapping, box geometry, KM) | all |
| `v_fate.py`, `v_km_sens.py` | `v_fate.txt`, `v_km_sens.txt` | F-B3, F-B4 |
| `v_jumps.py` | `v_jumps.txt` | F-B4 |
| `v_drivers.py` | `v_drivers.txt` | F-B5, L-B2 |
| `v_focus.py` | `v_focus.txt` | F-B6 |
| `v_detect.py`, `v_flicker_rule.py`, `v_square_share.py`, `v_screen_flicker.py` | `v_detect.txt`, `v_flicker_rule.txt`, `v_square_share.txt`, `v_screen_flicker.txt` | F-B1, F-B7 |
| `v_leads.py` | `v_leads.txt` | L-B3–L-B5 |
| `v_ts.py`, `v_ts_extra.py`, `v_power.py` | `v_ts.txt`, `v_ts_extra.txt`, `v_power.txt` | L-B1, §5, §7 |
| `v_guide.py` | `v_guide.txt`, `panels/jay_R52_1176_val.jpg` | guide a–c |
