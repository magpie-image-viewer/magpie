# Magpie in the browser

Live at https://magpie-image-viewer.github.io/magpie/ (GitHub Pages: the `gh-pages` branch holds the built site only).
Releases are published with `web/release.sh` (below, "Publishing").

The browser version of the viewer: the same page (`viewer/index.html`), with the `/api` routes answered inside the
browser instead of by `af_viewer.py`, and the C++ libraries compiled to WebAssembly. Plan and decisions:
`notes/2026-12-07-browser-port-spike.md`. What works where, feature by feature: `FEATURES.md`.

Status: the engine, the page running on it (Library and Image view, camera JPEG and RAW view), the ways to open a
folder (`app/folders.js`), the first pass, the Fusion Score (levels, rank, the burst's best frame; `app/score.js` over
`engine/score.cpp`), the burst analysis (`app/burstcols.js`) and pre-capture (`app/precap.js`). The first-pass rows are
kept in this browser (`app/rowcache.js`, IndexedDB) for the build that made them, so a folder opened again is not
analysed again; Settings, Caches lists them and resets them. The Info panel's evidence (`/api/libview/rows`, the cards
and rows behind the level) is `app/librows.js`, for the AF box. Open folder is a split
button with two ways: *Open folder via Upload* (a folder input; every browser) and *Open folder* (File System Access,
read only; Chromium). The upload is the default on Linux and in browsers without folder access, because Chromium
refuses folder access under `/run` (where Linux mounts removable drives) and to the home, Desktop, Documents and
Downloads folders themselves; folder access is the default in Chromium on Windows and macOS. The menu (▾) and
Shift+click give the other way. While no folder is open a welcome card offers both ways and a drop zone; a folder
can also be dropped anywhere on the page. Picks, rejects and heroes are kept in the browser's IndexedDB, or in the
*Magpie folder* (slice 4b, `app/magpiefolder.js`): a folder on this computer the user chooses (Chromium), where they go to
the file `web-marks.json`. The top-bar chip *Magpie folder* shows where picks go (green dot: a folder; amber: a folder
to reconnect; grey: this browser) and its menu changes it, or exports and imports picks (every browser). Step 2 of the
welcome card asks once, after the first photos open. Folders opened with folder access or dropped in Chromium, and
the Magpie folder, are remembered and opened again after a reload; after a browser restart a sheet lists them with ticks
and Reconnect asks the browser once for each. A folder that holds the open photos or CR3 files is refused as the Magpie
folder: photo folders are only read. Copy picks (Shift+P, slice 4c, `app/copypicks.js`) copies the picked frames of
the open folder into a folder (Chromium; skips files already there, numbers another file of the same name), downloads
them (separate files or one uncompressed .zip, ZIP64 past 4 GB), or gives a pick list (names, a copy script, XMP
sidecars: picks 1 star, heroes 2). Progress goes to the activity area; Esc cancels.
Controls of features not ported yet are greyed (`app/unported.js`): their tip says so, and a click or their hotkey
shows a toast. Nothing here is used by the native viewer.

## Licences

The site is GPL-3.0-or-later (`LICENSE.txt`, the repository's licence; sharplib, compiled in, is GPL-3.0 too).
crxfast (`web/engine/LICENSE-crxfast.txt`, `NOTICE-crxfast.md`: LGPL-2.1-only, derived from LibRaw) and imgcore
(`web/engine/LICENSE-imgcore.txt`, LGPL-2.1) are compiled into `crxweb.wasm`; their texts ship beside it. So is
libjpeg-turbo 3.2.1 (`web/engine/LICENSE-libjpeg-turbo.md`: the IJG licence and the Modified BSD licence;
`README-ijg.txt`: this software is based in part on the work of the Independent JPEG Group), built from a sibling
checkout at that tag (`TURBOJPEG_SRC`, default `../libjpeg-turbo`): its C code without SIMD, for sharplib's
`sharp_jpeg_decode`, the RGB crops of the Blur scale swatches with the native viewer's pixels.

## How the page runs

`web/build.sh` copies `viewer/index.html` unchanged apart from three points (`assemble.mjs`): the image version, icon
links made relative, and its main script held back as `text/plain` behind `app/boot.js`. `boot.js` registers the
Service Worker (`app/sw.js`, at the site root), waits until it controls the page, starts the backend (`app/main.js`)
and then runs the viewer's script. The Service Worker hands every `/api` request of the page to the page itself over a
`MessageChannel`; the backend (`app/backend.js`) answers it from the folders the user opened (`app/sources.js`) with a
pool of engine workers (`app/pool.js`). Frame rows and bursts are built as the native viewer builds them (`app/rows.js`
from `field/fastmeta.py` and `field/frame.py`, `app/bursts.js` from `field/burst.py`). The site works from any
subfolder (GitHub Pages serves a project site under `/<repository>/`).

## Publishing

`web/release.sh VERSION FILE.CR3...` (run from the main checkout, Emscripten on PATH, `gh` logged in) publishes a
release: it tags magpie, sharplib, crxfast and imgcore with one version (annotated, the first is `V2.0`), builds the site
from clean checkouts of those tags, checks that the build info names the tag in all four repositories, that no local path
is in the built files, that no common ad or tracker block list stops a file or request of the page
(`web/tests/blocklist_check.mjs`: EasyList, EasyPrivacy, AdGuard Tracking Protection, uBlock filters and privacy) and
runs `web/tests/page_check.mjs` on the given frames (at least 11). Then it replaces the `gh-pages` branch with the site,
waits for the Pages build, opens the live site in headless Chrome on the same frames (`web/tests/live_check.mjs`) and only
then pushes main and the tag of each repository. `--no-push` stops after the checks of the local build. A step that
already happened (a tag on HEAD, an unchanged site) is kept, so a failed run can be run again after the fix.

Why the block-list check: an ad blocker that stops one module stops the whole page ("Magpie could not start: Failed to
fetch dynamically imported module"). On 2026-12-20 EasyPrivacy's `/analyse.js` rule did this to the first published
build; the module is `app/burstcols.js` since.

## Layout

| Path | What |
|---|---|
| `build.sh` | Builds everything into an output folder (nothing generated is committed). sharplib's measurement kernels use WebAssembly SIMD128 when its checkout has them (`SHARP_WASM_SIMD`, ON; `SHARP_WASM_SIMD=OFF` builds the scalar kernels the parity checks compare bit for bit). Needs Emscripten (`emcc`) and the sibling checkouts `../crxfast`, `../sharplib`, `../imgcore` and `../libjpeg-turbo` (tag 3.2.1: `git clone --branch 3.2.1 https://github.com/libjpeg-turbo/libjpeg-turbo`) (or `CRXFAST_SRC`, `SHARP_SRC`, `IMGCORE_SRC`, `TURBOJPEG_SRC`; set them when building from a worktree). |
| `engine/mw.cpp` | The C shim over crxfast that becomes `crxweb.wasm` (LGPL-2.1-only, as crxfast), linked with sharplib (no threads: imgcore's pool runs every task on the caller in wasm; the page runs one engine worker per core). |
| `engine/frame.cpp` | The JPEG half of the native first pass (`fastframe.analyse`): the box statistics (`fastsharp.measures`) and the preview descriptors, over sharplib and `field/native`'s `boxkern.c` and `focuskern.c`, linked unchanged; Python's and numpy's rounding is reproduced and the box mean and SD come from exact integer sums, so the columns are the native doubles. Also `mw_jpeg_box`, the JPEG box of a single-box frame with no RAW Box (the J5 fallback: `boxbackend.finish_box`, `cpp_box_measure` on fastframe's crop), measured after the RAW half as native's LazyBox. |
| `engine/rawframe.cpp` | The RAW half of the native first pass (`rawgate.add_to_row` for a single-box frame): window decode, Dark Strip, read variances, Frame Noise, RAW Detail, Empty Target, Spectral Cutoff, RAW Edge Width and the RAW Box (`rawgate.box_features`: the shrunk full decode, the luma and Scoring Tone, the Noise Range Floor, the two-pass Box Edges). The same doubles as native built for the scalar ISA path; FFT and libm readings within 1e-11 relative (musl and glibc round a few of those in the last bit). A RAW crxfast cannot decode (native reads it with rawpy) answers "not ported". The rating comes next. |
| `engine/score.cpp` | The Fusion Score of a folder table (`rawgate.score_frames` with the Frame Noise chain, the Empty Target rule, the contrast model in float32, level v3's posterior and J5; `diffraction.row_cols`), plain C++17 built as its own module `app/scorewasm.js`. The caller gives one row of doubles a frame (`mw_score_fields` names them) and gets the scored columns with the why texts as codes. numpy's sum order, cumsum, interp and arange are copied; libm readings within 1e-9 relative. |
| `engine/nrfdraws.h` | numpy's PCG64 and float32 ziggurat: the standard-normal draws of the Noise Range Floor, bit-equal to `default_rng(NRF_SEED)` (`tests/nrf_canary.py` checks numpy still gives them). |
| `engine/engine.js` | The calls of the module: metadata (`crxfast_read_meta`, partial mode plus the second tier), the RAW view (`crxfast_render`) and the first-pass columns (`frameJpeg`). |
| `engine/params.js` | The RAW view parameters ported from `field/rawrender.py` and `field/rawcrop.py`: tone LUTs, camera matrix, white balance, levels. |
| `engine/cr3.js` | The CR3 container: header, PRVW preview, full-size JPEG (`field/cr3.py`). |
| `engine/worker.js` | One engine worker: meta (with the first-pass columns when asked), render, thumb, prvw and full jobs on a `File`; libview, the Inspector's view of a frame with its layers as one atlas PNG. |
| `assemble.mjs` | Makes the site's `index.html` from `viewer/index.html`. |
| `app/boot.js`, `app/main.js` | Start the page: Service Worker, backend, then the viewer's script. |
| `app/sw.js` | The Service Worker: relays `/api` requests to the page and maps root icon paths into the site. |
| `app/backend.js` | The `/api` routes the Library and the Image view need, and Settings, Caches (`/api/caches`, `/api/caches/reset`: Focus results, the stored rows; Previews, the image caches in memory). Routes not ported answer 404 with a reason. |
| `app/rows.js`, `app/bursts.js` | Frame rows (metadata columns, the measured box, the sensor diagonal) and burst grouping, as the native viewer. |
| `app/score.js` | Scores the folder's rows on the page's thread (`scorewasm.js`), then what `field/score_target.py` serves: fa_*, fa_p, level, rank, n_ranked, the levels of the three keys (the subject keys as the native viewer with the detector off) and the burst's best frame and level counts. Not ported: the JPEG box of a frame with no RAW Box (J5's input), Burst Registration. |
| `app/debugpkg.js` | The Debug package (`/api/debug/package`, `field/debugpack.py` format magpie-debug/1): the target, the cleaned tags and settings, the PNGs, the README text and the manifest's code from `buildinfo.js` (made at build by `buildinfo.mjs`); backend.js gathers the readings from its own routes and zips them (`copypicks.js` zipBlob, every member stored). The target crops come from the engine (`mw_target_crop`, worker op `tcrop`), the preview from Chrome's canvas (worker op `dpreview`). |
| `app/heat.js` | The heat of the algorithm rows and of the Box Edges card (`/api/libview/heat`): `field/libheat.py` for Box Edges, RAW Edge Width and RAW Noise. The library part runs in the engine (`rawframe.cpp` `mw_heat`, worker op `heat`) on the pixels of the scored reading; this module checks the row, shapes the reply and rounds as libheat. Green Detail and Burst Octaves need Burst Registration (native only). |
| `app/librows.js`, `app/pyfmt.js` | The Info panel's evidence rows (`/api/libview/rows`): `field/librows.py` `build` for the AF box, as the native viewer serves it with the detector off and before the Library View has opened the frame (the display-map numbers from the stored row). The readings are `rawgate.merged_inputs` (the `fx_*` columns of `scorewasm.js`), the level's composition `levelv3.breakdown` (`mw_breakdown`), the areas from the sensor crop the first pass keeps (`raw_geom`, not served). `pyfmt.js` formats numbers as Python does (half to even, `g`). Burst Registration's advisories say it runs in the native viewer only; the motion entry of the Library numbers (`MOTION_TXT`) is the smear detector's verdict, never the Blur Meter's (not in the browser). |
| `app/sessionlog.js`, `app/logboot.js`, `assemble_log.mjs` | The Session log (`field/sessionlog.py`'s records): one session per page load in IndexedDB (store `logs`, the newest 30), the page's batches (POST `/api/sessionlog`), the backend's startup and its failed or slow requests; `/api/sessionlogs` and `/api/sessionlog` read it. The log page (`viewer/log.html` with `logboot.js` before its script) answers those two in its own tab and adds Export (a session as JSON lines). |
| `app/focusmap.js` | The Focus map (G, `/api/focusmap`): `field/focusmap.py` (the grid, the summary against the AF box, the reply) and, on a frame without an AF box, the Stack Map of its burst (`field/stackmap.py`, `af_viewer.stack_of` and the parts of `field/optics.py` it reads). The chunk measures come from the engine (`web/engine/frame.cpp` `mw_focusmap`: `sharp_measure` on every chunk of the full-size JPEG), the frame cut into bands of grid rows over the engine workers. Display only. |
| `app/rowcache.js` | The first-pass rows kept in IndexedDB (store `rows`), keyed by the build id and the file's name, size and date. The build id (`buildid.js`, written by `build.sh`) hashes the engine module and the JavaScript that makes a row (`engine/*.js`, `rows.js`, `precap.js`, `backend.js`), so rows an older build made are never read; they are deleted at start. About 20 KB a frame (the preview descriptors). Unreadable frames are not kept. The score, the burst analysis and pre-capture are computed again on every load. |
| `app/burstcols.js` | The rest of `field/burst.py`: `analyse` (box kind and flips, jumps, frozen boxes, the focus distance of each image, depth of field, reversals, the contrast floor and the es references), the `verdict` column, the analysis part of the burst summary, and the zone, AF note and subject columns of a folder with no selection. |
| `app/precap.js` | Pre-capture (`field/precap.py`): `read` takes pc_on from crxfast's Custom Functions 2 tag and the press marker gap from the CameraInfo block of the CTMD sample (the worker reads the file), `annotate` gives each served row its `precap` (press, press frame, frames written from the buffer). |
| `app/folders.js` | The Open folder split button, the welcome card and folder drops. |
| `app/magpiefolder.js` | The Magpie folder chip, the reconnect sheet, step 2 of the welcome card, remembered folders. |
| `app/copypicks.js` | Copy picks (Shift+P): the dialog, copy into a folder, the .zip writer, the pick lists. |
| `app/libview.js` | The Library View (the Inspector; `field/libview.py`), step 1: the box a frame is measured on (the AF box, a multi-point frame's in-focus points, the image centre), the result of the engine's measurement (`engine.js` libview: `mw_libview` in `engine/rawframe.cpp`, the library's debug call on the RAW Box grey with the frame's shrink plan, or on the pruned grey with the frame's measured black, or on the JPEG's luma; the display grey with the Carrier Notch, pocketfft in float32) and its JSON body (`info`). Served by `/api/libview` (with the headline, `librows.js` mergedOf: `af_viewer.merged_of`), `/api/libview/atlas` and `/api/libview/img` (`app/backend.js`; the view made in a worker, kept for the last 6 views). No subject modes (no detector), no Alias Map, no Bayer Denoiser. |
| `app/lvlayers.js` | The Inspector's image layers (`field/libview.py` `_layer_src`, `atlas_layout`, `render_atlas`): the crop, grain, edges, points and the band-detail and texture block maps, in numpy's float32 order; the atlas as an RGBA PNG (its own encoder, zlib by `CompressionStream`). |
| `app/noise.js` | The Blur scale's matched noise (`field/blurscale.py` noise_model, white_noise, add_noise): the level curve and grain spectrum of a frame, numpy's float32 order where a mask depends on it, the C kernels from the engine; white noise of the frame's seed (own generator); the grain added to a swatch. |
| `app/swatch.js` | The Blur scale swatches (`field/blurscale.py`, the swatch half): the JPEG region around the AF box (`_region`), the window with the most detail (`pick_window`, float32 as numpy), the linear crop, the disc blur, the patterns and the PNG. |
| `app/blurscale.js`, `app/optics.js` | The Blur scale's numbers (`field/blurscale.py`, `af_viewer.BlurScale`: limits, the diffraction floor, the focus miss of each grade, the reference choice, the panel's JSON, the rating columns) and `field/optics.py` (sensor, pitch, circle of confusion, magnification, depth of field; also read by the Stack Map). |
| `app/cull.js` | Copy to folder (C, C C): the copy folders, the copy, the copy log and marks (`af_viewer.Cull`). |
| `app/ratings.js`, `app/ratecols.js` | Rating tools: the ratings file (`af_viewer.Ratings`) and its columns; also the CSV and IndexedDB row stores of the copy log. |
| `app/unported.js` | Greys the controls of features the browser version does not have yet, and stops their hotkeys. |
| `app/sources.js`, `app/pool.js`, `app/store.js` | Opened folders, the engine worker pool, the marks (IndexedDB or the Magpie folder; memory when IndexedDB is missing). |
| `tests/` | Checks against the native code (below), a static server and a small DevTools client. Not part of the site. |

## Checks

```sh
source <emsdk>/emsdk_env.sh
web/build.sh OUT
python web/tests/ref_engine.py FILE.CR3 ... > REF.jsonl          # the native reference (the repository's venv)
node web/tests/engine_check.mjs OUT/web/engine REF.jsonl            # the engine in Node
node web/tests/sharp_smoke.mjs OUT/web/engine                        # sharplib in the engine module: ABI 4, struct sizes
node web/tests/browser_engine_check.mjs OUT REF.jsonl TMPDIR     # the engine worker in headless Chrome
node web/tests/rows_check.mjs FOLDER.json REF.jsonl DIR            # frame rows and bursts against a native /api/folder reply
python web/tests/ref_frame.py FILE.CR3 ... > FRAME.jsonl         # the native first-pass rows (field/native built: launch.py or cmake)
node web/tests/frame_check.mjs OUT/web/engine FRAME.jsonl            # the first-pass columns in Node, identical to native (--shift: negative control; RAW half: FRAME.jsonl made with SHARP_ISA=scalar and OUT built with SHARP_WASM_SIMD=OFF; a SIMD128 build: --isa-tol 2e-4)
node web/tests/frame_check.mjs OUT/web/engine FRAME.jsonl --debug --dump WEB.jsonl  # also the RAW Box stage hashes and stage timings (dbg_*)
node web/tests/frame_check.mjs OUT/web/engine NORAW.jsonl --jbox     # the JPEG box (J5 fallback, engine.js jpegBox) of every single-box frame against ref_frame.py --noraw (SIMD128 build: --isa-tol 3e-5)
node web/tests/j5_check.mjs OUT/web/engine DIR NORAW.jsonl           # J5 end to end in Node: every RAW reading dropped (MAGPIE_TEST_NORAW), the stored rows' JPEG box columns as native's, every single-box frame scored J5
node web/tests/cut_cr3.mjs CUTDIR FILE.CR3...                         # J5 test files: copies cut 256 KiB after the full-size JPEG (crxfast and rawpy fail, the JPEG reads)
node web/tests/j5_page_check.mjs OUT TMPDIR OUT.json CUTDIR/*.CR3     # J5 through the real worker in headless Chrome (port 8103): model, level, p, why per frame, to compare with the native /api/folder
node web/tests/blocklist_check.mjs OUT LISTDIR [BASE]                # no ad or tracker block list stops a file or an /api request of the site
node web/tests/live_check.mjs URL OUT TMPDIR FILE.CR3...              # the published site: every file served, the page starts, the first pass of every frame
python web/tests/ref_rawbox.py FRAME.jsonl 30 > RAWBOX.jsonl         # the native RAW Box stages (SHARP_ISA=scalar)
node web/tests/rawbox_check.mjs RAWBOX.jsonl WEB.jsonl               # the stages bit for bit (the floor table the rb_* columns cannot see)
python web/tests/nrf_canary.py                                       # numpy still gives the Noise Range Floor draws the engine reproduces
node web/tests/browser_frame_check.mjs OUT FRAME.jsonl TMPDIR    # the same through the engine worker in headless Chrome
g++ -std=c++17 -O2 -ffp-contract=off -shared -fPIC -o LIB web/engine/score.cpp
python web/tests/score_check.py LIB FRAME.jsonl FRAME.jsonl+mut    # the score in C++ against the Python in one process: constants and U_GRID, level_of on every scoring call and 20000 generated inputs, score_frames on the rows (+mut: a mutated copy reaching J5, Empty Target, no box data, pooled noise)
python web/tests/ref_score.py [--mutate] FRAME.jsonl ROWS.jsonl > SCORE.jsonl  # the native scoring of the rows it writes
node web/tests/score_js_check.mjs OUT ROWS.jsonl SCORE.jsonl ...      # the same through score.js and the wasm module
python web/tests/ref_librows.py [--mutate] FRAME.jsonl ROWS.jsonl > LIBROWS.jsonl  # field/librows.py build of every frame (bm, bm=0, blind) on generated geometries
python web/tests/ref_librows.py --regions 20000 > REGIONS.jsonl      # librows.regions on generated boxes and geometries
node web/tests/librows_check.mjs OUT [--regions REGIONS.jsonl] ROWS.jsonl LIBROWS.jsonl ...  # the evidence replies key by key both ways (the Burst Registration reason the one named difference); the Inspector's headline (merged_of) of every frame
python web/tests/ref_focusmap.py http://127.0.0.1:PORT DIR > FOCUSMAP.jsonl  # the native /api/focusmap of every frame of DIR (a scratch viewer: --detector off, SHARP_ISA=scalar)
node web/tests/focusmap_check.mjs OUT/web/engine FOCUSMAP.jsonl DIR [--tol 2e-4] [--size N]  # the browser's replies key by key (exact on a SHARP_WASM_SIMD=OFF build; --chunk-off 16: negative control)
python web/tests/ref_focusmap.py --gen 3000 > STACKGEN.jsonl          # af_viewer.stack_of on generated bursts and maps (the Stack Map)
node web/tests/focusmap_check.mjs --gen STACKGEN.jsonl                # stackOf against it, exact
python web/tests/ref_rate.py DIR FIXTURES/folder.json REF.json            # the native ratings file of 12 ratings (af_viewer.Ratings)
node web/tests/rate_check.mjs OUT/web/engine DIR REF.json SCRATCH       # Rating tools: replies, folder reply, every column, the CSV store
python web/tests/ref_rate.py --cols > web/app/ratecols.js               # after a ratings column changes natively (rate_check fails until then)
python web/tests/ref_scale.py DIR FIXTURES/folder.json REF.json          # af_viewer.BlurScale info and record of every frame, blind and not, under five settings
python web/tests/ref_scale.py --gen GEN.json                            # 4000 generated optics rows, 3000 generated folders (choose, pin_for, the pins rule)
node web/tests/scale_check.mjs --real REF.json FIXTURES/folder.json ... # the Blur scale numbers against them, exact (panel JSON swatches aside, rating columns as text)
node web/tests/scale_check.mjs --gen GEN.json                           # every double exact (math.hypot correctly rounded)
node web/tests/scale_check.mjs --api OUT/web/engine DIR REF.json FIXTURES/folder.json  # the /api/scale routes through backend.js
python web/tests/ref_jpegrgb.py DIR REF.json [N]                       # native RGB decode of JPEG regions (SHA-1s)
node web/tests/jpegrgb_check.mjs OUT/web/engine REF.json                # the engine's decode (libjpeg-turbo in wasm): every region identical
python web/tests/ref_swatch.py --tables REF                            # srgb tables, disc kernels, star and lines, _region, pick_window, rot90 (REF.json + REF.bin)
python web/tests/ref_swatch.py DIR FIXTURES/folder.json REF [N]       # region, window, linear crop and clean swatches of N frames
node web/tests/swatch_check.mjs --tables REF                           # the tables (srgb_to_lin within 1 ulp: numpy's float32 power is not correctly rounded)
node web/tests/swatch_check.mjs --crops OUT/web/engine REF             # region and window identical, crop within 1 ulp, swatches max |d| <= 1, mean <= 0.02
node web/tests/swatch_check.mjs --api OUT/web/engine DIR REF [TABLES]  # the same through /api/scale/swatch (PNG decoded), bad requests, pattern swatches
python web/tests/ref_libview.py [--layers] ROWS.jsonl REF [N]         # field/libview.py analyse and info of N frames (box and centre, RAW and JPEG), buffer hashes, the display grey; --layers: every layer's pixels and palette, the atlas layout
node web/tests/libview_check.mjs [--tol T] OUT/web/engine REF ROWS.jsonl  # the browser's Library View against it (exact on the scalar engine; --tol for SIMD128); with --layers refs every layer pixel for pixel, the atlas layout and the atlas PNG decoded back
SHARP_ISA=scalar python web/tests/ref_heat.py ROWS.jsonl REF [N]   # field/libheat.py build of N frames: Box Edges, RAW Edge Width and RAW Noise heat (timings aside)
node web/tests/heat_check.mjs [--tol T] OUT/web/engine REF ROWS.jsonl  # the browser's heat (mw_heat + heat.js) against it, key by key
node web/tests/debugpkg_check.mjs OUT/web/engine DIR WEBDIR          # the Debug package of every frame of DIR (refusals, privacy by content) into WEBDIR
python web/tests/debugpkg_compare.py NATIVEDIR WEBDIR [--tol 1e-5 --abs 1e-9]  # against native's packages (a scratch viewer's /api/debug/package saved as NATIVEDIR/<file>.zip), every difference named
python web/tests/ref_noise.py DIR FIXTURES/folder.json REF [N]       # the native noise models (every intermediate) and noisy swatches of N frames
node web/tests/noise_check.mjs OUT/web/engine REF                     # models fed native's RGB and native's YCbCr (masks, quantiles, xs exact), noisy swatches, the generator
node web/tests/noise_check.mjs --api OUT/web/engine DIR REF FIXTURES/folder.json  # fa_sn, the backend's models and /api/scale/swatch with n= end to end
python web/tests/ref_geom.py DIR/*.CR3 > GEOM.json                   # the native sensor crop of the files (page_check --geom)
node web/tests/api_check.mjs OUT/web/engine FIXTURES DIR REF.jsonl # the backend in Node against native /api replies of DIR (the scored columns: a native viewer run with SHARP_ISA=scalar and --detector off); a frame native reads with rawpy is named as expected to differ
node web/tests/page_check.mjs OUT SHOTS TMPDIR DIR/*.CR3 [--geom GEOM.json]  # the site under /magpie/ in headless Chrome, screenshots; the evidence rows of every frame and the Info panel's cards; after a reload the folder comes from the stored rows (0 engine jobs, the same reply), Caches resets them
node web/tests/mf_check.mjs OUT TMPDIR A.CR3 B.CR3 C.CR3 D.CR3       # the Magpie folder and remembered folders (OPFS folders stand in for the dialogs)
node web/tests/copy_check.mjs OUT TMPDIR A.CR3 B.CR3 C.CR3            # Copy picks: dialog, copy, .zip, pick lists
python web/tests/ref_cull.py DIR SCRATCH REF.json                        # native Copy to folder (af_viewer.Cull) on 16 steps
node web/tests/cull_check.mjs OUT/web/engine DIR REF.json SCRATCH       # Copy to folder: replies, copy log, marks, the copies
node web/tests/zip_check.mjs TMPDIR A.CR3 B.CR3 C.CR3                 # the .zip writer against unzip (plain and ZIP64)
```

FIXTURES holds the native viewer's replies for DIR (`/api/tree`, `/api/folder`, `/api/status` and the other routes
the page calls on load, saved as `tree.json`, `folder.json`, ...), from a scratch viewer. The engine checks must report
0 mismatches: the metadata JSON equal to native, the RAW view pixels byte-identical to native
`crxfast_render` with the same parameters, the PRVW and full-size JPEG bytes equal.

## Known differences from the native viewer

- RAW view black level: the camera's tag (`ChannelBlackLevel`). The native viewer measures the dark strip
  (`rawfeat.measure_frame`), so deep shadows can differ by a level or two. The measurement moves into sharplib with
  the score chain.
- Bodies crxfast does not decode (the two-tile CRX of the EOS RP and the M6 Mark II, the EOS R100, and some early EOS R5
  files that crxfast refuses with "unsupported frame geometry"): the native viewer renders them with rawpy; the browser
  shows the camera JPEG and says why. Their metadata is read from the header alone, as `field/fastmeta.py` does, so the
  rows still match native. The older two-tile frames (EOS R, EOS RP, M6 Mark II) are not ported for now (owner,
  2026-12-19): no crxfast layout and no JPEG-box rating for them.
- An HDR PQ CR3 (HEVC previews, no JPEG): its preview and thumbnail are made from the RAW view (native decodes the
  HEVC with ffmpeg, else shows a placeholder); the frame is listed at the end of the folder as unreadable, where native
  places it in time order with its metadata.
- RAW + pass (`rawv`, the View Pass) is served as the plain RAW view; the badge still says *RAW + pass*.
- The Motion measurements (the Blur Meter) are not ported and not shown (owner, 2026-12-08: "Motion blur - let's not
  bother with porting or exposing it at all at the moment. It needs more work on a fundamental level"). The rows carry
  its columns empty, as native does with its Motion switch off (the default); the switch is hidden in Settings and
  the Motion view (D) stays off. The smear detector of the score (`box_mb`, `box_es_dirs`) is not the Blur Meter
  and is computed.
- A frame native reads with rawpy (above) has no RAW reading in the browser and stays unrated (native rates it from
  the RAW). Not ported: the subject stage (no detector), Burst Registration and Follow: Registered (native only, owner 2026-12-19; the evidence
  rows say "Burst Registration runs in the native viewer only" where native says its pass has not reached the frame;
  the Registered buttons and choice are hidden, Shift+G does nothing), the
  Alias Map and the Bayer Denoiser of the Inspector (the Bayer Denoiser not ported, owner 2026-12-19). The map numbers of the
  evidence rows come from the frame's Inspector view once it is made, else from the stored row.
  Greyed: subject selection and AutoSubject, Pan Diff, Prepare all roots, the Burst
  tracker switches (and K), the neural networks settings, Camera AF ring, Occluder Rejection. Other routes not ported answer 404.
- Session log: kept in this browser (IndexedDB), not in a state folder; a session is a page load and its name carries a
  random id where native has the process id; no trace mode (MAGPIE_TRACE). The log page has Export.
- Settings, Performance: Analysis workers sets the size of the engine pool (1 to the CPU count, kept in this browser's
  storage, not the state folder its tip names); Auto workers and Find best worker count are hidden. Its memory figure
  is the largest WebAssembly memory one worker reported, "?" before the first frame.
- Focus map (G): the chunk measures are native's (a 45 MP frame takes about 0.5 to 1.3 s on the page, shared over the
  engine workers; native about 0.3 s on 8 threads), but the reply's `reason` names the WebAssembly library, and
  `decode_ms` is 0 with the decode counted in `measure_ms` (the bands decode their own rows). No subject boxes (no
  detector), so the subject shares of the summary are absent, as native with the detector off.
- Caches (Settings): Focus results are the rows kept in this browser (native: cache.json in the state folder);
  Previews are the image caches in memory. The page's own texts of the section (Reset all mentions subject tracks and
  calibrations) are the native ones.
- Marks are kept in this browser's IndexedDB by folder path (`/<folder name>/...`), keyed by file name with the file's
  size and date: a mark comes back only on a file with the same name, size and date, so another card with the same
  file names does not inherit it. They are not in the native viewer's state; the Magpie folder's `web-marks.json` is its own file, beside (never
  instead of) a native `marks.json`, because the browser's folder paths are not the native ones.
- Copy to folder (C, C C; `app/cull.js`; owner, 2026-12-19: a granted folder on Chromium, a download elsewhere): the
  native dialog, with folders granted through the browser's folder dialog (Browse, B) and kept in this browser, newest
  first, at most 20; a folder's path is its name. A copy never overwrites: a file of that name and size is "already
  there", a different one gives the native question to copy as `NAME (1).CR3`. The copy log has the native
  culls.csv columns (`web-culls.csv` in the Magpie folder, else IndexedDB) and gives the copy marks. Differences: the
  same file is the same name and size (a browser cannot set a copy's date); a new folder typed in the dialog is made
  inside the selected folder (native: next to it), any other place comes from Browse; no free-space check; a file that
  appears during the copy is replaced (no exclusive create). Without folder access (Firefox, Safari) C and the Copy
  buttons download the frame's file.
- Rating tools (`app/ratings.js`; owner, 2026-12-19: a CSV in the Magpie folder in the native layout): the ratings go
  to `web-ratings.csv` in the Magpie folder when one is chosen, else to this browser's IndexedDB; they move with the
  marks when the Magpie folder changes (the last rating of each file). The file has the 91 columns of the native
  ratings file in their order (`app/ratecols.js`, written by `tests/ref_rate.py --cols`), one row appended per rating,
  the last row of a path wins. Differences: the path column holds the folder as the page names it
  (`/<folder name>/.../<file>`), so a native viewer does not match these rows to its files; a row counts only on a file
  of the same size and date (native's rule for rows that record them); the Subject-mode columns stay empty (not
  ported); a whole number from the page's JSON is written 1 where native writes
  1.0. The switch is kept in this browser's storage, not config.json.
- Blur scale (R, Shift+R; `app/blurscale.js`, `app/optics.js`): stage A, the numbers. The panel's JSON
  (`/api/scale`), its settings (`/api/scale/config`) and your reference per burst (`/api/scale/ref`) answer as native,
  kept in this browser's storage instead of config.json, and every rating row carries the Blur scale columns (bs_*,
  miss_*: `SCALE.record`, written before the row is added, as native). Stage B1, the clean swatches
  (`app/swatch.js`, `/api/scale/swatch`): the reference crop at 100 % around the AF box (the engine decodes the JPEG
  region with libjpeg-turbo, `engine.js` `jpegRgb`, worker op `region`; the window, chosen in float32 as numpy does, is
  the same one), the disc blur in linear light (a direct convolution in the page instead of numpy's FFT: within 1 of
  255) and the patterns (star and lines pixel for pixel; texture and small print drawn alike: numpy's generator and
  Pillow's font are not reproduced; small print needs a canvas). Stage B2, the matched noise (`app/noise.js`, worker
  op `noise`): the noise model of the frame on screen (512 px region around its AF box, the image centre without one)
  with numpy's float32 order where a mask depends on it and field/native's local range and Gaussian (focuskern.c in
  the engine), so its level curve and grain spectrum are native's; the grain added to the swatches has native's
  spectrum and level, but its random numbers come from this port's generator (seeded from the frame's signature as
  native), so the grain pattern itself differs; a two-tile frame (unrated here) has no fa_sn, so its level comes from
  the region's own estimate, as native for a frame without one; for an HDR PQ frame (no JPEG) the swatches are clean (no full-size image: the preview is not at 100 % and its grain is not the frame's; native
  measures the preview; eagle, 2026-12-19); when tiles tie at the flatness cut, this port picks them in a stable order
  where numpy's sort may not. Differences: no subject reference
  (no tracker), no `blur_limits` override (config.json only natively, no control), the pixel pitch from the row's
  sensor diagonal only (native reads the same tags again when the row has none, which finds none either). A
  reference chosen among the two-tile frames (EOS R, RP, M6 Mark II) differs: the browser leaves them unrated.
- Metadata uses the partial reader (there is no ExifTool in a browser): a value missing from crxfast's tables is
  ExifTool's `Unknown (N)` text instead of ExifTool's answer.
