# Subject detector, simplified variants vs exact: validation (2026-10-17)

Author: sparrow (agent), spike briefed by magpie. Branch `detval-fast`. No verdict here; numbers and classified
disagreements only.

The reference is `exact` mode: `yolo11m-seg.onnx` fp32 on onnxruntime CPU (`MAGPIE_DET_BACKEND=ort`). It is a reference
MODEL, not human truth: no subject labels exist for these frames, so "disagreement" means "differs from exact", not
"wrong".

## Decision rule (from the brief)

Keep `fast` if, against exact, the chosen subject matches on >= 98 % of frames and the downstream Subject Score /
Fusion Score / level changes on <= 1 % of frames.

## Setup

- Code: `analysis-scripts/detval/` (throwaway). Paths are arguments; bulk output went to `<scratch>/detval/`.
  - `catalog.py`, `select_chunks.py`: seeded stratified draw (seed 20261017) of 57 folders of 12 consecutive frames
    (symlinks only), plus the noise-band folder `nb`. Chunk = pseudo-burst.
  - `detect_all.py`: in-process, per frame one 1/4-scale decode, then `subject.detect(rgb, 1280)` for every variant
    (the runtime's whole-frame call in `track_candidates`), variant order rotating per frame. Time = clock around the
    `detect()` call.
  - `drive.py`: opens the folders on a scratch viewer, POSTs `/api/autoseed {p}` per frame (runtime pick, then the seed
    frame's measurement: Subject Score, Fusion Score, level), stores the replies.
  - `analyze.py`: re-runs the runtime's `autoseed_pick` on stored detections, matches picks and detections, reads the
    seed replies, chunk-level bootstrap (2000 draws, seed 7) pooled and per ISO band.
  - `worst.py`: side-by-side images of the worst disagreements. `dataset_stats.py`: data set description.
- Variants:
  - `ref`: exact, ort fp32.
  - `ncnn32`: exact mode on ncnn Vulkan fp32 (control).
  - `fast`: viewer default on this machine, ncnn Vulkan fp16 (`s4+fast`).
  - `int8`: `yolo11m-seg_int8_mmx.onnx` on onnxruntime CPU (the fast path without a GPU).
  - `s`, `n`: `yolo11s.onnx`, `yolo11n.onnx`, ort, boxes only (no masks).
  - `ref2`: a second exact viewer run, only for the noise floor.
- Data: 678 frames in 57 folders (single AF box 616, multi-AF 62), from 10 shoot folders (park, marina, birds, cats).
  ISO bands (from the first frame of each folder; `nb` frames from their file name): <1600 193 frames, 1600-5000 218,
  >=6400 267 (the band named `>=6400` holds every folder above ISO 5000). Tele (>= 200 mm) 480, wide 192, noise bands 6.
  Reference detections: bird 429, person 155, cat 95, airplane 16, car 13, truck 3, cow 1; 269 of 678 frames have no
  reference detection.
- Machine: 16 cores, AMD Radeon 860M (ncnn Vulkan, fp16 supported), shared with other agents' viewers.
- Pick agreement = same object, box IoU >= 0.5 (both without a pick also agree), over the 616 single-AF frames (multi-AF
  frames have no pick in the runtime; they only enter detection recall/precision). Downstream = the seed frames from the
  viewer, only on frames where the reference or the variant has a pick (frames without candidates give no seed in both);
  level = the headline level (Fusion Score if the zone is measured, else Subject Score if a mask exists, else box measure).
  A seed in one run and not in the other counts as changed, `p` of seeds without a value counts as changed only when one
  side has it.
- All CIs are 95 %, chunk-level bootstrap.

## Noise floor (is the downstream pipeline repeatable?)

- ref vs ref2 (two exact viewer runs): pick agreement 1.0000, level change 0 of 382, p change 0 (max |dp| = 0).
- ref vs ncnn32 (exact on ncnn fp32): pick agreement 1.0000, level change 0 of 382, p change 0. Raw detections: same
  count on all 678 frames, max conf diff 4.5e-06, max box diff 0.0043 px.
- So the pipeline is deterministic and the ncnn fp32 path is equivalent to onnxruntime. Every change below is caused by
  the variant's numerics.

## Results vs exact (n = frames, CI = chunk bootstrap)

Pick agreement over 616 single-AF frames:

- fast: 0.9951 [0.9889, 1.0000]. Bands: <1600 0.995, 1600-5000 0.991, >=6400 1.000. Reference pick lost 0.0026, extra
  pick 0.0043.
- int8: 0.9367 [0.8947, 0.9706]. Bands 0.922 / 0.935 / 0.952. Reference pick lost 0.0183, extra pick 0.0812.
- s: 0.8490 [0.7798, 0.9068]. Bands 0.979 / 0.743 / 0.837. Reference pick lost 0.1099.
- n: 0.7662 [0.6803, 0.8451]. Bands 0.959 / 0.537 / 0.823. Reference pick lost 0.3010.

Detections (conf >= 0.20, all 678 frames, 712 reference detections), recall / precision of the reference detections:

- fast: 0.992 [0.983, 0.998] / 0.992 [0.984, 0.999].
- int8: 0.888 [0.830, 0.945] / 0.908 [0.853, 0.951].
- s: 0.656 [0.542, 0.764] / 0.804 [0.726, 0.871].
- n: 0.522 [0.412, 0.643] / 0.735 [0.667, 0.800].

Boxes and masks of the matched picks:

- fast: box IoU mean 0.994 [0.991, 0.996] (n=381), mask IoU mean 0.992 [0.989, 0.994].
- int8: box IoU 0.951 [0.934, 0.966] (n=375), mask IoU 0.941 [0.924, 0.956].
- s: box IoU 0.807 [0.744, 0.857] (n=340). n: box IoU 0.833 [0.786, 0.873] (n=267). No masks.

Downstream (seed frames, n = 383 fast, 390 int8, 389 s, 387 n):

- Level changed (headline): fast 0.0862 [0.0521, 0.1220]; int8 0.1590 [0.1122, 0.2126]; s 0.4396 [0.3523, 0.5248];
  n 0.5633 [0.4652, 0.6622]. Per band fast 0.072 / 0.090 / 0.087.
- Subject level changed: fast 0.086 [0.052, 0.127]; int8 0.136 [0.097, 0.181]; s 0.830 [0.700, 0.937]; n 0.935
  [0.860, 0.990].
- Headline score `p` changed by more than 0.05: fast 0.217 [0.156, 0.280]; int8 0.264 [0.208, 0.319]; s 0.620; n 0.749.
  Mean |dp| where both seeded: fast 0.043 [0.030, 0.059]; int8 0.068 [0.050, 0.090]; s 0.183; n 0.202.
- Seed lost (the reference has a seed, the variant none): fast 0; int8 0.003; s 0.062; n 0.212 (band 1600-5000 0.369).
- fast level transitions (33 of 383): sharp>likely 9, likely>unsure 9, likely>sharp 7, noedge>unsure 3, other 5. In 32 of
  the 33 the pick agrees. 51 of the 79 frames with |dp| > 0.05 have a mask IoU > 0.99.

What lacking masks costs (s, n): the Subject Score needs the mask; without it the seed falls back to the box measure
(src `box`), so the Subject level differs on 83 % (s) and 94 % (n) of frames, and the headline level on 44 % and 56 %.
This is on top of the lost picks.

## Speed (detect() at 1280 long, warm, first 6 frames dropped, tool: `time.perf_counter` in `detect_all.py`)

Clean pass, 60 frames from 5 folders, load average 1.8 at the start, 4.4 at the end, rotating order, n = 54 per variant,
median / p90 seconds:

- ref (ort fp32) 0.757 / 0.780
- ncnn32 0.389 / 0.398
- fast (ncnn fp16) 0.196 / 0.203
- int8 (ort CPU) 0.303 / 0.314
- s (ort) 0.191 / 0.202
- n (ort) 0.086 / 0.094

Full pass, 672 frames under a load average of 25-34 (other agents): median / p90: ref 1.526 / 4.324, ncnn32 0.700 /
1.466, fast 0.406 / 1.066, int8 0.595 / 1.933, s 0.389 / 1.404, n 0.173 / 0.737. Noisy, shown for completeness; the
ratios agree with the clean pass.

## Worst disagreements (images: `<scratch>/detval/worst/<variant>_NN_<chunk>_<file>.jpg`, left exact, right variant;
AF box yellow, picked subject red, other detections cyan)

Top 12 per variant were made for fast, int8, s, n. Viewed and classified (the others follow the same ranking and look the
same, the file names are in the folder):

- fast_01 (c28 R52_4320): exact has no detection, fast detects the toy at conf 0.22. Class: threshold edge, extra
  pick at conf just above 0.20.
- fast_02 (c47 R52_0773): exact picks a toy cat as "airplane" at conf 0.20, fast has none. Class: threshold edge,
  lost pick on a doubtful class.
- fast_03 (c54 R52_0241): exact picks the person at conf 0.21 with a partial box, fast the whole person at 0.63. Class:
  different (arguably better) box; IoU 0.42.
- fast_04 to fast_12: same pick, box IoU 0.98-0.999, but the headline `p` moved 0.19-0.64 and the level changed. Class:
  identical detection, downstream amplification. Likely cause (not verified): the seed measurement re-segments the
  box with `subject.segment_box` on a crop, so a mask edge difference of a few pixels moves the Subject Score.
- int8_01 (c55 R52_1867): exact picks the singer under the AF box (0.50), int8 the other person (0.21), box IoU 0.16.
  Class: wrong object.
- int8_02 to int8_12: ten of eleven have a pick on one side only. int8_06 (c08 R52_9734): the exact pick is a bird at
  conf 0.29 on a dead leaf away from the AF box, int8 has none. Class: threshold edge, false detection on one side.
- s_07 (c48 R52_0270): exact picks the whole bird, yolo11s picks a leaf patch at 0.37 away from the AF box (the bird is
  missed). Class: wrong object / missed subject. s_02, s_03, s_06, s_08 to s_10, s_12: same pattern, box IoU 0.2-0.4
  (a person or animal boxed differently).
- n_02 to n_04 (c28 R52_4312 to 4314): exact picks the toy at 0.67, yolo11n finds nothing. Class: missed subject.
  Other n images: missed subjects (n_07, n_11 box IoU 0) and a different box (IoU 0.13-0.43).

## Unverified or limited

- The card copy of the frames was not present, so the data is the raw archive copy (read only, symlinks).
- A folder of 12 consecutive frames stands in for a burst; real burst boundaries were not used. Folder first-frame ISO
  decides the band for all 12 frames.
- Band edge: the brief's `>=6400` band holds every folder above ISO 5000 (the draw used 5000 as the edge); whether any
  folder lies between 5000 and 6400 was not checked.
- The fast path measured is ncnn Vulkan fp16 on this GPU. The INT8 model file (CPU fast path) lives on an external SSD
  and was run as `int8`. fp16 behaviour may differ on other GPUs and drivers.
- The machine was shared; the clean timing pass is short (54 frames per variant). The full-run times were taken under load.
- 40 % of frames (269) have no reference detection; they cannot show a pick change, only extra picks.
- Multi-AF frames (62) are excluded from pick and downstream metrics.
- Downstream was run only on frames where the reference or the variant has a pick; frames with neither give no seed in
  either run and were not driven.
- The cause of the fast-variant downstream changes on frames with identical detections (crop re-segmentation) is a
  hypothesis; it was not tested by instrumenting `segment_box`.
- The reference is a model, not human truth; a variant that differs may be right.
- Ports 8103 to 8106 were used for scratch viewers (all in the sparrow range); all were stopped by PID.
