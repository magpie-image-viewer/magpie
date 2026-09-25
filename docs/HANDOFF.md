# Handoff: R5 Mark II Servo AF research (updated 2026-09-24 ~23:30, RESUMED)

> **2026-09-25:** the browser CR3 viewer with the Canon AF overlay (`af_viewer.py`, `viewer/index.html`) is built and tested. Its design, state and open items are in `VIEWER-HANDOFF.md`.

## ▶ Resume session 2026-09-24 ~23:20 (supersedes paths below)

- **Live working dir is now $R52_RAWS/park1-work/`** (persistent copy of the old /tmp scratchpad; identical at copy time). All `.py` paths in it were remapped from `<scratch>/1da3a827…/scratchpad` to it. The checkpoint $R52_RAWS/checkpoints/2026-09-24-pause/` stays frozen.
- Relaunched (new agent instances under the same rater codes, appending to the same files): stage-2 S1 (order 29), S2 (orders 24–28); perched Q1–Q4 (from order 2). Record the instance split in the analysis: S1 order 29, S2 orders 24–28 and Q* orders 2+ come from a second session of that rater code.
- Relaunched af-analysts: lens report finish (FIELD-PARK1-LENS.md pending items), box report write-up (FIELD-PARK1-BOX.md).
- Stage 2 COMPLETE (S1 217, S2 218, S3 217, S4 163 rows); frozen pre-unblind copy + SHA256SUMS in $R52_RAWS/park1-blindkey/stage2_ratings_final/`. Phase B analyst launched (writes FIELD-PARK1-ANALYSIS.md §8, scripts in park1-work/park/phaseB/).
- Lens report COMPLETE (FIELD-PARK1-LENS.md, rebuild byte-identical, 16 corrections in §14.1); af-validator launched → FIELD-PARK1-LENS-VALIDATION.md.
- Box report COMPLETE (FIELD-PARK1-BOX.md; old outputs reproduced byte-identical, metadata 'moved' fate replaced by eye class; TS box diff −0.18 carried by run 4 → not established); af-validator launched → FIELD-PARK1-BOX-VALIDATION.md (incl. blind 2nd rating of loss classes).
- Perched pass A COMPLETE (Q1 175, Q2 180, Q3 180, Q4 175 rows); frozen copy + SHA256SUMS in $R52_RAWS/park1-blindkey/perched_passA_final/`. `build_b.py -j 8` ran (log perched/build_b.log): 31 rescues (not_in_crop 16, cut_off 14, other_bird 1) + 31 controls = 62 images in park_blind2/passB/, key perched/key_passB.csv. Pass-B rating sent to the same Q1–Q4 agents (resumed). Q3 said it used a gradient-sharpness measure as a cross-check in pass A (ratings visual) — note for the perched analyst.
- Phase B COMPLETE (FIELD-PARK1-ANALYSIS.md §8): primary TS+2 − TS−2 = +0.026 [−0.25, +0.28], p 0.86, 18 vs 8 takeoffs / 7 vs 3 runs, MDE 0.39 → underpowered null. Secondary box_on_bird −0.18, p 0.08 = run 4 (1.4×); bare lens +0.01. Stage-2 defects found: REF centring, 1,400 px crop cap (run 4). af-validator launched → FIELD-PARK1-PHASEB-VALIDATION.md.
- Perched pass B COMPLETE (Q1 12, Q2 12, Q3 26, Q4 12 = 62 rows); frozen + SHA256SUMS in $R52_RAWS/park1-blindkey/perched_passB_final/`. Perched analyst launched (FIELD-PARK1-PERCHED §6+, scripts park1-work/perched/analysis/). Flags passed on: rater-session split (order 1 vs 2+), Q3 gradient cross-check, target-ambiguous bursts UXJHE/VNNRU/LLRWR/ENKQC.
- Lens VALIDATED (FIELD-PARK1-LENS-VALIDATION.md): core findings confirmed (2nd blind eye-check κ 0.69); weakened: cost floor, burst-start reading (edge artefact of median ref, FZ1-only), 'more off frames' Spot/FZ1 refuted past start; 8 wording/number fixes listed there, not yet applied to the lens report. Note: AF-FINDINGS has F28 duplicated; phase B and lens validator both propose 'F30' → renumber at consolidation.
- Phase B VALIDATED (FIELD-PARK1-PHASEB-VALIDATION.md): primary reproduced exactly; provenance proven (§4.1 = pre-rating transcript copy). Changes: TS+2 arm has only 1 bare-lens takeoff < 25 m; rating noise attenuates (true-scale MDE ≈ 0.5–0.8); box endpoint → 'not established either way' (extender mechanism unsupported; 6–25 m split −0.24 omitted in §8); exclusion bounds asymmetric (TS−2 adv > ~25 excluded, TS+2 adv up to ~30–40 not). Corrected AF-FINDINGS F30/F25/F13/Limits/Rec 1 text is in FIELD-PARK1-PHASEB-VALIDATION.md §10 → paste at consolidation.
- Box VALIDATED (FIELD-PARK1-BOX-VALIDATION.md): KM fate, detection, type driver, lens-follows-box confirmed; blind re-rating S3 κ .45 exact / .53 perch-vs-moved (clutter vs trail split rater-dependent), S1 κ .91, box_on_bird κ .96. REFUTED: flight flicker 4.1/s (artefact). **Tool bug: af_field `box_kind` counts |w−h| ≤ 2 % as head; Canon head box is exactly square → 207 near-square body boxes miscounted, flight flips inflated ~45 %** → affects F29 (add limit), lens §4 head↔body events, box flicker numbers; perched analyst told. Proposed F31 (box fails at takeoff, descriptive) in the validation.
- Perched analysis COMPLETE (FIELD-PARK1-PERCHED.md §6–§10): E1 perched head-sharp 0.727 [0.68, 0.78] (114 bursts / 18 runs); soft perched frames mostly clutter-sharp (0.69 of soft); box-off −0.36 (thin); pass-B control agreement 0.875; C2–C5 null after Holm (TS run-level −0.05); C1 pre-t0 0.59–0.66 vs 0.72 → once located, takeoff head sharpness ≈ perched level; the takeoff loss is locating / box holding. af-validator launched → FIELD-PARK1-PERCHED-VALIDATION.md.
- Next: when the perched validation is in, then AF-FINDINGS update from the validated park reports (lens, box, phase B, perched).

Read this first in a new chat, then `AF-FINDINGS.md` (F23–F29 are the latest), then whatever it points to.

## ⏸ Current state: park field test 1, paused mid-analysis

**Checkpoint:** $R52_RAWS/checkpoints/2026-09-24-pause/scratchpad/` is a full copy of the session scratchpad: blind folders, keys, rater outputs, agent scripts. The original lived in `<scratch>/1da3a827…/scratchpad/`, which a reboot wipes.
- Reports and the old handoff refer to the /tmp paths. Map them to the checkpoint path.
- Keys are also backed up in $R52_RAWS/park1-blindkey/`: `blind_key*.csv` and `stage2_key.csv`, plus `perched/` for the perched material.
- **Never point a rater at a folder that holds a key.** Rater folders are `park_blind/` (stage 1), `park_blind/stage2/` and `park_blind2/`. The keys are in `park/` and `perched/`.

**Data:** `$R52_RAWS/park1/{100EOSR5,101EOSR5}/`, 7,389 CR3 (240 GB) from one park session on 2026-09-24, 13:51–16:00, RF100-500 ± 1.4×. It's on /home because the SSD was full; checksum-verified against the card.
- Plan and user reports: `FIELD-TEST-1.md`, which is binding. The WAT-off exclusion is in it, and so is the exception for the jay bursts 101EOSR5/R52_1170–1220.
- `af_field.py` output: `field/park1/` (fd lag 2).

| Workstream | State | Files |
|---|---|---|
| Phase A (inventory, H2 lens hunting vs A/D, H3 dark birds / jay) | **done** | `FIELD-PARK1-ANALYSIS.md` §0–§7, `analysis-scripts/park1/` |
| TS primary, stage 1 (4 blind raters: takeoff, t0, box_on_bird) | **done** | `park_blind/ratings_*_R{1..4}.csv` |
| TS primary, stage 2 (4 blind raters, 1:1 head crops) | S3 and S4 done. **S1 paused after order 28/29** (order 29 YQRA left). **S2 paused after 23/28** (resume at 24 GREJ; left: GREJ, KDXK, UEPU, FKFY, PNGX, including 3 calibration bursts) | `park_blind/stage2/stage2_ratings_S*.csv`, `ASSIGNMENT.csv` |
| TS primary, phase B (unblind + pre-declared test) | not started | pre-declaration in `FIELD-PARK1-ANALYSIS.md` §4.1 (includes the no-stage-2b decision) |
| Lens behaviour, perched vs takeoff | **paused**; the report is mostly written. Pending: example figures, 3 sensitivity reruns, a final number check (see its STATUS; its scripts hard-code the scratchpad `lens/` path and need the pickles rebuilt) | `FIELD-PARK1-LENS.md`, `analysis-scripts/park1-lens/` |
| Box / detection behaviour | **interrupted by the API spend limit before any report**: raw outputs only, unchecked | `FIELD-PARK1-BOX.md` (stub listing the outputs), `analysis-scripts/park1-box/` |
| Perched sharpness baseline (4 blind raters Q1–Q4) | material built. **Each rater paused after order 1.** Resume at order 2: Q1 WWKNT (of 35), Q2 VLEXE (36), Q3 PPHPD (36), Q4 GCJXJ (35) | `FIELD-PARK1-PERCHED.md`, `park_blind2/`, `analysis-scripts/park1-perched/` |
| Canon AF guide review | done | `CANON-AF-GUIDE-NOTES.md` |
| Validation of all park work | not started | – |

**To resume:**
1. Resume or restart the stage-2 raters S1 and S2 from the order after their last completed burst, appending to the same files, with the same prompt as before: only `stage2/`, the rules in `STAGE2-INSTRUCTIONS.md`.
2. Resume the Q1–Q4 perched raters from their last order, `park_blind2/` only. When all four files are complete, run `build_b.py` (pass B, rescue crops), then pass-B rating.
3. Phase B: an analyst unblinds stage 2 with `park/stage2_key.csv` and runs the §4.1 primary. It also checks:
   - excluding the bursts whose REF crop missed the head (S1: 6/28, S2: ~5/23, S3: 9/28, S4: 3/20; an REF-placement bug in stage2.py: REF and ordinary crops of the same frame sometimes differ in position);
   - excluding bursts with misplaced crops (ENPK);
   - sharp rate vs crop size, since crops above ~1.15 MP may have been downscaled for the raters and look sharper.
4. Lens: a fresh analyst finishes the pending items in the FIELD-PARK1-LENS.md STATUS. Box: a fresh analyst writes FIELD-PARK1-BOX.md from the outputs in analysis-scripts/park1-box/ (see the stub).
5. The perched analysis follows FIELD-PARK1-PERCHED §1.
6. An af-validator goes over everything; then update AF-FINDINGS.

**Key park results so far (leads, exploratory):**
- **Lens hunting with the box on the head:** 0.5–0.9 reversals/s ≥ 0.5 DOF. No A/D (+2 vs 0) or TS effect detectable; the settings runs confound everything.
- **The "pulsing":** the lens toggles to clutter at another distance (foreground or background) while the box stays on the bird. There are no focus-search sweeps, and it isn't specific to dark birds: dark birds were just farther away.
- **Jay:** recognition was right but focus went to the branch. A large body box overlapped a mossy branch in front, with WAT off and Flexible Zone ("nearest subject"). A small head box fixed it in the next burst.
- **At takeoff the AF box mostly stays on the perch:** the bird leaves the 1:1 view in 2–4 frames.

## Goal and standing constraints

- **Goal:** find which Canon R5 Mark II Servo AF settings keep focus on a bird taking off from a perch, shot with pre-capture.
- **Setup:** the camera shoots `bird-sim.html` / `bird-sim2.html` on a turned 27" IPS monitor (597 mm wide, 75 Hz) with the RF 50 mm f/1.4 L VCM. Stills are analysed with `af_bird.py`, then `af_sim2.py` / `af_compare.py`.
- **Constraints:**
  - Electronic shutter only; no EFCS or mechanical tests.
  - Simple setups built around one realistic scenario; analyse the files rather than filming the EVF.
  - The drawn bird's pose and the selected AF area (whole-area tracking is on) are not confounds.
  - Never rename raw files. Raws live on the SSD `$R52_DATA/<batch>/`; outputs go in `cr3/<batch>/`.
  - The user wants the Opus agents (`af-analyst`, `af-validator`) for analysis, and caveman mode (ultra). **All subagents and all skills are also told to use the caveman skill at ultra level (Skill `caveman`, args `ultra`), passed down to any agents they spawn.**

## Where the science stands (details in AF-FINDINGS.md)

- **No Servo setting contrast is established.**
  - Box tracking is the main limit (F1–F8).
  - **TS:** the batch 7 twig effect (F13) failed an interleaved retest in batch 15 (F25): 71% vs 62% held, p = 0.60. Effects above about 25 points are excluded, and TS −2 has no launch cost. Obstacles at a different distance are untested.
  - **A/D:** −2 and +2 are equivalent on sharpness in erratic flight (F23).
- **The one open lead is F24:** A/D −2 lags more after sharp near-side depth reversals.
  - Batch 14 stalls: 14/44 vs 7/45, block-level p ≈ 0.1–0.2.
  - Continuous post-reversal lag: 10–18 mm worse at −2 in batches 11, 13 and 14. It reproduces with the lens focus-distance tag.
  - It's post hoc, so it's a lead to test.
- **Wobble (F26):** in-flight lens dither is real, about 0.36 episodes/s, at every setting. It's not caused by monitor moiré: moiré only shows where the screen is in focus. The perched bird is steady in ~0.2 s windows; longer holds are untested.
- **Practical advice now:** TS whatever you like; A/D 0 to +2 (avoid −2 as a cheap hedge); expect in-flight dither.

## Method changes this session

- **Lens focus distance, ~1 mm per frame (F27):** Canon tag 0x4058, word 1 as float32. `field/meta.py` reads it.
  - It lags the image by 2.5 stills; the 5 cm bracket tags lag by 2.0. Same in CR3 and JPEG.
  - Use an integer lag of 2 for frame-to-frame zig-zags.
  - It's a better lens trace than the dot strip where the strip clips or hops.
- **M JPEGs (F28):** in-camera JPEG M (6000×4000 Fine) works for these tests, at 6.9 MB vs ~25 MB per file. Batch 15 was JPEG-only.
- **Strip edge fix:** `cr3/<batch>/bird_edgefix_frames.csv` for batches 7 and 10–13 (made from the cache; the originals are untouched).
- **Shooting protocol** (AF-TESTS.md, end): C1/C2 custom modes, flipped every flight (every 2nd when the page alternates two types). 4 warm-up flights. One primary test written down before shooting.
- **`af_field.py` (F29, AF-FIELD-TOOLS.md):** analysis of real-life CR3/JPG without markers.
  - Speed: 65–85 files/s; the GPU isn't worth it on this iGPU.
  - Its sharpness score works within a burst only. Its background and motion flags are unvalidated on real scenes.
  - Its hunting flags use a lag interpolated to 2.5 stills, which damps period-2 zig-zags. Consider `--fd-lag-cr3 2 --fd-lag-jpg 2` for hunting.

## Data

| Batch | Content | Raws on SSD | Outputs |
|---|---|---|---|
| 3–7, tmp_displaytilt | Old bird-sim.html | yes | `cr3/<batch>/` |
| 10–12 | bird-sim2 erratic, A/D −2 / 0 / +2 in separate sessions | yes | yes (+ edgefix) |
| 13 | Erratic, A/D interleaved, 55 takeoffs | yes | yes (+ edgefix) |
| 14 | Darts, A/D −2 / +2 blocks, 89 darts | yes | yes |
| 15 | Old page with twigs, TS −2 / +2 every 2 flights, 84 flights, **M JPEG** | yes (2,484 JPG, 16 GB) | yes |
| field_gdrive0924 | 541 real-life CR3s (Drive archive, folders = capture days 2–16 Sep), culled keepers | yes (17 GB) | `field/gdrive0924/` |

- The SSD has about 157 GB free; /home about 463 GB.
- Card EOS_DIGITAL (batch 15) is copied and checksum-verified, so it's safe to format.
- The Drive zips (9 parts, ~17.7 GB) are still in `~/Downloads` and can be deleted. `.venv/` in the repo holds only a benchmark package (simplejpeg) and can be deleted.

## Reports this session (each has an independent validation)

- `AF-BATCH15-ANALYSIS.md` / `AF-BATCH15-VALIDATION.md`: the TS twig retest.
- `AF-WOBBLE-OUTLIERS.md` / `AF-WOBBLE-VALIDATION.md`: wobble, moiré, glare and outliers.
- `AF-FIELD-TOOLS.md`: `af_field.py`, screen validation, and the Drive set.
- `analysis-scripts/review-fresh/`: the near-side reversal analysis (`rev*.py`, `fb*.py`, `lensrev.py`).
- `analysis-scripts/{an15,val15,wobble,valwob,field}/`: the agents' scripts. `field/val/` holds af_field's blind runs on the screen batches.

## Next tests, ranked (AF-FINDINGS.md "Tests that would firm this up")

1. **Real obstacle at another distance, TS −2 vs +2.** A twig on a clamp 20–30 cm in front of the monitor, `bird-sim.html?seq=1&flip=1&twigs=0`, alternating every flight. 10-flight pilot, then ~60 per TS over 2 sessions. Primary: focus pulled to the obstacle, from the lens tag.
2. **A/D reversal test (F24).** It needs a `test=rev` preset in `bird-sim2.html` first: zigzag at dart speed (×1.3), ~6 waypoints, near-side turns clear of the strip's near end. ~80 flights, alternating every flight. Primary: post-reversal lag from the lens tag.
3. **Perched moiré / hunting check:** `bird-sim2.html?mode=hold&holds=5&fidget=0`, `flip=0/1`, 10 holds per side.
4. **AF hold / saturation:** `mode=hold&holds=4,30`, never shot.
5. **Eye detection Auto vs Off** (head/body flicker), exploratory.
6. **Field:** unculled full takeoff bursts at 2 settings, for `af_field.py`.

## Open items

- `AF-FINDINGS.md`, `AF-THEORIES.md` and `AF-TESTS.md` were updated with batches 13–15, the wobble study and field tools. The user hasn't reviewed the updates yet.
- The `test=rev` preset isn't built.
- The old scratchpad paths in earlier reports (`<scratch> may be gone; copies are in `analysis-scripts/`.
