# Magpie viewer: native app and browser version, feature by feature

Kept current with every browser change (`.claude/skills/magpie-change/SKILL.md`, section 5). The native app is
`af_viewer.py` with `viewer/index.html`; the browser version is `web/` (the same page, its `/api` answered in
the browser). How each part is checked: `web/README.md`, Checks. Features follow `docs/viewer/USER-GUIDE.md` and
`docs/viewer/KEYS.md`.

Browser status:

- **Same**: works as native; a named check compares it with native.
- **Works**: works; the difference from native is named in the notes.
- **Greyed**: not ported yet; the control is greyed and its tip or a toast says so (`web/app/unported.js`).
- **Hidden**: left out by the owner; not shown.
- **Stub**: the route answers a constant, so the feature is absent with no note. Each one needs a decision.
- **N/A**: has no meaning in a browser.
- **Not checked**: no check or QA run has looked at it yet.

Owner scope (2026-12-08 and 2026-12-19): not ported are the Motion measurements (the Blur Meter, the Motion view),
Pan Diff, Pair and Anchor Rating, the subject detector (with AutoSubject and the detector settings) and the older
two-tile CRX frames (EOS R, EOS RP, M6 Mark II: "Older style dual pane frames like EOS R - do not port for now").

Last full check: 2026-12-19, main 467e7f3 (scalar build): api_check on five folders (840 frames) and frame_check on 381
frames, all identical to native; QA of every control and key by woodpecker-8 on 7d224a9, its greying fixes re-checked on
the branch ("QA" in the notes below).

## Reading the files

| Feature | Native | Browser | Status | Notes and evidence |
|---|---|---|---|---|
| CR3 metadata, AF data, maker notes | `field/fastmeta.py`, crxfast | crxfast in WebAssembly | Same | engine_check; api_check: the folder rows of five folders equal native |
| First-pass analysis (box features, RAW step, RAW Box) | worker pool, sharplib | engine workers, sharplib in WebAssembly | Same | frame_check: 381 frames identical (scalar build bit for bit; SIMD128 build within 2e-4) |
| Fusion Score, level, rank, burst best | `field/score_target.py` | `web/engine/score.cpp` (`scorewasm.js`) | Same | score_check, score_js_check 761/761; api_check compares every scored column |
| Burst grouping and burst analysis | `field/burst.py` | `web/app/bursts.js`, `burstcols.js` | Same | api_check: 47 frame columns and 18 burst keys |
| Pre-capture | `field/precap.py` | `web/app/precap.js` | Same | api_check (221 pre-capture frames on f300) |
| Two-tile CRX bodies (EOS R, EOS RP, M6 Mark II), R100, early R5 files crxfast refuses | rawpy | camera JPEG, unrated | Hidden | Owner, 2026-12-19. api_check names them (7 on the bodies folder) |
| JPEG box of a frame with no RAW Box (J5) | `boxbackend.finish_box`, `cpp_box_measure` | frame.cpp `mw_jpeg_box`, engine.js jpegBox and finishBox (the gate, shared by worker.js and the Node stand-in), backend.js; the Inspector's stored block (libview.js) | Same, with named differences | 2026-12-19: a single-box frame whose RAW half gave no RAW Box measures its JPEG box after it (native's LazyBox) and is scored by J5 (score.cpp, already ported). A frame native reads with rawpy ('not ported': two-tile EOS R, crxfast cannot open it) stays unrated: native has its RAW Box there. Checks on the five test folders (840 frames, 774 single-box): frame_check --jbox against `ref_frame.py --noraw` (native's first pass with the RAW step left out, so every single-box frame measures its JPEG box): every lib_* and fa_* column identical on the scalar engine; on the SIMD128 engine the band-detail readings (hf_n, hp_n, hf_snr, hp_snr, tx, p_tex) of 19 frames differ by up to 4e-6 absolute (5e-4 relative on values near 0), the edge and Box Edges columns the score reads stay identical (p_tex enters only a frame with no qualifying tile; none of the 19); negative control (--shift) fails every file. score_check on the same rows: 840/840 rows same (771 J5). api_check on the five folders: all pass (no J5 level where native has a RAW Box). j5_check (Node, every RAW reading dropped): 14/14 frames' stored columns as native's, all J5. Debug package compare: 11/11 still agree. Reach: the browser lists CR3 files only (native also scores camera .JPG files with J5; a JPEG taken out of a CR3 has no maker notes, so no AF box and no rating in either viewer) and two-tile frames stay out, so J5 runs on a CR3 whose RAW decode fails. 2026-12-20, CR3 copies cut short after their full-size JPEG (web/tests/cut_cr3.mjs; owner: "You can make yourself some truncated CR3-s"): crxfast's "short read" is now a failed decode, not a 'not ported' file (rawpy fails on it too), and j5_page_check (the real worker in Chrome) gives level and p equal to the native viewer's /api/folder on 7 of 7 (6 J5 frames of three bodies, one no-target frame); the why ends "(the file is cut short)" where native's names LibRaw's IOError. Named: a box the library refuses (under 32 px) is an error row in both, native's text is "KeyError: 'hf_snr'" (a native bug: `cppmodel.row_features({})` raises; docs/STATUS.md says J5 scores such a frame), the browser's names the small box. The Inspector's stored block of a J5 row (box_p and box_level as `cppmodel.lib_level`; no detector_changed, the browser's stored rows keep no first-pass level) is reached only when the RAW view decodes, so not on a real J5 frame, in either viewer |
| HDR PQ CR3 (HEVC previews) | ffmpeg | preview made from the RAW view | Works | Listed at the end of the folder as unreadable |
| Burst Registration (Green Detail, Burst Octaves advisories) | `field/regdetail.py` | not run | N/A | Native only (owner, 2026-12-19: "keep it native only ... Those measurements are for library adjustments for the most part anyway"). The evidence rows say "Burst Registration runs in the native viewer only" |
| Subject stage (detector, masks) | YOLO, `field/subject*.py` | none | Hidden | Owner, 2026-12-08 |
| Motion measurements (Blur Meter) | `field/blurmeter` path | none | Hidden | The smear detector of the score (box_mb, box_es_dirs) is computed; its Info row's tip loses the sentence naming the Blur Meter switch (unported.js) |

## Folders and roots

| Feature | Native | Browser | Status | Notes and evidence |
|---|---|---|---|---|
| Open folder | *Open folder…*, server dialog (`/api/root/pick`) | Upload, folder access (Chromium), folder drop | Works | page_check (opening probes); the real dialogs are not reachable headless |
| Explorer tree, Find folder, Refresh | `/api/tree` | `/api/tree` of the opened folders | Works | api_check: tree row; QA: Find filters, Refresh 200. Tree arrow keys not checked |
| Recent folders (list, ×, Undo) | `/api/root/recent/*` | remembered folders (`magpiefolder.js`) instead; the tree's recent list is empty | Stub | mf_check covers remembered folders; the tree's × not checked |
| Magpie folder (marks and settings on disk) | the state folder | the Magpie folder chip, reconnect sheet | Works | mf_check |
| Prepare all roots | `/api/root/prepare` | `backend.js` prepareRoots | Ported, analysis only | Every folder with CR3 files under the open folders is analysed in turn (rows kept in this browser, so the folders open at once later); no preview store (thumbnails and previews stay in memory). Chrome check: two folders of 7 frames, 2/2 folders and 14 frames done |
| Stored first-pass rows (a folder opened again is not analysed again) | `cache.json` | IndexedDB per build | Works | page_check: 0 engine jobs after a reload |
| LAN access | `--host` | none | N/A | A static site |

## Library

| Feature | Native | Browser | Status | Notes and evidence |
|---|---|---|---|---|
| Stacks and Grid (J), burst headers, sticky headers | page | page | Works | QA: J and the buttons flip; burst-header click not checked |
| Thumbnails, previews, full-size JPEG | `/api/thumb`, `/api/prvw`, `/api/full` | engine worker | Same | engine_check: JPEG bytes equal native |
| Folder loader bar and progress | `/api/status` | `/api/status` | Works | api_check: the first folder reply while running |
| Show filter (best, top 3, Picked, Rejected, Unmarked) | page | page | Works | QA: all six options |
| Filter panel, EXIF filters | page | page | Works | QA: opens and closes; the level counts once read differently between two probes (not reproduced) |
| Best of burst (B, Shift+B), PgUp, PgDn, Home, End | page | page | Works | QA: PgUp, PgDn, Home, End in the Image view; B and Shift+B not confirmed |
| Hidden scores (h) | page | page | Works | QA |
| Burst preview strip, click to open | page | page | Works | QA (woodpecker-8, 2026-12-19): a click opens the frame and stays in the Image view |

## Image view

| Feature | Native | Browser | Status | Notes and evidence |
|---|---|---|---|---|
| Frame stepping, Enter, Esc | page | page | Works | QA: arrows, Space, Backspace; Esc closes layers first |
| Zoom (Z, X, wheel, click), pan, saved zoom, navigator (Shift+I) | page | page | Works | QA: Z, X, Shift+I; wheel and pan not checked |
| Follow (L): AF box | page | page | Works | QA: L, with a reason toast when the burst has no subject |
| Follow (L): Subject | subject stage | none | Hidden | No detector |
| Follow: Registered (Shift+G) | `/api/lineup` | none | Hidden | Native only with Burst Registration (owner, 2026-12-19): the two buttons and the Registered choice of Follow target are hidden, Shift+G does nothing, its help row is removed |
| Compare (Q, Shift+Q, Shift+Z, [ ]) | page | page | Works | QA: on and off, Linked, the three resets, [ ] |
| Full screen (F) | page | page | Works | QA |
| Display exposure ([ ] - + \\ 0) | page | page | Works | QA: \\ resets |
| RAW view (Shift+S) | `crxfast_render` | crxfast in WebAssembly | Works | engine_check: pixels byte-identical to native. Black level from the camera tag (native measures the dark strip); *RAW + pass* is served as the plain RAW view |
| AF box overlay (A), Labels | page | page | Works | QA |
| Subject display (S) | subject stage | none | Hidden | |
| EXIF readout (E), its editor (Shift+E) | `/api/exif` | `/api/exif` | Works | QA: E cycles, Shift+E and Options, Edit EXIF rows open the editor |
| Filmstrip (W), focus levels bar | page | page | Works | The motion cell of the bars is hidden (owner) |
| Focus distance trace | page | page | Works | QA: Options > Focus distance draws and clears the per-burst traces with their hover ranges; only the dashed (tag, not lag-corrected) kind was in the folder. The user guide places the button at the right of the strip; it is in Options |
| Camera AF ring (experimental) | `/api/afring` | none | Greyed | QA found a 404 toast; the button and its Settings switch are greyed since 2026-12-19 |
| Tools bar (Y) | page | page | Works | QA: hidden, compact, extended; every button |
| Rating mode (M) | page | page | Works | QA. Without a subject every mode rates the AF box |

## Info panel

| Feature | Native | Browser | Status | Notes and evidence |
|---|---|---|---|---|
| Info panel (I): hidden, compact, extended; sections; Edit rows | page | page | Works | page_check; QA: the cycle and the sections. Section collapse and Edit rows in the panel not checked |
| Evidence rows and cards | `/api/libview/rows` | `web/app/librows.js` | Same | librows_check 2283/2283 key by key, generated readings 9000/9000 (the Edge crispness card's `edge` too, since 2026-12-19; the card itself is hidden since 2026-12-20, owner). The map numbers come from the frame's Inspector view once it is made (as native), else from the stored row. Differences: the Burst Registration reason; the Alias Map row (greyed, with the reason that it is not in the browser version yet); the motion entry of the Library numbers (the Inspector's Algorithms footer; since 2026-12-19: the smear detector's verdict with the Motion switch on or off, worded without the Blur Meter, which the browser does not have; librows_check maps native's text with the switch off, and fails all 900 f300 replies with the old wording) |
| Heat of the algorithm rows and of the Box Edges card (Box Edges tiles, RAW Edge Width dots, RAW Noise blocks) | `/api/libview/heat` | `web/app/heat.js`, `rawframe.cpp` mw_heat, worker.js heat | Same | `field/libheat.py`: the library's heat exports (sharp_heatbox_edge_map, sharp_heatbox_noise_map, sharp_raw_mosaic_heat_edge) on the pixels of the scored reading, shaped and rounded as libheat. heat_check 234/234 replies key by key against native on 80 frames of the mixed and f300 sets (each frame's scored row merged in as the native route does: 65 Edge Width maps), the scalar and the SIMD128 engine alike (maps and reasons); page_check on 14 R52 frames draws the three rows' heat in the Inspector, the card's tile heat, and Edge Width dots on all 14 frames through the route. Differences: Green Detail answers that the frame is not registered (no Burst Registration in the browser), Burst Octaves its outline; frames native decodes with rawpy (a CRX layout crxfast does not decode) have no heat; no Subject target |

## Analysis views

| Feature | Native | Browser | Status | Notes and evidence |
|---|---|---|---|---|
| Inspector (V, Up/Down, Shift+V) and its maps | `/api/libview`, `/api/libview/img`, `/api/libview/atlas` | `web/app/libview.js`, `web/app/lvlayers.js`, worker.js libview, backend.js | Same, with named differences | Step 1 (2026-12-19): the engine runs `field/libview.py` analyse (`mw_libview`: the library's debug call on the RAW Box grey with the frame's shrink plan, on the pruned grey with the frame's measured black for the image centre and multi-point frames, or on the JPEG's luma; the display grey with the Carrier Notch) and `libview.js` builds `info`. libview_check on 560 views of the mixed and f300 sets (box or reason and image centre, RAW and JPEG): with the scalar engine `info` (and blind) key by key, every debug buffer by SHA-1 and the region identical to native's scalar path; the display grey within 1 grey level on 0.003 % of the pixels; one edge map moved 14 tied pixels (unstable std::sort in the library's debug marks; totals equal). SIMD128 engine (the site's): numbers within 1e-5 relative (`--tol 1e-5`; worst 9.5e-6 on 176 views) or, for 147 numbers, one unit of info()'s own rounding (a noise sigma 0.944 / 0.943), texts, levels and counts exact; every layer identical (a layer difference fails under `--tol` too); the display grey within 1 grey level on at most 0.01 % of the pixels (the gate; 0.002 % seen). Step 2 (web-lv-2, 2026-12-19): the layers (`lvlayers.js`), the atlas PNG, the three routes, the headline (`librows.js` mergedOf) and the page: libview_check `--layers` on 176 views, 1,360 layers pixel for pixel and palette identical (both engines; the RAW crop within the display-grey difference above; one tex2 block one palette step apart where its ramp position lies 2 float32 ulps above a step's half: numpy's SIMD float32 log against a correctly rounded one), atlas layouts identical, atlas PNGs decode back to their pixels; the headline 460/460 key by key (librows_check, with 28 J5 frames), u_one aside (the pre-v3 blur, overridden by level v3; needs stage B; not shown; the Debug package port must write it as null with a reason). The Display maps rows of the Info panel and the Inspector read the frame's view first, as native's map_numbers (edges, grain, band and texture filled once the Inspector has opened the frame). Differences: no subject or AF+Subject mode (no detector: unavailable, as native without a subject reading); the Alias Map chip greyed (its row says the Alias Map is not in the browser version yet); the two-tile CRX frames (not ported) have no RAW view (unavailable with the headline, as native's refused RAW decode); a 1024 px centre view takes about 1.1 to 1.7 s (the detail maps in JS) |
| Bayer Denoiser panel (experimental, in the Inspector) | `/api/libview` | none | Greyed | The Inspector is ported; this panel is a later step (sharplib's denoiser in the engine, `field/denoise.py`) |
| Focus map (G) | `/api/focusmap` | `/api/focusmap` (sharp_measure per chunk in WebAssembly) | Same | focusmap_check: 104/104 frames of eight bodies, 18288 chunks exact (scalar), SIMD within 2e-4; page_check; QA (woodpecker-8, 2026-12-19): G, G again, h, stepping 20 frames, alignment at fit and 100 %; its one "AF chunk –" was R52_0136, whose AF chunk has no p natively too. About 0.5 to 1.3 s a 45 MP frame on the page |
| Stack Map (Focus map of a frame with no AF box, in a focus stack) | `/api/focusmap` `stack` | the same, from the burst's maps | Works | focusmap_check --gen: 3000/3000 generated stacks against `af_viewer.stack_of`. No real stack frame checked (the recorded folders have none) and not seen on the page |
| Blur-scale panel (R, Shift+R) and Reference noise | `/api/scale*` | `web/app/blurscale.js`: the numbers (stage A); `web/app/swatch.js`: clean swatches (stage B1); `web/app/noise.js`: the matched noise (stage B2) | Works | Stage A (web-scale-1, 2026-12-19): `/api/scale` JSON (swatch URLs aside), `/api/scale/config`, `/api/scale/ref` and the rating columns. scale_check: five folders x five settings, blind and not (1680 frame views per setting, 8400 in all: panel JSON and rating columns exact), 4000 generated optics rows (every double exact), 3000 generated folders (reference choice, pins); --api on diag and bodies (on bodies the references among the 7 two-tile frames differ, as those are unrated). Pitch seen on R5 Mark II 4.401 um, R6 6.559, R8 5.999 at full frame and in 1.6x crop mode; a 1:1 or 4:3 file is not checked (none in the test folders). Absent: subject reference (no tracker), the blur_limits override. Stage B1 (web-swatch-1): `/api/scale/swatch` with clean swatches; libjpeg-turbo 3.2.1 in the engine for the RGB decode. jpegrgb_check: 1470 regions of 120 frames identical to native; swatch_check: region and window identical on 80 frames x 3 sizes (44 rotated 90/270; 180 at function level), 3000 generated regions and 400 generated windows identical, 2240 swatches within max 1 and worst mean 0.0003 of 255 (direct and through the route), star and lines identical, 20 bad requests as native; negative controls fail (no 4/3, 4x4 coverage, centring off by one, half-up box rounding, float64 window sums). Texture and small print alike only. Stage B2 (web-swatch-2): the matched noise; field/native's local range and Gaussian (focuskern.c) in the engine. noise_check (scalar and SIMD engines): 54 frames of diag and bodies (26 rotated 90/270, 6 without an AF box: the image centre), fed native's RGB and native's YCbCr: YCbCr, kernels, block values, quantiles, masks, own, the level curve and the picked tiles identical, sig, c and grain spectrum within 4.4e-14 relative; 1056 noisy swatches with native's white noise within max 1 and worst mean 0.0003 of 255 (native's models and this port's); 48 generated regions (flat, clipped and too small: no model as native; fewer than 4 flat tiles: the white spectrum; one luma bin: the level 128 fallback; quantised values: equal tile ranges at the cut, where numpy's argsort is not stable (CPU-dependent) and this port's is: the picks differ only in tiles at the cut value, in number not at all, and with native's tiles fed in the spectrum agrees to 1.7e-14; none such on the real frames); --api: fa_sn as native on 53 of 54 (the EOS R frame is unrated here, so its model takes the own estimate, as native without fa_sn), the backend's models as native, and 480 route swatches with n= identical to this port's add_noise fed native's crops and models with the frame's own white noise (the route's pixels against native's cannot match: other random numbers); generator: 5 seeds within the rule-5 statistics and the channel-pair correlations (|r| < 0.01); negative controls fail (FMA YCbCr, column-order block means, float64 median, no reference subtraction, no rotation of the spectrum, filter off by one, no level curve, quantile lower), a pick count off by one fails too; a float64 quantile lerp was an ineffective mutation (the same values). Differences: the EOS R and other two-tile frames (unrated here) take the own noise estimate; an HDR PQ frame (no full-size JPEG) gets clean swatches (native matches the noise of its preview; eagle: not the frame's grain at 100 %), and the panel says so under the reference. The larger problem is the scale, in both engines: the 1.5 / 3 / 6 px limits are px at 100 % of a full-size image, while a PQ frame is shown and cropped from its preview (about 5 sensor px per "1.5 px" on a 45 MP body); HDR PQ frames are not a supported case (owner, 2026-12-19: no plans to support them), so the panel stays as it is, with the note. The white noise is this port's own generator (seeded from the frame's signature as native), so the grain pattern differs from native's; its spectrum and level are native's. Grain cost on the page thread (Node): about 20-35 ms per 96 px swatch, 150-175 ms per 256 px swatch |
| Motion view (D), Motion switch | `/api/blurmeter`, `/api/blur`, `/api/motion` | none | Hidden | Owner, 2026-12-08 |
| Pan Diff overlay (N, Shift+N, Shift+M), User Anchors | `/api/motion/anchor` | none | Hidden | Owner |

## Subject and tracking

| Feature | Native | Browser | Status | Notes and evidence |
|---|---|---|---|---|
| Select subject (T), clear (Shift+T) | `/api/subject`, `/api/track`, `/api/trackcands` | none | Greyed | No detector; a user-drawn box would need none (not planned yet). The Clear subject button was not greyed until 2026-12-19 |
| AutoSubject | `/api/autoseed*` | none | Greyed | |
| Burst tracker (K) and its switches | `/api/track` | none | Greyed | |
| Occluder Rejection (experimental) | `/api/occluder` | none | Greyed | Subject mode only. QA found a 404 toast; greyed since 2026-12-19 |

## Culling, marks, copying

| Feature | Native | Browser | Status | Notes and evidence |
|---|---|---|---|---|
| Pick (P), Reject (Shift+X), Hero (Shift+H), Auto-advance | `/api/marks` | IndexedDB or the Magpie folder | Same | api_check: the marks rules of `af_viewer.post_marks`; QA: keys and dock buttons |
| Dock (Shift+D) | page | page | Works | QA |
| Copy picks (Shift+P) | `/api/cull/batch` | `web/app/copypicks.js`: copy into a folder or a .zip | Works | copy_check, zip_check |
| Copy to folder (C, C C) | `/api/cull`, `/api/cull/pick`, `/api/cull/folders`, `/api/cull/forget`, `/api/culls` | `web/app/cull.js` | Works | Chromium: granted folders; elsewhere C downloads the frame (owner, 2026-12-19). cull_check: 16 steps as native af_viewer.Cull (replies, copy log, marks), copies byte for byte; page_check: C, B, C C, marks. Same file = same name and size; a typed new folder is made inside the selected one; no free-space check |
| Copy log (the copy list) | `/api/culls` | empty | Stub | |

## Rating

| Feature | Native | Browser | Status | Notes and evidence |
|---|---|---|---|---|
| Rating tools (keys 1-7, Delete, Shift+click in-focus mark) | `/api/rate`, `/api/ratings`, `/api/ratetools` | `web/app/ratings.js` | Works | `web-ratings.csv` in the Magpie folder (native columns), else IndexedDB (owner, 2026-12-19). rate_check: 12 ratings on each of five folders, replies and every column as native ref_rate.py; page_check: switch, 1, Delete, reload, Magpie folder move. Path column is the page's folder path. Since 2026-12-19 (web-scale-1) the Blur scale columns are filled as native: rate_check compares them as exact text on diag, bodies and card2; page_check reads them from the stored row |
| Pair Rating, Anchor Rating | `/api/pair/*`, `anchor.html` | none | Hidden | Native only (owner). QA: its Settings button opened a 404 page in the viewer tab; hidden since 2026-12-19 |

## Settings and the rest

| Feature | Native | Browser | Status | Notes and evidence |
|---|---|---|---|---|
| Settings page (O), sections, overlay styles, Info panel, focus levels | page, `config.json` | page, browser storage | Works | QA: every row but AF box opacity, Reset order and Thumbnail size. Themes reload the page, as native; an uploaded folder is then not reopened. Follow target Subject and Registered do nothing in Settings without a note (the key and the button say why) |
| Caches panel and resets | `/api/caches` | Focus results (stored rows), Previews | Works | page_check: the reset shows 0, then the new count |
| Neural networks and detector settings | `/api/nn`, `/api/engine` | none | Greyed | |
| Performance: Analysis workers | `/api/workers` | the engine pool's size (`pool.js` resize), 1 to the CPU count, kept in this browser | Works | api_check: a new count applies, it stops at the CPU count. Auto workers and Find best worker count are hidden (owner, 2026-12-19: the count only). The row's memory figure is the largest WebAssembly memory a worker reported ("?" before the first frame) |
| Help table (?) | page | page | Works | QA. Rows of greyed features say "not available in the browser yet" |
| Session log | `/api/sessionlog`, `/api/sessionlogs`, `log.html` | `sessionlog.js` (IndexedDB, the newest 30 sessions), the log page with Export (`logboot.js`) | Works | page_check: the page's records and the backend's startup reach the log, the log page shows the session, Export is there. QA (woodpecker-8, main 4ffe143): Open page in a new tab under the site path, the filters, auto-refresh follows the viewer, Export gives one JSON record a line (20 of 20), a reload starts a second session and the first stays readable; a new session showed in the open log tab's list only after that tab was reloaded (not reproduced yet). A session is one page load; the id in its name is random (native: the process id). Failed or slow /api requests are logged as native logs them; no trace mode |
| Debug package | `/api/debug/package` | `web/app/debugpkg.js`, backend.js, rawframe.cpp `mw_target_crop`, worker.js tcrop and dpreview, `web/buildinfo.mjs` | Same, with named differences | 2026-12-19: `field/debugpack.py` (format magpie-debug/1, the same members and keys) with `debug_gather`'s readings taken from the browser's own routes (rows, the five heat rows). debugpkg_compare on 11 frames of the mixed and f300 sets against native's packages from a scratch viewer: 11/11 agree on both engines (scalar at 1e-9 relative, SIMD128 at 1e-5 relative or 1e-9 absolute), every difference named; target.json key by key, the CR3 by SHA-256, both target crops (16-bit linear luma and the 8-bit Scoring Tone) pixel for pixel on 8 frames, the manifest's version constants of every module native lists. All 11 browser packages replay with tools/debug_replay.py: the same mismatches as native's packages less native's Noise Ceiling one (below), except on the SIMD128 engine for one frame, where two readings within the SIMD tolerance exceed the replay's own (rb_ob_q25, 1.5e-6 relative, and fa_p, an Absolute Focus probability of 6.65e-5, 7.6e-10 apart: the reason for the compare's 1e-9 absolute floor), and the two-tile frame, which has no RAW readings to replay against. The preview of portrait frames (Rotate 90 CW and Rotate 270 CW) is upright, the target where native draws it (viewed side by side). No serial, owner or GPS value in any member but the CR3 (checked by content). Differences: every member stored (native deflates the text); the package name hashes JavaScript's number text, so it is not native's for the same frame; the versions and commits come from the build (`web/buildinfo.mjs`, Python for the computed constants) and the manifest carries `producer`; no session log or preview in Node (Chrome makes both: page_check); the preview drawn by Chrome's canvas (the strokes a pixel off PIL's); u_one null (the pre-v3 blur needs stage B) with a gap; no config.json (the page keeps its settings); Burst Registration, the Blur Meter line and the Alias Map row as elsewhere; the two-tile CRX frames get a package with no RAW readings and no crops. Native's own Noise Ceiling reading `sn_ref` is always null (it reads the stored row's empty placeholder first); the browser's reads the frame row |
