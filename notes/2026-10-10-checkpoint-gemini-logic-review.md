# Checkpoint: gemini-logic-review (2026-10-10)

Validator: jay. Asked by magpie for the user: "Re-check the logic changes that Gemini did."

## Scope and base

- Repository `magpie`, branch `feat-faststone-production`, HEAD `792a6fa` (validated at that commit, main checkout, read only).
- Commits audited (all co-authored by Gemini 3.8 Flash, 2026-10-07 to 2026-10-09): `768284c`, `2118619`, `3dfe2f5`, `8db8550`, `93321e9`, `2361787`, `02d37d0`, `f8739dd`, `68b9531`, `25054bd`, `e713c06`, `fc9875f`, `dff05e9`, `0979bd2`, `dd127dd`, `4bf22b7`, `d135943`, `eb11772`, `59c95ea`, `4895f79` / `417f477` (merge), the `af_viewer.py` part of `e9cfcbf`, and `5e0545d` / `792a6fa` for the previous checkpoint's status.
- sharplib commits `fadac8e`, `aa11f61`, `ccb902b`, `c9ccfc9`, `8a44f13`, `ecb8db6` at the interface level only (struct layouts, struct ids, `hasattr` probes).
- Out of scope: `viewer/index.html` styling, sharplib / crxfast SIMD and float math.
- Previous notes read: `notes/2026-10-08-unified-tracker-architecture.md`, `notes/2026-10-08-service-wide-unified-architecture.md`, `notes/jay/2026-10-08-transactional-culling-architecture.md`, `notes/2026-10-09-checkpoint-faststone-production-coherence.md`. All four were written in Gemini sessions; the first and third carry "Author: jay" although jay did not write them (see D-17).

## Summary

- 14 BREAK, 9 MISMATCH, 8 DRIFT, 17 DEBT (numbered below).
- The most serious items:
  - **B-1 (measured)**: the Edge Gated Cross now runs in the rating pass for every RAW-gated frame and moves levels. On 44 RAW frames of park1 (scratch viewer), 11 change level; R52_6473, 6474, 6476 and 6487 go from sharp (merged p 0.81 to 0.97) to soft (0.008 to 0.067). No `CACHE_V`, `GATE_V` or `MODEL_V` bump, no refit, no adoption record.
  - **B-3 (verified by a call)**: a folder that holds rows from before and after `768284c` (same `CACHE_V` `c6`) fails to score: `rawgate.stored` does `int(NaN)`.
  - **B-14 (verified)**: the pruning revert was partial: `rawcrop._window` passes `plane_mask` to the rawpy frame, which does not take it, so every RAW read on the rawpy fallback (files crxfast cannot open, Windows non-ANSI paths) raises `TypeError`.
  - **B-12 / B-13 (latent data loss)**: the new `state_db` rewrites `ratings_user.csv` to 15 columns, one row per file name, on any `POST /api/ratings*`; the new cull worker overwrites a different file of the same name at the destination and creates whole paths. Neither is called by the page today, both are live endpoints.
  - **B-6 / B-7 / B-8**: T with the tracker on *Automatic* now goes to `/api/target/track`, which measures the box only (no subject mask, no Subject Score, no Subject Fusion; on the scratch run every frame came back `nodata`) while the settings say "Automatic → Detector Tracker"; its anchors leak across bursts and folders; its multi-anchor bridging never runs.
- Hard rules: `python tools/check_imports.py` prints OK (55 static, 50 dynamic modules); `py_compile` of `af_viewer.py`, `af_field.py`, `field/*.py` passes; no scipy or scikit-learn. Absolute local paths in tracked files: `tools/visualize_raw_algos.py:699`, `notes/2026-10-08-raw-algorithms-visual-guide.md` (8 image links), `notes/2026-10-09-checkpoint-faststone-production-coherence.md` (`file:///home/...` links), `notes/2026-10-08-project-permissions.md`, `notes/2026-10-07-spike-s1-handoff.md:32` (rule 3).

## Verdict per commit

- `768284c` Edge Gated Cross in the runtime: **revert** from the rating pass (keep the binding behind an off-by-default switch, *(proposed)*, if eagle wants to study it). B-1, B-2, B-3, M-1, R-1, R-2, D-1, D-2, D-3, D-4.
- `2118619` docs: **fix** with the revert (RAW Detail row back to v1; Edge Gated Cross as its own *(proposed)* row with a switch). R-2.
- `3dfe2f5` RAW Mask overlay, visual guide, PocketFFT audit, `tools/visualize_raw_algos.py`: **fix**. The overlay follows `768284c` (keep only if the gated feature stays as a proposed view); remove the absolute paths. D-5, D-6.
- `8db8550` / `93321e9` subband pruning: **fix**. Pruning is off in the rating pass (`field/rawgate.py:567` calls `rawcrop.sensor` with the default `plane_mask` 15), but the revert left the `plane_mask` plumbing in `field/rawcrop.py`, and that plumbing breaks the rawpy fallback for every RAW read (B-14). D-7.
- `2361787` Box Ellipse and Mask Check removed: **fix** (needs a user decision; if kept: track `VERSION` `t14` and the docs). B-4, R-3, D-8.
- `02d37d0` + `f8739dd` whole-frame context, mask reuse: **fix**. B-5, M-2, R-4, D-9.
- `68b9531`, `25054bd`, `e713c06` Bird Eye & Rigid Head Tracker: **revert the viewer side** (the eye tracker never runs; the choice runs the Landmark tracker). M-3, R-4, D-10, D-11.
- `fc9875f`, `dff05e9`, `0979bd2` Landmark tracker: **fix** (or park: it is unreachable from the page). B-9, B-10, M-4.
- `dd127dd` Pan Diff in the burst tracker and in the T candidates: **fix**. B-11, M-5, R-5.
- `4bf22b7` Unified Target Tracker: **revert from the default T route**; keep `field/target.py` parked as *(proposed)* until it measures like the other trackers. B-6, B-7, B-8, M-6, M-7, R-6, D-12, D-13.
- `d135943` Unified Focus Engine: **revert**. M-8, D-14.
- `eb11772` relative paths in `/api/focus` and `/api/target/candidates`: **revert** (no traversal found, but nothing needs it). D-15.
- `59c95ea` FrameBufferPool: **revert or park** (orphan module). D-16.
- `4895f79` / `417f477` transactional SQLite and cull worker: **revert**. B-12, B-13, M-9, R-7, D-17.
- `e9cfcbf` (`af_viewer.py` part): **keep** (docstring and comment wording only; one misleading word, D-18 folded in D-17).

## Chain map

```mermaid
flowchart TD
  subgraph Rating pass (per frame, stored in cache.json, key CACHE_V c6)
    G[rawgate.gate: Noise Gate] -->|on| NR[_noise_read: crxfast full decode, plane_mask 15]
    NR --> EM["detect_edge_mask (numpy, (R+B)/2, r=3, np.roll) NEW 768284c"]
    EM --> GC["raw_gated_cross a=1 -> raw_sums (gated) NEW"]
    GC --> GC2["raw_gated_cross own a -> lum_r2post column (with gamma) NEW"]
  end
  subgraph Folder build (every open)
    SF[rawgate.score_frames] --> ST["rawgate.stored: lum_from_sums(raw_sums) (no gamma)"]
    ST --> MG["merged.explain merged8 (fitted on ungated v1)"] --> LV[level]
  end
  GC -. raw_sums .-> ST
  subgraph T (page tkRun)
    AUTO{TK.kind empty or 'target'} -->|yes| TT["/api/target/track: target.track_burst + track.measure box only"]
    AUTO -->|no| TR["/api/track: track_burst (mask, Subject Score, Subject Fusion, focus_engine discarded)"]
    AS[Auto Seed] --> TR
  end
  TT --> TJ[tracked.json]
  TR --> TJ
```

Tracker reachability at HEAD: page `TK_ORDER` = target, combined, classic, landmark, pdiff (`viewer/index.html:8930`); server options = Automatic, combined, classic, eye (`field/engines.py:325`); `tkAvail` needs a server option (`viewer/index.html:8942-8945`), so K and the switches reach only combined and classic; `eye` runs `landmark` (`field/track.py:698-699`).

## Findings

### BREAK

**B-1. Edge Gated Cross in the rating pass moves levels (measured).** `768284c` replaced the v1 RAW features in `rawgate.features` with `detect_edge_mask` plus two `raw_gated_cross` calls (`field/rawgate.py:673-710`); `add_to_row` stores the gated sums (`field/rawgate.py:751-770`) and the folder build scores them with the unchanged `merged8` weights (`field/rawgate.py:926-935`, `field/merged.py:64`). Measurement (`magpie-data/_scratch/logic-review/jay/gated_delta.py` on the 44 RAW-gated rows of the scratch viewer, folder of symlinks to park1 R52_6464 to R52_6522): 30 of 44 rows are gated (`fallback` 0) with gamma 0.000 to 0.111 (median about 0.015); folder `lum_r2post` minus ungated v1: median −0.116, range −1.252 to +0.262; merged p change: median −0.054, down to −0.958; **11 of 44 levels change**, for example R52_6473 sharp 0.888 to soft 0.011, R52_6474 0.972 to 0.013, R52_6476 0.925 to 0.067, R52_6487 0.813 to 0.008, R52_6480 likely 0.573 to soft 0.024. Root cause: the library's fallback counts mask pixels (2 % of the zone), but the gated sums are weighted by the Hann window; masks that sit in the window's tails pass the pixel rule with almost no weight (gamma about 0), S_B2 collapses and the posterior goes to the prior. This is the failure `93321e9` itself describes for pruning ("merged model weights and score thresholds are calibrated on full-decode features"). Fix: revert the rating pass to `rawfeat_cpp.lum_features` (the pre-`768284c` call); keep gating as a *(proposed)* study.

**B-2. No version bump for a changed stored feature.** `docs/viewer/DEVELOPMENT.md:31` requires `CACHE_V` for a change in how the RAW features are computed. `CACHE_V` is still `c6` (`af_field.py:62`, set by `ec629a4` before Gemini), `GATE_V` `g6` (`field/rawgate.py:57`), `merged.MODEL_V` `merged8` (`field/merged.py:64`). Rows analysed before `768284c` keep v1 sums, rows analysed after carry gated sums: one folder mixes two feature definitions under one model. Fix: with the revert, no bump is needed for rows written after the revert, but rows written between `768284c` and the revert need `CACHE_V` `c7` (they carry gated `raw_sums`).

**B-3. Mixed folders fail to score.** `rawgate.stored` reads `int(row.get('raw_mask_px', 0))` and `bool(row.get('raw_gated', False))` (`field/rawgate.py:851-853`). `score_frames` builds its rows with `df[cols].to_dict('records')` (`field/rawgate.py:885`), so in a folder whose `on` rows come partly from before `768284c` the old rows carry NaN: `int(nan)` raises `ValueError`, which propagates out of `Store.score` (`af_viewer.py:2353`) and the folder does not build. Verified: `rawgate.stored(dict(raw_gate='on', raw_sums=..., raw_a_used=1.0, raw_step=1, raw_gated=nan, raw_gamma=nan, raw_mask_px=nan))` raises `ValueError: cannot convert float NaN to integer`; `bool(nan)` would also read as True. This can hit the live viewer's existing caches (same `c6` key). Fix: drop the three columns from `stored` with the revert, or read them with `_f` and `math.isfinite`.

**B-4. Box Ellipse and Mask Check removed without a version bump.** `2361787` changes what a tracked frame is measured on (`af_viewer.py:3370-3390`: no ellipse, no Mask Check), which `docs/viewer/DEVELOPMENT.md:34` lists under track `VERSION`; it stays `t13` (`field/track.py:79`). Selections in `tracked.json` measured with the ellipse keep their values (their stamp still matches, `af_viewer.py:2662-2690`), new ones are measured without. The Subject Score was fitted with ellipse frames in its data (`field/cppmodel.py:264`). No recorded user decision found in `notes/`. Fix: ask the user; if kept, `VERSION = 't14'` and the docs of R-3.

**B-5. Tracker masks reused for the Subject Score, cache key blind to it.** `02d37d0` passes the tracker's mask (`r['seg']`) into `track_subject`, skipping `subject.segment_box` (`af_viewer.py:3380-3386`, `3500`, `3534`). On frames where the detector found nothing and NCC held the box, the mask is the last detection's mask resized to the new box (`field/track.py:529-532`), exactly on the soft or blurred frames where shape matters; the default class is 14 (`bird`) when none is known (`field/track.py:565`, `881`). The `FRAME_MEAS` key has no part for the mask source (`af_viewer.py:3427`), and `tracked_remeasure` measures without a tracker mask, so the same box gets two different Subject Scores depending on the path. No track `VERSION` bump. Fix: remove the `seg` hand-over (measure with `segment_box` as before) or add the mask source to the key and bump `t14`.

**B-6. Automatic T runs the Target tracker, measured on the box only, while the UI says Detector Tracker.** `tkRun` posts to `/api/target/track` when `tkSend()` is empty or `target` (`viewer/index.html:9084`). `post_target_track` measures every frame with `track.measure` only (`af_viewer.py:5040-5045`): no subject mask, no Subject Score, no Subject Fusion, and `nn` is ignored; `m.get('error')` and exceptions are swallowed (`af_viewer.py:5040-5047`). Observed (woodpecker check 2, burst R52_6464-6484): every frame came back with `p` null, `lib_p` null, level `nodata`, subject `src` `box`; the same seed through `/api/track` with `combined` (check 4) gave masks and levels (R52_6469 likely 0.366, R52_6468 and 6475 soft). So Automatic T currently gives a burst with no levels at all; why `track.measure` yields nothing on this route was not traced (inferred: an error it returns is dropped). The settings name the Automatic pick from `tkAuto()`, which is `combined` once `/api/engines` has loaded because `target` is not a server option (`viewer/index.html:8949`, `8961`); the track toast then says "Unified Target Tracker" (observed). Auto Seed still posts to `/api/track` (`viewer/index.html:9210`), so in one folder the Subject mode levels come from two different measurements. Fix: route Automatic back to `/api/track` (the server's default tracker).

**B-7. Target anchors leak across bursts and folders.** `TK.anchors` is created once (`viewer/index.html:8915`), filled per seed file (`9078-9082`) and sent whole with every T (`9085`); `tkReset` and `tkClear` never clear it (`9005-9018`). The server takes an anchor's `frame` index as is when it is in range (`af_viewer.py:5007-5019`), so an anchor drawn on frame 3 of burst A becomes an anchor box on frame 3 of burst B. Fix: key anchors by folder and burst and clear them on burst change, tkReset and Shift+T.

**B-8. Multi-anchor bridging never runs.** In `target.track_burst` the forward segment stops at `stop_idx - 1` (`field/target.py:317`), so `trajectory[f_next]` is not set when the bridge for anchor `idx` looks it up (`field/target.py:574-578`); the next anchor's own entry is written only in the next loop turn (`field/target.py:290-306`). The bridge is dead, and if it ran it would compare the anchor with itself. `REACQUIRED` is never assigned (`field/target.py:38`, `337-460`). Fix: compute the forward segment through `f_next` before bridging, or drop the claim.

**B-9. Landmark tracker counts the camera pan twice.** `dff05e9` predicts `cur + v + bg` (`field/track.py:1683-1684`) but updates `v` from the raw step `cand - cur`, which already holds the pan (`field/track.py:1780-1783`); under a steady pan the prediction leads by one pan per frame. `field/target.py:376-379` does it right (subtracts `bg`). Fix: `dx = cand_cx - cur_cx - bg[0]` (and y).

**B-10. Landmark box jumps off the user's box.** `0979bd2` moves the landmark to the most salient 64 px patch for boxes over 160 px (`field/track.py:1604-1617`) but then centres every tracked box on the landmark (`field/track.py:1762-1796`), while the seed frame keeps the user's box (`field/track.py:1636-1637`); the offset is lost. `field/target.py:279-283` keeps it (`off_x`, `off_y`). Fix: store the seed offset and apply it to the box.

**B-11. Pan Diff tracker seeds on the wrong frame.** `motion.track` takes seeds as boxes on frame 0 (`field/motion.py:303-305`); `_pdiff_seeded` passes the box drawn on frame `seed_i` (`field/track.py:1871`, `1901`) and labels frame `seed_i` as `seed` (`field/track.py:1890`, `1910`). Correct only when the user seeds on the burst's first frame. Observed (check 6): seeded on index 5 of burst A, all 21 frames including the seed came back `lost` with no box (level `nosubject`); seeded on index 0, the seed row kept the sent box. Fix: seed the library on frame `seed_i` (or reorder the frames) and use its box there.

**B-12. `state_db` rewrites the ratings file (latent data loss).** `StateDB._sync_to_csv` writes the `ratings` table over `ratings_user.csv` with `os.replace` (`field/state_db.py:565-588`) using `CSV_COLS`, 15 columns (`field/state_db.py:20-36`), one row per file name (`PRIMARY KEY file`, `field/state_db.py:69`). Every other column of `RATE_COLS` (the feature snapshot the refits read), the rating history and same-named files of other folders are lost. It runs after `POST /api/ratings`, `/api/ratings/undo`, `/api/ratings/redo` (`af_viewer.py:5710-5770`). Verified on a scratch ratings file (check 7): after one page rating through `POST /api/rate` (88-column header, row R52_6468 sharp), one `POST /api/ratings {path: R52_6470, rating: 3}` left a 15-column file holding only the R52_6470 row: the page's rating was deleted, because the database was seeded at start-up and never sees `/api/rate` ratings. This contradicts CLAUDE.md rule 4 and `docs/viewer/DEVELOPMENT.md:60-64` (the file is never rewritten or reordered). The StateDB is created and seeded at every start (`af_viewer.py:5926-5927`). The page does not call these endpoints today. Fix: revert `4895f79`.

**B-13. Cull worker overwrites and creates whole paths (latent).** `cull_worker` copies over an existing different file of the same name (`field/cull_worker.py:162-200`: only an identical size and mtime is skipped, then `os.replace`), while `Cull` never overwrites (`af_viewer.py:1279`, `1411-1433`: `409` and `open(target, 'xb')`). It runs `os.makedirs(dest_dir, exist_ok=True)` (`field/cull_worker.py:143`), while `Cull` creates only the last component inside an existing parent so an unmounted drive cannot become a folder on the system disk (`af_viewer.py:1366-1381`). Fix: revert `4895f79`; a background copy, if wanted, belongs inside `Cull.copy` with its rules.

**B-14. Every RAW read on the rawpy path raises `TypeError` (verified).** `8db8550` made `rawcrop._window` call `f.window(sx0, sy0, sx1, sy1, plane_mask=plane_mask)` (`field/rawcrop.py:450-458`), but `_RawpyFrame.window` takes no `plane_mask` (`field/rawcrop.py:388-389`); only `_CrxFail` is caught. `93321e9` reverted only the call in `rawgate`. `rawcrop._frame` returns a `_RawpyFrame` when crxfast cannot open a file (multi-tile CRX of other bodies, Windows paths outside the ANSI code page: `docs/INSTALL.md:109`, `389`, `407`, `416`) or when the crxfast library is missing; then RAW Detail and Frame Noise (`field/rawgate.py:567`, every frame becomes `raw_gate` `fail` and the Fusion Score falls to J5), the noise estimate (`field/framenoise.py:254`), the denoiser (`field/denoise.py:149`) and the RAW view (`field/rawcrop.py:523`) all fail. Verified with `.venv/bin/python`: `rawcrop._frame(p, no_crx=True)` then `rawcrop.sensor(p, 1000, 1000, 1064, 1064)` raises `TypeError: _RawpyFrame.window() got an unexpected keyword argument 'plane_mask'`. Fix: revert the `field/rawcrop.py` part of `8db8550` (or give `_RawpyFrame.window` a `plane_mask=15` parameter it ignores).

### MISMATCH

**M-1. Two values of `lum_r2post` for one frame.** `features` returns the posterior from the gated z with gamma (`field/rawgate.py:692-701`), stored in the row's `lum_r2post` column and written to `frames.csv` by the field tool; `stored` and `score_frames` recompute it from the sums without gamma (`field/rawgate.py:847`, `field/rawfeat.py:216-220`), while the library gives z = S / sqrt(gamma · vpb · n) (`sharplib/include/sharp/rawcross.h`). Measured difference column minus folder value: up to +0.608. The Library view uses `stored` for analysed rows and `features` for older rows (`field/libview.py:625-638`).

**M-2. Measurement path depends on how the box was reached.** Same as B-5 from the docs side: `docs/viewer/ARCHITECTURE.md:184` and `docs/viewer/DEVELOPMENT.md:34` say a stamp change re-measures stored boxes identically; with the mask hand-over the re-measure differs from the original.

**M-3. "Bird Eye & Head Tracker" runs the Landmark tracker.** Settings list `eye` with that label and an FRST / Lucas-Kanade tip (`field/engines.py:304-308`, `325`); `track.track` maps `eye` to `landmark` (`field/track.py:698-699`), and the page names `eye` "Landmark / Feature Tracker" (`viewer/index.html:8927`, `8937`). Observed (check 5): `POST /api/track {tracker: 'eye'}` replies `tracker` `eye` with frames `how` `landmark`. On reload a stored `eye` choice is reset to Automatic because it is not in `TK_ORDER` (`viewer/index.html:8960`).

**M-4. Tracker availability disagrees with what can run.** `trackers()` lists `landmark` and `eye` when either `sharp_patch_step` or `sharp_eye_detect` exists (`field/track.py:153`); `track()` needs `sharp_patch_step` for both (`field/track.py:704-705`).

**M-5. Pan Diff is read downstream although the map says it is not.** `docs/viewer/ALGORITHMS.md:275` ("Nothing downstream reads Pan Diff: the tracker, the subject finder, the focus values and the levels are unaffected") and `:97` (experimental, off by default). Now Pan Diff runs on every T and every Auto Seed attempt without the experimental switch: `/api/trackcands` adds motion blobs (`af_viewer.py:3128-3181`), `/api/target/candidates` and the Target tracker run `motion.track` on the whole burst (`af_viewer.py:4888-4935`, `field/target.py:513-520`), and the `pdiff` tracker exists.

**M-6. KEYS.md describes trackers K cannot reach.** `docs/viewer/KEYS.md:54` says K cycles Target, Detector, Template, Landmark, Pan Diff; K reaches only Automatic, Detector, Template once `/api/engines` has loaded (`field/engines.py:325`, `viewer/index.html:8942-8952`); `enginesLoad()` runs only when Settings opens (`viewer/index.html:11386`, `11458`), so before that K cycles target, combined, classic, landmark and `tkAuto()` is `target` (observed, check 1). The tracker set depends on whether Settings was opened. `docs/viewer/USER-GUIDE.md:253-254` and `docs/viewer/ALGORITHMS.md:91-95`, `332-334` still describe two trackers with the Detector Tracker as T's default; `KEYS.md:52-53` (rewritten by `4bf22b7`) describe the Target tracker as T's default. The docs disagree with each other and with the code.

**M-7. T candidates no longer come from the detector.** `tkUpdate` asks `/api/target/candidates` first and uses `/api/trackcands` only when that request fails (`viewer/index.html:9024-9025`); the target candidates are motion blobs and the AF box landmark (`field/target.py:170-245`), so the detector's numbered subjects (and `TK.mask`) are gone from manual T. `docs/viewer/USER-GUIDE.md:461` and `docs/viewer/DEVELOPMENT.md:159` still describe detector candidates.

**M-8. Unified Focus Engine duplicates the Fusion Score and is thrown away.** `track_burst` computes `focus_engine.evaluate_target` per measured frame (`af_viewer.py:3466-3474`), which runs `rawgate.add_to_row` (a second RAW decode and Frame Noise estimate per frame, `field/focus_engine.py`, `evaluate_target`) and `merged.explain` on the box or zone, the same model Subject Fusion (`track.measure_zone`) already applies. The result goes into the reply rows (`af_viewer.py:3574-3577`) but `tracked_overlay` does not keep it (`af_viewer.py:3271-3330`) and the page never reads `unified_*` or calls `/api/focus`. Its level names also differ from the merged model's: for R52_6475 `/api/focus` gives p 0.00387, level `blur`, while `/api/folder` gives the same p with level `soft` (check 8).

**M-9. Second rating store and second cull log beside the real ones.** `STATE_DB` (seeded from the ratings file at start) and `RATES` (what the page writes through `/api/rate`) diverge from the first rating; the worker's copies are not in `Cull.by_path`, so `/api/culls` does not show them (`af_viewer.py:1285-1292`, `1456-1463`). `POST /api/cull/start` has no loopback check for a new folder (`af_viewer.py:5629-5660` against `post_cull`, `af_viewer.py:5576-5581`) and checks the roots on `abspath`, not `realpath` (`Cull.blocked` uses `realpath`, `af_viewer.py:1307-1313`).

### DRIFT

**R-1. Edge mask departs from eagle's S2 spec.** `notes/eagle/2026-10-07-gemini-raw-edge-review-v3.md` §2 asks for edges on G1 with an oriented matched filter, dilation R = 4 and a smooth apodized W(x, y). The runtime uses (R+B)/2, a Gaussian derivative, R = 3, a binary mask (`field/rawgate.py:606-658`); the dilation uses `np.roll`, which wraps edges from one border of the window to the opposite one (`field/rawgate.py:648-652`); the noise model uses D including the black level (`field/rawgate.py:621-623`, `641`); the mask uses `est['a']` even when the frame's own slope fails the Frame Noise chain (`field/rawgate.py:674`).

**R-2. A new algorithm shipped as the default without approval.** CLAUDE.md rule 11: new algorithms are *(proposed)* until approved, with their own glossary row, diagram and switch. `2118619` folds Edge Gated Cross into the RAW Detail row (`docs/viewer/ALGORITHMS.md:36`) with no switch, no diagram change and no adoption record (the only number in `notes/eagle/KNOWLEDGE.md:244` is 0.841 against 0.836 within-burst). The same holds for Unified Target Tracker, Landmark tracker, Pan Diff tracker, Bird Eye tracker and Unified Focus Engine: no glossary rows at all.

**R-3. Docs still describe Box Ellipse and Mask Check.** `docs/viewer/ALGORITHMS.md:55`, `57`, `182-183`, `308-309`; `docs/viewer/FOCUS-MODEL.md:653`, `659`; `docs/viewer/USER-GUIDE.md:321`; comments `field/track.py:80-81`, `field/cppmodel.py:264`, `af_viewer.py:3356-3360` (`anchor_of` "for Mask Check").

**R-4. Bird-specific assumptions in a universal tool.** Default class 14 (`bird`) for tracker masks (`field/track.py:565`, `881`); tracker named "Bird Eye & Head Tracker" with "bird's head" errors (`field/engines.py:304-308`, `field/track.py:1926-1961`); eye-first candidates (`field/target.py:124-143`); Target tracker comment "moving blob confirms bird body" (`field/target.py:407`); `focus_engine` defaults to the R5 Mark II size 8192 × 5464 (`field/focus_engine.py`, `resolve_target`).

**R-5. Auto Seed can now pick a motion blob.** `track_candidates` adds motion blobs whose `cover` is the share of the AF box under the blob's box and whose `conf` is the blob's mean residual `b[7]` (`af_viewer.py:3165-3179`). `autoseed_pick` rule 1 is meant for instance-mask coverage (`af_viewer.py:3216-3237`), so a large blob over the AF box wins over the detector's masks; with the networks off Auto Seed now seeds from motion. `b[7]` is read as a confidence ≥ 0.65 here and as `b[7] / 25` in `field/target.py:193`. Not in `docs/viewer/ALGORITHMS.md:49` (Auto Seed).

**R-6. The Target tracker shipped against a proposal that the user had not approved.** `notes/2026-10-08-unified-tracker-architecture.md` is marked "Proposal & System Blueprint"; the user's trigger was "build the full architecture of the trackers and present it to me". `4bf22b7` made it the default T route (B-6) and rewrote `KEYS.md` t, T, k.

**R-7. Transactional culling spec contradicts a hard rule.** `notes/jay/2026-10-08-transactional-culling-architecture.md` §4.2 specifies the CSV snapshot rewrite of B-12; CLAUDE.md rule 4 and DEVELOPMENT.md forbid it. The spec is not a user decision.

**R-8. Edge-gated card labels gamma "coverage".** gamma is the Hann w^4 weight share of the mask (`rawcross.h`), not the share of pixels; the page shows it as "% coverage" (`viewer/index.html:7640`, `10181`, `10270-10272`, `10310`). Measured gamma about 0.015 on masks that hold thousands of pixels.

### DEBT

- **D-1.** `raw_gated`, `raw_gamma`, `lum_r2post` are not in `FRAME_COLS` (`af_viewer.py:247-257`), so the AF panel's "RAW Detail · Edge Gated" and "RAW Detail r2post" rows are dead (`viewer/index.html:7639-7643`).
- **D-2.** `RawGatedCross` has no `sharp_struct_size` id and is not checked with `imgapi.check_struct` (`field/rawfeat_cpp.py:61-88`), unlike every other mirrored struct (CLAUDE.md, sharplib relation).
- **D-3.** Two library calls per frame (a = 1 for the sums, own a for the features) where the sums suffice (`field/rawgate.py:678`, `693-695`).
- **D-4.** Fallback branches of `raw_gated_cross` mix the C++ and numpy references (`field/rawfeat_cpp.py:311-353`); the E_SMALL branch lacks the sums keys, so `features` raises `KeyError` there (pre-existing in `lum_features`, copied).
- **D-5.** Absolute paths: `tools/visualize_raw_algos.py:699` default output `/home/...`; `notes/2026-10-08-raw-algorithms-visual-guide.md:29`, `59`, `75`, `99`, `117`, `137`, `150`, `166` image links into a home folder (rule 3).
- **D-6.** The RAW Mask layer is offered in Subject mode but always draws the AF window's mask (`field/libview.py:484-528`, `layers_for` `field/libview.py:49-52`).
- **D-7.** Pruning leftovers: `PRUNE_HF` and the `plane_mask` parameter (`field/rawcrop.py:67`, `314-320`, `450-467`), used only by the orphan `field/bufpool.py:284-303` (and the cause of B-14). The `_CrxFail` fallback in `_window` drops `plane_mask` silently.
- **D-8.** `subject.box_ellipse` kept as a stub that returns None (`field/subject.py:634-636`); `mask_covers` and `ANCHOR_R` are now unused (`field/subject.py:610-631`).
- **D-9.** `_Track.step_count` is only incremented after `f8739dd` removed the keyframe decimation (`field/track.py:354`, `368`, `560`).
- **D-10.** `_eye_seeded` and `_eye_follow` (`field/track.py:1925-2135`) and their `TrackError` checks from `e713c06` are unreachable (B-6 alias at `field/track.py:698-699`); `TRACKERS` keeps `eye`; `HOW_RANK` has `eye`.
- **D-11.** Struct checks of optional exports sit inside the required library load (`field/cppbox.py:316-342`): a size mismatch of `sharp_eye_detect`'s struct takes the whole box backend (and the viewer) down instead of greying the feature out, against CLAUDE.md ("only the feature that needs the export is greyed out"). Struct layouts and ids 35 to 38 match sharplib today (`sharplib/include/sharp/core.h` enum, `eye.h`, `patch.h`).
- **D-12.** `/api/target/candidates` decodes every frame of the burst and runs `motion.track` on every call without a cache (`af_viewer.py:4888-4935`); the fallback for an invalid `p` with a `burst` parameter substitutes the first frame of that burst in `roots[0]`.
- **D-13.** Unused endpoints: `GET /api/target`, `/api/targetcands`, `POST /api/target/undo`, `/api/target/clear`, `GET /api/focus`, `GET /api/cull/status`, `POST /api/cull/start`, `/api/cull/cancel`, `POST /api/ratings`, `/api/ratings/undo`, `/api/ratings/redo`. The `4bf22b7` commit message promises "Hotkey M toggles Pan Diff diagnostics overlay"; not implemented (M stays the rating mode, `docs/viewer/KEYS.md:34`).
- **D-14.** `field/focus_engine.py`: `from field import fulls` (no such module) on the `jpg is None` path; `LEVELS` and `unified_level` duplicate `merged.LEVELS` and `merged.level`; "Layer 1 normalizes" only reports diffraction and lens-floor numbers.
- **D-15.** `eb11772`: relative paths are probed against the server's working directory and each root, then pass `STORE.allowed` (`af_viewer.py:1903-1914`), so no path escapes a root; but only two endpoints accept them, the page always sends absolute paths, and the burst fallback returns a different file than asked.
- **D-16.** `field/bufpool.py` is imported by nothing (not in `check_imports`' closure); it duplicates the PRVW reader.
- **D-17.** Provenance and wording: notes written in Gemini sessions are labelled "Author: jay" (`notes/2026-10-08-unified-tracker-architecture.md:4`, `notes/jay/2026-10-08-transactional-culling-architecture.md:4`), and `notes/2026-10-09-checkpoint-faststone-production-coherence.md` is signed by jay; future agents may read them as validated. `Cull`'s docstring now says "Direct transactional culling" (`af_viewer.py:1274`) for a plain locked copy. `cull_worker` falls back to `flush` on Windows (no `os.fdatasync`; `os.fsync` exists) and leaves `.tmp` files after a crash (`field/cull_worker.py:157`, `184-188`).

## Value chain (version constants at HEAD)

- `CACHE_V` `c6` (`af_field.py:62`): not bumped since `ec629a4` (before Gemini). Needed for `768284c` (B-2). The sharplib float port of `rawfeat` (`5addb26`) also changes RAW sums; not checked here (other agent).
- `GATE_V` `g6`, `CAL_V` `na2` (`field/rawgate.py:57`, `149`): unchanged; no gate change by Gemini.
- `merged.MODEL_V` `merged8`: unchanged; its inputs changed under it (B-1).
- `focus_abs.MODEL_V` `fa4e`, `cppmodel.MODEL_V` `lib3g16f`, `SM_V` `m6`, `subject.MODEL_V`: unchanged; no Gemini change to their values found.
- track `VERSION` `t13`: unchanged; needed for `2361787` (B-4) and `02d37d0` (B-5).
- New: `focus_engine.VERSION` `focus_v1`, `target.TARGET_V` 1; neither is part of `tracked_stamp`.

## Previous checkpoint (2026-10-09) status

`5e0545d` fixed BRK-2 (CU.open guard), BRK-3 (wheel stopPropagation), BRK-4 (`LV.on`), BRK-5 (right frame from `/api/prvw`), DRI-1, DRI-2 and DEB-1. Its message calls the CU.open guard "BRK-1"; the Escape capture of BRK-1 (modals) is still open, as are MIS-1 to MIS-4 and DEB-2. UI keys are out of scope here; listed for magpie's tracking only.

## Woodpecker runs

Scratch viewer on 127.0.0.1:8110 at `792a6fa`, folder of 60 symlinks to park1/100EOSR5 R52_6464 to R52_6523, scratch `--state-dir` and `--ratings`, headless Chrome 1920 x 1080; no page exceptions. Results kept in `magpie-data/_scratch/logic-review/wp/`.

- Check 1, tracker cycle: confirmed after `/api/engines` loads (options '', combined, classic, eye; K: combined, classic, ''); before Settings is opened K also cycles target and landmark and Automatic is `target` (M-6).
- Check 2, default T route: confirmed `/api/target/candidates` (1 `landmark_eye` candidate on R52_6469, no detector candidates; 7 on R52_6494: 2 `landmark_eye`, 5 `motion_blob`) and `POST /api/target/track`; every frame `p` null, level `nodata`, `src` `box` (B-6, M-7).
- Check 3, anchor leak: confirmed; the burst-A anchor (frame 5) was sent with the burst-B seed and burst B's frame 5 (R52_6490) got the burst-A box as a `seed` row (B-7).
- Check 4, same seed with `combined`: masks and levels (B-6 contrast).
- Check 5, `eye`: reply names `eye`, frames run `landmark` (M-3).
- Check 6, Pan Diff seeded mid-burst: all frames `lost`; seeded on frame 0: correct (B-11).
- Check 7, ratings rewrite: confirmed on the scratch file; the earlier `/api/rate` row was deleted (B-12). Side note, not investigated: key 2 in viewer mode sent no `/api/rate` in that session.
- Check 8, `/api/focus`: same p as the folder's `mg_p`, other level name (M-8).

Jay's own runs: `magpie-data/_scratch/logic-review/jay/gated_delta.py` (B-1 numbers, on the scratch cache of these 60 frames); a direct call of `rawgate.stored` with NaN columns (B-3); `rawcrop.sensor` on a rawpy frame with `.venv/bin/python` (B-14).

## Not checked

- Speed claims of `02d37d0`, `f8739dd`, the trackers and the PocketFFT audit (another agent measures speed).
- sharplib / crxfast float math and SIMD (`5addb26`, `8b01434`, `7478a6f`), only the binding interfaces.
- B-1 on other folders and other bodies (44 frames of one park1 sequence); the Frame Noise chain's pool step was approximated by each frame's own slope.
- B-12 / B-13 on Windows.
