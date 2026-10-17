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

## Follow-up: where the fast variant's level changes come from (2026-10-17)

Question: is the 8.6 % level change of `fast` a detector-numerics problem or a fragility of the level? Same 383 downstream frames,
same protocol (chunk bootstrap 2000, seed 7, pairs vs exact), reference exact = yolo11m-seg fp32 on onnxruntime. Prototype code:
`analysis-scripts/detval/viewer_variant.py` (launcher that patches `subject.segment_box` in the viewer process, no runtime change),
`instrument.py` (trace and timing), `analyze.py` (`ALIAS` entries for the new tags). Raw outputs in `<scratch>/detval`
(`an_hyb.json`, `an_erode.json`, `an_dilate.json`, `trace.json`, `trace.txt`, `time_hyb.json`; seed replies in `hybrid/`, `erode/`, `dilate/`).

"Level" is the frame level of the seed reply (`level`, the fusion level); "Subject level" is `sub_level` (the subject mask on its own).
All rows: n = 383 frames with an exact seed, 35 chunks; bands `<1600` n = 69 (7 chunks), `1600-5000` n = 188 (18), `>=6400` n = 126 (12).

### A and B: level change vs exact (95 % chunk-bootstrap CI)

| run | level changed | Subject level changed | mean abs dp (n = 335) | frames with dp > 0.05 |
|---|---|---|---|---|
| fast (earlier run) | 0.0862 [0.0521, 0.1220] | 0.0862 [0.0521, 0.1270] | 0.0435 [0.0303, 0.0592] | 0.2167 [0.1560, 0.2798] |
| hybrid (fast fp16 detect, fp32 `segment_box`) | 0.0731 [0.0428, 0.1071] | 0.0731 [0.0386, 0.1138] | 0.0370 [0.0249, 0.0522] | 0.1697 [0.1180, 0.2237] |
| A exact, `segment_box` mask eroded 1 px | 0.0418 [0.0221, 0.0638] | 0.0522 [0.0318, 0.0729] | 0.0176 [0.0129, 0.0228] | 0.1018 [0.0699, 0.1354] |
| A exact, `segment_box` mask dilated 1 px | 0.0470 [0.0258, 0.0708] | 0.0574 [0.0310, 0.0871] | 0.0297 [0.0199, 0.0400] | 0.1149 [0.0758, 0.1595] |

By ISO band, level changed (`<1600` / `1600-5000` / `>=6400`):
- fast: 0.0725 [0.0137, 0.1304] / 0.0904 [0.0409, 0.1487] / 0.0873 [0.0315, 0.1496]
- hybrid: 0.0870 [0.0000, 0.2319] / 0.0691 [0.0312, 0.1123] / 0.0714 [0.0336, 0.1148]
- eroded: 0.0435 [0.0000, 0.0980] / 0.0372 [0.0104, 0.0710] / 0.0476 [0.0159, 0.0803]
- dilated: 0.0580 [0.0000, 0.1290] / 0.0372 [0.0156, 0.0618] / 0.0556 [0.0090, 0.1081]

Hybrid pick agreement: the full-frame detect is the fast one, so the picks are those of `fast`: 0.9951 [0.9889, 1.0000] (n = 616 single-AF
frames); seed lost 0 of 383. The hybrid is fast ncnn Vulkan fp16 for the whole-frame detect and the ncnn Vulkan fp32 session for
`segment_box` (fp32 ncnn equals onnxruntime fp32 within 4.5e-06 in conf and 0.0043 px in box; its downstream change vs exact was 0 of 382,
see the noise floor above). Erode and dilate are a 4-neighbour binary erosion or dilation by 1 pixel of the mask `segment_box` returns, at the
mask's own resolution (the crop detector's resolution, `REFINE_LONG` 640 on the long side), applied in the exact viewer before the measure.
The exact pipeline is deterministic (0 changes on a repeat), so every change in rows A is caused by the 1-px mask change.

### B: time of detect() + the segment_box crop pass (66 sampled frames, 58 warm, tool: `time.perf_counter` in `instrument.py time`)

Per frame: `detect(rgb, 1280)` on the variant's session, then `segment_box` on the exact-run pick box (cache cleared before each call), rotating
variant order. The rest of the seed measure (`frame.subject_sources`, zone measure) is the same code for every variant and is not in these times.
Load average 5.7 to 7.0 (other agents on the machine; the earlier clean pass ran at 1.8 to 4.4), so absolute times are about as in the earlier pass for ref and fast
but are not a clean-machine measurement.

| variant | detect median | crop pass median | total median | total p90 |
|---|---|---|---|---|
| exact (ort fp32) | 0.763 s | 0.265 s | 1.023 s | 1.086 s |
| fast (fp16 both) | 0.221 s | 0.115 s | 0.333 s | 0.359 s |
| hybrid (fp16 detect, fp32 crop) | 0.185 s | 0.152 s | 0.353 s | 0.377 s |

The hybrid keeps (1.023 - 0.353) / (1.023 - 0.333) = 97 % of the speed gain of fast over exact on this measure.

### C: the 33 frames whose level changed in `fast`, mask IoU per stage

`<scratch>/detval/trace.txt`. Columns:
- s1: IoU of the picked whole-frame detection, exact vs fast, box and mask (from the pickles; `-` when no pick in one run).
- s2: `segment_box` mask IoU against `segment_box(exact session, exact seed box)`: as run = fast session on the fast seed box; box only = exact
  session on the fast seed box; net only = fast session on the exact seed box. `-` = `segment_box` returned no mask in one of the two.
- s3: IoU of the final seed `subj_mask` (exact vs fast, exact vs hybrid) and of the fusion zone box (exact vs fast).
- dp = p(fast or hybrid) - p(exact); levels exact > fast, exact > hybrid. The seed boxes differ between exact and fast in all 33 frames (1 to a few px).

```
frame        band  | s1 box  mask | s2 as-run  box-only  net-only | s3 mask(fast) mask(hybrid) zone(fast) | dp(fast) dp(hybrid) | level ref>fast ref>hybrid
c04/R52_9685 1600-5000 | 0.998 0.999 | 0.978 0.984 0.990 | 0.976 0.980 0.651 | -0.041 +0.003 | sharp>likely sharp>sharp
c06/R52_9700 1600-5000 | 0.983 0.988 | 0.925 0.925 0.986 | 0.926 0.927 0.579 | +0.146 +0.146 | likely>sharp likely>sharp
c09/R52_0896 <1600     | 0.997 0.989 | 0.977 0.977 0.989 | 0.971 0.973 0.000 | +0.107 +0.155 | likely>sharp likely>sharp
c09/R52_0901 <1600     | 0.997 0.980 | 0.986 0.986 0.995 | 0.983 0.980 0.404 | -0.185 -0.213 | sharp>likely sharp>likely
c10/R52_0950 <1600     | 0.999 0.994 | 0.977 0.975 0.995 | 0.974 0.969 0.388 | -0.499 -0.079 | likely>unsure likely>likely
c10/R52_0951 <1600     | 0.998 0.979 | 0.950 0.950 0.994 | 0.949 0.949 0.000 | +0.641 -0.003 | unsure>likely unsure>unsure
c11/R52_1242 1600-5000 | 0.999 0.991 | 0.372 0.360 0.992 | 0.372 0.360   -   |   -     -   | noedge>unsure noedge>unsure
c11/R52_1243 1600-5000 | 0.998 0.993 | 0.992 1.000 0.992 | 0.991 1.000 0.204 | -0.552 +0.000 | likely>unsure likely>likely
c11/R52_1245 1600-5000 | 0.998 0.993 |   -     -   0.992 |   -     -     -   | -0.485 -0.485 | likely>unsure likely>unsure
c11/R52_1249 1600-5000 | 0.982 0.981 |   -     -   0.983 |   -     -     -   | -0.366 -0.366 | sharp>likely sharp>likely
c12/R52_1562 >=6400    | 0.991 0.988 |   -     -   0.983 |   -     -     -   |   -     -   | unsure>overnoise unsure>overnoise
c28/R52_4320 1600-5000 |   -     -   | 0.786 0.815 0.987 | 0.781 0.746 0.000 | +0.986 +0.983 | unsure>sharp unsure>sharp
c38/R52_0502 <1600     | 0.999 0.998 | 0.987 0.983 0.985 | 0.981 0.978 0.843 | -0.153 +0.002 | likely>unsure likely>likely
c40/R52_1373 1600-5000 | 0.997 0.997 | 0.984 0.984 0.995 | 0.980 0.980 0.363 | -0.177 -0.190 | sharp>likely sharp>likely
c41/R52_1935 1600-5000 | 0.997 0.998 | 0.988 0.989 0.995 | 0.986 0.986 0.254 | -0.061 -0.061 | sharp>likely sharp>likely
c42/R52_9747 >=6400    | 0.999 0.997 | 0.965 0.967 0.987 | 0.965 0.972 0.996 | -0.012 +0.000 | likely>unsure likely>likely
c43/R52_9761 >=6400    | 0.997 0.999 | 0.982 0.981 0.991 | 0.978 0.974 0.982 | -0.081 -0.081 | likely>unsure likely>unsure
c46/R52_0711 >=6400    | 0.998 0.997 |   -     -     -   |   -     -     -   |   -     -   | noedge>unsure noedge>unsure
c46/R52_0717 >=6400    | 0.997 0.977 |   -     -     -   |   -     -     -   |   -     -   | noedge>unsure noedge>unsure
c48/R52_0270 1600-5000 | 0.995 0.993 | 0.975 0.977 0.992 | 0.967 0.979 0.644 | -0.179 -0.179 | likely>unsure likely>unsure
c51/R52_2426 1600-5000 | 0.997 0.999 | 0.992 0.993 0.992 | 0.989 0.986 0.917 | -0.030 -0.034 | sharp>likely sharp>likely
c51/R52_2438 1600-5000 | 0.999 0.999 | 0.991 1.000 0.991 | 0.990 1.000 0.000 | -0.055 +0.000 | sharp>likely sharp>sharp
c52/R52_2926 1600-5000 | 0.996 0.995 | 0.980 0.978 0.983 | 0.977 0.973 0.565 | -0.393 +0.005 | sharp>unsure sharp>sharp
c53/R52_6473 >=6400    | 0.998 0.998 | 0.990 0.991 0.991 | 0.986 0.986 0.469 | +0.154 +0.154 | likely>sharp likely>sharp
c53/R52_6670 >=6400    | 0.999 1.000 | 0.996 1.000 0.996 | 0.995 1.000 0.333 | -0.185 +0.000 | sharp>likely sharp>sharp
c53/R52_6772 >=6400    | 0.998 0.980 | 0.986 0.987 0.997 | 0.986 0.988 0.458 | +0.095 +0.000 | likely>sharp likely>likely
c55/R52_1694 1600-5000 | 0.997 0.998 | 0.990 0.990 0.997 | 0.987 0.990 0.490 | +0.306 +0.001 | unsure>likely unsure>unsure
c55/R52_1762 1600-5000 | 0.996 0.989 | 0.809 0.809 0.991 | 0.807 0.805 0.000 | +0.105 +0.105 | likely>sharp likely>sharp
c55/R52_1769 1600-5000 | 0.996 0.993 | 0.902 0.902 0.987 | 0.900 0.899 0.215 | -0.107 -0.102 | likely>unsure likely>unsure
c55/R52_1784 1600-5000 | 0.977 0.985 | 0.960 0.961 0.996 | 0.956 0.957 0.136 | -0.329 -0.319 | likely>unsure likely>unsure
c56/R52_3392 >=6400    | 0.999 0.997 | 0.995 1.000 0.995 | 0.995 1.000 0.611 | +0.094 +0.000 | likely>sharp likely>likely
c56/R52_3409 >=6400    | 0.998 0.997 | 0.974 0.973 0.989 | 0.970 0.970 0.544 | +0.171 +0.179 | likely>sharp likely>sharp
c56/R52_3452 >=6400    | 0.990 0.980 | 0.955 0.955 0.994 | 0.953 0.954 0.000 | -0.181 -0.170 | sharp>likely sharp>likely
```

Summary of the 33 frames (medians over the frames with a value; number of frames in brackets):
- s1 mask IoU 0.994 (32), min 0.977; s1 box IoU 0.997 (32), min 0.977.
- s2 as run 0.979 (28), box only 0.979 (28), net only 0.992 (31, min 0.983).
- In 26 of the 28 frames with both values, as run and box only differ by 0.01 or less.
- s3 final mask, fast 0.977 (28), hybrid 0.976 (28).
- `segment_box` returned no mask under the fast seed box in 5 frames (the exact seed box gave a mask in 3 of them under the fast session, net only); the frame then
  keeps the box measure (src `box`) and the level changes from the mask-based one.
- The hybrid's level equals the exact level in 12 of the 33 frames; in 21 it still differs. The 21 and the frames that changed only in the hybrid run
  (28 changed in total, 0.0731 of 383) are not separated further here.
- The zone box (the measured sharpest zone) overlaps little between exact and fast in many frames (IoU 0.000 to 0.996, median 0.404, 27 frames) while the masks overlap by 0.95 or more in most of them (s3 median 0.977).

### Unverified or limited (follow-up)

- The hybrid wraps `subject.segment_box` and swaps the module session during the call (lock-protected); the whole-frame detect of the viewer
  ran on the fast session. Other crop passes (the tracker's `find_subject`) were not routed to the exact session. The sweep ran one seed at a time.
- Seed box differences: the hybrid and fast seed boxes come from the same fp16 detect; box only (exact session, fast box) shows the crop pass alone
  already moves the mask by about as much as the whole fast pipeline. A direct level count with the exact session and a 1-3 px shifted box was not run.
- The 1-px control moves the mask by one mask pixel (detector resolution of the crop, not one full-resolution pixel); its size in full-resolution pixels
  varies with the box size. Erode and dilate act after `segment_box`; they do not change the crop, the box or the detections.
- The control and hybrid runs were driven on the 383 frames of the fast list, and compared against the exact seeds of the earlier run.
- Timing load was 5.7 to 7.0 (shared machine), 58 warm frames per variant, the first 6 of 64 dropped; the timed crop pass uses the exact-run pick box
  for every variant, not each variant's own pick box.
- Agent labels were not used; no human ratings were read.
- Scratch viewers ran on ports 8103 and 8104 (hybrid, erode on 8103; dilate on 8104); all stopped by PID.
