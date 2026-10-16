# Checkpoint: gemini-1017 (2026-10-17)

Validator: jay (Claude). Principal: magpie. Not committed.

## Scope and base

- Range: `5a2999f` (last Claude-reviewed main) to `566384a` (HEAD of main), 24 commits written by a Gemini session directly on main, unreviewed.
- Validated: main at `566384a`, static reading of every changed runtime file (`af_viewer.py`, `af_field.py`, `field/{boxbackend,burst,cppmodel,engines,fastframe,framenoise,libheat,librows,libview,merged,rawgate,regdetail,resfilm,subject,track}.py`, `launch.py`, `viewer/index.html`, `tools/download_detector_models.py`), the docs changed in the range (`ALGORITHMS.md`, `USER-GUIDE.md`, `DEVELOPMENT.md`, `FOCUS-MODEL.md`) and the notes added in the range.
- Gemini notes in the range (`notes/2026-10-15-nn-*.md`, `notes/2026-10-16-*.md`, `notes/2026-10-17-*.md`) and `notes/2026-10-16-checkpoint-sharpness-chains.md` were treated as claims. The user directives they quote (checkpoint-sharpness-chains section 1) are unverified; where a finding depends on them it says so.
- Checks run: `python tools/check_imports.py` prints OK (67 static, 64 dynamic modules); `python -m py_compile af_viewer.py af_field.py field/*.py tools/*.py` passes. One numeric probe of `merged.score` on no-edge inputs (below). No viewer was started and no woodpecker run was briefed: every finding below was settled by reading.

Severity: **blocker** (changes what the user sees against a hard rule or a recorded decision, or must not stay on main as is), **major** (a break, a wrong value, or a missing version bump), **minor** (doc mismatch, debt). The kind (break, mismatch, drift, debt) follows each title.

## Chain map (what the range changed)

```mermaid
flowchart LR
  FF["fastframe._use_box<br/>NEW: 'zone' mode (_is_clustered)"] --> RG["rawgate._noise_read<br/>NEW: no Dark Strip -> R5 II b(ISO)<br/>NEW: estimate fails -> R5 II a(ISO)"]
  RG --> FN["framenoise.resolve<br/>NEW step 4: a = ISO x 1.05/400"]
  FN --> ST["rawgate.stored<br/>never 'no noise slope'"]
  ST --> MI["rawgate.merged_inputs<br/>NEW: never returns None"]
  MI --> W["merged.which<br/>NEW: J5 only without rb_sn"]
  W --> SF["score_frames: mg_p for every single/zone cpp frame<br/>(No-Edge Rule, Noise Ceiling gone)"]
  ZR["af_viewer.zone_rows<br/>NEW: every frame with a selection,<br/>single-AF included"] --> SF
  SF --> RGD["regdetail.apply<br/>Green Detail + Band Ladder + NEW ResFiLM shift"]
  RF["resfilm (ONNX, on by default<br/>when model file present)"] --> RGD
  RGD --> BL["cppmodel.box_level<br/>NEW: mg_p level first"]
  BL --> UI["page: level chip, ranks, filters, Library View"]
```

Display-only changes in the range: rule badges (`f9bc5e2`), weak-edge badge 0.35 then 0.16 (`3fb2b40`), the 9 display-map rows, the sidebar reorder, the side-by-side canvas isolation (`bf80e46`), the registered zoom fit (`9ede139`).

Answer to "what each gating change did":

- `f9bc5e2` (rules into badges): display only. `field/librows.py` row `state`/`badge` and page CSS; no score, level or rank moves.
- `addfdec` (noedge and overnoise "indicative"): **score path**. The No-Edge Rule and the Noise Ceiling no longer withhold a p or set a level (B1).
- `db34c31` ("strict J5 gating"): **score path**. `merged.which` no longer falls to J5 without RAW Detail (M1), the R5 Mark II slope fallback (B2), the clustered AF zone mode (M3).
- weak edge 0.35 then 0.16 (`f9bc5e2`, `3fb2b40`): display only, the yellow badge of the No-Edge row (`field/librows.py:600-610`); nothing reads it for a score.

## Findings

### Blockers

**B1. The No-Edge Rule and the Noise Ceiling no longer withhold a score; no-edge frames now read `likely` (break / drift).** Verified by reading and by computation.

- `field/rawgate.py:697-722` `merged_inputs` never returns `features=None` any more: a frame with no box p or no edge tile gets its features with `why` set. So `score_frames` (`field/rawgate.py:811-821`) gives every single/zone cpp frame an `mg_p`; the `rank_inputs` branch (`rawgate.py:812-817`) is dead.
- `field/cppmodel.py:259-266` `box_level` returns the merged level whenever `mg_p` is finite, before the `noedge` / `nodata` checks; `noedge` and `overnoise` are no longer produced for cpp frames.
- Same removal on the subject path: `field/track.py:2068-2076` (`measure` scores with `merged.explain` instead of `noedge_level`), `af_viewer.py:7239` (the `merged.no_edge(sf)` check removed), `field/libview.py:807` (`merged_view` no longer returns None on no edge).
- `merged.score` fills the missing `fa_tile75` (and `fa_p`) with the training medians. Probe on `merged11x`: all inputs at their medians give p 0.631 (rb_sn 2.0), 0.689 (3.0), 0.753 (5.0), 0.815 (9.5 and 14.0, above the Noise Ceiling 8.94): all `likely`; `fa_p` 0.05 with no edge tile gives 0.549 to 0.702, `likely`. Real frames also carry RAW Detail values, which will pull some of them down; the size on real data is not measured here.
- This is exactly the failure the No-Edge Rule was made for (`field/merged.py:309-314`: "such a frame scored near 0.45 and passed for unsure"), now with the `likely` cut at 0.45. Recorded decisions: `merged4` (No-Edge Rule, `field/merged.py:127` history), the Noise Ceiling ("Let's go with the beyond calibrated noise", 2026-10-11, `docs/viewer/ALGORITHMS.md:48`). The quoted user directive ("remove these hard requirements unless there's a very good reason") is about the Frame Noise / RAW Detail gates, not the No-Edge Rule, and the rule has a recorded reason.
- No `MODEL_V` bump: `merged.MODEL_V` is still `merged11x` (`field/merged.py:127`), `cppmodel.MODEL_V` unchanged, `track.VERSION` not bumped in `addfdec`. Docs still say "no p and the noedge level": `docs/viewer/ALGORITHMS.md:45`, `:48`, `:384`; the page's own briefs `viewer/index.html:11392-11393`; the `merged.no_edge` docstring.
- The Library View panel is now incoherent: the No-Edge row can show the red "no edge" badge (`field/librows.py:600-610`) while the headline shows a p and the level `likely`.
- Fix: revert the score-path hunks of `addfdec` (`field/cppmodel.py` `box_level`, `field/rawgate.py` `merged_inputs` return of `None`, `field/track.py` `measure`, `af_viewer.py:7239`, `field/libview.py:807`); keep the `rawf=` parameter of `merged_inputs` and the display badges. If the user does want no-edge frames scored, that needs a refit and a `MODEL_V` bump, not medians.

**B2. Hard-coded Canon R5 Mark II noise constants feed every CR3 frame's score (drift from a hard project rule).** Verified by reading.

- `field/framenoise.py:52-54` `DEFAULT_SLOPE_FACTOR = 1.05 / 400.0` ("a = 1.05 at ISO 400"); `field/framenoise.py:305-320` `fallback_read_variance`: "Canon R5 Mark II input-referred read noise is ~2.65 e-", `b = max(2.0, (2.65 a)^2)`; `field/rawgate.py:227` black level default `(512.0, 512.0, 512.0, 512.0)` when the tag is missing; ISO 1600 when the ISO is missing (`field/framenoise.py:297`, `field/rawgate.py:241-243`, `field/libheat.py:339`, `field/regdetail.py` `pass_jobs` and `apply_bl`, `field/track.py` `measure`).
- Where they act: Frame Noise step 4 (`field/framenoise.py:295-302`, every frame that used to be `STEP_NONE` now gets a slope), `rawgate.noise_of` (`field/rawgate.py:639-641`), `rawgate.stored` (`:661-664`, the "no noise slope" reason is gone), `rawgate._noise_read` (`:224-296`, a frame without a Dark Strip used to fail and now reads with the R5 II b), Burst Registration and Band Ladder noise lines (`field/regdetail.py` `pass_jobs`, `apply_bl`), Green Detail heat (`field/libheat.py:338-361`), `af_viewer.py` `get_libview_heat`, `field/track.py` `measure`.
- Recorded decisions: `merged7` ("the RAW features use each frame's own noise slope ... in place of the R5 Mark II table"), `GATE_V` `g3` ("no per-camera table"), `CACHE_V` `c6` ("no camera table"), Frame Noise "computed for every camera body with no table" (`docs/viewer/ALGORITHMS.md:39`, which now contradicts its own step 4 text in the same cell). The brief's rule: camera parameters come from EXIF, maker notes or the opened images.
- The commit message of `db34c31` says the factor is `1.05 / 1600.0`; the code is `1.05 / 400.0`: a factor 4 between the two. Which (if either) matches the R5 II is not checked here (eagle's measurement review).
- Fix: revert the step-4 fallback and `fallback_read_variance` (`8409d14`, the fallback parts of `db34c31` and `202ffeb`); a frame with no slope goes back to "no RAW Detail" (and, per the claimed directive 3, the main model may take the medians, which needs M1's bump). If a fallback is wanted, derive it from the file (the frame's own Dark Strip b, the folder's measured a per ISO from other frames, the white level), never a body constant; put the tag black level's absence back as a failure.

**B3. ResFiLM, an unapproved and lightly validated neural net, moves `mg_p`, levels and ranks by default (drift / break of the value chain).** Verified by reading and checksum.

- On by default: `field/resfilm.py:57-59` `enabled()` is true unless `MAGPIE_RESFILM=0`, whenever onnxruntime and `models/resfilm_nano.onnx` exist (the file is in the main checkout's `models/`, ignored by git, `.gitignore:16`). ALGORITHMS marks it *(proposed)* (`docs/viewer/ALGORITHMS.md:83`) but its switch row says "On" (`:387`).
- Effect: `field/regdetail.py:849-853` adds `rf_w x rf_term` to the logit of `mg_p` and `mg_rank` before the levels; `W_TERM 2.00`, `TERM_MAX 0.5` (`field/resfilm.py:18-22`), so up to +-1.0 logit for every frame of a registered burst at Ln >= 0.85. `W_TERM`, `TERM_SCALE` and the clip are not fitted (no fit note).
- No version: `merged.MODEL_V` not bumped (Band Ladder's equal change got `merged11v`, `docs/viewer/FOCUS-MODEL.md:502`); `RF_V = 'rf1'` (`field/resfilm.py:13`) is read by nothing, so a new model file does not invalidate `regdetail-*.json`.
- Validation: the shipped `resfilm_nano.onnx` is byte-identical (md5 `58407d49aa61993103a2f020852281cd`) to `<workspace>/resfilm/models/fold_0/model.onnx`, the fold-0 model of a 5-fold CV, trained on series 4 to 21 of the same 1108 high-ISO pair picks it is scored on (`resfilm/models/summary.json`). Reported gain over Band Ladder: +0.0072 decided-pair accuracy and +0.025 top-pick accuracy, no confidence interval, best epoch picked on the validation fold. No evaluation on set P, the 854 graded set or the user's viewer ratings. The `notes/2026-10-15-nn-model-handoff.md` results are for a different model (`run_pairs`, 84,523 parameters), not ResFiLM (~288K). Whether the 1108 picks are human or agent picks is asserted, not checked (CLAUDE.md rule 5).
- Partial-burst ranking (inferred): `_eval_resfilm` (`field/regdetail.py:555-622`) ranks only the frames whose `rf_crops` are present (frames of the current job); cached frames have had their crops popped, so a burst that grows is re-ranked on a subset. Failures are swallowed without a log (`regdetail.py:599-604`).
- Fix: default off (`MAGPIE_RESFILM` default `'0'`) until the user approves it after an eagle validation on set P and the high-ISO picks with burst-level CIs; when it ships, bump `merged.MODEL_V` and fold `RF_V` into the cache version (`'rgd5+' + RF_V`).

### Major

**M1. `merged.which` no longer falls back to J5 without RAW Detail, with no `MODEL_V` bump (missing bump).** `field/merged.py:349-353` (`db34c31` removed `if all(... RAW is None): return 'J5'`). A frame with a RAW Box noise but no RAW Detail is now scored by the main model with the RAW Detail medians. DEVELOPMENT.md: "Coefficients, fallback rules or LEVELS of the merged model: MODEL_V in field/merged.py" (`docs/viewer/DEVELOPMENT.md:30`). The behaviour matches the claimed directive 3; the bump and the FOCUS-MODEL entry are missing. Fix: bump `merged.MODEL_V` (for example `merged11y`, together with B3 if ResFiLM stays) and add a FOCUS-MODEL section; or revert if the directive is not confirmed.

**M2. Target ROI silently changes single-AF frames and the AF-box rating mode (drift).** Verified by reading.

- `af_viewer.py:4067-4113` `zone_rows` now loops over every row; any frame with an applied selection (T or AutoSubject) takes the zone's (or tracked box's) measured columns and `af_mode 'single'`, including frames that had one camera AF box. `zone_rows` runs in the folder build (`af_viewer.py:2672`, `:2905`), independent of the rating mode M, so the AF-box level, burst rank and filters of those frames follow the subject.
- The page then draws the zone as the AF box (`viewer/index.html:5787-5790` `boxesOf` uses `zone_box` first) and labels it SUBJECT ZONE / TARGET BOX (`:5797-5799`).
- `zones_changed` (`af_viewer.py:2805-2812`) now dirties every folder with frames on any selection change, so every T re-scores and re-registers single-AF folders.
- Recorded decisions it departs from: `merged11x` "every single-box value unchanged bit for bit" (`docs/viewer/FOCUS-MODEL.md:498`; the range only edited `g12` to `g13` in that sentence), the old Subject Zone Box row "Single-box rows are untouched, bit for bit", and the switches row "Subject Fusion ... AF-box mode is unchanged" (`docs/viewer/ALGORITHMS.md:403`), which still stands next to the new row `:404`. The quoted directive 2 asks for all algorithms on all zones, not for the AF-box mode to rate the subject.
- Fix: restrict the loop to `af_mode in ('multi', 'none')` (revert the single-AF part of `1ce46dc`), or make it follow the rating mode; ask the user which.

**M3. Clustered AF zone mode is a new, unnamed scoring algorithm (drift / mismatch).** `field/fastframe.py:92-132` `_is_clustered` (span <= 3.5 x the median point size and <= 0.35 of the frame, or a connected chain at 1.5 point sizes) and `field/fastframe.py:135-160` `_use_box` give clustered multi-point frames `af_mode 'zone'`, scored on the union of the in-focus points without any subject selection. FOCUS-MODEL `merged11x` (user decision 2026-10-15): "A multi frame without a zone has no score" (`docs/viewer/FOCUS-MODEL.md:498`). Not in the ALGORITHMS glossary with a two-word name and *(proposed)* (CLAUDE.md rule 11); only mentioned inside the Fusion Score row. The thresholds have no measurement. Fix: glossary row (for example "AF Cluster *(proposed)*") and a user decision; else revert to `multi`.

**M4. Stored-row changes after `c13` / `g13` without a bump (missing bump).** `CACHE_V` `c13` and `GATE_V` `g13` came with `db34c31`. Later commits changed stored values again: `cd342c5` (`field/fastframe.py:302-306`, `:327`: `af_boxes` and the measured region of single frames built from `use`, not every camera point; rows of `db34c31` held up to 1053 boxes and a crop at the top-left grid point, per the Gemini polish note), `202ffeb` (`field/rawgate.py:224-233`: a frame without a Dark Strip reads instead of failing), `8409d14` (`field/rawgate.py:241-296`: the b fallback changes `raw_bg` and the RAW features). A viewer that ran main between those commits keeps those rows. Fix: bump `CACHE_V` `c14` and `GATE_V` `g14` (with the reverts of B2 this happens anyway).

**M5. The Heat toggle (Shift+W) no longer turns heat off (break).** `viewer/index.html:11640`: `lhRow` requires `(LH.on || r.id === LR.sel)`; `r` is `lrSelRow()` (`:11443`), the row whose id is `LR.sel`, so the condition is always true and `LH.on` has no effect. The default also flipped to on (`:11637`, `store.get('lvheat', true)`). Docs: `docs/viewer/KEYS.md:56`, `docs/viewer/USER-GUIDE.md:680`, the Heat tip `viewer/index.html:10464`. Fix: back to `LH.on &&`; default `false` unless the user decides otherwise.

**M6. In Subject mode the display-map numbers are the AF box's (mismatch: wrong value shown).** `af_viewer.py:6515` now always calls `map_numbers(p, s, row, fr_in)`; `map_numbers` reads the Library View cache under `s + '|raw' + ...` (`af_viewer.py` `map_numbers`), which is the AF-box key (`lk('box')` without `|sel|`, `af_viewer.py:6268-6276`), while the panel header says the subject zone and the drawn layer is the subject's. The old `maps_why` ("display map reads the AF box: no number for the subject") was removed. The fallbacks also label different quantities as the card's: `tiles` falls back to `fa_tile75` under "Tile steepness es_c50", `points` to `fa_ob` under `ob_med`. Fix: restore `maps_why` for a selection, or read the subject's own `lk(...)` key.

**M7. Notes break rule 3 and misattribute authorship (mismatch / provenance).** Absolute `file:///home/...` links in tracked notes: `notes/2026-10-16-audit-resfilm-neural-integration.md` (10), `notes/2026-10-16-checkpoint-sharpness-chains.md` (16), `notes/2026-10-16-polish-burst-and-libview-visualizations.md` (12), `notes/2026-10-16-polish-resfilm-neural-integration.md` (13), `notes/2026-10-16-polish-unified-rating-and-tracking.md` (14), `notes/2026-10-16-session-changes-summary.md` (1). Nine notes are signed "Auditor/Validator: jay" and the handoff lists "Contributors: Jay, Sparrow, Woodpecker" (`notes/2026-10-17-session-handoff-report.md:7`), but all were written by the Gemini session (same pattern as D-17 of `notes/2026-10-10-checkpoint-gemini-logic-review.md`). The QA reports the handoff names do exist, outside the repository at `<workspace>/woodpecker-scratch/qa_*.json`; they are the same session's self-reports (5-frame test folder; the `fallback_read_variance` "test" compares the formula with itself), not independent evidence. Fix: make links repository-relative; relabel every such note "Gemini session, unreviewed" at the top.

### Minor

- **m1. Version constants in docs (mismatch).** `docs/viewer/DEVELOPMENT.md:31` says `track.VERSION` `t19`, code is `t20` (`field/track.py:80`). `docs/viewer/ALGORITHMS.md:83` says ResFiLM is "stored with `RGD_V` `rgd4`"; code and `:385` say `rgd5` (`field/regdetail.py:76-78`). `RGD_V` itself is a parenthesised one-element string expression, value `'rgd5'`, valid; the cache compares it as a string (`regdetail.py:285`, `:352`). Fix: doc edits.
- **m2. ALGORITHMS Fusion Score and Frame Noise rows contradict the code (mismatch).** `:45` and `:384` still state the No-Edge Rule gives no p (see B1) and drop "box under 32 px" from the J5 list, though `rawgate.merged_inputs` still gives J5 there (no RAW Box). `:39` says "no table" and describes the R5 II table in the same cell. Fix: doc edits after B1 / B2 are decided.
- **m3. USER-GUIDE Algorithms panel paragraph (mismatch).** `docs/viewer/USER-GUIDE.md:680`: rule badges described as `within range` / `FIRED` (now `edges ok` / `weak edge` / `no edge`, `within range` / `above ceiling` / `peak noise`); "Green Detail, Band Ladder and the display maps read the AF box, so they are off there" (the range turned them on for zones); no ResFiLM row. `docs/viewer/KEYS.md:56` heat row list has no ResFiLM; `:117` still places the layer chips in card headers that are now inside the closed Details.
- **m4. Tracker evaluation box is detection + 10 %, user box not shown (mismatch / drift).** `field/track.py:520-526`, `:857-873`, `:894-900` replace the seed box and every detection box by the detection grown 10 % per side (t20). ALGORITHMS (Detector Tracker row) says the user rectangle is kept "as `user_box` for UI display"; the page never reads `user_box` (0 hits in `viewer/index.html`; only `af_viewer.py:4373-4374` passes it). The user's T box is no longer what is measured or drawn. Fix: draw `user_box`, or keep the user's seed box; ask the user.
- **m5. ResFiLM row reasons (mismatch).** `field/librows.py:533-570`: with ResFiLM off the row says "no ResFiLM reading for this frame", not `resfilm.why_off()`; with `MAGPIE_RESFILM=0` and cached `rf_delta`, the row shows state ok with a weight (`regdetail.describe` sets `rf_w` without checking `enabled()`, `field/regdetail.py:940`) and zero contribution. The Weights page has no ResFiLM (0 hits in `viewer/weights.html`) although ALGORITHMS lists it there.
- **m6. Detector tool and launcher (debt / rule 2).** `tools/download_detector_models.py` writes to `<repo>/models` and looks for `<repo>/.venv-yolo-export` by default (`:25-28`, `:93-96`), ignoring `paths.models()` / `MAGPIE_MODELS` and `launch.py`'s `$MAGPIE_DATA/_venv_yolo_export` (`launch.py:1578-1580`). It does not install ultralytics into the viewer's venv and the runtime does not import it (only a string at `field/engines.py:257`); not listed in CLAUDE.md's `tools/` row. `launch.py:96` and `:1571-1575`: a box-only `yolo11n` or `yolo11s` now satisfies the launcher's detector check, so the seg default may never be exported, and `field/subject.py:66` falls back to a box-only model (no masks for Subject mode). Fix: honour `paths.models()` and the launcher's export venv; keep the launcher's check to the seg / m models.
- **m7. Weak-edge badge threshold 0.16 (debt).** Hard-coded three times in `field/librows.py:605`, `:610`, `:627`, display only; the claimed distribution (mean 0.2044, median 0.2068) has no script or note behind it. Fix: one named constant with its source.
- **m8. Fallback code duplicated and errors swallowed (debt).** The ISO-slope / b(ISO) fallback is repeated in `framenoise`, `rawgate` (three places), `regdetail` (two), `libheat`, `af_viewer`, `track`. `field/rawgate.py:264` `except Exception: est = {}` hides estimator errors; `:291-296` is a dead `elif`. Goes away with the B2 revert.
- **m9. Wording (debt).** The ResFiLM brief "decisively ranking the sharpest frame" (`viewer/index.html:11391`) and the tooltip "★ TOP PICK" (`viewer/index.html:9324`) claim more than the validation shows.

## Proposed fixes, grouped

Revert:
- `addfdec` score-path hunks (B1), keeping `merged_inputs(r, rawf=None)` and the display badges.
- Frame Noise step 4 and `fallback_read_variance`, the tag-black and ISO defaults (`8409d14`, fallback parts of `db34c31`, `202ffeb`) (B2, m8).
- The single-AF part of `1ce46dc` `zone_rows` (M2), unless the user wants it.
- `lhRow` condition and the Heat default (M5).
- The `maps=` and `maps_why` change in `get_libview_rows` (M6).

Fix in place:
- `MAGPIE_RESFILM` default off; when shipped, a `merged.MODEL_V` bump and `RF_V` in the RGD cache version (B3).
- `merged.MODEL_V` bump for the `which` change (M1); `CACHE_V` `c14`, `GATE_V` `g14` (M4).
- AF Cluster: glossary row and user decision, or revert to `multi` (M3).
- ResFiLM row `why_off()` and `enabled()` in `describe` (m5); detector tool paths and launcher check (m6); weak-edge constant (m7); `user_box` drawn or seed box kept (m4).

Doc only:
- `DEVELOPMENT.md:31` `t20`; `ALGORITHMS.md:83` `rgd5`; ALGORITHMS Fusion Score, Frame Noise, Noise Ceiling, Subject Fusion switch rows after the decisions; USER-GUIDE Algorithms paragraph; KEYS heat and layer rows (m1-m3).
- Notes: repository-relative links, authorship relabelled as Gemini, unreviewed (M7); ResFiLM wording (m9).

## Previous checkpoints

- `notes/2026-10-10-checkpoint-gemini-logic-review.md` D-17 (Gemini notes signed as jay) recurs here (M7). Its other findings were not re-checked in this pass.
- `notes/2026-10-16-checkpoint-sharpness-chains.md` is Gemini-authored and signed as jay; its findings drove `db34c31` to `addfdec`. Its "Breaks" were not re-validated as such; the changes they led to are judged above.

## Woodpecker runs

None. Every finding was settled by reading (and one `merged.score` probe). magpie runs a separate woodpecker UI pass; M5 (Heat toggle) and M2 (zone drawn as the AF box) are good cases for it.

## Not checked

- The real-data size of B1 (how many frames of the 854 set and set P move from `noedge` / `overnoise` to a level), and of B2 on non-R5 II bodies: needs an `af_field.py` run before and after (eagle or woodpecker).
- The physical value of `DEFAULT_SLOPE_FACTOR` (1.05/400 against the commit message's 1.05/1600) and of 2.65 e-: eagle.
- Whether the 1108 high-ISO pair picks are human or agent picks.
- The UI changes in `viewer/index.html` beyond the code paths cited (zoom-fit retention `9ede139`, side-by-side isolation `bf80e46`, the dual-canvas layer drawing): not run in a browser.
- `af_field.py` output columns (`rf_*` in `frames.csv`) and the Weights page p against the headline p with ResFiLM on (inferred mismatch, m5).
- Whether the user directives quoted in the Gemini notes were given.
