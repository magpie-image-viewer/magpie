# AF viewer architecture

This page describes how `af_viewer.py` and `viewer/index.html` work, as of commit `05f1564`, with the progressive two-pass analysis (box-only pass plus background detector pass) added on 2026-09-25. It is meant for anyone who changes the code. Function and class names are given for each part.

## Contents

- [Overview](#overview)
- [Request flow](#request-flow)
- [Per-frame pipeline](#per-frame-pipeline)
- [Box backend](#box-backend)
- [Detector pass](#detector-pass)
- [Bursts and box behaviour](#bursts-and-box-behaviour)
- [Cache](#cache)
- [Files the viewer writes](#files-the-viewer-writes)
- [HTTP API](#http-api)
- [Page structure](#page-structure)
- [Security model](#security-model)
- [Performance notes](#performance-notes)
- [Cross-platform notes](#cross-platform-notes)

## Overview

```
browser (viewer/index.html, one file: HTML + CSS + JS)
   |  GET /, /api/*  (JSON and JPEG)      POST /api/rate, /api/cull, /api/cull/root, /api/cursor
   v
af_viewer.py  ThreadingHTTPServer, handler H (HTTP/1.1)
   |-- Store     folder tree, analysis state per folder, frame cache, scoring
   |     |-- pass 1: ProcessPoolExecutor (-j workers, af_field._init_box): af_field._work -> field/boxbackend.analyse
   |     |           (fastframe.analyse or frame.analyse) without the detector; exiftool -stay_open per worker
   |     |           where the backend needs it (field/meta.py)
   |     |-- pass 1b: same pool, after pass 1: cached rows of another box-backend family are analysed again
   |     |-- score loop thread: re-scores folders whose rows changed, stamps changed frames with a revision
   |     |-- pass 2: detector loop thread + ProcessPoolExecutor (--det-jobs workers): af_field.subject_work
   |     |           '-- one shared ncnn GPU session in a child process (det_backend.serve_in_process)
   |     '-- Journal  append-only detector results (subject.jsonl)
   |-- Ratings   append-only ratings CSV (--ratings)
   |-- Cull      cull root, copies, culls.csv, config.json
   '-- LRU       THUMBS (6000 thumbnails), PRVWS (300 previews)
```

- **Server.** The Python standard-library `ThreadingHTTPServer` with the request handler `H`. Each request runs in its own thread (`daemon_threads = True`). The access log is switched off (`log_message`). `HEAD` is answered like `GET` without the body.
- **Analysis.** Frame analysis runs in process pools, not in threads. exiftool runs as one persistent process per worker, which is not thread-safe, and the numeric work holds the GIL. The pools use the `forkserver` start method on Linux (spawn on Windows and macOS). The pass 1 pool is created on the first folder that needs analysis, with `af_field._init_box(None, backend)`: no contact-sheet tiles, the resolved box backend, and `R52_SUBJECT=0`, so the detector does not run there. The pass 2 pool is created on the first detector job, with `af_field._init(None)`.
- **Dependencies.** The server imports `af_field`, `field.boxbackend`, `field.frame`, `field.burst` (as `B`), `field.focus_abs`, `field.tjdec` and `core.af_bird`.

## Request flow

Opening a folder (`openDir` in the page):

1. The page requests `/api/folder?d=DIR`, `/api/ratings?d=DIR` and `/api/culls?d=DIR` in parallel. A full `/api/folder` request (without `since`) also makes the folder the detector pass's target (`Store.open`).
2. `Store.folder(d)` lists the frames (`frame_files`). If the folder was already analysed and no file was added, removed or changed, the stored state is returned. Otherwise a new state with `state = 'running'` is created, and `Store._run` starts in a background thread.
3. **Pass 1** (`Store._run`). It computes each file's signature and looks it up in the cache. Missing files go to the box-only pool with `pool.map(af_field._work, ..., chunksize=2)`, in file-name order, so the results arrive as a prefix of the folder in capture order and burst numbers stay stable. Each row goes into the in-memory cache as it arrives (with any journalled detector result applied), and the folder is marked dirty. The viewer cache file is saved every 60 s (`SAVE_EVERY`) and at the end.
4. **Scoring** (`Store._score`, called by the score loop every 2 s (`SCORE_EVERY`) while a folder is dirty, and once at the end of pass 1). `Store.score` builds a pandas DataFrame of the rows so far, calls `rescore` (current `focus_abs` constants), `B.analyse` (bursts, box behaviour, focus distance, bands) and `B.summarise` (one row per burst). It then ranks frames within bursts and picks the best frame. Every frame whose output dict changed is stamped with the new revision `rev` (in `frev`). When the frame order changes, `orev` is set as well.
5. **Page updates.** The page polls `/api/status?d=DIR` every 700 ms (`pollDir`). When `rev` has changed, it requests `/api/folder?d=DIR&since=REV` (at once when the state has settled, else at most every 2 s) and applies the delta (`applyDelta`): changed frames, the full burst list, and the frame order when it changed. `patchGrid` rebuilds the grid but reuses the elements of unchanged cells and keeps the selected cell (or the first visible one) at the same screen position. The filmstrip keeps its offset. The panels are redrawn only when the current frame changed.
6. When pass 1 ends, the state becomes `done` and `Store._det_setup` queues the folder's frames for **pass 2** (see [Detector pass](#detector-pass)). Detector results make the folder dirty again, so steps 4 and 5 repeat until pass 2 is done.

Frames that failed analysis come last in `frames`, as rows with `file` and `error`.

The analysis of a folder is kept in memory for the life of the server. It is rebuilt only when the folder's files change. A restart therefore rescores every folder on its first load.

Images:

- The grid and filmstrip load `/api/thumb?p=PATH`.
- The left preview and the viewer load `/api/prvw?p=PATH`.
- The viewer loads `/api/full?p=PATH` for zoomed or large views.
- All three are cached in the browser (`Cache-Control: private, max-age=86400`) and revalidated with an `ETag`.

## Per-frame pipeline

`af_field._work(path)` calls `field/boxbackend.analyse(path, None, backend)`, which runs `field/fastframe.analyse` (backend `python`) or `field/frame.analyse` (backend `numpy`) and adds `box_backend` to the row; see [Box backend](#box-backend). It returns an error row (`file`, `dir`, `path`, `error`) instead of raising.

`frame.analyse` for a CR3 (`fastframe.analyse` takes the same steps, with the differences listed in [Box backend](#box-backend)):

1. **Read.** `af_bird.read_cr3` reads the ISO-BMFF header up to `mdat` and the full-size embedded JPEG (the first `trak`, found from `co64`/`stco` and `stsz`). It reads only what it needs, with `POSIX_FADV_RANDOM` where available. JPG files are read whole, and exiftool reads them directly.
2. **Metadata.** `meta.ExifTool.meta` runs exiftool on the header bytes. They hold all maker notes, so the full file is not needed. It collects the exposure, lens, level, time, the AF and drive settings, and the Canon AF area tags.
3. **Image size.** `tjdec.header` reads the JPEG dimensions.
4. **AF boxes.** `meta.af_boxes` converts the AF areas (centre-relative, +y up, in AF image coordinates) into pixel boxes in the JPEG.
   - One box gives `af_mode = 'single'`.
   - Several boxes give `'multi'`; the in-focus ones (from `AFPointsInFocus`) become `focus_pts`.
   - No boxes give `'none'`.
5. **Focus distance.** `meta.focus_mm` reads the float focus distance from maker-note tag 0x4058 (word 1) when it lies between 50 mm and 1000 m (`fd_src = '0x4058'`). Otherwise it uses the midpoint of `FocusDistanceLower`/`Upper`.
6. **Measured box.** The single box, or the bounding box of the in-focus points, clipped to the image. It must be at least 16 px in each direction.
7. **Sharpness.** `sharp.region` gives the decode region (box plus ring margin, see [FOCUS-MODEL.md](FOCUS-MODEL.md#where-the-pixels-come-from)). `tjdec.decode_gray` decodes only that region as luma, and `sharp.measures` computes `es`, the ring measures and motion measures. For `single` frames, `focus_abs.measure` adds the `fa_*` features, `fa_p` and `fa_band`. For `multi` frames the ring values are set to NaN, because the points' bounding box is not a subject.
8. **Descriptors.** The PRVW preview (about 1620 × 1080, found by `frame._prvw` in the header) is decoded in colour; without a PRVW, the full JPEG is decoded at 1/4 scale. From it, `gdesc` (a 32 × 22 grey grid of the whole frame) and `bdesc` (12 × 12 over the box) are computed. `field/burst.py` uses them for the frozen-box test.

The page's thumbnails and previews do not come from this pipeline. They are made on request:

- `preview_bytes` returns the PRVW JPEG straight from the header (`read_head` reads the first 768 KB and walks the boxes up to `mdat`). A file without a PRVW gets the full JPEG shrunk to 1620 px (JPEG quality 85).
- `thumb_bytes` decodes the preview at 1/4 scale with libjpeg-turbo (about 405 px) and re-encodes it at JPEG quality 80. If libjpeg-turbo fails, Pillow makes a 405 px thumbnail instead.
- `full_bytes` returns the full-size embedded JPEG unchanged.

## Box backend

`field/boxbackend.py` chooses the implementation of the per-frame box features for `af_viewer.py` and `af_field.py`.

| Backend | Implementation | Differences from `frame.analyse` |
|---|---|---|
| `numpy` | `field/frame.analyse` (with the optional, bit-exact `r52fa` kernels of `field/native.py`) | none: the reference |
| `python` | `field/fastframe.analyse`: `field/fastmeta.py` reads the CR3 maker notes directly (exiftool only for JPG files or when fastmeta is unsure), `field/fastsharp.py` and `field/fastbox.py` run the per-pixel passes in `libr52fb` (`field/native/r52fb.c`), and the preview descriptors come from the luma plane | `box_lapn` / `ring_lapn` about 1e-8 relative (float64 sums), `fa_sn` / `fa_hf` about 1e-15; `gdesc` / `bdesc` within 0.3 grey levels (luma plane decoded directly); with contact-sheet tiles the preview part uses `frame.py`'s path |
| `cpp` | reserved for `libsharp` (repository `r52-sharplib`) through `fastframe.analyse(box_measure=...)` | its own features; needs its own fitted model |

**Selection** (`boxbackend.requested`, `boxbackend.resolve`, in the main process at start). The request comes from `--box-backend`, else `R52_BOX_BACKEND`, else `box_backend` in `config.json` (viewer only), else `auto`.

- `auto`: `cpp` when `libsharp` loads and `boxbackend.cpp_enabled()` (a fitted `CPP_MODEL`; not yet), else `python` when `field/fastbox.py` loaded `libr52fb`, else `numpy`.
- `python` without `libr52fb`: `numpy`. `cpp` without the library or the model: `python`, else `numpy`.
- `probe_sharplib` looks for `libsharp.so` / `libsharp.dylib` / `sharp.dll` in `R52_SHARPLIB` (a file or a folder; `0` turns the probe off), else in `../r52-sharplib/build` and `build/Release` next to the repository. It loads the library with ctypes and reads `sharp_version` and the ISA path in use, nothing else.
- The result (`name`, `requested`, `reason`, and the probe results) is printed at start (`box backend: ...`), passed to the pool initializers, and reported in `/api/status`.

Each worker runs `boxbackend.analyse(path, tiles, name)`. The row's `box_backend` is the backend that actually produced it: a worker whose `libr52fb` failed to load falls back to `frame.analyse` inside `fastframe.analyse` and records `numpy`.

**Cache sharing.** `boxbackend.compatible(row, active)` decides whether a cached row stands for the active backend. Backends are grouped into families (`FAMILY`): `python` and `numpy` form one (`fa`), because their rows agree within the tolerances above (checked for this change on 48 park1 frames box-only and 12 with the detector: largest differences `bdesc` 0.3, `gdesc` 0.1, `fa_*` 6e-16; `frames.csv` from `af_field.py` agrees within 1e-6 relative in every column), so a folder never has to be analysed again when switching between them. Rows without `box_backend` (all rows from before this change) count as `numpy`. `cpp` will be its own family. `R52_BOX_SHARE=0` makes every backend its own family, which is how the re-analysis path was tested. No `CACHE_V` bump was needed: the key format and the row contents are unchanged apart from the new column, and a bump would have discarded the park1 seed cache and the detector journal (both keyed by `sig`).

**Re-analysis after a switch** (`Store._stale`, `Store._refresh`, "pass 1b"). At the end of pass 1, `_run` collects the folder's cached rows that the active backend does not accept and sets `st['box'] = {state: 'running', done, total}` before the folder state becomes `done`, so the page keeps polling. After `_det_setup`, the same `_run` thread sends those files to the pass 1 pool in name order. Until its new row arrives, a frame keeps its old row. The new row takes over the old row's subject features when it has none (they come from the image, not from the box features) and then any detector journal entry, so pass 2 is not repeated. Each row makes the folder dirty, and the score loop publishes it as a delta. Files in flight are tracked in `Store.refreshing`, so a folder rebuild does not queue them twice. Error rows are not re-analysed. `af_field.py` does the same at its next run: stale rows are added to its work list.

**Step 2** (the C++ library with its own model) only has to set `boxbackend.CPP_MODEL`, fill in `boxbackend.cpp_box_measure(crop, box, iso)` (the mapping of the library's features to row keys), and give `rescore` a way to rate `cpp` rows (it now applies the `focus_abs` model to every row).

## Detector pass

Pass 2 runs the bird detector (`field/subject.py`, YOLO11m-seg) on the frames of a folder that have a single subject box and no acceptable detector result yet. It uses the same per-frame work as the backfill script `subject_park1.py` (`af_field.subject_work`), with the previous box and the `frozen` flag taken from pass 1's burst geometry (`af_field.det_geometry`). The inline detector path of `frame.analyse` passes `frozen=False`, which searches a different region, so the viewer does not use it.

**Setup at start** (`main`):

0. `af_field.detector_setting` reads `--detector`, else `R52_DETECTOR`; `R52_SUBJECT=0` also means off. With the detector off, `R52_SUBJECT=0` is set for every pool, pass 2 does not run, `det.reason` is `disabled`, and `Store.score` blanks the subject features of every row it scores (journal and seed results included), so every band is box-only. `--det-jobs 0` only stops pass 2 (`det.reason` `nojobs`): stored results are still applied. Without a detector in the Python, `det.reason` is `unavailable`.
1. The detector mode is taken from `--det-mode`, else `R52_DET_MODE`, else `det_mode` in `config.json`, else `fast`.
2. `af_field.det_open(mode)` opens a probe session in the main process: fp16 ncnn for `fast` (`R52_NCNN_FP16=1`), or the INT8 model `yolo11m-seg_int8_mmx.onnx` on onnxruntime when there is no ncnn GPU. It returns None when there is no detector; pass 2 is then off.
3. For an ncnn session, the probe session is freed and `det_backend.serve_in_process()` starts a child process that opens the session itself and serves it over a private `AF_UNIX` socket. It sets `R52_DET_SERVER` and `R52_DET_AUTHKEY` in the environment before any pool starts, so the detector workers connect to it (`RemoteSession`) instead of opening their own sessions. The ncnn Python binding holds the GIL while it runs a frame. A server thread in the viewer process (`serve_in_thread`, still used by `subject_park1.py`) starved the HTTP and scoring threads: with 8 requests in flight, a Python loop ran at 2 % of its normal speed, and scoring a second folder took 31 s instead of 2.5 s. If the child cannot start, the viewer falls back to the thread server. On Windows and with `R52_DET_SHARE=0`, every worker opens its own session.
4. The child exits with the viewer (it is a daemon process) and also on its own when the viewer is killed (it checks its parent every second). The socket folder is removed when the viewer exits.

**Scheduling** (`Store._det_loop`, one thread). It keeps 2 × `--det-jobs` tasks in flight. `Store._det_next` picks the next frame from the target folder (the folder opened last), starting at the page's current frame (`POST /api/cursor`, sent by `postCursor` at most every 400 ms while pass 2 runs) and going forward, wrapping at the end. When the target folder has nothing left, it serves the other opened folders, most recent first.

**Merging** (`Store._det_merge`). Each result becomes a journal entry `{sig, mode, backend, s_model, box_backend, t, subject features}` (`box_backend` is the backend of the row at that time, for reference; subject features do not depend on it). It is appended to the journal and applied to the cached row (`apply_det`), and the folder is marked dirty. `rescore` then recomputes `fa_p` and the band from the new features at the next scoring. While pass 2 runs, a folder is re-scored at most every 4 × its last scoring time (`SCORE_DUTY`), and not at all while another folder is in pass 1, because scoring is Python work that holds the GIL.

**Which results count** (`det_complete`). A journal row counts in `exact` mode only when it was made in `exact` mode; in `fast` mode any journal row counts. A seed row without a mode counts as exact when it has the fa4 subject features (`fa_s_conf` is 0, or the boundary-edge values are there).

**Journal** (`Journal`, `subject.jsonl` in the state folder). One JSON line per result. The last line per signature wins. It is loaded after all seed caches and applied over them, so a result is never shadowed by a seed row (seeds load in sorted order, and `field/park1/cache.json` sorts after `field/_viewer/cache.json`). A partial last line after a crash is skipped and counted. New lines start on a fresh line. The file is flushed every 50 results or 5 s, when the pass goes idle, and at shutdown. SIGTERM is handled like Ctrl-C, so the pools are shut down and the journal is flushed.

## Bursts and box behaviour

`field/burst.py` (`analyse`) works on the DataFrame of one folder:

- **Bursts.** Frames are sorted by capture time (`SubSecDateTimeOriginal`). A new burst starts after a gap of more than 0.3 s (`GAP`), in a new folder, or when the drive or Servo settings change (`meta.settings_key`). `t_ms` counts from the first frame of the burst.
- **Box kind.** `head` for a square box (width and height within 2 % of the larger side), `body` otherwise, and `lost` for frames without a single box. `box_kind_s` is the majority over 5 frames (`KIND_WIN`); `kind_flip` marks a change.
- **Jump.** The box centre moved more than half the sum of the two box sizes since the previous tracked frame, if that frame was at most 100 ms earlier. `box_speed` is the centre speed in px/s.
- **Frozen.** The box coordinates were identical for at least 3 frames (`box_run ≥ FREEZE_RUN = 2`), while more than 2.5 % (`FREEZE_OUT`) of the 32 × 22 grid outside the box (plus a one-cell margin) changed by more than 6 grey levels since the box stopped.
- **Focus distance.** The tag lags the image by 2.5 frames (`FD_LAG`, for CR3 and JPG alike), so `fd_img` is `fd_mm` taken 2.5 frames later in the burst, interpolated. It is NaN for the last frames. Also computed: `dof_mm = 2·N·c·s²/f²` with `c = 0.03` mm (`COC`), `fd_vel`, and `fd_rev` (reversals with swings of at least 0.5 depth of field on both sides).
- **Old verdict.** `es_rel` against a burst reference (the 75th percentile of `es` when the burst has at least 5 tracked frames, else an optics, style or folder group of at least 8 frames), and the verdict (`sharp`, `motion`, `bg`, `soft`, `lost`, `nodata`).
- **Band.** `lost` where `af_mode` is not `single`, else `fa_band`, else `nodata`.

`summarise` gives one row per burst. The page uses `n`, `fps`, `dur_ms`, `servo`, `case`, `area`, `subject`, `eye`, `start`, `band_sharp`, `band_likely`, `band_wrong`, `lost`, `frozen`, `jumps`, `head_share`, `first_lost_ms`, `kind_flips_per_s`, `fd_start_m`, `fd_end_m` and `fd_rev`.

After `summarise`, `Store.score` ranks the frames:

- Only frames with `af_mode == 'single'` and a finite `fa_p` are ranked.
- The key is `fa_p`, minus 1 for *wrongpart* frames, so they rank below every other frame.
- `rank` is the descending rank within the burst, with ties broken by order (`method='first'`).
- `n_ranked` is the number of ranked frames in the burst.
- The burst's `best` is its rank-1 frame.

## Cache

**Key.** Every frame row is stored under `CACHE_V:ABSPATH:SIZE:MTIME` (`sig` in `af_viewer.py`, the same format as `af_field.py`). `CACHE_V` is `'f7'`, and `MTIME` is the modification time as a whole number of seconds. A changed file, a moved folder or a `CACHE_V` bump gives a new key, and the frame is analysed again.

**Seeds.** At startup, `Store.__init__` reads every `field/*/cache.json`: the field tool's per-run caches and the viewer's own file (with `--state-dir`, the state folder's `cache.json` is read too). Then the detector journal is applied over them. It keeps only the rows whose key starts with the current `CACHE_V` and one of the roots. These files are read-only for the viewer, except its own.

**Own rows.** Rows computed by the viewer, and the rows it read from its own file, are written to `field/_viewer/cache.json` (`Store.save`). The write goes to a `.tmp` file, which is then renamed over the old one, so a crash cannot leave a half-written cache. The save happens every 60 s during pass 1 and at its end. Detector results are not written to `cache.json`; they live in the journal.

**Memory.** Descriptor lists (`gdesc`, `bdesc`) are held as float32 arrays (`compact`) and rounded to one decimal when saved (`jsonable`).

**Invalidation:**

| Change | Effect |
|---|---|
| File modified (size or whole-second mtime) | That frame is analysed again. |
| Files added or removed in a folder | The folder's analysis is rebuilt on the next `/api/folder` request. Only new files are analysed. |
| `CACHE_V` bumped | All frames are analysed again on first load. The old rows stay in the files but are ignored. |
| Box backend switched to another family (`--box-backend`, see [Box backend](#box-backend)) | The rows of the other family stay visible and are analysed again in the background after pass 1 (pass 1b). Switching between `python` and `numpy` re-analyses nothing. |
| `focus_abs` coefficients, bands or `OB_SOFT`/`OB_MIN_N` changed | No re-analysis. `rescore` recomputes `fa_p` and the band from the stored features at each folder build, which after a restart means the first load. |

`rescore` recomputes the score only for rows with `af_mode == 'single'` and a finite `fa_hf`. Other rows get `fa_p = NaN` and `fa_band = 'nodata'`.

## Files the viewer writes

All under `field/_viewer/` in the repository (or the `--state-dir` folder), except the ratings file when `--ratings` points elsewhere. Nothing is ever written under the browsed roots.

| File | Written by | Tracked in git |
|---|---|---|
| `cache.json` | `Store.save` | no |
| `subject.jsonl` | `Journal.add` | no |
| `ratings_user.csv` (or `--ratings`) | `Ratings.add` | yes (the user's ratings) |
| `culls.csv` | `Cull.log` | no |
| `config.json` | `save_config` | no |

### Ratings CSV

Append-only, one row per key press, header `RATE_COLS`:

| Column | Content |
|---|---|
| `t` | Local time, `YYYY-MM-DD HH:MM:SS`. |
| `path` | Absolute path of the frame. |
| `dir` | Name of the frame's folder. |
| `file` | File name. |
| `rating` | `sharp`, `slight`, `soft`, `motion`, `nobird`, `wrongpart`, or empty for a cleared rating. |
| `shown` | `1` if the scores were visible when rating, `0` if hidden (blind). |
| `band` | The frame's band at rating time. |
| `fa_p` | `p_sharp` at rating time. |
| `fa_tile75`, `fa_tiles`, `fa_hf`, `fa_sn`, `fa_ob`, `fa_obn` | The `focus_abs` features. |
| `iso` | ISO. |
| `box_kind` | `head`, `body` or `lost`. |
| `af_boxes` | The AF box as `x0,y0,x1,y1` in JPEG pixels. |
| `es`, `es_rel`, `verdict` | The older burst-relative measures. |
| `burst` | Burst number within the folder. |
| `model` | `focus_abs.MODEL_V` at rating time. |

The feature columns come from the frames analysed so far; they are empty only when the rated frame itself was not analysed yet. When the file is loaded, the last row per path is the current rating (`Ratings.__init__`). If the file's header differs from `RATE_COLS`, for example after a column was added, the file is rewritten once with the new header. Old rows get empty values in the new columns.

### culls.csv

Header `time,path,dest,status` (`CULL_COLS`). One row per copy attempt:

- `path` is the source;
- `dest` is the destination folder (resolved absolute path);
- `status` is `copied`, `already`, or an error text (`error: a different file of that name exists`, `error: not enough free space`).

At startup, the `copied` and `already` rows are read back to rebuild the `C` badges and the most-recently-used folder order.

### config.json

A JSON object with up to three keys: `cull_root`, the resolved absolute path of the cull root; `det_mode`, saved when `--det-mode` is given; and `box_backend`, saved when `--box-backend` is given. `--detector` is not saved. It is written by `Cull.set_root` (from `--cull-root` or `POST /api/cull/root`) with the same temporary-file-and-rename method.

## HTTP API

All paths in query strings and bodies are absolute file-system paths. A path is accepted only if, after `os.path.abspath` collapses `..`, it lies under a root (`Store.allowed`). A file must also end in `.cr3`, `.jpg` or `.jpeg` and exist. JSON responses carry `Cache-Control: no-store`.

| Method and path | Parameters | Response | Errors |
|---|---|---|---|
| `GET /` or `/index.html` | | `viewer/index.html`, `no-cache` | |
| `GET /api/tree` | | `{roots, dirs: [{path, rel, depth, n}]}`: every folder under the roots (no dot folders, links not followed) with its frame count | |
| `GET /api/folder` | `d` = folder; `since` = a revision (optional) | `{dir, state, done, total, err, rev, det, box, files, frames, bursts, delta}`. Without `since`: all frames analysed so far, and the folder becomes the detector target. With `since=R`: only the frames whose output changed after revision `R` (`delta: true`), plus `order` (the analysed frames' order) when it changed. `bursts` is always the full list. Starts the analysis if needed. | 403 not under a root |
| `GET /api/status` | `d` | `{dir, state, done, total, err, rev, det, box}`. `det` is `{state, done, total, err, rate, eta, mode, backend, reason}`, with `state` one of `off`, `waiting`, `running`, `done`, and `reason` (when off) one of `disabled`, `nojobs`, `unavailable`. `box` is `{state, done, total, backend, requested, reason}`: the active box backend, why it was chosen, and the background re-analysis after a backend switch (`state` `waiting` during pass 1, then `running` or `done`). Starts the analysis if the folder was never opened. | 403 |
| `GET /api/ratings` | `d` | `{file: {rating, t, shown}}` for the folder's current non-empty ratings | 403 |
| `GET /api/cull/folders` | | `{root, exists, free, folders: [{name, n, used, mtime}], last}` | the `CullError` code (for example 403) with `error` in the body |
| `GET /api/culls` | `d` (optional) | `{root, exists, free, files}`: `files` maps each file name in `d` to its copy folders (all paths when `d` is omitted) | 403 |
| `GET /api/thumb` | `p` = file | JPEG thumbnail, about 405 px | 403 as plain text |
| `GET /api/prvw` | `p` | JPEG preview, about 1620 px | 403 |
| `GET /api/full` | `p` | Full-size embedded JPEG | 403 |
| `POST /api/rate` | JSON `{p, rating, shown}`, at most 4096 bytes | `{ok, file, rating}` | 413 too large; 400 bad path or rating; 500 for a body that is not a JSON object |
| `POST /api/cull` | JSON `{path, dest, new}`, at most 8192 bytes | `{status: copied or already, file, dest, dest_path, size, ok}` | 413; 400 bad JSON or folder name; 403 not a frame of a loaded folder, or the folder resolves outside the cull root or inside a root; 404 folder missing; 409 a different file exists; 503 no cull root; 507 not enough space; 500 other I/O errors |
| `POST /api/cursor` | JSON `{d, file}`, at most 4096 bytes | `{ok}`. The detector pass continues from frame `file` of folder `d`, which becomes the target. | 413; 400 bad JSON, folder or file |
| `POST /api/cull/root` | JSON `{root}` | `{root, exists, free, ok}` | 400 not absolute; 404 not found; 403 inside a browsed root; 409 already set |

Anything else returns 404. An unexpected exception returns 500 with the exception type and message.

The image endpoints set `ETag` to the first 16 hex digits of `sha1(signature + endpoint path)`. The ETag is stable across restarts and changes when the file changes. A request whose `If-None-Match` matches gets `304 Not Modified`. Thumbnails and previews are also kept in server-side LRU caches keyed by signature: `THUMBS` holds 6000 and `PRVWS` 300. Full-size JPEGs are not cached on the server.

## Page structure

`viewer/index.html` is one file with inline CSS and JavaScript. It uses no framework and no external requests. The state lives in a few global objects:

| Object | Holds |
|---|---|
| `S` | Folder, file list, frames, bursts, the filtered view, selection, mode, filter, ratings, culls, overlay toggles, scores flag, blind flag. |
| `V` | Viewer: current view (zoom and centre), decoded bitmap, request token `tok`, follow flag, full-size state. |
| `FS` | Filmstrip layout and virtualisation. |
| `CU` | Copy dialog. |

Main functions:

- `loadTree`, `openDir`, `pollDir`, `applyFolder`, `applyDelta`, `rebuildList` and `buildView` load a folder, apply updates and build the filtered list.
- `progress`, `bar` and `vprog` draw the pass 1 and pass 2 bars (toolbar, and under the HUD in viewer mode).
- `renderGrid`, `patchGrid`, `burstHeader`, `cellHTML` and `select` handle browse mode. `postCursor` reports the current frame to the detector pass.
- `openViewer`, `showFrame`, `loadFull`, `render`, `drawFrame`, `zoomAt` and `zoomCenter` handle viewer mode.
- `afPanel`, `scoreBlock` and `renderInfo` build the info panels.
- `stripLayout`, `stripRender` and `drawStrip` build the filmstrip.
- `rate` records ratings.
- `cullOpen`, `cullKey`, `cullCopy` and `cullSetRoot` run the copy dialog.
- `onKey` handles the keyboard.

Images are fetched as blobs through `fetchBlob`, with an in-page LRU per kind (120 previews, 6 full images), and decoded with `createImageBitmap`. `showFrame` increments `V.tok`, so a late response for a frame you have already left is dropped. Preferences are kept in `localStorage` under the `afv.` prefix: `dir`, `scores`, `ov`, `tsize`, `info`, `fdtrace`. Every access is wrapped in `try`.

## Security model

The viewer is a single-user tool for a trusted machine or home network. Its guarantees:

- **Raws are read-only.** No code path writes, renames or deletes under a root. Files are opened read-only. The cull root and every cull destination are refused if they resolve inside a root. The comparison uses `realpath` on both sides, so symbolic links cannot get around it.
- **Path confinement.** Every path from the client goes through `Store.allowed`: absolute, no NUL byte, normalised, under a root, a frame extension, an existing file (or folder for `d`). Culling additionally requires the path to be in the file list of a folder the viewer has loaded.
- **Copies cannot overwrite.** The target is opened with `open(target, 'xb')` (exclusive create), and existing names are checked first. Destination names are one path component, checked by `safe_name` for new folders. `realpath` must stay inside the cull root.
- **The cull root is never created.** An unmounted drive therefore cannot turn into a folder on the system disk. Only one level of subfolder is created, inside an existing root.
- **Request size limits.** 4096 bytes for ratings, 8192 for cull requests.
- **Output encoding.** JSON is written with `allow_nan=False`. The page passes file names, folder names, metadata strings and error messages through `esc` before it inserts them into HTML.

What it does not protect against:

- **No authentication or TLS.** With the default `--host 0.0.0.0`, anyone who can reach the port can read every frame under the roots, add ratings, and copy frames into the cull root. When no cull root is set, they can also set one to any existing folder outside the roots. The server prints a warning at startup.
- **No origin checks.** The POST endpoints parse the body as JSON whatever its `Content-Type`, and they do not check `Origin` or `Host`. A web page open in the same browser could therefore send cross-site requests to add ratings, trigger copies, or set an unset cull root. It could not read the responses. Use `--host 127.0.0.1` when this matters.

## Performance notes

- **Header-only reads.** Metadata and previews come from the CR3 header: `af_bird.read_cr3` starts with the first 512 KB, and `read_head` reads the first 768 KB. The whole raw file (about 25 MB) is never read. The full-size JPEG is read only for analysis and `/api/full`. `POSIX_FADV_RANDOM` stops the kernel from reading ahead.
- **Region decoding.** `tjdec.decode_gray` decodes only the box region, as luma only, with libjpeg-turbo's cropping. That is much cheaper than a full 45 MP decode.
- **Thumbnails from PRVW.** The PRVW preview is already a JPEG in the header. A thumbnail is a 1/4-scale DCT decode of it, which is almost free.
- **Parallel analysis.** Pass 1 runs in `-j` processes with `chunksize=2`, at about 37 ms per frame (wall, `-j 14`), so a 3,500-frame folder takes about 2 minutes and the first frames show after about 3 s. Cached folders need no analysis, only scoring (about 2.5 s for 3,500 frames). For scale: the folder `park1/100EOSR5` has 3528 frames in 162 bursts.
- **Detector pass.** On the Radeon 860M iGPU with 8 workers and one shared session: about 7.8 frames/s in `fast` mode and about 4 frames/s in `exact` mode. With pass 2 running on one park1 folder, opening the other (3,528 frames, from the cache) takes about 4.5 s.
- **Browser side.**
  - The grid uses `loading="lazy"` images.
  - The filmstrip builds only the items near the visible window.
  - Arrow-key browsing in the viewer shows the preview first and fetches full-size JPEGs only after a 180 ms dwell.
  - The next frame's full image is prefetched after a full load.
  - HTTP caching with ETags makes revisits free.
- **Memory.** The server keeps every analysed folder's frames in memory, plus up to 6000 thumbnails and 300 previews.

## Cross-platform notes

The viewer is developed on Linux. It has not been tested on Windows. The code handles these differences:

- **CR3 reads on Windows** (commit `05f1564`):
  - `read_head` and `af_bird.read_cr3` open files with `O_BINARY` where it exists;
  - they skip `os.posix_fadvise` where it does not exist;
  - `af_bird._pread` replaces `os.pread`, which Windows lacks, with `lseek` plus `read`.
- **exiftool temp dir.** `field/meta.py` puts its temporary directory in `/dev/shm` when that exists, else in the system temp directory. `exiftool` must be on `PATH`.
- **libjpeg-turbo.** `field/tjdec.py` loads `libturbojpeg.so.0`, then whatever `ctypes.util.find_library('turbojpeg')` finds (on Windows, a `turbojpeg.dll` on `PATH`), and requires the TurboJPEG 3 API (`tj3Init`). If neither loads, `tjdec.available` is `False`.
  - The thumbnail endpoint then falls back to Pillow (`thumb_bytes`).
  - Frame analysis does not fall back: `frame.analyse` calls `tjdec.header` and `tjdec.decode_gray` directly. Every frame would become an error row, so there would be no bands, AF overlay or bursts. Treat libjpeg-turbo 3 as required. `requirements-viewer.txt` says so; the docstring of `tjdec.py` and section 3 of `docs/INSTALL.md` say otherwise.
- **Names and paths.**
  - Cull folder names are checked against Windows rules (reserved names, forbidden characters, trailing dot or space) on every platform.
  - Path comparisons use `os.path.normcase`.
  - Destinations with a drive letter are refused.
  - The page joins folder and file with `/`, which `os.path.abspath` normalises on Windows.
- **Compiled libraries.** Every compiled part is optional and found per platform (`.so`, `.dylib`, `.dll`, also under `build/Release/` for MSVC): without `libr52fb` the box backend falls back to `numpy`, without `libr52fa` the numpy code runs, and a missing `libsharp` is only reported. None of these paths uses a POSIX-only call. `fastframe.tune_malloc` (glibc `mallopt`) is Linux-only, opt-in and not on the default path.
- **Process pool.** `ProcessPoolExecutor` uses spawn on Windows and macOS. `af_viewer.py` has the needed `if __name__ == '__main__'` guard.
