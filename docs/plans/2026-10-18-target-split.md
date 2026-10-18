# Target split plan: AF box reading and Subject reading as two parallel pipelines

Date 2026-10-18. Author sparrow, for magpie. Base: main at `cbbcf03`. Planning only, no production code.
Line numbers are from `cbbcf03` and drift; re-grep before editing.

## 0. Owner rule and decisions

"The AF box and subject box workflows must go through the same ratings, but they must be parallel and not interlinked with each other. Both have the same functionality. As little entanglement as possible."

1. AF box mode always scores the camera AF box. Subject mode scores the subject zone. Both readings run the full pipeline (Stage A burst-centred C, Green Detail and Band Ladder over the burst, Stage B, levels, caps, rank in burst, motion and Blur Meter, library view). The rating mode only picks the active reading.
2. Rating panel SHARPNESS rows: AF box first, Subject second, fixed order. The active one in its level colour, the other gray. Header, rank and motion row follow the active one.
3. The canvas subject overlay follows the S key (off / box / outline) in both modes, gray when the subject is not the rating target. The A key toggles only the AF box. No detector-box fallback just because the mode is AF box.
4. AF box mode pauses new tracking and AutoSubject work but keeps finished selections (today `asMode` deletes partial auto selections from `TA.b`). The gray Subject row shows a dash where there is none.

Settled: AF mode scores the camera AF box; the T box / AutoSubject selection is the Subject target. There is no user override of the AF box.

Parallel branch `empty-target` (no-detail rule in `rawgate` features and `score_frames`) must apply to both targets: it belongs in the per-target scoring function of step S2, not in `zone_rows`.

## Structure (owner decision)

Three code files plus separate data files per target:

- `field/af_target.py`: builds the AF box target (the camera AF box) and its rows.
- `field/subject_target.py`: builds the Subject target (selection, tracker, mask) and its rows.
- one shared scoring module (`score_target`): algorithms, levels, caps, Empty Target, burst terms, rank. It takes a target and knows nothing about which kind it is.
- data files per target: score rows, Burst Registration (rgd) cache and burst statistics each in their own file per target; neither pass can write the other's file.
- guard script `tools/check_targets.py`, run like `check_imports.py`: fails when `af_target` imports `subject_target` or the reverse, or when either writes the other's data files.
- one-time migration: rebuild today's mixed rows from the clean AF reading plus the existing selections; `tracked.json` selections stay.

## a) Entanglement inventory

Root cause: `zone_rows` (af_viewer.py:4258-4339) rewrites the selected frame's row in the shared row table into a "single AF box" frame measured on the Subject Fusion zone. After that every consumer of the table sees the zone value as if it were the AF box value. Everything below is a consequence or a second mixing point.

### a1. Where the subject reading overwrites the AF reading (server)

| # | Where | What mixes |
|---|---|---|
| 1 | `zone_rows` 4258-4339, called at af_viewer.py:2745 (`_rgd_pass_once`) and 2980 (`Store.score`) | Replaces the AF row of every selected frame with the zone row. No AF row survives for those frames. |
| 2 | `zone_merged` 4097-4173 | Read-time merge puts zone values over the AF values for selected frames; pending / unrated states of the zone leak into the AF row. |
| 3 | `rawgate.burst_keys` 710-724 and `score_frames` 727+ (`single` / zone treatment, `NO_TARGET_WHY` at 30) | The "+0.5" group: zone frames and non-zone frames share one burst grouping, so merged12 per burst group mixes the two readings and a frame without a selection is ranked apart from the zone frames inside the same score call. |
| 4 | `regdetail.pass_jobs` 436, `settle` 497, `key_of` 689, `apply` 719 (`has_zone`, `burst_keys`) | Green Detail and Band Ladder run once; the Burst Registration cache is keyed by reference signature, `sig#zone` for zone frames. One term set per frame, no target dimension. |
| 5 | `STORE.rgd` (keyed (dir, file)) | Single store for both targets; a zone result overwrites the AF result for the same frame. |
| 6 | `Store.score` 2971-3073 | Ranks in burst, burst stats, levels and bursts computed over the mixed table (zone rows and AF rows in the same ranking). |
| 7 | `rescore` 571, `source_levels` 629 (`LEVEL_KEYS` box.yolo, sub.yolo, mix.yolo) | The page asks for `box.yolo` and, in selected bursts, receives the zone's value because the server row is the zone row. |
| 8 | `_rgd_pass` 2700, `_rgd_pass_once` 2716-2814, `zones_changed` 2877, `_score` 2899, `zgen` / `zdone` | One pass and one generation counter pair for both; a selection change re-runs the whole folder scoring. |
| 9 | `track_burst` 4401-4654, `af_p` / `af_level` at 4635-4636, `af` / `ov` / `iou_af` from `mbox` / `af_boxes` at 4590-4638 | Reads the AF level and AF p from the zone-overwritten `fmap`, so the stored `af_level` / `af_p` in `tracked.json` is the zone's value for frames that were scored on the zone. |
| 10 | `tracked_remeasure` 3442, `tracked_folder` 3400, `tracked_overlay` 4025-4094, `anchor_of` 4342, `selected_frame` 4190 | Same source for `af_box`, `af_level` and the anchor; the overlay shows the zone row. |
| 11 | `libview_basis` 4210 and `get_libview_rows` 6927-7070 (`mgx`, `peers`, `rgd`) | Library view in AF mode reads the zone `mgx` for selected frames; peers and Green Detail come from the shared `STORE.rgd`. |
| 12 | libview heat ~6890-6925, `get_libview` ~6498-6535 | Heat map built on the shared rows. |
| 13 | `_lens_floor` 5961-5985 | Counts zone frames as AF-box samples in the lens floor (CAL_V input). |
| 14 | swatch 1213, `get_subject` 5245, `get_defocus` ~5872, `get_blur` 5303, `motion_seeds` / `motion_cands` | Read the row table for the "AF" side without knowing the row was replaced. |
| 15 | `field/track.py` `measure_zone` 2093 (stores `fa_sm_row`), `json_row` 2080, `ROW_KEYS` 1936, `measure` 1957 | The entry carries zone-alone fallback values next to the AF fields; the fallback is shown as if it were the burst value when the zone burst is not registered. |

### a2. Where it mixes in the page (`viewer/index.html`)

| # | Where | What mixes |
|---|---|---|
| 1 | `projectFrame` / `projectBurst` 6470-6498, `taShown` / `taShownOf` 6458-6459 | Picks the shown row by mode and by "selected", then swaps in the tracked values; one projected value per frame. |
| 2 | `setRating` 6516-6532 and the rating switch at ~13390, ~13838, ~13953 | Mode switch re-projects everything from one source; mode query strings (`rmode=box|sub`) at ~7992, 8006, 11066, 12291, 12551 and others pass the mode to endpoints. |
| 3 | `ratingSect` 8144-8188 | One SHARPNESS row; no fixed AF / Subject pair. |
| 4 | `drawFrame` fallback box 7610-7650 | In AF mode with no AF box the page draws the detector box as a fallback. Decision 3 removes it. |
| 5 | `asMode` 10545-10552 | Deletes partial auto selections from `TA.b` when AF mode is entered. Decision 4 removes this and pauses new work instead. |
| 6 | `tkOf` / `tkShown` 10665-10680, `_afb`, `_trk` | One tracked-entry accessor, mode-dependent. |
| 7 | `subjFetch` 7471, `outlinePending` 7454 | Subject overlay data tied to the rating mode. |
| 8 | `afPanel` / `warnOf` ~7860-7950, `motionCell` and `onSub` consumers ~12890 / 12988 | Read the projected value; not yet individually verified (see risks). |

### a3. Cleanly separate already (keep)

Detector, AutoSubject and tracking measurements (`track.measure`) are per-selection and independent of the AF reading. The `tracked.json` geometry (`box`) is target data of the Subject side only.

## b) Data model after the split

### b1. Two row sets, one pipeline function

- `score_target(folder, target)` where target is `af` or `sj`. It runs the full chain: `B.analyse`, `rawgate.score_frames` (merged12 per burst group), `regdetail.apply`, `rescore` / `source_levels`, `B.verdicts`, `B.summarise`, ranks. The empty-target no-detail rule lives inside it and applies to both.
- `af` set: rows measured on the camera AF box. `zone_rows` is never applied. This equals today's AF table for frames without a selection, now for all frames.
- `sj` set: rows measured on the Subject zone for frames that have a selection. Frames without a selection are unrated (`NO_TARGET_WHY`) and dropped from the burst grouping. The +0.5 group disappears; `burst_keys` takes one target.
- The two sets share only the decoded frames and per-frame raw features (not target dependent), and the burst partition (by capture time).

### b2. Keys and level naming

- `STORE.rgd[(dir, file)]` becomes `STORE.rgd[(target, dir, file)]`; the Burst Registration cache keeps its reference-signature key (zone frames already carry `#zone`, AF frames the plain signature), so no collision, only the STORE index changes.
- Generation counters: `zgen` / `zdone` stay for the subject pass; the AF pass has no zone generation and is not re-run on a selection change.
- Level keys: `LEVEL_KEYS` keeps `box.yolo`, `sub.yolo`, `mix.yolo` as today for the page's own blend and the existing Fusion semantics. The subject reading is served separately under `fr.sj` (a sibling object, same fields as the AF row: `p`, `level`, `rank`, `n`, `why`, `mot`, `rgd`), never under `sub.yolo`. `fr.sj` absent or `null` means no selection: the page shows the dash.
- `tracked.json` entry `[p, level, rank, n, how, box, af_level, af_p, subj]`: unchanged layout. `box` is the subject geometry. `af_level` / `af_p` are filled from the `af` set (clean AF value, no longer the zone's). `p`, `level`, `rank`, `n` stay the zone-alone fallback values; the served subject reading comes from the `sj` set, joined by file.

### b3. API

- `GET /api/frames` (and the library view rows) return the AF row as today plus `sj` per frame; no `rmode` is needed for the row data. The mode only decides which reading the page shows as active. Endpoints that take `rmode=box|sub` today (weightsview at af_viewer.py:7750, blur, libview) keep it as "which set to read", now an index into the two sets instead of a different computation over the mixed table.
- `zone_merged` is replaced by a plain join of the `sj` set onto the frame list (no value override).
- Library view: one `mgx` / `peers` / `rgd` per target; `rmode` picks the set.
- `_lens_floor`: reads only the `af` set.

### b4. Version constants

Principle (DEVELOPMENT.md): bump only when stored or served values change; a read-time merge or display change bumps nothing.

- `merged.MODEL_V`, `rawgate.GATE_V`, `focus_abs`, `cppmodel`, `subject`, `SM_V`, `pairscore.SCORE_V`, `RGD_V`, `BL_V`, `CAL_V`: no bump. Per-frame values for a given box are computed by the same functions. The AF value of a selected frame returns to its own value (it was contaminated before); that is a fix in how rows are assembled, not a model change.
- `CACHE_V` (af_field.py): no bump unless an on-disk cache stores assembled rows; check in step S1 whether `rgd` results persist keyed by (dir, file) only. If they do, either re-key (bump the cache version that owns them) or leave the AF entries and recompute the sj entries (they carry `#zone` signatures already).
- `track.VERSION` (t24): do not bump. A bump marks every selection stale in `tracked_stamp` and queues a full remeasure. The entry layout is unchanged; `af_level` / `af_p` of existing entries are contaminated for zone-scored frames and are refreshed by a cheap re-join (step S3), not by a remeasure.

## c) Build steps

Each step is a short sparrow job with its own check. Server first, then the page. Checks use scratch `--state-dir` and `--ratings`, ports 8101-8109. woodpecker is briefed by magpie after each page step.

### Server

- S1. Inventory-to-test harness. Add `tools/check_target_rows.py`: on a small folder of CR3 links, with a scratch state, records the AF rows and the subject rows through the current API as the baseline (frames with and without a selection). Also confirm what `rgd` persists on disk and under what key. Check: the script runs against main and prints the baseline table; nothing in the runtime changes. Result (2026-10-18): `rgd` persists on disk in `regdetail-<hash of the folder path>.json` in the state folder (`Store._rgd_cache`), keyed by reference signature, then frame signature, with `#<zone box>` appended for frames scored on a zone (`_rgd_pass_once`), so the two targets already use different keys on disk; the in-memory `STORE.rgd` is keyed (folder, file) with no target, and `_rgd_load` fills it from the plain signatures only.
- S2. Split into the three files, per-target data files and the guard. Move the AF row building into `field/af_target.py`, the selection and zone row building (today `zone_rows`) into `field/subject_target.py`, and factor the scoring chain out of `Store.score` into the shared `score_target(target)` (analyse, `rawgate.score_frames`, `regdetail.apply`, `rescore` / `source_levels`, verdicts, summaries, ranks; the empty-target rule sits here and applies to both). `STORE.rgd` keyed by (target, dir, file); the rgd cache file, the score rows and the burst statistics get one file per target (the existing `regdetail-<hash>.json` becomes the AF file); one-time migration as under Structure. Add `tools/check_targets.py`. Check: S1's harness (`tools/check_target_rows.py`): the `nosel` condition is bit-identical to the S1 baseline; `py_compile`, `check_imports`, `check_targets`.
- S3. Subject pass as its own set. `zone_rows` becomes `subject_set` (selected frames only, zone box, no +0.5 group, unselected frames unrated); `burst_keys` takes one target. `zone_merged` becomes a join; the `af` set of selected frames is now the clean AF row. `track_burst`, `tracked_remeasure`, `tracked_overlay`, `anchor_of`, `selected_frame` read `af_level` / `af_p` / `af_box` from the `af` set; existing `tracked.json` entries are refreshed by a re-join on load, no remeasure. Check: for a selected frame the AF row equals what the same frame gives with no selection; the sj row equals the baseline subject reading; ranks inside each set are per set.
- S4. API. Serve `fr.sj`; library view `rmode` indexes the set; `_lens_floor` reads the `af` set; swatch, blur, defocus and motion read the set by mode. Check: curl on `/api/frames` and `/api/libview` shows both readings on a selected frame; switching `rmode` changes only which set is read; the lens floor ignores zone frames.
- S4 done (see ARCHITECTURE.md, "Two readings per frame"). S5 server side done: `POST /api/ratemode {mode: box|sub}`; the page must call it from `asMode` (step P4).
- S5. Pause semantics server side. AF mode flag stops new tracking and AutoSubject work but keeps finished selections; no deletion of partial ones. Check: toggling the mode leaves `tracked.json` entries intact (diff before and after).

### Page

- P1. Projection. `projectFrame` / `projectBurst` produce two readings per frame (`af`, `sj`) and mark one active; `taShown` / `tkShown` read from the active one. No mixing of values.
- P2. Rating panel. `ratingSect` renders the two SHARPNESS rows, AF first and Subject second, active in level colour, other gray, dash when absent; header, rank and motion row follow the active one.
- P3. Overlay. Subject overlay follows S (off / box / outline) in both modes, gray when inactive; A toggles only the AF box; remove the detector-box fallback in `drawFrame`.
- P4. `asMode`. Stop deleting partial auto selections from `TA.b`; pause new tracking and AutoSubject; update hover tips with the hotkeys (S, A) and `docs/viewer/KEYS.md`, `USER-GUIDE.md`, `ALGORITHMS.md` (target split diagram, glossary row).
- P5. Library view and weights page: both readings available, the mode picks the set; blind mode still hides scores (also the gray row).

Each page step: extract the page script and `node --check`, headless Chrome screenshots at 1920x1080 for both modes on a frame with and without a selection.

## d) Risks

1. Existing `tracked.json`. `af_level` / `af_p` of frames that were scored on the zone are contaminated. The plan refreshes them with a re-join on load (S3), not a version bump, so selections stay current. A bump of `track.VERSION` would mark every selection stale and queue remeasure for the whole library; avoid it.
2. Caches. `STORE.rgd` has no target in its key; `rgd` persistence on disk must be checked in S1. The Burst Registration cache is keyed by signature and `sig#zone`, so it separates targets already; confirm no entry is written under the AF signature by a zone job.
3. Cost of scoring two row sets. The AF pass is the existing full-folder pass. The subject pass covers only frames with a selection, usually a small fraction, so the extra cost is small, but Green Detail and Band Ladder re-run for the zone burst (already true today). Cap: no subject pass when no selections exist. Measure with the S1 harness before and after (wall time of the first pass, with `time`).
4. Behaviour change for users: in selected bursts the AF value shown changes from the zone value back to the true AF value; the AF ranks of selected bursts change. This is the intended fix but will look like a regression on a diff of old and new library views.
5. Ranking inside a burst now excludes frames of the other target; bursts of 2 frames with a single selection have no subject rank. The page must show the dash, not a fabricated rank.
6. `empty-target` branch conflict: it edits `rawgate` features and `score_frames`; S2 moves the call path. Merge the empty-target branch first, then rebase S2 onto it, or apply the rule in `score_target` and drop the duplicate.
7. Pages not read in detail: `afPanel` / `warnOf`, `motionCell`, `onSub` consumers and the Settings rating row (~13390). Step P1 starts with a grep of every reader of the projected value before changing it.

### S3 migration note (checked in S4)

S3 saw the AF `mg_p` of R52_9748 / R52_9749 differ by about 5e-5 between a main-written state migrated by `_rgd_migrate` and a cold run. Those frames are in burst 2, which has no selection; its AF registration entry is byte-identical in the old and the migrated state file, so the migration did not change it. The drift is the reused main-written registration cache against a fresh registration (rounding of the registration work), about 5e-5 of P(sharp), harmless. The old mixed file holds no AF entry of the selected burst (its entry is keyed by the zone signature and moves to the subject file), so there are no stale AF entries of selected frames to drop. No change made.
