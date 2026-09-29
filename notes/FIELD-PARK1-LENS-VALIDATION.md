# Validation of FIELD-PARK1-LENS.md (park 1, 2026-09-24: lens / focus behaviour)

**Status:** complete, 2026-09-25. Independent re-derivation plus a second eye rating. Nothing in the analyst's folder,
`park_blind/`, `park_blind2/`, `af_*.py` or `field/*.py` was written or changed.

**Scripts and outputs:** `$MAGPIE_RAWS/park1-work/val-lens/` (repo copy `analysis-scripts/val-park1-lens/`).
Every number below comes from one of the `val_*.txt` outputs named in brackets. Run the scripts from that folder as
`python3 val_<name>.py > val_<name>.txt`, after `val_metrics.py`, which writes the shared tables.

## 0. Bottom line

The descriptive core of the report reproduces to the second decimal: the perched lens sits still most of the time, the
≥ 1 DOF excursions are few, clustered in ground scenes, and are mostly the lens leaving the bird for textured ground,
never a search sweep. A second, independent eye rating of the analyst's 52 crop pairs agrees (Cohen κ 0.69; "away"
0.71 against the analyst's 0.75).

Five things change:

1. **The burst-start effect is mostly an artefact of the reference.** Frame 0 is compared with the median of frames
   j ≥ 4, which frame 0 is not part of. The mirror test at the burst end, with the same construction, gives 12 %
   against 16 % at the start. The difference is +0.04 [−0.02, +0.11]. A start excess exists only with Flexible Zone AF 1
   (FZ1): +0.10 [+0.01, +0.23]. Spot shows none.
2. **The TS −2 vs +2 arms are unbalanced by scene, and the stratifier used is the wrong one.** Ground scenes make up
   84 % of the TS +2 lens time and 50 % of the TS −2 lens time, and ground carries 94 % of the off frames. The analyst
   stratified by the raters' clutter label, which doesn't predict excursions and which the raters don't agree on.
   Stratified by scene, the estimate is −0.12 /s [−0.37, +0.45] (TS +2 slightly fewer), p 0.55. The conclusion,
   "no TS effect detectable, MDE about 2×", stands.
3. **Spot vs FZ1 is an acquisition effect only.** Within strata, the whole difference sits in frames j < 8
   (p 0.03–0.05). On frames j ≥ 8 it is p 0.45–0.82. The "more off frames with FZ1" beyond the start is between-run.
   The reported p 0.04 is one of four strata choices; the others give 0.13, 0.15 and 1.0.
4. **The cost is a looser floor than the report suggests.** Blinded stage-1 raters called the head soft at 1:1 in
   15 of 53 pre-takeoff frames (13 of 36 bursts). The lens was within about 0.2 DOF of its resting median in those
   frames. So the resting position itself is often off the head, and the "4–5 % of perched frames lost" figure only
   counts excursions.
5. **Two wordings are wrong.** The 4–11 DOF single-frame steps happen only after takeoff (the largest perched step is
   3.4 DOF). And the "box held in 45 %" of episodes counts the 30 % that start at frame 0, which can never be "held"
   under the rule. For mid-burst pulls the box is held in 64 %.

## 1. What was done

**Own loader** (`val_load.py`, `val_metrics.py`)
- Built from `field/park1/frames.csv` alone:
  - bursts at > 1 s gaps and segments at > 75 ms gaps;
  - lens position of image j = raw tag 0x4058 of image j+2 in the same segment;
  - DOF = 2Nc s²/f² with c = 0.03 mm and f, N from EXIF;
  - WAT-off bursts dropped, except the jay files 101EOSR5/R52_1170–1220.
- Stage-1 labels come from each burst's main rater via `park/blind_key.csv`. Runs are matched to
  `bursts_ge10.csv` by first file, not by index.
- **Diff against the analyst:**
  - my burst index equals load.py `B` and the key's `B` for every burst;
  - the set counts are identical (NT 124, TO 91, SHORT 31, TOair 10, UNC 8, NTnj 5, JAY 2);
  - of the 346 phases, off1, off05, the exc1 counts and DOF are identical; two phases differ by one lens frame (my
    segment threshold is 75 ms, theirs 70 ms);
  - my fd2 equals af_field's `fd_img` in 6,022 of 6,022 frames.

**Statistics** (`val_stats.py`, own code)
- Run-cluster bootstrap; also a two-level run + burst bootstrap, which barely widens the CIs (`val_sets.txt`).
- Within-stratum permutation using informative strata only.
- Exact run-level permutation for TS (C(14, 6) = 3,003 splits).

**Second eye rating** (`val_eyecheck_rule.txt`, `val_eyecheck_labels.csv`, `val_eyecheck_eval.py`)
- The rule was written at 23:44:12, before any sheet was opened: rate all 52 pairs, then open the key.
- I had seen the analyst's labels for E1 and E2 (a `head -3`), so those two are excluded from agreement.
- My labels were written at 23:46:56, before `eyecheck_key.csv` or `eyecheck_labels.csv` was opened again.
- I viewed the sheets at full resolution, in halves.
- I was blind to peak vs reference, as the analyst was, but not to the scene.
- I also viewed the full-frame sweep sheets for B17 and B50.

## 2. Claim by claim

Verdicts: **CONFIRMED** = reproduces and survives the confound checks; **WEAKENED** = the number reproduces but the
reading needs narrowing; **REFUTED** = does not hold; **UNTESTED** = the data can't decide.

### 2.1 §0 findings

| # | Claim | Verdict | My number [95 % CI] (source) |
|---|---|---|---|
| 1 | Perched lens mostly steady, NT median SD 0.21 DOF | **CONFIRMED** | 0.207 [0.140, 0.292] (`val_sets`) |
| 2 | 6 % [3, 9] of NT frames ≥ 1 DOF, 14 % [9, 19] ≥ 0.5 DOF from the burst median | **CONFIRMED** | 0.062 [0.029, 0.091]; 0.143 [0.091, 0.191]; pooled 162 / 2,724 |
| 3 | Concentrated: 33 of 124 bursts, top 10 hold 61 % | **CONFIRMED** | 33 / 124; 0.611 (top 11: 0.648). 152 of the 162 off frames (94 %) are ground scenes; runs 1, 2 and 4 hold 64 % |
| 4 | Offsets from the median are a floor (B126) | **CONFIRMED in direction, WEAKENED as a quantity** | See §3.5: the resting position is often off the head, so the floor may be far below the true loss |
| 5 | ~¾ of ≥ 1 DOF perched excursions are the lens leaving the bird | **CONFIRMED** | Second rater: 0.71 [0.56, 0.87] (burst-cluster bootstrap [0.52, 0.89]); analyst 0.75. κ 0.69, raw agreement 0.82 on 50 pairs, 0.90 where both could judge (`val_eyecheck_eval`) |
| 5a | Clutter at another distance: in front 9, behind 9 | **CONFIRMED (no side preference)** | From the crops alone: FG 6, BG 6, none 6, can't 8. The analyst's 9 / 9 includes an unblinded full-frame follow-up |
| 5b | 0 search sweeps among the 12 perched ≥ 3 DOF excursions | **CONFIRMED** | Across 210 perched phases the lens stays within 0.723–1.187× the phase median, and within 3.53–83.8 m (`val_misc`). The B17 and B50 full frames show the foreground lawn sharp at the peak. I rated E39 (jay B233) "same", both soft, where the analyst said away |
| 6 | 15 % [7, 23] of NT bursts start ≥ 1 DOF off; converge in 5–6 frames; frame 0 − frames 6–12 = +0.11 | **Numbers CONFIRMED, reading WEAKENED** | 20 / 123 = 0.163 [0.081, 0.237]; 17 of 20 converge, median j 6, max 16; never B17, B23, B126; +0.117 [+0.061, +0.168]. But the end mirror gives 0.122, and start − end = +0.041 [−0.024, +0.108]; the excess is FZ1-only (§3.1) |
| 6a | "The lens tag was already off 2 frames before the first saved image" | **CONFIRMED but uninformative** | 0.146. The lens moves slowly relative to 2 frames, so this adds no evidence about the cause |
| 7 | Head ↔ body box changes don't move the lens | **CONFIRMED** | Head → body −0.007 [−0.140, +0.098] DOF; body → head +0.049 [−0.059, +0.196] |
| 8 | Not speed-limited: 4–11 DOF in one frame, 0.47 D/s after takeoff, 0.35 perched; large moves are ramps | **CONFIRMED, wording wrong** | Maximum 0.466 D/s (B176, post) and 0.354 D/s perched (B125). All 9 single-frame steps ≥ 4 DOF are post-takeoff (7) or UNC (2). The largest perched step is 3.4 local DOF (B17). "It can move 4–11 DOF in one frame" is true of the lens, not of perched bursts |
| 9 | Just before takeoff the lens is no less steady than on perched-only birds | **CONFIRMED** | Share ≥ 1 DOF 0.013 vs 0.029, −0.016 [−0.038, +0.013]; DiD of the last 3 steps −0.002 [−0.056, +0.038] (`val_prepost`, `val_did`). The windows are short: the CI allows about +45 % relative |
| 10 | After takeoff the lens leaves the perch distance: 29 % vs 14 %, +0.15 [+0.07, +0.24]; "it mostly goes where the box goes" | **CONFIRMED; the "where" is UNTESTED** | +0.167 [+0.082, +0.255], p < 0.001 within run and within run × scene. Box-off vs box-on frames, within the same burst: +0.36 [+0.27, +0.46] (48 bursts), and still +0.23 [+0.11, +0.40] at k ≥ 3, so the association is not just time since takeoff. What the lens lands on is not measured (only B145 by eye) |
| 11 | TS −2 vs +2 (A/D +2) shows no difference on excursions: +0.06 /s, p 0.84, MDE 0.73 | **CONFIRMED as "not detectable"; the estimate is WEAKENED** | Analyst's statistic reproduces: +0.050, p 0.854, MDE 0.725. Scene-stratified: −0.120 /s [−0.372, +0.448], p 0.552, MDE 0.56. Pooled and scene-stratified: −0.232, p 0.287. Without the jay: unchanged. See §3.2 |

### 2.2 §0 leads

| Lead | Verdict | My number (source) |
|---|---|---|
| Ground scenes carry the excursions: off1 +0.08 [+0.05, +0.10], within-run p 0.21 (5 runs); withpre p 0.004 but 0.17 within run × phase type | **CONFIRMED as a lead** | +0.082 [+0.054, +0.100], p 0.199; exc1 p 0.021; withpre p 0.003, within run × phase type 0.176; exc1 withpre within run × phase type 0.015 (`val_leads`). Ground ≡ wagtails: all 43 wagtail phases are ground (off1 0.117); other ground birds 0.064; non-ground 0.012. The eye check says the wagtail excursions are real misses (15 of 16 away), not the lens following a walking bird. Ground and other scenes are at the same distance (12.9 vs 12.7 m) |
| FZ1 vs Spot: more off starts (−0.14, p 0.075; median \|o0\| p 0.007) | **CONFIRMED as a lead** | −0.139, p 0.073; median \|o0\| −0.151, p 0.009. It survives the end mirror: at the burst end Spot − FZ1 = −0.014, p 1.0; interaction −0.125, p 0.12 (`val_start`, `val_start_area_did`) |
| FZ1 vs Spot: more off frames, −0.07 [−0.12, −0.03], p 0.13 within run, 0.04 within run × scene | **REFUTED beyond the burst start** | Frames j ≥ 8: −0.074, but p 0.819 within run and 0.449 within run × ground. Frames j < 8: p 0.033 / 0.051. The p 0.04 reproduces only with scene binarised to ground / other (0.040). With the raters' four-level scene it is 0.154, and the analyst's own run × scene × distance band gives 1.0 |
| Brighter frames, more excursions (MeasuredEV ρ +0.30), a scene proxy | **CONFIRMED** | +0.30 [+0.03, +0.50]; within ground +0.21; median EV ground 11.75 vs other 10.25 |
| Excursion size in mm ∝ distance^2.1–2.3 | **CONFIRMED** | Slope 2.25 (42 episodes, 500 mm f/7.1 bare) |
| Box jumps are followed by larger lens moves, +0.13 [+0.00, +0.34] | **CONFIRMED as a lead** | +0.132 [−0.003, +0.316], 20 bursts |
| Dropping the jay or adding the pre phases changes no conclusion | **CONFIRMED** | Without the jay: the TS estimates move by ≤ 0.012 /s and the share by < 0.001. Withpre: as in the analyst's §7.1 |

### 2.3 §0 "not supported"

| Claim | Verdict | My number |
|---|---|---|
| Dark birds don't show more excursions, −0.05 [−0.13, +0.03] | **CONFIRMED** | −0.049 [−0.124, +0.031], p 0.21 (5 runs) |
| The clutter label doesn't predict excursions, +0.03 [−0.10, +0.18] | **Number CONFIRMED, evidence WEAKENED** | +0.027 [−0.101, +0.182]. All four raters agree on clutter in only 4 of 8 calibration bursts (ground / not ground: 8 of 8), so a null on this label is partly label noise (`val_ratings_checks`) |
| No foreground / background preference, near share 0.42 [0.26, 0.59] | **CONFIRMED** | 0.42 [0.25, 0.59]; 0.45 per burst. FZ1 0.47 (40), Spot 0.23 (13) |

### 2.4 §12 practical reading

| Item | Verdict | Note |
|---|---|---|
| Cost ≈ 0.06 × 0.75 = 4–5 % of perched frames, a floor | **WEAKENED** | With my rating it is 0.062 × 0.71 = 4.4 %. It counts only excursions from the burst's own median. How loose the floor is: §3.5 |
| Another 8 % sit 0.5–1 DOF off, about a third visibly soft | **CONFIRMED (a quarter to a third)** | S2: analyst away 4 / 12, mine 3 / 12. In a third of these (my 4 / 12, analyst 3 / 12) the lens was getting back onto the bird from an off median |
| When 1, burst start: "half-press 0.3–0.5 s earlier" | **WEAKENED** | Numbers reproduce, but the start excess over the burst end is small overall and confined to FZ1 (§3.1). A defensible reading: with FZ1, the first frames of a quick press are more often off |
| When 2, mid-burst pulls: median 2 frames, p90 7, 32 / 38 / 30 % return / partial / censored, box held 45 %, 30 % at start | **CONFIRMED except "held 45 %"** | Held is 21 of 33 (64 %) of the mid-burst episodes and 0 of 14 of the at-start ones by construction (§3.3) |
| When 3, after takeoff: 43 % off perch with the box off the bird, 17 % with it on, 14 % baseline | **CONFIRMED** | 0.434 (362 frames), 0.171 (554), baseline 0.115–0.135 depending on the NT sample |
| No search sweeps; predicted null for Stop focus search | **CONFIRMED** | Lens never beyond ±28 % of its phase median |
| No speed limit, no faster lens needed | **CONFIRMED** | See item 8 in §2.1 for the wording |
| Head ↔ body doesn't move the lens; the lens is not more restless pre-takeoff | **CONFIRMED** | |
| Not from TS (MDE about 2×) | **CONFIRMED as "not detectable"** | Scene-stratified estimate slightly favours TS +2 (−0.1 to −0.2 /s), not significant |
| A/D untested (one run) | **CONFIRMED** | |
| Spot rather than FZ1 | **WEAKENED** | Supported only at acquisition (§2.2) |
| Lower camera angle on ground; stopping down | **UNTESTED** | Geometry and arithmetic only, as the report says |

## 3. Confounds and bugs found

### 3.1 Burst start: the reference makes frame 0 look special

`val_start.py`

**The mechanism.** The start offset o0 compares frame 0 with the median of frames j ≥ 4, a window frame 0 is not in.
Frames 6–12, its comparison, are inside that window. Any slow wander of the lens then makes frame 0 look worse, with no
start event at all.

**The test.** I built the mirror image at the other end of each NT burst: the last lens frame against the median of
the frames up to last − 4, with the same DOF and threshold.

| | Start (frame 0 vs j ≥ 4) | End mirror | Paired start − end |
|---|---|---|---|
| NT, share ≥ 1 DOF | 0.163 [0.081, 0.237] | 0.122 [0.056, 0.188] | +0.041 [−0.024, +0.108] |
| NT, share ≥ 0.5 DOF | 0.285 | 0.244 | +0.041 [−0.019, +0.116] |
| NT, symmetric: phase-median reference, first vs last lens frame | 0.113 | 0.089 | +0.024 [−0.031, +0.087] (middle frames 0.040) |
| FZ1 NT (72) | 0.250 | 0.153 | +0.097 [+0.011, +0.229] |
| Spot NT (51) | 0.039 | 0.078 | −0.039 [−0.103, +0.000] |

**Reading.**
- Both ends of a burst are about 2.5× more often ≥ 1 DOF off than the middle.
- The start is only slightly worse than the end, except with FZ1.
- The start share also depends on the lag and on the reference window: 0.10 at lag 0 up to 0.18 at lag 3
  (`val_lag.txt`). That fits drift, not a crisp pre-capture event.
- So "15 % of bursts start off and converge in 0.2 s" is true as a description. As evidence that pre-capture frames
  predate convergence it holds for FZ1 bursts only.

**Timing detail** (`val_lag.txt`, `val_tagprofile.txt`)
- 65 of the 102 skipped-frame intervals (0.05–0.07 s gaps) fall between frames 0 and 1.
- That is 30 of the 31 SHORT bursts, 13 of 124 NT and 13 of 91 TO. The lag-2 value of frame 0 then spans 3 intervals.
- Only 26 of 2,724 NT lens frames are affected. Dropping them changes nothing (off1 0.062, start share 0.162).
- It is worth knowing for the phase B primary: frame 0 of quick re-presses is not one frame before frame 1.

### 3.2 TS contrast: stratify by scene, not clutter

`val_ts.py`

**The imbalance.** NT + JAY at A/D +2: ground is 30 of 49 TS −2 bursts but 43 of 52 TS +2 bursts. By lens time that is
50 % vs 84 %.

**Rates by scene.** Ground: TS −2 0.95 /s, TS +2 0.72 /s. Other scenes: 0.22 /s vs 0.00 /s. TS +2 has fewer
excursions in both strata, but other scenes hold only 6.8 s of TS +2 lens time.

**The analyst's stratifier.** Clutter was chosen, but:
- the report itself shows clutter doesn't predict excursions;
- the four raters agree on clutter in only 4 of 8 calibration bursts.

**Scene-stratified results**

| Statistic | Estimate | p |
|---|---|---|
| Mean of per-burst rates, stratified by ground / other | −0.120 /s [−0.372, +0.448] | 0.552 (MDE 0.56) |
| Stratified by the four-level scene | −0.097 /s | 0.617 |
| Pooled rates, stratified | −0.232 /s | 0.287 |
| Ground bursts at 8–16 m only | TS −2 1.77 /s vs TS +2 0.93 /s (3 vs 3 runs) | 0.40 (20 splits) |

**Verdict.** It is still a null with an MDE of 70–100 % of the mean rate. The point estimate moves from "TS +2 slightly
more" to "TS +2 slightly fewer".

### 3.3 "Box held" can't happen at the start

`val_held.py`

**The rule.** "Held" requires the frame before onset to hold a still single box. An episode that starts at the phase's
first lens frame has no such frame, so it is never held.

**The effect.**
- The 45 % mixes 21 of 33 mid-burst episodes (64 %) with 0 of 14 at-start ones.
- The NT bursts that start ≥ 1 DOF off had a head box at frame 0 in 17 of 20 (my count), so at the start too the box
  was mostly on the bird.
- Separately, 3 of the 21 held episodes contain a frame af_field flags `frozen` (`val_frozen.txt`). A frozen box
  satisfies "held" without tracking anything. It is a minor effect.

### 3.4 Spot vs FZ1 is a first-acquisition effect

`val_leads.py`

**Off1 split at j = 8.** Within the 5 runs holding both areas:
- frames j < 8: Spot − FZ1 −0.087, p 0.033 (run) and 0.051 (run × ground);
- frames j ≥ 8: −0.074, p 0.819 and 0.449.

The mid-burst point estimate is the same size, but it comes entirely from between runs. FZ1 is the wagtail-on-lawn
runs 1–3 and the pigeon / jay runs.

**Reading.** This matches the user's ruling that, with WAT on, the area only matters at acquisition. The data support
"FZ1 more often starts off", not "FZ1 pulls more".

**Forking strata.** The report quotes p 0.04 (run × ground). The alternatives give:
- 0.13 (run);
- 0.15 (run × the raters' scene);
- 1.0 (run × scene × distance band, the analyst's own `confound.txt`).

### 3.5 How loose is the floor?

`val_ratings_checks.py`

The report measures excursions from each burst's own median and calls the loss a floor. Two independent signs say the
median itself is often off the head.

**Blinded stage-1 ratings of the pre-takeoff frames**
- These are t0−2 and t0−1, rated by raters who were blind to settings and to the lens.
- In these frames the lens was within a median 0.08–0.16 DOF of its pre-takeoff median.
- At 1:1 the head was rated soft in 15 of 53 judged frames: 11 with no motion reason, 4 marked motion.
- That is 13 of 36 bursts with any soft frame, and 6 with all rated frames soft.
- The raters differ: R1 1 / 16, R2 5 / 14, R3 4 / 6, R4 5 / 17.
- The bird is about to take off, so some of this is crouch or motion. Even so, it is far from "the median is on the
  head".

**The eye check itself**
- The lens was getting back onto the bird from an off median in about a third of the 0.5–1 DOF moves (analyst 3 / 12,
  mine 4 / 12).
- The same held for 1–2 of the 20 sampled 1–3 DOF moves.

**Resolution of the metric.** The ≥ 1 DOF threshold uses c = 0.03 mm. At 1:1 the head softens at about 0.3–0.5 of that.
A burst that rests 0.5 DOF off the head loses every frame at 1:1 and counts 0 excursions.

**Consequence.** "4–5 % of perched frames lost" should read "4–5 % of perched frames are lens excursions away from the
bird". The loss to a resting position off the head is unmeasured and may be comparable or larger.

### 3.6 Checks that came back clean

- **DOF formula.** Exact thin-lens total DOF / approximation ≤ 1.005 at every NT reference: the bursts are far below
  the hyperfocal distance. The distance origin of tag 0x4058 (sensor plane vs entrance pupil) could bias every DOF by
  ≲ 10 % at 7–10 m. That affects both arms of every contrast alike.
- **EXIF.** Focal length and f-number include the extender: bare 200–500 mm at f/5–9, with the 1.4× 631–700 mm at
  f/9–10.
- **Lag.** off1 is 0.055–0.065 at lags 0–3, so the per-set shares are not lag-sensitive (the start share is; §3.1). The
  tool's sign matches the eye's front / behind call in 11 of 13 of my judgeable cases (analyst 17 / 19), which also
  supports lag 2 and the sign convention (+ = behind).
- **Pseudo-replication.** The two-level (run + burst) bootstrap widens the CIs by ≤ 0.02. The eye-check population CI
  is unchanged under a burst-cluster bootstrap.
- **Stage-1 selection.** All four raters agree on takeoff, bird_judgeable and ground / not ground in 8 of 8
  calibration bursts. NT counts per main rater are 23–37. R4's range (the exploratory settings) has few ground bursts,
  as expected from runs 8, 10 and 12.
- **Jay (WAT off) in the TS contrast.** Dropping it moves nothing.
- **Multiplicity.** §7 alone runs 13 covariates × 6 outcomes × 3 samples = 234 tests, before §3, §4, §8 and §10. The
  report labels everything except MeasuredEV / ISO (scene proxies) and the post-takeoff contrast as leads, which is
  right. The area p 0.04 and the ground withpre "Holm 0.04" are within-family adjustments only.

### 3.7 Numbers that don't reproduce, or need rewording

| Where | Report | Validator | Cause |
|---|---|---|---|
| §0, §5 | "On perched birds … it can move 4–11 DOF in one frame" | Largest perched step 3.4 DOF; all ≥ 4 DOF steps are post / UNC | Pooled over all sets |
| §2, §12.1 | Box held in 45 % of excursions | 64 % of mid-burst ones; at-start ones can't be held | Definition (§3.3) |
| §0, §7 | Spot vs FZ1 off frames "p = 0.04 within run × scene" | 0.040 only with scene binarised to ground / other; 0.154 with the raters' scene | Strata choice (§3.4) |
| §3 | 19 NT starts off (0.15) | 20 (0.163) | DOF at the phase median vs the late median; B26 sits at 0.996 vs 1.015 |
| §8 | "TS −2 0.62, TS +2 0.68 /s" | These are means of per-burst rates. Pooled: 0.587 vs 0.599 /s | Labelling |
| §6.3 | In front 9, behind 9 | From the crops: FG 6, BG 6 | Includes the unblinded full-frame follow-up |
| §6.2 S3 | Post-takeoff away 4 / 8 | Mine 1 / 8 (7 can't judge) | E5, E6 and E33 have the bird absent from one crop: that is the box / lens off the bird, not a judgeable "away" |
| §10 | NT pseudo pre share 0.035 | 0.029 | Sample: I used only runs holding both NT and TO. Same conclusion |

## 4. What AF-FINDINGS may say

A new entry. The next free number is F30; F28 appears twice in the current list.

> **F30 ✔ (descriptive; one park session, 126 perched bursts in 19 runs, RF100-500, WAT on; FIELD-PARK1-LENS +
> -VALIDATION).** On perched birds the lens mostly holds still: median SD 0.21 DOF, and 6 % of frames sit ≥ 1 DOF from
> the burst's own median.
> - These excursions cluster in a third of the bursts, and 94 % of the frames are in ground scenes (lawn, path).
> - About 0.7 of them are the lens leaving the bird for ground, grass or path in front or behind while the box stays
>   on the bird (two raters, κ 0.69).
> - None is a focus-search sweep: the lens never leaves 0.72–1.19× its median distance.
> - The motor is not the limit.
> - The measured share is a floor. Frames where the lens rests off the head aren't counted, and blinded raters called
>   the head soft at 1:1 in about a quarter of pre-takeoff frames with the lens at its resting position.
> - After takeoff the lens leaves the perch distance mainly in frames where the box has left the bird.
> - Just before takeoff it is no more restless than on a perched-only bird.
>
> **Leads, not findings:**
> - ground scenes (between-scene, 5 informative runs);
> - FZ1 starts off focus more often than Spot, at acquisition only (within-run p 0.03–0.07; nothing mid-burst).
>
> **Not shown:**
> - TS −2 vs +2 on these excursions (MDE ≈ 2×; the arms were unbalanced by scene; scene-adjusted estimate −0.1 /s);
> - A/D (one run);
> - dark plumage;
> - the raters' clutter label.

**Recommendations**
- **Recommendation 1 (TS):** add that the field session could not detect a TS effect on pulls onto ground clutter,
  with the box on the bird, at an MDE of about 2×. The case is still untested cleanly.
- **Recommendation 5:** can now name the field mechanism: pulls onto ground texture with the box on the bird, not
  obstacles taking the box.
- **Do not add "Spot rather than FZ1" or "half-press earlier" as recommendations.** At most, as a hedge: with FZ1,
  give the AF a moment on the bird before the full press.

## 5. The single most informative next test

**Strictly alternating TS −2 / TS +2 (A/D +2 in both) on perched ground-feeding birds.** Wagtails, crows or pigeons on
a lawn or path, 8–16 m, 500 mm f/7.1 bare.

**Why this one**
- It is the lever Canon documents for "focus jumps to something at another distance".
- It is the user's question.
- It is the one contrast the park data can't resolve, because every run was a different scene.
- Ground scenes are where 94 % of the excursions were, so they give the most events per minute.

**Setup.** Keep it simple and within the constraints:
- electronic shutter H+, pre-capture on, Servo, WAT on, Animals / eye Auto;
- the same lens, CR3 files;
- the AF area fixed for the whole test (FZ1, the user's usual);
- C1 = TS −2, C2 = TS +2, switched after every burst, whatever happened.

**Procedure**
- Half-press on the bird for at least 1 s, then press fully.
- Hold 2–3 s on the perched bird (about 75–105 frames).
- Start each session on the other setting.

**Pre-declared primary**
- Per burst: the share of lens frames with j ≥ 8 that are ≥ 1 DOF from the burst median (lag 2). Skipping j < 8
  removes the acquisition window and the edge artefact of §3.1.
- Unit = burst. Test = permutation within consecutive C1/C2 pairs, two-sided α 0.05.

**Secondary**
- exc1 rate;
- a blind 1:1 away / same rating at every ≥ 1 DOF peak;
- one random frame per burst rated sharp / soft, blind. This measures the resting-off floor of §3.5.

**Size**
- With 20-frame bursts, the per-burst SD of the off share on ground (0.17–0.21 against a mean of 0.095) needs about
  215 bursts per arm to see a halving (`val_power.txt`).
- Longer holds should cut the SD. The 7 park ground bursts with ≥ 30 lens frames had SD 0.11, which gives about 85 per
  arm for a halving and about 200 for a one-third cut.
- Run-to-run variance within ground scenes is about zero (ICC ≈ 0), so alternating within a scene loses little.
- Plan 20 pilot pairs to re-estimate the SD, then about 85–100 bursts per arm.

**Time and storage**
- About 170–200 bursts. At park 1's yield (77 ground bursts in 2 h among other subjects) that is about 2–3 focused
  lawn sessions of 1.5–2 h.
- About 15,000 CR3s: about 0.5 TB at park 1's 33 MB per C-RAW file. Copy them to the external SSD.
- The analysis needs no new tooling: `af_field.py --fd-lag-cr3 2`, then these scripts.

**Second choice.** Spot vs FZ1, alternating every burst on the same perched birds, with a short fixed half-press.
Primary: the start offset against the end mirror. It tests the only surviving area lead.

## 6. Files

**Report:** `<repo>/FIELD-PARK1-LENS-VALIDATION.md`.

**Scripts:** `$MAGPIE_RAWS/park1-work/val-lens/`, rsynced to
`<repo>/analysis-scripts/val-park1-lens/`. The split eye-check views in `eyeview/` are copies of
the analyst's sheets and are not in the repo copy.

| Script | Does | Output |
|---|---|---|
| `val_load.py`, `val_metrics.py`, `val_stats.py` | Own loader, per-phase metrics and episodes, stats helpers | `val_phases.csv`, `val_episodes.csv`, `val_bursts.csv`, `val_frames.pkl` |
| `val_sets.py` | Per-set SD and shares, diff vs `phases.csv`, concentration | `val_sets.txt` |
| `val_start.py`, `val_start_area_did.py` | Burst start, end mirror, convergence, area at start | `val_start.txt`, `val_start_phases.csv`, `val_start_area_did.txt` |
| `val_ts.py` | TS exact run permutation: pooled, clutter-, scene-stratified, nojay | `val_ts.txt` |
| `val_prepost.py`, `val_did.py` | Pre-takeoff vs perched, post-takeoff departure, box association | `val_prepost.txt`, `val_did.txt` |
| `val_leads.py` | Ground and Spot / FZ1, main and withpre, split at j = 8 | `val_leads.txt` |
| `val_misc.py` | Box events, speed, lens range, direction, dark / clutter / EV, scaling | `val_misc.txt` |
| `val_lag.py`, `val_tagprofile.py` | Skipped frames, lag sensitivity, DOF formula, EXIF | `val_lag.txt`, `val_tagprofile.txt` |
| `val_ratings_checks.py`, `val_held.py`, `val_frozen.py`, `val_power.py` | Blinded pre-takeoff 1:1 ratings, rater agreement, held definition, frozen boxes, next-test sizing | matching `.txt` |
| `val_eyecheck_rule.txt`, `val_eyecheck_labels.csv`, `val_eyecheck_eval.py` | Second eye rating and its comparison | `val_eyecheck_eval.txt`, `val_eyecheck_eval.csv` |
