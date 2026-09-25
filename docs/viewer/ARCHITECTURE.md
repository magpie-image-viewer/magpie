# AF viewer architecture

This page describes how `af_viewer.py` and `viewer/index.html` work, as of commit `05f1564`. It is meant for anyone who changes the code. Function and class names are given for each part.

## Contents

- [Overview](#overview)
- [Request flow](#request-flow)
- [Per-frame pipeline](#per-frame-pipeline)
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
   |  GET /, /api/*  (JSON and JPEG)      POST /api/rate, /api/cull, /api/cull/root
   v
af_viewer.py  ThreadingHTTPServer, handler H (HTTP/1.1)
   |-- Store     folder tree, analysis state per folder, frame cache, scoring
   |     '-- ProcessPoolExecutor (-j workers): af_field._work -> field/frame.analyse
   |           each worker runs its own exiftool -stay_open (field/meta.py)
   |-- Ratings   append-only ratings CSV (--ratings)
   |-- Cull      cull root, copies, culls.csv, config.json
   '-- LRU       THUMBS (6000 thumbnails), PRVWS (300 previews)
```

- **Server.** The Python standard-library `ThreadingHTTPServer` with the request handler `H`. Each request runs in its own thread (`daemon_threads = True`). The access log is switched off (`log_message`). `HEAD` is answered like `GET` without the body.
- **Analysis.** Frame analysis runs in a process pool, not in threads. exiftool runs as one persistent process per worker, which is not thread-safe, and the numeric work holds the GIL. The pool is created on the first folder that needs analysis, with `af_field._init(None)`, so no contact-sheet tiles are written.
- **Dependencies.** The server imports `af_field`, `field.frame`, `field.burst` (as `B`), `field.focus_abs`, `field.tjdec` and `core.af_bird`.

## Request flow

Opening a folder (`openDir` in the page):

1. The page requests `/api/folder?d=DIR`, `/api/ratings?d=DIR` and `/api/culls?d=DIR` in parallel.
2. `Store.folder(d)` lists the frames (`frame_files`) and computes each file's signature. If the folder was already analysed and no file was added, removed or changed, the stored result is returned. Otherwise a new state with `state = 'running'` is created, and `Store._run` starts in a background thread.
3. While the state is `running`, `/api/folder` returns only the file names and the progress (`done`, `total`). The page shows plain thumbnails and polls `/api/status?d=DIR` every 700 ms (`pollDir`).
4. `Store._run` looks up each file's signature in the cache. Files that are missing go to the pool with `pool.map(af_field._work, ..., chunksize=2)`. Each result is stored in the in-memory cache as it arrives, and the viewer cache file is saved at the end.
5. `Store.score` builds a pandas DataFrame of the rows, calls `rescore` (current `focus_abs` constants), `B.analyse` (bursts, box behaviour, focus distance, bands) and `B.summarise` (one row per burst). It then ranks frames within bursts and picks the best frame.
6. When the state becomes `done`, the page requests `/api/folder` again and receives `frames` (the `FRAME_COLS` plus `n`, `rank`, `n_ranked`) and `bursts` (the `BURST_COLS` plus `best`). Frames that failed analysis come last, as rows with `file` and `error`.

The analysis of a folder is kept in memory for the life of the server. It is rebuilt only when the folder's files change. A restart therefore rescores every folder on its first load.

Images:

- The grid and filmstrip load `/api/thumb?p=PATH`.
- The left preview and the viewer load `/api/prvw?p=PATH`.
- The viewer loads `/api/full?p=PATH` for zoomed or large views.
- All three are cached in the browser (`Cache-Control: private, max-age=86400`) and revalidated with an `ETag`.

## Per-frame pipeline

`af_field._work(path)` calls `field/frame.analyse(path, None)`. It returns an error row (`file`, `dir`, `path`, `error`) instead of raising.

`frame.analyse` for a CR3:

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

**Key.** Every frame row is stored under `CACHE_V:ABSPATH:SIZE:MTIME` (`sig` in `af_viewer.py`, the same format as `af_field.py`). `CACHE_V` is `'f5'`, and `MTIME` is the modification time as a whole number of seconds. A changed file, a moved folder or a `CACHE_V` bump gives a new key, and the frame is analysed again.

**Seeds.** At startup, `Store.__init__` reads every `field/*/cache.json`: the field tool's per-run caches and the viewer's own file. It keeps only the rows whose key starts with the current `CACHE_V` and one of the roots. These files are read-only for the viewer, except its own.

**Own rows.** Rows computed by the viewer, and the rows it read from its own file, are written to `field/_viewer/cache.json` (`Store.save`). The write goes to a `.tmp` file, which is then renamed over the old one, so a crash cannot leave a half-written cache. The save happens after each analysis run.

**Memory.** Descriptor lists (`gdesc`, `bdesc`) are held as float32 arrays (`compact`) and rounded to one decimal when saved (`jsonable`).

**Invalidation:**

| Change | Effect |
|---|---|
| File modified (size or whole-second mtime) | That frame is analysed again. |
| Files added or removed in a folder | The folder's analysis is rebuilt on the next `/api/folder` request. Only new files are analysed. |
| `CACHE_V` bumped | All frames are analysed again on first load. The old rows stay in the files but are ignored. |
| `focus_abs` coefficients, bands or `OB_SOFT`/`OB_MIN_N` changed | No re-analysis. `rescore` recomputes `fa_p` and the band from the stored features at each folder build, which after a restart means the first load. |

`rescore` recomputes the score only for rows with `af_mode == 'single'` and a finite `fa_hf`. Other rows get `fa_p = NaN` and `fa_band = 'nodata'`.

## Files the viewer writes

All under `field/_viewer/` in the repository, except the ratings file when `--ratings` points elsewhere. Nothing is ever written under the browsed roots.

| File | Written by | Tracked in git |
|---|---|---|
| `cache.json` | `Store.save` | no |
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

The feature columns are empty if the folder's analysis had not finished when the rating was given. When the file is loaded, the last row per path is the current rating (`Ratings.__init__`). If the file's header differs from `RATE_COLS`, for example after a column was added, the file is rewritten once with the new header. Old rows get empty values in the new columns.

### culls.csv

Header `time,path,dest,status` (`CULL_COLS`). One row per copy attempt:

- `path` is the source;
- `dest` is the destination folder (resolved absolute path);
- `status` is `copied`, `already`, or an error text (`error: a different file of that name exists`, `error: not enough free space`).

At startup, the `copied` and `already` rows are read back to rebuild the `C` badges and the most-recently-used folder order.

### config.json

A JSON object. Today it holds one key, `cull_root`, the resolved absolute path of the cull root. It is written by `Cull.set_root` (from `--cull-root` or `POST /api/cull/root`) with the same temporary-file-and-rename method.

## HTTP API

All paths in query strings and bodies are absolute file-system paths. A path is accepted only if, after `os.path.abspath` collapses `..`, it lies under a root (`Store.allowed`). A file must also end in `.cr3`, `.jpg` or `.jpeg` and exist. JSON responses carry `Cache-Control: no-store`.

| Method and path | Parameters | Response | Errors |
|---|---|---|---|
| `GET /` or `/index.html` | | `viewer/index.html`, `no-cache` | |
| `GET /api/tree` | | `{roots, dirs: [{path, rel, depth, n}]}`: every folder under the roots (no dot folders, links not followed) with its frame count | |
| `GET /api/folder` | `d` = folder | `{dir, state, done, total, err, files}`, plus `frames` and `bursts` when `state` is `done`. Starts the analysis if needed. | 403 not under a root |
| `GET /api/status` | `d` | Same as `/api/folder` without `frames`/`bursts`. Starts the analysis if the folder was never opened. | 403 |
| `GET /api/ratings` | `d` | `{file: {rating, t, shown}}` for the folder's current non-empty ratings | 403 |
| `GET /api/cull/folders` | | `{root, exists, free, folders: [{name, n, used, mtime}], last}` | the `CullError` code (for example 403) with `error` in the body |
| `GET /api/culls` | `d` (optional) | `{root, exists, free, files}`: `files` maps each file name in `d` to its copy folders (all paths when `d` is omitted) | 403 |
| `GET /api/thumb` | `p` = file | JPEG thumbnail, about 405 px | 403 as plain text |
| `GET /api/prvw` | `p` | JPEG preview, about 1620 px | 403 |
| `GET /api/full` | `p` | Full-size embedded JPEG | 403 |
| `POST /api/rate` | JSON `{p, rating, shown}`, at most 4096 bytes | `{ok, file, rating}` | 413 too large; 400 bad path or rating; 500 for a body that is not a JSON object |
| `POST /api/cull` | JSON `{path, dest, new}`, at most 8192 bytes | `{status: copied or already, file, dest, dest_path, size, ok}` | 413; 400 bad JSON or folder name; 403 not a frame of a loaded folder, or the folder resolves outside the cull root or inside a root; 404 folder missing; 409 a different file exists; 503 no cull root; 507 not enough space; 500 other I/O errors |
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

- `loadTree`, `openDir`, `pollDir`, `applyFolder` and `buildView` load a folder and build the filtered list.
- `renderGrid`, `burstHeader`, `cellHTML` and `select` handle browse mode.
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
- **Parallel analysis.** Analysis runs in `-j` processes with `chunksize=2`. Cached folders need no analysis, only scoring. For scale: the folder `park1/100EOSR5` has 3528 frames in 162 bursts.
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
- **Process pool.** `ProcessPoolExecutor` uses spawn on Windows and macOS. `af_viewer.py` has the needed `if __name__ == '__main__'` guard.
