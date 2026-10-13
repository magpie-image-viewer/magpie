# Registered Green Detail: production spec (eagle, 2026-10-15)

Status: **adopted by magpie on 2026-10-15** after the user's decision ("What's the problem with using pair ratings? ...
The aligning just helps us determine what's the sharpest sample of a given zone ... Stop thinking of AF zone sharpness vs
subject zone sharpness."). One zone per burst, registered through the burst; the Pair Rating picks are valid ground truth;
the low registration share on the 854 and near-miss sets is not a blocker.

Labels: **human** only (P = the user's Pair Rating picks as the pair scale of `r1-weights/frames_u.csv`, picks-5;
G = the 854-set grades; N = the near-miss `user_grade`). No agent labels anywhere in this note.

Sources: `notes/2026-10-15-weak-spots-ranking.md` (sections 4 and 5), `notes/eagle/KNOWLEDGE.md` 5r, the reference code
`notes/eagle/proto/2026-10-15-rgd-reference.py` (this spec's algorithm, checked equal to the 2026-10-15 run on all 377 P
frames), the scoreboard `analysis-scripts/nn/ladder.py`. Scratch: `$MAGPIE_DATA/_scratch/rgd-spec/` (golden table
`golden_P.csv`, scoreboard `ladder/ladder.txt`).

## 0. Answer in five lines

- Green Detail (`gd_z`) is the noise-debiased in-band fine-detail power of S = G1 + G2s on a 480 px crop, in units of its
  own noise power. Numpy is fast enough (30 ms per crop); no sharplib export is needed for the first version.
- Burst Registration finds the same 480 px of scene in every frame of a burst (template from the highest-p frame's AF box,
  `pairs.match_part`, score >= 0.7 and ncc >= 0.5). A frame that does not register keeps merged11 alone.
- The term: logit p = logit p_base + 2.19 x_rel, x_rel = ln(max(gd_z, 0) + 0.1) minus its burst median over the registered
  frames. On P: pair accuracy 0.760 to 0.779, +0.018 [+0.006, +0.033]; sharp-cut reach 0.658 to 0.724 at purity 0.894 to
  0.903.
- It runs as a new burst pass after pass 1 in both af_field and the viewer, cached per burst in `regdetail.json`; about
  0.2 s per frame on one core in numpy, so 3-5 min for a 7000-frame shoot on 8 workers (to be measured in step S9).
- Version: `merged.MODEL_V` `merged11s` to `merged11r`; new `regdetail.RGD_V` `rgd1`. `CACHE_V`, `GATE_V`, `SM_V`,
  `track.VERSION`, `pairs.VERSION` do not change.

## 1. Green Detail reading

### 1.1 Observation model

Two green planes of the RGGB mosaic, G1 at sensor (2i, 2j+1) and G2 at (2i+1, 2j) (the real offsets come from the file's
CFA phase, `rawedge.planes_of`). Each sample: g = B(x) + n, with B the scene after lens, defocus, motion, OLPF and pixel
aperture, and n independent noise with var = a m + b (DN^2; m the signal above black, a the Frame Noise slope, b the green
read variance of the Dark Strip). Blur lowers the in-band fine-detail power of B; the noise power is known per px. So the
noise-debiased fine-detail power over the noise power is a blur reading whose noise bias is removed (not a G1 x G2 cross
product: the bias is removed by the model, so a model error of d (relative) moves gd_z by about -d).

### 1.2 Algorithm (sensor px unless stated; plane px = 2 sensor px)

Inputs per frame: the CR3 path; the registered crop origin (x0, y0), side CROP = 480, both even; the noise line (a, b);
`rawcrop.info(path)` (measured, for the CFA phase, the measured black levels, white and crop area).

1. Decode the sensor window [x0 - 32, x0 + 512) x [y0 - 32, y0 + 512) (`rawcrop.sensor`; only the green planes are needed:
   `plane_mask` 6 gives G1 and G2 equal to a full decode, checked on 10 frames).
2. `rawedge.planes_of(win, ph, origin, black)`: black-subtracted planes G1, G2 (DN) and the G2 grid offset `off2`
   (plane px, each +-0.5).
3. G2s = `aliasmap.g2_on_g1(G2, off2)` (separable 16-tap Lanczos half-px shift, reflect padding).
4. S = G1 + G2s; hpS = S - Gauss(S, sigma 1 plane px) (separable, radius 3, reflect padding).
5. m = max(box5(S / 2), 0) (5 x 5 box mean); v = a m + b; var_hp = v (1 + gs) g_hp with gs = (sum h^2)^2 of the shift
   taps (`aliasmap.noise_gains()[0]`) and g_hp = 1 - 2 g0 + sum g^2 of the 2-D Gaussian (the white-noise gain of the
   high-pass).
6. ok = no px of G1 or G2 above 0.9 (white - max(black)) within a 9 x 9 neighbourhood (box9 of the clipped mask == 0).
7. Cut 16 plane px from every side (the filters' reach). Tile the rest in 16 x 16 plane px tiles; a tile counts when more
   than half of its px are ok. Fewer than 4 tiles: no reading.
8. Over the ok px of the counted tiles: E_S = sum(hpS^2 - var_hp) / n_ok (DN^2), var_mean = sum(var_hp) / n_ok (DN^2),
   **gd_z = E_S / var_mean** (dimensionless). Also keep E_S, var_mean, ok_share and the tile count.

Reference code: `green_detail()` and `region_gd()` in `notes/eagle/proto/2026-10-15-rgd-reference.py`. It is the
2026-10-14 Alias Meter's `alias_maps` + `readings` reduced to the Green Detail part; on all 353 registered P frames it
gives exactly the 2026-10-15 run's values (relative difference 0, `--parity`).

### 1.3 Inputs in the runtime

- Noise line: the row's `raw_a_used` and `raw_bg` (what the Fusion Score uses). The prototype used `framenoise.measure_file`
  (another band of the frame); the two agree within 1.5 % on half the P frames (a ratio 0.93-1.21 at the 5th-95th
  percentile) and give the same result: pair accuracy +0.019 [+0.007, +0.033] with the row noise, +0.018 with the
  prototype's.
- Black levels: `rawcrop.info(path)` measured (Dark Strip). **Not the tag black**: with `info(measure=False)` the black
  differs by up to 5.6 DN (median 1.2) and gd_z moves by up to 83 % on a dark crop (median 0.1 %), 59 P frames. The row
  stores no black, so the burst pass calls `rawcrop.info(path)` (about 60-70 ms per frame, one core).

### 1.4 Output

- `gd_z` (float, dimensionless): the frame's Green Detail on its registered crop, NaN when the frame is not registered or
  has no reading. Typical values: 0-200 (higher = more fine detail above the noise); about 0 on a flat noise field.
- Stored with it (cache, not rows): `gd_es` (E_S, DN^2), `gd_var` (var_mean, DN^2), `gd_ok` (ok share), `gd_tiles`.

### 1.5 Edge cases

- Clipped px: excluded by step 6; a crop with fewer than 4 tiles more than half free of clipping has no reading (x_rel 0).
- Tiny zone: does not arise; the crop is always 480 px, not the AF box size. A frame whose crop area is smaller than the
  664 px decode window (section 2.3) is not registered.
- No noise model (`raw_a_used` or `raw_bg` NaN, a < 0, or a 1000 + b <= 0): no reading, x_rel 0.
- Negative gd_z (detail below the noise; the model error at the noise floor): kept; the term floors it at 0 (max(gd_z, 0)
  + 0.1).
- Model bias, synthetic (`synthetic_test`, noise drawn exactly from the model): flat field -0.030 (the half-px shift
  correlates the G2s noise; var_hp treats it as white). Equal for every frame of a burst at the same level, so it cancels
  in x_rel.
- Body and pipeline: CFA phase, black, white and crop come from the file; nothing is per body. C-RAW and RAW alike (all P
  frames are C-RAW 14 bit; RAW frames not tested).

### 1.6 Numpy or a sharplib export

Measured, one core, Zen 5 (`--parity` timers at 3 workers; `rgd-spec/bench.py`):
- Green Detail on a 544 px window: about 30 ms (the decode around it is extra).
- `pairs.match_part` (180 px template in a 300 px plane): 18 ms.
- Window decode, crxfast 1 thread: 600 px all planes 240 ms; 664 px green only (`plane_mask` 6) 74 ms (mid-frame rows;
  the decode cost grows with the window's bottom row).
- `rawcrop.info` with the Dark Strip: about 60-70 ms.

Per frame in the planned form (one 664 px green decode, the crop cut out of it): about 60 + 74 + 18 + 30 + 11 (a second
decode for the 15 % of frames whose part moved) = **about 195 ms per frame per core**. The decode and the Dark Strip are
70 % of it; a C++ port of the reading and the match saves about 40 ms. **Numpy is enough for v1.** If step S9 misses the
budget, the exports to add (sharplib, both repositories, probed with `hasattr`, no ABI bump) are
`sharp_raw_green_detail` (mosaic window, CFA phase, black[4], white, a, b -> gd_z, E_S, var_mean, ok_share, tiles; the
shift taps and the Gaussian are the same as numpy, bit-identical is not required, 1e-6 relative is) and
`sharp_raw_match_part` (template plane, search plane, the two noise lines -> iy, ix, ncc, ceil, score, edge; pocketfft is
already vendored in sharplib for the NCC).

## 2. Zone and registration (Burst Registration)

### 2.1 Which zone

The zone is the one the burst's scoring already uses: the AF box. No region choice is added. The crop is 480 px centred on
the reference frame's AF box centre (single-box frames, `box_cx`, `box_cy` in JPEG px + the RAW crop offset), kept inside
the crop area, origin a multiple of 4 (`pairs._origin`). Subject-mode overlays (`tracked.json`) are not changed in v1.

### 2.2 Which frame anchors the burst

- Candidates: frames with `af_mode == 'single'`, a CR3 RAW reading and an AF box.
- Reference: the candidate with the highest **base** p (`mg_p` before this term; NaN counts as -1; ties: the first in
  capture order). The base p is used so the term cannot move its own reference.
- Kept once chosen: the reference is stored with the burst's registration and kept while it is in the burst (a grown
  burst, a rescore, a change of the user's fusion weights do not move it). It is chosen again only when it leaves the burst
  (regrouping, deletion) or `RGD_V` changes. Reason: the reference fixes the content; which sharp frame provides it does
  not matter for gd_z (each frame is read on its own crop).

### 2.3 Registration of one frame (`register_frame`)

Template (once per burst): the centre 360 px of the reference's crop, G1 plane (180 x 180 plane px), and its sensor
top-left `tref`.

For each other frame k:
1. Search centres: the reference's AF box centre (the part has not moved) and, when frame k has an AF box whose centre is
   more than 60 px from it ((600 - 360) / 4), frame k's own AF box centre (the part moved).
2. For each centre: decode one window of 664 px (600 + 2 x 32) green planes, origin `_origin(c, 664)`. Match on its
   centre 600 px (the prototype's search window exactly: cut the centre 600 px, plane offset 16): `pairs.match_part(T,
   G1_600, noise_ref, noise_k)`.
3. Take the better centre by (good, score), good = not on the search edge, ceiling > 0, score >= 0.7, ncc >= 0.5.
4. Not good: the frame is not registered (`rgd_ok` 0, `rgd_why` "ncc x score y [edge]").
5. Good: crop origin (fx, fy) = (x0, y0) + (match position - tref) (even sensor px: the Bayer phase is kept, no
   resampling). Outside the frame's crop area: not registered ("outside").
6. Green Detail of the crop: cut [fx - 32, fx + 512) from the decoded 664 px window when it lies inside (the usual case);
   else decode that window (green planes).

Constants live in `field/regdetail.py` (CROP 480, TEMPLATE 360, SEARCH 600, DECODE 664, SCORE_MIN 0.7, NCC_MIN 0.5), not
read from `pairs.py`, so that a Pair Rating change does not move the scores silently. `pairs.match_part` is reused; a change
to it must bump `RGD_V` (say so in a comment there).

### 2.4 Failure test and fallback

A frame keeps merged11 alone (x_rel 0) when: it does not register (2.3), it has no Green Detail (1.5), its burst has
fewer than 2 frames with both, the burst has no candidate reference, or the burst pass has not finished the burst yet
(the term is applied only to complete bursts, so p does not flicker while a burst is half done).

Coverage measured with this rule (direct registration to the reference): P 353 / 377 (0.94), G 282 / 850 (0.33),
N 96 / 208 (0.46).

### 2.5 Chained registration for long bursts (phase 2, gated; not in v1)

G bursts reach 86 frames; the subject turns or moves beyond the template's reach, so direct registration covers a third
of G. Proposal: after the direct pass, each unregistered frame k is matched to the nearest registered frame j in time
(|k - j| <= 3) with j's registered crop as the template; chain depth (links to the reference) at most 3; same accept rules;
the median stays over all registered frames of the burst. Predicted: coverage up on G (guess: above 0.6), content drift
along the chain weakens the "same content" property, so per-frame x_rel gets noisier at the chain ends.

Kill test (step S10): run on P, G and N. Kill when P pair accuracy of merged11 + RGD drops by more than 0.005 against the
direct-only version, or the chain-registered frames' within-burst pair accuracy on P is below that of the direct ones by
more than 0.05, or any G ISO band AUC falls more than 0.01, or N pair accuracy loses with CI below 0. Adopt only if G
coverage reaches 0.6.

### 2.6 Cost and the 7000-frame plan

- Per frame about 195 ms on one core (1.6). A 7000-frame shoot: about 23 core-minutes; on 8 workers 3-5 min (the bench
  showed sub-linear scaling, 8 workers about 2x of 1 on per-burst tasks; per-frame tasks should balance better).
  Measured in step S9; budget 5 min for 7000 frames on 8 workers, else the C++ exports of 1.6.
- Tasks are per frame, not per burst (an 86-frame burst would hold one worker for 17 s). The template (180 x 180 float32,
  130 KB) and the reference geometry travel with each task.
- The pool workers set crxfast to 1 thread (`rawgate.worker_init`, as pass 1).

## 3. Scoring

### 3.1 The term

    x      = ln(max(gd_z, 0) + 0.1)
    x_rel  = x - median(x over the burst's registered frames with a reading)     (0 for every other frame)
    logit(mg_p)    = logit(mg_p_base)    + W x_rel,   W = 2.19
    logit(mg_rank) = logit(mg_rank_base) + W x_rel

- W: the offset logistic fit on P (target D < 3 px, merged11 logit as a fixed offset, x standardised, ridge 1): 2.188 per
  unit x. Leave-one-burst-out weights on raw x with ridge 1 are 1.26-1.82 (mean 1.51) and give +0.015 [+0.004, +0.027];
  the weight is not sharply determined. W 2.19 is the tested value; use it.
- No intercept: the burst's median registered frame keeps its p. The fit's intercept is a recalibration of merged11 on P
  and is left out on purpose.
- No clip of x_rel in v1 (as tested). Observed on P: 1st-99th percentile -1.13..+0.68, extremes -1.88 / +0.89, so the
  largest logit move is -4.1 / +1.9. Open choice (section 8).
- Order: after the user's fusion weights (`uw`) and before the levels; J5 frames have no RAW reading and get no term;
  no-edge frames (level withheld) get the term on `mg_rank` only.

### 3.2 Effect (human labels; LOBO not needed for the fixed W unless stated)

Scoreboard on P (section 5, 377 frames, 40 bursts, 1381 pairs |du| > 0.28):
- Pair accuracy merged11 0.760 -> 0.779, +0.018 [+0.006, +0.033] (1337 pairs both have); sharp end (both < 3 px) 0.652 ->
  0.672; within-burst Spearman 0.553 -> 0.585; top frame within 0.28 log2 of the sharpest: 0.51 -> 0.56 of bursts.
- ISO bands: < 1600 +0.025 [-0.013, +0.058] (8 bursts); 1600-5000 +0.011 [-0.006, +0.029] (17); >= 6400 +0.026 [+0.002,
  +0.051] (16).
- Levels on P (user limits L1 3.02 px, L2 6.90 px): sharp cut 0.82 purity 0.894 [0.802, 0.960] -> 0.903 [0.811, 0.965],
  reach 0.658 -> 0.724 (179 -> 195 frames); likely cut 0.45 purity 0.989 -> 0.989, reach 0.761 -> 0.758. 24 frames cross
  the sharp cut (20 up, 4 down).
- G (850 rows, 282 registered): sharp level precision (sharp grade) 0.948 -> 0.957, recall 0.637 -> 0.649; 19 frames cross
  0.82 (11 up, all graded sharp; 8 down, 5 graded sharp). Likely cut precision 0.845 -> 0.852, recall 0.949 -> 0.949.
- N (208 rows, 96 registered): sharp level precision 0.911 -> 0.941, recall 0.772 -> 0.772; 6 cross 0.82 (1 up, 5 down).
- G and N counts have no CIs (few movers); within-burst pair accuracy on them was +0.001 / +0.003 with CIs touching 0
  (weak-spots note section 4): no loss.

### 3.3 Levels and the cuts

The cuts stay 0.82 / 0.45 (sharp / likely / unsure). The parallel branch that removes the third cut (0.10) is independent
of this term: `merged.level` reads mg_p after the term in either form. A user weight set's own cuts (`mg_cuts`) apply as
now.

### 3.4 Burst ranking

`Store.score` ranks on `mg_rank` (`af_viewer.py`, the rank block after `rawgate.score_frames`); with the term in
`mg_rank` the best frame and the burst order follow it with no other change. `n_ranked` unchanged.

### 3.5 What is cached where

- Frame rows (`cache.json`, key `CACHE_V`): unchanged. No new row column is stored; the term is recomputed at every
  scoring from the burst cache (pure arithmetic, under 1 ms per burst).
- Burst cache `regdetail.json` (viewer: the state folder; af_field: the `--out` folder; written via .tmp + rename like
  `cache.json`; one JSON object):
  `{"v": "rgd1", "bursts": {"<ref sig>": {"x0", "y0", "tref", "noise_ref": [a, b], "frames": {"<frame sig>": {"ok",
  "x0", "y0", "ncc", "score", "why", "gd_z", "gd_es", "gd_var", "gd_ok", "gd_tiles", "a", "b"}}}}}`.
  Sig = the frame-row key without `CACHE_V` (path, size, mtime), so a `CACHE_V` bump does not throw the registrations away;
  a changed file gets a new sig and is registered again. Entries whose reference sig is no longer in any burst are dropped
  at save time.
- Scored columns (in memory and in `/api/folder` and af_field `frames.csv`): `mg_p_base`, `mg_rank_base`, `gd_z`, `gd_rel`
  (x_rel), `rgd_ok` (1 registered, 0 not, '' pending or not attempted), `rgd_ref` (1 on the reference), `rgd_why`.

### 3.6 Version constants (grep of the tree at ef03ffd)

- `field/merged.py` `MODEL_V = 'merged11s'` -> `'merged11r'` (the p and the levels move; history line: "merged11r: the
  Registered Green Detail offset 2.19 x_rel on the logit of mg_p and mg_rank, weights and cuts unchanged").
- New `field/regdetail.py` `RGD_V = 'rgd1'`: bump when the crop, the template, the search, the accept rule, the reading or
  `pairs.match_part` changes.
- Unchanged: `af_field.CACHE_V` (`c10...`, rows do not change), `rawgate.GATE_V`, `subject_cpu.SM_V` (`m6`; Subject mode
  not touched), `track.VERSION` (`t18`), `cppmodel.MODEL_V` (`lib3g16f`), `pairs.VERSION` (`pr6-png`), `IMAGE_V`.
- The Library view headline P(sharp) is computed from the features (`af_viewer.py` near line 5750, "equal to the stored
  mg_p"): it must show the base p and the term so it equals mg_p again (step S7).

## 4. Where it runs

### 4.1 Code layout

- `field/regdetail.py` (new, numpy, runtime): `green_detail`, `region_gd`, `plan_burst` (reference, template, tasks),
  `register_frame` (pool task: decode, match, crop, reading; returns a small dict), `burst_term`, `apply(fr, cache)` (adds
  the columns of 3.5 and moves mg_p / mg_rank), `Cache` (load, save, prune).
- `field/rawgate.py` or `af_viewer.Store.score`: call `regdetail.apply(fr, cache)` right after `rawgate.score_frames` and
  before `rescore(fr)` (so `cppmodel.classify_row` reads the new mg_p and the levels follow).
- `af_field.rescore_merged`: same call after `rawgate.score_frames`.

### 4.2 af_field

After `first_pass` and the tag backfill: score once (base p, bursts), `plan_burst` every burst not in `regdetail.json`,
run the frame tasks on the same pool, save, score again with the term, write `frames.csv`. `--no-rgd` skips the pass
(term 0 everywhere). Report the pass time and the registered share in the log.

### 4.3 Viewer (request flow, `docs/viewer/ARCHITECTURE.md`)

- New **pass 2** (Burst Registration) in `Store._run` after pass 1 ends (and after pass 1a/1b): from the last scored frame
  table, the bursts with no complete entry in `Store.rgd` for their reference; frame tasks go to the box pool
  (`_box_pool`, forkserver, crxfast 1 thread). Each finished burst is stored in `Store.rgd`, the folder is marked dirty,
  the score loop rescores (the burst's p and levels change once, when the burst is complete; frames are stamped with the
  new `rev` as any change).
- `regdetail.json` saved every 60 s (`SAVE_EVERY`) and at the end of the pass, .tmp + rename.
- `/api/status` gains `rgd: {done, total}` (bursts) so the page can show "registering bursts 12 / 340" (page change
  optional, step S8).
- `MAGPIE_RGD=0` turns the pass and the term off (fallback merged11). Documented in `CONFIGURATION.md` and the
  switches table of `ALGORITHMS.md`.

### 4.4 Incremental behaviour

- Folder unchanged, restart: `regdetail.json` holds every burst; zero decodes; the term is applied at the first scoring.
- A burst grows (new files appended, same burst after regrouping): the reference is kept (2.2); only the new frames get
  tasks; the burst is complete again when they return; the median moves, so every frame's x_rel of that burst may move.
- A new burst: planned and registered.
- Regrouping by pass 1a (shot counter) splits or merges bursts: a burst whose old reference is in it keeps it and gets
  tasks for its frames without entries; a burst without a cached reference chooses one.
- A changed file (new sig): its entry is gone; registered again. If it was the reference, the burst is redone.

### 4.5 Cost on a 7000-frame shoot

About 23 core-minutes of pass 2 in numpy (1.6), 3-5 min on 8 workers, once per shoot (cached). Pass 1 is unchanged. The
scoring cost per rescore grows by the term (vector arithmetic over the frames, under 50 ms for 7000 frames).

## 5. The ladder scoreboard (built and run)

`analysis-scripts/nn/ladder.py` (research; reuses `eval.py`'s metrics). For every reading, within bursts on the pair
scale u (frames_u.csv, P, **human**): pair accuracy over pairs with |du| > 0.28 log2 (`pacc`), the sharp end (both
< 3 px, `pacc_s`), mean within-burst Spearman with -u (`rho`), the share of bursts whose top-scored frame is within 0.28
log2 of the sharpest (`top`), the paired pacc difference to merged11 on the pairs both have with a 1000-draw burst
bootstrap CI, the same per ISO band, and the purity / reach of the sharp and likely cuts. An ONNX regressor (or the
linear control `.npz`) is read on each frame's registered crop with `--onnx`; any production run in the golden format
(`--golden`, columns item, frame, ok, x0, y0, gd_z) replaces the 2026-10-15 values.

Run (2026-10-15, `$MAGPIE_DATA/_scratch/rgd-spec/ladder/ladder.txt`; 377 frames, 40 bursts, 1381 pairs, 673 at the sharp
end; registered 353):

| reading | cover | pacc | pacc_s | rho | top | d vs merged11 [95 % CI] |
|---|---|---|---|---|---|---|
| Green Detail, pair crop (the user's crop, circular) | 1.00 | 0.854 | 0.728 | +0.719 | 0.69 | +0.092 [+0.045, +0.150] |
| linear control (ONNX slot), registered crop | 0.94 | 0.810 | 0.678 | +0.584 | 0.62 | +0.030 [+0.002, +0.059] |
| Green Detail, registered crop | 0.94 | 0.803 | 0.685 | +0.530 | 0.51 | +0.025 [-0.011, +0.059] |
| merged11 + RGD, row noise | 0.98 | 0.779 | 0.674 | +0.589 | 0.59 | +0.019 [+0.007, +0.033] |
| merged11 + RGD (W 2.19) | 0.98 | 0.779 | 0.672 | +0.585 | 0.56 | +0.018 [+0.006, +0.033] |
| RAW Detail (lum_r2post) | 0.85 | 0.776 | 0.718 | +0.514 | 0.56 | +0.008 [-0.028, +0.044] |
| merged11 + RGD (LOBO weight) | 0.98 | 0.775 | 0.671 | +0.582 | 0.56 | +0.015 [+0.004, +0.027] |
| merged11 | 0.98 | 0.760 | 0.652 | +0.553 | 0.51 | 0 |
| RAW Box p (fa_p) | 0.98 | 0.760 | 0.651 | +0.553 | 0.51 | -0.000 [-0.001, +0.000] |
| A1 alias, registered crop | 0.94 | 0.756 | 0.639 | +0.429 | 0.44 | -0.019 [-0.059, +0.021] |
| Green Detail, AF box | 1.00 | 0.749 | 0.664 | +0.539 | 0.46 | -0.010 [-0.083, +0.050] |
| A1 alias, AF box | 1.00 | 0.736 | 0.627 | +0.476 | 0.51 | -0.018 [-0.057, +0.025] |
| es_rel | 0.99 | 0.734 | 0.594 | +0.531 | 0.41 | -0.030 [-0.081, +0.026] |
| RAW Edge Width (x_E) | 0.99 | 0.723 | 0.577 | +0.490 | 0.44 | -0.039 [-0.089, +0.022] |

Per ISO band (d vs merged11): merged11 + RGD +0.025 / +0.011 / +0.026 (< 1600 / 1600-5000 / >= 6400; only the last CI
above 0); Green Detail registered alone +0.020 / +0.025 / +0.030 (all CIs include 0); the linear control +0.040 / +0.019
/ +0.044; es_rel -0.079 / -0.052 [-0.101, -0.003] / +0.026; RAW Edge Width +0.017 / -0.086 [-0.141, -0.027] / +0.009.
Full table in `ladder.txt`.

Reading of the table:
- The gap between the pair crop (0.854) and the registered crop (0.803) is what the machine still loses: the crop the user
  chose (head or eye, content gate) against the AF box centre. The registered crop alone beats merged11 by +0.025 but the
  CI touches 0; the combination is the robust gain.
- The linear control (no network, ridge on synthetic labels) on the registered crop matches Green Detail: the registered
  crop is the lever, not the estimator. A trained network should be judged on this table, on the registered crop.
- RAW Box p ranks like merged11 inside a burst (it carries most of merged11's within-burst order).

Not in this run: the 854 and near-miss sets (binary grades, a third of their frames register; their level effects are in
3.2). The scoreboard reads only P; extending it to G / N is a small change (the binary pair rule of `eval.py`).

## 6. ALGORITHMS.md rows (proposed)

Glossary rows to add (name | where | what | output):

- **Green Detail** *(proposed)* | `field/regdetail.py` (`green_detail`, `region_gd`), `RGD_V` | The fine-detail power of
  the two green planes above their noise, on a 480 px crop. G2 is moved onto the G1 positions by the half-pixel Lanczos
  shift of the Alias Map, S = G1 + G2s, and the high-pass hp(S) = S minus its Gaussian blur (sigma 1 plane px) keeps the
  in-band fine detail (about 0.1-0.25 cycles per sensor px). Its expected noise power per px follows from the frame's
  noise line (Frame Noise slope a, Dark Strip read variance b), the shift's and the high-pass's noise gains. Green Detail
  = (mean hp(S)^2 - mean noise power) / mean noise power over the px free of clipping (16 x 16 plane-px tiles more than
  half clean, at least 4). Dimensionless; about 0 on noise; falls with blur. Not the Alias Meter (G1 - G2s). Read only
  on Burst Registration crops: on the AF box alone it adds nothing to the Fusion Score (`notes/2026-10-15-weak-spots-ranking.md`). | `gd_z`
- **Burst Registration** *(proposed)* | `field/regdetail.py` (`plan_burst`, `register_frame`, `apply`), `field/pairs.py`
  (`match_part`); `regdetail.json` in the state folder; pass 2 of `Store._run`; af_field after the first pass;
  `MAGPIE_RGD` | Finds the same 480 px of scene in every frame of a burst, so a burst-relative reading measures blur and
  not a change of content. The reference is the frame with the highest Fusion Score p before this step (kept once
  chosen); its crop is centred on its AF box, and the middle 360 px of its G1 plane is the template. Every other frame is
  searched in a 600 px window around the reference's AF box centre and, when its own AF box moved more than 60 px, around
  that; low-passed zero-mean normalised correlation with a noise ceiling (`match_part`), accepted when not on the search
  border, score >= 0.7 and correlation >= 0.5; the crop moves by an even number of sensor px (no resampling). Each
  registered crop gets its Green Detail; x_rel = ln(max(Green Detail, 0) + 0.1) minus its burst median over the registered
  frames, and the Fusion Score's logit (mg_p and mg_rank) moves by 2.19 x_rel. A frame that does not register, or a burst
  with fewer than two registered frames, keeps the Fusion Score alone. On the Pair Rating picks (human, 40 bursts):
  within-burst pair accuracy 0.760 to 0.779 (+0.018 [+0.006, +0.033]), sharp-level reach 0.658 to 0.724 at purity 0.894 to
  0.903 (`notes/2026-10-15-registered-green-detail-spec.md`). | `mg_p`, `mg_rank` (moved), `mg_p_base`, `mg_rank_base`,
  `gd_rel`, `rgd_ok`, `rgd_ref`, `rgd_why`

Also: the Fusion Score row gets one sentence ("`merged11r`: Burst Registration adds 2.19 x_rel to the logit"), the
"What feeds into what" diagram an arrow Burst Registration -> Fusion Score (after the user weights, before the levels),
and the switches table a row `MAGPIE_RGD` (default on; 0 = off, the Fusion Score alone; fallback per frame as 2.4).

## 7. Steps for sparrow (each under 1 h)

Golden data for every check: `$MAGPIE_DATA/_scratch/rgd-spec/golden_P.csv` (377 P frames: item, frame, ref, ok, x0, y0,
ncc, score, a, b, gd_z, x_rel, p_base, p_rgd) and the reference module `notes/eagle/proto/2026-10-15-rgd-reference.py`.
Acceptance bursts: P items 4, 5, 6, 7, 8 (ISO 400-12800; item 6 has 8 unregistered frames of 10, the fallback case).

1. **S1 `field/regdetail.py`: the reading.** `green_detail`, `region_gd`, constants, a `self_test()` with the reference's
   synthetic test. Check: synthetic gd_z 32.898 / 26.393 / 15.890 / 8.099 / 4.161 at disc 0 / 1.5 / 3 / 4.5 / 6 px and
   flat -0.0296 (to 1e-3); `region_gd` with the golden (x0, y0, a, b) on every registered frame of items 4-8 equals golden
   `gd_z` to 1e-9 relative; `tools/check_imports.py` OK.
2. **S2 Burst Registration, pure function.** `plan_burst` + `register_frame` (one 664 px green-plane decode per centre,
   match on its centre 600 px, crop cut from it), run serially. Check on items 4-8: reference, ok and (x0, y0) equal
   golden on every frame; gd_z equal to 1e-9 relative (the crop cut from the larger window must give the same px); median
   time per frame <= 200 ms on one core (crxfast 1 thread), printed.
3. **S3 The term and the scoring hook.** `burst_term`, `apply(fr, cache)`, the columns of 3.5, call sites in
   `Store.score` and `af_field.rescore_merged`, `MAGPIE_RGD`, `MODEL_V` `merged11r`. Check: fed the golden gd_z, `apply`
   reproduces golden `x_rel` and `p_rgd` to 1e-9 on all 377 frames; with `MAGPIE_RGD=0` mg_p equals mg_p_base everywhere.
4. **S4 Cache file.** `regdetail.json` load / save / prune, sig without `CACHE_V`, `RGD_V` check. Check: save, reload,
   equal; an `RGD_V` change empties it; a removed reference is pruned.
5. **S5 af_field pass.** Planning, pool tasks per frame, save, rescore, `--no-rgd`, log line. Check on a scratch folder of
   symbolic links to the frames of items 4-8 (5 bursts, 44 frames): `frames.csv` has the new columns; `rgd_ok` and
   `gd_z` match golden (gd_z within 3 % median relative: the row noise line differs from the golden's); a second run
   decodes nothing; pass time printed. Then `analysis-scripts/nn/ladder.py --golden <run as golden>` on a full P run (all
   40 bursts, symbolic-link folders) gives merged11 + RGD +0.018 +- 0.003. Link only each P item's frames (an item is a
   window of a field burst; with the whole burst linked the reference and the median differ from the tested ones).
6. **S6 Viewer pass 2.** `Store._run` pass 2 after 1/1a/1b, `Store.rgd`, `regdetail.json` in the state folder, dirty +
   rescore per finished burst, `/api/status` `rgd`. Check on port 8101, scratch `--state-dir` and `--ratings`, the same
   symbolic-link folder: `/api/folder` frames carry `gd_z`, `rgd_ok`; mg_p differs from mg_p_base only on registered
   frames of complete bursts; restart: no decode, same values. Stop the viewer by PID.
7. **S7 Incremental and regrouping.** Add symbolic links to more frames of one burst; only those are registered, the
   reference stays; remove the reference's link: the burst is redone. Check by log counts.
8. **S8 Display.** Library view headline and the Weights page: base p, Green Detail, x_rel and the term's contribution as
   one more term row; the headline equals mg_p. Optional status text "registering bursts n / N". Check: headline equals
   `mg_p` on 10 frames (woodpecker).
9. **S9 Cost on a shoot.** af_field on a 7000-frame shoot (or the largest available, read only) with 8 workers: pass 2
   wall time and registered share in the log. Budget 5 min; if over, brief the sharplib exports of 1.6 (two jobs: the
   reading, the match) and repeat.
10. **S10 Docs.** ALGORITHMS.md (section 6 rows, the Fusion Score sentence, the diagram, the switch), FOCUS-MODEL.md (the
    term), ARCHITECTURE.md (pass 2, `regdetail.json` in "Files the viewer writes", the cache table), CONFIGURATION.md
    (`MAGPIE_RGD`).
11. **S11 (gated, later) Chained registration.** 2.5, behind a constant; run the kill test of 2.5 on P, G and N; report.

## 8. Open choices (the user or magpie)

- Clip of x_rel: none in v1 (as tested). A cap such as [-1.5, +1.0] limits a misregistered crop on a high-contrast object
  (false sharp promotion; up to +1.9 logit now). Untested; would need the P run again.
- Subject-mode overlays (`tracked.json`): the term applies to the AF-box scoring only. Applying it to the tracked zone
  (crop centred on the zone) is a second step, if wanted.
- The status line on the page while bursts register (S8) is optional.
- W 2.19 is fitted on P alone (40 bursts). Refit when the next Pair Rating round adds bursts; use the scoreboard.

## 9. Derived, checked, measured, guessed

- Checked numerically: the reference reproduces the 2026-10-15 run exactly (377 frames, registration decisions and gd_z);
  the synthetic test (gd_z falls with the disc, about 0 on noise); green-only decode equals a full decode on G1 and G2
  (10 frames, separate processes); tag black moves gd_z (59 frames).
- Measured, **human** labels: every pair accuracy, purity, reach and precision above.
- Measured, timing: one machine, the user's viewer running at the same time (its pool idle); per-call times at 3 workers;
  scaling over workers is sub-linear and not explained (memory bandwidth or the per-burst task imbalance).
- Derived: the noise-power formula of 1.2 step 5 (the shift-noise correlation makes it about 3 % high on flat noise).
- Unverified: the 195 ms per frame of the planned single-decode form (sum of parts, not run end to end); the 3-5 min on 8
  workers; crxfast `plane_mask` 6 on RAW (not C-RAW) files and on other bodies; chained registration's coverage (guess).
