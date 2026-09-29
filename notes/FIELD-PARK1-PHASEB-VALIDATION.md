# Park field test 1, phase B (TS primary): adversarial validation

**Status.** Written 2026-09-25 by an independent validator. It checks `FIELD-PARK1-ANALYSIS.md` §8 (the unblinded TS primary) against the binding pre-declaration in §4.1, the rules in §4 and §5, and the plan `FIELD-TEST-1.md`. Every number here comes from the validator's own code, which reads the raw rating files and keys directly. The analyst's scripts were used only to diff the results. Nothing in the analyst's files, `af_*.py`, `field/*.py`, `park_blind/` or `park_blind2/` was edited or written.

**Scripts.** The working folder is `$MAGPIE_RAWS/park1-work/val-phaseB/`, copied to `analysis-scripts/val-park1-phaseB/` without the `keyed/` subfolder. That subfolder holds only temporary JPEGs. No output contains a blind ID; every output is keyed by burst `B`. To reproduce everything, run `cd $MAGPIE_RAWS/park1-work/val-phaseB && ./run_all.sh`, which takes about 65 s. It decodes 84 raws and reads the session transcripts for provenance.

## 0. Verdict in brief

**The primary reproduces exactly and was run as declared.** None of the few undeclared choices changes the sample. The headline null is sound as far as it goes, but it says less than §8 implies, for three reasons:
- **The TS +2 arm holds a single bare-lens takeoff nearer than 25 m (B146).** Its 8 takeoffs are 4 far birds at 63–76 m (DOF 7–10 m), 3 takeoffs on the 1.4× extender, and that one.
- **Rating noise shrinks real differences.** §8.7 says it does not bias the contrast, which is wrong: non-differential noise pulls the difference toward zero.
- **"Not a TS effect" for the box endpoint overreaches.** The data can't separate TS from run 4, and the extender explanation isn't supported.

| # | Claim in §8 | Verdict | Evidence (validator's output) |
|---|---|---|---|
| 1 | Integrity: working stage-2 files = frozen copy; key/manifest/assignment hashes as in §4.1; complete; keys consistent | **CONFIRMED** | §2; `v_stage2check.txt`, sha256 run by hand |
| 2 | §0–§7 unchanged except the one pointer line; §4.1 untouched | **CONFIRMED** | `v_provenance.txt` items 1–2: identical to the 23:12 checkpoint and to the 20:09 copy |
| 3 | Sample flow 103/82 → 50/25 takeoffs → 38/24 af_pre yes → 37/24 eligible → 18/8 with ≥ 5 judged (7/3 runs) | **CONFIRMED** | `v_primary.txt`; the per-burst table matches `bursts_primary.csv` 26/26 (`v_diff_analyst.txt`) |
| 4 | Primary +2.6 points [−24.9, +27.8], p 0.857, exact p 0.854 | **CONFIRMED** | +0.0258, bootstrap [−0.253, +0.277], Monte Carlo p 0.854, exact p 0.8542 over 1,562,275 splits |
| 5 | Run level +7.4 points, exact p 0.642 | **CONFIRMED** | +0.074, exact p 0.6417 over 120 splits |
| 6 | MDE ≈ 39 points | **CONFIRMED on the rated scale; WEAKENED as a statement about true sharpness** | Normal 0.386, exact null 0.374, simulated permutation power 80 % at ≈ 0.42–0.44. Rating noise raises the true-scale MDE to roughly 0.5–0.8 (§7 of this file) |
| 7 | "No TS difference found; a low-power null, not evidence of equivalence" | **CONFIRMED**, but the TS +2 evidence is thinner than stated | §6: one bare-lens TS +2 takeoff under 25 m |
| 8 | Every pre-declared sensitivity is null (p 0.27–0.98) | **CONFIRMED** | `v_sens.txt` |
| 9 | Secondary box endpoint −17.9 [−37.2, +1.8], p 0.081; run level exact p 0.527 | **CONFIRMED** (numbers) | −0.179 [−0.371, +0.018], p 0.082; run means exact p 0.527. A run-label permutation with the takeoff statistic gives 0.421, the box report's 0.42 |
| 10 | "Not a TS effect"; "no TS effect once the extender run is separated"; "at 700 mm the bird leaves the frame sooner" | **WEAKENED** (the wording); the mechanism is **not supported** | §5: within the 1.4× stratum TS +2 is still lower (0.27 vs 0.68); a bare-lens TS −2 run is as low as run 4; 3 of 4 time-neighbour comparisons are negative; the 6–25 m split (p 0.025) is omitted |
| 11 | Locatable 0.51 vs 0.36; per-takeoff −12.0 [−30.2, +6.4], p 0.21 | **CONFIRMED** | −0.120 [−0.304, +0.063], p 0.207; run level exact p 0.258 |
| 12 | The crop-cap defect is one of the two causes of the selection against TS +2 | **WEAKENED** (minor) | True for the judged and entry counts, not for the locatable share. Locatability is set by the stage-1 head marks; the cap only turns located frames into `cant_judge` |
| 13 | κ 0.56 overall, 0.25 in the window | **CONFIRMED** | 0.556 [0.36, 0.73]; window 0.251 [−0.12, +0.54] on 13 images, which is not a measurement at all. None of the calibration bursts is in the primary |
| 14 | "The rating noise … doesn't bias the contrast" | **REFUTED** | Balanced assignment stops rater strictness from creating a difference. Random misclassification still shrinks any true difference toward 0, by roughly √κ ≈ 0.5–0.75 |
| 15 | Post hoc a (REF misses), b (1,400 px cap: B82, B84, B85, all run 4) and c (crop size): none changes the primary | **CONFIRMED** | a, b and c re-derived (`v_posthoc.txt`). Imputing B84 and B85 at 0 or 1 gives −0.11 to +0.17, all p ≥ 0.15 (`v_extra.txt`). The REF geometry count (22/86) was not re-derived |
| 16 | Rater session: S1 order 29 and S2 orders 24–28 were rated by a second session; the sensitivity is null | **CONFIRMED** | The transcripts show both second sessions only appended rows. No rater tool call touched a path outside `stage2/`. The drop variant gives +0.014, p 0.92 |
| 17 | Distance bands chosen after a look; all distance variants null | **CONFIRMED** | The natural split at 30 m gives −0.9 points, the analyst's 3 bands +12.7. Band choice moves the estimate by ~14 points, never the p-value |
| 18 | "Differences of about 25–35 points in either direction are not excluded" | **WEAKENED** (numbers) | The intervals are asymmetric. A TS −2 advantage above ~25 points is outside every interval; a TS +2 advantage up to ~30 (takeoff level) or ~40 points (run level) is inside |
| 19 | Proposed AF-FINDINGS text (F30, F25, F13, Limits, Rec. 1) | **WEAKENED**, rewritten in §10 | F30's title claims equivalence ("gave the same"). The F13 and F25 edits overstate what the park test isolated |

## 1. What was re-derived, and how

All paths are under `$MAGPIE_RAWS/park1-work/val-phaseB/`.

| Script → output | What it does |
|---|---|
| `vcommon.py`, `v_build.py` | Own loader. The EXIF inventory is rebuilt from `field/park1/frames.csv` (own time parse, 1-s gaps, WAT, ≥ 10 frames, runs). Stage-1 main raters are selected by order range. Stage 2 is joined with the assignment and key. The per-takeoff outcome and box endpoint are built from scratch. Statistics: vectorised Monte Carlo permutation, exact enumeration, bootstrap, simulated power |
| `v_inventory.py` → `v_inventory.txt` | Key vs own inventory: burst, setting, run, extender, frame count, lens distance, and the file ↔ (B, frame) map |
| `v_stage2check.py` → `v_stage2check.txt` | Ratings vs manifest vs assignment vs key; stage-2 window vs the main rater's t0; locatable frames vs stage-1 marks |
| `v_offbyone.py` → `v_offbyone.txt` | 28 stage-2 images correlated with the same rectangle in raw frames f−1, f, f+1 |
| `v_primary.py` → `v_primary.txt` | Sample flow, per-takeoff table, primary, run level, MDE (normal, t, exact null, simulated permutation power) |
| `v_secondary.py` → `v_secondary.txt` | Box endpoint and its splits, leave-one-run-out, stage-1 reason codes, locatable contrasts |
| `v_sens.py` → `v_sens.txt` | Every §4.1 sensitivity, extra distance splits, regression with a Freedman–Lane test, test-inversion CIs |
| `v_calib.py` → `v_calib.txt` | Fleiss and Cohen κ with bootstrap CIs; window images |
| `v_posthoc.py` → `v_posthoc.txt` | Crop sizes from the JPEGs, misplaced crops, the cap, REF reason codes, re-runs, crop size vs sharp calls |
| `v_extra.py`, `v_loro.py`, `v_neighbours.py`, `v_s1rater.py`, `v_gaps.py`, `v_blur.py` | Extender at matched distance, t0 = 0 by run, an unconditional composite (post hoc), bounds for the crop-cap bursts, leave-one-run-out, time neighbours, stage-1 rater as a selection factor, capture gaps, blur type |
| `v_provenance.py` → `v_provenance.txt` | §4.1 and §0–§7 text vs earlier copies; rater and analyst sessions from the transcripts |
| `v_diff_analyst.txt` | Diff of the per-burst tables against the analyst's `bursts_primary.csv`, `bursts_box.csv` and `locatable_bursts.csv` |

## 2. Integrity and provenance

- **Hashes.**
  - The working `stage2_ratings_S{1..4}.csv` match the frozen copy and `SHA256SUMS` byte for byte (S1 `b101bd24…`, S2 `2c1721f7…`, S3 `f0952f42…`, S4 `e998c3ae…`).
  - `stage2_key` `07dc777b…`, `ASSIGNMENT` `935c195e…` and `manifest_stage2` `0eed8d5c…` are as recorded in §4.1.
  - `blind_key` `7171b49b…`, `blind_key_frames` `b0ac8add…` and `manifest` `509b1ca5…` are as recorded in §4. The backups in `park1-blindkey/` are identical.
  - The S2 file was last written at 23:25:30, before the freeze at 23:26:03. The stage-1 files are all older than the stage-2 build (latest 19:53:32, build 20:01:26).
- **Completeness and consistency** (`v_stage2check.txt`):
  - 815 rater-images; every (rater, order, ID, frame, kind) in the assignment × manifest is rated exactly once, with 0 missing and 0 extra.
  - Exactly one REF per burst, always rated at the manifest's REF frame.
  - `stage2_key` agrees with `blind_key` on B and setting (87/87) and with the main-rater ranges (87/87).
  - The stage-2 scope equals the 87 bursts with a t0 and `af_on_bird_pre` = yes.
  - No non-calibration burst went to S_k when R_k had rated it in stage 1.
  - Every stage-2 ordinary frame lies in the main rater's t0−2…t0+14.
- **Key vs EXIF** (`v_inventory.txt`):
  - An independent rebuild from EXIF gives 294 bursts and 238 candidates (6,477 frames), 103/82 at TS ∓2 in 8/6 runs.
  - Burst, setting, run, extender, frame count and lens distance match the key in 238/238 bursts.
  - All 6,477 key frames map to the right (B, frame index).
  - No burst is partly WAT-off, and none mixes settings.
- **Stage-2 frame labels** (`v_offbyone.txt`): 28/28 sampled images (16 from primary bursts, 6 others, 6 REFs) correlate r ≥ 0.998 with their labelled raw frame, and at most 0.94 with f ± 1. There is no off-by-one.
- **§4.1 and §0–§7 unchanged** (`v_provenance.txt`):
  - §4.1 and §5 (106 lines) are byte-identical to the copy the report had at 20:09 local. That copy sits in a phase-A tool result, taken after the stage-2 build and before any stage-2 rating finished.
  - §0–§7 are identical to the 23:12 checkpoint (`r52-raws/checkpoints/2026-09-24-pause/repo-docs/`), apart from the pointer line and a blank line.
  - This closes the analyst's open issue "no pristine pre-edit copy".
- **Rater sessions** (from the session transcripts):
  - The first sessions wrote S1 orders 1–28, S2 1–23, S3 1–28 and S4 1–20.
  - The second sessions only appended: S1 order 29 and S2 orders 24–28. These are B141 (TS 0), B169 (TS −2, in the primary), B248 (TS 0), and the calibration bursts B180, B171 and B88.
  - Across all 1,558 rater tool calls, none touched a key, the stage-1 files, `field/`, `exiftool` or `../`.
- **Order of the analyst's work:**
  - `integrity.py` was written and run at 20:31 UTC, before `primary.py` was written (20:32).
  - Before that, the analyst had tabulated stage-1 takeoff, type and `bird_judgeable` by setting, and had read the stage-2 notes unkeyed. No stage-2 outcome was computed by setting.
  - The flag thresholds of post hoc b were set in `posthoc.py` (20:36), after the primary result was known. It doesn't matter here; see the bounds in §7.

## 3. Primary: reproduced

**Sample flow** (`v_primary.txt`). The flow is identical to §8.2:

| Step | TS −2 | TS +2 |
|---|---|---|
| Candidates | 103 | 82 |
| takeoff = yes (unclear) | 50 (2) | 25 (4) |
| t0 = 0, excluded | 9 | 1 |
| af_pre = no | 3 | 0 |
| First 2 takeoffs (B1, B2) | −1 | 0 |
| Eligible | 37 | 24 |
| Window frames | 498 | 346 |
| Locatable | 255 | 126 |
| Judged | 209 | 97.5 |
| ≥ 5 judged | 18 (7 runs) | 8 (3 runs) |

- Seven of the nine TS −2 t0 = 0 takeoffs are the far lawn runs 14 and 16. They reflect when the photographer pressed, not the AF, and the exclusion is as declared.

**Result**
- TS −2 0.662 (SD 0.315); TS +2 0.688 (SD 0.346).
- Difference **+0.026**:
  - bootstrap [−0.253, +0.277]; cluster bootstrap [−0.198, +0.318];
  - exact permutation p **0.854**; exact test inversion [−0.25, +0.30]; t(24) [−0.26, +0.31].
- Run level: +0.074, exact p **0.642**. Exact inversion [−0.22, +0.38]; t(8) [−0.25, +0.40].
- The ICC by run is −0.27, so the design effect is 1.

**Per-burst table.** It is identical to §8.3 and `bursts_primary.csv`: the same 26 bursts, raters, judged counts and shares (max |Δ| is float rounding), and the same covariates.

**MDE**
- 0.386 (normal, pooled SD 0.324); 0.402 (t); 0.374 (exact null).
- At run level 0.39–0.45.
- Simulated power of the permutation test itself, with shares clipped to [0, 1], reaches 80 % only at a shift of 0.42–0.44. The effective MDE of the declared test is ≈ 42 points, slightly above §8's 39.

## 4. Was each §4.1 rule applied as declared?

| Rule (§4.1 / §4 / FIELD-TEST-1) | Applied? | Deviation or ambiguity | Matters? |
|---|---|---|---|
| TS ∓2 / A/D +2 only; takeoff = yes (unclear as a sensitivity) | Yes | – | No unclear takeoff reaches 5 judged |
| `af_on_bird_pre` = yes (t0 = 0 "na" excluded) | Yes | FIELD-TEST-1 §2 also asks for an af_field subject box at t0−1; §4 kept only the rater check | No: all 61 eligible have a single af_field subject box at t0−1 (29 head, 32 body), and none is the degenerate 0,0,0,0 box |
| Drop the session's first 2 takeoffs | Yes (B1, B2) | "Takeoff" = main rater's yes | No: the first-2-eligible and no-exclusion variants give the same 26 |
| Stage-1 values from the main rater (orders 1–62 / 63–124 / 125–185 / 186–238) | Yes | – | – |
| Outcome sharp / (sharp + soft) over stage-2 frames t0…t0+14; REF, t0−2 and t0−1 out; not-in-stage-2 or cant_judge dropped | Yes | – | – |
| ≥ 5 judged | Yes | Undeclared for calibration bursts (mean of judged counts used) | No: the most any calibration burst has is 3, by any rule (the union of raters too) |
| Calibration = mean of the four raters' shares | Yes | – | Only in the ≥ 3 sensitivity |
| `bird_judgeable` | **Not used** | §4.1 item 1 lists it among the stage-1 inputs "used", but no rule uses it. Not in §8.12 | No: judgeable-only gives −0.028, p 0.84 |
| Unpaired two-sided permutation over takeoffs, α 0.05 | Yes | – | – |
| Rater-centred sensitivity (4b) | Yes | The rater mean includes the shared calibration bursts (hence S1 0.48 … S4 0.32); the "own bursts" wording in §8.7 is loose | No: three centring variants give −0.007 to +0.029 |
| Time-block sensitivity | Yes (4 blocks, as §4 fixed) | FIELD-TEST-1 §2 said "blocks on time (consecutive takeoffs)" | No: time-neighbour runs give a mean of +0.13 over 3 pairs (`v_neighbours.txt`) |
| Distance / extender / clutter / scene sensitivities | Yes | The bands were chosen after a look (admitted) | No for p; yes for the point estimate (−0.01 to +0.13) |
| Secondary: "same sample, test and exclusions" | Yes | No sensitivities were declared for it. §8.5's bare-lens and other splits are post hoc for this endpoint, and the reading rests on one of them | Yes, for the reading (§5) |

No deviation touches the primary sample or its result.

## 5. Secondary endpoint (box on the bird)

**The numbers reproduce** (`v_secondary.txt`, `v_neighbours.txt`, `v_extra.txt`):
- 35/24 takeoffs; B115 and B184 have < 5 calls; 15 `unclear` calls were dropped.
- TS −2 0.595, TS +2 0.416: **−0.179 [−0.371, +0.018], p 0.082**.
- Run means: −0.128, exact p 0.527 over 330 splits.
- ICC 0.39.
- Rater-stratified p 0.082.

**Variants §8.5 does and doesn't show:**

| Variant | n | Difference | p (takeoffs) | Run-level exact p |
|---|---|---|---|---|
| Declared | 35 / 24 | −0.179 | 0.082 | 0.527 |
| Bare lens | 30 / 11 | +0.011 | 0.94 | 0.57 |
| 1.4× only | 5 / 13 | −0.412 | 0.020 | 2 vs 1 runs |
| Without run 4 | 35 / 10 | +0.056 | 0.68 | 0.90 |
| **6–25 m** (not in §8.5; in the box report) | 27 / 20 | **−0.240 [−0.431, −0.043]** | **0.025** | 0.34 |
| 6–25 m, bare lens | 24 / 7 | −0.185 | 0.27 | 0.23 |
| Hop only | 19 / 13 | −0.262 | 0.078 | 0.66 |

- **Leave-one-run-out:** dropping run 4 gives +0.056; dropping any other run gives −0.14 to −0.29.
- **Time neighbours:** each TS +2 run minus its adjacent TS −2 runs gives −0.06 (run 4), −0.23 (run 9), −0.19 (run 13) and +0.03 (run 18), a mean of −0.11.

**The extender explanation isn't supported:**
- At about the same distance (14–15 m), the TS −2 1.4× takeoffs of run 5 held the box 0.47, against 0.27 for run 4.
- The bare-lens TS −2 run 3 (21 m) held it 0.17, lower than run 4.
- In run 4 the stage-1 reason for box-off frames is `not_in_view` 100 and `too_small` 45, against `out_of_frame` 1. The raters only see a region around the perch, so this is weak evidence, but nothing in it says the bird left a narrower frame.

**Reading**
- The takeoff-level gap is carried by run 4 because run 4 holds 14 of the 24 TS +2 takeoffs.
- Run 4 isn't an outlier against its time neighbours.
- The declared test is n.s., and so is every run-level variant. The subgroup p-values of 0.02–0.03 are expected among ~12 splits.
- **"Not established either way" is the defensible statement; "not a TS effect" is not.** This matches the separately validated box report ("not established … exclude neither no effect nor a TS −2 advantage of up to ~30 points").

## 6. Confounds

**1. Distance and DOF (the biggest).**
- In the primary, TS +2 has a median of 40.2 m against 9.9 m at TS −2, and a DOF of 3.6 m against 0.17 m.
- Split at the natural gap (21 → 44 m), the TS +2 arm is:
  - **far:** run 18, 4 takeoffs at 63–76 m, DOF 6.8–9.9 m, where a focus error barely shows as defocus;
  - **near:** 4 takeoffs, 3 of them run 4 on the 1.4× and 1 bare-lens (B146, run 9, share 1.00).
- Near only: −0.072 (14 vs 4, runs 5 vs 2), exact run p 0.86. Far only: +0.134 (4 vs 4), p 0.48.
- Stratified by near/far: −0.009 (n-weighted) or +0.008 (CMH weights). The analyst's 3 bands give +0.127.
- **For the question that matters, bare-lens birds at ordinary distances, the TS +2 arm has one takeoff.** §8 says half the arm is far birds but never states this.

**2. Extender ≡ run.**
- All 3 TS +2 1.4× primary takeoffs are run 4, and it is the only TS +2 extender run.
- The extender-stratified primary is +0.093, p 0.54; the bare lens alone +0.164, p 0.34 (16 vs 5, 6 vs 2 runs).
- For the box endpoint see §5.

**3. Selection by locatability.** The primary only counts frames where the bird was located.
- The locatable share tracks the box share: r = 0.75 over 59 takeoffs. The box share is 0.81 in takeoffs that enter the primary and 0.30 in those that don't.
- So the primary is "head sharp when AF kept the bird".
- Fewer TS +2 takeoffs enter: 33 % vs 49 %, −0.153, p 0.30.
- Stratifying by stage-1 rater leaves the locatable gap unchanged (−0.120, p 0.21), so it isn't a stage-1 rater artefact.
- A post hoc unconditional measure (sharp frames / all window frames, all 61 takeoffs) gives −0.060 [−0.217, +0.104], p 0.47: bare lens +0.075, without run 4 +0.110.
- The selection doesn't hide a detectable effect, but it does make the primary blind to TS effects on keeping the bird.

**4. The crop-cap defect in run 4.**
- The rates reproduce: 33/710 misplaced; capped crops (≥ 1,400 px) 24/130 against 9/580 uncapped; 1.4× 12.2 % against bare 2.5 %; flagged bursts B82, B84 and B85.
- B82 is in the primary at 0/5. Its frames 11–14 are `not_in_crop`, and 15–18 are soft on capped crops.
- Imputing the unknown B84/B85 shares at 0 or 1, with B82 kept or dropped, spans −0.112 to +0.172, all p ≥ 0.15.
- The defect can't flip the reading, but it removes run-4 data from an arm that has little.

**5. Rater strictness.**
- The stage-2 rater × arm split in the primary is 5/5/4/4 against 2/2/3/1.
- The stratified (p 0.85) and centred (three versions, p 0.83–0.96) variants are null.
- Stage-1 main raters for the box endpoint: R1 12/10, R2 13/9, R3 10/5. Stratified p 0.082.

**6. Second-session raters.** Append-only (§2). Dropping them: +0.014, p 0.92; at ≥ 3, +0.004.

**7. Time order.**
- Runs alternate through the session, and each block but block 3 holds both arms.
- Per block: −0.167 (block 1), +0.330 (block 2, 4 vs 1), +0.134 (block 4).
- Weighted: +0.091, p 0.53.
- Leave-one-run-out at the burst level: −0.069 to +0.164. The run-level estimate depends on run 9's single takeoff (without it −0.053).

**8. Capture gaps and blur type** (post hoc):
- Only 2 primary windows contain a release/re-press gap; without them −0.004.
- The defocus-only soft share: 0.116 vs 0.084, p 0.76.

**9. Multiplicity and forking paths.**
- About 50 variants were run across the primary, secondary and post hoc checks.
- For the primary, all are null, so multiplicity can't create a false positive. The risk runs the other way: the choice of which variants to headline.
- For the box endpoint the smallest p-values (0.020 for 1.4× only, 0.025 for 6–25 m) don't survive any correction. The §8.5 reading picks the bare-lens split that fits the extender story and leaves out the 6–25 m split.
- The post hoc checks a–c were requested before unblinding, in the coordinator's brief. Their thresholds were set after the primary was seen, but the bounds in item 4 show no threshold could matter.

## 7. Calibration agreement and rating noise

**Agreement** (`v_calib.txt`):
- Fleiss κ: 0.556 [0.36, 0.73] on 31 images; 0.516 on the 25 frames; **0.251 [−0.12, +0.54]** on the 13 window images.
- Sharp vs soft on images all 4 raters judged: 0.60 (29 images), 0.26 (12).
- Pairwise Cohen κ: 0.41–0.82.
- All of §8.7's values reproduce.

**Two points §8 misses:**
- **The calibration bursts aren't the primary's kind of burst.**
  - They were drawn among bursts with 4–10 images, and none reaches 5 judged frames.
  - 2 of the 6 are "soft" to every rater in the window, and a third nearly so.
  - Rater reliability on takeoffs like the 26 primary ones (5–15 judged frames, the box mostly on the bird) was never measured. The 13-image window κ carries no information: its CI spans 0.
- **Noise attenuates the difference.**
  - If each rater misclassifies frames independently of the setting, the observed difference in shares is about J × the true difference, where J = sensitivity + specificity − 1.
  - For symmetric errors near 50 % prevalence, κ ≈ J². So J ≈ 0.75 at κ 0.56 and ≈ 0.5 at κ 0.25.
  - A true 30-point TS difference would therefore appear as roughly 15–22 points. The MDE on the true-sharpness scale is roughly 0.39/0.75 ≈ 0.52 to 0.39/0.5 ≈ 0.78.
  - This is an approximation (conditionally independent errors, near-symmetric rates), but its direction is certain. §8.7's "doesn't bias the contrast" should read "doesn't create a spurious difference, but shrinks any real one toward zero".

## 8. Is "no evidence of equivalence; only ≥ 30–40-point effects excluded" the right reading?

**Mostly right, with three corrections:**
1. **The excluded region is asymmetric.** All interval methods put the lower bound at −0.22 to −0.26 and the upper at +0.28 to +0.40 (run level):
   - a TS −2 advantage over ~25 points is outside every interval;
   - a TS +2 advantage up to ~30 (takeoff level) or ~40 points (run level, the honest unit) is not excluded.

   §8.10's "25–35 points in either direction" is slightly off on the TS −2 side.
2. **The exclusion holds on the rated scale.** Given the rating noise, the corresponding true-sharpness differences are roughly 1.3–2× larger (§7).
3. **The exclusion assumes the 10 runs are exchangeable,** which the design can't check. In the TS +2 arm those are 1 near bare-lens takeoff, 3 extender takeoffs with defective crops, and 4 far birds with metres of DOF.

**Suggested wording:**

> A low-power null: no TS difference in head sharpness after takeoff was detected. On the rated scale the data are compatible with anything from a TS −2 advantage of ~25 points to a TS +2 advantage of ~30–40 points. Rating noise makes the true-scale range wider. The TS +2 arm holds one bare-lens takeoff nearer than 25 m, so the test says almost nothing about TS at ordinary birding distances. It is not evidence that the settings are equivalent.

## 9. Post hoc checks a–c

- **a (REF misses).**
  - By reason code, 19 bursts have a REF rated `not_in_crop` or `cut_off`.
  - Dropping them gives 17/6, −0.096, p 0.51, run level p 0.39: the same n and difference as §8.8's a1.
  - The geometry count (22/86) wasn't re-derived; it needs `stage2.py`'s placement code.
  - **Confirmed as not changing the primary.**
- **b (misplaced crops, cap).**
  - All counts and rates reproduce.
  - Dropping the flagged bursts gives 18/7, +0.124, p 0.36; dropping a and b together 17/5, +0.025, p 0.86.
  - The imputation bounds are in §6 item 4.
  - Crop geometry: the rect width equals the JPEG width, and the rect height + 20 the JPEG height, in 722/722. Nineteen rects are 1 px non-square from rounding, which is harmless.
  - **Confirmed.**
- **c (crop size).**
  - Within (burst, rater) strata, large minus small is −0.028 over 34 strata, p 0.59.
  - Mean window crop in the primary: 1.14 MP at TS −2 vs 0.96 at TS +2. The report's 1.13 vs 1.01 is a slightly different frame set.
  - **Confirmed:** large crops weren't called sharper.

## 10. Corrected AF-FINDINGS text (proposed; not applied)

**New entry after F29:**

> - **F30 ~ (field; underpowered and confounded). In a real park, no difference in head sharpness after takeoff was detected between TS −2 and TS +2 (A/D +2)** (park field test 1, `FIELD-PARK1-ANALYSIS.md` §8, validated in `FIELD-PARK1-PHASEB-VALIDATION.md`; blind 1:1 ratings by 4 agent raters, analysis pre-declared in §4.1).
>   - Share of frames t0…t0+14 with the head judged sharp, among frames where the bird had been located: TS −2 0.66 (18 takeoffs, 7 runs), TS +2 0.69 (8 takeoffs, 3 runs). Difference +2.6 points [−25, +28], permutation p 0.86; run level +7 points, exact p 0.64. Every pre-declared sensitivity is null.
>   - **This is not evidence of equivalence.** On the rated scale the data allow a TS −2 advantage up to ~25 points or a TS +2 advantage up to ~30–40 points (run level). The ratings are noisy (κ 0.56 overall, 0.25 on 13 post-takeoff images), which shrinks any real difference further.
>   - Box on the bird after takeoff (stage-1 rater, 59 takeoffs): TS −2 0.60, TS +2 0.42, −18 points [−37, +2], p 0.08; run level −13 points, exact p 0.53.
>     - Not established either way. The gap is carried by one TS +2 run (run 4: great tits in a chestnut, mostly on the 1.4×), which can't be separated from TS.
>     - Without that run it is +6 points; on the bare lens +1; at 6–25 m −24 (p 0.03, one of ~12 splits).
>   - **Limits:**
>     - settings were shot in runs, so setting ≡ run ≡ scene (effective n = 10 runs);
>     - the TS +2 arm is 4 far birds at 63–76 m (DOF 7–10 m), 3 takeoffs on the 1.4×, and a single bare-lens takeoff nearer than 25 m;
>     - the endpoint only counts frames where the bird was located after takeoff, so it can't see a TS cost in keeping the bird. 26 of 61 eligible takeoffs qualified, fewer at TS +2 (33 % vs 49 %, n.s.);
>     - two stage-2 crop defects (REF centring, and a 1,400 px cap that hit run 4) don't change the result.
>   - Only a very large TS effect on head sharpness is excluded, and only if the runs are comparable.

**F25**, replace the "Limit" bullet with:

> - Limit: the screen twigs are drawn in the same plane as the bird. TS's documented use, an obstacle at a different distance pulling focus, is untested on the screen. The park field test (F30) didn't isolate that case either. It found no TS difference in head sharpness after takeoff, but could only have detected differences of about 40 points, and its TS +2 arm had a single bare-lens takeoff nearer than 25 m.

**F13**, add a bullet:

> - Park field test (F30): at the takeoff level the box stayed on the bird less at TS +2 (−18 points, p 0.08), F13's direction. One TS +2 run carries it, and at run level it is p 0.53. This neither supports nor refutes F13.

**Limits, "Few differences survive"**, end the bullet with:

> … so as of 2026-09-24 no setting contrast is established, on the screen or in the park field test (F30), which could detect only very large differences.

**Recommendation 1**, first line and a new sub-bullet:

> **Tracking sensitivity: no preference from the screen tests or the park field test (F25, F30)** (revised 2026-09-24).
>   - The park test (F30) could only detect differences of about 40 points, so it doesn't rule out a moderate TS effect in real clutter.

## 11. The single most informative next test

**The screen test "real obstacle at another distance, TS −2 vs TS +2"** (AF-FINDINGS, Tests item 1), run at the field pair TS −2 / A/D +2 vs TS +2 / A/D +2.

**Why this and not a second park visit**
- The park test failed on run ≡ scene confounding, a distance mix of 7–76 m, the extender, locatability and rater noise.
- The screen test removes all five. The settings alternate every flight in one scene at one distance. The endpoint comes from the CR3s (lens distance, tag 0x4058, F27), with no raters.
- It measures directly the mechanism the park files showed: pulls onto clutter at another distance (§7.8; `FIELD-PARK1-LENS.md` §8).
- It fits the constraints: electronic shutter, the same RF 50 mm f/1.4 and monitor, one clamp, analysis from CR3s.

**Setup**
- The usual turned-monitor setup (electronic shutter, pre-capture, Servo, WAT on) with `bird-sim.html?seq=1&flip=1&twigs=0` (slow takeoffs, baseline hold about 88 %).
- Add one leafy twig or dowel on a clamp 20–30 cm in front of the monitor, crossing the flight path and clear of the markers, the strip and the barcode.
- At about 900 mm and f/1.4 the DOF is about ±15 mm, so a pull to an obstacle 200–300 mm nearer is unambiguous.

**Procedure**
- C1 = TS −2 and C2 = TS +2, both at A/D +2, alternated every flight. The starting setting is counterbalanced between sessions.
- Settings are read from EXIF, never inferred.

**Pre-declared endpoints**
- **Primary (binary):** per flight, the lens distance comes nearer than the bird by more than 3 DOF between the crossing and +150 ms.
- **Co-primary (continuous, more power):** the peak lens excursion toward the obstacle in mm over the same window.
- **Secondary:** box on the bird at +150 ms.
- **Unit:** the flight, with a permutation stratified by session.

**Size and time**
- A 10-flight pilot first, to measure the pull rate and the SD of the excursion.
- Then 60 flights per setting over 2 sessions, as in the existing plan: about 9 minutes of shooting per session, about 8 minutes of `af_bird.py` at `-j 8` per 5,000 files, and `af_sim2.py`.
- At a pull rate of 30–50 %, 60 per arm gives a binary MDE of about 23–26 points. Reaching about 15 points needs about 150–175 flights per arm, or 3–4 sessions.
- The continuous endpoint should need fewer; the pilot SD sets the number.

**If the field question itself has to be answered**, a park test 2 needs:
- a strict C1/C2 flip per takeoff;
- the bare lens only, birds at 6–25 m in clutter;
- the §8.9 crop fixes, plus a locator pass.

At this session's yields (0.40 takeoffs per burst, 81 % eligible, 43 % with ≥ 5 judged), 40 in-primary takeoffs per arm take about 290 bursts per arm. That is about 575 bursts, or 4–6 hours over 2–3 visits, for an MDE of about 20 points on the rated scale (about 27–40 true).

## 12. Files

- **This review:** `<repo>/FIELD-PARK1-PHASEB-VALIDATION.md`.
- **Validator scripts and outputs:** `$MAGPIE_RAWS/park1-work/val-phaseB/`, with the repo copy in `<repo>/analysis-scripts/val-park1-phaseB/` (no `keyed/`, no blind IDs).
  - Entry point: `run_all.sh`.
  - `s41_2009.md` is the 20:09 copy of §4.1–§5 used in the provenance check.
- **Inputs, all read-only:**
  - `park_blind/ratings_*_R{1..4}.csv`, `overlap_*` and `repeat_*`;
  - `park_blind/stage2/{ASSIGNMENT,manifest_stage2,stage2_ratings_S1..4}.csv` and the crop JPEGs (sizes only, plus 28 for the off-by-one check);
  - `park/{blind_key,blind_key_frames,stage2_key}.csv`;
  - `field/park1/frames.csv`;
  - `park/phaseB/crops_geometry.csv` (rect positions only);
  - raws in `$MAGPIE_RAWS/park1/` (84 frames);
  - the agent session transcripts (`$MAGPIE_TRANSCRIPTS`).
