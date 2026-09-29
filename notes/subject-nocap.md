# Subject mode: 2048 px cap on the measurement region removed

## What changed

The Subject-mode measurement region (`subject_cpu.sm_region`, the library's `mask_region`) was limited to a long side of 2048 px. A larger subject was measured only on a 2048 px window around the mask centroid. The cap is gone: the region is the subject mask's bounding box plus the 8 px band dilation plus a 32 px margin, clipped to the image.

- sharplib, branch `subject-nocap`: `MASK_MAX_BOX` and the centroid clamp in `mask_region` (`src/sharp.cpp`) removed; header comment updated. C ABI unchanged, `sharp_version()` stays 3.
- Magpie: `field/subject_cpu.py` `sm_region` no longer caps; `mask_features` sizes the tile output array from the crop (`_tiles_cap`, minimum `TILES_CAP` 4096) so a large crop cannot overflow it. `SM_V` m3 to m4 (variant `m4n`), which changes the tracked stamp, so cached Subject results are recomputed. `docs/viewer/ALGORITHMS.md` and `docs/viewer/FOCUS-MODEL.md` updated.
- The cap was added with the first mask-aware call (sharplib commit 1c88a49). The commit gives no reason; it bounds the crop and so the work and memory of one call.
- Not changed: `SUBJ_MAX` 1600 (the AF-box-mode subject crop for the segmentation network) is a separate limit.

## Method

Detections were run once (stage 1) and saved; both variants score the same masks. Before = the baseline library (main) with the old region rule; after = the new library and rule. 201 frames from the EOS card (evenly spread over the subject size, plus R52_8510) and 154 from the park1 set. `frame.subject_sources` timed 3 times per frame (median of 3 per frame), warm cache, single thread; peak RSS from `ru_maxrss`; an 8-thread pass for memory under load. Scratch: `<scratch>/nocap/`.

## Results

| | EOS (201) | park1 (154) |
|---|---|---|
| frames with region over 2048 px | 57 (28.4 %) | 36 (23.4 %) |
| total `subject_sources` ms, all frames, before: median / p90 / max | 460 / 1213 / 2752 | 453 / 1174 / 1239 |
| total ms, all frames, after | 435 / 1271 / 1860 | 483 / 1307 / 3526 |
| total ms, frames over 2048 px, before | 1192 / 1454 / 2752 | 1164 / 1218 / 1239 |
| total ms, frames over 2048 px, after | 1204 / 1638 / 1860 | 1177 / 3447 / 3526 |
| library measure ms (`sm_ms`), over-2048 frames, before | 53 / 63 / 91 | 51 / 59 / 60 |
| library measure ms, over-2048 frames, after | 99 / 359 / 447 | 74 / 195 / 411 |
| peak RSS, 1 thread, before / after (MB) | 2003 / 3814 | 1597 / 2448 |
| peak RSS, 8 threads, before / after (MB) | 5923 / 14780 | 5322 / 8527 |
| 8-thread wall for the set, before / after (s) | 69.9 / 74.4 | 57.3 / 85.0 |

The total is dominated by the JPEG decode (about 1.2 s on a large frame); the library measure is 5 to 10 percent of it. The per-frame max in the "all frames" rows is partly noise from the machine (the same frames were timed once per pass and the max moves between runs). The library measure grows 1.5x to 2x at the median and up to 7x at the tail for the largest subjects. Memory is the real cost: a whole-frame subject holds a float plane of 4 B per pixel per worker (about 180 MB at 8192 x 5464), so 8 workers on very large subjects peak at 8.5 to 14.8 GB in this test, against 5.3 to 5.9 GB before.

Score change (after minus before, p of the Subject Score):

| | EOS | park1 |
|---|---|---|
| p delta, all frames: median abs / p5 / p95 | 0.000 / -0.053 / 0.012 | 0.000 / -0.041 / 0.071 |
| p delta, over-2048 frames: mean / median abs | -0.042 / 0.017 | 0.011 / 0.054 |
| p delta range | -0.809 to 0.257 | -0.384 to 0.303 |
| band changes | 11 of 201 (all in the 57 large) | 10 of 154 (all in the 36 large) |

EOS band moves: unsure to soft 3, soft to unsure 2, likely to unsure 2, unsure to likely 1, sharp to soft 1, sharp to likely 1, likely to soft 1. park1: likely to unsure 3, soft to unsure 3, unsure to likely 2, sharp to likely 1, likely to sharp 1. Frames whose region was not capped are unchanged (delta 0).

R52_8510 (subject box about 3468 x 2205):

| | region (x0, y0, x1, y1) | p | band | tiles in band | library ms |
|---|---|---|---|---|---|
| before | 2539, 2223, 4587, 4271 (2048 x 2048) | 0.363 | unsure | 26 of 141 | 60 to 67 |
| after | 1780, 1999, 5337, 4289 (3557 x 2290) | 0.620 | likely | 53 of 197 | 100 |

In the headless viewer (port 8097, `MAGPIE_SHARPLIB` set to the new build), the library view of R52_8510 in Subject mode reports region x0 1787, y0 2005, w 3493, h 2273, which covers the whole subject box [1827, 2045, 5295, 4251]. Its score there is p 0.588, band likely (the viewer's own mask differs a little from the stage-1 mask).

## Accuracy on rated frames

The research data holds one human-rated set with subject boxes and packed masks (the Subject-mode feature table, ratings from the person who shot it; not the viewer's live ratings file). Only 23 rated frames (11 bursts) have a subject over 1968 px (sharp 13, slight 6, wrongpart 3, nobird 1). AUC of sharp against the rest, Subject Score recomputed from the packed masks:

- before 0.869, after 0.854
- change -0.014, burst-level bootstrap 95 % CI [-0.057, 0.000] (2000 resamples)
- p delta on these frames: mean 0.000, range -0.056 to 0.152; one band change

This is very low power. It shows no gain and no loss beyond a small negative drift; it cannot confirm that measuring the whole subject is more accurate. No agent-rated set with large subjects was used. The Subject Score coefficients were fitted on features from the capped region, so a refit on m4 features is the proper follow-up.

## Not tested

- Windows and macOS builds (the change removes code only, no new intrinsics).
- GPU and ncnn detector paths.
- The `SUBJ_MAX` 1600 crop used in AF-box mode.
- `native.check()` (the focuskern/boxkern kernels) in the worktree: it reports "not built" because the worktree has no `field/native/build`; the main checkout reports True. This change does not touch those kernels.
