# Magpie viewer architecture

This page describes how `af_viewer.py` and `viewer/index.html` work, with the one-pass, box-only analysis and the on-demand subject selection (T) that replaced the background detector pass. It is meant for anyone who changes the code. Function and class names are given for each part.

## Contents

- [Overview](#overview)
- [Request flow](#request-flow)
- [Per-frame pipeline](#per-frame-pipeline)
- [Box backend](#box-backend)
- [Library view](#library-view)
- [Subject selection](#subject-selection)
- [Bursts and box behaviour](#bursts-and-box-behaviour)
- [Cache](#cache)
- [Rating scale v2 and the blur scale](#rating-scale-v2-and-the-blur-scale)
- [Files the viewer writes](#files-the-viewer-writes)
- [HTTP API](#http-api)
- [Page structure](#page-structure)
- [Security model](#security-model)
- [Performance notes](#performance-notes)
- [Cross-platform notes](#cross-platform-notes)

## Overview

The algorithms named below (Detail Contrast, Fusion Score, Subject Detector, Region Crawler and the rest) are listed with what feeds into what and how each one is switched in the [Algorithm map](ALGORITHMS.md).

```
browser (viewer/index.html, one file: HTML + CSS + JS)
   |  GET /, /api/*  (JSON, JPEG, PNG)    POST /api/rate, /api/cull, /api/cull/pick, /api/cull/forget, /api/track, /api/track/undo, /api/autoseed, /api/nn, /api/occluder, /api/scale/*, /api/root/*
   v
af_viewer.py  ThreadingHTTPServer, handler H (HTTP/1.1)
   |-- Store     folder tree, analysis state per folder, frame cache, scoring
   |     |-- pass 1: ProcessPoolExecutor (-j workers, af_field._init_box): cr3compat.work -> af_field._work ->
   |     |           field/boxbackend.analyse (fastframe.analyse or frame.analyse), box only; exiftool -stay_open
   |     |           per worker where the backend needs it (field/meta.py)
   |     |-- pass 1b: same pool, after pass 1: cached rows of another box-backend family are analysed again
   |     '-- score loop thread: re-scores folders whose rows changed, stamps changed frames with a revision
   |-- subject selection (T): GET /api/trackcands, POST /api/track -> track_burst (field/track.py,
   |     track_subject: field/subject.py segment_box, frame.subject_sources, cppmodel.classify_subject)
   |     |-- TRACKS  tracks and their measurements of the last 8 selections (in memory)
   |     '-- tracked.json  the band overlay applied to each burst with a selected subject
   |-- Ratings   append-only ratings CSV (--ratings)
   |-- BlurScale reference choice, swatch PNGs (LRU), pixel pitch, focus miss (field/blurscale.py)
   |-- Cull      copy-folder list, copies, culls.csv, config.json
   |-- LIBVIEW   library-view results of the last 6 frames (field/libview.py, the library's debug call)
   |-- RAWFEAT   RAW features computed on demand for rows the analysis pass did not gate (libview.raw_for_view), last 64
   |-- LRU       THUMBS (6000 thumbnails), PRVWS (300 previews)
   '-- FULLS     /api/full response bytes of the last 6 frames (LRUOnce: a second request waits for the first instead of running read_cr3 again)
```

- **Server.** The Python standard-library `ThreadingHTTPServer` with the request handler `H`. Each request runs in its own thread (`daemon_threads = True`). The access log is switched off (`log_message`). `HEAD` is answered like `GET` without the body.
- **Analysis.** Frame analysis runs in process pools, not in threads. exiftool runs as one persistent process per worker, which is not thread-safe, and the numeric work holds the GIL. The pools use the `forkserver` start method on Linux (spawn on Windows and macOS). The pass 1 pool is created on the first folder that needs analysis, with `af_field._init_box(None, backend)`: no contact-sheet tiles, the resolved box backend, and `MAGPIE_SUBJECT=0`, so the detector does not run there. There is no other pool: the subject networks run only in the server process, on the frames of one burst, when the user selects a subject (see [Subject selection](#subject-selection)).
- **Dependencies.** The server imports `af_field`, `field.blurscale`, `field.libview`, `field.denoise`, `field.boxbackend`, `field.frame`, `field.burst` (as `B`), `field.focus_abs`, `field.cr3`, `field.cr3compat`, `field.cppmodel`, `field.engines`, `field.subject`, `field.subject_cpu` and `field.tjdec`; `field.track` is imported on the first `POST /api/track`. `field/subject.py` opens no network session at import: the session is opened at the first subject selection. Nothing in the viewer's import closure comes from `core/` or `analysis-scripts/` (`tools/check_imports.py` checks this); `field/cr3.py` holds the viewer's CR3 reader (`read_cr3`, `read_head`, `_pread`), copied from `core/af_bird.py`, which keeps its own copy.

## Request flow

Opening a folder (`openDir` in the page):

1. The page requests `/api/folder?d=DIR`, `/api/ratings?d=DIR`, `/api/culls?d=DIR` and `/api/tracked?d=DIR` (the folder's selected subjects, see [Subject selection](#subject-selection)) in parallel.
2. `Store.folder(d)` lists the frames (`frame_files`). If the folder was already analysed and no file was added, removed or changed, the stored state is returned. Otherwise a new state with `state = 'running'` is created, and `Store._run` starts in a background thread.
3. **Pass 1** (`Store._run`). It computes each file's signature and looks it up in the cache. Missing files go to the box-only pool with `pool.map(af_field._work, ..., chunksize=2)`, in file-name order, so the results arrive as a prefix of the folder in capture order and burst numbers stay stable. Each row goes into the in-memory cache as it arrives, and the folder is marked dirty. The viewer cache file is saved every 60 s (`SAVE_EVERY`) and at the end.
4. **Scoring** (`Store._score`, called by the score loop every 2 s (`SCORE_EVERY`) while a folder is dirty, and once at the end of pass 1). `Store.score` builds a pandas DataFrame of the rows so far, calls `rescore` (current `focus_abs` constants), `B.analyse` (bursts, box behaviour, focus distance, bands) and `B.summarise` (one row per burst). It then ranks frames within bursts and picks the best frame. Every frame whose output dict changed is stamped with the new revision `rev` (in `frev`). When the frame order changes, `orev` is set as well.
5. **Page updates.** The page polls `/api/status?d=DIR` every 700 ms (`pollDir`). When `rev` has changed, it requests `/api/folder?d=DIR&since=REV` (at once when the state has settled, else at most every 2 s) and applies the delta (`applyDelta`): changed frames, the full burst list, and the frame order when it changed. `patchGrid` rebuilds the grid but reuses the elements of unchanged cells and keeps the selected cell (or the first visible one) at the same screen position. The filmstrip keeps its offset. The panels are redrawn only when the current frame changed.
6. When pass 1 ends, the state becomes `done`. Only a box-backend switch (pass 1b, see [Box backend](#box-backend)) makes the folder dirty again. No subject stage follows: the bands are the AF-box bands until the user selects a subject in a burst, and the page then shows that burst's overlay from `tracked.json` in their place.

Frames that failed analysis come last in `frames`, as rows with `file` and `error`.

The analysis of a folder is kept in memory for the life of the server. It is rebuilt only when the folder's files change. A restart therefore rescores every folder on its first load.

Images:

- The grid and filmstrip load `/api/thumb?p=PATH`.
- The left preview and the viewer load `/api/prvw?p=PATH`.
- The viewer loads `/api/full?p=PATH` for zoomed or large views.
- All three are cached in the browser (`Cache-Control: private, max-age=86400`) and revalidated with an `ETag`.

## Per-frame pipeline

`af_field._work(path)` calls `field/boxbackend.analyse(path, None, backend)`, which runs `field/fastframe.analyse` (backend `python`; with the C++ library's `box_measure` and `classify` hooks for backend `cpp`) or `field/frame.analyse` (backend `numpy`) and adds `box_backend` to the row; see [Box backend](#box-backend). It returns an error row (`file`, `dir`, `path`, `error`) instead of raising.

`frame.analyse` for a CR3 (`fastframe.analyse` takes the same steps, with the differences listed in [Box backend](#box-backend)):

1. **Read.** `field/cr3.read_cr3` reads the ISO-BMFF header up to `mdat` and the full-size embedded JPEG (the first `trak`, found from `co64`/`stco` and `stsz`). It reads only what it needs, with `POSIX_FADV_RANDOM` where available. JPG files are read whole, and exiftool reads them directly. A CR3 it cannot analyse (an HDR PQ file, whose images are HEVC, or an unknown layout) raises `cr3.Unsupported` with the reason; the pool worker `field/cr3compat.work` turns that into an error row with a note and the frame's metadata and AF areas, which the page shows unscored in time order (see [../CR3-COMPATIBILITY.md](../CR3-COMPATIBILITY.md)).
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

Algorithm map names: Box Backend, Detail Contrast (`cpp` rows), Absolute Focus (`python` and `numpy` rows) ([ALGORITHMS.md](ALGORITHMS.md)).

`field/boxbackend.py` chooses the implementation of the per-frame box features for `af_viewer.py` and `af_field.py`.

| Backend | Implementation | Differences from `frame.analyse` |
|---|---|---|
| `numpy` | `field/frame.analyse` (with the optional, bit-exact `focuskern` kernels of `field/native.py`) | none: the reference |
| `python` | `field/fastframe.analyse`: `field/fastmeta.py` reads the CR3 maker notes directly (exiftool only for JPG files or when fastmeta is unsure), `field/fastsharp.py` and `field/fastbox.py` run the per-pixel passes in `libboxkern` (`field/native/boxkern.c`), and the preview descriptors come from the luma plane | `box_lapn` / `ring_lapn` about 1e-8 relative (float64 sums), `fa_sn` / `fa_hf` about 1e-15; `gdesc` / `bdesc` within 0.3 grey levels (luma plane decoded directly); with contact-sheet tiles the preview part uses `frame.py`'s path |
| `cpp` | `field/fastframe.analyse(box_measure=boxbackend.cpp_box_measure, classify=cppmodel.classify_row)`: the same metadata, decode and sharpness passes as `python`, but the box features come from the C++ sharpness library `libsharp` (repository `sharplib`, version 3) through `field/cppbox.py` (ctypes), and the focus band from `field/cppmodel.py` | its own box features (`lib_*`), the `fa_*` columns mapped from them, and its own focus model (see below and [FOCUS-MODEL.md](FOCUS-MODEL.md#cpp-box-backend)); `libboxkern` is optional |

**Selection** (`boxbackend.requested`, `boxbackend.resolve`, in the main process at start). The request comes from `--box-backend`, else `MAGPIE_BOX_BACKEND`, else `box_backend` in `config.json` (viewer only), else `auto`.

- `auto`: `cpp` when `libsharp` loads and `boxbackend.cpp_enabled()` (`field/cppmodel.py` imports), else `python` when `field/fastbox.py` loaded `libboxkern`, else `numpy`.
- `python` without `libboxkern`: `numpy`. `cpp` without the library: `python`, else `numpy`. Every fallback is logged with its reason, for example `box backend: python (requested auto): boxkern loaded from ...; C++ library disabled (MAGPIE_SHARPLIB=0)`.
- `probe_sharplib` looks for `libsharp.so` / `libsharp.dylib` / `sharp.dll` (then `libsharp.dll`) in `MAGPIE_SHARPLIB` (a file or a folder; `0` turns the probe off), else in `../sharplib/build` and `build/Release` next to the repository. `field/cppbox.py` loads the first file found with ctypes, refuses a library whose `sharp_version()` is not 3 (the `sharp_features` layout it copies; the debug API must be `sharp_debug_version()` 3), treats cached cpp rows whose `lib_model` is not `cppmodel.MODEL_V` as stale (`boxbackend.compatible`, re-analysed when the folder opens), and sets the argument types of `sharp_measure_u8`. A machine without the library never imports anything from it.
- The result (`name`, `requested`, `reason`, and the probe results) is printed at start (`box backend: ...`), passed to the pool initializers, and reported in `/api/status`.

Each worker runs `boxbackend.analyse(path, tiles, name)`. The row's `box_backend` is the backend that actually produced it: a worker whose `libboxkern` failed to load falls back to `frame.analyse` inside `fastframe.analyse` and records `numpy`; a worker that cannot load `libsharp` runs the `python` (or `numpy`) path and records that backend, so the row is re-analysed later rather than mislabelled. The pool initializer (`af_field._init`, also behind `_init_box`) calls `boxbackend.worker_init`, which loads `libsharp` once per worker process.

**The cpp path.** `fastframe.analyse` decodes one grey region per frame. With `box_measure.margin` set (32 px for `cpp_box_measure`, the library's own margin), the region is the union of `sharp.region`'s crop and the AF box plus 32 px, clipped to the image, with its origin rounded down to even pixels: the library rounds its own region origin down to an even pixel of the image it gets, so an even origin gives it exactly the region it takes in the full frame. `fastsharp.measures` gets a view of `sharp.region`'s crop inside it, and `cpp_box_measure(crop, box, iso)` calls `sharp_measure_u8` on the whole decode with the AF box in its pixels, so the JPEG is decoded once. The row keeps the library's features as `lib_*` (`cppmodel.LIB_COLS`: `es_c50`, `es_n50`, `tiles_c`, `ob_q25`, `ob_med`, `ob_n`, `noise_ref` and the rest), the `fa_*` columns mapped from the version-1 features (`cppmodel.legacy_fa`), and `fa_p` / `fa_band` from the contrast model. The rows equal the library's own measurement of the same frames: `analysis-scripts/viewer/cpp_equiv.py` compares all 837 frames of the evaluation manifest with `sharplib.measure_cr3` (features bit-identical, bands identical, p within 2 float32 ulp because Python's `exp` and the C library's `expf` may round differently) and with the `sharp_cli` CSV (within its 5 printed digits).

**RAW features and the merged p (cpp rows).** After the box features, `boxbackend.analyse` calls `rawgate.add_to_row(path, row)` for a single-box frame without an error. It evaluates the noise gate (`rawgate.gate`: the Noise Anchor threshold of the camera setting; else `fa_sn` ≥ `ANCHOR_T`; else, without `fa_sn`, off (J5 scores the frame); no ISO floor; no table keyed by camera model) and, when it is on, computes the two RAW features of the AF box (`rawgate.features`: one crxfast window decode with `MAGPIE_CANON_RAW_THREADS` threads, default 1, set in each worker by `rawgate.worker_init`; the handle is dropped afterwards). The row gets `rawgate.RAW_COLS`: `lum_r2post`, `lum_z2_log10`, `raw_gate` (`on` / `off` / `fail`), `raw_why`, `raw_dec`, `raw_ms`, `raw_gv`. The merged p needs the burst focus score `es`, so it is computed after `B.analyse`: `Store.score` (viewer) and `af_field.rescore_merged` (field tool) call `rawgate.score_frames` (`mg_p`, `mg_model`, `mg_why`), then `cppmodel.classify_row` on the rows (it takes `mg_p` as `fa_p` and cuts it with `merged.BANDS`), then `B.verdicts` again. `cppmodel.lib_band` keeps the library's own box-only p and band, which is what the merged model reads as its `fa_p` feature.

**Rating cpp rows.** `rescore` in the viewer and `af_field.box_only` send `cpp` rows to `boxbackend.rescore_row`, which calls `cppmodel.classify_row` on the stored `lib_*`, `fa_*` and `fa_s_*` values; `python` and `numpy` rows keep the vectorised `focus_abs` path. A change of `cppmodel.CPP_MODEL` therefore only needs a restart, like a `focus_abs` refit. The AF panel shows the library features of `cpp` rows (`LIB_COLS` in `af_viewer.py` adds the ones it needs to the frame columns).

**Cache sharing.** `boxbackend.compatible(row, active)` decides whether a cached row stands for the active backend. Backends are grouped into families (`FAMILY`): `python` and `numpy` form one (`fa`), because their rows agree within the tolerances above (checked for this change on 48 park1 frames box-only and 12 with the detector: largest differences `bdesc` 0.3, `gdesc` 0.1, `fa_*` 6e-16; `frames.csv` from `af_field.py` agrees within 1e-6 relative in every column), so a folder never has to be analysed again when switching between them. Rows without `box_backend` (all rows from before this change) count as `numpy`. `cpp` is its own family (`cpp`): its rows carry other features and another model, so switching to or from `cpp` re-analyses the folder in the background (pass 1b below). `MAGPIE_BOX_SHARE=0` makes every backend its own family, which is how the re-analysis path was tested. No `CACHE_V` bump was needed: the key format and the row contents are unchanged apart from the new column, and a bump would have discarded the park1 seed cache (keyed by `sig`).

**Re-analysis after a switch** (`Store._stale`, `Store._refresh`, "pass 1b"). At the end of pass 1, `_run` collects the folder's cached rows that the active backend does not accept and sets `st['box'] = {state: 'running', done, total}` before the folder state becomes `done`, so the page keeps polling. The same `_run` thread then sends those files to the pass 1 pool in name order. Until its new row arrives, a frame keeps its old row. Each row makes the folder dirty, and the score loop publishes it as a delta. Files in flight are tracked in `Store.refreshing`, so a folder rebuild does not queue them twice. Error rows are not re-analysed. `af_field.py` does the same at its next run: stale rows are added to its work list.


## Library view

Algorithm map names: Library View, Tone Match (RAW decode), Bayer Denoiser (denoised RAW panel) ([ALGORITHMS.md](ALGORITHMS.md)).

`GET /api/libview?p=FILE` shows what the C++ sharpness library analysed in a frame's AF box ([USER-GUIDE.md](USER-GUIDE.md#the-library-view), [FOCUS-MODEL.md](FOCUS-MODEL.md#reading-the-library-view)). It needs `libsharp` with the debug API (`sharp_debug_version() >= 1`, `field/cppbox.has_debug`); the library's normal API and `SHARP_VERSION` 2 are unchanged, so an older library still serves the `cpp` backend and only this view reports that it needs a rebuild. It works for any box backend's rows: it needs the cached row (for the AF box, `af_mode` single) and the full-size JPEG.

**Measurement** (`libview.analyse`). The library measures the box plus 32 px, capped to 1200 px of box, clipped, origin rounded down to even (`libview.region`, the library's own rule). `analyse` decodes exactly that region of the embedded JPEG (`tjdec`, luma), gives the library the AF box in the region's pixels and calls `sharp_measure_debug_u8` through `cppbox.measure_debug_u8`. The luma decode of a region does not depend on the decoded area and the origin is even, so the library sees the pixels it saw for the stored row: the features equal the row's `lib_*` values bit for bit, and `p` and the band equal the library's (64 of 64 single-box park1 frames; `analysis-scripts/viewer/libview_equiv.py` also compares with `sharplib.measure_cr3`, the library's own CR3 reader). The response's `stored` block reports the comparison with the row (`compared`, `differ`).

**RAW decode** (`dec=raw`, `field/rawcrop.py`). With `dec=raw`, `libview._grey` replaces the JPEG luma of the region by `rawcrop.grey(path, region, jpeg_grey)`: the Bayer mosaic of the region (a JPEG pixel (x, y) is the sensor pixel (x + `crop_left_margin`, y + `crop_top_margin`)), black level and camera white balance, a Malvar-He-Cutler demosaic, the camera-to-sRGB matrix built from `rgb_xyz_matrix` as LibRaw builds it (rawpy's `color_matrix` is zero for the R5 II), linear luma, and a monotonic tone curve fitted on the region itself (median JPEG grey of 4 x 4 block means per luma bin, 64 equal-count bins) so the grey levels match the JPEG's scale. The backend is the crxfast library when it loads (ctypes, `paths.crxfast_candidates()`: `MAGPIE_CANON_CRXFAST`, else `../crxfast/build`; it must report `crxfast_abi_version()` 1 and a 272-byte `crxfast_info`): it decodes the sensor window of the region (plane mask 15, up to 8 threads, the default guard, which gives LibRaw's pixels), and `rawcrop` keeps the open handles of the last 4 frames. Otherwise, or for a file crxfast cannot read (a multi-tile CRX), rawpy unpacks the whole frame and `rawcrop` keeps that frame alone, so the box and subject views decode it once. `rawcrop.info(path)` gives the frame metadata (ISO, black, white, CFA phase, crop, optical-black columns, white balance, colour matrix, sensor size, backend) and `rawcrop.sensor(path, sx0, sy0, sx1, sy1)` a Bayer window in sensor coordinates. The dark strip and the black level are measured on the frame's own left-margin pixels (about 512 rows; `rawfeat.measure_rows` on the read the caller already makes, `rawfeat.measure_frame` on the first rows below the top margin for a caller without a window) with both backends, so they agree. `rawcrop.info(path)` measures lazily on first use and pays one extra decode of those top rows (about 22 ms with crxfast), so the viewer's RAW grey and the denoised panel carry it; `rawcrop.info(path, measure=False)` and `rawgate.features` do not: `features` reads the AF window's rows plus the band above it once (`rawfeat.band_rows`) and measures on that read; the file's black tag is used only when the measurement fails, with a logged reason (`info` `ob_note`). The result carries `dec: 'raw'` (else `'jpeg'`), the cache key and the layer URLs carry `dec=raw`, and without rawpy or for a non-CR3 file the reply is `{unavailable: 'RAW decode: ...'}`. The model was fitted on JPEG features, so `p` on RAW is indicative only; the page shows a note and skips the stored-row comparison. Timing (Zen 5, file cached, first request of a frame, AF-box view, median of 20 frames): 89 ms with crxfast, 348 ms with rawpy, 46 ms for the JPEG.

**Denoised RAW panel** (`l=denoise` with `dec=raw`, `field/denoise.py`). Display only: it feeds no score, band, feature or cache version. `denoise.render(res, path)` takes the analysed region of a `dec=raw` result (image pixels `R[0] + x0`, `R[1] + y0`, `w` x `h`) and builds the denoiser's window as the sharplib spike did: the region plus 32 px each side (the denoiser reconstructs only pixels at least 32 px from its edge), origin rounded down to even, sides rounded up to multiples of 32 and at least 64, mirrored where it leaves the RAW's JPEG crop area. One `rawcrop.sensor` call covers the window's rows from the optical-black columns (`rawcrop.info` `ob`, measured by `rawfeat.measure_frame`: 8 up to 8 columns before the first lit column) to the window's right edge; `rawfeat_cpp.ob_variances` gives the read-noise variance per plane. The per-plane gain is the camera white balance over its green, the black level is `rawcrop.info`'s. `sharp_raw_denoise_grey` (ctypes, loaded through `cppbox.load()` like `rawfeat_cpp`; it needs `sharp_denoise_version()` 1, else `denoise.reason` says why) returns a linear float grey of the window; the region is cut out and mapped onto the grey levels of the result's analysed crop (`dbg['crop']`, the RAW grey) with `rawcrop.tone_curve`, the fit the RAW grey uses against the JPEG. The 8-bit PNG is kept with the result (`res['png']['denoise']`, per frame, mode, mask and decode) and the timings in `res['denoise_ms']` (decode, denoise, tone, total, threads, kappa), which later JSON replies carry as `denoise.ms`. Threads: `denoise.THREADS` per call (4, fewer on smaller machines) and at most `denoise.CONCURRENT` (2) calls at once; the output is the same at every thread count. There is no numpy fallback: the library view needs libsharp anyway, and a numpy copy of the filter would cover only a library built before the denoiser, at several times the cost. Timing (Zen 5, crxfast, the three AF-box regions of R52_9284, R52_9334 and R52_9367, 496 x 496 to 1244 x 952 px, windows of 0.33 to 1.34 Mpx, median of 7 runs on a machine under load from other jobs, load average about 26): denoise 36 to 155 ms on one thread and 17 to 53 ms on 4; decode 55 to 80 ms, tone fit 15 to 56 ms, total 110 to 190 ms on 4 threads. On an idle machine the library's own benchmark gives about 48 ns per window pixel on one thread.

**Response.** JSON with the region in image pixels (`region`: `x0`, `y0`, `w`, `h`), the measured box in region pixels (`box`), the noise (`noise`: sigma, reference, block size, the used blocks as `[bx, by, sigma, grey]`), the steepness (`steep`: tile and cell size; `grids`, the 16 tile grids as `[x, y, es_c50, es_n50, tiles_c, tiles_n]`, and `n_grid`; the diagonal grids' offsets, medians and tile counts as before; every tile as `[grid, x0, y0, x1, y1, cand_c, cand_n, es_c, es_n]` in region pixels, `null` for a tile that does not count), the outline-blur summary (`ob`), the features, `score` (the model's terms, `z`, `p`, band, thresholds, the `es_c50` of the pass line, the wrong-part rule, and `tex_fallback`, `tx`, `p_tex` when p is the texture score), timings (`ms`: decode, measure, server) and the URLs of the five PNG layers. With `blind=1` (scores hidden) the answer is only `{unavailable, blind: true, backend}`: the measurements and layers hint at the band, so the view stays closed during blind rating. (`libview.info(res, blind=True)` still exists and drops `score` and the stored band, for callers that want it.)

**Merged score** (`merged`, `merged_why`). Every reply with a view, and the `dec=raw` reply when the RAW cannot be decoded, carries `merged`: the headline P(sharp) of the merged model ([FOCUS-MODEL.md](FOCUS-MODEL.md#merged-model-jpeg--raw)), the same in both decodes. `Handler.merged_of` takes the frame's dict from the folder's `fmap` (for `es`; it does not wait for scoring), takes the RAW features the analysis pass stored in the row (`rawgate.stored`: `raw` is then `{lum_r2post, lum_z2_log10, decoder, ms (a number), why, stored: true}`), or, for a row without a gate result, applies the noise gate and computes them through `RAWFEAT` (`libview.Cache(64)`, keyed by the file signature; a failure is cached as `{error}`), and calls `libview.merged_view`, which builds the features (the box-only library p as `fa_p` for `cpp` rows) and returns `merged.explain` plus `iso`, `version`, `raw` (`lum_r2post`, `lum_z2_log10`, `backend`, `decoder`, `window`, `ms`: decode, features) and `why` when the model is J5. `merged` is `{model: 'main' | 'J5', p, logit, bias, terms: [{name, value, term}], iso, version, raw, why}`, or `null` with `merged_why` (the frame is not scored yet; not a single-box frame; no library p). `raw_features` makes one `rawcrop.sensor` decode that covers the AF box's window (`rawfeat_cpp.box_window`) and the measured dark-strip columns (8 to 248 on the R5 Mark II), and runs `rawfeat_cpp.lum_features` on the window with `ob_variances` of the strip. Timing (Zen 5, crxfast, cpp, 20 frames, first request): decode 43–100 ms, typically 50–80 ms; features 0.7–27 ms, median about 1.4 ms; repeated requests reuse the cached features.

**Selected subject.** When the frame's burst has a selected subject and the subject is in this frame (`selected_frame`, from `tracked.json`; see [Subject selection](#subject-selection)), the view shows the subject instead of the AF box. `get_libview` overrides the cached row with the tracked box as `af_boxes` (`af_mode` single) and the subject mask as `masks: {yolo: mask}`, and the mode is `subject` when the frame has a mask, else `box` (the tracked box). The box mode's cache key then carries the tracked box, so the AF-box result of the frame is not reused. The reply has `merged` null with `merged_why` "the selected subject has its own Subject Score", and `selected: {p, band, rank, n, src, tracker, seed_file, box}`: the frame's entry of the overlay, the source (`mask` or `box`), the tracker, the frame the selection was made on and the tracked box. The `centre` mode ignores the selection.

| Layer (`/api/libview/img?p=FILE&l=LAYER&k=KEY`) | Content |
|---|---|
| `crop` | the region's grey levels as analysed (8-bit grey PNG) |
| `grain` | expected grain sigma at each grey level, half resolution, colour-mapped, transparent where not measured |
| `edges_c`, `edges_n` | candidate and selected edge pixels of `es_c` / `es_n` (palette PNG, transparent elsewhere) |
| `points` | outline-blur points, coloured by sigma, grey when they fail (palette PNG) |
| `denoise` | only with `dec=raw`: the denoised RAW panel of the region, on the RAW crop's grey levels (8-bit grey PNG, display only, `field/denoise.py`); 404 with the reason as text when it cannot be made |

`KEY` is a hash of the file signature, so a layer URL of a changed file returns 404 and the page reloads the view. Layers are `Cache-Control: private, max-age=3600`.

**Cache.** `LIBVIEW` (`libview.Cache`) keeps the results of the last 6 frames. Concurrent requests for one frame wait for a single computation. Timing on the park1 frames (Zen 5, file in the OS cache, idle machine): first request median 35.8 ms (decode 27.2 ms, debug measure 3.1 ms), repeated request 2.9 ms, the five layers together 16.7 ms.

**Without the view.** When the frame is not analysed yet, the response is `{unavailable, backend, retry: true}` and the page asks again after 1.5 s. When the library or its debug API is missing, or the frame has no subject box, it is `{unavailable, backend, library}`, where `library` is false when the library is the reason; the page then says *Needs the C++ library: ...* and names the backend of the frame's box features.

## Subject selection

Algorithm map names: Subject Detector, Detector Tracker, Template Tracker, Crawl Tracker, Nano Tracker, Subject Tiles, Subject Score, Tracked Bands ([ALGORITHMS.md](ALGORITHMS.md)).

The analysis pass rates the AF box only. The stored rows carry no subject values (their subject columns are NaN), and the AF-box bands are the shipped bands. A subject is measured only when the user selects one in a burst with T. The subject networks (`field/subject.py`, YOLO11-seg) then run on the frames of that burst alone, in the server process.

**Networks on demand.** `af_field.detector_setting` reads `--detector`, else `MAGPIE_DETECTOR`; `MAGPIE_SUBJECT=0` also means off. The mode comes from `--det-mode`, else `MAGPIE_DET_MODE`, else `det_mode` in `config.json`, else `fast`. At start, `main` only checks that a model is installed (`subject.installed()`, which opens no session) and logs `subject networks: on demand (MODE), opened at the first subject selection`. `Store.det_off` says why the networks cannot run: `disabled` (`--detector off`, `MAGPIE_DETECTOR=off`, `MAGPIE_SUBJECT=0`), `unavailable` (no onnxruntime or ncnn, or no model file) or `nn` (the Neural networks setting is off). `Store.nn_state()` gives `{on, setting, forced, state, loaded}`, where `loaded` says whether this process holds a session (`Store.nn_loaded`); `/api/folder` and `/api/status` carry it as `nn`. Switching the setting off (`POST /api/nn`, `Store.set_nn`) frees the session (`Store.free_session`); switching it on opens nothing until the next selection needs a network. A change of the detector or model in the settings page (`field/engines.py`) also frees the session, and the next T opens it again.

**Candidates** (`GET /api/trackcands?p=FILE`, `H.get_trackcands`). T puts the page into seed selection (`tkStart`) and asks for the candidates of the frame shown (`tkUpdate`). With the networks on and a model installed, the server decodes the full-size JPEG at 1/4 scale and runs the detector on the whole frame (`subject.detect`, long side 1280, under `TRACK_LOCK`). This is the only place the detector sees a whole frame. The reply lists numbered candidates `{id, src, box, conf, cls}` in image pixels (boxes with an IoU above 0.7 to an earlier one are dropped), `nn`, `mask` (the network gives masks) and `error`. With the networks off it lists none. Nothing is stored. The page draws the candidates; the user clicks one (`tkPick`, the smallest candidate under the point) or drags a box of at least 32 image pixels a side.

**Tracking** (`POST /api/track {p, box, tracker}`, `H.post_track`). The server takes the frames of the frame's burst from the folder state and calls `track_burst` under `TRACK_LOCK`. `track_pick` chooses the tracker: `tracker` when it can run here (`track.trackers(nn)`), else the default, `combined` (the Detector Tracker) with the networks on and `classic` (the Template Tracker) with them off; a refused choice is named in the reply's `note`. `crawl` needs a library with `sharp_crawl_at` and `nano` needs the networks and the NanoTrack models. The page's K key cycles the choice (`tkKind`; the Crawl Tracker only while its experimental option is on). `track.track` follows the box forward and backward through the burst (reading each frame's JPEG on use); the Template Tracker weights its template with the CPU subject finder's mask (`track.finder_mask`, library `sharp_subject_rgb`). The track ends when the subject leaves the frame (`how` `out`) or is not found for several frames (`lost`).

**Measurement** (`track_burst`). Every tracked box is measured on a few threads (`TRACK_MEASURE_JOBS`):

- `track.measure` runs the `cpp` box analysis on the tracked box instead of the AF box: the library's box features and box-only p, the RAW features when the noise gate is on, and the merged P(sharp) with its band.
- With the networks on, `track_subject` adds the subject. `subject.segment_box` runs the network on a tight crop around the box (the box grown by `SEG_GROW` 0.25 of its long side) and keeps the detection with the most overlap (IoU at least `SEG_IOU` 0.30). `frame.subject_sources(jpg, box, sub, W, H, iso)` measures the given subject with the Subject mode of the library (`subject_cpu.mask_features`, library `sharp_measure_mask_u8` or `sharp_measure_mask_ex_u8`), and `cppmodel.classify_subject` gives the Subject Score. When its band is one of `SUBJ_BANDS` (`sharp`, `likely`, `unsure`, `soft`), the frame's p and band are the Subject Score's (`src` `mask`). Without a network, a detection or a mask, the frame keeps the tracked box's p and band (`src` `box`).

The track and its measurements are kept in `TRACKS` (an LRU of 8) under a key of the frames' signatures, the seed box, the networks flag, the tracker, `track.VERSION` (`t6`), `subject.MODEL_V` and `cppmodel.MODEL_V`. A frame is measured again when its stored inputs change (`track.ROW_KEYS` and the burst's contrast floor). The reply has one entry per frame: the tracked box, how it was found, p, band, `src`, the box measurement (`box_p`, `box_band`), the subject box and confidence, the stored AF-box result (`af_p`, `af_band`) and how much of the AF box lies on the tracked box. The masks stay out of the reply's frames.

**Auto Seed** (`POST /api/autoseed {p}`, `H.post_autoseed`). The page's Subject mode calls it once per burst without a selection (the `AS` queue in the page, one request at a time). The server chooses the seed frame (`p` when it has a single AF box, else the burst's first such frame, else its first frame; when that frame has no candidate, `autoseed_order` adds further frames spread evenly through the burst, at most ceil(30%) of it, and the first frame with candidates is the seed), takes the detector's whole-frame candidates (`track_candidates`, shared with `GET /api/trackcands`) and picks one with `autoseed_pick`: the smallest candidate holding the AF box centre, else the nearest by centre distance divided by the box size, else the highest confidence when the frame has no AF box. It then runs `track_burst` on the seed frame alone, the same measurement the burst track gives that frame, and replies `{file, burst, af_box, candidates, tried, budget, pick: {id, box, how} | null, seed, nn, error}`; nothing is stored. With a `box` in the request (the page's T, before it posts the burst track) there is no detection: `p` is the seed frame and `pick` is that box, measured the same way, so the page shows the seed frame at once. The page shows `seed` at once and posts `POST /api/track {p, box, auto: true}`. The stored overlay then carries `auto: true` (kept by `tracked_remeasure`), and `selected_frame` and the page ignore an automatic selection in the AF box mode. Stored entries written before the subject slot existed have 8 elements; `_ent_subj` reads them as an empty subject.

**Applying the result** (`tracked_overlay`, `tracked.json`). The reply is turned into a band overlay of the burst and saved in `tracked.json` (`{folder: {burst: overlay}}`), replacing any earlier one of that burst; the reply carries it as `applied`. The overlay holds `burst`, `tracker`, `version`, `subject_v`, `stamp`, `nn`, `seed_file`, `seed`, `time`, `ids`, `best`, the counts `sharp`, `likely`, `wrong`, and `frames: {file: [p, band, rank, n, how, box, af_band, af_p, subject]}`. The frames are ranked within the burst as the AF-box bands are (`wrongpart` below every other frame); a frame without a tracked box gets band `nosubject` and no rank. `subject` is `{src, mask, box, conf}` (the packed mask, `''` without one), or null without a tracked box. The page loads the overlays with `GET /api/tracked?d=DIR` and applies them to the burst at once (`TA`, `projectFrame`, `projectBurst`): the burst's bands, P(sharp), ranking and best frame come from the selected subject, and its frames are marked as tracked. The stored rows and `cache.json` are not touched.

**Frame identity** (`tracked_folder`). Burst numbers are positions in capture order, so they shift when files are added to or removed from the folder, and Canon's file counter wraps at 9999, so a file name can later belong to another image (a new card, a re-import). The overlay therefore stores `ids`: each frame's capture time (`SubSecDateTimeOriginal`, `frame_id`). On every read the overlays are placed on the folder's current bursts: a frame counts only when a file of that name is in the folder with the stored capture time, and the overlay goes to the burst most of its matching frames are in. Frames that no longer match are left out; two overlays on one burst keep the newer. `GET /api/tracked` and `selected_frame` always see the current burst numbers, and every write (`tracked_put`) stores the overlays under them again, dropping the ones that match nothing. An overlay from before `ids` is matched by file name alone.

**Re-measuring** (`tracked_stamp`, `tracked_remeasure`, `tracked_queue`). The overlay's `stamp` records the versions it was measured with (`track.VERSION`, `subject.MODEL_V`, the Subject-mode feature version, `cppmodel.MODEL_V`, `merged.MODEL_V`, `rawgate.GATE_V`, the box backend and a hash of the Subject Score's coefficients and thresholds). An overlay whose stamp differs, or that lost frames, is stale: once the folder is loaded, `GET /api/tracked` queues it on a background thread (one at a time), which measures its stored boxes again through `track_burst` without tracking and writes a new overlay with the same seed, tracker and `time` (plus `remeasured`), provided the selection was not replaced meanwhile. A selection made with the neural networks is not re-measured while they are off (it is listed in the reply's `failed`). The reply's `pending` is true while the folder loads or a re-measurement of it is queued or running; the page asks again every 3 s (`taPoll`) and redraws the bursts whose overlay changed.

**The selected subject elsewhere.** `selected_frame(p)` gives a frame's overlay entry when the subject is in that frame. `GET /api/subject?p=FILE` returns it as `sources.yolo = {box, conf, outline, src, p, band}` (the outline of the packed mask as segments, `[]` without a mask), or `sources` `{}`. The library view measures the selected subject instead of the AF box (see [Library view](#library-view)).

**Clearing** (Shift+T, `tkClear`, `POST /api/track/undo {d, burst}`). The burst's overlay is removed from `tracked.json`, and the reply is `{ok, dir, burst, undone}`. The page shows the burst's AF-box bands again.

**Without a network.** T still works: the candidate list is empty, the user drags a box, the Template Tracker follows it, and every frame gets the tracked box's measurement with no mask.

## Bursts and box behaviour

Algorithm map names: Burst Grouping, Burst Normalisation, Box Behaviour, Focus Distance ([ALGORITHMS.md](ALGORITHMS.md)).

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

**Key.** Every frame row is stored under `CACHE_V:ABSPATH:SIZE:MTIME` (`sig` in `af_viewer.py`, the same format as `af_field.py`). `CACHE_V` is `'f11'`, and `MTIME` is the modification time as a whole number of seconds. A changed file or a `CACHE_V` bump gives a new key, and the frame is analysed again.

**Moved or remounted folders.** When the exact key misses, `field/cachematch.py` looks for a row with the same file name, size, whole-second mtime and `CACHE_V` under any other folder. `Store` builds this name index once while it reads the seeds (rows of folders outside the roots included), and `af_field.py` builds it from its own `cache.json`. A match is copied with `path`, `dir` and any other path field rewritten to the new place and stored under the new key, so later lookups are exact hits; if several rows match, the one whose parent folder has the same name wins. The ORF develop cache (`field/orf.py`) is keyed by file name, size, mtime, source and `DEV_V` in the same way. A folder that moved or a disk mounted at another path reuses its cache; a copy with a new mtime does not.

**Seeds.** At startup, `Store.__init__` reads every `field/*/cache.json`: the field tool's per-run caches and the viewer's own file (with `--state-dir`, the state folder's `cache.json` is read too). It keeps only the rows whose key starts with the current `CACHE_V` and one of the roots. These files are read-only for the viewer, except its own.

**Own rows.** Rows computed by the viewer, and the rows it read from its own file, are written to `field/_viewer/cache.json` (`Store.save`). The write goes to a `.tmp` file, which is then renamed over the old one, so a crash cannot leave a half-written cache. The save happens every 60 s during pass 1 and at its end. Subject selections are not written to `cache.json`; their overlays live in `tracked.json` (see [Subject selection](#subject-selection)).

**Memory.** Descriptor lists (`gdesc`, `bdesc`) are held as float32 arrays (`compact`) and rounded to one decimal when saved (`jsonable`).

**Invalidation:**

| Change | Effect |
|---|---|
| File modified (size or whole-second mtime) | That frame is analysed again. |
| Files added or removed in a folder | The folder's analysis is rebuilt on the next `/api/folder` request. Only new files are analysed. |
| `CACHE_V` bumped | All frames are analysed again on first load. The old rows stay in the files but are ignored. |
| Box backend switched to another family (`--box-backend`, see [Box backend](#box-backend)) | The rows of the other family stay visible and are analysed again in the background after pass 1 (pass 1b). Switching between `python` and `numpy` re-analyses nothing. |
| `focus_abs` coefficients, bands or `OB_SOFT`/`OB_MIN_N` changed | No re-analysis. `rescore` recomputes `fa_p` and the band from the stored features at each folder build, which after a restart means the first load. |
| `track.VERSION`, `subject.MODEL_V` or `cppmodel.MODEL_V` bumped, or any other part of `tracked_stamp` changed | A new selection is tracked and measured again (the `TRACKS` key carries the first three). Overlays already in `tracked.json` are measured again from their stored boxes when their folder is next opened (see [Subject selection](#subject-selection)). No stored row changes. |

`rescore` recomputes the score only for rows with `af_mode == 'single'` and a finite `fa_hf`. Other rows get `fa_p = NaN` and `fa_band = 'nodata'`.

## Rating scale v2 and the blur scale

Algorithm map name: Reference Swatches (the swatches of the Blur Scale) ([ALGORITHMS.md](ALGORITHMS.md)).

`field/blurscale.py` defines scale v2 and computes everything the blur-scale panel shows; `BlurScale` in `af_viewer.py` applies it to frames. The module needs numpy and Pillow only (no scipy), like the rest of the server.

**Grades.** `GRADES` (Sharp, Slight, Soft, Very soft) are bounded by `LIMITS_PX = (1.5, 3.0, 6.0)`: the diameter in px at 100 % of the defocus disc added to a sharp reference. `CATEGORIES` are Motion, Wrong part in focus and No subject; since combined ratings they are situation tags (`TAGS`), which combine with a grade and with each other. `rating_label`, `norm_tags`, `row_rating` and `focus_pass` read and write combined ratings (see [Ratings CSV](#ratings-csv)). `limits(cfg)` returns `blur_limits` from `config.json` when it is three increasing positive numbers up to 28 px (the swatch margin), else `LIMITS_PX`. `rep_sizes` gives each grade's swatch disc: the middle of its range, and the lower limit for the open-ended Very soft.

**Diffraction.** `airy_px(N, pitch)` is 2.44 × 0.55 µm × N / pitch. The pitch comes from the frame (`BlurScale.pitch`): for a CR3 from the CMT2 EXIF block (`FocalPlaneXResolution` and its unit, scaled from the EXIF image width to the JPEG width) via `fastmeta._tiff`, for a JPG from Pillow's EXIF, for an ORF from the maker-note `FocalPlaneDiagonal`; with no sensor size tag the pitch is unknown and the diffraction floor is skipped (no model table, no default). On the R5 Mark II this gives 4.40 µm, so the Airy disc exceeds the 1.5 px Sharp limit above about f/4.9. Then `optics` marks the frame `diffraction` and uses the Airy diameter as the effective Sharp limit (`eff_px`), and the page labels Sharp *at the diffraction limit*.

**Focus miss.** `focus_miss(f, N, s, c)` solves the thin-lens blur circle c = f²|δ| / (N (s − f)(s + δ)) for the miss δ in front and behind: with K = c N (s − f), front = K s / (f² + K) and back = K s / (f² − K), infinite when f² ≤ K (beyond the hyperfocal distance). `optics` does this for each (effective) limit, with c = limit × pitch, focal length `fl`, f-number `fnum` and the lag-corrected focus distance `fd_img`, else the focus-distance tag `fd_mm`. Without a focal length, f-number or focus distance it returns the reason instead.

**Swatches.** `BlurScale.swatch(ref, size, d)` renders one PNG. The reference is:

- a crop (`crop_reference`): the frame's embedded JPEG, decoded around the AF box (at most ±640 px) with `tjdec` or Pillow; inside it, `pick_window` takes the `size` × `size` window with the most gradient energy (integral image) whose centre lies in the AF box, and the crop is rotated to the display orientation. A margin of `PAD` = 16 px is kept around the window for the blur;
- or a pattern (`pattern`): `star` (Siemens star, 36 black and white spoke pairs), `text` (small printed words, Pillow's default font), `lines` (quadrants with 1-px checker and 2-, 4- and 6-px line periods) or `texture` (seeded multi-scale noise with hard-edged patches and fine strands, like fur or foliage), drawn at the swatch size.

`blur(lin, d)` convolves in linear light (sRGB decoded, `srgb_to_lin`) with an anti-aliased disc (`disc_kernel`: pixel coverage from 8 × 8 supersampling) by FFT (`numpy.fft.rfft2`). The disc diameter is reduced to √(d² − 4/3) first, so the kernel's variance matches that of an ideal disc of diameter d plus the pixel aperture the reference already has; below about 1.15 px no blur is applied, so the Sharp swatch is the reference itself. References are kept in an LRU of 24 and PNGs in an LRU of 400 (per reference, size, diameter and, with noise matching, the target frame's signature).

**Noise matching** (display only; `blur_noise` = `matched`, the default). The blur removes most of the reference's noise (a Soft disc of 4.5 px keeps about a quarter of its variance), so a clean swatch is far smoother than a real soft frame of the same ISO. `BlurScale.swatch(ref, size, d, target)` adds the target frame's noise after the blur, in sRGB 8-bit units, per YCbCr channel:

- `frame_noise` decodes a 512 × 512 region around the AF box (`NOISE_REGION`) and `noise_model` measures, on the 16-px blocks of `focus_abs` that are not clipped: the frame's own box noise estimate (the flattest quarter of the blocks, the same estimator as `fa_sn`); a level curve, the estimate per luma bin (`NOISE_LEVELS`) over the flat blocks (lowest 35 % of local range, at least 12 per bin, else interpolated), scaled so its box value equals the stored `fa_sn`; and a noise power spectrum on a 32-px grid (`NOISE_T`), the median over the flattest 32-px tiles after a quadratic trend is removed, each tile normalised to unit luma power, turned with the display orientation. The estimator reads the high-pass residual divided by 0.62; `noise_model` converts it to the true sigma with the spectrum (`c = 0.62 / sqrt(mean(psd · |1 − G|²))`, G the sigma-1 Gaussian), since on white noise the residual keeps 87 % of the noise and the raw estimate is 1.39 times too high.
- `add_noise` takes, per frequency and channel, the target's power at the swatch's median luma less the reference's power at that luma times the disc's |OTF|² (`_disc_otf`), clipped at zero (spectral subtraction), so the reference's surviving noise is not counted twice and no separate denoise step is needed. It shapes seeded white noise (`white_noise`, one pattern per target frame and size, seeded from the frame's signature) with that spectrum by a zero-phase filter (random phase, same amplitude spectrum), scales it per pixel by the level curve at the swatch's luma, and converts back to RGB. A pattern reference has no noise of its own.
- Models are kept in an LRU of 64 by frame signature; a frame whose noise cannot be measured gets a clean swatch. Neither setting changes any focus value, so `CACHE_V` and `SCALE_V` stay as they are.

**Reference choice** (`BlurScale.choose`): the pattern when `blur_source` is `pattern`; else the `blur_ref` frame of the frame's burst (`BlurScale.pin_for`) when it is a usable frame (single AF box, no error); else, when the burst has a subject selected with T (`tracked.json`), `BlurScale.subject_ref`: the selection's frame with the highest Subject Score `p` in band `sharp` or `likely` (sharp first), key `subject:PATH`, cropped by `blurscale.crop_reference` with the frame's subject mask (only mask pixels count as detail and the window centre lies on the mask; the tracked box without a mask); else the best frame rated Sharp in the ratings file (a v1 `sharp` row, or a v2 row with grade `sharp` and no tag, `blurscale.focus_pass`) or in band `sharp`, ranked by (same burst, rated Sharp, focal length within 20 %, `fa_p`), so the reference follows the burst; else the pattern, with the reason. With `blind`, the frame being rated is skipped, and `info` hides an automatic reference's name.

**Deviations from the first design, and why.**

- The reference is taken as zero defocus and the grade disc is added to it; its own blur (lens, diffraction, JPEG, about 1.4 px σ on park1's sharp frames) is not subtracted in quadrature, because that would cancel the Sharp and most of the Slight grade. The panel says the reference already carries that blur.
- The effective Sharp limit is the Airy diameter when that is larger; the other limits are unchanged unless the Airy disc also exceeds them.
- The disc kernel is variance-matched (see above), because a plain pixel-coverage disc adds the pixel's own 1/12 px² and made small grades look softer than their size.
- The swatch window is picked by detail (gradient energy) inside the AF box, not centred on it, so the swatches show edges rather than a flat patch.
- Very soft's swatch uses its lower limit (6 px), since the grade has no upper end.

## Files the viewer writes

All under `field/_viewer/` in the repository (or the `--state-dir` folder), except the ratings file when `--ratings` points elsewhere. Nothing is ever written under the browsed roots.

| File | Written by | Tracked in git |
|---|---|---|
| `cache.json` | `Store.save` | no |
| `tracked.json` | `tracked_save` (from `POST /api/track` and `POST /api/track/undo`): the band overlay of each burst with a selected subject | no |
| `ratings_user.csv` (or `--ratings`) | `Ratings.add` | no (the user's own ratings, local; back it up) |
| `culls.csv` | `Cull.log` | no |
| `config.json` | `save_config` (through `update_config` from `Cull.remember`, `Cull.forget` and `BlurScale.save`, and from `main`) | no |

### Ratings CSV

Append-only, one row per key press (or rating button, or in-focus point), header `RATE_COLS`:

| Column | Content |
|---|---|
| `t` | Local time, `YYYY-MM-DD HH:MM:SS`. |
| `path` | Absolute path of the frame. |
| `dir` | Name of the frame's folder. |
| `file` | File name. |
| `rating` | The label. Scale v2: the answer to the focus question, so a reader of this column alone never counts a tagged frame as in focus: the first tag present in the order `nosubject`, `wrongpart`, `motion`, else the grade (`sharp`, `slight`, `soft`, `verysoft`; `blurscale.rating_label`). Scale v1 (older rows): `sharp`, `slight`, `soft`, `motion`, `nobird`, `wrongpart`. Empty for a cleared rating. The full rating is in `grade`, `tags`, `focus_x` and `focus_y`. |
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
| `fa_s_*`, `subj_box`, `s_model` | The subject features (`SUBJ_COLS`). Empty in rows written since the detector pass was removed: the stored rows carry no subject values. |
| `box_backend` | The box backend of the frame's row (`field/boxbackend.py`); empty for cache rows from before the backend switch. |
| `scale` | `v2` for every row written since rating scale v2; empty in older rows, which are v1. |
| `bs_limits` | The grade limits in px at 100 %, `1.5;3;6` by default (Sharp/Slight, Slight/Soft, Soft/Very soft). |
| `bs_airy_px`, `bs_sharp_eff` | The Airy disc diameter in px at the frame's f-number, and the effective Sharp limit (the larger of the two). |
| `bs_pitch_um`, `bs_pitch_src` | The pixel pitch in µm and where it came from (`EXIF focal-plane resolution`, else the sensor width of the model or an assumed 36 mm, divided by the image width). |
| `bs_fl`, `bs_fnum`, `bs_fd_m`, `bs_fd_src` | Focal length (mm), f-number, focus distance (m) and its source (`lag-corrected`, or `focus-distance tag (not lag-corrected)`); `bs_fd_src` holds the reason when no focus miss could be computed. |
| `bs_ref` | The swatch reference: `crop:FILE` (a frame of the same folder, its AF box), `subject:FILE` (a frame of the same folder, its selected subject) or `pattern:NAME`. |
| `miss_sharp_front_mm`, `miss_sharp_back_mm`, `miss_slight_front_mm`, `miss_slight_back_mm`, `miss_soft_front_mm`, `miss_soft_back_mm` | The focus miss in front of and behind the subject, in mm, at the upper limit of Sharp, Slight and Soft (Very soft starts where Soft ends); `inf` beyond the hyperfocal distance, empty without a focus distance. |
| `grade` | Scale v2 rows written since combined ratings: the grade, `sharp`, `slight`, `soft` or `verysoft`, or empty for a rating with tags only. Empty in older rows. |
| `tags` | The situation tags, joined by `;` in the fixed order `motion;wrongpart;nosubject` (`blurscale.TAGS`), for example `motion;nosubject`; empty for none. |
| `focus_x`, `focus_y` | The in-focus point the user marked (Shift+click or Alt+click in the viewer), in full-resolution image pixels (`img_w` × `img_h`, the coordinate system of `af_boxes`), rounded to integers; empty when not marked. |
| `mode`, `source` | The rating mode (`box` or `sub`; `mix`, the retired AF+Subject prototype, in older rows) and subject source (`yolo`; `camera` or `hybrid` in older rows) the page had in use; empty in older rows and from older pages. |
| `band_<key>`, `p_<key>` | The bands and their p at rating time, one pair per `cppmodel.BAND_KEYS` key (`box.yolo`, `sub.yolo`, `mix.yolo`; older rows also have the `camera` and `hybrid` keys). `band` and `fa_p` stay the shipped AF-box band. |
| `fa_sm_*` and the other source columns | The YOLO source's Subject-mode features (`RATE_SRC_COLS`), appended last. Files started before the Camera and Hybrid sources were removed keep their `cs_*` and `hs_*` columns in the header; new rows leave them empty. |

The feature columns come from the frames analysed so far; they are empty only when the rated frame itself was not analysed yet. The `bs_*` and `miss_*` columns record what the blur-scale panel shows for the frame (`BlurScale.record`), whether or not the panel is open. When the file is loaded, the last row per path is the current rating (`Ratings.__init__`).

**Reading the rating of a row** (`blurscale.row_rating`, used by the server, `refit.py` and the tests):

- a row with `scale` empty is v1: the label in `rating` is all there is;
- a v2 row without a `grade` column value but with a non-empty `rating` was written before combined ratings: a grade label is the grade, and a tag label is that single tag;
- a v2 row written since combined ratings has `grade`, `tags` and optionally `focus_x`/`focus_y`; a row with tags only is valid;
- a cleared rating has `rating`, `grade`, `tags`, `focus_x` and `focus_y` all empty (a clear drops the point too).

One row per rating action, and the last row per path wins, so re-rating replaces. The model's focus pass is `blurscale.focus_pass`: grade `sharp` and no tag.

Existing rows are never rewritten or reordered. When `RATE_COLS` has columns the file lacks, the columns are appended to the end of the header line, and only the header line is replaced (`Ratings._extend_header`, through a temporary file and `os.replace`, keeping the file's line ending, CRLF for the tracked file). This happens with the first new rating, not at start-up, so starting the viewer leaves the file alone. The older rows keep their bytes and have fewer fields than the header; `csv.DictReader` and pandas read the missing fields as empty.

### culls.csv

Header `time,path,dest,status` (`CULL_COLS`). One row per copy attempt:

- `path` is the source;
- `dest` is the destination folder (resolved absolute path);
- `status` is `copied`, `already`, or an error text (`error: a different file of that name exists`, `error: not enough free space`).

At startup, the `copied` and `already` rows are read back to rebuild the `C` badges and the most-recently-used folder order.

### config.json

A JSON object with these keys, all optional:

- `cull_recent`: the copy folders of the C dialog, most recently used first, at most 20 (`CULL_RECENT`), written by `Cull.remember` after each copy and by `Cull.forget`. Once saved, it is used as it is, so a folder removed from it stays removed. Until then, `Cull` builds the list from the destinations in `culls.csv` and the subfolders of `cull_root`, the single cull root that older versions saved; `cull_root` is not read once `cull_recent` exists;
- `det_mode`: saved when `--det-mode` is given;
- `box_backend`: saved when `--box-backend` is given (`--detector` is not saved);
- `blur_source`: `auto` (a sharp frame of the folder) or `pattern`, from the blur-scale panel (`POST /api/scale/config`);
- `blur_noise`: `matched` (default) or `clean`, the Reference noise setting (`POST /api/scale/config`); display only;
- `blur_pattern`: `star`, `text`, `lines` or `texture`, the pattern used when `blur_source` is `pattern` and as the fallback when a folder has no sharp frame (default `star`);
- `blur_ref`: `{folder path: [frame path, ...]}`, the reference frames you chose, each for its own burst (`POST /api/scale/ref`); a single path from older viewers counts as a one-item list;
- `roots_recent`: the last 4 folders opened with *Open folder…* (`POST /api/root/pick` or `/api/root/add`), newest first. When the viewer starts without a `ROOT`, it browses these folders; a folder that is gone is skipped, and with none left the page asks for a folder;
- `blur_limits`: three increasing numbers in px, at most 28, overriding the grade limits `blurscale.LIMITS_PX` (`[1.5, 3, 6]`). Not set by the page; edit the file and restart the viewer. The page's help note keeps the default numbers.

It is written with the same temporary-file-and-rename method (`save_config`).

## HTTP API

All paths in query strings and bodies are absolute file-system paths. A path is accepted only if, after `os.path.abspath` collapses `..`, it lies under a root (`Store.allowed`). A file must also end in `.cr3`, `.jpg` or `.jpeg` and exist. JSON responses carry `Cache-Control: no-store`.

| Method and path | Parameters | Response | Errors |
|---|---|---|---|
| `GET /` or `/index.html` | | `viewer/index.html`, `no-cache` | |
| `GET /api/tree` | `d` = one folder to expand (optional); `open` = a folder to reveal (optional) | `{roots, top, dirs: [{path, name, depth, n, sub, more}], pick}`. `Store.tree` scans the folders under the roots (or under `d`) breadth-first, with no dot folders and no links followed, until 3000 folders or 0.8 s have gone by (`TREE_DIRS`, `TREE_SECONDS`) or 20000 rows are listed (`TREE_ROWS`). `n` is the folder's frame count, `sub` the frame count of its scanned subtree. A folder left unscanned has `n` null and `more` true; the page asks for it with `d` when you expand it. `open` and its parents are always scanned. `pick` is true for a loopback client, which may open folders. | 403 `d` not under a root |
| `GET /api/folder` | `d` = folder; `since` = a revision (optional) | `{dir, state, done, total, err, rev, det, box, occ, gate, phase, nn, files, frames, bursts, delta}` (the fields of `/api/status` plus the frames). Without `since`: all frames analysed so far. With `since=R`: only the frames whose output changed after revision `R` (`delta: true`), plus `order` (the analysed frames' order) when it changed. `bursts` is always the full list. The frames carry the AF-box bands; a selected subject's overlay comes from `/api/tracked`. Starts the analysis if needed. | 403 not under a root |
| `GET /api/status` | `d` | `{dir, state, done, total, err, rev, det, box, occ, gate, phase, nn}`. `det` is `{mode, reason}`: the detector mode and why the subject networks cannot run (`''`, `disabled`, `unavailable` or `nn`, see [Subject selection](#subject-selection)). `nn` is `Store.nn_state()`: `{on, setting, forced, state, loaded}`. `occ` is `{on}`, the occluder rejection switch. `box` is `{state, done, total, backend, requested, reason}`: the active box backend, why it was chosen, and the background re-analysis after a backend switch (`state` `waiting` during pass 1, then `running` or `done`). Starts the analysis if the folder was never opened. | 403 |
| `GET /api/ratings` | `d` | `{file: {rating, grade, tags, focus, t, shown, scale}}` for the folder's current non-empty ratings (`Ratings.public`): `tags` is a list, `focus` is `[x, y]` in image pixels or `null`, `scale` is `v1` for rows without one; older v2 rows get `grade`/`tags` derived from `rating`, v1 rows get an empty grade and no tags | 403 |
| `GET /api/ratetools` | – | `{on, setting, rated}` (`Ratings.tools`): the page's Rating tools setting. `setting` is `rating_tools` from `config.json` (`null` when never set), `rated` the frames with a rating in the ratings file, `on` the setting in effect: `setting`, else `rated > 0`. | – |
| `GET /api/scale` | `p` = file; `s` = swatch size in px (32–256); `blind` = `1` while the scores are hidden | The blur-scale panel: `{scale, limits, grades: [{key, name, lo, hi, rep, swatch}], size, categories, pitch_um, pitch_src, optics: {fl, fnum, fd_m, fd_src, airy_px, diffraction, sharp_eff, miss, reason}, ref: {kind, file, path, why, pattern, name}, source, pattern, noise, patterns, override}`. With `noise` = `matched` each swatch URL carries `n` = the frame. `miss` is `[[front, back] × 3]` in mm (`'inf'` beyond the hyperfocal distance) or null with `reason`. With `blind=1` an automatic reference frame is not named (`file` and `path` null) and the frame itself is never its own reference. | 400 bad size; 403 |
| `GET /api/scale/swatch` | `ref` = frame path, `subject:PATH` (the frame's selected subject) or `pattern:NAME`; `s` = size (32–256); `d` = disc diameter in px (0–28); `n` = the frame whose noise the swatch gets (optional); `k` = cache tag | PNG swatch, `Cache-Control: private, max-age=3600` (the URL from `/api/scale` carries a tag of the reference file's signature, the noise setting and, when matched, the frame's signature) | 400 bad size, diameter or pattern; 403 `ref` or `n` not under a root; 404 the frame has no AF box |
| `GET /api/scale/config` | none | `{source, pattern, noise}` | none |
| `POST /api/scale/ref` | JSON `{d, p, cur}`, at most 4096 bytes | `{ok, ref}`. Frame `p` becomes the blur reference of its burst in folder `d`, replacing that burst's earlier choice; `p` empty or null goes back to the automatic choice for the burst of frame `cur`. | 413; 400 bad JSON, folder or frame |
| `POST /api/scale/config` | JSON `{source, pattern, noise}`, at most 4096 bytes | `{ok, source, pattern, noise}`. `source` is `auto` or `pattern`, `pattern` one of `star`, `text`, `lines`, `texture`, `noise` `matched` or `clean` | 413; 400 bad JSON, source, pattern or noise |
| `GET /api/cull/folders` | | `{folders: [{path, name, parent, exists, n, free, used, blocked}], last, local}`: the list in order, with each folder's file count, free space, last copy time and, when it resolves inside a root, the reason it is refused; `last` is the last used folder or null; `local` says whether the client may choose new folders | |
| `GET /api/culls` | `d` (optional) | `{files}`: `files` maps each file name in `d` to its copy folders (all paths when `d` is omitted) | 403 |
| `GET /api/subject` | `p` = file | `{file, sources}`: `sources` is `{yolo: {box, conf, outline, src, p, band}}` when the frame's burst has a selected subject and the subject is in this frame (`selected_frame`): the subject box in image pixels, the network's confidence, the mask outline as segments `[x0, y0, x1, y1]` (`[]` without a mask), `src` (`mask` or `box`), and the frame's P(sharp) and band from the selection; else `{}` | 403 |
| `GET /api/trackcands` | `p` = file | `{file, nn, mask, candidates: [{id, src, box, conf, cls}], error}`: the detector's whole-frame detections of a 1/4-scale decode, numbered, in image pixels, when the networks are on and a model is installed; else no candidates. Display only (see [Subject selection](#subject-selection)) | 403 |
| `GET /api/tracked` | `d` = folder | `{dir, bursts: {burst: overlay}, pending, failed}`: the folder's selected subjects from `tracked.json`, placed on the current bursts, each with `key` (its key in the file) and `stale`; `pending` while the folder loads or a stale overlay is being measured again; `failed` `{burst: why}` (the overlay is described in [Subject selection](#subject-selection)) | 403 |
| `GET /api/libview` | `p` = file; `blind` = `1` while the scores are hidden; `mode=subject&src=yolo` for the Subject mode on the selected subject's mask; `mode=afsub&src=SOURCE` for the retired AF+Subject prototype (the mask clipped to the AF box ± 160 px, `libview.AFSUB_PAD`; the page no longer asks for it); `mode=centre` for the centre square; `src` is optional with the AF-box mode; `dec=raw` measures the RAW decode instead of the embedded JPEG (see [Library view](#library-view)) | What the C++ library measured in the frame's AF box (see [Library view](#library-view)): `{file, key, backend, cached, isa, library, img, af_box, region, box, noise, steep, ob, features, score, stored, ms, layers, urls, asked, mode, src, merged, merged_why}` (`merged`: the headline score, see [Library view](#library-view)), plus `selected: {p, band, rank, n, src, tracker, seed_file, box}` with `merged` null when the frame has a selected subject, whose mask or tracked box the view then measures, plus with `dec=raw` `denoise: {label, ms}` and `urls.denoise`, or `denoise: {label, why}` when the library has no denoiser, plus `points: true` for a multi-point frame (measured on its in-focus points' bounding box), `centre: true` for the centre square, `subject.afsub` (the AF box) in AF+Subject mode, and `fallback: {to, why}` when `mode` (the view shown) differs from `asked`. Fallback order: box, subject, centre; subject, box, centre; afsub, subject, box, centre (afsub, box, subject, centre when the source has no mask). The layer URLs name the mode shown; `{unavailable, backend, retry}` or `{unavailable, backend, library}` when there is no view; `{unavailable, blind, backend}` with `blind=1` | 403 not under a root |
| `GET /api/libview/img` | `p`; `l` = layer (`crop`, `grain`, `edges_c`, `edges_n`, `points`, and `denoise` with `dec=raw`); `k` = key from `/api/libview`; `mode`, `src` and `dec` as in the reply's URLs (exactly that mode, never a fallback) | PNG layer, `Cache-Control: private, max-age=3600` | 400 unknown layer; 403; 404 the file changed (key) or no view |
| `GET /api/defocus` | `p` = file | `{file, af, rect, step, sc, gw, gh, sigma, png, box_p50, cells, noise, lo, hi, ms, range_px, floor, mm, mm_why, box_mm}`: the Defocus layer of the library view (`field/defocusview.py`) for the AF box (the measured box of the row, else the first AF box) plus half its long side on every side; with a subject selected in the burst and in this frame (`selected_frame`), for the subject's box (its mask's box, else its tracked box) plus 5 % of its long side, and `subject` is true (`af` is then that box). An AF-box region over 6 MP is decoded at scale 2; a subject's region is always decoded at full size (scale 2 and 4 read sharp detail as more blurred). `rect` is the region in image px, `step` the block size in px (16 to 48, sized to the region; the Defocus Map's own 4 px cells are grouped into square blocks, each the median of its cells that passed the gate, none below 3 cells or 10 %), `cell_px` the Defocus Map's cell size, `cells` the blocks with evidence among the `blocks` centred in the box (`box_p50` is their median), `sigma` the grid of blur sigma as base64 of `gw` × `gh` little-endian uint16 in 0.01 px, row by row (0 without evidence), `png` a data URL of the colour image (one pixel per block). `floor` is `{key, airy_px, pitch_um, pitch_src, state}` plus `floor_px, n, median_px, folders` when the Lens Floor (`field/lensfloor.py`) of the setting is calibrated, else `why`; the first request of a setting calibrates it from the folder. `mm` holds the thin-lens inputs `{f_mm, n, s_mm, pitch_mm, floor_px, fd_src}` or is `null` with the reason in `mm_why`. `range_px` is the sigma from which a cell is "beyond range" (`defocusview.RANGE_PX`; the page also applies the half-infinity-blur limit); `box_mm` is absent when the box median is beyond it. Cached in memory (12 frames) and in `defocus_view/` of the state folder (64 files); display only. | 403 not under a root; 503 module missing; `error` in the body when the frame has no AF box or the library lacks the Defocus Map |
| `GET /api/thumb` | `p` = file | JPEG thumbnail, about 405 px | 403 as plain text |
| `GET /api/prvw` | `p` | JPEG preview, about 1620 px | 403 |
| `GET /api/full` | `p` | Full-size embedded JPEG (an ORF: the image the analysis measures, or its camera JPEG), upright: a JPEG whose EXIF Orientation is not 1 has that tag set to 1 in the bytes (`jpeg_upright_tag`), because the page rotates by the analysed orientation itself. The page adds `&v=IMAGE_V` | 403 |
| `POST /api/rate` | JSON `{p, grade, tags, focus, shown, mode, source}` (`parse_rating`; `mode` `box`, `sub` or `mix` and `source` are the page's rating mode and subject source, recorded in the CSV): `grade` empty or one grade key, `tags` a list of tag keys (any order, duplicates dropped), `focus` `[x, y]` inside the frame or `null`; no grade and no tag clears the rating. The single form `{p, rating, shown}` of older pages is still accepted (a grade or a tag). At most 4096 bytes | `{ok, file, rating, grade, tags, focus}` | 413 too large; 400 bad JSON, bad path, unknown grade or tag, bad focus point or a point outside the frame |
| `POST /api/cull` | JSON `{path, dest, new, near}` or `{path, last: true}`, at most 8192 bytes. Without `new`, `dest` must be a folder of the list. With `new`, `dest` is an absolute path (`~` expanded) or one plain name for a folder next to `near` (a folder of the list); a missing folder is created, one level only. `last` copies into the last used folder (C C). | `{status: copied or already, file, dest, dest_path, size, ok}`; the folder moves to the top of the list | 413; 400 bad JSON, folder name, or a plain name without `near`; 403 not a frame of a loaded folder, `new` from a client that is not loopback, or the folder resolves inside a root; 404 folder or parent missing, or `dest` not in the list; 409 a different file exists; 412 `last` with nothing copied yet; 507 not enough space; 500 other I/O errors |
| `POST /api/track` | JSON `{p, box, tracker}`, at most 4096 bytes: `box` `[x0, y0, x1, y1]` in image pixels, at least 32 px a side; `tracker` (optional) one of `combined`, `classic`, `crawl`, `nano` | Tracks the subject through the frame's burst, measures every tracked frame and applies the result to the burst (`tracked.json`): `{file, seed, nn, tracker, version, frames, ms, burst, trackers, note, applied}`, `applied` being the burst's new overlay (see [Subject selection](#subject-selection)) | 413; 400 bad JSON, bad box, box too small or unknown tracker; 403; 409 the frame has no burst yet; 500 tracking failed; 503 tracker unavailable |
| `POST /api/track/undo` | JSON `{d, burst}`, at most 4096 bytes | `{ok, dir, burst, undone}`: removes the burst's overlay from `tracked.json` (Shift+T); `undone` is false when there was none | 413; 400 bad JSON; 403 |
| `POST /api/nn` | JSON `{on}` (`true` or `false`), at most 4096 bytes | `{ok, on, setting, forced, state, loaded}`. Switches the Neural networks setting (`Store.set_nn`, saved as `neural_networks` in `config.json`). Off: the subject-network session is freed (`Store.free_session`), T lists no candidates and the Template Tracker follows a dragged box without a mask. On: nothing is opened until the next subject selection. `on` is the state in effect, `setting` the saved switch, `forced` the reason the networks are off whatever the setting, `loaded` whether a session is still held. `/api/folder` and `/api/status` carry the same object as `nn`. | 413; 400 bad JSON or `on` not a boolean; 409 switched on while `--detector off`, `MAGPIE_DETECTOR=off` or `MAGPIE_SUBJECT=0` holds (the setting is saved) |
| `POST /api/occluder` | JSON `{on}` (`true` or `false`), at most 4096 bytes | `{ok, on}`. Switches the Subject mode's experimental occluder tile rejection (`subject_cpu.REJECT`, saved as `occluder_reject` in `config.json`, off by default). It applies to the next subject selection and to the library view's Subject mode; overlays already in `tracked.json` keep their values. | 413; 400 bad JSON or `on` not a boolean |
| `POST /api/ratetools` | JSON `{on}` (`true` or `false`), at most 4096 bytes | `{ok, on, setting, rated}`. Saves the Rating tools setting as `rating_tools` in `config.json`. Display only: the page shows or hides its rating tools; the ratings file and `POST /api/rate` are not affected. | 413; 400 bad JSON or `on` not a boolean |
| `POST /api/cull/pick` | JSON `{start}` (optional absolute folder to start in), at most 8192 bytes | Shows the folder dialog (`pick_folder`) on the server's desktop, starting in `start` or next to the last used folder: `{ok, cancelled, path}`. Nothing is copied; the page then posts `/api/cull` with `new`. | 403 not a loopback client; 409 a dialog is already open; 501 no dialog program works |
| `POST /api/cull/forget` | JSON `{dest}` | Removes the folder from the list; the folder is not touched. `{ok, …}` | 404 not in the list |
| `POST /api/root/pick` | JSON `{start}` (a folder under a root to start the dialog in, optional), at most 8192 bytes | Shows a folder dialog on the server's desktop (`pick_folder`: `osascript` on macOS, a PowerShell `FolderBrowserDialog` on Windows, `zenity` then `kdialog` on Linux, else tkinter) and adds the chosen folder as a root: `{ok, root, roots, open}`, where `open` is the shallowest folder at or under the chosen one that holds frames (`Store.first_frames`, under the tree budget), else the chosen folder; `{ok: false, cancelled: true}` when the dialog is cancelled. The folder is saved in `roots_recent`. | 403 not a loopback client; 409 a dialog is already open; 501 no dialog program works; 413; 400 bad JSON |
| `POST /api/root/add` | JSON `{root}` (an absolute path, `~` expanded), at most 8192 bytes | Adds the folder as a root, like `/api/root/pick` without the dialog; the page uses it after a 501. `{ok, root, roots, open}` | 403 not a loopback client; 400 not absolute; 404 not a folder; 413 |

Anything else returns 404. An unexpected exception returns 500 with the exception type and message.

The image endpoints set `ETag` to the first 16 hex digits of `sha1(signature + endpoint path + IMAGE_V)`. The ETag is stable across restarts and changes when the file changes. A request whose `If-None-Match` matches gets `304 Not Modified`. Thumbnails and previews are also kept in server-side LRU caches keyed by signature: `THUMBS` holds 6000 and `PRVWS` 300. Full-size JPEGs are not cached on the server.

## Page structure

`viewer/index.html` is one file with inline CSS and JavaScript. It uses no framework and no external requests. The state lives in a few global objects:

| Object | Holds |
|---|---|
| `S` | Folder, file list, frames, bursts, the filtered view, selection, mode, filter, ratings, culls, overlay toggles, scores flag, blind flag. |
| `V` | Viewer: current view (zoom and centre; `anchor` when the user zoomed or panned off the zoom target, set by `anchorAt`: a subject anchor keeps the point's offset from that subject's Subject zone, or from the row's YOLO box while the subjects load, and a point anchor keeps the position; `followTarget` applies it), decoded bitmap, request token `tok`, follow flag, full-size state. |
| `FS` | Filmstrip layout and virtualisation. |
| `CU` | Copy dialog. |
| `BS` | Blur-scale panel: on/off, the last `/api/scale` response, its request key and token, the Reference noise setting. |
| `LV` | Library view: on/off (not remembered), layout (`mode`: `side`, `panel` or `img`) and the side-by-side width (`w`, a fraction of the stage), the details flag, the decode (`dec`: `jpeg` or `raw`, remembered as `afv.lvdec`), layer toggles, gate (`c` fine / `n` outline), the grid shown (`off`, an index into `steep.grids`), the last `/api/libview` response, its decoded layers, request key and token, and the panel geometry (`geo`; `geo2` for the denoised RAW panel under the crop, `dnWhy` when it failed). |

Main functions:

- `loadTree`, `openDir`, `pollDir`, `applyFolder`, `applyDelta`, `rebuildList` and `buildView` load a folder, apply updates and build the filtered list.
- `loadTree`, `toggleDir` and `expandDir` fetch the folder tree and load deeper folders on demand; `pickFolder` calls `POST /api/root/pick` (through `postJSON`) and, on 501, asks for a typed path and sends it to `/api/root/add`; it then opens the folder named by `open`. With no roots, `renderTree` shows a prompt with an *Open folder…* button (for a loopback client) instead of the tree.
- `progress`, `bar` and `vprog` draw the pass 1 bar and the box re-analysis bar (`#progress`, `#bprogress`; toolbar, and under the HUD in viewer mode).
- `renderGrid`, `patchGrid`, `burstHeader`, `cellHTML` and `select` handle browse mode.
- `tkStart` (T), `tkClear` (Shift+T, through `tkUndo`), `tkKind` (K), `tkUpdate`, `tkPick` and `tkRun` run the subject selection (state in `TK`; `TK_NAME` gives the tracker names); `tkDrawOver`, `tkHud` and `tkPanel` draw the candidates, the track and its info rows. `TA` holds the folder's `tracked.json` overlays, and `projectFrame` and `projectBurst` apply them to the frames and bursts. See [Subject selection](#subject-selection).
- `openViewer`, `showFrame`, `present`, `commit`, `setView`, `render`, `drawFrame`, `zoomAt`, `zoomCenter` and `zoomFit` handle viewer mode.
- **One commit per frame or zoom change.** The canvas state (`V.bmp`, `V.bmpKey`, `V.full`, `V.view`) changes only in `commit()`. A frame switch, a strip click, a zoom to the AF, subject or track box, the fit and 100 % toggles, Match view, wheel and drag all end in `present()`, which waits until the target frame's analysis row (`img_w`, rotation, boxes) is there (`applyDelta` calls it again through `V.waitRow`), computes the target view and decodes the bitmap the view needs (the full-size one when the view magnifies the 1620 px preview, `needFull`). A zoomed switch onto a frame whose subject is still loading also waits for it, at most 800 ms (`SUBJ_WAIT_MS`, `SJP`). Until then the old frame and zoom stay on screen, every overlay (AF boxes, tracker, Defocus hover, Library view crop, the frame line, the panels) is drawn for that frame (`shownFrame()`; `curFrame()` is the selected one) and the top-bar activity text says what is awaited after 150 ms. Each request takes a new token (`V.tok`), so only the latest one commits. A zoom or pan request merges into the pending view (`V.req`, `baseView()`). A frame switch waits 800 ms (`FULL_WAIT_MS`) for the full size, then commits the preview at the same geometry; the full size swaps in later with no geometry change (`V.fullJob`). A zoom-in on the frame on screen waits for the full size. All geometry is in display-space image pixels, so preview and full image of a frame draw at the same place. `V.sw` is the file whose subject is still loading after a commit: `subjFetch` then re-centres the held view.
- `afPanel`, `scoreBlock` and `renderInfo` build the info panels.
- `stripLayout`, `stripRender` and `drawStrip` build the filmstrip.
- `rateGrade`, `rateTag`, `rateClear` and `rateFocus` change the current frame's rating (`rateState`: grade, tags, focus point) and `saveRating` posts it, one request at a time (`rateQ`), rolling back on failure; `rateOf` gives the label, colour and badge HTML of a rating (`rateChips`: one letter chip per part, the grade then each tag, each on its own colour), with `(v1)` for older rows; `focusClass` is the question a rating answers (a tag, else the grade), used by `disagree`; `imagePt` maps a canvas point to image pixels for the in-focus point, and `drawFrame` draws the point.
- `bsUpdate`, `bsRender`, `bsDof`, `bsPlace`, `bsUseThis`, `bsAuto`, `bsSource`, `bsNoise` and `setupBlurScale` run the blur-scale panel.
- `cullKeyC` tells C C from C: the first C takes the frame and starts a 500 ms timer (`CULL_DOUBLE_MS`); a second C before it fires calls `cullQuick` (`/api/cull` with `last`, the dialog on a 412), otherwise the timer calls `cullOpen`. `cullOpen`, `cullDraw`, `cullKey`, `cullCopy`, `cullBrowse` and `cullForget` run the copy dialog; `cullDone` updates the badges and shows the message.
- `lvToggle`, `lvUpdate` (debounced: it asks 120 ms after the last frame change, so fast navigation sends one request), `lvFetchLayers`, `lvRender`, `lvSide`, `lvFitSide`, `lvDraw`, `lvLayers`, `lvDrawOn` and `lvHover` run the library view. `lvLayers` draws in region pixels; `lvDraw` puts it under the panel's transform (100 % or scaled down to fit, rotated like the frame), and `lvDrawOn` under `drawFrame`'s image transform (`opts.lib`), so the layers stay registered through zoom, pan and rotation. `lvHelp` fills the help card (`LV_HELP`, the *?* button, `LV.help`, not remembered) once and fits it like the column: a smaller font, never a scroll bar. `lvFitSide` turns the explanation column into two columns, then a smaller font, when it is taller than the window (in a view narrower than 900 px the smaller font comes first). Side by side, `lvLayout` sets the stage's `--lvw` (the view's width, `clamp(360px, w, 100% − 240px)`) and its `lvsplit` class, which narrows `#vcanvas` to the rest; `lvRelaid` refits the main image when the split turns on or off or the divider moves.
- `onKey` handles the keyboard.

Images are fetched as blobs through `fetchBlob`, with an in-page LRU per kind (`blobCache`: one Map per endpoint, evicted in insertion order: 120 previews, 6 full images). `bmpGet` decodes them with `createImageBitmap` into `BMC`, the bitmap cache (7 previews, 3 full images, least recently used first; the frames at the selection ±1 and the one on screen are never evicted). `BMC` owns every bitmap including `V.bmp` and is the only code that closes one (`bmcTrim` after each commit, `bmcClear` when the viewer closes). `prefetch` and `prefetchFull` decode the previews of the next and previous frame, and when zoomed their full images (next first); `present` aborts the prefetches (`PF`, one `AbortController` per frame) of frames outside the selection ±1. While a zoomed switch waits for the subject (`SJP`), the preview and full-size loads already run. `present` increments `V.tok`, so a late response for a frame you have already left is dropped. Preferences are kept in `localStorage` under the `afv.` prefix: `dir`, `scores`, `ov`, `tsize`, `info`, `fdtrace`, `bscale`, and for the library view `lvmode`, `lvw`, `lvside`, `lvgate`, `lvlay` (an older `lvimg` = true is read as `lvmode` = `img`). Every access is wrapped in `try`.

## Security model

The viewer is a single-user tool for a trusted machine or home network. Its guarantees:

- **Raws are read-only.** No code path writes, renames or deletes under a root. Files are opened read-only. Every copy destination, and the parent of a new one, is refused if it resolves inside a root. The comparison uses `realpath` on both sides, so symbolic links cannot get around it.
- **Path confinement.** Every path from the client goes through `Store.allowed`: absolute, no NUL byte, normalised, under a root, a frame extension, an existing file (or folder for `d`). Culling additionally requires the path to be in the file list of a folder the viewer has loaded.
- **Copies cannot overwrite.** The target is opened with `open(target, 'xb')` (exclusive create), and existing names are checked first. The last component of a new folder is checked by `safe_name`.
- **Only one folder level is created.** A new copy folder's parent must exist, so an unmounted drive cannot turn into a folder tree on the system disk. A folder of the list that is missing is not recreated.
- **Request size limits.** 4096 bytes for ratings, 8192 for cull and root requests.
- **Cross-site requests.** `H.cross_site` refuses a POST whose `Content-Type` is not `application/json`, and one whose `Origin` header (when the browser sends one) does not name this server. A page on another site cannot send a JSON request without a CORS preflight, which the server never answers, so it cannot add ratings, trigger copies, add roots or add copy folders.
- **New roots only from this computer.** `POST /api/root/pick` and `/api/root/add` answer only a loopback client (`H.local`), because a root makes every CR3 and JPG under it readable. `Store.add_root` merges nested roots: a folder inside a root adds nothing, and roots inside a new folder are replaced by it. Without a `ROOT`, the viewer binds to `127.0.0.1` unless `--host` says otherwise.
- **New copy folders only from this computer.** `POST /api/cull/pick` and `POST /api/cull` with `new` answer only a loopback client, because a new folder can be anywhere on the disks. Other clients can copy only into folders already in the list.
- **Output encoding.** JSON is written with `allow_nan=False`. The page passes file names, folder names, metadata strings and error messages through `esc` before it inserts them into HTML.

What it does not protect against:

- **No authentication or TLS.** On `--host 0.0.0.0` (the default when roots are given), anyone who can reach the port can read every frame under the roots, add ratings, and copy frames into the folders already in the copy list. The server prints a warning at startup.

## Performance notes

- **Header-only reads.** Metadata and previews come from the CR3 header: `cr3.read_cr3` starts with the first 512 KB, and `read_head` reads the first 768 KB. The whole raw file (about 25 MB) is never read. The full-size JPEG is read only for analysis and `/api/full`. `POSIX_FADV_RANDOM` stops the kernel from reading ahead.
- **Region decoding.** `tjdec.decode_gray` decodes only the box region, as luma only, with libjpeg-turbo's cropping. That is much cheaper than a full 45 MP decode.
- **Thumbnails from PRVW.** The PRVW preview is already a JPEG in the header. A thumbnail is a 1/4-scale DCT decode of it, which is almost free.
- **Box backends.** Pass 1 of a 400-frame park1 folder at `-j 8` (box only, fresh state, two rounds): `cpp` 5.0 / 6.9 s, `python` 7.6 / 14.8 s, `numpy` 14.1 / 20.2 s (the second round ran on a busier machine). Single-threaded (`af_field.py -j 1` pinned to one core): `cpp` 58 ms per frame, `python` 95 ms, `numpy` 145 ms. In the `cpp` path the region decode by libjpeg-turbo takes about 36 ms of the 58, the library's measurement about 10 ms and `fastsharp.measures` about 14 ms.
- **Parallel analysis.** Pass 1 runs in `-j` processes with `chunksize=2`, at about 37 ms per frame (wall, `-j 14`), so a 3,500-frame folder takes about 2 minutes and the first frames show after about 3 s. Cached folders need no analysis, only scoring (about 2.5 s for 3,500 frames). For scale: the folder `park1/100EOSR5` has 3528 frames in 162 bursts.
- **Browser side.**
  - The grid uses `loading="lazy"` images.
  - The filmstrip builds only the items near the visible window.
  - Arrow-key browsing in the viewer shows the preview first and fetches full-size JPEGs only after a 180 ms dwell.
  - The next and previous frames' full images are fetched and decoded after a zoomed commit (bitmap cache); the grid-hidden preview canvas is not drawn in the viewer.
  - `/api/full` responses are kept in the server's `FULLS` LRU (6 entries, single-flight), so a prefetch and the request that follows it read the CR3 once.
  - HTTP caching with ETags makes revisits free.
- **Memory.** The server keeps every analysed folder's frames in memory, plus up to 6000 thumbnails and 300 previews.

## Cross-platform notes

The viewer is developed on Linux. It has not been tested on Windows. The code handles these differences:

- **CR3 reads on Windows** (commit `05f1564`):
  - `cr3.read_head` and `cr3.read_cr3` open files with `O_BINARY` where it exists;
  - they skip `os.posix_fadvise` where it does not exist;
  - `cr3._pread` replaces `os.pread`, which Windows lacks, with `lseek` plus `read`.
- **exiftool temp dir.** `field/meta.py` puts its temporary directory in `/dev/shm` when that exists, else in the system temp directory. `exiftool` must be on `PATH`.
- **libjpeg-turbo.** `field/tjdec.py` loads `libturbojpeg.so.0`, then whatever `ctypes.util.find_library('turbojpeg')` finds (on Windows, a `turbojpeg.dll` on `PATH`), and requires the TurboJPEG 3 API (`tj3Init`). If neither loads, `tjdec.available` is `False`.
  - The thumbnail endpoint then falls back to Pillow (`thumb_bytes`).
  - Frame analysis does not fall back: `frame.analyse` calls `tjdec.header` and `tjdec.decode_gray` directly. Every frame would become an error row, so there would be no bands, AF overlay or bursts. Treat libjpeg-turbo 3 as required. `requirements-viewer.txt` says so; the docstring of `tjdec.py` and section 3 of `docs/INSTALL.md` say otherwise.
- **Names and paths.**
  - Cull folder names are checked against Windows rules (reserved names, forbidden characters, trailing dot or space) on every platform.
  - Path comparisons use `os.path.normcase`.
  - The page joins folder and file with `/`, which `os.path.abspath` normalises on Windows.
- **Compiled libraries.** Every compiled part is optional and found per platform (`.so`, `.dylib`, `.dll`, also under `build/Release/` for MSVC): without `libsharp` the box backend falls back to `python`, without `libboxkern` to `numpy`, and without `libfocuskern` the numpy code runs. On Windows, `libsharp` is `sharp.dll` (or `libsharp.dll`) in `MAGPIE_SHARPLIB` or in `..\sharplib\build\Release`. None of these paths uses a POSIX-only call. `fastframe.tune_malloc` (glibc `mallopt`) is Linux-only, opt-in and not on the default path.
- **Process pool.** `ProcessPoolExecutor` uses spawn on Windows and macOS. `af_viewer.py` has the needed `if __name__ == '__main__'` guard.
