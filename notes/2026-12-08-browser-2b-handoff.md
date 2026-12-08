# Handoff: browser port step 2b, the RAW columns (2026-12-08)

Branch web-frame-2b (worktree .claude/worktrees/web-frame-2b), on main 68288ff. Plan: notes/2026-12-07-browser-port-spike.md
section 13.2. Owner: "Go with the next steps." (2026-12-08). Step 2b is split in two branches-in-one (each its own gate):

- **2b-1**: geometry (rawgate._box: af_mode single only, else raw_gate stays unset), window decode (crxfast), Dark Strip
  (sharp_raw_ob_measure via rawfeat_cpp.measure_rows; black reordered (blk0, blk1, blk3, blk2)), read variances
  (sharp_raw_ob_variance), Frame Noise (sharp_raw_noise_frame; framenoise.own_ok / line_ok are pure Python
  thresholds), RAW Detail (sharp_raw_lum_features, mean_exact), Empty Target (sharp_raw_empty_target2, pack = repr of
  11 floats), Spectral Cutoff (cutofflib.square + sharp_raw_cutoff + cut_of over 40 bins in float64 + pack = repr of
  side, mask flag, S x40, V x40), RAW Edge Width (sharp_raw_mosaic_edge_width when edge_ok = own_ok or (line_ok and
  contam >= 0.85)). Columns: raw_a, raw_a_se, raw_bins, raw_mw (0.5 (mean G1 + mean G2)), raw_bg, raw_contam,
  raw_nbits, raw_full (white - black[1]), raw_dec, raw_gate, raw_why, raw_gv ('g27'), raw_td, raw_cx, raw_cut,
  lum_r2post, lum_z2_log10, raw_ew_x / s / se / state / core / share.
- **2b-2**: the RAW Box (rawgate.box_features): box_region (RB_MARGIN 32, even origin), shrink plan
  (rawgate.shrink_plan; BOX_SHRINK 1.0), rawcrop.shrink_box (margin 18, origin & ~3), full decode + crxfast_shrink_hf,
  luma (fk_luma_mhc_u16; wy = [0.299, 0.587, 0.114] @ rgb_cam in float32; gain = wb / (white - mean(black)) float32),
  sharp_tone_m (with_gain), Noise Range Floor (noise_patches + noise_range_floor, rawcrop.py:937-993: draws done, see
  below; float64 pairwise mean / std of 40 x 40 patches; np.power for the sRGB gamma (libm or SVML: check)),
  begate.lut_map (2 x 2 mean, rint, LUT gather), sharp_measure_tiles_nf (tiles 120 and 240, two-pass q75 geometric
  mean), the under-32 px early return (rb_rc E_SMALL), and the no-shrink branch (pruned decode, no floor).
  Columns rb_* (RB_KEYS: es_c50, es_n50, ob_q25, ob_med, ob_n, tiles_c, hf_n, tx_ok, p_tex, es_q75, noise_sigma,
  tiles), rb_rc, rb_es_q75_2p, rb_ms.

Done on the branch: web/engine/nrfdraws.h, numpy's PCG64 + float32 ziggurat from the state numpy's SeedSequence gives
20261027 (state / inc read from numpy 2.5.4), tables from numpy v2.5.4 ziggurat_constants.h (BSD-3). All 147,456 draws
(9 levels x 4 planes x 64 x 64) bit-equal to numpy in gcc, clang and wasm (sha16 43a8c473ac86911b) after one fix:
musl's log1pf is 1 ulp off on 2 of the 35 tail draws, so log1p in double rounded to float is used. Scripts:
magpie-data/browser-port/scripts/nrf_dump.cpp, nrf_cmp.py, nrf_diff.py. To add: a canary of numpy's draw hash
(numpy does not promise a stable stream across versions) and the section 13 text (it said "a fixed table").

Reference coverage (bx refs: f300 300 + mixed 80 + edge 1 = 381 rows): 335 single rows with raw_gate on (332 crxfast,
3 rawpy: R100/2608197547, R100/8302531314, bodies/273A9506: known difference, list by path), 46 multi / none rows
without RAW columns; raw_ew_state edge 291, texture 40, '' 4; raw_cx empty 72 (cutoff too small), rb_es_q75_2p empty
59. Tool: magpie-data/browser-port/scripts/tab_raw.py.

Advisor (before code): glue in C++ against the sharplib / crxfast headers (sharplib/include/sharp/rawfeat.h,
rawcutoff.h, rawedge.h, measure.h; crxfast/include/crxfast.h); harden web/tests/ref_frame.py first (fail if native
left the compiled path: native._luma_ok, has_* flags, raw_gv g27; emit stage intermediates: window coords + hash of
the decoded window, measured black, read variances, luma weights / gain as float32 bits, hashes of the shrunk mosaic,
luma and grey, the 256-entry floor); regenerate the refs at the new base; one repr(float) formatter unit-tested on
1e-5, 1e16, 1.0, -0.0, nan and a subnormal; check the literal 0 of crxfast_decode_window and the 1.0 of
sharp_raw_lum_features in the headers; exclude raw_ms / rb_ms; extend backend ROW_ONLY for columns the native
folder reply lacks; eagle reviews both parts (stored readings), woodpecker the row change.

Inventory with path:line: the code-io report of 2026-12-08 (kept in the session; the essentials are above).

## 2b-2 done (2026-12-08)

web/engine/rawframe.cpp raw_box: rawgate.box_features with shrink_plan, called where features() calls it (after the
Frame Noise, before the RAW Detail; an Unavailable from it fails the row). Orders copied from numpy and checked:
float32 mean of the 4 black levels and float64 add.reduce are the identity 0 plus numpy's pairwise sum
(magpie-data/browser-port/scripts/np_order.py: 3000/3000 and 300/300 std of 40 x 40 patches); numpy.interp from
compiled_base.c (v2.5.4); rgb_cam from params.js inv3; the luma weights summed in order in float32. The Noise Range
Floor runs only with a shrink plan (noise slope a > 0, read variances finite); the no-shrink branch is the pruned
decode with no floor. web/tests/nrf_canary.py checks numpy's draws (sha16 43a8c473ac86911b).

Parity (frame_check, --tol 1e-11 on LIBM_KEYS, every rb_* exact but rb_es_q75_2p (log2 / pow: LIBM)): SHARP_ISA=scalar
native rows f300 300/300, mixed 80/80 (3 rawpy known differences), edge 1/1; --shift 0/80; Chrome 80/80 (median
180 ms a file, one worker). Against native on its default AVX-512 path, rb_noise_sigma, rb_hf_n, rb_p_tex, rb_es_n50,
rb_ob_med, rb_es_c50 differ by up to 3.6e-5 relative on 36 of 62 frames (ISA float sums; rules: bit-identical across
ISA paths not required); api_check compares rb_noise_sigma (the one rb column in the native reply) within 1e-5 for
that reason. api, rows (300 frames, 0 mismatches), engine (300), sharp_smoke and page checks pass.
Stage check (advisor, after f02667e): the end-to-end rb_* columns cannot see the Noise Range Floor wherever 8 sd stays
under the library's 40-level floor, and above it a small error rarely flips a candidate. web/tests/ref_rawbox.py +
rawbox_check.mjs compare tone gain bits, the scoring grey, the synthetic mosaic, its luma and toned grey, and the 256
floor values bit for bit. They found a real bug that f02667e's 380 exact frames hid: in noise_patches d and sd are numpy
float64 scalars, so (NEP 50) black + d + draw * sd is summed in float64; the port summed in float32 and rounded 13-24 of
the 147,456 synthetic samples differently per frame (negative control: scripts/nrf_f32_control.py). Fixed; now all
stages equal on 24 f300 + 30 mixed frames (23 with a floor value above 40, one without a shrink plan).

Speed (frame_check --debug, Node, one thread, f300 median ms): decode 162, RAW Box measure 33, edge 8.5, lum 5.4, NRF
4.2, tone 3.9, empty 4.0, noise 2.9, luma 2.7, cutoff 2.2, dark 0.4. The decode is crxfast's own: native takes 114 ms
median on the same windows with one thread (scripts/decode_bench.py), so wasm costs only 1.3x; CRX lines decode in
sequence, the window reaches the Frame Noise band, and native hides it with 4 plane threads. No cheap per-frame win:
throughput comes from one engine worker per core. Threads inside a frame (wasm pthreads, COOP/COEP from the Service
Worker) would cut latency, not throughput.

## Box Edges with SIMD128 (2026-12-08)

On one core, sharp_measure_tiles_nf on the same 60 RAW Box greys took 29.4 ms native AVX-512, 74.2 ms native scalar and
75 ms in wasm (scripts/measure_bench.py): the -msimd128 auto-vectorisation gained nothing. sharplib branch
wasm-simd128 (worktree sharplib/.claude/worktrees/wasm-simd128, commit e180269) adds SHARP_ISA_LEVEL 4, a WebAssembly
SIMD128 VF (NEON as the template), and kernels_wasm128*.cpp, picked in an Emscripten build (SHARP_WASM_SIMD, ON).
Native is unchanged (ctest 43/43). Result: the measure's median falls from 33.4 to 15.7 ms (f300, Node); the RAW half
from about 254 to 236 ms (decode dominates). Against scalar, counts and es_q75 / es_q75_2p are unchanged; reductions
differ as AVX-512's do (hf_n 7.4e-5, p_tex 3.6e-5, the rest under 1.5e-6 relative). Checks: frame_check --isa-tol 2e-4
f300 300/300, mixed 80/80, edge 1/1 (scalar refs) and mixed 80/80 against the AVX-512 refs; Chrome 80/80; api, rows,
smoke and page checks pass. SHARP_WASM_SIMD=OFF still builds the bit-identical scalar engine (mixed 80/80 exact).

## State at the end of 2026-12-08 night and next steps

- Branch web-frame-2b: e900380 (2b-1), f02667e (2b-2), 4f7707a (stage check + float64 fix), abf00ce (SIMD build). Waiting
  for eagle (eagle-2a: both 2b commits) and woodpecker (woodpecker-4a: the reply change on site-simd). Merge after both.
- sharplib branch wasm-simd128 (e180269, worktree sharplib/.claude/worktrees/wasm-simd128): merge into sharplib main
  together with web-frame-2b (magpie's build.sh passes SHARP_WASM_SIMD; with sharplib main the option is ignored and
  the engine is scalar).
- Step 3 (score math), with 2c folded in (finish_box: fa_* from raw_fa, fa_p / fa_level from classify_row, which reads
  mg_* once scored; diffraction.row_cols). Reference: the native viewer's /api/folder reply (fixtures under
  magpie-data/browser-port/real/fx-*/folder.json: mg_p, mg_rank, mg_level, mg_uabs, mg_e, mg_cap, mg_why, mg_airy,
  tg_*, diff_*, level, rank, levels) on the first-pass rows; for exact work regenerate them with SHARP_ISA=scalar and the
  detector off (classify_row vetoes on subject columns). Read rawgate.score_frames (904-1049), merged_inputs and
  resolve_noise (679-900), merged.burst_explain (577), levelv3 (353-398 level_of), framenoise.resolve (268) for the
  cross-frame inputs before shaping the call. Port finish_box's else-branch too (JPEG box level for frames with no RAW
  Box: rawpy-only bodies get their level from cpp_box_measure). Code: C++17 with no dependencies (web/engine/score*.cpp
  first, sharp_score_* in sharplib once the call is shaped); native is not switched until its rows are identical.
- Speed: done for now (decode dominates; see above). Remaining venues: SIMD128 for rawfeat / rawedge / rawcross
  (about 18 ms of 236), wasm pthreads for latency only.
- Parked sharpness work (Box Edges range correction, frame_noise2, Box Edges line refit): changes stored readings,
  needs the owner's decision and the Order Stability table; not started.
