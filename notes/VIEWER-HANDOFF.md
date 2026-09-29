> The maintained viewer documentation is [docs/viewer/](../docs/viewer/README.md). This handoff is a build history; where it disagrees with the code, docs/viewer/ is current.

# Handoff: browser CR3 viewer with Canon AF overlay (2026-09-25)

Read this first in a new chat about the viewer. The research handoff is `HANDOFF.md`, and it points here.

## What was asked

The user asked for a local CR3 file explorer that runs in the browser:

- a server that serves a static page on the local IP; the user opens it in a browser and scrolls through the files;
- an overlay with the AF point or points and the relevant AF information;
- an autofocus rating in percent (how focused the shot is);
- the most-focused images in each burst;
- punch-in zoom with a mouse click;
- a UI similar to FastStone Image Viewer, but with better integration of the Canon AF system.

## Update (2026-09-25, later): absolute focus bands and rating feedback

This supersedes the %, verdict colours, defocus hint and 1/2 zoom keys described further down.

- **Rating shown:** the band of `field/focus_abs.py` (sharp p ≥ 0.8, likely ≥ 0.5, unsure ≥ 0.2, soft; "no edge" when no tile of the box has enough crisp coherent edges; "nodata"; "lost" for multi-point frames). It is absolute (no burst reference), fitted on the user's own blind ratings of park1 frames, and replaces the burst-relative %. In the sharp band the user rated 89 % of frames sharp. The old es_rel and verdict are still computed and shown in the AF panel as "Old:".
- **Cache:** `af_field.CACHE_V` is `f4`; frame rows carry `fa_tile75`, `fa_tiles`, `fa_hf`, `fa_sn`, `fa_p`, `fa_band`. The park1 cache was migrated from f3 by `park1-work/focus_abs/migrate_cache.py` (features from `park1_focus_abs.csv`; the f3 file is backed up on the SSD under `r52/cache_backup/`). On every folder load the server rescores p and band from the stored features with the current coefficients, so a refit needs only a restart.
- **Best of burst (★):** the highest p_sharp among the single-box frames. Burst header and panel show "sharp N · likely M of K tracked".
- **Feedback:** keys 1–5 in both views (sharp / slightly soft / soft / motion blur / no bird), Delete clears; also buttons under the gauge. POST `/api/rate` appends to `field/_viewer/ratings_user.csv` (`--ratings` to change) with a snapshot of the features, the band, the model version (`focus_abs.MODEL_V`) and `shown` (whether the bands were visible). `H` or the Scores button hides the bands in any folder so the user can rate blind; blind folders start hidden. Cards show the user's rating as a coloured tag, the strip as a dot. Filters: rated, tracked but not rated, disagree with band.
- **Zoom keys changed:** 200 % moved from `2` to `x`; `1` (100 %) is gone, `z` and `f` still give 100 %. `0` is fit.
- **Refit:** `python3 analysis-scripts/focus_abs/refit.py` tests the current coefficients on the viewer ratings (unseen data), lists disagreements, refits on anchor + viewer ratings and prints the coefficient line for `focus_abs.py`.

## Update (2026-09-25, evening): "wrong part sharp" band (missed focus target)

- **Why:** R52_6469 was rated sharp (p 0.87) only because one crisp grass blade crossed a very soft head in a 1-tile head box. tile75 is decided by the crispest edges, so sharp vegetation in front of or behind a soft bird fools it. Box-level bird detection cannot fix this case (the blade lies inside the bird's outline), and a thin-line test alone flags too many sharp birds (feather texture is line-like).
- **Detection:** `focus_abs.outline_blur()` estimates the blur sigma of the box's major step edges (bird outline, markings) from the ratio of Gaussian-derivative gradient peaks at scales 2 and 4. Only edges with amplitude ≥ max(50, 8 × noise sigma) grey levels count, so correlated high-ISO noise cannot fake sharpness. Points whose fine/coarse ratio exceeds what any step edge can give (> 2.1: thin lines, fine texture) are left out, which removes the grass blade. A sharp or likely frame with a weighted median outline blur ≥ 3.0 px from ≥ 50 edge points becomes band `wrongpart`.
- **Validation:** burst 6464–6484: 6469 reads 3.97 px (like the soft 6470 at 4.7), 6473–6479 read 1.4–1.5 px. On the 189 rated frames with p ≥ 0.5 the rule fired on 5 (7548, 7592, 7024, 2432 soft; 7289 motion blur) and on no frame the user rated sharp. It misses 7588 (grass, soft bird, outline 2.x px). Research scripts: `park1-work/cover/outline.py` (features), `coverage.py`, `strong.py`, `look2.py` (overlays).
- **Model:** `MODEL_V` is `fa2`; the logistic coefficients are unchanged (adding outline blur as a predictor raised out-of-fold AUC only 0.808 → 0.822). New features `fa_ob`, `fa_obn`; `classify()` takes them as optional arguments.
- **Cache:** `CACHE_V` is `f5`. The park1 cache was migrated from f4 by `park1-work/focus_abs/migrate_cache_f5.py` with `park1_ob.csv` from `ob_park1.py`; the f4 file is backed up on the SSD under `r52/cache_backup/`.
- **Viewer:** pink band "wrong part sharp" with a note under the gauge; panel row "Outline blur σ"; filter "Band: wrong part sharp"; burst header counts "wrong part N"; wrongpart frames rank below all others for ★. Rating key **6 = wrong part sharp** (tag W), counted as not sharp by `refit.py`, which also prints the flagged frames' ratings and the bands of frames rated wrong part, for tuning `OB_SOFT`.

## Update (2026-09-25, night): continuous filmstrip and C C culling

This supersedes the "Burst strip" description further down.

**Filmstrip (viewer, bottom row, 132 px).**
- A continuous thumbnail streak over the filtered list the arrow keys walk (`S.view`), across bursts, instead of score bars for the current burst only. It spans the image column, and the full width when the AF panel is off (`I`).
- Each item: the `/api/thumb` JPEG (browser-cached) at 120×80, the file number, and under it a bar in the band colour with height p_sharp (dashed lines at 0.8 and 0.5). Frames with no score get grey stubs, "no edge" an orange stub; with the scores hidden (`H`) every bar is a grey stub and no ★ shows. Also: ★ best of burst, a rating dot in the user's rating colour, a blue tick for a frozen box, × for no subject box, a teal C for a frame already copied to a cull folder. The current frame has a blue outline.
- Burst separators, with the same burst test as the grid: a vertical rule in the gap before each burst, a label ("Burst N · n fr · length · fps", "k/n fr" when a filter hides frames) and a bracket over the burst's frames that ends at its last frame, then an 18 px gap. The label sticks to the left edge while its burst is partly scrolled out. Clicking a label jumps to the burst's best frame.
- Virtualised: only the items of the visible window plus one window on each side exist (about 40 at 1920 px). On the 3,861-frame park1/101EOSR5 folder a strip refresh takes 1–8 ms and a wheel step 0.4–5 ms; the page holds about 33k DOM nodes, nearly all of them the browse grid.
- The current frame stays centred on every frame change; the wheel scrolls the strip horizontally until the next frame change; a click selects that frame. The strip has no scroll bar and never makes the page scroll (checked at 1920×1080 and 1366×768).
- Focus-distance trace: kept as an option, off by default. The `fd` button in the strip's top-right corner draws fd_img per burst, on the burst's own scale, as a thin blue line over the bar zone. It is stored in localStorage `afv.fdtrace`.

**Culling (FastStone-style C C, copy only).**
- `c` in either view opens a dialog listing the subfolders of the cull root, the ones the viewer copied into most recently first (from `culls.csv`, the rest by modification time), with the last used one highlighted. A second `c` or Enter copies the current frame there. ↑ ↓ choose, Tab (or `n`) moves to the "new folder" field, where Enter creates the typed folder and copies into it. Esc cancels. While the dialog is open it takes every key; typing reaches only its text field. A toast shows the result; copied frames get a C badge on the grid cell and the strip item, and the HUD says "copied → folder".
- The dialog opens on every first C; there is no automatic default folder name.
- **Cull root:** `--cull-root PATH` (an existing folder), saved in `field/_viewer/config.json` next to `cache.json`, so later runs need no flag. The root is never created by the viewer, so an unmounted drive cannot turn into a folder on the system disk: copies are refused with "cull root not found (drive not mounted?)". With no cull root configured, the first C explains how to set it and lets the user type one (it must exist); that works only while none is configured. A cull root inside a browsed root is refused, and so is a destination folder that resolves into one. This machine's intended value is `$MAGPIE_DATA/cull` (on the SSD; `/home` is 89 % full). It is not a code default.
- **Server:** `GET /api/cull/folders` (root, free bytes, subfolders with file counts, last used); `POST /api/cull {path, dest, new}`; `POST /api/cull/root {root}` (only when none is set); `GET /api/culls?d=DIR` (file → folders it was copied to, for the badges). Rules of `POST /api/cull`:
  - `path` must match a frame of a folder the viewer has loaded, exactly (after `abspath`), so no other file can be copied;
  - `dest` is one folder name: no separators, not `.` or `..`, not absolute (POSIX or Windows); its realpath must lie inside the cull root's realpath, so a symlink inside the root that points out of it is refused;
  - `new=true` creates the folder only if the name is one safe component (no `/ \ : * ? " < > |`, no control characters, no leading dot, no trailing dot or space, no Windows device name); only one level is created;
  - the copy is `shutil.copy2`-equivalent (data, then `copystat`) but the target is opened with `O_EXCL`, so nothing is ever overwritten: the same file (same size, mtime within 2 s) already there answers "already copied"; a different file of the same name answers 409; a partial copy of our own is removed on failure;
  - free space must exceed the file size plus 256 MB, else 507;
  - never a move; source files are only opened for reading;
  - every copy attempt that passes the path and folder checks (copied, already there, or refused for a name conflict or free space) is appended to `field/_viewer/culls.csv` (time, path, dest folder, status). `config.json` and `culls.csv` are ignored by git like the cache.
- **Security:** with `--host 0.0.0.0` the copy endpoint is reachable from the whole LAN, without authentication, like the rest of the viewer. It can only copy frames of loaded folders into the cull root (never overwrite, never delete, never move). A LAN client can create subfolders there and fill the drive with copies up to the free-space margin. The cull root can be set over the LAN only while none is configured, so start the server with `--cull-root` once. Use `--host 127.0.0.1` to keep it local.
- **Tests (by a subagent, test servers on ports 8072/8073, scratch ratings, SSD test folders since deleted):** UI flow with no root configured (message, root typed in and set, new folder "keepers c1" created, copy, second C "already copied", C C on the next frame into the last-used folder, Esc cancels and swallows keys); curl: copy OK, second copy "already", path not in the loaded list (another park1 file, `/etc/passwd`, `..` traversal, relative) 403, dest `../`, `..`, `../x`, `/tmp`, `C:\x`, `a/b`, `.x`, empty, `.` 400, symlink to `/tmp` inside the root 403, different file of the same name 409 (existing file untouched), setting the root again 409; unit checks: root inside a browsed root 403, missing root 404 and not created, not enough space 507 with no partial file; the copies were byte-identical (sha1) with the source mtime. No console errors; no page scroll bars at 1920×1080 or 1366×768.

## Update (2026-09-25, night): subject-context band (the AF box lags the bird)

- **Why:** the R5 II AF box trails a flying bird by 20–55 ms in clean flight and 60–150 ms after twigs, so the box interior often holds grass, perch or background while the bird sits beside it. The user's rule: "use the surrounding context; if it is the same subject and a zone some distance away from it is in focus, pass it." Rendering the 23 frames first rated wrong part showed 15 with the box lagging or stranded beside the bird and 8 (6572–6579) with the box on foreground grass in front of a mostly hidden crow.
- **Detector (optional):** `field/subject.py` runs YOLO11-seg (COCO class 14, bird) through onnxruntime on a search region around the box: the box grown by 1.5 × its size per side and shifted along the box motion by up to one box size; a frozen or unmoved box gets a wider (2.5 ×), unbiased region. The region is decoded at 640 px on its long side; the picked bird is detected again on a tight crop for a finer instance mask. Model folder `MAGPIE_MODELS` (default: the SSD `r52/_models`), model `MAGPIE_SUBJECT_MODEL` (default `yolo11m-seg.onnx`, falling back to the detection-only `yolo11m_dyn640.onnx`), providers `MAGPIE_ORT_PROVIDERS` (default: the available ones among CUDA, ROCm, MIGraphX, DirectML, OpenVINO, then CPU; a provider that fails falls back to CPU), `MAGPIE_ORT_THREADS`, `MAGPIE_SUBJECT=0` disables it. Without onnxruntime or the model everything behaves as before. The viewer under the system Python never needs onnxruntime: it rescores the stored features.
- **Features** (`focus_abs.measure_subject`, keys `focus_abs.SUBJECT_KEYS` plus `subj_box`): `fa_s_conf` (0 = the detector ran and found no bird, NaN = not run), `fa_s_iou`, `fa_s_off` (centre offset in box sizes), `fa_s_cov` (share of the AF box on the bird mask), `fa_s_mask`; inside the eroded mask: `fa_s_tile75`, `fa_s_tiles`, `fa_s_hf`, interior outline blur `fa_s_ob` / `fa_s_obn` / `fa_s_ob25` (q25) / `fa_s_obz` (best 320 px cell); the bird-background boundary blur `fa_s_bb` / `fa_s_bbn` (band points whose edge normal follows the mask normal, |cos| ≥ 0.8, so grass crossing the outline does not count); best 2 × 2 tile zone on the bird `fa_z_tile75` / `fa_z_tiles` / `fa_z_hf`.
- **Rule** (`focus_abs.classify`, optional arguments `s_bb`, `s_bbn`, `s_cov`; constants `S_SOFT, S_SHARP, S_COV = 1.7, 1.5, 0.9`): with ≥ 50 boundary points, a sharp/likely box whose bird has `fa_s_bb` ≥ 1.7 px becomes `wrongpart` unless ≥ 90 % of the box lies on the bird (then the crisp part of the box is the bird); `fa_s_bb` ≤ 1.5 px promotes any other band except nodata to `likely` (the user's pass rule). No bird, no mask or no detector: the box-only band. The box outline rule (`fa_ob` ≥ 3 px) is kept. `fa_s_bb` won the leave-one-burst-out comparison against the interior blur, its q25, the best cell, the masked tile/hf logistic and the best zone on 175 ratings.
- **Validation** (218 viewer ratings, `refit.py` part 3; the rule's thresholds were chosen on these ratings, so the in-sample figures are optimistic): accuracy (sharp/likely = rated sharp) 0.682 → 0.760; band-order AUC sharp vs not 0.743 → 0.782; leave-one-burst-out accuracy with the thresholds refitted per fold 0.724. Of the 23 first wrong-part frames 15 now agree with the rating (5 before); 6682 becomes likely (was wrongpart); of the 4 missed-sharp frames only 6490 is fixed. Frames rated sharp but not sharp/likely: 15 → 16 of 73 (banded wrongpart 5 → 9). The promotion rescues 6 sharp frames (6490, 6682, 7037, 7039, 7175, 7176) but also promotes 5 motion-blurred and 5 slightly soft frames: motion blur leaves edges parallel to the motion crisp, so the boundary median stays low. On accuracy alone the leave-one-burst-out folds mostly prefer no promotion; set `S_SHARP = 0` to drop it.
- **Known misses:** 6572–6579 (bird hidden behind grass; YOLO does not find it even at conf 0.05 or 1280 px input). Burst 32/33 (R52_7040–7053, wagtail in grass, ISO 4000, all rated wrong part): no detection on the soft, low-contrast 7042, 7043, 7045, 7047; on 7046 the mask (conf 0.27) covers a blurry grass blob, not the bird; on 7049–7053 the mask follows the bird well but its boundary reads sharp (1.2–1.4 px) while the interior reads 2.0–2.2 px, so these stay sharp. Renders: SSD `r52/subject_ctx/a0seg/`, `a0seg_b32/`.
- **Model / cache:** `MODEL_V` is `fa3`, `subject.MODEL_V` is `s1`, `CACHE_V` is `f6`.
- **Backfill and migration (main session):** stop the viewer first, then run
  ```
  cd $MAGPIE_RAWS/park1-work/focus_abs
  MAGPIE_ORT_THREADS=2 nohup $MAGPIE_DATA/_venv_det/bin/python \
      subject_park1.py -j 8 > subject_park1.log 2>&1 &
  tail -f subject_park1.log          # resumable; about 0.46 s per frame, 6879 single-box frames, about 55 min
  python3 migrate_cache_f6.py        # backs up both caches to r52/cache_backup/*_cache_f5.json first
  ```
  `subject_park1.py` writes `park1_subject.csv` next to itself (geometry from `field/park1/cache.json`, read only). `migrate_cache_f6.py` renames f5 rows to f6, adds the subject features, recomputes `fa_p` / `fa_band`, and keeps rows without a subject row with the "detector not run" features. Both need `MAGPIE_REPO` only when the checkout is not `<repo>`. The viewer computes subject features for new folders only when it runs under a Python with onnxruntime.
- **Viewer:** dashed cyan subject box on the image (only with scores shown), one "Subject" row in the AF panel's Sharpness block (confidence, boundary and interior blur, share of the box on the bird); the wrongpart note quotes the bird's boundary blur when the subject rule fired. `RATE_COLS` and `FRAME_COLS` gain `subj_box` and the subject features. The ratings CSV header is rewritten with the new columns on the next viewer start (rows are kept).
- **Refit:** `refit.py` part 3 reads `--subject` (default `park1-work/focus_abs/park1_subject.csv`), computes missing rated frames from the raws when run with the detector venv (`--subject-save` keeps them), fills rated frames whose ratings row lacks the feature snapshot from `--cache`, and sweeps `S_SOFT` / `S_SHARP` / `S_COV` leave-one-burst-out.

## Update (2026-09-25, late night): bird model fa4 (branch `focus-acc`)

This update is on the `focus-acc` branch and is not merged. The full description is in [viewer/FOCUS-MODEL.md, "Bird model (fa4)"](../docs/viewer/FOCUS-MODEL.md#bird-model-fa4).

- **What changed.** `classify` replaces the fa3 thresholds with one ridge logistic, `p_bird`, on three inputs: the box p_sharp, the interior blur `fa_s_ob25`, and a new erf edge fit across the mask contour, `fa_s_bf25` (`focus_abs.boundary_fit`, about 12 ms CPU per frame).
- **Bands.** When the detector ran and found no bird, a passing box is capped at *unsure*. Without the detector the bands are unchanged.
- **Versions.** `MODEL_V` `fa4b` (fa4 refitted on 249 ratings, park1 + field0925), `CACHE_V` `f7`.
- **Missing inputs.** A frame without a box p or without interior blur uses a submodel fitted without that input (`focus_abs.P_COEF`), not a filled-in median. Birds backlit against the sky often have no interior detail, and a median fill pulled them below 0.5.
- **Validation.** Measured on 217 user ratings, leave-one-burst-out: accuracy 0.843 and AUC 0.900. For comparison, fa3 with LOBO thresholds scores 0.742 / 0.782 and box only 0.682 / 0.743. Rated-motion frames passed: 0 of 19 (fa3: 8). Frames rated sharp that are flagged: 13 of 73 (fa3: 16). The model form was chosen with these ratings, so treat these figures as optimistic until blind ratings confirm them. After the 31-frame check and the fa4b refit on 249 ratings: LOBO 0.818 / 0.872, box only 0.694 / 0.757, fa3 0.752 / 0.784 (details in docs/viewer/FOCUS-MODEL.md).
- **field0925.** This shoot has no ratings, so it is not ground truth. On a 387-frame sample the detector found a bird on 0.94 of the frames. Three frames at ISO 800 with box p 0.96–0.97 have no detection and are capped at *unsure*; these may be detector misses. A 31-frame blind-rating list over park1 and field0925 is in `focus_acc/blind_list.csv` on the SSD (paths only: `blind_paths.txt`).
- **Migration.** `migrate_cache_f7.py` moves f5/f6 rows to f7. It is instant without `--csv`: those rows get no edge fit, and classify then falls back to `fa_s_bb`. With `--csv park1_subject_f7.csv` from a `subject_park1.py` run with the fa4 code, the rows get the full model. Stop the viewer first.
- **Refit.** `refit.py` part 3 now evaluates fa4 leave-one-burst-out next to fa3 and prints `P_COEF`. It keys every frame by full path, because other shoots reuse park1 file names.

## Update (2026-09-25, night): detector and feature speed-up (branch `subject-perf`)

This update is on the `subject-perf` branch, rebased onto main 96fb2f2 (fa4 plus the ncnn backend). It is not merged.

- **Where the time went.** On the CPU the YOLO11m-seg FP32 network is the floor: about 0.83 s per 640 px run on one thread, about 1.9 runs per frame. On top of that, numpy's OpenBLAS started one busy-waiting thread per core in every worker process. The `coef @ proto` mask matmul alone burned about 2 s of CPU per frame and oversubscribed the pool. The feature code (`measure_subject`, outline and tile values, the Gaussian blurs) took 0.5–0.8 s per frame.
- **What changed.** None of these changes alters any output.
  - `af_viewer.py`, `af_field.py` and `subject_park1.py` set `OPENBLAS_NUM_THREADS` / `MKL_NUM_THREADS` to 1 unless already set. The results are bit-identical.
  - `af_field._init` defaults `MAGPIE_ORT_THREADS` to 1 per pool worker. The pool gives the parallelism.
  - `focus_abs` computes outline and tile gradients only inside the box and at the NMS points, not over the whole frame.
  - `frame._prev_box` reuses the previous frame's analysis from a small cache.
  - The optional compiled kernels in `field/native` cover the Gaussian blur, local range and morphology (build: [INSTALL.md 6a](../docs/INSTALL.md#6a-optional-compiled-focus-kernels-fieldnative)). Their results are bit-identical to the numpy fallback: no FMA, and the same summation order. The fallback is used when the library is not built, or with `MAGPIE_NATIVE=0`.
  - These are CPU-side changes in the workers (decode, masks, features), so they apply on the ncnn GPU path too. That path was not timed here.
- **Speed.** Measured with `subject_park1.py` on 500 random park1 frames, CPU onnxruntime, with the machine shared with other agents (load 15–33).

  | Code | Setting | s/frame (wall) | 6879 frames |
  |---|---|---|---|
  | Before this work (6c08b9f) | `-j 8`, 2 ORT threads | 0.53 | 61 min |
  | main 96fb2f2 | `-j 8`, 2 ORT threads | 0.60 | 69 min |
  | This branch | `-j 16`, 1 ORT thread | 0.33 | 38 min |
  | This branch | `-j 8`, 2 ORT threads | 0.33 | 38 min |
  | This branch, INT8 (opt-in) | `-j 16`, 1 ORT thread | 0.13 | 15 min |

  hyperfine on 12 frames (1 thread, before/after, back to back):
  - the band stage takes 35.4 ± 7.4 s before and 21.7 ± 3.4 s after (user CPU 73.2 s before, 20.3 s after);
  - `frame.analyse` without the detector takes 7.0 s/frame before and 2.9 s/frame after.
- **Accuracy guard** (218 rated frames, `refit.fa4_bands`, reference main at 1 thread):
  - **FP32 (the default):** byte-identical to main. 0 band changes, accuracy 0.857.
  - **INT8 `yolo11m-seg_int8_mmx.onnx`:** 2 detections lost and 3 gained; 12 band changes, accuracy 0.853; `fa_s_bb` median change 0.016 px, max 0.69 px.
  - INT8 stays opt-in (`MAGPIE_SUBJECT_MODEL=yolo11m-seg_int8_mmx.onnx`). The < 10 min target is not reachable with exact FP32 on this CPU.
- **Other opt-in variables:**
  - `MAGPIE_SUBJECT_MODEL1`: a separate model for the refine pass;
  - `MAGPIE_DET_LONG` / `MAGPIE_REFINE_LONG`: input long side, default 640. Changing it changes results.
  - The new model files in `_models` are `yolo11s-seg.onnx/.pt` and `yolo11m-seg_int8_{mm,mma,pct,mmx}.onnx`. The existing files are unchanged.
  - The INT8 recipe is in the SSD `r52/subject_perf/quantize.py` and `capture_calib.py`: static QDQ (per-channel s8 weights, u8 activations), MinMax, calibrated on detector inputs of random park1 frames outside the benchmark sets; `/model.0/`, the `/model.10/m/m.0/attn/` block and the final head / proto convs stay FP32 (`quantize.py yolo11m-seg.onnx OUT.onnx --excl-prefix /model.0/ /model.10/m/m.0/attn/`).
- **Backfill command (fa4, CPU).** Stop the viewer first. The BLAS pin is automatic.
  ```
  cd $MAGPIE_RAWS/park1-work/focus_abs
  MAGPIE_REPO=<checkout> MAGPIE_DET_BACKEND=ort MAGPIE_ORT_THREADS=1 nohup \
      $MAGPIE_DATA/_venv_det/bin/python \
      subject_park1.py -j 16 --out park1_subject_f7.csv > subject_park1.log 2>&1 &
  ```
  This takes about 38 min on an otherwise idle-ish machine. Then run `migrate_cache_f7.py --csv park1_subject_f7.csv`.

## Update (2026-09-25, night): progressive analysis, background detector pass

The user did not want to wait about 30 minutes for a folder with the detector. A folder is now usable at once: a fast box-only pass streams results, and a background pass runs the detector and upgrades bands in place. The maintained description is in [viewer/USER-GUIDE.md](../docs/viewer/USER-GUIDE.md#first-load-of-a-folder) and [viewer/ARCHITECTURE.md](../docs/viewer/ARCHITECTURE.md#detector-pass).

- **Pass 1 (box-only).** `frame.analyse` without the detector (`af_field._init_box`, `MAGPIE_SUBJECT=0`) in file order. The frames so far are scored every 2 s and reach the page as deltas (`/api/folder?since=REV`). First frames after about 3 s; about 37 ms per frame wall at `-j 14`, so about 2 minutes for a 3,500-frame folder. The cache is saved every 60 s.
- **Pass 2 (detector).** The backfill's per-frame work (`af_field.subject_work`, moved out of `subject_park1.py`), with the previous box and `frozen` from pass 1's burst geometry. It starts at the page's current frame (`POST /api/cursor`) and runs forward, wrapping. Results are appended to `field/_viewer/subject.jsonl`, which is applied after the seed caches, so a restart resumes and a seed row never shadows a result.
- **Modes** (user's choice: configurable, default the best value for money): `--det-mode fast|exact`, saved in `config.json`, env `MAGPIE_DET_MODE`. Chosen from measurements on the test selection (836 single-box frames, 249 rated by the user):

  | Mode | s/frame | Band changes vs fp32 | Pass/fail flips | Detection flips | Accuracy on rated |
  |---|---|---|---|---|---|
  | ncnn fp32 `-j 8` (`exact`) | 0.24 | 0 | 0 | 0 | 0.819 |
  | ncnn fp16 `-j 8` (`fast`) | 0.14 | 28 | 17 | 1 | 0.827 |
  | CPU INT8 `-j 16` (`yolo11m-seg_int8_mmx.onnx`) | 0.13 | 56 | 33 | 13 | 0.819 |
  | fp16 GPU `-j 8` + INT8 CPU `-j 8` together | about 0.11 combined | | | | |

  GPU plus CPU together gained only 20–25 %, not worth two engines. `fast` = ncnn fp16; without an ncnn GPU it falls back to INT8 on the CPU. In the viewer, `fast` runs at about 7.8 frames/s and `exact` at about 4 frames/s (8 workers, one shared session).
- **GIL finding.** The ncnn Python binding holds the GIL during inference. With the shared session served from a thread in the viewer (`serve_in_thread`), a pure-Python loop ran at 2 % of its speed with 8 requests in flight, and scoring a second folder took 31 s instead of 2.5 s. The viewer now hosts the session in a child process (`det_backend.serve_in_process`) and throttles re-scoring during pass 2. Opening the second park1 folder (3,528 cached frames) during pass 2 now takes 4.5 s (10.4 s with the child process alone, 29.5 s before). `subject_park1.py` still uses the thread server; it does no Python work in the main process while the pool runs.
- **NPU: not usable on Linux today.** The Ryzen AI 7 PRO 350 NPU (XDNA2) has the in-tree `amdxdna` driver and `/dev/accel/accel0`, but no userspace here: XRT and its plugin ship only as Ubuntu 24.04 packages, and the VitisAI onnxruntime build needs Python 3.12 and an AMD account. AMD's 1.8 notes say model compilation is Windows-only, and a Linux report shows all operators falling back to the CPU. The NPU runs only BF16/INT8, so it could only ever serve `fast`. A later option is an opt-in `VitisAIExecutionProvider` for Windows users. The pass 2 scheduler serves one queue, so another engine can be added without a redesign.
- **Other changes.** `--det-jobs` (0 = off), `--state-dir` (scratch state for tests), SIGTERM handled like Ctrl-C (pools shut down, journal flushed), the rating feature snapshot comes from the frames analysed so far. The page gained per-frame readiness, `applyDelta` / `patchGrid` (no scroll jumps, selection kept), two bars (toolbar, and under the HUD in viewer mode) and the *Provisional: box-only band* note.
- **Test selection.** `analysis-scripts/viewer/make_testsel.py` builds `r52/testsel` (914 frame links: every rated frame with context, plus cover bursts). `compare_det_modes.py` produced the table above.
- **Verified** on testsel with scratch state: `exact` rows equal `subject_park1.py` on all 836 frames; resume after SIGTERM with no duplicates and no leftover processes; truncated journal line skipped; cursor priority; mode switch; fallback to `off` under system Python and with `MAGPIE_SUBJECT=0`; headless Chrome: first frames at 3.2 s, selection kept, selected cell never moved, 180 bands changed live, no console errors, no page scroll bars at 1920×1080 or 1366×768.
- **Start command** (for pass 2 the viewer needs the detector environment):
  ```
  cd <repo>
  $MAGPIE_DATA/_venv_gpu/bin/python af_viewer.py \
      $MAGPIE_RAWS/park1 --port 8052 --host 0.0.0.0
  ```
- **Seeds.** The park1 seed has no rows with fa4 subject features, so pass 2 runs on all single-box park1 frames (about 3,250 in 100EOSR5 and 3,600 in 101EOSR5). The stopped backfill's CSV (about 1,150 rows) is not imported; importing it into the journal is a possible later step.

## Update (2026-09-26): selectable box backend, detector switch (branch `box-backend`)

Step 1 of 3 towards the C++ sharpness library (`sharplib`): the viewer and `af_field.py` can choose the implementation of the box features, and fall back automatically when one is missing. Step 2 plugs in the library with its own fitted model. The maintained description is in [viewer/USER-GUIDE.md](../docs/viewer/USER-GUIDE.md#box-backend) and [viewer/ARCHITECTURE.md](../docs/viewer/ARCHITECTURE.md#box-backend); the `boxkern` build is in [INSTALL.md](../docs/INSTALL.md#boxkern-the-python-box-backend).

- **`--box-backend auto|cpp|python|numpy`** for `af_viewer.py` and `af_field.py`; env `MAGPIE_BOX_BACKEND`; saved in the viewer's `config.json` when given. `numpy` is `field/frame.analyse`, `python` is `field/fastframe.analyse` with the compiled `libboxkern` kernels (branch `py-opt`), `cpp` is reserved. `auto` takes `cpp`, then `python`, then `numpy`. `field/boxbackend.py` resolves the request once at start and logs the choice and the reason (`box backend: python (requested auto): boxkern loaded from ...; C++ library present but not enabled yet ...`).
- **Fallbacks.** `python` without `libboxkern` (not built, or `MAGPIE_FASTBOX=0`) runs `numpy`. `cpp` probes `libsharp` (`MAGPIE_SHARPLIB`, else `../sharplib/build`) with ctypes and reports its version and ISA path; since there is no fitted model for its features yet, it falls back to `python` (else `numpy`) with a message.
- **Rows** carry `box_backend`, and detector journal entries record it too. A cached row of another backend family is pending: the viewer re-analyses it in the background after pass 1 ("pass 1b", toolbar "re-analysing N/M"), keeping the old row visible and the detector results; `af_field.py` re-analyses it at its next run.
- **Cache sharing decision.** `python` and `numpy` share cache rows (one family): they agree within about 1e-8 relative on the sharpness sums, 1e-15 on `fa_*` and 0.3 grey levels on the preview descriptors, and no band changed on the test frames. Rows without `box_backend` count as `numpy`. `cpp` will be its own family. `CACHE_V` stays `f7`, so the park1 seed and the journal stay valid. `MAGPIE_BOX_SHARE=0` separates every backend, for tests.
- **`--detector on|off`** for both programs; env `MAGPIE_DETECTOR`; `MAGPIE_SUBJECT=0` still works. With the detector off, every band is box-only, also for frames with stored detector results (use this for subjects other than birds). `--det-jobs 0` only stops pass 2 and keeps stored results, as before. `/api/status` and `/api/folder` report `det.reason` and a `box` object; the toolbar shows "detector off" and "box: python" (tooltip: requested backend and reason), and the AF panel a *Box features* row.
- **Wording.** User-facing bird-specific wording in the AF panel, the overlay notes and the docs became subject-neutral where it was only wording. Data columns and the ratings CSV are unchanged; the rating labels and keys belong to the rating-v2 work.
- **Verified** (scratch state under `r52/backend_test` on the first SSD, symbolic links to park1 and field frames only): `python` against `numpy` on 48 frames box-only and 12 with the detector, 0 values beyond tolerance; `af_field.py` `frames.csv` from both agrees within 1e-6 relative; viewer runs for each backend, a backend switch with background re-analysis (`MAGPIE_BOX_SHARE=0`), `MAGPIE_FASTBOX=0` falling back to `numpy`, `cpp` falling back to `python`, the three ways to turn the detector off, SIGTERM during pass 1b; the curl and headless Chrome checks of DEVELOPMENT.md with no console errors.
- **First-pass timings** (400 frames, `-j 8`, machine load 3 to 10): viewer pass 1 `python` 8.2 to 10.8 s, `numpy` 18.5 to 20.0 s; `af_field.py` `python` 34 to 36 files/s, `numpy` 21 to 27 files/s.
- **Left for step 2** (done: see the entry on the `cpp` box backend below). Set `boxbackend.CPP_MODEL` and implement `boxbackend.cpp_box_measure` (map the library's features to row keys); give `rescore` in the viewer and the band step in `af_field.py` a model for `cpp` rows (both apply the `focus_abs` model to the `fa_*` columns now); `fastframe.analyse(box_measure=...)` skips the subject features and `classify`, which the cpp path must add back; load the library once per spawned worker. `box_backend` could be added to the ratings CSV columns by the rating-v2 work.

## Update (2026-09-26): rating scale v2 and the blur-scale panel (branch `rating-v2`)

The user asked for ratings by blur size with a reference that shows what each grade looks like on the current shoot and what it means optically, in subject-neutral wording. The maintained description is in [viewer/USER-GUIDE.md](../docs/viewer/USER-GUIDE.md#rating-frames) (grades and panel) and [viewer/ARCHITECTURE.md](../docs/viewer/ARCHITECTURE.md#rating-scale-v2-and-the-blur-scale) (computation, API, CSV columns).

- **Keys.** 1 Sharp (≤ 1.5 px), 2 Slight (1.5–3 px), 3 Soft (3–6 px), 4 Very soft (> 6 px): the blur disc diameter at 100 %. 5 Motion, 6 Wrong part in focus, 7 No subject (was *no bird*). R toggles the blur-scale panel, Shift+R makes the current frame the folder's reference. Older ratings show as `soft (v1)` etc.
- **Panel.** One 1:1 swatch per grade (PNG pixels = screen pixels; 112 px at 1920x1080, 80 px at 1366x768), rendered on the server by `field/blurscale.py`: the reference blurred with an anti-aliased, variance-matched disc by FFT in linear light (numpy and Pillow, no scipy). The reference is a detail-rich window in the AF box of the folder's best frame (rated Sharp first, then band sharp, similar focal length, same burst, highest p), the user's override, or one of four patterns (Siemens star, small print, line pairs / fine checker, natural texture). Below the swatches: the focus miss per grade in front and behind from the thin-lens formula, a depth bar, the diffraction note and the reference's source.
- **Example (park1, R52_6470, 500 mm f/7.1, lag-corrected 14.08 m, pitch 4.40 µm from EXIF).** The Airy disc is 2.17 px, above the 1.5 px Sharp limit, so Sharp means at the diffraction limit (≤ 2.2 px). Focus miss: Sharp up to 5.2 cm in front and behind, Slight 5.2–7.1 cm in front and 5.2–7.2 cm behind, Soft 7.1–14.2 cm in front and 7.2–14.5 cm behind, Very soft beyond. Reference: R52_6476 (band sharp, p 0.82, same burst). At about 8.1 m (park1 101EOSR5) the Soft limit is 4.6 cm.
- **Ratings CSV.** New columns `scale` (v2) and `bs_*` / `miss_*` (limits, Airy disc, pitch and source, focal length, f-number, focus distance and source, reference, focus miss at each limit), plus `box_backend`. The header is extended only with the first new rating, and only the header line is replaced: existing rows keep their bytes (checked with `diff` against the tracked file). Old rows are v1. `refit.py` reads both scales: only *sharp* passes, `nobird` = `nosubject`, v1 grades are labelled `(v1)` in the crosstabs; on the tracked (all v1) file its numbers are unchanged.
- **Deviations from the design:** no quadrature subtraction of the reference's own blur (it would cancel the small grades); effective Sharp limit = Airy diameter when larger; variance-matched disc kernel; the swatch window picked by detail inside the AF box; the Very soft swatch at its 6 px lower limit; a blind rating does not name an automatic reference frame.
- **Verified** (scratch viewer on port 8081 on symbolic links to 52 park1 frames; `--state-dir` and ratings first under `r52/rating_test` on the first SSD, and for the final run in a tmpfs scratch directory because the first SSD was unmounted during the session): headless Chrome at 1920x1080 and 1366x768 in both modes, no page scroll bars, no panel overflow, swatches 1:1, no console errors; pattern choice, override and Auto; a rating wrote a v2 row with the numbers above.
- **Open:** the limits are a first guess (1.5 / 3 / 6 px) and should be tuned on the user's first v2 ratings; `refit.py` part 3 failed with a singular matrix on the current ratings, also before this change (fixed on branch `rating-tags`, see the next entry).

## Update (2026-09-26): combined ratings, grade plus situation tags (branch `rating-tags`)

The user asked for the sharpness grades to combine with the situation categories: "the sharpness ones should be combinable with the 'situation' ones. Technically the 'wrong' sharp part is still beneficial for the part of the lib that detects sharpness through noise." The maintained description is in [viewer/USER-GUIDE.md](../docs/viewer/USER-GUIDE.md#rating-frames), [viewer/KEYS.md](../docs/viewer/KEYS.md), [viewer/ARCHITECTURE.md](../docs/viewer/ARCHITECTURE.md#ratings-csv) and [viewer/FOCUS-MODEL.md](../docs/viewer/FOCUS-MODEL.md#sharp-detail-samples).

- **Rating.** One optional grade (keys 1–4) plus any set of tags (5 Motion, 6 Wrong part in focus, 7 No subject). Keys 1–4 set or replace the grade and keep the tags; keys 5–7 toggle a tag and keep the grade; Delete clears grade, tags and point. A click on the active grade button removes the grade. A tag-only rating is valid. With a tag the grade means: Motion, the size of the motion blur; Wrong part in focus, the sharpness of the part that is in focus; No subject, the sharpness of whatever is in focus (first of No subject, Wrong part, Motion wins). The button tooltips and a note under the buttons say so.
- **In-focus point.** Shift+click (or Alt+click; many Linux window managers take Alt+click) in the viewer marks the part that is in focus, in full-resolution image pixels (the `af_boxes` system, inverse of the display rotation); a pink ring with a cross shows it, Shift+click on the mark removes it. It does not zoom or pan. On an unrated frame it only shows a hint.
- **Page.** Grid badge = grade letter plus small tag letters (for example `X` `M?`); filmstrip: dot plus tag letters. New filters *with a situation tag* and *wrong part / no subject, no point*. The disagreement filter uses the focus class (a tag, else the grade). Rating POSTs are serialised and rolled back on failure. The help overlay now lays the two key tables side by side, because it overflowed the window at 1080 px height.
- **Ratings CSV.** New columns `grade`, `tags` (`;`-joined, fixed order `motion;wrongpart;nosubject`), `focus_x`, `focus_y` (integers). `rating` stays as the label: the first tag in the order nosubject, wrongpart, motion, else the grade, so a reader of `rating` alone never counts a tagged frame as in focus. v1 rows and older v2 rows keep their bytes; the header is extended once, with the first new rating (unit-tested against the tracked file and against rows written by the rating-v2 code). `POST /api/rate` takes `{p, grade, tags, focus, shown}` and still accepts `{p, rating, shown}`. `field/blurscale.py` gained `rating_label`, `norm_tags`, `row_rating` and `focus_pass`; the automatic blur reference takes only grade Sharp without a tag as rated Sharp.
- **refit.py.** The focus pass is grade *sharp* with no tag. The class of a rating is a tag (nosubject, then wrongpart, then motion), else the grade; nosubject stays out of the focus question. New: a grade-by-tags crosstab, and the sharp-detail samples table (every rating with a grade, with `region` = `point` / `afbox` / `unmarked`; `--samples FILE`). Part 3 no longer crashes: the default `park1_subject.csv` predates fa4 (no `fa_s_bf25`), so every frame was dropped; without the detector the full `P_COEF` fit then ran on zero rows and the unpenalised intercept left the Hessian singular. Fix: default to `park1_subject_f7.csv`, use the viewer's subject snapshots, skip submodels with fewer than 8 frames or one class, and stop with a message when no frame is left. With the f7 CSV, parts 1–3 print the same numbers as before.
- **Verified** (scratch viewer on port 8096 on symbolic links to 52 park1 frames, scratch state and ratings): unit tests of 80 grade/tag/point combinations, replace, clear, the byte-identical rows and the single header rewrite; `refit.py` on v1, older v2 and combined rows; headless Chrome at 1920x1080 and 1366x768, keys and buttons combine, tags toggle, Shift+click and Alt+click mark the point (checked against the image-pixel mapping and on the server), blind ratings, filters, no page scroll bars, blur-scale panel and help fit, no console errors.
- **Open:** portrait frames were not tested with the point gesture (the inverse rotation is in `imagePt`); whether `nosubject` should count as a fail rather than be left out; whether the samples table should carry `box_backend`.

## Update (2026-09-26): the C++ sharpness library as the `cpp` box backend (branch `cpp-backend`)

Step 2 of 3 towards the C++ sharpness library (`sharplib`, main `907d3f1`, library version 2): the `cpp` box backend is implemented and `auto` prefers it. The maintained description is in [viewer/ARCHITECTURE.md](../docs/viewer/ARCHITECTURE.md#box-backend), [viewer/FOCUS-MODEL.md](../docs/viewer/FOCUS-MODEL.md#cpp-box-backend) (model and accuracy), [viewer/USER-GUIDE.md](../docs/viewer/USER-GUIDE.md#box-backend) and [INSTALL.md section 6b](../docs/INSTALL.md#6b-optional-c-sharpness-library-libsharp) (build and search paths). The library was not changed.

- **Measurement.** `field/cppbox.py` binds `libsharp` with ctypes (only `sharp_version`, `sharp_measure_u8` and the ISA queries; no import of the library's Python wrapper) and refuses any library version but 2. `boxbackend.cpp_box_measure` runs inside `fastframe.analyse`: the region `fastframe` decodes anyway is grown to hold the AF box plus the library's 32 px margin, with an even origin (the library rounds its region origin down to even pixels; with an odd origin the features differed), so the JPEG is decoded once. `boxbackend.worker_init` loads the library once per pool worker (`af_field._init`). Rows keep the library's features as `lib_*`, the `fa_*` columns mapped from its version-1 features, and `box_backend = 'cpp'`.
- **Model** (`field/cppmodel.py`). Box only: the library's own contrast model (`es_c50`, `es_n50`, `ob_q25`; bands and the *wrongpart* / *noedge* rules as in `src/sharp.cpp`), in float32. With the detector: `focus_abs`'s subject stage on top, with p_bird fed the fa2 p of the mapped `fa_*` columns and the contrast band as the box band. Out of fold (leave one burst out, the 249 frames the user rated, burst-cluster bootstrap): box only 0.747 [0.688, 0.801] against 0.695 for the fa2 box model refit the same way (+0.052 [-0.007, +0.102]); with the detector 0.811 [0.744, 0.863], the same as fa4 on the python features (0.811). The contrast model is conservative (pass rate 0.265 against a sharp share of 0.365). `analysis-scripts/focus_abs/cpp_model.py` reproduces the table.
- **Rescoring.** The viewer's `rescore` and `af_field.box_only` rate `cpp` rows with `cppmodel.classify_row` from the stored features (about 0.16 s extra per 7,200 cpp rows); `python` / `numpy` rows keep the vectorised `focus_abs` path.
- **`auto`** takes `cpp` when `libsharp` loads, else `python`, else `numpy`, and logs why (`C++ library disabled (MAGPIE_SHARPLIB=0)`, `C++ library not found (...; set MAGPIE_SHARPLIB)`, a version mismatch). A worker that cannot load the library produces a `python` (or `numpy`) row, which is re-analysed later. `cpp` is its own cache family, so switching to or from it re-analyses a folder in pass 1b.
- **AF panel.** For `cpp` rows the *Sharpness* section shows *Fine-detail contrast* (`es_c50 - es_n50`, both values, qualifying tiles), *Outline blur σ* (`ob_med`, `ob_q25`, `ob_n`; wrong part at 3 px with 22 points), *Noise σ* (`noise_ref`) and *Box features: cpp (C++ sharpness library, contrast model)*; the wrong-part note uses `lib_ob_med`.
- **Verified.** Equivalence (`analysis-scripts/viewer/cpp_equiv.py`, 837 manifest frames, `MAGPIE_SUBJECT=0`): all `lib_*` features bit-identical to `sharplib.measure_cr3`, AF boxes equal to the manifest's, bands identical to the library's on all 836 measured frames, p bit-identical on 835 and within 2 float32 ulp on one; the `sharp_cli` CSV and A2's `g4f_avx512.csv` agree within their 5 printed digits. The out-of-fold table is the same from the viewer's rows as from the CLI CSV. `af_field.py` with the detector (24 park1 frames) and `--detector off` from the cache; stored bands equal `classify_row` on reload; switching `cpp` to `python` to `cpp` in `af_field.py`; `MAGPIE_SHARPLIB=0`, a missing library and `MAGPIE_FASTBOX=0` fall back with the reason shown. Viewer on port 8095 with scratch state and symbolic links to park1 frames: `cpp`, then `python`, `auto` (cpp), `numpy`, `cpp` again, each re-analysing the folder in pass 1b and publishing rows of the new backend; the detector pass on cpp rows; the AF panel in headless Chrome for a cpp row and a python row.
- **Timings** (400 park1 frames, box only, fresh state, two rounds, serialised with `flock` on `r52/bench.lock`): viewer pass 1 at `-j 8`: `cpp` 5.0 / 6.9 s, `python` 7.6 / 14.8 s, `numpy` 14.1 / 20.2 s (the second round on a busier machine). `af_field.py -j 1` pinned with `taskset -c 2`: `cpp` 23.2 / 23.6 s (58 ms per frame), `python` 37.8 / 37.8 s (95 ms), `numpy` 59.2 / 56.8 s (145 ms).
- **Open.** In the `cpp` path the libjpeg-turbo region decode takes about 36 ms of the 58 ms per frame; the library's own luma crop decoder is faster but not exported (it would need a new library function). The ratings CSV snapshot has no `lib_*` columns (`RATE_COLS` left alone while the rating-tags work changes that area). Cached `cpp` rows do not record the library build, so a change of the library's features within version 2 needs the cached cpp rows re-analysed (switch to `python` and back, or drop them from the cache). `P_COEF` is reused, not refitted on the library features. Windows is untested (the `sharp.dll` search is in place).

## Update (2026-09-26): library view, what the C++ library sees (branch `lib-view`)

For the frame on screen the viewer shows what the C++ sharpness library analysed in the AF box and which pixels decide its score. The maintained description is in [viewer/USER-GUIDE.md](../docs/viewer/USER-GUIDE.md#the-library-view), [viewer/FOCUS-MODEL.md](../docs/viewer/FOCUS-MODEL.md#reading-the-library-view) (how to read it), [viewer/ARCHITECTURE.md](../docs/viewer/ARCHITECTURE.md#library-view) (endpoint, cache) and [viewer/KEYS.md](../docs/viewer/KEYS.md) (`v`).

- **Library.** `sharplib` branch `lib-debug` adds `sharp_measure_debug_u8` / `_f32`, `sharp_debug_free` and `sharp_debug_version()` (1). The call runs the normal measurement and also returns the analysed crop, the noise and grain maps, the noise blocks, every steepness tile of every grid offset, the edge masks of both gates, the outline points and the model's terms. The features, p and band are bit-identical to the normal call on each ISA path (library test `debug_test_real`: 105 real frames x 3 ISAs x u8/f32). The API is additive (`SHARP_VERSION` stays 2). The recording code is compiled only into separate units, so the normal kernels' machine code is unchanged. The branch also fixes an older ODR bug in `src/simd.h` that broke sanitizer builds.
- **Server.** `field/cppbox.py` binds the debug call (optional: an older library still serves the `cpp` backend). `field/libview.py` decodes exactly the library's region and runs the debug call; `GET /api/libview?p=FILE` returns JSON, `GET /api/libview/img` five PNG layers; `LIBVIEW` keeps the last 6 frames. Without the library or its debug API the view says *Needs the C++ library: ...* and names the backend of the frame's box features.
- **Page.** `v` or *What the library sees* in the AF panel. The crop is shown at 100 % when it fits, else scaled down to fit, never scrolled; the explanation column becomes two columns (then a smaller font) when it does not fit. Layers: noise map, noise blocks, tiles (gated tiles dashed with a cross), selected edges (fine or outline gate), outline points by sigma; grid offset buttons; hover readout. *Why this score*: terms, z, p, band, thresholds, pass line, wrong-part rule, comparison with the stored row. Layout: *Side by side* (default; the main image on the left, the view on the right, a draggable divider, width remembered), *Full* (over the whole image area), or *On image* (the layers on the main image through `drawFrame`'s transform). The view follows navigation (debounced 120 ms). With scores hidden (H) the view stays closed and the server returns no measurements.
- **Verified.** `analysis-scripts/viewer/libview_equiv.py` on the 64 single-box park1 frames: features equal the stored `lib_*` values and `sharplib.measure_cr3`, band and p equal the library's, 64 of 64. Timing (Zen 5, file in the OS cache): idle machine, first request median 35.8 ms (decode 27.2, debug measure 3.1), repeated 2.9 ms, five layers 16.7 ms; under load from other jobs 55.6 / 3.5 / 21.2 ms. Headless Chrome at 1920x1080 and 1366x768, with and without the info panel: every layer and control, the hover readout, navigation, blind mode, a frame without a subject box, a portrait frame (panel and on-image), no page scroll, the explanation column never clipped, no console errors. Registration on the main image: the crop drawn through the layer hook matches the image with a minimum difference at shift (0, 0) at 100 % (landscape and portrait) and 200 %.
- **Open.** Thin edge and point masks lose pixels when the crop is scaled down (use *On image* at 100 %). The info panel (`#pinfo`) keeps its own scroll bar at 1366x768, as before. Timings from a cold disk were not measured. Windows is untested.

## Update (2026-09-26): library version 3 (grain cap, texture fallback, 16 tile grids)

`sharplib` main `14682c5` is library version 3, debug API version 3. The viewer follows it:

- **Binding** (`field/cppbox.py`). `VERSION = 3`: `sharp_features` gains `tx`, `tx_ok`, `tx_s`, `p_tex` (the texture measure). `DEBUG_VERSION = 3`: `sharp_debug` gains `grain_measured[5]`, `grain_limit[5]` (grain cap), `tex_energy[3]`, `tex_grain[3]`, `tex_fallback`, and at its end `n_grid` and the per-grid arrays `grid_x`, `grid_y`, `grid_es_c50`, `grid_es_n50`, `grid_tiles_c`, `grid_tiles_n` (16 grids). A debug tile's first field is now the grid index.
- **Model** (`field/cppmodel.py`). The library's new default coefficients (b0 -0.76648, es_c50 122.11794, es_n50 -127.61960, ob_q25 -0.81939, ob_missing -0.96942) and its texture fallback: a *noedge* box with `tx_ok` takes p = `p_tex` and its band (`SHARP_TEX=0` turns it off, as in the library). `MODEL_V` is `lib3g16` and every cpp row stores it as `lib_model`; `boxbackend.compatible` treats cpp rows with another value as stale, so folders analysed with library version 2 are re-analysed with the cpp backend when they open (91 frames in 0.6 s on the real2 ladder).
- **Library view.** The *Edge steepness* table is a 4 × 4 matrix of the 16 grids (x columns, y rows; the fine or outline value as the switch, both plus tile counts in the tooltip); a click on a cell shows that grid's tiles. The header's *x* / *y* grid buttons appear only when the explanation column is hidden. *Why this score* says when p is the texture score. The help card's grid section is rewritten. The two-column explanation layout is refused when it would leave the picture under 240 px (then one tight column).
- **AF panel.** A *Texture* row (`p_tex`) for cpp rows whose band comes from the texture fallback.
- **Verified.** `analysis-scripts/viewer/cpp_equiv.py` against the new build and a fresh `sharp_cli` CSV: all 837 manifest frames equal (features exact, bands identical, p bit-identical on 836 measured frames). Headless Chrome at 1920 × 1080 and 1366 × 768: grid picking by cell and by button, side by side / on image, help card fits at 12 px, no page scroll bars, no console errors. `tools/check_imports.py` OK.
- **Why the 16 grids.** The four diagonal grids covered a 192 px box with one tile each, at the top-left or bottom-right only. With 16 grids every corner placement counts. Label-free shift stability improves (logit spread within / between 0.310 to 0.278; −24 % on boxes over 240 px, −4 % on smaller ones); LOBO accuracy 0.755 to 0.775 [+0.000, +0.043]; the synthetic ISO ladder loses 3–4 of 159 frames at 12800 / 25600. The R52_6489 / R52_6490 pair (0.91 vs 0.8 in the report) is not a placement problem: the second frame's eye region has almost no fine-over-outline contrast in any tile. Details in the library's README ("Tile coverage").

## Update (2026-09-26): Subject rating mode and subject sources (branch `subject-mode`)

Design: `notes/superpowers/specs/2026-09-26-subject-mode-design.md`; plan: `notes/superpowers/plans/2026-09-26-subject-mode.md`. A second rating mode, *Subject*, rates the sharpest zone of the subject wherever the AF box is, next to the shipped *AF box* mode. Each mode works with three subject sources (Camera, YOLO, Hybrid), so every frame has six bands, switched live on the page (M, S). The maintained description is in [viewer/FOCUS-MODEL.md](../docs/viewer/FOCUS-MODEL.md#subject-mode-and-subject-sources) (sources, features, models, evaluation, speed), [viewer/USER-GUIDE.md](../docs/viewer/USER-GUIDE.md#rating-mode-and-subject-source) and [viewer/KEYS.md](../docs/viewer/KEYS.md).

- **Library** (`sharplib` branch `subject-mode`, worktree `<sharplib>`, `SHARP_VERSION` stays 3, the API is additive): `sharp_subject_rgb_seeded` (the subject finder with an optional prior mask; a NULL seed is bit-identical to `sharp_subject_rgb`) and `sharp_measure_mask_u8` / `sharp_measure_mask_debug_u8` (the v3 kernels inside a mask: tiles at least half inside the mask grown by 8 px; the sharpest 3 × 3-tile zone and all qualifying tiles). The normal and debug kernels keep their machine code. ctest 7/7.
- **Sources** (`field/subject_cpu.py`, `field/frame.subject_sources`, `af_field.subject_work`). Camera: the finder seeded from the AF box, CPU only. YOLO: the existing mask. Hybrid: the finder seeded from the YOLO mask's core, the YOLO mask when the finder separates nothing. One grey decode per frame shared by all sources. Per source: the AF-box-mode subject features and the Subject-mode features under its own column prefix (`cs_`, `fa_s_` / `fa_sm_`, `hs_`), a packed mask, a version (`src_v`). The YOLO columns are bit-identical to `frame.subject_features`.
- **Models** (`field/cppmodel.py`). AF-box mode per source: the shipped rule on that source's columns (YOLO unchanged, bit for bit, on 840 frames; Camera and Hybrid with `P_COEF_SRC`). Subject mode: `classify_subject`, a logistic on the zone's `es_c50`, `es_n50`, `ob_q25` per source, with the bands *nodata*, *nosubject*, *noedge*, then sharp / likely / unsure / soft. `bands(r)` returns all six.
- **Server** (`af_viewer.py`). Pass 2 runs Camera on the CPU pool first (2 × `-j` workers), then YOLO + Hybrid in the detector pool; `/api/folder` and `/api/status` report every source's state, count, rate and the reason when it cannot run, and the second bar's label. A source that cannot run in this viewer is off; stored results of an off source stay in use (except YOLO / Hybrid under `--detector off`, which blanks them). Frames carry `bands` (six keys: p, band, rank, ranked count) and bursts their best frame and counts per key. `GET /api/subject?p=` returns each source's confidence, box, zone and mask outline; `GET /api/libview` takes `&mode=subject&src=`; `POST /api/rate` records `mode` and `source`, and the ratings CSV gains `mode`, `source`, `band_<key>`, `p_<key>` and the per-source columns.
- **Page** (`viewer/index.html`). Toolbar groups *Rating* (AF box / Subject) and *Source* (Camera / YOLO / Hybrid), remembered in the browser; greyed and crossed-through sources with the reason in the tooltip, `…` while computing. Switching re-projects bands, stars, best frames, burst headers, filters, the AF panel and the library view without reload. Overlay: the active source's mask outline (orange / cyan / green) and, in Subject mode, the rated zone in the band colour. AF panel: a *Subject sources* table (both bands per source), the line *AF box: X · Subject: Y (box lagged)*, a note when the sources disagree. New filter *no subject found*. Help card updated.
- **Evaluation** (run once, the 249 frames the user rated, leave one burst out, burst-cluster bootstrap): AF box YOLO shipped 0.831 (in sample); AF box Hybrid 0.811, Camera 0.783; Subject Hybrid 0.775, Camera 0.763, YOLO 0.735. At least one source recovers 5 of the 8 sharp-rated frames whose box lagged. The Subject mode is below the AF-box mode on these ratings; it is a second view, not a replacement. Mask-aware beats the bounding-box baseline by 0.03 to 0.06. The zone size (3 × 3 tiles) was chosen on unrated frames only; all tiles score higher on the rated frames and are reported, not adopted.
- **Verified.** `analysis-scripts/viewer/cppmodel_src_test.py` (YOLO band unchanged; per-source rules); `analysis-scripts/viewer/subject_equiv.py --journal` (12 frames × 3 sources: the viewer's journal rows equal an offline run); `subject_equiv.py --offline` and `analysis-scripts/viewer/subject_cpu_test.py` earlier on the subject test set; library ctest 7/7. Headless Chrome (`.scratch/ui/check.mjs`) at 1920 × 1080 and 1366 × 768, on a viewer with all sources and on one without the detector (YOLO / Hybrid greyed, Camera computed live): switching without reload, greyed sources, remembered choice, projection of every key, burst best frames, overlay outline, AF panel, library view in Subject mode, the rating row's `mode` / `source`, the help card, no page scroll bars, no console errors.
- **Speed** (Zen 5): one process, median per frame: Camera 117.6 ms, YOLO 399.4 ms, Hybrid +136.6 ms. Viewer at `-j 14`: Camera 12.4 frames/s, YOLO + Hybrid 3.2 frames/s. Viewer at `-j 2`: Camera 204.8 ms median per frame.
- **Open.**
  - R52_6465 (in-focus leaf in front of a soft subject): Hybrid's AF-box band is *sharp* (p 0.861), which the design forbids; its Subject band is *likely*. A possible fix, not applied: intersect the Hybrid seed with the Camera mask.
  - After the external SSDs went offline, these were not re-run: `subject_equiv.py --offline`, checks 2 to 4 of `subject_cpu_test.py`, anything with the YOLO detector, the rated evaluation.
  - The library's code review (2026-09-26) found issues that are not fixed: `tjMCUWidth[-1]` for `TJSAMP_UNKNOWN` (`sharp.cpp`), `model()` returning a reference after the lock is released, `(int)NaN` indexing in the f32 kernels on non-finite input, a possible endless ISO-BMFF walk on a crafted CR3, exceptions that can cross the C ABI in `cr3_batch`, missing NULL / stride checks, stale `U` / `BS` after the background refit in `subject.cpp`, confidence 0 for large seeds (`nring` < 16), `int n` in `hybrid_mask`, and 130 to 180 ms in the max-flow on flat regions. Its speed ideas (graph reuse, flat early-out, a smaller `hybrid_mask` box) target 16 to 18 ms per crop for the seeded finder (28 ms now).
  - Not tested: Windows / MSVC, TSan.

## Update (2026-09-26): EXIF readout (branch `exif-readout`)

- **Key `e`** cycles a small semi-transparent readout in the top-left corner of the image: off → basic (file, capture time with hundredths, `burst N · frame i / n`) → shooting (+ focal length, shutter, aperture, ISO, exposure compensation when not 0, lens, body) → settings (+ exposure mode, compensation, metering, white balance, drive, shutter type, IS, quality, AF mode, area, subject, Servo case, WAT, picture style, sharpness, noise reduction). It is drawn in the viewer (`#vexif`, in a new `#tl` column together with the HUD and `#vprog`) and over the browse preview (`#pexif`); level in `afv.exif`. Code: the `EX` block in `viewer/index.html` (`exifLines`, `exifUpdate`, `exifFetch`, `exifCycle`); `exifUpdate` runs from `renderInfo` and `showFrame`, so every selection change updates it without a request.
- **Metadata.** `field/fastmeta.py` reads five more tags, `ExposureCompensation` (Exif IFD 0x9204), `Quality`, `MeteringMode`, `CanonExposureMode` (CameraSettings 3, 17, 20) and `WhiteBalance` (ShotInfo 7), with the ExifTool 13.59 tables in `fastmeta_tables.py` (the generator `analysis-scripts/pyopt/fastmeta_tables.pl` lists them). `meta.exif_args` asks exiftool for the same tags from the same groups (`TAG_GROUP`: `Canon:`, `ExifIFD:`), so the exiftool fallback gives equal dicts; checked on 131 frames of the test set, 0 mismatches. The frame rows (`frame.py`, `fastframe.py`, `cr3compat.meta_row`) carry them as `expcomp` and the four tag names; they are in `FRAME_COLS`. `CACHE_V` was not bumped: old cache rows simply lack the five keys, and the page then calls the new `GET /api/exif?p=FILE` (`exif_fields`, `EXIFS` LRU) once per frame at the settings level and merges the answer into the row.
- **Speed.** `fastmeta.meta` on the 914 test-set headers: 231–262 µs per frame before and 235–260 µs after (within run-to-run noise). A fresh analysis of `field0925_100EOSR5` (217 frames) took 2.9 s with the detector off.
- **Tested** (headless Chrome over CDP at 1920 × 1080 and 1366 × 768, `exif_readout/ui_test.mjs` on the scratch SSD): off by default, appears at the top-left under the HUD, the four levels cycle with `e` in both modes, the level survives a reload, the text follows ArrowRight and PageDown, stays top-left at 100 % zoom, the help card lists `E` twice, no page scroll bars, no console errors. The lazy `/api/exif` path was checked by deleting the five keys from a row. `/api/exif` on a path outside the roots answers 403.

## Update (2026-09-27): FastStone-style copy list, C C without the dialog

This replaces the single cull root of the 2026-09-25 culling update. Details: [USER-GUIDE, Culling](../docs/viewer/USER-GUIDE.md#culling-c-and-c-c).

- **Keys.** C C (the second C within 500 ms, `CULL_DOUBLE_MS`) copies the frame into the last used folder without opening the dialog (`POST /api/cull {path, last: true}`; a 412 when nothing was copied yet opens the dialog). A single C opens the dialog after 500 ms. The frame is taken at the first C.
- **Copy list.** The dialog lists the last 20 folders copied into (`cull_recent` in `config.json`), anywhere on the disks, most recently used first. New folders: a full path or a plain name next to the selected folder (Tab), or the desktop folder dialog (B, `POST /api/cull/pick`). Delete removes a folder from the list (`POST /api/cull/forget`). Only the last path component is created; the parent must exist.
- **Removed.** `--cull-root` and `POST /api/cull/root`. On the first start without `cull_recent`, the list is seeded from `culls.csv` and the subfolders of the old saved `cull_root`.
- **Safety kept.** Copy only, no overwrite, 256 MB space margin, destinations inside browsed roots refused (realpath). New folders and Browse are accepted only from a loopback client; LAN clients can copy into listed folders only.
- **Not tested live.** The native Browse dialog (it would have opened on the user's desktop); the endpoint shares `pick_folder` with *Open folder…*.

## Update (2026-09-27): AF+Subject prototype, library-view fallback, per-burst blur reference

Details: [FOCUS-MODEL, AF+Subject mode](../docs/viewer/FOCUS-MODEL.md#afsubject-mode) (the USER-GUIDE section was removed with the mode), [The library view](../docs/viewer/USER-GUIDE.md#the-library-view), [The blur-scale panel](../docs/viewer/USER-GUIDE.md#the-blur-scale-panel).

- **AF+Subject rating mode (prototype).** A third rating mode (`S.rmode = 'mix'`, toolbar *AF+Subj*, M cycles three modes). The library view measures the source's mask clipped to the AF box ± 160 px (`libview.analyse_subject(..., afsub=True)`, `AFSUB_PAD`); the occluder exclusion still runs on the full mask, and the score uses the Subject coefficients. There is no analysis-pass feature or stored band for it: the grid, stars and filters use the AF-box band on single-box frames and the Subject band elsewhere (`bandKey(f)` in the page). Ratings record `mode = mix`.
- **Library-view fallback.** `GET /api/libview` walks a chain per asked mode and returns `asked`, `mode` and `fallback {to, why}`; the frame centre (1024 px square, `libview.CENTRE_SIDE`, `mode=centre`) is the last step, so the view is empty only when the frame is not analysed, scores are hidden or the library is missing. Multi-point frames are measured on their in-focus points' bounding box (`libview.points_box`, reply `points: true`). The page shows a toast once per change (`LV.fb`), an orange badge and a note.
- **Blur reference per burst.** The automatic reference ranks the same burst first; Shift+R pins a frame for its own burst only (`blur_ref` is now a list per folder; a legacy single path applies to its burst). `POST /api/scale/ref` takes `cur` to clear the current burst's pin.
- **Tested** on `field0925` (3714 frames) with a scratch state dir, `--detector off`: curl over single-box, no-subject, multi-point and no-AF-box frames in all three modes; headless Chrome for the button, the toasts (start, change and "back to"), the badge, the per-burst blur reference across three bursts, no console errors. No benchmarks.

## Update (2026-09-27): AF+Subject combined band

Details: [FOCUS-MODEL, AF+Subject mode](../docs/viewer/FOCUS-MODEL.md#afsubject-mode) (the USER-GUIDE section was removed with the mode).

- **Stored band.** The AF+Subject mode now has its own band per source (`mix.camera`, `mix.yolo`, `mix.hybrid`; `cppmodel.BAND_KEYS` has nine keys). `cppmodel.combine(r, box, sub, src, full)` applies the rule table agreed with the user: agree, lag, part (Canon's order eye, head, upper body, body, through `field/parts.part_verdict` when that module exists), onsub, offsub, nosub, nobox, none. `af_viewer.source_bands` stores the case as `c_mix.<source>`; `Store.score` appends it as `bands['mix.<source>'][4]`. Ratings gain `band_mix.*` / `p_mix.*` (the header of an existing file is extended, rows untouched).
- **Page.** `bandKey` is now simply the mode and source. The AF panel names the deciding case (and part). The big panel's source table has an *AF+Subj* column, and there is a *Parts* line when `pt_*` columns exist. A new filter, *AF box and subject disagree* (`boxsub`), selects the lag, part, onsub and offsub cases. The library view picks subject, box or afsub by case (`lvMixMode`).
- **Numbers.** In sample on 219 rated frames: AF+Subject 0.831 / 0.863 / 0.868 (Camera / YOLO / Hybrid) against the AF-box mode 0.795 / 0.849 / 0.854. `ON_COV` / `ON_OFF` are provisional.
- **Tested.** `analysis-scripts/viewer/cppmodel_src_test.py` (`check_combine`, 20 synthetic cases). Scratch viewer on `field0925`, `--detector off` (Camera only): agree 2269, nosub 377, onsub 365, none 238, lag 116, offsub 27, nobox 11 frames.

## Update (2026-09-27): subject parts (eye, head, upper body, body), merged from branch `parts`

Details: [FOCUS-MODEL, Subject parts](../docs/viewer/FOCUS-MODEL.md#subject-parts-eye-head-upper-body-body), [ARCHITECTURE, Subject parts](../docs/viewer/ARCHITECTURE.md#subject-parts-eye-head-upper-body-body).

- **Stage.** `field/parts.py` (`PARTS_V = 'p1'`) finds the parts of the YOLO subject in Canon's priority order with a pose model on the CPU (onnxruntime): YOLO11s-pose for people (AGPL-3.0), RTMPose-m AP-10K for animals (weights not cleared for commercial use). Each part is measured with the library's Subject mode on the subject mask inside the part box. It runs as the pseudo-source `parts` after YOLO in the detector pool and stores `pt_*` columns in the journal. It runs only when both model files resolve (`MAGPIE_MODELS`, or `MAGPIE_PARTS_*_MODEL` absolute paths); `MAGPIE_PARTS=0` turns it off. `launch.py --get-models` (or `tools/parts_models.py` on its own) downloads the models; `analysis-scripts/viewer/parts_backfill.py` adds parts to an existing journal.
- **Band.** `cppmodel.combine` uses `parts.part_verdict` as the `part.<level>` case (on-subject disagreements only); without a verdict it falls back to the AF-box band (`onsub`). The coefficients are provisional (`PARTS_COEF_PROVISIONAL = True`). On the 42–44 on-subject rated frames the part verdict does not beat the fallback yet (Camera 0.68 against 0.61, YOLO 0.74 against 0.76, Hybrid 0.77 against 0.74; the eye level ties, the upper level loses), so a fit on part-level ratings is the next step.
- **Page.** *Parts* line in the big AF panel; *Subject parts* overlay (Settings, on by default, only with scores shown), with the deciding part thicker and labelled.
- **Experimental, off by default (later the same day).** The user turned the stage off for now. *Settings → Experimental → Subject parts* switches it back on: `POST /api/parts {on}` saves `parts_experimental` in `field/_viewer/config.json` and re-scores the open folders. While off, `Store.parts_ok` is false, the detector pass skips the parts, and `Store.score` blanks the stored `pt_*` columns, so the AF+Subject band falls back to the AF-box band (`onsub`) and the page shows no parts. The stored part results stay in the journal.
- **Cost.** field0925, 3,395 frames with a subject box, 16 workers of 1 thread: 39.4 s, 11.6 ms of wall time per frame (pose 132 ms, part measurement 37 ms per frame in a worker).
- **Tested.** `cppmodel_src_test.py` passes. Scratch viewer on field0925 with the subagent's parts journal: part.eye 203 / 206 / 162, part.upper 69 / 83 / 49, part.body 80 / 70 / 65 frames (Camera / YOLO / Hybrid); onsub down to 7–13. `subject_cpu_test.py` fails its two Hybrid checks (3 of 36 masks differ from the stored `run.py --seed yolo` masks) on main before the merge too; not caused by this change, not investigated.
- **Not validated.** People and mammals (field0925 is birds only); bird flight poses and back views.

## Update (2026-09-27): zoom follows the rating mode; AF+Subject removed from the page

- **Zoom and follow.** In the Subject mode, F, Z (at fit) and follow (L) centre on the subject box of the active source (`zoomTarget`: `/api/subject` box, else the YOLO `subj_box`), and on the AF box when the frame has no subject. The AF-box mode keeps the AF box. Switching the rating mode or the source re-centres a zoomed, following view. When the subject is still loading, the view starts on the AF box and `subjFetch` moves it when the data arrives (`V.pend`), unless the user panned or zoomed. The HUD says `follow subject` in the Subject mode.
- **AF+Subject removed from the page.** The user found it did not work well. Gone: the toolbar button, the third step of M (now a switch between the two modes), the Settings button, the *AF box and subject disagree* filter, the AF panel's case note, the *AF+Subj* column of the source table and the `mode=afsub` library-view request. A stored `rmode = 'mix'` reads as the AF-box mode. The *Subject parts* overlay now labels the highest-priority part measured instead of the deciding part.
- **Kept on the server.** `cppmodel.combine`, the `mix.<source>` bands and `mode=afsub` in `/api/libview` stay, so `ratings_user.csv` keeps its nine band columns and older rows stay valid.
- **Tested.** Inline script parses (`node --check`); headless Chrome on a scratch server (6 park1 frames, Camera source): no page exceptions, the view centres on the AF box in the AF-box mode and on the subject box in the Subject mode, M re-centres, follow tracks from frame to frame, the Settings page and the library view work.

## Update (2026-09-28): library view on the RAW decode

- **Switch.** *JPEG* / *RAW* buttons in the library view's header (`LV.dec`, remembered as `afv.lvdec`). *RAW* asks `/api/libview?...&dec=raw`: the library measures grey levels made from the CR3 sensor data instead of the embedded JPEG. The header says *· RAW*, the explanation column notes that `p` and the band are indicative only (the model was fitted on JPEG features) and the stored-row comparison is hidden.
- **Decode.** `field/rawcrop.py`: the crxfast library (ctypes, `MAGPIE_CANON_CRXFAST`, else `../crxfast/build`) decodes the sensor window, with the open handles of the last 4 frames cached; else rawpy unpacks the frame, one frame cached; region mosaic at the JPEG-to-sensor offset (`crop_left_margin`, `crop_top_margin`), black level, white balance, Malvar-He-Cutler demosaic, camera-to-sRGB matrix from `rgb_xyz_matrix`, linear luma, tone curve fitted per region on 4 x 4 block means against the JPEG grey. `libview._grey` swaps it in; `af_viewer.py` adds `dec` to the cache key and layer URLs and answers `unavailable` without rawpy or for a non-CR3 file.
- **Cost.** AF-box view, first request of a frame, 20 park1 frames on a Zen 5: median 89 ms with crxfast, 348 ms with rawpy, 46 ms for the JPEG. Earlier rawpy-only measurement: AF-box view 181 ms against 28 ms (JPEG); Subject view 162 ms against 100 ms.
- **crxfast vs rawpy** (765 park1 frames): sensor windows, white balance, colour matrix, crop and white level identical on all 765; black level identical on 701, 1 DN apart in one or two channels on 64 (Canon ChannelBlackLevel against LibRaw's optical-black mean). On those 64 the grey crop differs by at most 1 level on at most 0.5 % of its pixels, `p_sharp` by at most 0.010, band identical on all 765. With `MAGPIE_CANON_CRXFAST` pointing at a missing file (or set to `0`), `grey()` and `luma()` are bit-identical to the rawpy-only code on 40 frames.
- **Tested.** Scratch viewer on four park1 CR3s: box and Subject (YOLO) views for both decodes, all layer PNGs 200, no server errors; headless Chrome toggle test (header, note, stored choice, switch back) with no page exceptions. RAW vs JPEG crop correlation 0.985; the RAW crop has about 3 times the high-pass noise at ISO 8000.
- **Known bug, not fixed.** An empty `ratings.csv` given with `--ratings` crashes the server at start (`ValueError: I/O operation on closed file` in `Ratings.__init__`); deleting the empty file works around it.

## Update (2026-09-28): follow the zoomed subject

- **Why.** With the AF box on a leaf next to the bird, the user punches in on the bird and steps through the burst. The held zoom point below kept the image position, and its margin (a quarter of the box side) often counted the bird as on target, so follow snapped back to the leaf.
- **Behaviour.** `V.view.hold` became `V.view.anchor`, set by `anchorAt` after a zoom at the mouse or a pan. Within 32 px of the zoom target: `null`, follow the target. Inside a subject box (any fetched source, or the row's YOLO box; `subjects(fr)`, the smallest box holding the point): a subject anchor. It stores the point's offset `d` from that source's Subject zone centre (the `zone` of `/api/subject`, a fixed-size square on the subject's core), and `yd` from the row's YOLO box centre. Elsewhere: a point anchor, which keeps the image position as before. `followTarget` places the view at the nearest zone of the same source (within 3 subject sizes, at least 600 px) plus `d`, else at the row's YOLO box plus `yd` while the frame's subjects load; `V.pend` makes `subjFetch` re-apply the zone when they arrive. The zoom level is never changed. The HUD says `follow zoomed subject` or `zoom point held`.
- **Why the zone.** A first version kept the point's relative position in the subject box. On R52_7842 the YOLO box grew to take in the tail, and the view slid onto the tail. The zone centre stays on the body, and a fixed pixel offset does not scale with a box that changes shape.
- **Tested.** Headless Chrome on park1 R52_7840–7849: a wheel zoom on the bird's left side outside the AF box tracks the bird over all 10 frames (two bursts), with the camera zone every frame; with `/api/subject` delayed by 800 ms the view first follows the row's YOLO box and settles on the zone when the subjects arrive; a zoom on grass gives `zoom point held` and keeps the position; F goes back to `follow AF`; no page exceptions.

## Update (2026-09-28): held zoom point (superseded by the section above)

- **Behaviour.** A zoom at the mouse (wheel, click) or a pan that lands on a point away from the zoom target (the AF box, or the subject in Subject mode, plus a quarter of its larger side, at least 64 px) sets `V.view.hold`; `followTarget` then keeps that image position from frame to frame instead of re-centring. The HUD says `zoom point held`. Zooming or panning back onto the target, F, Z, fit and a rating-mode switch clear it (`zoomCenter` and `fitView` make a new view without `hold`; `setRating` clears it). Frames without a target already kept the position.
- **Tested.** Headless Chrome on six park1 frames: wheel zoom at (1000, 1000) holds the centre over two frames; F clears it and follow resumes; wheel zoom on the AF box keeps following; a pan off the box holds it; M re-centres on the subject; no page exceptions.

## State: working, tested, running

- Server: `af_viewer.py` (454 lines). UI: `viewer/index.html` (921 lines, a single file with inline CSS and JS, no external libraries).
- It was last running as PID 2742751 on `http://<host>:8052/`, root `$MAGPIE_RAWS/park1` only. It does not survive a reboot.
- Start it with:

  ```
  cd <repo>
  python3 af_viewer.py $MAGPIE_RAWS/park1 [MORE_ROOTS ...] --port 8052 --host 0.0.0.0 [-j N]
  ```

  `-j` defaults to cpu_count − 2 analysis workers. The server prints the URL and a LAN note to stderr.
- `--host 0.0.0.0` makes every file under the roots readable from the whole LAN. `--host 127.0.0.1` keeps it local. The user has been told this.

## Architecture

### Server (`af_viewer.py`)

It reuses the field analysis code by import. Two constraints hold:

- The viewer runtime does not import from `core/` or `analysis-scripts/`. The research toolchain in `core/` stays standalone and keeps its own copies (for example `core/af_bird.py` keeps its own `read_cr3`; the viewer's is in `field/cr3.py`). `tools/check_imports.py` checks the import closure of `af_viewer.py` and `af_field.py`.
- Changes to the numpy reference path (`field/frame.py`, `field/focus_abs.py`, `field/burst.py`, `field/sharp.py`) must keep its results identical, or be deliberate model changes that are documented as such.

- **Per-frame analysis:** `af_field._init(None)` and `af_field._work(path)` run in a shared `ProcessPoolExecutor` (`pool.map`, chunksize 2). This call goes through `field/frame.analyse`. It needs processes, not threads, because `frame.analyse` uses a global ExifTool and is not thread-safe. `_work` returns `{file, dir, path, error}` on failure.
- **Burst scoring:** `field.burst.analyse(pd.DataFrame(rows))`, then `field.burst.summarise(frames)`. It takes about 1.2 s for 3,528 rows (162 bursts).
  - Bursts split on a time gap > 0.3 s, a change of folder, or a change of settings.
- **Cache:**
  - Key: `f'{af_field.CACHE_V}:{abspath}:{size}:{int(mtime)}'`; `CACHE_V` is `'f3'`, the same format as `af_field.py`.
  - Seeds: every `field/*/cache.json` is read, and only keys under the roots are kept. 7,389 park1 rows load in 1.1 s.
  - New rows are written atomically to `field/_viewer/cache.json` (tmp file, then `os.replace`). The seed caches are never written.
  - Each call to `folder()` lists the files again and compares signatures, so it picks up new, removed and changed files.
  - Error rows are cached until the file's size or mtime changes.
- **Images:**
  - All images come from the CR3 header; no raw decode.
  - `/api/thumb`: the PRVW JPEG decoded with `tjdec` at scale 4, about 405×270, quality 80, about 32 KB. Held in an LRU of 6,000.
  - `/api/prvw`: the embedded PRVW JPEG, 1620×1080, about 512 KB. LRU of 300.
  - `/api/full`: the full embedded JPEG (8192×5464, about 8.6 MB), read with `field/cr3.read_cr3`.
  - JPG files are served only when no CR3 of the same name exists.
  - ETag: a stable sha1 of the signature and the path. The server answers 304, and sends `Cache-Control: private, max-age=86400`.
- **Access control (`Store.allowed`):**
  - It rejects empty paths, NUL bytes and relative paths.
  - `os.path.abspath` collapses `..`; the result must sit under a root, checked as a prefix with `root + os.sep`; the extension must be in `EXT`.
  - The roots are kept as abspath, not realpath, so symlinks that the user places inside a root are followed. `tree()` does not follow symlinked folders.
- **HTTP API** (ThreadingHTTPServer, HTTP/1.1):

  | Endpoint | Returns |
  |---|---|
  | `/` | `viewer/index.html` |
  | `/api/tree` | roots and folders: path, rel, depth, n files |
  | `/api/folder?d=DIR` | state, done, total, err, files; frames and bursts once state is `done`; starts the analysis if needed |
  | `/api/status?d=DIR` | state, done, total, err (the UI polls it every 0.7 s) |
  | `/api/thumb?p=`, `/api/prvw?p=`, `/api/full?p=` | JPEG bytes |

- **Frame fields sent to the UI:**
  - the columns in `FRAME_COLS`: AF box, points, settings tags, focus distance, sharpness, verdict, exposure;
  - `n`, `rank` and `n_ranked`;
  - `pct` = min(100, round(100 × es_rel));
  - `defocus`: a rough |focus error| hint in DOF/2 units from the `ES_CAL` table.
- **Burst fields:** the columns in `BURST_COLS`, plus `best`, the file of the rank-1 frame.

### Focus rating and verdict (from `field/burst.py`, unchanged)

- `es`: edge sharpness in the AF box (`box_es{floor}`). The floor is the first of 60, 40 or 25 with ≥ 70 % finite values.
- `es_ref`: the 75th percentile of `es` over the burst's single-box frames when the burst has ≥ 5 of them (`ref_scope` = `burst`). Otherwise it falls back to the optics, style or folder group, each needing ≥ 8 frames; with none of them `ref_scope` is empty.
- `es_rel = es / es_ref`. The **rating is relative to the burst.** It ranks frames within a burst well (AUC 0.97 on the screen batches). It does not compare unrelated single frames (`AF-FIELD-TOOLS.md`). The UI flags a frame whose reference is not its own burst.
- `rank`: the frame's rank by `es` among the single-box frames of its burst (`method='first'`). Stars are shown only when `n_ranked` ≥ 2.
- Verdict order: `lost` (no single box) → `nodata` (no es_rel) → `sharp` (es_rel ≥ 0.75) → `motion` (mb_ex ≥ MB_EX) → `bg` → `soft`. `ring_rel` and `bg_rel` exist only when the burst has ≥ 3 sharp frames.
- Defocus hint (es_rel median per |error| bin, in DOF/2 units):

  | es_rel | 0.95 | 0.91 | 0.84 | 0.74 | 0.61 | 0.46 |
  |---|---|---|---|---|---|---|
  | \|error\| | ≤ 0.5 | 0.5–1 | 1–1.5 | 1.5–2 | 2–3 | 3–5 |

- Box geometry is in 8192 px sensor coordinates:
  - `af_boxes` (single mode): `"x0,y0,x1,y1"`;
  - `focus_pts` (multi mode): `";"`-joined boxes;
  - the ring is the box grown by 0.5 × its larger side;
  - multi mode has no ring.

### UI (`viewer/index.html`)

**Look**
- FastStone-like dark grey with a blue selection.
- Colours:
  - verdicts: sharp `#3fb950`, soft `#e5534b`, motion `#e0a030`, bg `#b07cf7`, lost `#8d8f96`, nodata `#6b6d73`;
  - rating %: ≥ 75 green, 60–75 yellow, < 60 red.

**Browser mode**
- **Toolbar:**
  - a filter: all, best of each burst, top 3, sharp, soft/motion/bg, lost, frozen;
  - a thumbnail size slider (110–360 px);
  - toggles for the AF box, the points, the labels, and the scores in blind folders;
  - a progress bar while a folder is analysed;
  - a help button (`?`).
- **Left pane:** the folder tree with counts; a preview canvas with the AF overlay (clicking it opens the viewer); a short info block with the gauge.
- **Right pane:** the thumbnail grid, grouped by burst.
  - The burst header shows the id, n, fps, length, servo/case, area, subject and eye, start time, sharp % of tracked frames, lost/frozen counts, the reference scope and the ★ best file. Clicking the header selects the best frame.
  - Each card has a lazy thumbnail, a bottom border in the verdict colour and a % badge. It shows ★ for rank 1 and ☆ for ranks 2–3, the box and points as percentage-positioned divs, and a "frozen" or "error" tag.
- **Status bar:** the file counts, the file, the focus % and verdict, the servo text, the folder.

**Viewer mode** (Enter, a double-click, or a click on the preview)
- The canvas stage, the AF panel on the right (`I` toggles it), and the burst strip at the bottom.
- **Image loading:**
  - The PRVW (1620 px) is shown first.
  - The full JPEG is decoded only when zoomed in, or when the fit view needs more than 1620 px. Otherwise it is only prefetched.
  - The next and previous previews are prefetched.
  - The blob LRU is keyed by endpoint: 120 previews and 6 full images. Only the current bitmap is kept; replaced bitmaps are closed.
- **Overlay:**
  - The single box has Canon-style corner brackets when it is large and a plain frame when it is small, in the verdict colour.
  - A label shows HEAD/EYE or BODY with the % and ★/☆. The box is dashed and the label says FROZEN when the box is frozen.
  - Multi-mode in-focus points are drawn as squares.
  - The ring is designed but not drawn.
- **Zoom:**
  - `view.z` is device px per sensor px; `cx`, `cy` are the display point at the canvas centre.
  - A click punches in to 100 % at the cursor and keeps that point fixed; a second click returns to fit.
  - A drag of more than 5 px pans instead of toggling zoom.
  - The wheel zooms around the cursor, up to 8×.
  - While zoomed, moving to another frame keeps the zoom and re-centres on the new AF box (follow is on by default; `L` toggles it).
- **Orientation:** mapped manually for 90/180/270. Every test file was Horizontal, so rotation is untested.
- **AF panel:**
  - a gauge with the %, a verdict chip, "rank k of n in burst" and the defocus hint;
  - caveats: the reference is not this burst; no reference (raw es shown); multi mode; `ref_low`;
  - Autofocus: focus mode, servo, Case Auto, TS, A/D, area, subject, eye, WAT, switching, 1st/2nd image priority, initial point, action priority;
  - AF box: mode, kind (smoothed), size, frozen/jump/run, speed;
  - Focus distance: fd_img, tag and bracket, DOF, speed, reversal;
  - Sharpness: es/ref/floor, es_rel and scope, bg_rel, mb_ex, smear;
  - Exposure and lens;
  - Burst stats.
- **Burst strip:**
  - es_rel bars in the verdict colours (the whole burst, not only the filtered frames);
  - a dashed 0.75 line;
  - a blue focus-distance line on its own scale;
  - frozen marks, × for no box, stars;
  - clicking a bar jumps to that frame and clears the filter if the frame is hidden.

**Keys**

| Context | Keys |
|---|---|
| Browser | arrows move the selection; Enter opens the viewer; PgUp/PgDn go to the start of this burst (then the previous one) or to the next burst; Home/End; `b`/`B` next/previous best frame; `a` AF box; `p` points; `c` `c` copy to a cull folder; `?` help |
| Viewer | → ↓ Space: next frame; ← ↑ Backspace: previous frame; PgUp/PgDn, `b`; `f`: 100 % on the AF box; `z`: toggle 100 % zoom; `x`: 200 %; `0`: fit; `l`: follow the AF box; `i`: panel; `a`/`p`; `c` `c`: copy to a cull folder; Esc or Enter: back |

**Persistence:** the URL hash (`#d=…&f=…`) and localStorage keys `afv.*` for the folder, the overlay toggles, the thumbnail size and the panel state. Every access is wrapped in try/catch.

**Blind safety:** when the folder path matches `/blind/i`, the %, verdict colours, stars, bars and best file are hidden, and the box is drawn neutral white. A banner shows and a "Scores" toggle appears.

## Tests done (2026-09-25, by a subagent)

- `/api/folder` on 100EOSR5: 3,528 frames and 162 bursts, done in 1.3–1.6 s from the seed cache; a warm request takes 0.074 s. 101EOSR5: 3,861 frames and 177 bursts in 2.45 s.
- The JSON has no NaN, and every field the UI reads is present.
- Image sizes are as listed above; the full image took 17 ms. All three endpoints answer 304, including through a symlink.
- Access control returned 403 in all 9 escape cases: `/etc/passwd`, `park1/../park1-work`, a deep `../`, an empty path, a relative path, `uncached/../server.log`, park_blind as a thumbnail path and as a folder, and `park1/..`.
- An uncached folder of 15 symlinked CR3s (in the scratchpad) reached `done` in 2.08 s. `field/_viewer/cache.json` got 15 rows, and 0 values differ from the seeded analysis.
- `node --check` passes. Headless Chrome over CDP at DPR 1 (1600×1000) and DPR 2 (1280×800), plus a 900×650 layout:
  - keys, click zoom (the point stays fixed), pan, wheel, follow, the strip, help, Esc, and the header-click jump to the best frame all work;
  - a multi-point frame showed its 41 points;
  - blind hiding works;
  - 0 console errors.
- The test harness and screenshots are in the session scratchpad under `<scratch>/`, which a reboot wipes.

### Bugs fixed during the test

- `index.html`:
  - PgUp logic in `jumpBurst`;
  - the blob LRU keyed by a string prefix, which mixed the preview and full limits;
  - the full 45 MP image decoded on every frame even at fit;
  - a favicon 404;
  - the help text.
- `af_viewer.py`:
  - realpath roots blocked symlinks;
  - `allowed()` hardening;
  - a finished folder never noticed file changes;
  - the ETag used Python `hash()`, which is randomised per process;
  - 304 headers.

## Open items and next steps

1. **Decision pending from the user:** blind folders still show the AF settings (TS, A/D, case, AF area) in the burst headers, info panel, status bar and strip. A rater comparing settings could be unblinded. Proposed: hide the settings as well when the path matches `/blind/i`, behind the same "Scores" toggle.
2. Untested:
   - access from another LAN device;
   - portrait frames (the rotation code);
   - Case Auto bursts;
   - how an error row looks in the UI;
   - long-run memory (500 MB RSS after 5.5 min).
3. Ideas not built: drawing the ring around the box; a tree that follows symlinked folders; a way to retry cached error rows.
4. Known limit inherited from `af_field`: `box_kind` counts |w − h| ≤ 2 % as a head box. The Canon head box is exactly square, so near-square body boxes show as HEAD/EYE (see FIELD-PARK1-BOX-VALIDATION.md). Fixing it belongs in `field/`, which needs the user's approval.

## Standing constraints (binding)

- Never rename, move or write raw files; only read them.
- Never point a rater, or the viewer during tests, at a folder that holds a key. The rater folders are `$MAGPIE_RAWS/park1-work/park_blind`, `park_blind/stage2` and `park_blind2`; the keys are in `park/` and `perched/`. The viewer must not write into the rater folders, and its verdicts would bias blind rating.
- Never copy keys or blind-ID→burst maps into the repo.
- Never copy CR3s into /home (88 % full); bulk raws go to the external SSD. Symlinks in the scratchpad are fine for tests.
- scipy is not installed; add no dependency that needs it.
- Scope: electronic shutter only. The bird's pose and the AF area (WAT on) are not confounds.
- Docs and code comments stay in normal prose.

## Research work still pending (from HANDOFF.md, only when the user asks)

- Record the perched validation verdicts (`FIELD-PARK1-PERCHED-VALIDATION.md`) in `HANDOFF.md`.
- Consolidate `AF-FINDINGS.md` from the validated park reports (lens, box, phase B, perched) via af-analyst. Renumber the duplicated F28/F30.
