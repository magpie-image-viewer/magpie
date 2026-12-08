# Handoff: browser port step 3, the Fusion Score (2026-12-08)

Branch web-score-3 (worktree .claude/worktrees/web-score-3), stacked on web-frame-2b (still waiting for eagle-2a and
woodpecker-4a; merge web-frame-2b first, then this). Plan: notes/2026-12-07-browser-port-spike.md section 13; step 2b:
notes/2026-12-08-browser-2b-handoff.md. Owner: "Continue iterating, port more functionality ... Get it over the finish line."

## Done

- f4b60a2 web/engine/score.cpp: rawgate.score_frames in plain C++17 (framenoise.resolve, row_sn_ref, emptytarget.decide /
  detail_snr, cutofflib.coarse_z, cppmodel.classify in float32 with diffraction.lib_row / tile75, merged.burst_explain's main
  path and J5, levelv3.level_of with every part on, the competition rank). Flat ABI: one row of doubles a frame
  (mw_score_fields), JSON out with the why texts as codes. web/tests/score_check.py (native .so, ctypes, same process):
  constants and all 750 U_GRID values; level_of on every scoring call and 20000 generated inputs (every branch reached);
  score_frames on f300 / mixed / edge and a mutated copy (J5 j5raw / j5noise, Empty Target, nodata, pool and slope noise).
  Negative control: 137/300 rows differ.
- 081614c web/app/score.js + scorewasm.js (build.sh), backend.js scores the folder on the page's thread, main.js loads it;
  score.cpp also gives diffraction.row_cols and memoises level_of; rows.js sensor_diag (optics.sensor_diag_of; without it
  airy was 0). web/tests/score_js_check.mjs (wasm through score.js vs ref_score.py): 761/761 rows.
- c0037e6 api_check.mjs compares every scored column, the levels dict and the scored burst columns with the native reply:
  all checks pass on f300, bif, card2 and diag (619 frames) against native viewers run with SHARP_ISA=scalar and
  --detector off (fixtures magpie-data/browser-port/real/fx-*-sc/), on the SIMD128 engine (site-3).
- page_check.mjs in Chrome: all pass; the Library shows levels (screenshot magpie-data/browser-port/shots-3/1-library.png).
- woodpecker-5 briefed on the scoring UI / API (site-3, port 8112); its report is pending. site-3 was rebuilt under it at
  08:12, 08:47 and 09:2x (a82e017, 8c747c2, f742f0e); it was told about the first two and asked for screenshots of the
  PRE line and the burst summary.
- a82e017 pre-capture (web/app/precap.js), 8c747c2 the burst analysis columns (web/app/analyse.js), f742f0e RFLensType
  kept in the row and Python float parsing in score.js (found by the bodies fixture: 4395344419.cr3 lost its motion smear
  cap), e550354 docs, then api_check: a frame skipped as rawpy must be rawpy in REF (all 7 are, all EOS R).
- State: api_check passes on five folders (f300, bif, card2, diag, calibration/bodies: 840 frames, eight bodies);
  coverage over them: ref_scope burst 437 / optics 255 / style 146 / folder 2; verdict sharp, soft, motion, bg, nodata,
  lost all reached; frozen 36, jump 19, fd_rev 6. Not reached: the JPG / ORF focus-distance lag.
- web/app/precap.js: field/precap.py (read and annotate); the worker adds pc_on / pm_gap to the row, the backend serves
  frames[].precap. api_check compares precap: same on all four folders (221 pre-capture frames on f300, press index 15 /
  11 / 17 / 0 / none); page_check logs the real worker's precap (R52_0214.. 0/15, 1/15, ... as native).

This is a port with parity, not a model change: no version constant, no Order Stability table (the reply equals native's).

## Reviews and merges (2026-12-08, later)

- eagle-2a: e900380 CHANGES; its findings 1 (a RAW Edge Width IC_E_SMALL failed the frame) and 2 (the no-left-margin
  text) are fixed in 0706c59 on web-frame-2b; f02667e and f02667e..4f7707a PASS. frame_check on the scalar build after
  the fix: 381/381 files identical (f300, mixed, edge). The tag-black fallback is confirmed by reading the code only.
- woodpecker-4a: site-simd at abf00ce, 27 PASS, 0 FAIL.
- Merged: web-frame-2b into magpie main (de0baf5); sharplib wasm-simd128 into sharplib main (bfee2fd; native rebuilt,
  ABI 4, avx512).
- woodpecker-5 on web-score-3:
  - c0037e6 scoring data: 300/300 the same as native.
  - 8c747c2 pre-capture and burst summary: PASS.
  - FAIL: /api/libview/rows answered 404 and its error text showed in the Info panel. Fixed in b3d9117: the route
    answers {unavailable}, and the page shows "Evidence: not in the browser version yet"; page_check screenshots it.
  - WARN: several BEST frames per burst on ties at S=100. This is the native page and the owner's rule (rank = S,
    ties share rank 1), not a port issue.
  - WARN: no buffer tint on the filmstrip. Native page code too: the tint is on the Info panel strip.
  - Still asked of it: the f742f0e build on the bodies folder in Chrome. web-score-3 merges after that.
- woodpecker-5's Chrome timings: 300 frames from upload to all levels in 81-91 s (one run 31.8 s), with other
  agents' Chrome running on the machine.

## Not ported yet (next, in this order)

1. (done: precap)
2. (done: web/app/analyse.js; api_check compares 47 frame columns and the 18 burst keys, same on all four folders;
   no frame or burst key of the native reply is missing now. Not reached by the fixtures: ref_scope JPG/ORF lag; 'folder' is reached by the bodies fixture.)
   A sixth fixture, the mixed-body folder calibration/bodies (8 bodies, 221 frames; real/fx-bodies-sc), found two
   gaps, both fixed: RFLensType (the es reference's lens key) is kept in the browser row, unserved; score.js read
   box_es_dirs and raw_td with JS Number, which rejects 'nan', where Python's float accepts it (4395344419.cr3 lost
   its motion smear cap). All checks pass on the five folders; 7 frames native reads with rawpy (EOS R and two other
   files in a CRX layout crxfast does not decode) are named by api_check as expected to differ.
   Was: The burst analysis columns of burst.analyse (box_geometry, box_behaviour, focus_distance, focus_scores: verdict, es_rel,
   es_ref, floor, frozen, jump, kind_flip, fd_rev, dof_mm, mag, coc_mm, ...) and the 18 burst summary keys they feed
   (api_check prints "burst keys the browser does not produce yet: 18 of 56").
3. PARKED (2026-12-08): no frame of the five fixtures (840) is rated by J5 natively, so no fixture can check a port; it
   would change only frames the browser cannot read the RAW of (7 rawpy frames of the bodies folder: J5 instead of
   unsure) and boxes under 32 px. Scope found: cppbox.measure_u8_2p is sharp_measure_tiles (already called by
   rawframe.cpp for the RAW Box) on the JPEG grey crop (fastframe: box + 32 px margin, union with the descriptor region,
   x0/y0 even), then cppmodel.row_features / lib_level and classify_row; check with a ref script that calls
   boxbackend.cpp_box_measure per frame. The better fix for the rawpy frames is crxfast decoding their layout (an
   owner decision: the EOS RP layout stays on rawpy by rule). Original item: The JPEG box of a frame with no RAW Box (boxbackend.cpp_box_measure: lib_* and legacy_fa): J5's input for rawpy-only
   bodies, boxes under 32 px and failed decodes; today such a frame reads nodata / unsure in the browser.
4. The subject stage (detector), Burst Registration (gd_z, bl_rel: advisories, no weight), the Library View breakdown
   (levelv3.breakdown, mg_ex): later.

## How to run the checks

See web/README.md, Checks. Reference rows: magpie-data/browser-port/sc3/ (ref_score.py on real/sc/frame-*.jsonl, with
--mutate for *-mut). Native fixtures: real/fx-{f300,bif,card2,diag}-sc/ (folder.json, status.json; the other route
replies copied from the older fx-*).
