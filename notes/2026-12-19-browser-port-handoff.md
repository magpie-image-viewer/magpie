# Browser port: handoff, 2026-12-19

State of main: 287f18b plus the branches below. Port state and the owner's decisions of 2026-12-19:
`notes/2026-12-18-browser-port-state.md`; feature by feature: `web/FEATURES.md`.

## Branches in flight

- `web-small-1` (5503699, worktree .claude/worktrees/web-small-1): Burst Registration native only (Follow: Registered
  hidden, Shift+G swallowed, help row removed, librows reason "runs in the native viewer only"); Analysis workers sets
  the engine pool (pool.js resize, POST /api/workers, localStorage); page_check stops when its port is taken. api_check
  diag and page_check pass. Waiting on woodpecker-8's QA (brief: hidden controls, slider, plus the burst preview strip
  and the focus distance trace that nobody had checked). Merge after its PASS. Eagle left two untracked files in that
  worktree (notes/eagle/2026-12-19-sublimit-spread.md, notes/eagle/proto/2026-12-19-sublimit-run.py): eagle's, for
  the tie-scoring job; move them to the main checkout before removing the worktree.
- `web-ulim-1` (worktree .claude/worktrees/web-ulim-1): owner item 7 part 1, display only. An unrated frame's
  blur.u_lim was merged.u_limit (max(D_PIX, airy), no KD_LIM); now level v3's limit (levelv3.limit) in field/merged.py
  burst_explain and web/app/librows.js. The page shows no blur line for an unrated frame (fin(u_abs) is false), so the
  value shows only in the reply (Info panel rows reply, debug package). Checks: magpie-data/browser-port/ulim.sh
  (ref_librows on mixed, f300, edge, their --mutate, --gen 3000; librows_check), all pass; negative control below.

- `web-slog-1` (111ec81, worktree .claude/worktrees/web-slog-1, on top of web-small-1): the Session log in IndexedDB
  (sessionlog.js), the log page (viewer/log.html + logboot.js, its own tab) with Export; page_check passes (6-log
  screenshot checked). Needs woodpecker (Settings > Session log > Open page in a new tab, Export downloads a .jsonl,
  Auto-refresh follows the viewer). Merge after web-small-1.

## Owner item 7 part 2: the Edge crispness card (design with eagle)

Sent to eagle-ties as its second job (2026-12-19): the card's quantity, bands and wording. Box Edges alone has
sd_u ~1.1 log2 px (b 0.296, sg 0.32), wider than the level bands, so banding its own blur estimate would show noise.

The card (viewer/index.html EV_CARDS 'edge') bands the z of the afbox row of /api/libview/rows, and that z is the
merged-era MAIN standardised reading of fa_p and fa_tile75 (librows._term_row over merged.explain terms), not what
level v3 reads: a frame at S 100 can read "average crispness" (eagle, review of web-evidence-5).

First idea (superseded by eagle's design, kept for the record):
- Level v3's Box Edges reading is fa_tile75 on its line BE (levelv3.BE / BE_ONE). Its own blur estimate m_be (log2
  sensor px, equal-disc diameter) is the u that maximises _line_ll(be, x, ln, f, 'be', U_GRID); censored at the top
  (x >= hi) it reads at or past the grid end (soft).
- e_be = m_be - u_lim (log2 px), banded with the level cuts: <= log2(100/74) = 0.434 strong (the reading alone would
  rate Sharp), <= log2(100/45) = 1.152 good, <= log2(100/28) = 1.837 neutral, else weak.
- Put it on the afbox row as a new key (for example band and e_be), computed in field/librows.py from levelv3 (a
  helper in levelv3, e.g. be_own(f) -> m_be), mirrored in score.cpp (a new export or a field of mw_breakdown) and
  librows.js; the page's card uses row.band when present, else z (native page change: woodpecker check).
- Checks: score_check.py (the helper against Python on the rows and generated inputs), librows_check (rows, mutate,
  gen), page_check; a count of frames at S 100 whose card moves from neutral/weak to strong/good, with one example.

## Done after this note was first written

- Merged on main: web-small-1, web-ulim-1, web-slog-1 (woodpecker QA PASS), web-card-1 (95d79e5: eagle PASS, woodpecker
  PASS on the 13 sharp frames of wp-cache4/root; cards show only for sharp / likely / unsure / wrongpart, as before).
- eagle-ties: the tie test stopped (16 tied owner pairs < 20); owner: "Nah, keep them" (no blind session, ties stay).

## Open from QA (not investigated)

- R52_0136 (wp-cache4/root, browser site-card): the Rating line says "Unsure" while /api/libview/rows gives level
  verysoft (woodpecker-8, 2026-12-19). Check the same frame natively before calling it a browser difference.

## Rating tools: facts (code-io read of af_viewer.py, 2026-12-19) and the plan

Native (af_viewer.py):
- class Ratings :601: append-only CSV, the last row per full path wins; a clear appends a row with grade, tags,
  focus and rating empty. Header written when the file is new; new columns extend the header once (tmp + replace).
- RATE_COLS (91 columns, af_viewer.RATE_COLS): t, path, dir, file, rating, shown, band, fa_* snapshot columns,
  iso, box_kind, af_boxes, es, es_rel, verdict, burst, model, subj_box, fa_s_* ..., box_backend, scale, bs_* and
  miss_* (blurscale.RATING_COLS), grade, tags, focus_x, focus_y, mode, source, band_box.yolo ... p_mix.yolo,
  fa_sm_* ..., rmode, size, mtime. Ratings.add writes t, path, dir, file, size, mtime, rating, shown, model, grade,
  tags, focus_x, focus_y, scale ('v2'); rate_snapshot :864 fills the rest.
- rating = blurscale.rating_label(grade, tags): the first tag in nosubject, wrongpart, motion, else the grade.
  Grades sharp, slight, soft, verysoft; tags motion, wrongpart, nosubject.
- GET /api/ratetools -> {on, setting, rated} (on = saved rating_tools if bool, else rated > 0).
  POST /api/ratetools {on: bool} -> {ok, on, setting, rated}; 'on must be true or false' 400.
- GET /api/ratings?d=DIR -> {basename: {rating, grade, tags, focus [x, y] or null, t, shown, scale}} for rows with a
  rating; 403 {error: 'not under a root'}.
- POST /api/rate {p, grade, tags, focus, shown, mode, rmode, source} (parse_rating :831: 'unknown grade',
  'unknown tag', 'bad focus point', 'focus point outside the frame'; focus dropped without grade and tags; a
  'bad path or rating' 400) -> {ok, file, rating, grade, tags, focus}. The page reads only r.ok (else alerts the
  text). Keys 1, 2, 3 grades; 5, 6, 7 tags; Delete clears; Shift+click sets the in-focus point (index.html :11796).

Plan (owner: "a CSV in the Magpie folder, in the layout of the native ratings file"): web/app/ratings.js with the
91 columns in order, the rows the page posts (snapshot columns from the frame row where the browser has them, else
empty), appended to ratings.csv in the Magpie folder (folder store) or kept in IndexedDB (store 'ratings') when no
Magpie folder is chosen; the same last-row-wins read. Routes in backend.js; unported.js stops greying [data-rt] and
the rating keys. Checks: an api_check section on the rules above, page_check (switch on, key 1, Delete, reload).

## Rating tools: state

Branch web-rate-1 (f89b3f4): web/app/ratings.js, ratecols.js, routes in backend.js, IndexedDB v5 'ratings', Magpie
folder web-ratings.csv; rate_check 5 folders pass, negative control (Math.round) fails; page_check passes. Woodpecker QA
sent; merge after its PASS.

## Copy to folder (C): plan (native facts: af_viewer.Cull :1471-1835, page index.html :12297-12470)

- Routes as native: GET /api/cull/folders {folders [{path, name, parent, exists, n, free, used, blocked}], last, local},
  POST /api/cull {path, dest, new, near, last, rename} -> {ok, status copied|already, file, dest, dest_path, size}
  (409 + suggest NAME (n).EXT, 412 no last folder, 404 not in the list), POST /api/cull/pick -> {path} | {cancelled},
  POST /api/cull/forget {dest} -> folders, GET /api/culls?d= {files: {name: [dest names]}}.
- Folders: granted directory handles (showDirectoryPicker id magpie-copy, readwrite) kept in IndexedDB 'handles',
  newest first, at most 20; path = the folder's name (de-duplicated); parent ''. Never a photo folder (copypicks rule).
  A typed new name is created inside the selected folder (the browser cannot reach its parent): differs from native.
- Same file = same size (a copy's date cannot be set in the browser). Copy log: native culls.csv columns (CULL_COLS),
  in the Magpie folder as web-culls.csv, else IndexedDB; copy marks from the log, on source files of the same size and
  date. Share the CSV / IndexedDB row stores with ratings.js.
- Browsers without folder access: C downloads the frame's file (owner: a download elsewhere).

## Copy to folder: state

Branch web-copy-1 (a213215, on top of web-rate-1): web/app/cull.js, routes in backend.js, IndexedDB v6 'culls',
web-culls.csv in the Magpie folder; cull_check (diag, f300, card2) and page_check pass; negative control fails.
Site with both: magpie-data/browser-port/site-copy. Woodpecker: Rating tools QA running on site-rate; Copy to folder
QA next on site-copy. Merge order: web-rate-1, then web-copy-1.

## Blur scale (R, Shift+R): facts (code-io read, 2026-12-19) and a staged plan

Native: GET /api/scale/config {source, pattern, noise}; GET /api/scale?p&s(32..256, default 96)&blind -> SCALE.info
(af_viewer.py:1058-1140: scale, limits, grades [{key, name, lo, hi, rep, swatch url}], size, categories, pitch_um,
pitch_src, optics {fl, fnum, fd_m, fd_src, airy_px, diffraction, sharp_eff, eff_px, miss, reason, mag, mag_src, n_eff,
sensor_diag_mm, sensor_src, coc_mm, dof_mm}, ref, source, pattern, noise, patterns, override); GET
/api/scale/swatch?ref&s&d(0..28)&n -> PNG; POST /api/scale/ref {d, p, cur}; POST /api/scale/config {source, pattern,
noise}. class BlurScale af_viewer.py:886 (settings in config.json blur_source/pattern/ref/limits/noise; pitch :933
from the sensor diagonal; choose :963 the reference: pin, rated or auto sharp; record :1141 -> SCALE_COLS via
blurscale.snapshot; swatch :1185: full JPEG decode, AF-box crop at 100 %, disc blur, matched noise from
frame_noise + white_noise seeded by sha1 of the frame sig, PNG). field/blurscale.py: LIMITS_PX (1.5, 3, 6), optics
:167, focus_miss :155 (mm), airy_px :138, eff_limits :147, snapshot :224, disc_kernel / blur (FFT) :262-299,
crop_reference :360, noise_model :473, frame_noise :554, white_noise :564, pattern :625 (PIL, text uses a font).
Page: index.html :12545 BS state, :13370-13530 bsUpdate / bsRender / bsUseThis / bsAuto / setupBlurScale; R toggles,
Shift+R uses this frame; a Sharp rating refreshes it (:8677). web/: unported.js greys it; backend.js stubs
/api/scale/config; ratings.js leaves SCALE_COLS empty.

Plan: stage A = the numbers (info JSON without swatches, the reference choice, settings, the SCALE_COLS of a
rating) against a native ref script, exact; stage B = the swatches (JPEG crop at 100 % through the engine, disc blur,
sRGB) within a pixel tolerance, patterns drawn on a canvas (PIL fonts cannot match), matched noise last (numpy's
generator is not reproduced: compare noise statistics, not pixels). Ask eagle whether matched noise needs the same
generator.

### eagle's acceptance rules for the Blur scale port (2026-12-19, from reading the code; not checked numerically)

- Grain: same statistics is acceptable, the generator need not be numpy's, but: one realisation per frame (seeded
  from the frame sig, the same for every blur and swatch), deterministic per seed, standard normal white i.i.d. per
  channel (PCG32 / xoshiro128** with Box-Muller or Ziggurat, never Math.random). Exact after the white field: _shape,
  the reference-noise subtraction, the level-curve scaling, the YCC inverse.
- Order and tolerances (8-bit sRGB): (1) JPEG decode bit-exact (max 0) against tjdec (same IDCT islow, same fancy
  upsampling); (2) clean swatches max |d| <= 1, mean <= 0.02 (kernel exact: coverage disc ss = 8, diameter
  sqrt(d^2 - 4/3), no blur below 1.15 px, same centring roll, circular FFT over the padded crop; direct convolution
  fine inside the margin); (3) noise model: block masks exact (unclipped blocks, flat masks, 4-64 tile pick), xs
  exact, sig / c / psd within 1e-4 relative; traps: np.quantile linear, np.median even counts, focus_abs._gblur and
  sharp.local_range ports (kernel, border), np.hanning symmetric, the quadratic-surface pinv, 1/0.62 and the c
  correction; (4) noisy swatches with native's white array fed in (dump white_noise(size, seed) from Python): max <=
  1, mean <= 0.02; (5) the JS generator on statistics over 256x256x3: |mean| < 0.01, sd within 1 %, lag-1 |r| < 0.01
  both axes, kurtosis 3 +- 0.1; never compare noisy swatches statistically against native; (6) patterns: star and
  lines exact (<= 1); texture (default_rng(3), PIL BICUBIC, PIL lines) and text alike only, by eye, named in FEATURES.
- Optics: two Airy conventions on purpose (blurscale.airy_px = 4 * 0.42 * 0.55 um * N (1 + m) / pitch; the level's
  merged.airy_px = 0.958 um * N / pitch): port each as it is. fd_img is burst-relative (field/burst.py:315-327,
  FD_LAG per body :99, fall-back fd_mm): the stage-A ref must compare fd_img and fd_src per frame. focus_miss in mm
  (c = eff_px * pitch_um / 1000, physical N; back = inf past the hyperfocal: written 'inf' in JSON and SCALE_COLS, not
  null or Infinity; s < 4 f gives no m and no miss). Pitch = 1000 * diag / hypot(img_w, img_h): check a 1.6x crop-mode
  CR3, a 1:1 or 4:3 file and an R5 Mark II (about 4.39 um R5, 6 um R6). Extender: EXIF FNumber and fl already include
  it. snapshot rounding: Python round half even and %g for the limits.

## Merged after QA (2026-12-19)

- web-rate-1 (6eebb45) and web-copy-1: woodpecker PASS (Rating tools 6/6; Copy to folder 9/9, the rated filter
  narrows the grid). WARNs, wording only: a folder made inside another is named by its own name in the toast ("sub",
  not "wp-copy/sub"); copy marks show in the Image view and the filmstrip, not on grid cards (as native).
- Next: Blur scale stage A (the numbers) on a new branch from main, per the plan and eagle's rules above.

## Blur scale stage A: merged (e789b89)

- web/app/blurscale.js + optics.js; /api/scale, /api/scale/config, /api/scale/ref; rating rows carry bs_*/miss_*.
  eagle PASS, woodpecker PASS 6/6. Panel still greyed (swatches = stage B). Checks: web/tests/ref_scale.py +
  scale_check.mjs (--real, --gen, --api); refs at magpie-data/browser-port/scale/.
- CPython math.hypot is correctly rounded: blurscale.js has a double-double hypot (0/300000 differ).
- Pre-existing on main, not investigated: focusmap_check on fm-fix/stack gives 403 for R52_0029.JPG.
- web-miss-1 merged (owner OK, 2026-12-19): eagle's finding, the focus miss used
  sqrt(limit^2 + airy^2) as the defocus disc; now the plain limit, native and browser. Sharp miss shrinks by a
  median 1.04x-1.50x per folder (up to 1.74x at f/10). Display and miss_* columns only. scale_check passes on
  new refs (magpie-data/browser-port/miss/); main's code fails 2425/4000 generated rows against them.
- Next: stage B (swatches) per the plan and eagle's rules above.

## Blur scale stage B1: merged (clean swatches)

- libjpeg-turbo 3.2.1 (sibling checkout ../libjpeg-turbo, TURBOJPEG_SRC; C code, no SIMD) linked into the wasm sharplib;
  web/engine/frame.cpp mw_jpeg_rgb = sharp_jpeg_decode as tjdec natively. web/app/swatch.js (region, pick_window in
  float32, crop, disc blur by direct convolution, patterns, PNG). /api/scale/swatch serves clean swatches (n ignored).
- Checks (refs in magpie-data/browser-port/swatch/): jpegrgb_check 1470/1470 regions identical; swatch_check --tables
  (srgb_to_lin within 1 ulp: numpy's float32 pow is not correctly rounded; 3000 regions, 400 windows identical), --crops
  and --api on diag and bodies (2240 swatches max 1, worst mean 0.00033), 5 negative controls fail. eagle PASS; woodpecker
  PASS in Chrome, and the 26 PNGs Chrome got equal native swatches (one 256 px swatch max 1).
- The native viewer refuses frames on the FF2F card ("not under a root": the local r52-raws folder resolves to it), so QA of
  native routes must use the ref scripts, not a native viewer, unless the owner adds the card as a root.
- frame_check refs from 2026-12-08 (real/frame-*.jsonl) are stale for some rb_* RAW columns on every engine: remake them.

## Blur scale stage B2: merged (matched noise)

- Branch web-swatch-2 (ac39864, 117ee1e, f5bb2a5, c6b2525). web/app/noise.js, worker op noise, engine exports
  fk_local_range_f32 / fk_gblur_f32, /api/scale/swatch with n=, panel and Reference noise un-greyed.
- Evidence in web/FEATURES.md (Blur-scale row): 54 real frames exact on every mask, quantile and the level curve,
  psd / sig / c within 4.4e-14 (scalar and SIMD engines); 48 generated regions (no-model paths, white spectrum, level
  128, ties at the cut checked with native's tiles fed); 1056 noisy swatches with native's white noise max 1 of 255;
  route end to end; generator rule 5 plus channel correlations; negative controls fail.
- eagle (eagle-ties): PASS, fixes confirmed. woodpecker (woodpecker-8): steps 1-5 PASS; grain strength of 12 Chrome
  swatches within 3.1 % of native (limit 5 %); stepping with the panel open: four matched swatches in 263 ms median,
  no long task over 50 ms, so blur and grain stay on the page thread.
- Known differences: own white-noise generator (grain pattern differs, spectrum and level match); EOS R frames take
  the own estimate; HDR PQ frames get clean swatches and a panel note (the browser's /api/scale note field).
- HDR PQ frames (owner, 2026-12-19): not a supported case, no plans to support them. The Blur scale panel is not
  greyed on them in either engine; the browser's note stays. Its px limits mean px at 100 %, a PQ frame has only its preview.
- Native page behaviour kept: "Sharp frame here" in the source menu does not clear a Use-frame choice; Auto does.

## Done: stage B2 plan (kept for the record; confirmed by eagle, 2026-12-19)

- Port noise_model / frame_noise (512 px region, half_max 256; box None -> image centre) in the worker, using the
  engine's own fk_local_range_f32 and fk_gblur_f32 (focuskern.c, already linked) so local_range and _gblur are exact.
- Check two ways: native's RGB region fed in, and native's Y plane fed in (rgb @ YCC.T is a float32 BLAS product,
  maybe FMA). Masks exact with Y fed; with RGB fed, a mask difference only as a counted 1-ulp quantile tie. Traps:
  np.quantile linear, np.median even counts, np.hanning symmetric, pinv of the quadratic surface, 1/0.62, c.
- fa_sn: check the browser row's equals native's on the B2 frames first (it scales sig by sn / own).
- _shape by direct circular convolution over n; plain double DFT for the 32-point ifft2 / fft2 (_disc_otf); n < T
  branch dead for size >= 32 (guard it).
- White field: one per (frame, size), seeded int(sha1(sig)[:8], 16) as native (browser sig: name, size, mtime),
  xoshiro128** + Box-Muller (swatch.js rng), fill order y, x, c; tests: different seeds differ, seeds 0 and 2^32-1 fine,
  rule 5 statistics (|mean| < 0.01, sd within 1 %, lag-1 |r| < 0.01, kurtosis 3 +- 0.1).
- add_noise exact: lum = s @ YCC[0] float64, lm = median, np.interp clamps, the reference subtraction only for a crop
  reference, the per-pixel scale interp(lum) / st, clip(+0.5) and truncation. Noisy-swatch check with native's
  white_noise array fed in: max <= 1, mean <= 0.02.
- Then un-grey the panel and Reference noise (unported.js), page_check steps, woodpecker QA by screenshot, eagle review.

## Inspector: steps 1 and 2 (2026-12-19)

- Step 1 merged (7d7edaa): mw_libview in the engine and libview.js info, exact against native's scalar path.
- Step 2 on web-lv-2: lvlayers.js (the layers, the atlas, its PNG), worker op libview, the three /api/libview routes,
  the headline (librows.js mergedOf, with the full burst_explain fields; K_SLOPE now in mw_score_consts), the
  Inspector un-greyed (the Alias Map layer greyed instead). Checks in web/FEATURES.md. Refs and scratch in
  magpie-data/browser-port/lv2 (ref-*.jsonl/bin with --layers, lr/ with the headline refs, smoke.mjs).
- The Display maps numbers read the view's result first (map_numbers): edges, grain, band and texture fill once the
  Inspector has opened the frame (eagle's latent "open the layer" texts). The Alias Map chip is greyed (the reply lists
  the layer as native, no URL); its row says it is not in the browser version yet.
- page_check is red on main too: with two files (R52_0009, 034A3700) three steps fail (ten marks 1/1, C C copy,
  evidence on the next frame: they need 12 or more frames); with 11 frames from the mixed set seven fail on main and
  on the branch alike (the first pass took 122 s on the card, then the reload, Upload and Caches counts). Not caused
  by the Inspector; a separate item to chase with the set the suite was green on.
- Reviews (2026-12-19): eagle-lv no FAIL (conditions applied in fc64d10). woodpecker-lv on a76ef06: steps 1 and 3 to 9
  pass (Alias Map row greyed; blind; frame switches on six frames; no page errors). Open, on the shared page code
  (viewer/index.html, unchanged by the port, so native presumably the same; not tested on native):
  - the layer chips (Details > Legacy feature cards): fixed in 2fa5b0a (the section stays open, LV.leg, and the column
    keeps its scroll across the re-render). page_check's mouse step: Tile Map on and off, the greyed Alias Map chip's
    toast; the same step on the pre-fix site fails (legacy closed after the first click, alias out of reach).
  - a no-target multi-point frame says "Run subject detection (T)", which the browser does not have.
  - the greyed Alias Map row and chip: the reason is in the tooltip only.
- The heat of the algorithm rows and of the Box Edges card (2026-12-19, owner: "Box edges heat - yes"):
  field/libheat.py for afbox, edgewidth, rawnoise (engine mw_heat, web/app/heat.js); heat_check 234/234 against native
  on 80 frames, scalar and SIMD128 engines alike; Green Detail / Burst Octaves as without registration.
- Engine bug found on the way (web/engine/engine.js frameJpeg, since the JPEG half was ported): the preview's
  [pw, ph] shadowed the why pointer pw, so mw_frame_jpeg wrote its why pointer (4 bytes) into the module's static
  memory at the preview's width (address 1620) every first-pass frame. In this build the "wsy" key literal of mw_heat sat
  there and the Edge Width heat's JSON came out corrupt; in the earlier builds (site-lv-sc) the address held the first
  four bytes of the JPEG decoder's error text "unsupported frame geometry", so only that message, when shown, was garbled. Fixed
  (qw, qh); the low 64 KiB no longer change across a first pass (traced on six frames).
- Owner, 2026-12-19: "Bayer Denoiser - skip, Debug package - yes, JPEG only score - okay. Subject detector - review
  the effort first ... we can skip it for now." Next: the Debug package, then the J5 JPEG-only score; the Alias Map
  stays greyed for now (field/aliasmap.py); the Bayer Denoiser not ported (owner); the detector parked (effort
  review only when asked). The detail maps of a 1024 px centre view take about 1.1 s in JS: a candidate for the engine if the owner finds it slow.

## Then, in order

1. Session log (browser storage, export button), Rating tools (CSV in the Magpie folder, native ratings layout),
   Copy to folder (granted folder on Chromium, zip elsewhere) with the copy log.
2. Blur scale (field/blurscale.py, 705 lines; send the read to code-io), the Inspector (libview, 1220 lines; fix
   eagle's latent texts in librows.js first, see the state note item 3), Debug package, J5.
3. eagle-ties (running): the sub-limit spread of S for ties at 100 (owner: "can we tighten up the scoring for these?
   So the frames get a lower rating while keeping their levels?"), pre-registered kill test on the owner pairs tied at
   100. A model change: Order Stability table, level checks, eagle review before any merge.

## Debug package (2026-12-19, branch web-debugpkg)

- Ported: Options > Debug package (field/debugpack.py, format magpie-debug/1) in web/app/debugpkg.js and backend.js;
  the target crops from the engine (rawframe.cpp mw_target_crop: rawcrop.luma with the full decode and the frame's
  measured black; worker op tcrop), the preview from Chrome's canvas (worker op dpreview), the manifest's versions and
  commits from the build (web/buildinfo.mjs; Python, web/buildinfo_versions.py, for the computed constants).
- Checks: debugpkg_check (refusals, privacy by content: the body and lens serials found nowhere but raw/) and
  debugpkg_compare against native's packages of a scratch viewer (port 8104, worktree, detector off): 11/11 agree on
  both engines, every difference named in the script; target crops pixel for pixel on 8 frames; tools/debug_replay.py
  takes a browser package (same result as native's). page_check presses the menu item and reads the preview and the
  session log out of the zip.
- Native bug seen (not fixed, native de-prioritised): debug_gather's Noise Ceiling reads row.get('rb_sn_ref', ...) and
  the stored row keeps an empty rb_sn_ref, so native's sn_ref is always null (debug_replay counts it as a mismatch).

## Lessons of this session

- page_check's site server: a run that crashed before Chrome started left serve.mjs on 8103, and the next runs
  talked to it (another site). page_check now fails when its server exits at start; kill leftovers by PID.
- The REPL's $ template times out at 120 s; use $(cmd, ms) for long runs.
- librows_check imports ../app/librows.js of the checkout it runs from, not of OUT: a negative control must run from
  a checkout with the old code. web-ulim-1's real control (web-small-1's librows.js against the new refs) fails 1436
  of 9000 generated replies on blur.u_lim (airy 1.19 px: 0.349 now, 0.504 before), as it should; the new code passes
  2283/2283 real replies, 9000/9000 generated, 20000/20000 regions.

## J5 fallback (2026-12-19, branch web-j5, stacked on web-debugpkg)

- What: a single-box frame whose RAW half gave no RAW Box measures its JPEG box after it (frame.cpp `mw_jpeg_box`,
  engine.js jpegBox; the gate in engine.js finishBox, shared by worker.js and node_backend.mjs) and is scored by J5
  (score.cpp had it). A 'not ported' RAW frame (native reads it with rawpy) stays unrated.
- Checks: frame_check --jbox against `ref_frame.py --noraw` on the five folders (774 single-box frames) identical
  (scalar); SIMD128 band-detail readings of 19 frames within 4e-6 absolute; score_check 840/840; api_check all pass;
  j5_check 14/14. The reference needs field/native built in the worktree (else box_lapn differs at 1e-8).
- Not run in Chrome: no test frame takes J5 (CR3 only; J5 runs on a failed RAW decode). A truncated CR3 copy in scratch
  would exercise it; that copies owner data, so ask first.
- Native bug for the owner: a box under 32 px on the J5 path raises KeyError in `cppmodel.row_features({})` (an error
  row), while docs/STATUS.md says J5 scores it. The browser mirrors the error row with a plain text.
