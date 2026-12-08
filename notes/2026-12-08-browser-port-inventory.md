# Browser port: inventory for the full port (2026-12-08)

Two read-only sweeps made for the plan in notes/2026-12-07-browser-port-spike.md section 13. They are reader output
(a code-io job on Haiku and an Explore sweep on Opus), kept verbatim as leads with witnesses: re-check any path:line a
step rests on. Corrections found since are in section 13.

## 1. Native /api routes against the browser backend

job: READ, native viewer routes vs browser backend (`web/app/backend.js`)

**1. Native routes (`af_viewer.py`, handler dispatch in `do_GET` at 5660 and `do_POST` at 6120)**

GET
- `/`, `/index.html`: serves the viewer page (dispatch at `af_viewer.py:5724`).
- `/log.html`: session log page, `af_viewer.py:5731`.
- `/pairs.html`: Pair Rating page, `af_viewer.py:5753`.
- `/icons/*`: files directly in `viewer/icons/`, `af_viewer.py:5759`.
- `/api/sessionlogs`: lists session log files, newest first, `af_viewer.py:5735`.
- `/api/pair/<what>` → `get_pair` @8257: preview, blind frame list, openable sets.
- `/api/tree` (5773): folder tree of the roots (no docstring read).
- `/api/root/prepare` (5797): root preparation state.
- `/api/engines` (5799): engine and detector state.
- `/api/workers` (5801): analysis worker state.
- `/api/folder`, `/api/status` (5803, 5872): folder listing and status, `since` deltas.
- `/api/scale`, `/api/scale/config` → `get_scale` @8152: blur-scale panel for a frame.
- `/api/libview`, `/api/libview/img`, `/api/libview/atlas` → `get_libview` @7314: C++ sharpness view of a frame.
- `/api/libview/rows` → `get_libview_rows` @7858: Library View algorithm panel rows.
- `/api/libview/heat` → `get_libview_heat` @7742: measurement map behind one row.
- `/api/debug/package` → `get_debug_package` @7701: debug package of one frame.
- `/api/subject` → `get_subject` @6222: Subject target geometry in the frame.
- `/api/focusmap` → `get_focusmap` @6347: whole-frame focus map.
- `/api/lineup` → `get_lineup` @6385: registered crops of a burst.
- `/api/blur` → `get_blur` @6263: Blur Meter of one frame with tiles.
- `/api/motion` → `get_motion` @6612: whether Pan Diff tracker can run.
- `/api/trackcands` → `get_trackcands` @6832: numbered subject candidates on a frame.
- `/api/tracked` (5920): burst track state of a folder (no docstring read).
- `/api/caches` (5945): cache sections info.
- `/api/ratetools` (5947), `/api/autoseedset` (5949), `/api/blurmeter` (5951): setting reads.
- `/api/marks` → `get_marks` @7100: folder's user marks.
- `/api/ratings` (5954): ratings of a folder (no docstring read).
- `/api/cull/batch/status` → `get_cull_batch_status` @8797: bulk copy progress.
- `/api/cull/folders` (5962): cull destination folders.
- `/api/culls` (5964): cull list of a folder.
- `/api/exif` (5969): EXIF fields of a file, `ro=1` adds sensor readout.
- `/api/afring` (5978): AF ring data of a file.
- `/api/thumb`, `/api/prvw`, `/api/full` (6003, 6041, 6051): image bytes; full supports RAW view `r`.

POST
- `/api/pair/<what>` → `post_pair` @8390: open a set or folder burst for pair rating.
- `/api/cull`, `/api/cull/pick`, `/api/cull/forget` → `post_cull` @8733: copy one frame into a cull folder.
- `/api/cull/batch`, `/api/cull/batch/cancel` → `post_cull_batch` @8805: bulk copy of loaded frames.
- `/api/root/pick`, `/api/root/add`, `/api/root/forget`, `/api/root/recent/remove`, `/api/root/recent/restore`, `/api/root/prepare`, `/api/root/prepare/cancel` (6128–6136) → `post_root` @8630: root folder management.
- `/api/sessionlog` (6138): batched page log records.
- `/api/occluder` → `post_occluder` @8540: toggles occluder rejection.
- `/api/blurmeter` → `post_blurmeter` @8554: toggles Blur Meter.
- `/api/nn` → `post_nn` @8602: toggles neural networks.
- `/api/engine` → `post_engine` @8568: chooses model or backend.
- `/api/workers` → `post_workers` @8585: worker count and measurement.
- `/api/ratetools` → `post_ratetools` @8491: toggles Rating tools.
- `/api/ratemode` → `post_ratemode` @8506: tells server which target is rated.
- `/api/autoseedset` → `post_autoseedset` @8525: toggles AutoSubject.
- `/api/caches/reset` → `post_caches_reset` @7074: resets one cache section.
- `/api/track` → `post_track` @6962: follows subject in a box.
- `/api/marks` → `post_marks` @7107: merges pick/reject/hero flags.
- `/api/motion/anchor` → `post_motion_anchor` @7168: User Anchor of Pan Diff track.
- `/api/autoseed` → `post_autoseed` @6848: seeds subject without a click.
- `/api/track/undo` → `post_track_undo` @7263: drops applied track of a burst.
- `/api/scale/ref`, `/api/scale/config`, `/api/scale/*` → `post_scale` @8202.
- Any other POST → 404 at `af_viewer.py:6177`.

**2. Browser routes (`web/app/backend.js`)**

- GET table `P.get` starts at `backend.js:180`; POST table `P.post` at `backend.js:223`.
- Real: `/api/tree` (181), `/api/folder` (184), `/api/status` (193), `/api/thumb` (194), `/api/prvw` (195), `/api/full` (196), `/api/exif` (197), `/api/marks` GET (205).
- Stubs, fixed or empty data:
  - `/api/ratings` → `{}` (202)
  - `/api/culls` → `{files:{}}` (203)
  - `/api/tracked` → fixed empty bursts (204)
  - `/api/ratetools` → `{on:false}` (213)
  - `/api/blurmeter` → `{on:false}` (214)
  - `/api/autoseedset` → `{on:false}` (215)
  - `/api/root/prepare` → idle, zero counts (216)
  - `/api/sessionlogs` → empty files (217)
  - `/api/engines` → empty engines, wasm box (218)
  - `/api/workers` → computed count, fixed measure idle (219)
  - `/api/scale/config` → `{noise:'matched'}` (220)
  - `/api/caches` → empty sections (221)
  - POST `/api/sessionlog` → `{ok:true}`, no-op (253)
  - POST `/api/ratemode` → `{ok:true}`, no-op (254)
  - POST `/api/ratetools` → fixed `{on:false}` (255)
- Real POST: `/api/marks` (224), which stores marks in the browser store. `/api/root/pick` (256) calls a folder picker if set, else 501.
- `/api/folder` at `web/app/main.js`/`backend.js:79` is a comment reference, not a route.

**3. Native routes, browser coverage**

(a) Answered for real by the browser
- GET `/api/tree`, `/api/folder`, `/api/status`, `/api/thumb`, `/api/prvw`, `/api/full`, `/api/exif`, `/api/marks`: `backend.js:181–197, 205`.
- POST `/api/marks`: `backend.js:224`.
- POST `/api/root/pick`: `backend.js:256`, real only when a picker is set.

(b) Answered with a stub
- GET `/api/ratings`, `/api/culls`, `/api/tracked`, `/api/ratetools`, `/api/blurmeter`, `/api/autoseedset`, `/api/root/prepare`, `/api/sessionlogs`, `/api/engines`, `/api/workers`, `/api/scale/config`, `/api/caches`: `backend.js:202–221`.
- POST `/api/sessionlog`, `/api/ratemode`, `/api/ratetools`: `backend.js:253–255`.

(c) Not answered by the browser (native routes with no entry in `backend.js`)
- Pair Rating: `/api/pair/*` GET and POST (`af_viewer.py:5757`, `6122`).
- Pages: `/log.html` (5731), `/pairs.html` (5753), `/icons/*` (5759).
- Analysis GET: `/api/libview*` (5900–5905), `/api/debug/package` (5907), `/api/subject` (5909), `/api/focusmap` (5911), `/api/lineup` (5913), `/api/blur` (5915), `/api/motion` (5917), `/api/trackcands` (5919), `/api/afring` (5978), `/api/scale` GET (5899).
- Cull: `/api/cull/batch/status` (5960), `/api/cull/folders` (5962), `/api/culls` is a stub above, not here.
- POST writes: `/api/cull`, `/api/cull/pick`, `/api/cull/forget` (6124), `/api/cull/batch`, `/api/cull/batch/cancel` (6126), `/api/root/add`, `/api/root/forget`, `/api/root/recent/remove`, `/api/root/recent/restore`, `/api/root/prepare`, `/api/root/prepare/cancel` (6128–6136), `/api/occluder` (6147), `/api/blurmeter` (6149), `/api/nn` (6151), `/api/engine` (6153), `/api/workers` (6155), `/api/ratemode` is a stub above, `/api/autoseedset` (6161), `/api/caches/reset` (6163), `/api/track` (6165), `/api/motion/anchor` (6169), `/api/autoseed` (6171), `/api/track/undo` (6173), `/api/scale/*` (6174).

unverified: docstrings were not read for `/api/tree`, `/api/folder`, `/api/status`, `/api/tracked`, `/api/ratings`, `/api/caches`, `/api/engines`, `/api/workers`, `/api/root/prepare`, `/api/sessionlogs`, `/api/thumb`, `/api/prvw`, `/api/full`, `/api/exif`, `/api/afring`, `/api/cull/folders`, `/api/cull` GET, so their summaries here come from the dispatch code only.

## 2. The score chain: Python against sharplib

I've mapped the whole per-frame chain from CR3 to the shown S and level. Most of the heavy pixel work is already in sharplib, but four things decide the plan:

- **Not everything compiled is sharplib.** Four steps run in other compiled code: the CR3 decoder crxfast, magpie's own C kernels in `field/native`, turbojpeg, and the YOLO detector runtime. All four reach S.
- **Pure-Python scoring math is about 1,100 lines** (merged, levelv3, cppmodel, diffraction, the Frame Noise chain and the score-time small rules), plus about 700 lines of RAW-step glue.
- **The score is not computed per frame alone.** Every folder load, the noise slope of a frame can come from a pool of other frames of the same settings, and the rank is per burst.
- **sharplib already exports a Fusion Score (`sharp_fusion_*`), but nothing in magpie uses it and it is an older model** (merged14, no level v3). It cannot stand in for merged38 as it is.

Tags: **A** = a sharplib call (export named), **B** = Python/numpy math, **C** = mixed, **N** = compiled but not sharplib. Line counts are code lines from an `ast` pass (no docstrings or comments). "Fallback" means numpy code that only runs when an export is missing.

## 1. Per-frame chain: CR3 to S and level

### 1a. Worker pass (pool, one frame, cached row)

Entry: `af_viewer.py:2939` `af_field.first_pass(pool, cr3compat.work, …)` → `cr3compat.work` (`field/cr3compat.py:407`) → `af_field._work` (`af_field.py:176`) → `boxbackend.analyse` (`field/boxbackend.py:186`).

| Step | Inputs → outputs | Tag | Python math |
|---|---|---|---|
| `fastframe.analyse` (`field/fastframe.py:194`) | path → row dict | C, orchestration | ~112 |
| `fastframe._meta` (`:67`): `cr3.read_cr3` + `fastmeta.get` | CR3 header → exif dict, PRVW/JPEG bytes | N, crxfast `crxfast_read_meta_*` (`field/fastmeta.py:35`) | – |
| `tjdec.header` / `decode_gray` (`fastframe.py:209,262/273`) | JPEG + region → uint8 crop | A/N: `sharp_jpeg_luma` / `sharp_jpeg_decode` when exported (`cppbox.py:385-392,482-488`), else turbojpeg via ctypes | – |
| `meta.af_boxes`, `_use_box` (`fastframe.py:88`), `sharp.region` | maker note → AF box, mode, crop region | B | ~40 |
| `precap.read` (`fastframe.py:243`) | CR3 bytes → precap columns | B (byte parsing) | ~60 of 188 |
| `fastsharp.measures` (`fastframe.py:276`, `field/fastsharp.py:31`) | crop + box → `box_es*`, `ring_es*`, `box_mb`, `box_mb_dir`, `box_es_dirs` | **N + B**: `bk_sharp_pass`, `bk_top_ratios`, `bk_dir_medians` in `field/native/boxkern.c`; statistics in Python; full numpy fallback `sharp.measures` (`field/sharp.py:129`) | 118 (+147 fallback) |
| `LazyBox` as `box_measure` (`boxbackend.py:207`; `fastframe.py:287-289`) | keeps the JPEG crop; writes a stub row | B | ~10 |
| `focus_abs.subject_empty` (`fastframe.py:291`) | → empty `fa_s_*` columns | B | 13 |
| `blurmeter.rate_crop` + `row_cols` / `fast_cols` (`fastframe.py:297-301`) | crop → `blur_px`, `blur_lvl`, … | A `sharp_blur_region` (`cppbox.py:659`, `blurmeter.py:417,484`); numpy `rate()` fallback (172 lines) | ~55 live |
| gdesc / bdesc: `frame._resample_full` / `_resample` (`fastframe.py:310-313`, `frame.py:44-67`) | PRVW grey → 32×22 and 12×12 descriptors (used by `burst.py`) | N: `fk_box_resample_u8` (`field/native/focuskern.c`), else PIL | ~20 |
| `rawgate.add_to_row` (`boxbackend.py:200` → `field/rawgate.py:611`) | path + row → RAW_COLS (`rawgate.py:70-102`) | C | 58 |
| ↳ `rawgate.features` (`rawgate.py:515`) | → RAW Box, lum, td, cx, noise, edge | C | 73 |
| ↳ `_noise_read` (`rawgate.py:213`) | one mosaic read: band, window, Dark Strip, Frame Noise | C | 69 |
|   • `rawcrop.info` / `rawcrop.sensor` (`rawgate.py:233,256`) | → meta, uint16 mosaic | N, crxfast `crxfast_decode_window` (`field/rawcrop.py:220`); rawpy fallback | – |
|   • `rawfeat_cpp.measure_rows` (`rawgate.py:260`) | → Dark Strip columns, black levels | A `sharp_raw_ob_measure` (`rawfeat_cpp.py:198-204,236`) + Python `_digest` | ~35 |
|   • `rawfeat_cpp.ob_variances` (`rawgate.py:273`) | → 4 read variances | A `sharp_raw_ob_variance` (`rawfeat_cpp.py:171`) | – |
|   • `framenoise.estimate` (`rawgate.py:278`, `framenoise.py:124`) | band → a, a_se, contam, b_g | A `sharp_raw_noise_frame` | ~10 glue |
| ↳ `shrink_plan` (`rawgate.py:321`) | → shrink params | B | 17 |
| ↳ `box_features` (`rawgate.py:384`) | → `rb_*`, `rb_es_q75_2p` | C | 24 |
|   • `rawcrop.box_grey_gain` → `box_luma` (`rawcrop.py:914,880`) | → shrunk mosaic, linear luma | N: `crxfast_shrink_hf` (`rawcrop.py:701`), demosaic/luma `fk_luma_mhc_u16` (focuskern, `rawcrop.py:757`); numpy `_luma_np`/`_demosaic` fallback | ~50 fallback |
|   • `rawcrop.tone_m` (`rawcrop.py:815`) | luma → uint8 grey + gain | A `sharp_tone_m` (`cppbox.py:639`); numpy fallback | 21 fallback |
|   • `box_floor_map` → `rawcrop.noise_range_floor` / `noise_patches` (`rawcrop.py:984,937`) + `begate.lut_map` (`begate.py:52`) | → Noise Range Floor map | **C, always Python**: seeded `np.random.default_rng` synthetic patches, crxfast shrink, focuskern luma, numpy sRGB / bin / std. Feeds the stored `rb_es_q75_2p` | ~42 + 11 + 28 |
|   • `cppbox.measure_u8_2p` (`rawgate.py:410`, `cppbox.py:558`) | grey + box + floor → Features, two-pass Box Edges | A `sharp_measure_tiles_nf` (required, `cppbox.py:333-336`); `_two_pass` B (`cppbox.py:549`) | 5 |
| ↳ `rawfeat_cpp.lum_features` (`rawgate.py:536`) | → `lum_r2post`, `lum_z2_log10` | A `sharp_raw_lum_features` (`rawfeat_cpp.py:154-170`); numpy `rawfeat.lum_features` fallback | – |
| ↳ `emptytarget.measure` (`rawgate.py:549`, `emptytarget.py:126`) | → `raw_td` (11 numbers) | A `sharp_raw_empty_target2` (`emptytarget.py:140-143`, `rawfeat_cpp.py:173`); numpy FFT fallback | ~46 fallback |
| ↳ `cutofflib.read` (`rawgate.py:557`) + `cut_of` (`rawgate.py:659`, `cutofflib.py:160`) | → `raw_cx`, `raw_cut` | A `sharp_raw_cutoff`; `cut_of` B | 14 |
| ↳ `framenoise.own_ok` / `line_ok` (`rawgate.py:570-572`) | gate for RAW Edge Width | B | 19 |
| ↳ `rawedge.read` (`rawgate.py:577`, `rawedge.py:506`) | → `raw_ew_x`, `s`, `se`, `state` | A `sharp_raw_mosaic_edge_width`. A mask ROI or Border Taper forces numpy `read_numpy` (`rawedge.py:510`), ~277 lines | – |
| `boxbackend.finish_box` (`boxbackend.py:228`) | row → `fa_*` from RAW Box (`cppmodel.raw_fa`), or JPEG box via `cpp_box_measure` → `sharp_measure_tiles` (J5 only) | C | ~15 |
| ↳ `cppmodel.classify_row` (`cppmodel.py:353`) + `diffraction.row_cols` (`diffraction.py:171`) | → `fa_p`, `fa_level`, `diff*` | B. `cppmodel.classify` (`:127`) re-implements the `sharp_classify` export in float32 | ~31 + ~40 |

### 1b. Score-time pass (main process, every folder load, cross-frame)

`af_viewer.py:3759` `B.analyse(df)` → `:3761` `score_target` (`field/score_target.py:148`). The CLI equivalent is `af_field.rescore_merged` (`af_field.py:409`).

| Step | Inputs → outputs | Tag | Python math |
|---|---|---|---|
| `burst.analyse` (`field/burst.py:461`) | rows → burst id, box behaviour, es_rel, verdict inputs | B (pandas) | 378 file |
| `rawgate.score_frames` (`rawgate.py:904`) | table → `mg_p` (=S/100), `mg_level`, `mg_rank`, `mg_cap`, `tg_*`, `rb_sn_ref`, `raw_a_used` | B | 124 |
| ↳ `resolve_noise` → `framenoise.resolve` (`rawgate.py:867`, `framenoise.py:268`) | **cross-frame**: own slope, else the pool of same settings and third-stop f-number, else the model slope | B | ~90 |
| ↳ `row_sn_ref` / `sn_ref_of` (`rawgate.py:115-145`) | a, b_g, full → sn_ref | B | 17 |
| ↳ `target_state` → `emptytarget.decide` / `noise_var` (`emptytarget.py:207,219`) | → empty / noisy / '' | B | 21 |
| ↳ `merged_inputs` (`rawgate.py:770`) | row → feature dict | B | 46 |
|   • `cppmodel.scoring_box` → `raw_level` → `classify` + `diffraction.lib_row` / `tile75` (`cppmodel.py:255,247`) | → `fa_p`, `fa_tile75` | B | ~45 |
|   • `detail_snr_of` → `emptytarget.detail_snr` (`emptytarget.py:243`) | → tdm, tdf | B | 16 |
|   • `cutofflib.coarse_z` (`cutofflib.py:180`) | → c_zc | B | 7 |
| ↳ `merged.burst_explain` (`field/merged.py:577`) | per-burst feature dicts → S, level, caps, u_abs, u_lim, e | B | **364 for merged.py** (`burst_explain` 154, `_box_z` 33, `_j5` 46, stage A/B 30, small rules) |
|   • `motion_smear` (`merged.py:339`) | `box_mb`, `box_es_dirs`, `blur_px` → cap | B. Reads the boxkern anisotropy and the Blur Meter, although `blurmeter.py:35` says "Display only" | 19 |
|   • `levelv3.level_of` / `posterior` / `gate` / `edge_width_u` / `limit` (`levelv3.py:353`, `:263`, …) | → S, state, u | B | ~175 (+86 `breakdown`, display only) |
| ↳ competition rank in burst (`rawgate.py:1035-1041`) | → `mg_rank` | B | 5 |
| `regdetail.apply` (`score_target.py:161`, `regdetail.py:738`) | writes `mg_gd` / `bl_rel`, scores again; no weight in S (`merged.py:13-14`) | B | ~70 |
| `rescore` (`score_target.py:44`): `boxbackend.rescore_row` → `cppmodel.classify_row`; `focus_abs.classify` for legacy rows | → `fa_p`, `fa_level` | B | 57 |
| `source_levels` (`score_target.py:106`): `cppmodel.box_level`, `classify_subject`, `combine` | → `p_*` / `b_*` level keys | B | ~70 |
| `B.verdicts`, `B.summarise`, rank (`score_target.py:163-180`) | → served frames and bursts | B | ~90 |

On the other modules you named:
- **Motion smear** is `merged.motion_smear` (in the table above).
- **lensfloor does not exist.** `l_lens` is only read, never written (`rawgate.py:808-809`, `merged.py:607`). It is always 0.0 at present.
- **focus_abs** reaches S only through `subject_empty` and `classify` for legacy rows.
- **Burst Registration (pass 2)**, `regdetail.run_pass` (`af_field.py:434`, `af_viewer.py:3498`): `rgdlib` calls `sharp_raw_mosaic_green_detail`, `sharp_match_part` and `sharp_raw_mosaic_band_ladder` (A). The `bandladder` formulas are B (~100). It is advisory only.

## 2. Subject path

- **Model.** YOLO11m-seg (`subject.py:71`).
  - Default: `yolo11m-seg.onnx` via onnxruntime (`subject.py:332-407`).
  - Or ncnn on Vulkan with `yolo11m-seg.ncnn.param/.bin` (`det_backend.py:9-23`).
  - Viewer "fast" mode: ncnn fp16, else `yolo11m-seg_int8_mmx.onnx` (`subject.py:210`). That file is not in `models/`; it is presumably in `$MAGPIE_DATA` (inferred).
  - Pre- and post-processing is numpy and PIL: `_letterbox`, the decode in `detect`, `_nms`, `_mask` (sigmoid of coef·proto, PIL bilinear resize) (`subject.py:452-607`), plus `segment_box` and `pick`. About 140 lines, B. The model call itself is N.
- **Flow.**
  1. `af_viewer.py:5025-5026` `subject.segment_box` gives the mask.
  2. `trackjob.subject_cpu` (`trackjob.py:48`) calls `frame.subject_sources` (`frame.py:210`):
     - `subject_cpu.pack_mask` (`:282`) uses A `sharp_sm_mask_cells`, with a numpy fallback.
     - `focus_abs.measure_subject` (`focus_abs.py:733`), C, gives `fa_s_*`:
       - `tile_values` → A `sharp_sm_tile_values` (`focus_abs.py:255`).
       - `outline_points` → A `sharp_sm_outline_points` (`:302`).
       - `_gblur` → N focuskern (`:158`).
       - `_morph` → N focuskern `run_u8` (`:625`).
       - `noise_sigma`, `hf_snr`, `boundary_fit`, `best_zone` stay numpy (~57 + ~90 helper lines).
     - `subject_cpu.mask_features` (`:404`) uses A `sharp_mask_ex` and gives `fa_sm_*`.
  3. `cppmodel.classify_subject` (`cppmodel.py:393`), B, logistic: the Subject Score.
  4. `roi.candidates` (numpy, 149 lines) → `trackjob.roi_job` (`trackjob.py:74`) → `track.measure_zone` (`track.py:2207`) → `track.measure` (`track.py:2024`):
     - This is the same chain as section 1a on the ROI box: Blur Meter, `fastsharp` (boxkern), `rawgate.add_to_row` with window and mask, `finish_box`, `merged_inputs`, `merged.explain` (one frame, `track.py:2175`).
     - The mask forces `rawedge.read_numpy`.
     - The Fusion inputs stay unmasked on the bounding box (`roi_mask 0`).
  5. The Subject target table is scored like the AF target: `subject_target.rows` → `score_target` (`af_viewer.py:3406,3767`).
- The Part Stage (`parts.py`, RTMPose, YuNet and the bird eye-pose ONNX models) is called only from the Pair Rating parts (`af_viewer.py:5585`), not on the Subject path (`roi.py:2-6`).

## 3. Other runtime compute

| Feature | Compute | Tag |
|---|---|---|
| Tracking, `track.py` (~1,800 Python lines) | NCC via `sharp_track_match` / `sharp_track_peaks` (`track.py:118-121`); crawl via `sharp_crawl_at(_dfx)`; landmark via `sharp_patch_step`; Pan Diff via `sharp_pdiff_*` (`motion.py`); anchor via `sharp_ptrack_*` (`anchortrack.py`); the detector (N). The step logic, colour histograms and Lab (`_chist`, `_csearch`, `_lab`), `bg_shift`, merging and resize are numpy | C |
| `trackjob.py` | dispatch only; `measure_box` → `track.measure` | – |
| Blur Scale, `blurscale.py` (452 lines) | numpy/Pillow swatches, FFT disc blur, patterns, noise model; rating UI only | B |
| Focus map, `focusmap.py` | `cppbox.measure_u8` → `sharp_measure` per chunk (`focusmap.py:67-74`); grid and features in Python (~60); numpy fallback | C |
| Inspector, `libview.py` (975 lines) | `sharp_measure_debug` (`cppbox.py:451-454,752`), `sharp_mask_ex` debug, `merged_view`; numpy layers (gauss blur, texture/detail maps, PNG palettes) | C |
| `burst.py` | grouping, box behaviour, frozen box (gdesc), focus distance / DoF (`optics.py`), es_rel, verdicts, summaries in pandas | B |
| rawcrop / demosaic | crxfast decode and shrink (N); `luma` / `demosaic` via focuskern (N) else numpy; `tone_m` A; `bayer_notch` numpy FFT (display only) | C |
| Denoise view, `denoise.py` | `sharp_raw_denoise_grey` | A |
| Motion / Pan Diff, `motion.py` | `sharp_pdiff_*`; view only | A |

## 4. Version constants

| Constant | Value now | Where |
|---|---|---|
| `CACHE_V` | `'c32'` + `rawcrop.shrink_tag()` + `begate.tag()` + `bordertaper.tag()`; all three tags are `''` when shipped (`rawcrop.py:96-99`, `begate.py:42-44`, `bordertaper.py:43-45`), so effectively `'c32'` | `af_field.py:67-69`; cache key `af_viewer.py:551` |
| `merged.MODEL_V` | `'merged38'` + `levelv3.TAG`; by default `'merged38+v3:split,content,ew,smear,unmeas,diffr,rd'` | `merged.py:204-205`, `levelv3.py:72-74` |
| `cppmodel.MODEL_V` | `'lib3g16h'` (stored as `lib_model`; `boxbackend.compatible` checks it) | `cppmodel.py:44`, `boxbackend.py:274` |
| `focus_abs.MODEL_V` | `'fa4h'` (`'fa4g'` with `MAGPIE_WRONGPART`) | `focus_abs.py:132` |
| `subject.MODEL_V` | `'s4'`; `version()` adds the model tag and `'+fast'` in fast mode, the viewer's default | `subject.py:203-204,224-234` |
| `SM_V` | `'m8'`; `sm_version()` gives `'m8n'` because `REJECT=False` by default | `subject_cpu.py:29,34,399-401` |
| `GATE_V` | `'g27'` + the same three tags, so `'g27'` | `rawgate.py:38-39` |
| `CAL_V` | not defined: retired with the Noise Anchor; it survives only in comments (`rawgate.py:46`, analysis-scripts) | – |
| track `VERSION` | `'t37'`; `version()` adds `det_tag()` | `track.py:80,337-349` |

Related constants:
- Other version constants: `RGD_V 'rgd7'` (`regdetail.py:76`), `BL_V 'rb1'` (`bandladder.py:36`), `SCORE_V 'ps14'` (`pairscore.py:30`), `MOTION_V 6` (`motion.py:53`), `SCALE_V 'v2'` (`blurscale.py:38`).
- ABIs: sharplib ABI 4 (`cppbox.py:20`, `core.h:24`); crxfast ABI 2 (`rawcrop.py:69`).
- Composite keys: `tracked_stamp` (`af_viewer.py:4083-4105`); the session log versions (`af_viewer.py:8940-8946`).

## 5. ../sharplib

- **Build.**
  - CMake ≥ 3.24, `project(sharp CXX)`, C++17 by default (`CMakeLists.txt:12-28`), shared library (`:79`).
  - imgcore is fetched with FetchContent, pinned to commit `bec5728` (`:15-22`), and linked PUBLIC (`:105`).
  - turbojpeg is optional (`:35,141-150`). `-ffp-contract=off` comes from `imgcore_strict_fp` (`:98-103`).
  - Emscripten branch: scalar only, no AVX units (`:41-42`).
- **C ABI headers.**
  - `include/sharp.h` includes 31 domain headers in `include/sharp/*.h` (`sharp.h:16-46`).
  - `core.h` holds `SHARP_API` (`:13-18`), `SHARP_ABI_VERSION 4` (`:24`) and the struct IDs 1-56 (`:56-111`).
  - The status and image types (`ic_status`, `ic_image`) come from `imgcore/imgcore.h` (`CMakeLists.txt:104`).
- **Exports.** 108 `sharp_*` functions. `nm -D` on `build/libsharp.so` and a `SHARP_API`-anchored header grep give the identical list. That build dates from Nov 25, older than `CMakeLists.txt` (Dec 7).
  - abi / isa: `sharp_abi_version`, `sharp_struct_size`, `sharp_get_isa`, `sharp_set_isa`, `sharp_isa_available`, `sharp_isa_name`, `sharp_last_error`, `sharp_profile_ms`, `sharp_level_name`
  - measure: `sharp_measure`, `sharp_measure_tile`, `sharp_measure_tiles`, `sharp_measure_tiles_nf`, `sharp_measure_tiles_tp`, `sharp_measure_jpeg`, `sharp_measure_cr3`, `sharp_measure_cr3_batch`, `sharp_measure_debug`, `sharp_measure_mask`, `sharp_free_debug`, `sharp_classify`
  - model: `sharp_model_default`, `sharp_model_get`, `sharp_model_set`, `sharp_model_legacy`
  - jpeg / cr3: `sharp_jpeg_luma`, `sharp_jpeg_decode`, `sharp_jpeg_size`, `sharp_cr3_jpeg`, `sharp_tone_m`, `sharp_u8_percentiles`, `sharp_blur_region`
  - subject / mask: `sharp_subject_rgb`, `sharp_subject_rgb_hybrid`, `sharp_subject_rgb_seeded`, `sharp_subject_dfx_rgb`, `sharp_mask_ex`, `sharp_mask_debug`, `sharp_sm_tile_values`, `sharp_sm_outline_points`, `sharp_sm_mask_cells`, `sharp_sm_points_take`, `sharp_sm_points_free`
  - RAW: `sharp_raw_lum_features`, `sharp_raw_ob_variance`, `sharp_raw_ob_measure`, `sharp_raw_noise_a`, `sharp_raw_noise_frame`, `sharp_raw_noise_frame2`, `sharp_raw_empty_target`, `sharp_raw_empty_target2`, `sharp_raw_cutoff`, `sharp_raw_mosaic_edge_width`, `sharp_raw_mosaic_gated_cross`, `sharp_raw_mosaic_green_detail`, `sharp_raw_mosaic_band_ladder`, `sharp_raw_mosaic_heat_edge`, `sharp_raw_mosaic_heat_green`, `sharp_raw_mosaic_split_green_steepness`, `sharp_raw_split_green_steepness`, `sharp_raw_denoise_grey`, `sharp_dn_params_default`
  - heatbox: `sharp_heatbox_edge_map`, `sharp_heatbox_detail_map`, `sharp_heatbox_noise_map`
  - match / eye / patch: `sharp_match_part`, `sharp_eye_detect`, `sharp_head_step`, `sharp_patch_saliency`, `sharp_patch_step`
  - tracking: `sharp_track_match`, `sharp_track_peaks`, `sharp_track_peaks_mt`, `sharp_crawl_at`, `sharp_crawl_at_dfx`, `sharp_defocus_map`, `sharp_defocus_params_default`, `sharp_defocus_cue_default`, `sharp_motion_mh`, `sharp_mh_params_default`
  - klt: `sharp_klt_open`, `sharp_klt_push`, `sharp_klt_finish`, `sharp_klt_get`, `sharp_klt_close`, `sharp_klt_params_default`
  - pdiff: `sharp_pdiff_open`, `sharp_pdiff_push`, `sharp_pdiff_finish`, `sharp_pdiff_get`, `sharp_pdiff_map`, `sharp_pdiff_residual`, `sharp_pdiff_seed`, `sharp_pdiff_seed_auto`, `sharp_pdiff_threads`, `sharp_pdiff_close`, `sharp_pdiff_params_default`, `sharp_free_blob`
  - ptrack: `sharp_ptrack_open`, `sharp_ptrack_run`, `sharp_ptrack_close`, `sharp_ptrack_params_default`
  - fusion: `sharp_fusion_score_single`, `sharp_fusion_score_burst`, `sharp_fusion_burst_cache_create`, `sharp_fusion_score_burst_cached`, `sharp_fusion_burst_cache_free`, `sharp_fusion_weight_at`
- **The existing Fusion Score export is stale.**
  - `include/sharp/fusion.h` and `src/fusion.cpp` (517 lines, labelled "merged14 / CADG", `fusion.cpp:2`) are not bound anywhere in magpie (grep for `sharp_fusion` is empty).
  - `sharp_fusion_input` (`fusion.h:12-23`) has only sn_ref, fa_p, fa_tile75, x_E, es_n50, tdf, tdm, airy and box_src.
  - It lacks `ew_s`, `ew_se`, `ew_state`, `raw_cut`, `c_zc`, `lum_z2_log10`, `fa_tiles`, the smear inputs and `l_lens`, and has no level v3.
- **SIMD abstraction.** `src/simd.h` (369 lines) is one `VF` type per level: scalar (N=1), AVX2 (N=8), AVX-512 (N=16), NEON (N=4) (`simd.h:1-15`).
  - Kernels are written once in `.inl` files and compiled per ISA unit (`CMakeLists.txt:61-65`).
  - NEON is used only by `vecops_neon.cpp`.
  - Runtime dispatch is imgcore's `ic::best_isa` / `isa_available`, overridable with the `SHARP_ISA` env var (`api_measure.cpp:7,28-40`).
  - Intrinsics are also included directly in `ptrack_ops_impl.inl`; `jpeg_luma_core.cpp:197` uses compiler builtins.
- **Dependencies beyond imgcore and the C++17 standard library.**
  - `find_package(Threads REQUIRED)` is unconditional, including under Emscripten (`CMakeLists.txt:138-139`).
  - The thread pool is imgcore's: `std::thread` only, no OpenMP (`imgcore/include/imgcore/pool.hpp:7,39`), with no Emscripten guard (grep empty).
  - `ic::parallel_for` call sites: `api_measure.cpp:683`, `track.cpp:187,204`, `rawfeat_impl.inl:162`, `denoise_impl.inl:234`.
  - Direct `<thread>`: `pdiff_core.cpp:37`, `denoise_impl.inl:26`. `thread_local` scratch is widespread (`rawedge.cpp:232`, `rawcutoff.cpp:77`, `greendetail.cpp:104`, …).
  - Vendored pocketfft: `src/third_party/pocketfft/pocketfft_hdronly.h`. Optional turbojpeg (`api_measure.cpp:507`, `jpeg.cpp`). No OpenMP anywhere.
  - Inferred: a WebAssembly build needs `-pthread` (SharedArrayBuffer, cross-origin isolation) or a single-thread path in the imgcore pool.
- sharplib's own `CLAUDE.md` is stale: it names `src/sharp.cpp`, which does not exist, and says "no dependencies" although imgcore is required.

## What else must move for WebAssembly (beyond the Python)

These are the compiled pieces that are not sharplib:
- **crxfast:** decode window, shrink, metadata.
- **`field/native/boxkern.c`:** `bk_sharp_pass`, which feeds `box_mb` and `box_es_dirs` into the smear cap.
- **`field/native/focuskern.c`:** luma/demosaic, box resample, gblur, run_u8.
- **turbojpeg:** unless `sharp_jpeg_luma` / `sharp_jpeg_decode` cover it.
- **onnxruntime / ncnn:** the YOLO detector.

`web/README.md` says the browser build already has crxfast in WebAssembly and scores nothing yet.
