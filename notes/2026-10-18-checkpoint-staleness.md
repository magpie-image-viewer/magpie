# Checkpoint "staleness-2026-10-18": are the docs up to date with the code?

Written 2026-10-18 by jay (architecture validator) for magpie. Uncommitted; magpie reviews and commits.

## Scope

- Main checkout at `71f3871` (clean tree). Previous checkpoints: `notes/2026-10-16-checkpoint-sharpness-chains.md`,
  `notes/2026-10-17-audit-zoom-fit-and-yolo-models.md`.
- Part A: every tracked doc (CLAUDE.md, CONTRIBUTING.md, README.md, docs/**) against the code at HEAD, with focus on
  removed things still documented, version constants, ABI numbers, `MAGPIE_*` variables, undocumented modules and
  endpoints; plus the agent definitions under `~/.claude/agents/` (read only).
- Part B: a fact sheet for a later `docs/STATUS.md`.
- Method: my own greps and windowed reads for every line a finding rests on; four code-io READ sweeps (USER-GUIDE +
  KEYS, ARCHITECTURE + ALGORITHMS, FOCUS-MODEL, install/config/research docs) gave candidate lines, which I re-read
  before using. No woodpecker runs (none asked for). One code-io claim (mermaid blocks at ALGORITHMS.md lines 714-918)
  was false: the file has 437 lines; ignored.

## Hard rules and ABI (verified)

- `tools/check_imports.py`: OK.
- sharplib ABI: `field/cppbox.py:20` `VERSION = 4`, refused otherwise at `field/cppbox.py:289-291`. crxfast ABI:
  `field/rawcrop.py:69` `CRX_ABI = 2`, checked at `field/rawcrop.py:196-201`. Both match `CLAUDE.md:95` and every doc
  that quotes them (getting-started/INSTALL.md:112, CONFIGURATION.md:82/86, INSTALL.md:65/374/414).
- ResFiLM: no code left (`git grep -i resfilm` outside notes hits only docs). Doc mentions are all marked as retired /
  removed history: ALGORITHMS.md:82, FOCUS-MODEL.md:496, :501, :512. Nothing to fix.

## Current version constants (verified at HEAD)

| Constant | Value | Where |
|---|---|---|
| `CACHE_V` | `c15` (+`+gx2` with `MAGPIE_RAW_GATED_CROSS=1`, + shrink tag for a non-default `MAGPIE_RAW_BOX_SHRINK`) | `af_field.py:62-64` |
| `GATE_V` | `g15` (same suffixes) | `field/rawgate.py:32-34` |
| merged `MODEL_V` | `merged11z` | `field/merged.py:127` |
| `focus_abs.MODEL_V` | `fa4h` (`fa4g` with `MAGPIE_WRONGPART=1`) | `field/focus_abs.py:132` |
| `cppmodel.MODEL_V` | `lib3g16f` | `field/cppmodel.py:44` |
| `subject.MODEL_V` | `s4` (plus model / `+fast` tag via `subject.version()`) | `field/subject.py:184-186`, `:205-215` |
| `SM_V` | `m6` | `field/subject_cpu.py:29` |
| track `VERSION` | `t21` | `field/track.py:80` |
| `RGD_V` / `BL_V` | `rgd7` / `rb1` | `field/regdetail.py:76`, `field/bandladder.py:36` |
| `CAL_V` | `lf2` (only in lensfloor; no `CAL_V` in rawgate any more) | `field/lensfloor.py:25` |
| pairs `VERSION` | `pr7-png` | `field/pairs.py:69` |
| `IMAGE_V`, `DV_V`, `PAIR_PART_V` | `img3`, `dv4`, `pp1` | `af_viewer.py:1930`, `:3188`, `:4600` |

## Findings

Counts: break 1, mismatch 20, drift 3, debt 9. Agent definitions: 5 stale facts (listed separately).

### Break

**B1. Absolute local paths in tracked files (CLAUDE.md rule 3).** Verified.
- `analysis-scripts/hiiso_rank/01_features.py:37`, `analysis-scripts/hiiso_rank/03_noise_features.py:38` (default
  `MAGPIE_DATA` set to a home path), `analysis-scripts/rawnoise/spot9/spot9.py:348`,
  `analysis-scripts/rawnoise/spot10/spot10.py:326` (default card mount path with the user name).
- Tracked notes with absolute paths: `notes/2026-10-05-imgcore-handoff.md`, `notes/2026-10-13-backlog-status-review.md`,
  `notes/eagle/proto/2026-10-14-alias-bright-diag.py`, `notes/eagle/proto/2026-10-14-alias-bright-diag2.py`,
  `notes/jay/2026-10-08-transactional-culling-architecture.md` (one line each, `git grep -c`).
- Fix: replace the defaults with `field/paths.py` / `analysis-scripts/_paths.py` lookups or a required argument; replace
  note paths with `<magpie-data>` / `<card>` placeholders.

### Mismatch (docs vs code, or two docs disagree)

**M1. DEVELOPMENT.md "Current" constants are four bumps old.** `docs/viewer/DEVELOPMENT.md:32`: "Current: `CACHE_V`
`c13`, `GATE_V` `g13`, `MODEL_V` `merged11x`, `track.VERSION` `t20`". Real: c15 / g15 / merged11z / t21 (table above).
Fix: update the sentence (and add RGD_V rgd7, BL_V rb1).

**M2. ALGORITHMS.md glossary quotes old model versions as current.** `docs/viewer/ALGORITHMS.md:32` Absolute Focus
`fa4e` (real `fa4h`/`fa4g`); `:33` Detail Contrast `lib3g16e` (real `lib3g16f`); `:45` Fusion Score `merged11y`
(real `merged11z`); `:56` Subject Detector `s3` (real `s4`). Fix: update the four tags.

**M3. ALGORITHMS.md Subject Fusion row describes the pre-RAW-only zone.** `docs/viewer/ALGORITHMS.md:63`: "`merged.MODEL_V`
`merged9n` ... J5 JPEG features, RAW Detail (a second RAW decode on the zone), the Noise Gate with the zone's JPEG
noise". Code: track `t18`/`t19` (`field/track.py:80`) score the zone RAW-only with the main model; no noise gate
(`field/rawgate.py:136` `gate` always true). Fix: rewrite the row against `track.measure_zone` as of t21.

**M4. The WRONGPART switch's MODEL_V tags are stale in two docs.** `docs/viewer/ALGORITHMS.md:364` region and
`docs/getting-started/CONFIGURATION.md:137` say the switch sets `fa4e` (on) / `fa4f` (off); `field/focus_abs.py:132`
gives `fa4g` / `fa4h`. Fix: update both.

**M5. ARCHITECTURE.md quotes ancient constants.** `docs/viewer/ARCHITECTURE.md:228` "`CACHE_V` is `'c1'`";
`:182` "`track.VERSION` (`t6`)". Fix: say "see DEVELOPMENT.md" instead of a value, or update.

**M6. ARCHITECTURE.md names a constant that no longer exists, with the dropped level.** `docs/viewer/ARCHITECTURE.md:180`:
"`SUBJ_BANDS` (`sharp`, `likely`, `unsure`, `soft`)". `git grep SUBJ_BANDS` finds only this line; the soft level is
gone (`field/cppmodel.py:291-292`). Fix: name the current check and drop `soft`.

**M7. USER-GUIDE says the CR3 score uses JPEG features.** `docs/viewer/USER-GUIDE.md:461`: "the merged model's P(sharp)
...: the JPEG features plus, where the JPEG is noisy, two features of the CR3's RAW data". Code: RAW only since merged10
(`field/merged.py:2-3`, `:349-356`). Fix: "the RAW Box, RAW Detail and RAW Edge Width features with the RAW noise,
plus the burst terms".

**M8. USER-GUIDE lists a soft level in Subject mode.** `docs/viewer/USER-GUIDE.md:495`: "The levels are *sharp*,
*likely*, *unsure* and *soft*". Code: `field/cppmodel.py:291-292` (three levels). Fix: drop *soft*.

**M9. USER-GUIDE quotes the subject model version `s2`.** `docs/viewer/USER-GUIDE.md:39`. Real `s4`
(`field/subject.py:184`). Fix: drop the version from the user guide or update it.

**M10. USER-GUIDE says the activity-area tip has "the Noise Gate details".** `docs/viewer/USER-GUIDE.md:143`. The page
has no "Noise Gate" string (`grep -c 'Noise Gate' viewer/index.html` = 0); the gate is retired. Fix: drop the clause.

**M11. FOCUS-MODEL.md present-tense claims that are no longer true.** Verified lines:
- `:5` opening: "The box model below is as of commit `05f1564` (`MODEL_V = 'fa2'`, `CACHE_V = 'f5'`)" and the whole intro
  frames focus_abs as "the viewer's focus rating". The level today is the Fusion Score's (see Part B).
- `:614` "**Level cuts `merged8`.** The levels follow the user's four grades ... else *soft*" in the "Merged model:
  levels" section, unlabelled as history.
- `:594` the library view "applies the gate and computes them on demand" (the gate is retired).
- `:669` Subject overlay: "ranked by p, with *wrongpart* below every other frame" (wrongpart off by default,
  `field/cppmodel.py:98`).
- `:890-909` the AF+Subject rules in present tense although `:888` says the mode is removed.
Fix: an "as of merged11z" paragraph at the top, and mark the merged8 / gate / AF+Subject paragraphs as history.

**M12. `MAGPIE_SHARPLIB=0` is "off" in two places and "an error" elsewhere.** `CLAUDE.md:88` and `README.md:131`
say `0` turns it off; `CLAUDE.md:95`, `docs/getting-started/CONFIGURATION.md:39`, `docs/viewer/DEVELOPMENT.md:116`
say `0` is an error (exit at start). Code requires the library (`field/boxbackend.py:38`, `require` at `:159`). Fix: CLAUDE.md:88
and README.md:131 to "`0` is an error".

**M13. CLAUDE.md names the removed Camera and Hybrid subject sources.** `CLAUDE.md:95`: "the CPU subject finder used by
the Camera and Hybrid subject sources". Those sources were removed (FOCUS-MODEL.md:655-673); the finder serves only the
Crawl Tracker (ALGORITHMS.md:58; `field/track.py:84`, `:939-942`). Fix: "used by the Crawl Tracker".

**M14. CLAUDE.md layout table is incomplete.** `CLAUDE.md:24` lists `tools/` as `check_imports.py`,
`det_export_ncnn.py`; the folder holds 20 tracked tools (viewers.py, install_hooks.py, bench_browse*.py,
check_*.py, download_detector_models.py, htmlfmt/ ...), several of which CLAUDE.md itself uses (:66, :73).
`CLAUDE.md:21` lists `viewer/` as index.html and anchor.html; `pairs.html` and `weights.html` are served too
(`af_viewer.py:4733-4739`). Fix: list the families, not two files.

**M15. ARCHITECTURE.md Pair Rating API table is behind the 2026-10-17 gap / review work.** Table at
`docs/viewer/ARCHITECTURE.md:417-427`. Missing: `GET /api/pair/gapresults`, `GET /api/pair/review`
(`af_viewer.py:7349`, `:7367`), `POST /api/pair/gap`, `skip`, `go`, `motion`, `review` (`af_viewer.py:7431-7460`).
Fix: add the rows.

**M16. regdetail docstring contradicts the shipped Band Ladder weight.** `field/regdetail.py:51-52`: Band Ladder adds
"bandladder.W_TERM x bl_term ... (W_TERM 0.0 since the joint fit on set P did not support more: no change of mg_p)".
`field/bandladder.py:48` `W_TERM = 5.27` with the noise ramp (`:49-50`), used at `field/regdetail.py:755-757`
(merged11v). Fix: correct the docstring.

**M17. ALGORITHMS.md switches table says Outline Blur both "off by default" and "Always on".**
`docs/viewer/ALGORITHMS.md:364` (off by default since 2026-10-10) vs `:384` "| Outline Blur | Always on. |".
Code: `field/cppmodel.py:98`, `:273` (only with WRONGPART). Fix: delete or reword row 384 ("the reading is always
computed; it changes no level unless MAGPIE_WRONGPART=1").

**M18. CONFIGURATION.md describes Edge Gated Cross as "gated by the noise anchor".**
`docs/getting-started/CONFIGURATION.md:140`. ALGORITHMS.md:37 and `field/rawgate.py` (`detect_edge_mask`) gate by an
edge mask; the Noise Anchor is retired. Fix: "gated by an edge mask on (R+B)/2".

**M19. KEYS.md describes a numpy focus-map fallback.** `docs/viewer/KEYS.md:50`: "about 4 s with the numpy fallback,
whose p comes from another model". The code still has it (`field/focusmap.py:48-53`, `:79`), but the viewer exits at
start without sharplib, so the fallback is unreachable from the page (inferred from `boxbackend.require`; not run).
Fix: drop the clause from KEYS.md; see X7 for the code.

**M20. No doc lists the Debug package and Parts endpoints, or two env variables.** Verified by set difference of
`/api/...` strings in `af_viewer.py` against docs: `/api/debug/package` (`af_viewer.py:4849`; the feature itself is in
USER-GUIDE.md:825) and `/api/parts` (`af_viewer.py:5006`) are in no endpoint table. `MAGPIE_SUBMEASURE`
(`field/submeasure.py:34`, merged in `7f4f8d2`) and `MAGPIE_BL` (`field/bandladder.py:74`; only ALGORITHMS.md:382) are
missing from CONFIGURATION.md. Fix: add the rows. (Docs-only variables: `MAGPIE_GATE_CALIB` and `MAGPIE_RESFILM` are
correctly marked retired; `MAGPIE_CANON_CR3_SAMPLES` is used by `analysis-scripts/cr3compat/check_samples.py:38`.)

### Drift (works, departs from a recorded decision)

**D1. The ground-truth policy of 2026-10-17 is in no doc.** Decision: `notes/2026-10-17-nn-training-data-handoff.md:17-25`
("Pair ratings are the ground truth"; "The 854-frame graded set ... is retired. Do not train, tune, early-stop or
report on it"). Docs still say the ratings file is the ground truth and quote 854 numbers as the basis without a
retirement note: `docs/viewer/DEVELOPMENT.md:22`, `:66`; `docs/viewer/USER-GUIDE.md:611`, `:777`;
`docs/viewer/FOCUS-MODEL.md:178`; `docs/viewer/ALGORITHMS.md:38`, `:44`, `:45`, `:48`, `:79`. The shipped coefficients
were fitted on the 854 set (true history, `field/merged.py:9-11`); the drift is that nothing tells a reader the set is
retired and pair agreement is the yardstick now. Fix: one paragraph in DEVELOPMENT.md ("Ground truth") and
FOCUS-MODEL.md, and "(fit basis at the time; retired 2026-10-17)" next to the 854 numbers.

**D2. Shipped defaults are still labelled *(proposed)*.** CLAUDE.md:67 rule 11: *(proposed)* until approved. On by
default and part of the shipped `mg_p`: Burst Registration and Band Ladder (`docs/viewer/ALGORITHMS.md:381-382`
"On"), Green Detail (`:95`), Target ROI (`:66`, behind GATE_V g15), Noise Ceiling (`:48`). FOCUS-MODEL.md headings
`:496`, `:504`, `:510`, `:514`, `:518` mark merged11y/x/z/v/u *(proposed)* although merged11z is the shipped
`MODEL_V` and their bodies record user / owner decisions (`:506`, `:512`, `:516`). Fix: magpie asks the owner which of
these names are approved and drops the tag on those.

**D3. "Set P" means two different data sets.** `field/bandladder.py:48` and `field/regdetail.py:87` cite "set P: 1219
pairs, 39 bursts, ISO 400..12800" for the W_TERM fits; the handoff note names set P the AF-pulse bursts (19 items,
`notes/2026-10-17-nn-training-data-handoff.md:35`). Inferred: the code's set P is an earlier pair-pick set. Fix: rename
in the code comments (for example "pair set of 2026-10-15") and keep H / C / P / N for the handoff sets.

### Debt

- **X1. Field modules in no doc:** `field/cpus.py`, `field/debugpack.py` (620 lines), `field/fitutil.py`,
  `field/submeasure.py` (C++ subject measurement, merged 7f4f8d2), `field/viewer_registry.py`, `field/report.py`.
  Fix: one line each in the ARCHITECTURE.md module table.
- **X2. `viewer/preview_faststone_ui.html`** (5959 lines) is tracked, not served (no route; `af_viewer.py:4727-4746`
  serves index, weights, pairs, icons only), in no doc, and holds example mount paths (`:2868`, `:2875`). Fix: delete
  or move to `analysis-scripts/` / `parked/`.
- **X3. Duplicate glossary rows** Pan Diff, Detector Anchor, User Anchor: `docs/viewer/ALGORITHMS.md:120-122` and
  `:125-127`. Fix: merge.
- **X4. DEVELOPMENT.md "Box backend checks"** (`:121`) still explains how old `python` / `numpy` rows are replaced in
  pass 1b. Those rows carry a pre-`c1`-era key: the backends went in e515d53 (2026-10-03) and `CACHE_V` has moved
  from c1 to c15 since, so such a row can no longer match a key (inferred). Same for `boxbackend.compatible`'s
  python/numpy branch (`field/boxbackend.py:210-218`) and ALGORITHMS.md:32 / :370 ("the level of stale python / numpy
  rows"). Fix: drop the paragraphs; keep the warning for the env value.
- **X5. Unreachable numpy focus map** (`field/focusmap.py:48-53`, `:79-92`): see M19. Fix: remove with the doc line.
- **X6. `analysis-scripts/rawnoise/anchor/caltime.py:7`** sets the retired `MAGPIE_GATE_CALIB`. A research record; mark
  its header "retired with the Noise Anchor" or leave.
- **X7. FOCUS-MODEL.md is mostly history.** Its outline (`:475-653` merged models newest-first but `:612` levels
  oldest) makes the current state hard to find. Fix: a short "Current model" section at the top (Part B gives the
  facts).
- **X8. `docs/CR3-COMPATIBILITY.md:146`** names a user's own file and its home-folder location. Fix: "a JPEG-mode R8
  sample".
- **X9. Two install docs with drifting facts:** `docs/INSTALL.md` (reference) and `docs/getting-started/INSTALL.md`
  (Linux steps) differ in the stated Python (3.9 to start launch.py / 3.11 minimum `launch.py:103` / 3.14 tested) and
  `README.md:79` omits `py -3.14` on Windows that INSTALL.md:28 and WINDOWS.md:5 use. Not wrong, worth one shared
  sentence. (Reported by code-io; spot-checked `launch.py:103-104` only.)

### Previous checkpoints

- `notes/2026-10-16-checkpoint-sharpness-chains.md` BREAK-1/2 (zone noise slope, measure_zone inputs) are addressed by
  track t19 (`field/track.py:80` comment); BREAK-3 (J5 when RAW Detail missing) is fixed (`field/merged.py:349-356`,
  merged11y). BREAK-4..7 and MISMATCH-1 (multi-point frames) are superseded by Target ROI (GATE_V g15: a multi-point
  frame has no score without a selection, `field/rawgate.py:31`). Not re-verified one by one; that note was written in
  the Gemini period (memory: verify those claims).
- `notes/2026-10-17-audit-zoom-fit-and-yolo-models.md`: Registered fit fixes merged (8156eda, 8c95313);
  `launch.py:96` now lists yolo11n / yolo11s and `tools/download_detector_models.py` exists. Not re-tested at runtime.

### Agent definitions (read only; stale facts)

- `magpie.md` (Project map, version constants) and `sparrow.md` (Doing the job): "`GATE_V` and `CAL_V` in
  `field/rawgate.py`". rawgate has no `CAL_V` since the Noise Anchor went (`field/rawgate.py:40` is a comment);
  the only `CAL_V` is `field/lensfloor.py:25`.
- `magpie.md` Evaluation discipline: "Camera- and lens-dependent parameters (noise gate, lens blur, optics)" names the
  retired noise gate.
- `sparrow.md` check-script example `analysis-scripts/subject/test_box_ellipse.py`: the file exists, but Box Ellipse
  was removed at track t14 (`field/track.py:80` comment); a stale example.
- `eagle.md` Sources: "sharplib ...: the JPEG library box features" - the box features of the score are measured on
  the RAW grey since merged10 (`field/merged.py:5-8`).
- `jay.md`, `woodpecker.md`: no stale fact found (Shift+T, M, H, the ports and the agent-env path all check out:
  `docs/viewer/KEYS.md:34`, `:52`; `../magpie-data/agent-env.sh` exists; DEVELOPMENT.md "Headless Chrome" at `:220`).

## Part B: fact sheet for docs/STATUS.md

Facts only, no local paths. Each with its evidence.

### B1. The shipped scoring chain for a CR3 frame (as of `71f3871`)

1. **Target.** A frame is scored on its target: its single camera AF box, or the user's selection (T or AutoSubject),
   whose rectangle is scored as if it were a single AF box. A frame with several AF points, manual focus or no AF data
   and no selection gets no score and the page asks for a subject (`field/rawgate.py:31` `NO_TARGET_WHY`; GATE_V g15;
   commit 0d61da7, 2026-10-17, owner decision "Target ROI").
2. **Analysis pass** (stored per frame, keyed by `CACHE_V` c15): the C++ library (sharplib, ABI 4, required) measures
   the box on a grey image made from the RAW (crxfast full decode with Box Shrink, the Scoring Tone): `fa_p` (Detail
   Contrast p) and `fa_tile75` of the RAW Box, plus `rb_noise_sigma`; RAW Detail (`lum_r2post`, `lum_z2_log10`) from the
   Bayer mosaic against the frame's own noise model (Frame Noise, no camera tables since g14); RAW Edge Width `x_E`
   (`field/merged.py:2-8`, `:130-135`; `af_field.py:62-64`).
3. **Fusion Score**, `MODEL_V` `merged11z`: a logistic model on the five inputs with a measured-noise interaction
   `Ln = clip(log2(rb_sn / s0), lo, hi)` (`field/merged.py:24-41`, `:358-376`). No JPEG pixel enters it. J5 (two JPEG
   features) runs only when there is no RAW Box noise: not a CR3, a failed decode, a box under 32 px
   (`field/merged.py:349-356`).
4. **Burst terms** (Burst Registration, on by default; `RGD_V` rgd7): for complete bursts, logit(`mg_p`) gains
   2.19 x the Registered Green Detail `x_rel` (`field/regdetail.py:87`) plus the Band Ladder term, 5.27 x `bl_term`
   ramped in above a noise level (Ln 0.60 to 0.85; Region-Balanced reading `BL_V` rb1)
   (`field/bandladder.py:48-50`, `field/regdetail.py:755-757`). `MAGPIE_RGD=0` / `MAGPIE_BL=0` turn them off.
5. **Level**: `mg_p` >= 0.82 *sharp*, >= 0.45 *likely*, else *unsure* (`field/merged.py:128`; three levels since
   merged11t). Withheld levels: *noedge* (no measurable edge tile), *overnoise* (no edge and RAW noise above the fit
   range, Noise Ceiling), *nodata* (`field/cppmodel.py:251-285`).
6. **Fitted on**: the 835 usable rows of the 854-frame graded set (park1 era) for the main weights
   (`field/merged.py:9-11`); the two burst-term weights on the owner's pair picks (`field/regdetail.py:87`,
   `field/bandladder.py:48`). The 854 set is now retired as ground truth (B3).

Off by default: *wrong part sharp* level (`MAGPIE_WRONGPART=1`, `field/cppmodel.py:98`); User Fusion overlay
(ALGORITHMS.md:361); Edge Gated Cross (`MAGPIE_RAW_GATED_CROSS`); Occluder Rejection; Part Stage; Blur Meter;
AutoSubject; Defocus Cue (ALGORITHMS.md:377-393). Experimental pages: Model Weights, Pair Rating (Settings,
Experimental). Proposed-labelled but on: see D2 (labels to be settled).

Subject mode (M): with a selected subject, the headline is the Fusion Score on the Subject Fusion zone (the sharpest
3x3-tile zone of Subject Tiles overlapping the anchor box, Anchor Zone, `SM_V` m6), same model and cuts; the Subject
Score (`cppmodel.classify_subject`, cuts 0.80 / 0.50) is the fallback (`field/cppmodel.py:291`; ALGORITHMS.md:62-65).

### B2. Version constants

The table "Current version constants" above (all verified at HEAD).

### B3. Data sets and ground-truth policy (owner decisions, 2026-10-17)

From `notes/2026-10-17-nn-training-data-handoff.md` (sections 1-2, 6):
- **Pair ratings are the ground truth.** Owner: "skip the old 854 image set, drop its ratings entirely. Rely on the
  sharpness data that we got from the pair ratings". The 854-frame graded set is retired: no training, tuning or
  reporting on it.
- **Set H**, high-ISO focus stacks (2026-10-14): 22 bursts, 1855 rows, all ISO >= 6400, about 6 scenes; human pairs.
  Separate agent physical labels exist (blur disc from focus geometry), auxiliary only.
- **Set C**, card focus stacks (shot 2026-10-16, rated 2026-10-17): 45 items (43 rated), 11 scenes, one lens,
  ISO 100-25600; gap-mode rows (6 answers per burst after the rerate) and 6 fully rated bursts; 5 two-subject bursts
  excluded by the owner. Never used in any fit.
- **Set P**, AF-pulse field bursts: 19 items, 12 usable (7 excluded by the owner as muddy / no data); for ranking only,
  never for the absolute level.
- **Set N**, near-miss grades (2026-10-12): 200 graded frames, 13 bursts; human absolute grades, allowed.
- The R52_0012..0024 burst labels are human ordinal labels, a check only.
- Evaluation rule: pair agreement per set and ISO band, bootstrap and leave-out by scene; gap rows are biased toward
  easy pairs and were chosen by Band Ladder.
- Baselines on the pairs (handoff section 5, measured): Band Ladder C 93.8 %, H 92.3 %; Fusion Score on the judged crop
  C 79.8 %, H 68.9 %.
- Card frames of sets C and P were copied, whole bursts, to external storage (2014 CR3 files, SHA-256 verified); the
  card stays untouched (handoff "Raw-frame location").

### B4. Subject and tracking state

- Detector: YOLO11m-seg (`field/subject.py:196` `UNTAGGED_MODELS`), runs only on demand (T, AutoSubject), never in the
  default pass. Viewer default mode `fast` (ncnn fp16 on GPU, else the INT8 model on CPU) (`af_viewer.py:8083`,
  `field/engines.py:57-66`); `af_field.py` and the module default to `exact` when unset (`field/subject.py:199-202`).
- Fast vs exact (reference = exact mode, a model, not human labels): fast keeps the subject on 99.5 % of frames but
  changes the Subject level on 8.6 %; a 1-px mask change alone moves 4.2-4.7 %. Decision: keep fast; parked
  (`notes/2026-10-17-away-run-plan.md` Results; `notes/2026-10-17-parked-subject-level-stability.md`).
- Trackers: Detector Tracker (`combined`) with the networks on, else Template Tracker (`classic`); Landmark and Pan
  Diff experimental; Crawl deprecated, hidden (`field/track.py:84`, `af_viewer.py:3275-3285`, ALGORITHMS.md:111-116).
  Nearest Subject picks the instance; Anchor Zone picks the zone.
- Recent speed work on the track (bit-identical): second detector session, detector warm-up when idle, burst
  measurements in the analysis pool, one-pass C luma kernel, C++ subject measurement kernels in sharplib, SIMD
  track-peaks kernel. Bird burst of 50 frames: 33.95 s -> 16.5 s median track wall
  (`notes/2026-10-17-away-run-plan.md` Results; `notes/2026-10-17-hawk-browse-handoff.md`). Switches:
  `MAGPIE_DET_SESSIONS`, `MAGPIE_DET_WARM`, `MAGPIE_TRACK_POOL`, `MAGPIE_SUBMEASURE`.

### B5. Speed state and open speed items

- Merged: the items in B4, plus demosaic filters only on the sites that use them and in-place tone mapping (pass 1
  instructions -7.9 %, -10.3 %, -1.15 %) (`notes/2026-10-17-hawk-browse-handoff.md` table).
- Not merged, owner decision needed: zoomed-view prefetch (held-key full paints p50 205 -> 46 ms, up to 900 MB of
  bitmaps); lossy track options (reuse the tracker's detection: faster but lost 10 Subject masks on one burst; smaller
  detector input: diverged) (same notes).
- Open findings: `libboxkern` ring/box Laplacian differs from numpy by up to 9.6e-9 (rule 9 says bit-identical);
  `/api/track` before a folder settles can differ run to run (hawk handoff "Findings to follow up").

### B6. Open and parked items

- Parked 2026-10-17: Subject level stability under small mask shifts (plan: a jitter-stable zone choice).
- Parked 2026-10-15: high-ISO noise research (`notes/2026-10-15-parked-noise-research.md`).
- Parked 2026-10-11: full RAW pipeline for viewing / detection / tracking.
- Parked 2026-10-07/08: Defocus Map (code kept, used for no level); JPEG-guided RAW masks; blind rater.
- Parked 2026-10-06: TAPIR point tracker; 2026-10-03: motion tracker without a seed (the Motion Seed shipped later).
- Open for the owner (away-run note): restart the live viewer for the speed-ups; rerate three AF-pulse bursts so set P
  can go to the trainer; loading-spinner minor items W1 (176 ms blink between seed and track), O1 (target-mask size
  label visible in blind mode).
- NN sharpness scorer: training data handed off (handoff note); not in the runtime.

### B7. Recently removed or retired

| What | When | Evidence |
|---|---|---|
| ResFiLM neural ranker (module, Library View row, `rf_*` fields) | 2026-10-17 | 216f766 / fdef109 |
| Clustered multi-point AF zone mode; no-target frames unrated | 2026-10-17 | 0d61da7 (CACHE_V c15, GATE_V g15) |
| Body-constant noise fallbacks (per-frame noise only) | 2026-10-17 | 18cb712 (GATE_V g14, track t21) |
| 854 graded set as ground truth | 2026-10-17 | handoff note section 1 |
| The *soft* level (three levels) | 2026-10-13 commit, decision recorded as 2026-10-15 | c0d36ca / 8ee8074 (merged11t) |
| Noise Gate and Noise Anchor; JPEG features out of the CR3 score | 2026-10-11 | 971db56 / 5ba7c78 (merged10, GATE_V g8) |
| Automatic *wrong part sharp* level (now opt-in) | 2026-10-10 | cc9394a / f8846a9 |
| Point Tracker (t11), Target and Eye trackers (t15), Mask Check and Box Ellipse (t14) | early October | `field/track.py:80` comment |
| python and numpy box backends (sharplib required) | 2026-10-03 | e515d53 / 29206fa |
| Camera and Hybrid subject sources; AF+Subject page mode | 2026-09-28 / 2026-09-27 | FOCUS-MODEL.md:655-673, :888 |

## Not checked

- Hover tips and help text inside `viewer/index.html` against KEYS.md (no control-chain sweep this time).
- USER-GUIDE.md prose outside the keyword hits (code-io covered keyword matches, not every sentence).
- `docs/research/*` beyond the keyword sweep (it is a frozen research record).
- Runtime behaviour of anything (no woodpecker runs).
- Whether each 2026-10-16 checkpoint finding is fixed line by line.
