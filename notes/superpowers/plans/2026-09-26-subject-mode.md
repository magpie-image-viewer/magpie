# Subject Mode Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a second rating mode ("Subject": the sharpest zone of the subject, wherever the AF box is) and
three subject sources (Camera = CPU finder seeded by the AF box, YOLO = today's mask, Hybrid = YOLO mask
cleaned by the seeded CPU finder), 2 x 3 = 6 bands per frame, switchable live in the viewer.

**Architecture:** Two new library calls in sharplib (`sharp_subject_rgb_seeded`, `sharp_measure_mask_u8`
plus its debug twin), built as extra kernel instantiations so the box kernel's machine code does not change.
In Magpie a ctypes wrapper (`field/subject_cpu.py`) feeds a multi-source `subject_work`; features go into the
detector journal per source; `field/cppmodel.py` holds per-source coefficients fitted by
`analysis-scripts/focus_abs/subject_mode.py`; the viewer server scores six bands per frame and the page
projects the active one.

**Tech Stack:** C++17 (MSVC-compatible, no new deps), CMake/ctest; Python 3 with numpy/pandas/PIL only;
vanilla JS page; headless Chrome for UI checks.

**Spec:** `notes/superpowers/specs/2026-09-26-subject-mode-design.md`

## Global Constraints

- Library: C++17, MSVC-compatible (no VLAs, no GCC-only builtins without fallback), no new dependencies;
  runtime ISA dispatch as today (scalar / AVX2 / AVX-512), Zen 5 first, portable fallbacks.
- Python: numpy, pandas, PIL only (no scipy, no sklearn). Cross-platform (Windows / Linux, .so / .dll).
- Camera source works with no GPU and no onnxruntime; it is the default source when no detector exists.
- No AMD-specific code. Speed matters: report ms/frame per source, single thread and at the viewer's job count.
- Work only in the worktrees `<repo>` and
  `<sharplib>` (branches `subject-mode`). Commit often with trailer
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Never push, never merge into main.
- The Magpie worktree finds the library through `MAGPIE_SHARPLIB=<sharplib>/build`.
  Never install over the main build.
- CR3 raws are read only. Bulk scratch output goes to
  `$MAGPIE_DATA/subject_mode/`, never /home.
- Never touch `field/_viewer/*` of any checkout, nor `core/`. Test viewers use ports 8097+ and `--state-dir`
  scratch folders. Kill processes by PID only; every wait loop has a timeout and never self-matches.
- Ratings are the user's own; never invent labels. Zone size / coverage are chosen on unrated frames only;
  the rated evaluation of the final six bands runs once (a second run only after a bug fix; report both).
- Evaluation runs use `MAGPIE_SUBJECT_CLASSES=bird`, the detector venv
  `$MAGPIE_DATA/_venv_gpu/bin/python`, one GPU job at a time,
  and `cpp_model.py --box $MAGPIE_DATA/subject_cpu/box_v3.csv`.
- Column names: YOLO keeps `fa_s_*` / `fa_z_*`; Camera `cs_*` / `cs_z_*`; Hybrid `hs_*` / `hs_z_*`
  (`fa_s_X` maps to `<p>X`, `fa_z_X` to `<p>z_X`). Subject-mode features: `fa_sm_*` (YOLO), `cs_sm_*`,
  `hs_sm_*`.

## File Structure

Library (`sharplib-subject-mode`):
- Modify `include/sharp.h`: `sharp_subject_rgb_seeded`, `sharp_subject_features`, `sharp_measure_mask_u8`,
  `sharp_measure_mask_debug_u8`.
- Modify `src/subject.cpp`: optional seed in `subject_run`; hybrid combination; `sharp_subject_rgb` becomes a wrapper.
- Modify `src/internal.h`: `MaskCapture`, `Params::mask_zone`, `Params::mask_cover` (env `SHARP_MASK_ZONE`,
  `SHARP_MASK_COVER`), KernelTable `measure_mask`, `measure_mask_dbg`.
- Modify `src/kernels_impl.inl`: `#if SHARP_KERNEL_MASK` blocks (band gate on the half-res coherence maps,
  tile coverage rule, tile and outline-point capture).
- Create `src/kernels_{scalar,avx2,avx512}_mask.cpp`, `src/kernels_{scalar,avx2,avx512}_mask_dbg.cpp`.
- Modify `src/sharp.cpp`: band construction (dilate 8 px, half grid), region, zone search, `_all`/`_best` features.
- Modify `CMakeLists.txt`, `tests/sharp_test.cpp` (or new `tests/subject_mode_test.cpp`), `README.md`.

Magpie (`r52-subject-mode`):
- Create `field/subject_cpu.py`: ctypes binding of the two calls, mask packing, region-grid helpers,
  `camera()`, `hybrid()`, `mask_features()`.
- Modify `field/frame.py`: `subject_sources(jpg, box, prev, W, H, frozen, sources)`.
- Modify `af_field.py`: `subject_work(f, tag, sources)`.
- Modify `field/focus_abs.py`: `p_bird(..., coef=None)`, `classify(..., coef=None)`, `SOURCES`, `src_cols()`.
- Modify `field/cppmodel.py`: `P_COEF_SRC`, `SUBJECT_COEF`, `classify_row(r, src)`, `classify_subject(r, src)`, `bands(r)`.
- Create `analysis-scripts/focus_abs/subject_mode.py`: features run, zone selection, fit, evaluation report.
- Modify `af_viewer.py`, `viewer/index.html`, `field/libview.py`.
- Create `analysis-scripts/viewer/subject_equiv.py` (journal vs offline) and `analysis-scripts/viewer/subject_ui_check.py` (headless Chrome).
- Docs: `docs/viewer/FOCUS-MODEL.md`, `docs/viewer/USER-GUIDE.md`, `docs/viewer/KEYS.md`, `notes/VIEWER-HANDOFF.md`, `docs/INSTALL.md` if needed.

---

### Task 1: Seeded subject finder (library)

**Files:**
- Modify: `include/sharp.h` (after `sharp_subject_rgb`)
- Modify: `src/subject.cpp` (`subject_run`, public wrappers)
- Test: `tests/subject_mode_test.cpp` (new ctest `subject_mode_test`)

**Interfaces:**
- Produces: `SHARP_API int sharp_subject_rgb_seeded(const uint8_t *rgb, int width, int height, ptrdiff_t stride, const int box[4], const uint8_t *seed, sharp_subject *out, uint8_t *mask);`
  `seed` W x H (stride = width), 255 = likely subject, NULL = box-seeded (bit-identical to `sharp_subject_rgb`).
  With a seed the returned mask is the hybrid mask: (seed AND finder) plus finder pixels inside the seed's
  bounding box that are 8-connected to that intersection. conf 0 = the finder rejected everything.

- [ ] **Step 1: Write the failing tests**

```cpp
// tests/subject_mode_test.cpp
static void test_seed_null_identical() {
    // synthetic 320x240 RGB: green background noise, brown ellipse subject, box on the ellipse
    Img im = scene(320, 240, /*occluder=*/false);
    int box[4] = {130, 90, 190, 150};
    sharp_subject a{}, b{};
    std::vector<uint8_t> ma(320 * 240), mb(320 * 240);
    CHECK(sharp_subject_rgb(im.rgb.data(), 320, 240, 960, box, &a, ma.data()) == 0);
    CHECK(sharp_subject_rgb_seeded(im.rgb.data(), 320, 240, 960, box, nullptr, &b, mb.data()) == 0);
    CHECK(memcmp(&a, &b, offsetof(sharp_subject, ms)) == 0);   // box, conf, area bit for bit
    CHECK(ma == mb);
}
static void test_seed_occluder() {
    // same subject with a grey bar (branch) across it; seed = ellipse + bar (what YOLO leaks)
    Img im = scene(320, 240, /*occluder=*/true);
    std::vector<uint8_t> seed = ellipse_mask(320, 240, true /*with bar*/);
    int box[4]; bbox(seed, 320, 240, box);
    sharp_subject s{};
    std::vector<uint8_t> m(320 * 240);
    CHECK(sharp_subject_rgb_seeded(im.rgb.data(), 320, 240, 960, box, seed.data(), &s, m.data()) == 0);
    CHECK(s.conf > 0);
    // most of the ellipse kept, most of the bar (inside the seed) rejected
    CHECK(share(m, ellipse_only) > 0.85);
    CHECK(share(m, bar_inside_seed) < 0.25);
    // nothing outside the seed bbox
    CHECK(outside_bbox(m, box) == 0);
}
```

- [ ] **Step 2: Run to verify failure** — `cmake --build build && ctest --test-dir build -R subject_mode` fails: `sharp_subject_rgb_seeded` undeclared.

- [ ] **Step 3: Implement**
  - `subject_run(..., const uint8_t *seed, float *feat)`. With `seed == nullptr` every statement runs as
    today (the new code sits only in `if (seed)` branches).
  - With a seed, on the low-res grid: `S` = cells with seed share >= 0.5; `core` = `S` eroded by
    `max(1, 0.25 sqrt(|S|/pi))` cells (chamfer), falling back to `S` when the erosion leaves < 4 cells;
    `D` = `S` dilated by `max(2, 0.15 sqrt(|S|))` cells.
    `inbox = S`, `cw = 1` on core cells, `seedzone = core`, `ringw = 1` on every cell outside `D` (background
    model from the region outside the dilated seed), fallback candidates restricted to `D`, box centre /
    half sizes still from `box` (scale), stuff rule unchanged in form (abox = area / |S| via `inbox`).
    Seed colour: the best core cluster as today, plus every other core cluster with core share >= 0.1,
    border share <= 0.15 and mean unlikeness to the background >= 2 nats (join rule, seeded defaults).
  - After step 7 (region grid) with a seed: `M = (M AND seed) OR (M AND in seed bbox AND 8-connected to (M AND seed))`.
  - `sharp_subject_rgb` calls `subject_run(..., nullptr, nullptr)`.

- [ ] **Step 4: Run tests** — `ctest --test-dir build` all pass (sharp_test, debug_test, jpeg_test*, subject_mode_test).
- [ ] **Step 5: Commit** — `git commit -m "subject: seeded finder (sharp_subject_rgb_seeded) for the hybrid source"`

### Task 2: Mask-aware features (library)

**Files:**
- Modify: `include/sharp.h`, `src/internal.h`, `src/kernels_impl.inl`, `src/kernels_*.cpp`, `src/sharp.cpp`, `CMakeLists.txt`
- Create: `src/kernels_{scalar,avx2,avx512}_mask.cpp`, `src/kernels_{scalar,avx2,avx512}_mask_dbg.cpp`
- Test: `tests/subject_mode_test.cpp`

**Interfaces:**
- Produces:
```c
typedef struct sharp_subject_features {
    float es_c50_best, es_n50_best, ob_q25_best;
    float es_c50_all,  es_n50_all,  ob_q25_all;
    int   tiles_q, tiles_total, zone[4];
    float ms;
} sharp_subject_features;
SHARP_API int sharp_measure_mask_u8(const uint8_t *gray, int width, int height, ptrdiff_t stride,
                                    const uint8_t *mask, float iso, sharp_subject_features *out);
```
  `mask` W x H (stride = width, > 0 = subject). Returns SHARP_E_SMALL when the band's bounding box is under
  32 px a side, 0 otherwise (features NaN / 0 where nothing qualified). `zone` in input-image pixels
  (all -1 when no zone).
- Internal: `struct MaskTile { int grid, ix, iy, x0, y0, x1, y1; float es_c, es_n; };`
  `struct MaskPoint { float x, y, sigma, weight; };`
  `struct MaskCapture { std::vector<MaskTile> tiles; std::vector<MaskPoint> points; };`
  `measure_mask(Y, W, H, box, iso, P, ws, f, const uint8_t *band_half, MaskCapture &mc)`.

Algorithm:
  1. band = mask dilated by 8 px (square, separable running max). Region = band bbox + 32 px margin, clipped
     to the image, long side capped at 2048 px around the band centroid (clipping the band with it); box =
     band bbox inside the region.
  2. Kernel (mask instantiation): after the coarse coherence, every half-res sample whose 2 x 2 pixels hold
     no band pixel gets HA = HCO = HN = -1, so no steepness candidate and no outline point comes from outside
     the band. Per 40 px cell the band's half-res sample count gives tile coverage; a tile at any grid is
     measured only when coverage >= `P.mask_cover` (0.5). Each measured tile (es_c / es_n or NaN) is recorded
     with its grid index and lattice position; each accepted outline point (amp >= amin, r <= rstep) is recorded.
  3. `_all`: `es_c50_all`, `es_n50_all` = the kernel's es_c50 / es_n50 (mean over grids of the per-grid
     median of the qualifying tiles), `ob_q25_all` = the kernel's ob_q25, `tiles_q` = tiles_c, `tiles_total` =
     most tiles meeting coverage at any grid.
  4. Zone (Z = `P.mask_zone`, default 2): per grid, every Z x Z block of lattice-adjacent tiles with at least
     ceil(Z^2 / 2) es_c-qualifying tiles; block value = median es_c of those tiles; per grid the best block.
     `es_c50_best` = mean over grids of the best block values; `es_n50_best` = mean over the same blocks of
     the median es_n of their es_n-qualifying tiles; `zone` = rectangle of the single best block over all
     grids; `ob_q25_best` = weighted q25 of the recorded outline points inside `zone` when >= 20 points
     (P.ob_min_n), else NaN.
  5. `Params` reads `SHARP_MASK_ZONE` (1..4) and `SHARP_MASK_COVER` (0..1) from the environment for the
     tuning runs.

- [ ] **Step 1: Write the failing tests**

```cpp
static void test_mask_box_equivalence() {
    Gray g = textured(1200, 900, /*blur=*/0.0, 1600);           // edges + grain, seed fixed
    int box[4] = {300, 200, 900, 700};
    sharp_features fb{};
    CHECK(sharp_measure_u8(g.px.data(), 1200, 900, 1200, box, 1600, &fb) == 0);
    std::vector<uint8_t> m(1200 * 900, 0);
    fill_rect(m, 1200, box);
    sharp_subject_features fm{};
    CHECK(sharp_measure_mask_u8(g.px.data(), 1200, 900, 1200, m.data(), 1600, &fm) == 0);
    CHECK(rel(fm.es_c50_all, fb.es_c50) < 0.10);
    CHECK(rel(fm.es_n50_all, fb.es_n50) < 0.10);
    CHECK(std::fabs(fm.ob_q25_all - fb.ob_q25) < 0.25);
    CHECK(fm.zone[2] - fm.zone[0] >= 160 && fm.zone[2] - fm.zone[0] <= 400);
}
static void test_mask_blur_monotone() {
    float prev = 1e9f;
    for (double s : {0.0, 1.0, 2.0, 3.0, 4.5}) {
        Gray g = textured(1000, 800, s, 800);
        std::vector<uint8_t> m = disc(1000, 800, 500, 400, 300);   // round subject
        sharp_subject_features f{};
        CHECK(sharp_measure_mask_u8(g.px.data(), 1000, 800, 1000, m.data(), 800, &f) == 0);
        CHECK(f.es_c50_best < prev);
        prev = f.es_c50_best;
    }
}
static void test_mask_outside_ignored() {
    // sharp texture only outside the mask, blurred inside: features equal a fully blurred image's
    ...compose(inside blurred 3 px, outside sharp); compare es_c50_all with the all-blurred image: rel < 0.05
}
static void test_mask_deterministic_isa() {
    // every available ISA path: es_c50_best within 2 % of the scalar path, zone identical
}
```

- [ ] **Step 2: Run to verify failure** (undeclared `sharp_measure_mask_u8`).
- [ ] **Step 3: Implement** the kernel instantiation (`#if SHARP_KERNEL_MASK` blocks only; the plain and
  debug units compile the same source as before), the units, KernelTable entries, CMake source lists and
  per-ISA flags, `sharp.cpp` band / region / zone code, public call.
- [ ] **Step 4: Run** `ctest --test-dir build` — all pass. Check `objdump -d` size/hash of `measure_crop` symbols
  unchanged vs the pre-change build (plain kernel untouched).
- [ ] **Step 5: Commit** — `git commit -m "mask-aware subject features (sharp_measure_mask_u8)"`

### Task 3: Mask debug variant (library)

**Interfaces:**
- Produces: `SHARP_API int sharp_measure_mask_debug_u8(const uint8_t *gray, int width, int height, ptrdiff_t stride, const uint8_t *mask, float iso, sharp_subject_features *out, sharp_debug *dbg);`
  fills `sharp_debug` exactly like `sharp_measure_debug_u8` (crop = the mask call's region; `box` = band bbox),
  tiles only those that met coverage; `dbg->features` holds the kernel's box features on the band.
  Free with `sharp_debug_free`.

- [ ] **Step 1: Failing test** — `sharp_measure_mask_debug_u8` gives features bit-identical to `sharp_measure_mask_u8`
  on every ISA path; every debug tile has coverage >= 0.5 of the band; `dbg.region` equals the region rule.
- [ ] **Step 2–4:** implement via the `*_mask_dbg.cpp` units; run ctest.
- [ ] **Step 5: Commit** — `git commit -m "mask features: debug variant for the library view"`

### Task 4: Library README and Python binding

- [ ] Document both calls (signatures, semantics, band rule, zone, env overrides, costs) in `README.md`
  ("Subject mode" section); add the calls to `python/sharplib.py`. Commit `README: subject mode API`.

### Task 5: Magpie ctypes wrapper `field/subject_cpu.py`

**Interfaces:**
- Consumes: Task 1–3 library calls, `boxbackend.sharplib_candidates()`.
- Produces:
  - `available() -> bool`, `library_status() -> str`
  - `region_grid(box, prev, W, H, frozen) -> (R, sc, Rs)` (the search region of `field/subject.search_region`
    at the DCT scale keeping its long side >= 512, as the test set's `prep.py`)
  - `camera(rgb, R, sc, box) -> dict(conf, box (full-res), mask (region grid bool), ms)` or conf 0
  - `hybrid(rgb, R, sc, ybox, ymask_region) -> dict(conf, box, mask, ms, fallback: bool)` (falls back to the
    YOLO mask when the finder rejects everything)
  - `yolo_region_mask(sub, R, sc, shape) -> bool array` (YOLO box mask rasterised to the region grid)
  - `pack_mask(mask_full_bbox_bool, x0, y0) -> str` / `unpack_mask(s) -> (x0, y0, x1, y1, bool array full-res)`
    (≤ 256 cells on the long side, cells >= 2 px; `"x0,y0,x1,y1,gw,gh,<base64 of zlib(packbits)>"`; changed from 128 cells uncompressed during Task 5: 24 px cells lost thin parts of large masks)
  - `mask_features(gray, R0, mask_full, iso, debug=False) -> dict(sm_es_c50_best, ..., sm_zone 'x0,y0,x1,y1', sm_ms)`
- [ ] Test script `analysis-scripts/viewer/subject_cpu_test.py`: pack/unpack round trip, camera on a set
  crop equals `tools/subject/run.py` masks (main_m2), mask_features on a box mask ~ cpp box features.
- [ ] Commit `subject_cpu: ctypes binding of the seeded finder and the mask features`.

### Task 6: Multi-source subject features

**Interfaces:**
- Produces: `frame.subject_sources(jpg, box, prev, W, H, frozen, sources=('camera','yolo','hybrid'), iso=nan) -> dict`
  with, per computed source, its SUBJECT_KEYS columns (`fa_s_*` / `cs_*` / `hs_*`), box column
  (`subj_box` / `cs_box` / `hs_box`), Subject-mode columns (`<sm>_es_c50_best`, `_es_n50_best`, `_ob_q25_best`,
  `_es_c50_all`, `_es_n50_all`, `_ob_q25_all`, `_tiles_q`, `_tiles_total`, `_zone`, `_ms`), `masks`
  ({src: packed}), `sources` (list computed), `src_v` ({src: version}), `ms` ({src: ms}).
  YOLO's SUBJECT_KEYS equal `frame.subject_features` exactly (same crop, same mask).
  Subject-mode features are computed on the packed (quantised) mask, so the library view reproduces them.
  One RGB region decode (Camera, Hybrid) and one grey decode (union of every crop) per call.
- `af_field.subject_work(f, tag=False, sources=None)` returns that dict plus dir/file/s_model/error/backend.
- [ ] Test: `analysis-scripts/viewer/subject_equiv.py --offline` on 20 set frames: YOLO columns equal
  `frame.subject_features` bit for bit; sources list correct with / without detector (`MAGPIE_SUBJECT=0`).
- [ ] Commit `subject_work: every available subject source per frame`.

### Task 7: Evaluation features and zone selection (unrated only)

- [ ] `analysis-scripts/focus_abs/subject_mode.py features --set SET --out CSV [--zone Z --cover C]` runs
  `frame.subject_sources` on every frame of `meta.jsonl` (detector venv, exact mode, bird classes), plus the
  bbox baseline (`sharp_measure_u8` on each source's mask bbox), writes one row per frame to
  `.../subject_mode/features_<tag>.csv`. Multiprocess CPU, one shared GPU session.
- [ ] `subject_mode.py select --csv ...` on the frames not in `rated.txt`: pseudo-label = the source's AF-box
  band pass (shipped rule) on frames where the AF box sits on that source's subject (box centre in mask,
  cov >= 0.5, off <= 0.5); Subject-mode logistic fitted LOBO on those pseudo-labels; report agreement and
  AUC for zone 1/2/3 and all-tiles, coverage 0.3/0.5/0.7. Choose; set defaults in the library if they change.
- [ ] Commit script + chosen defaults.

### Task 8: Fit and rated evaluation (once)

- [ ] `subject_mode.py eval --csv ...`: 249 rated frames, LOBO, cluster bootstrap (2000) over bursts:
  per source AF-box mode (P_COEF refitted per source; YOLO shipped too) and Subject mode: accuracy [CI], AUC,
  sharp kept, wrongpart caught, paired diff vs shipped YOLO AF-box row; bbox baseline; the 8 lagged-box
  frames one by one; R52_6465 (extra set) per source with full-data coefficients; writes the full-data
  coefficients as a Python snippet. Save report to `.../subject_mode/eval_report.txt`.
- [ ] Commit script.

### Task 9: Models in Magpie

**Interfaces:**
- `focus_abs.SOURCES = ('camera', 'yolo', 'hybrid')`, `focus_abs.src_cols(src) -> {fa-name: column}`.
- `focus_abs.p_bird(p_box, s_ob25, s_bf25, s_bb, coef=None)`; `focus_abs.classify(..., coef=None)`.
- `cppmodel.P_COEF_SRC = {'yolo': focus_abs.P_COEF, 'camera': {...}, 'hybrid': {...}}`,
  `cppmodel.SUBJECT_COEF = {src: dict(b0, b_c, b_n, b_ob, b_miss)}`, `cppmodel.T_SHARP/T_LIKELY`,
  `cppmodel.classify_row(r, src='yolo')`, `cppmodel.classify_subject(r, src) -> (p, band)` with band in
  sharp/likely/unsure/soft/noedge/nosubject/nodata, `cppmodel.BAND_KEYS` = six `'box.<src>'` / `'sub.<src>'`.
- [ ] Test script asserts: `classify_row(r)` unchanged for YOLO on the 249 frames (equals shipped OOF column
  "cpp with detector (shipped)"), subject bands deterministic, nosubject when conf 0.
- [ ] Commit `cppmodel: per-source AF-box and Subject-mode coefficients`.

### Task 10: Viewer server

- [ ] Journal merges per sig (sources union, later values win per key); `det_complete(r, mode, src)` checks
  per source and its `src_v` (and `s_model` for YOLO); pass B runs Camera for all opened frames first
  (cursor-first, CPU pool of `-j` workers, no detector needed), then YOLO + Hybrid in the detector pool.
- [ ] `rescore` computes six bands; `score` ranks per band key, burst summaries per key; frames carry
  `bands: {key: [p, band, rank]}`; `/api/folder` returns `sources` state per source (state, done, total,
  reason); `GET /api/subject?p=` returns masks, zones and boxes of every computed source.
- [ ] `/api/rate` records `mode`, `source` and the six bands (new RATE_COLS at the end).
- [ ] libview in Subject mode (`GET /api/libview?...&mode=subject&src=`): mask debug run on the unpacked mask.
- [ ] Commit per step.

### Task 11: Viewer page

- [ ] Toolbar `Rating: AF box | Subject` (M), `Source: Camera | YOLO | Hybrid` (S cycles), localStorage;
  greyed / disabled sources with tooltip reason; projection of `bands[key]` into `band`, `fa_p`, `rank`,
  `n_ranked`, burst `best` / band counts on switch without reload; AF panel line with both modes and
  disagreeing sources; overlay mask outline (Camera orange, YOLO cyan, Hybrid green) and zone rectangle in
  Subject mode; library view Subject mode; two progress bars, the second labelled by source; help text
  with each source's measured accuracy.
- [ ] Commit.

### Task 12: Checks

- [ ] Journal vs offline equivalence for every source (`subject_equiv.py`), on a scratch-state viewer (port 8097).
- [ ] Headless Chrome (`google-chrome-stable --headless=new --remote-debugging-port=9337 --user-data-dir=<scratch>`)
  via CDP from Python: mode / source switching updates grid, panel, overlay without reload; greyed source;
  no console errors; no scroll bars at 1920x1080 and 1366x768; screenshots to `.../subject_mode/ui/`.
- [ ] Speed: ms/frame per source single thread and at the viewer's job count.

### Task 13: Docs

- [ ] Magpie: FOCUS-MODEL.md (models, numbers), USER-GUIDE.md, KEYS.md (M, S), VIEWER-HANDOFF.md entry,
  INSTALL.md if the start command changes. Commit.
