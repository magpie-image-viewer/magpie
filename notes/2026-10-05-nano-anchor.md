2026-10-05: the Nano Tracker was removed from the runtime (unreliable; YOLO anchors made it worse). This note and the script are the record.

# Anchored Nano spike: NanoTrack with a YOLO detection every N frames, 2026-10-05

Research only; `field/` is untouched. Script: `analysis-scripts/track/anchor_eval.py` (throwaway). No verdict is given here.

## Context

Question: does running the detector on anchor frames every N frames, and re-seeding NanoTrack from the detection when the two disagree, remove the silent drift of the Nano Tracker at a fraction of the Detector Tracker's cost (hypothesis H)? The decision it feeds is an "Anchored Nano" option with a configurable N, and perhaps the Automatic pick, if at some N (1) the all-ten paired hit-rate difference against the Detector Tracker has a CI that includes 0 or is above it, (2) the pan-four difference has a CI that includes 0, and (3) the per-frame time is at most half the Detector Tracker's. Kill: no N meets (2) and (3) together, or the non-anchor hit rate is not above plain Nano's on the pan four.

## Protocol

- Data limits: **seven bursts, not ten**. The dive, pigeon and flyer bursts are on an SSD that was not mounted. Used: crow (3242..3280), bldg (6731..6770), sparrow (7519..7556) as the "old three"; pan142 (142..184), pan329 (329..351), pan687 (687..711), pan730 (730..757) as the "pan four". 236 frames, seed on frame 0 of each burst (one direction). Pan frames come from a read-only burst copy folder (`ANCHOR_PAN`), the others from `$MAGPIE_RAWS` (park1). So criterion (1) cannot be evaluated as written ("all ten"); "all seven" stands in for it, and the old group has three bursts, so its CIs are coarse.
- Seeds: the detector's whole-frame pick on frame 0 (crow: the box of the earlier note; pan142: the lower pigeon; pan730: hand placed, about (4980, 1770, 5470, 2250), the detector misses it). The earlier seed lists and `eval.py` could not be recovered: seeds and chain were rebuilt.
- Reference: **detector-derived chain, not human ground truth, and it favours the Detector Tracker.** Chain: from the seed box forward, on each frame the detector runs in the region of the last chain box (grown 1.5 x its long side x (1 + frames since last link, at most `MAX_COAST`)), and the same-class (class 14) detection of confidence >= 0.3 that `track._pick_det` accepts extends it. This is the Detector Tracker's own association rule, so circularity is high. A first version took the nearest detection without gates; it wandered to the other pigeon on pan142 and to false leaf boxes on pan329 and was dropped (its results are not reported). Reference frames (seed frame excluded, it is trivially a hit): crow 32, bldg 38, sparrow 34, pan142 33, pan329 14, pan687 21, pan730 15 = 187. The earlier note's counts (including the seed frame) were 39, 39, 38, 40, 17, 24, 15; ours with the seed are 33, 39, 35, 34, 15, 22, 16, so crow, pan142, pan329 and pan687 have fewer links. The numbers are not comparable to the 10-03 note frame by frame (for example the Detector Tracker has 0.925 here against 0.811 there, plain Nano 0.791 against 0.766).
- pan329 caveat: after about frame 8 the bird is out of sight (the earlier note: "stayed on the leaf after the bird moved"). The chain has links on boxes that are not the bird (large boxes at the top left, see the overlays), so pan329 scores mean little.
- hit = IoU >= 0.5 with the chain box; frames with no chain box are not scored. Mean IoU counts a missing tracker box as 0.
- Conditions: `combined` (Detector Tracker), `nano`, and A(N, rule) for N in 2, 3, 4, 6, 8, 12 and rule `reseed` or `refresh`, plus A(6, reseed) with the area trigger (more than 1.5x / less than 1/1.5x against the previous box). A(N) is a copy of `track._nano_step` with an anchor block, swapped in at run time. Anchor frames: every N-th frame counted from the seed. Association references on an anchor frame are those of the low-score path (the predicted box, plus the Nano box when its score is at least `NANO_REF`); the brief said "the current Nano box" and this is the least surprising reading. The detection is reused when the same frame also has a low Nano score (no second call). When nothing is associable the Nano box stays, or the existing coast / Template NCC logic runs. Existing `NANO_OK` and `REACQ_*` detector paths stay and their calls count.
- Check: A(0) (no anchors) gives the same boxes and `how` values as `track.track(tracker='nano')` on all seven bursts.
- Non-anchor frames: frames on which the variant ran no detector call at all (anchors, low-score re-detects and re-acquisitions all excluded). Plain Nano and the Detector Tracker are scored on exactly the variant's non-anchor frames ("nano on same", "combined on same").
- CI: paired pooled hit-rate difference, bootstrap over bursts (resampling bursts with replacement, 20000 resamples, seed 20261005). With 3 and 4 bursts the CIs are coarse and often degenerate (a 0.000 interval means every resample gave the same value).
- Timing: `time.perf_counter` around `track.track` over all seven bursts, frames pre-read in memory, models warm, one discarded warm-up pass, median of 3 sequential passes, ms per frame = wall / 236. `os.getloadavg()` 1-minute load recorded before each pass; the script waits up to 10 minutes for a load of 2 or less (never needed; recorded loads were 0.8 to 2.0 per pass, other agents were active on the machine, so not strictly isolated). Default `MAGPIE_NANO_THREADS` = 2 (NanoTrack onnxruntime intra-op threads). The detector model runs as the default backend (ncnn on the iGPU; the ort thread default of 8 applies only to a CPU fallback and is reported as `det_ort_threads` 8 in the timing json). Machine: 16 logical CPUs.

## Raw numbers (reference = detector chain, not human ground truth)

The block at the end holds every condition: detector calls, hit rate on all scored frames and on non-anchor frames (with plain Nano and the Detector Tracker on the same frames), paired differences with CIs for all seven, old three and pan four, and per burst hits. Summary of the main rows (hit rate on all scored frames, all seven / old three / pan four; non-anchor rate and plain Nano on the same frames, all seven; detector calls per frame; ms per frame):

- combined: 0.925 / 0.942 / 0.904; 1.004 calls per frame; 234.2 ms.
- nano: 0.791 / 0.894 / 0.663; non-anchor 0.821; 0.136 calls per frame (low-score re-detects); 76.9 ms.
- A2 reseed: 0.738 / 0.913 / 0.518; non-anchor 0.730 (nano on same 0.809); 0.555 calls; 163.1 ms.
- A3 reseed: 0.722 / 0.885 / 0.518; 0.712 (0.814); 0.407; 129.1 ms.
- A4 reseed: 0.679 / 0.827 / 0.494; 0.672 (0.813); 0.335; 117.7 ms.
- A6 reseed: 0.717 / 0.885 / 0.506; 0.721 (0.816); 0.258; 101.8 ms.
- A8 reseed: 0.743 / 0.808 / 0.663; 0.766 (0.831); 0.229; 116.1 ms (passes 102.9, 119.3, 116.1: noisy).
- A12 reseed: 0.749 / 0.817 / 0.663; 0.764 (0.820); 0.195; 92.5 ms.
- A3 refresh: 0.754 / 0.923 / 0.542; 0.754 (0.822); 0.394; 136.8 ms.
- A6 refresh: 0.765 / 0.942 / 0.542; 0.762 (0.816); 0.246; 102.8 ms.
- A2, A4, A8, A12 refresh: all seven 0.850, 0.834, 0.840, 0.834; pan four 0.783, 0.699, 0.687, 0.699; non-anchor all seven 0.796, 0.827, 0.862, 0.839 (nano on same 0.806, 0.813, 0.811, 0.810); calls per frame 0.530, 0.309, 0.212, 0.161 (not timed).
- A6 reseed with the area trigger: identical to A6 reseed. The trigger fired on no frame (0 extra detector calls). In plain Nano's output 5 of 229 box-to-box area steps exceed 1.5x (13 exceed 1.2x), but none of them came from the NanoTrack head's own box on the frames where the trigger was evaluated; the steps come from coast, NCC or detector boxes. Lower thresholds were not run.

Pan-four paired differences against the Detector Tracker (all frames, CI over 4 bursts): nano -0.241 [-0.373, -0.133]; A2 reseed -0.386 [-0.583, -0.114]; A3 reseed -0.386 [-0.562, -0.143]; A4 reseed -0.410 [-0.583, -0.171]; A6 reseed -0.398 [-0.562, -0.171]; A8 reseed -0.241 [-0.373, -0.133]; A12 reseed -0.241 [-0.373, -0.133]; A2 refresh -0.120 [-0.146, -0.086]; A3 refresh -0.361 [-0.593, -0.114]; A4 refresh -0.205 [-0.364, -0.114]; A6 refresh -0.361 [-0.566, -0.123]; A8 refresh -0.217 [-0.373, -0.120]; A12 refresh -0.205 [-0.373, -0.106]. All CIs are below zero here, so criterion (2) is not met by any N under this reference. The same on non-anchor frames and the all-seven and old-three rows are in the block.

Pan-four non-anchor hit rate of the variant against plain Nano on the same frames (the kill test): reseed N 2/3/4/6/8/12: 0.550/0.538/0.525/0.523/0.734/0.700 against 0.700/0.712/0.695/0.708/0.734/0.714. Refresh N 2/3/4/6/8/12: 0.732/0.560/0.700/0.538/0.731/0.716 against 0.707/0.720/0.700/0.708/0.701/0.689. Paired differences (variant minus nano, non-anchor, pan four): reseed A6 -0.185 [-0.363, 0.000]; refresh A2 +0.024 [-0.054, +0.146]; refresh A8 +0.030 [0.000, +0.049]; others in the block. The `reseed` rule is below plain Nano on non-anchor frames at N up to 6 (the new template is the detector's box, which on these frames is a worse template than the seed's). At N = 8 and 12 the pan-four rows equal plain Nano (the anchors fell on frames that changed nothing).

Note on non-monotonic curves: which frames become anchors depends on N (counted from the seed), and with 4 to 7 bursts of 14 to 41 frames a few frames move a rate by several points. Differences between neighbouring N are within noise.

## Timing and breakdown

Tool: `time.perf_counter` around `track.track`, see Protocol. Tracker wall ms per frame (median of 3, load before each pass 0.8 to 2.0): combined 234.2; nano 76.9; A2 reseed 163.1; A3 reseed 129.1; A4 reseed 117.7; A6 reseed 101.8; A8 reseed 116.1; A12 reseed 92.5; A3 refresh 136.8; A6 refresh 102.8. Half the Detector Tracker is 117.1 ms: A6 and A12 (both rules measured at A6) are below it, A8 reseed (noisy) and A4 reseed are at its edge (116.1 and 117.7).

Breakdown (a separate profiled pass, ms per frame over 236 frames; the profiled pass has its own wall time):

- plain Nano: wall 80.5; crop decode 46.4; NanoTrack backbone 1.7 (247 runs); head 1.2 (229 runs); post-processing 0.1; Template NCC fallback 4.5; detector 24.4 (32 calls, 180.0 ms per call); rest (frame reads, seed) about 2.
- A(6, reseed): wall 104.7; crop decode 47.1; backbone 1.7 (258 runs); head 1.2; post 0.1; NCC 2.8; detector 47.3 (61 calls, 182.9 ms per call).
- Detector Tracker: wall 239.5; grey / crop decode 66.4; NCC 50.8; detector 178.8 (237 calls, 178.1 ms per call).

So the NanoTrack models cost about 3 ms per frame; the cost of plain Nano is the full-resolution JPEG crop decode (46 ms) plus the Template NCC fallback; one detector call costs about 180 ms.

Threads (side finding only, default unchanged): nano / A6 reseed in ms per frame with `MAGPIE_NANO_THREADS` 1: 75.5 / 99.1; 2 (default): 76.9 / 101.8; 4: 85.8 / 110.1. No gain from more threads (the model is a small share of the cost). onnxruntime thread counts: NanoTrack sessions 2 (default `MAGPIE_NANO_THREADS`); detector sessions would use `default_ort_threads()` = 8 on this machine on the CPU path, but the default run used ncnn on the iGPU.

## Subject mask question (from code reading, plus a count)

- Reading: `af_viewer.track_burst` measures every tracked box on its own, whatever tracker made it: `track_subject(jpg, W, H, box, ...)` (`af_viewer.py`) calls `subject.segment_box` on a tight crop around the box (a detector run) and takes its mask; if there is no detection or no mask in the box it falls back to the Box Ellipse of the box (`subject.box_ellipse`), and to the plain box measurement when even that gives no level. The tracker's own seed mask and `_remap_mask` only weight the Template Tracker's template; they never reach the Subject level. So NanoTrack frames get a detector mask (cropped to the Nano box) or a Box Ellipse, anchor frames get the same through the same path (their box is the detector's box), and Anchored Nano changes Subject levels against the Detector Tracker on non-anchor frames only through the box it tracks (a different box gives a different crop and ellipse), not through a different mask source.
- Count (`segment_box` on the tracked boxes, mask or ellipse): Detector Tracker 223 mask / 12 ellipse of 235 boxed frames; plain Nano 208 / 28 of 236 (on frames without a tracker detector call: 195 / 16); A(6, reseed) 213 / 23 of 236 (on frames without a tracker detector call: 167 / 15). The class argument was not passed (None), unlike the viewer.
- Consequence to check, unverified: with the Subject measurement on, the viewer already pays one `segment_box` detector run per frame even for Nano frames, so the tracker saving may be smaller than the tracker-only timings above. It was not timed.

## Overlays (scratch, not tracked)

Side by side at 1/8 scale, left to right Detector Tracker (orange), plain Nano (pink), A(6, reseed) (cyan); the reference chain box in white. Files in `<scratch>/nano-anchor/`: `overlay_pan142_R52_0145.png`, `overlay_pan142_R52_0146.png`, `overlay_pan329_R52_0343.png` to `overlay_pan329_R52_0346.png`, `overlay_pan687_R52_0690.png`, `overlay_pan687_R52_0699.png`. Raws from `$MAGPIE_RAWS` / the burst copy folder. In pan142 R52_0145 the chain box is on the upper pigeon while all three trackers hold the lower pigeon, which sits at the bottom edge (a reference artefact); in pan329 R52_0344 the chain box is a large box at the top left that is not the bird.

## Open questions

- The reference favours the Detector Tracker by construction (same detector, same association rule), and on the first, flawed chain the picture was different (the Anchored variants then sat near the Detector Tracker). The ranking therefore depends on the chain. A hand-drawn box set on the pan bursts would settle it.
- Why does the `reseed` rule hurt non-anchor frames at N up to 6? Hypothesis (untested): the detector box differs in extent from what NanoTrack's own box would be, so the fresh template is worse than the old one. A variant that re-seeds with the detection's centre and Nano's size is untested.
- The area trigger never fired at 1.5; lower thresholds untested.
- The three bursts not available (dive, pigeon, flyer) are where plain Nano beat the Detector Tracker (flyer, bldg), so the all-ten test may differ.
- Per-frame Subject measurement already runs a detector crop (see mask answer): does the real viewer cost per frame fall with Anchored Nano at all?

## Raw per-condition output

`<scratch>/nano-anchor/report.txt` as produced by `anchor_eval.py report`; "all" = every scored frame, "non-anchor" = frames without a tracker detector call. The tail of the file lists per-burst hits (all; non-anchor).

```
Scored frames per burst (reference present, seed excluded): {'crow': 32, 'bldg': 38, 'sparrow': 34, 'pan142': 33, 'pan329': 14, 'pan687': 21, 'pan730': 15}

== combined
  detector calls 237 over 236 frames = 1.004 per frame (seed-phase calls 7)
  all seven: all 173/187 = 0.925 (iou 0.895); non-anchor 0/0 = 0.000 (iou nan); nano on same 0/0 = 0.000; combined on same 0/0 = 0.000
  old three: all 98/104 = 0.942 (iou 0.912); non-anchor 0/0 = 0.000 (iou nan); nano on same 0/0 = 0.000; combined on same 0/0 = 0.000
  pan four: all 75/83 = 0.904 (iou 0.874); non-anchor 0/0 = 0.000 (iou nan); nano on same 0/0 = 0.000; combined on same 0/0 = 0.000

== nano
  detector calls 32 over 236 frames = 0.136 per frame (seed-phase calls 7)
  all seven: all 148/187 = 0.791 (iou 0.623); non-anchor 142/173 = 0.821 (iou 0.639); nano on same 142/173 = 0.821; combined on same 160/173 = 0.925
  old three: all 93/104 = 0.894 (iou 0.690); non-anchor 88/99 = 0.889 (iou 0.678); nano on same 88/99 = 0.889; combined on same 94/99 = 0.949
  pan four: all 55/83 = 0.663 (iou 0.540); non-anchor 54/74 = 0.730 (iou 0.586); nano on same 54/74 = 0.730; combined on same 66/74 = 0.892
  all seven diff vs combined, all frames: -0.134 [-0.244, -0.050]
  old three diff vs combined, all frames: -0.048 [-0.147, +0.000]
  pan four diff vs combined, all frames: -0.241 [-0.373, -0.133]
  per burst (hits/scored all; hits/scored non-anchor):
    crow: 28/32 (iou 0.66); 25/29
    bldg: 38/38 (iou 0.77); 37/37
    sparrow: 27/34 (iou 0.62); 26/33
    pan142: 26/33 (iou 0.61); 25/29
    pan329: 6/14 (iou 0.39); 6/14
    pan687: 16/21 (iou 0.65); 16/20
    pan730: 7/15 (iou 0.37); 7/11

== A2_reseed
  detector calls 131 over 236 frames = 0.555 per frame (seed-phase calls 7)
  all seven: all 138/187 = 0.738 (iou 0.585); non-anchor 65/89 = 0.730 (iou 0.573); nano on same 72/89 = 0.809; combined on same 81/89 = 0.910
  old three: all 95/104 = 0.913 (iou 0.716); non-anchor 43/49 = 0.878 (iou 0.689); nano on same 44/49 = 0.898; combined on same 46/49 = 0.939
  pan four: all 43/83 = 0.518 (iou 0.421); non-anchor 22/40 = 0.550 (iou 0.431); nano on same 28/40 = 0.700; combined on same 35/40 = 0.875
  all seven diff vs combined, all frames: -0.187 [-0.404, -0.018]
  all seven diff vs combined, non-anchor frames: -0.180 [-0.398, +0.000]
  all seven diff vs nano, all frames: -0.053 [-0.221, +0.106]
  all seven diff vs nano, non-anchor frames: -0.079 [-0.250, +0.108]
  old three diff vs combined, all frames: -0.029 [-0.158, +0.059]
  old three diff vs combined, non-anchor frames: -0.061 [-0.222, +0.059]
  old three diff vs nano, all frames: +0.019 [-0.158, +0.206]
  old three diff vs nano, non-anchor frames: -0.020 [-0.222, +0.235]
  pan four diff vs combined, all frames: -0.386 [-0.583, -0.114]
  pan four diff vs combined, non-anchor frames: -0.325 [-0.574, +0.000]
  pan four diff vs nano, all frames: -0.145 [-0.368, +0.077]
  pan four diff vs nano, non-anchor frames: -0.150 [-0.356, +0.079]
  per burst (hits/scored all; hits/scored non-anchor):
    crow: 29/32 (iou 0.70); 12/14
    bldg: 32/38 (iou 0.74); 14/18
    sparrow: 34/34 (iou 0.71); 17/17
    pan142: 12/33 (iou 0.29); 6/17
    pan329: 6/14 (iou 0.39); 4/8
    pan687: 18/21 (iou 0.68); 8/10
    pan730: 7/15 (iou 0.37); 4/5

== A3_reseed
  detector calls 96 over 236 frames = 0.407 per frame (seed-phase calls 7)
  all seven: all 135/187 = 0.722 (iou 0.578); non-anchor 84/118 = 0.712 (iou 0.570); nano on same 96/118 = 0.814; combined on same 111/118 = 0.941
  old three: all 92/104 = 0.885 (iou 0.708); non-anchor 56/66 = 0.848 (iou 0.682); nano on same 59/66 = 0.894; combined on same 63/66 = 0.955
  pan four: all 43/83 = 0.518 (iou 0.417); non-anchor 28/52 = 0.538 (iou 0.428); nano on same 37/52 = 0.712; combined on same 48/52 = 0.923
  all seven diff vs combined, all frames: -0.203 [-0.402, -0.054]
  all seven diff vs combined, non-anchor frames: -0.229 [-0.396, -0.091]
  all seven diff vs nano, all frames: -0.070 [-0.220, +0.074]
  all seven diff vs nano, non-anchor frames: -0.102 [-0.260, +0.059]
  old three diff vs combined, all frames: -0.058 [-0.158, +0.029]
  old three diff vs combined, non-anchor frames: -0.106 [-0.200, +0.000]
  old three diff vs nano, all frames: -0.010 [-0.158, +0.176]
  old three diff vs nano, non-anchor frames: -0.045 [-0.200, +0.182]
  pan four diff vs combined, all frames: -0.386 [-0.562, -0.143]
  pan four diff vs combined, non-anchor frames: -0.385 [-0.526, -0.163]
  pan four diff vs nano, all frames: -0.145 [-0.342, +0.038]
  pan four diff vs nano, non-anchor frames: -0.173 [-0.370, +0.000]
  per burst (hits/scored all; hits/scored non-anchor):
    crow: 27/32 (iou 0.69); 15/19
    bldg: 32/38 (iou 0.72); 20/25
    sparrow: 33/34 (iou 0.71); 21/22
    pan142: 13/33 (iou 0.30); 9/21
    pan329: 6/14 (iou 0.39); 5/10
    pan687: 17/21 (iou 0.65); 9/13
    pan730: 7/15 (iou 0.37); 5/8

== A4_reseed
  detector calls 79 over 236 frames = 0.335 per frame (seed-phase calls 7)
  all seven: all 127/187 = 0.679 (iou 0.543); non-anchor 90/134 = 0.672 (iou 0.536); nano on same 109/134 = 0.813; combined on same 124/134 = 0.925
  old three: all 86/104 = 0.827 (iou 0.646); non-anchor 59/75 = 0.787 (iou 0.623); nano on same 68/75 = 0.907; combined on same 72/75 = 0.960
  pan four: all 41/83 = 0.494 (iou 0.414); non-anchor 31/59 = 0.525 (iou 0.424); nano on same 41/59 = 0.695; combined on same 52/59 = 0.881
  all seven diff vs combined, all frames: -0.246 [-0.435, -0.082]
  all seven diff vs combined, non-anchor frames: -0.254 [-0.435, -0.081]
  all seven diff vs nano, all frames: -0.112 [-0.267, +0.054]
  all seven diff vs nano, non-anchor frames: -0.142 [-0.291, +0.037]
  old three diff vs combined, all frames: -0.115 [-0.250, +0.059]
  old three diff vs combined, non-anchor frames: -0.173 [-0.381, +0.038]
  old three diff vs nano, all frames: -0.067 [-0.250, +0.206]
  old three diff vs nano, non-anchor frames: -0.120 [-0.381, +0.192]
  pan four diff vs combined, all frames: -0.410 [-0.583, -0.171]
  pan four diff vs combined, non-anchor frames: -0.356 [-0.563, -0.083]
  pan four diff vs nano, all frames: -0.169 [-0.368, +0.000]
  pan four diff vs nano, non-anchor frames: -0.169 [-0.325, +0.000]
  per burst (hits/scored all; hits/scored non-anchor):
    crow: 20/32 (iou 0.47); 11/21
    bldg: 32/38 (iou 0.74); 22/28
    sparrow: 34/34 (iou 0.71); 26/26
    pan142: 12/33 (iou 0.29); 9/24
    pan329: 6/14 (iou 0.39); 5/11
    pan687: 16/21 (iou 0.65); 11/15
    pan730: 7/15 (iou 0.37); 6/9

== A6_reseed
  detector calls 61 over 236 frames = 0.258 per frame (seed-phase calls 7)
  all seven: all 134/187 = 0.717 (iou 0.582); non-anchor 106/147 = 0.721 (iou 0.573); nano on same 120/147 = 0.816; combined on same 137/147 = 0.932
  old three: all 92/104 = 0.885 (iou 0.714); non-anchor 72/82 = 0.878 (iou 0.690); nano on same 74/82 = 0.902; combined on same 79/82 = 0.963
  pan four: all 42/83 = 0.506 (iou 0.418); non-anchor 34/65 = 0.523 (iou 0.425); nano on same 46/65 = 0.708; combined on same 58/65 = 0.892
  all seven diff vs combined, all frames: -0.209 [-0.407, -0.057]
  all seven diff vs combined, non-anchor frames: -0.211 [-0.380, -0.079]
  all seven diff vs nano, all frames: -0.075 [-0.224, +0.067]
  all seven diff vs nano, non-anchor frames: -0.095 [-0.255, +0.055]
  old three diff vs combined, all frames: -0.058 [-0.158, +0.029]
  old three diff vs combined, non-anchor frames: -0.085 [-0.161, +0.000]
  old three diff vs nano, all frames: -0.010 [-0.158, +0.176]
  old three diff vs nano, non-anchor frames: -0.024 [-0.161, +0.179]
  pan four diff vs combined, all frames: -0.398 [-0.562, -0.171]
  pan four diff vs combined, non-anchor frames: -0.369 [-0.532, -0.145]
  pan four diff vs nano, all frames: -0.157 [-0.342, +0.000]
  pan four diff vs nano, non-anchor frames: -0.185 [-0.363, +0.000]
  per burst (hits/scored all; hits/scored non-anchor):
    crow: 27/32 (iou 0.68); 19/23
    bldg: 32/38 (iou 0.74); 26/31
    sparrow: 33/34 (iou 0.71); 27/28
    pan142: 13/33 (iou 0.30); 11/26
    pan329: 6/14 (iou 0.39); 6/13
    pan687: 16/21 (iou 0.65); 11/16
    pan730: 7/15 (iou 0.37); 6/10

== A8_reseed
  detector calls 54 over 236 frames = 0.229 per frame (seed-phase calls 7)
  all seven: all 139/187 = 0.743 (iou 0.596); non-anchor 118/154 = 0.766 (iou 0.612); nano on same 128/154 = 0.831; combined on same 142/154 = 0.922
  old three: all 84/104 = 0.808 (iou 0.641); non-anchor 71/90 = 0.789 (iou 0.623); nano on same 81/90 = 0.900; combined on same 85/90 = 0.944
  pan four: all 55/83 = 0.663 (iou 0.540); non-anchor 47/64 = 0.734 (iou 0.596); nano on same 47/64 = 0.734; combined on same 57/64 = 0.891
  all seven diff vs combined, all frames: -0.182 [-0.276, -0.086]
  all seven diff vs combined, non-anchor frames: -0.156 [-0.243, -0.056]
  all seven diff vs nano, all frames: -0.048 [-0.158, +0.073]
  all seven diff vs nano, non-anchor frames: -0.065 [-0.194, +0.072]
  old three diff vs combined, all frames: -0.135 [-0.250, +0.029]
  old three diff vs combined, non-anchor frames: -0.156 [-0.308, +0.032]
  old three diff vs nano, all frames: -0.087 [-0.250, +0.176]
  old three diff vs nano, non-anchor frames: -0.111 [-0.308, +0.161]
  pan four diff vs combined, all frames: -0.241 [-0.373, -0.133]
  pan four diff vs combined, non-anchor frames: -0.156 [-0.222, -0.066]
  pan four diff vs nano, all frames: +0.000 [+0.000, +0.000]
  pan four diff vs nano, non-anchor frames: +0.000 [+0.000, +0.000]
  per burst (hits/scored all; hits/scored non-anchor):
    crow: 20/32 (iou 0.47); 15/26
    bldg: 31/38 (iou 0.72); 26/33
    sparrow: 33/34 (iou 0.71); 30/31
    pan142: 26/33 (iou 0.61); 21/25
    pan329: 6/14 (iou 0.39); 6/12
    pan687: 16/21 (iou 0.65); 13/17
    pan730: 7/15 (iou 0.37); 7/10

== A12_reseed
  detector calls 46 over 236 frames = 0.195 per frame (seed-phase calls 7)
  all seven: all 140/187 = 0.749 (iou 0.600); non-anchor 123/161 = 0.764 (iou 0.607); nano on same 132/161 = 0.820; combined on same 149/161 = 0.925
  old three: all 85/104 = 0.817 (iou 0.647); non-anchor 74/91 = 0.813 (iou 0.640); nano on same 82/91 = 0.901; combined on same 87/91 = 0.956
  pan four: all 55/83 = 0.663 (iou 0.540); non-anchor 49/70 = 0.700 (iou 0.564); nano on same 50/70 = 0.714; combined on same 62/70 = 0.886
  all seven diff vs combined, all frames: -0.176 [-0.273, -0.082]
  all seven diff vs combined, non-anchor frames: -0.161 [-0.234, -0.083]
  all seven diff vs nano, all frames: -0.043 [-0.150, +0.074]
  all seven diff vs nano, non-anchor frames: -0.056 [-0.166, +0.063]
  old three diff vs combined, all frames: -0.125 [-0.250, +0.029]
  old three diff vs combined, non-anchor frames: -0.143 [-0.269, +0.000]
  old three diff vs nano, all frames: -0.077 [-0.250, +0.176]
  old three diff vs nano, non-anchor frames: -0.088 [-0.269, +0.161]
  pan four diff vs combined, all frames: -0.241 [-0.373, -0.133]
  pan four diff vs combined, non-anchor frames: -0.186 [-0.276, -0.113]
  pan four diff vs nano, all frames: +0.000 [+0.000, +0.000]
  pan four diff vs nano, non-anchor frames: -0.014 [-0.044, +0.000]
  per burst (hits/scored all; hits/scored non-anchor):
    crow: 20/32 (iou 0.47); 16/26
    bldg: 32/38 (iou 0.74); 28/34
    sparrow: 33/34 (iou 0.71); 30/31
    pan142: 26/33 (iou 0.61); 23/27
    pan329: 6/14 (iou 0.39); 6/14
    pan687: 16/21 (iou 0.65); 13/18
    pan730: 7/15 (iou 0.37); 7/11

== A2_refresh
  detector calls 125 over 236 frames = 0.530 per frame (seed-phase calls 7)
  all seven: all 159/187 = 0.850 (iou 0.775); non-anchor 74/93 = 0.796 (iou 0.667); nano on same 75/93 = 0.806; combined on same 85/93 = 0.914
  old three: all 94/104 = 0.904 (iou 0.830); non-anchor 44/52 = 0.846 (iou 0.732); nano on same 46/52 = 0.885; combined on same 49/52 = 0.942
  pan four: all 65/83 = 0.783 (iou 0.707); non-anchor 30/41 = 0.732 (iou 0.584); nano on same 29/41 = 0.707; combined on same 36/41 = 0.878
  all seven diff vs combined, all frames: -0.075 [-0.123, -0.016]
  all seven diff vs combined, non-anchor frames: -0.118 [-0.192, -0.029]
  all seven diff vs nano, all frames: +0.059 [-0.035, +0.172]
  all seven diff vs nano, non-anchor frames: -0.011 [-0.126, +0.128]
  old three diff vs combined, all frames: -0.038 [-0.094, +0.059]
  old three diff vs combined, non-anchor frames: -0.096 [-0.188, +0.059]
  old three diff vs nano, all frames: +0.010 [-0.094, +0.206]
  old three diff vs nano, non-anchor frames: -0.038 [-0.188, +0.235]
  pan four diff vs combined, all frames: -0.120 [-0.146, -0.086]
  pan four diff vs combined, non-anchor frames: -0.146 [-0.227, -0.033]
  pan four diff vs nano, all frames: +0.120 [+0.043, +0.254]
  pan four diff vs nano, non-anchor frames: +0.024 [-0.054, +0.146]
  per burst (hits/scored all; hits/scored non-anchor):
    crow: 25/32 (iou 0.74); 11/16
    bldg: 35/38 (iou 0.88); 16/19
    sparrow: 34/34 (iou 0.86); 17/17
    pan142: 28/33 (iou 0.78); 12/16
    pan329: 6/14 (iou 0.38); 4/8
    pan687: 19/21 (iou 0.76); 10/11
    pan730: 12/15 (iou 0.76); 4/6

== A3_refresh
  detector calls 93 over 236 frames = 0.394 per frame (seed-phase calls 7)
  all seven: all 141/187 = 0.754 (iou 0.658); non-anchor 89/118 = 0.754 (iou 0.618); nano on same 97/118 = 0.822; combined on same 112/118 = 0.949
  old three: all 96/104 = 0.923 (iou 0.799); non-anchor 61/68 = 0.897 (iou 0.728); nano on same 61/68 = 0.897; combined on same 65/68 = 0.956
  pan four: all 45/83 = 0.542 (iou 0.482); non-anchor 28/50 = 0.560 (iou 0.468); nano on same 36/50 = 0.720; combined on same 47/50 = 0.940
  all seven diff vs combined, all frames: -0.171 [-0.393, -0.021]
  all seven diff vs combined, non-anchor frames: -0.195 [-0.404, -0.043]
  all seven diff vs nano, all frames: -0.037 [-0.224, +0.124]
  all seven diff vs nano, non-anchor frames: -0.068 [-0.261, +0.111]
  old three diff vs combined, all frames: -0.019 [-0.062, +0.059]
  old three diff vs combined, non-anchor frames: -0.059 [-0.190, +0.045]
  old three diff vs nano, all frames: +0.029 [-0.062, +0.206]
  old three diff vs nano, non-anchor frames: +0.000 [-0.190, +0.227]
  pan four diff vs combined, all frames: -0.361 [-0.593, -0.114]
  pan four diff vs combined, non-anchor frames: -0.380 [-0.580, -0.143]
  pan four diff vs nano, all frames: -0.120 [-0.368, +0.153]
  pan four diff vs nano, non-anchor frames: -0.160 [-0.420, +0.095]
  per burst (hits/scored all; hits/scored non-anchor):
    crow: 26/32 (iou 0.72); 15/21
    bldg: 36/38 (iou 0.84); 24/25
    sparrow: 34/34 (iou 0.82); 22/22
    pan142: 11/33 (iou 0.30); 7/20
    pan329: 6/14 (iou 0.39); 5/9
    pan687: 18/21 (iou 0.73); 10/12
    pan730: 10/15 (iou 0.62); 6/9

== A4_refresh
  detector calls 73 over 236 frames = 0.309 per frame (seed-phase calls 7)
  all seven: all 156/187 = 0.834 (iou 0.699); non-anchor 115/139 = 0.827 (iou 0.652); nano on same 113/139 = 0.813; combined on same 129/139 = 0.928
  old three: all 98/104 = 0.942 (iou 0.774); non-anchor 73/79 = 0.924 (iou 0.716); nano on same 71/79 = 0.899; combined on same 75/79 = 0.949
  pan four: all 58/83 = 0.699 (iou 0.604); non-anchor 42/60 = 0.700 (iou 0.566); nano on same 42/60 = 0.700; combined on same 54/60 = 0.900
  all seven diff vs combined, all frames: -0.091 [-0.206, -0.010]
  all seven diff vs combined, non-anchor frames: -0.101 [-0.200, -0.023]
  all seven diff vs nano, all frames: +0.043 [-0.019, +0.118]
  all seven diff vs nano, non-anchor frames: +0.014 [-0.046, +0.101]
  old three diff vs combined, all frames: +0.000 [-0.053, +0.059]
  old three diff vs combined, non-anchor frames: -0.025 [-0.069, +0.038]
  old three diff vs nano, all frames: +0.048 [-0.053, +0.206]
  old three diff vs nano, non-anchor frames: +0.025 [-0.069, +0.192]
  pan four diff vs combined, all frames: -0.205 [-0.364, -0.114]
  pan four diff vs combined, non-anchor frames: -0.200 [-0.292, -0.080]
  pan four diff vs nano, all frames: +0.036 [+0.000, +0.077]
  pan four diff vs nano, non-anchor frames: +0.000 [-0.036, +0.054]
  per burst (hits/scored all; hits/scored non-anchor):
    crow: 28/32 (iou 0.68); 20/24
    bldg: 36/38 (iou 0.82); 27/29
    sparrow: 34/34 (iou 0.80); 26/26
    pan142: 27/33 (iou 0.72); 18/24
    pan329: 6/14 (iou 0.39); 5/10
    pan687: 18/21 (iou 0.72); 13/15
    pan730: 7/15 (iou 0.38); 6/11

== A6_refresh
  detector calls 58 over 236 frames = 0.246 per frame (seed-phase calls 7)
  all seven: all 143/187 = 0.765 (iou 0.643); non-anchor 112/147 = 0.762 (iou 0.610); nano on same 120/147 = 0.816; combined on same 137/147 = 0.932
  old three: all 98/104 = 0.942 (iou 0.780); non-anchor 77/82 = 0.939 (iou 0.741); nano on same 74/82 = 0.902; combined on same 79/82 = 0.963
  pan four: all 45/83 = 0.542 (iou 0.471); non-anchor 35/65 = 0.538 (iou 0.445); nano on same 46/65 = 0.708; combined on same 58/65 = 0.892
  all seven diff vs combined, all frames: -0.160 [-0.384, -0.017]
  all seven diff vs combined, non-anchor frames: -0.170 [-0.377, -0.031]
  all seven diff vs nano, all frames: -0.027 [-0.204, +0.122]
  all seven diff vs nano, non-anchor frames: -0.054 [-0.243, +0.102]
  old three diff vs combined, all frames: +0.000 [-0.031, +0.059]
  old three diff vs combined, non-anchor frames: -0.024 [-0.087, +0.036]
  old three diff vs nano, all frames: +0.048 [-0.031, +0.206]
  old three diff vs nano, non-anchor frames: +0.037 [-0.087, +0.214]
  pan four diff vs combined, all frames: -0.361 [-0.566, -0.123]
  pan four diff vs combined, non-anchor frames: -0.354 [-0.548, -0.120]
  pan four diff vs nano, all frames: -0.120 [-0.342, +0.152]
  pan four diff vs nano, non-anchor frames: -0.169 [-0.393, +0.062]
  per burst (hits/scored all; hits/scored non-anchor):
    crow: 27/32 (iou 0.69); 19/23
    bldg: 37/38 (iou 0.84); 30/31
    sparrow: 34/34 (iou 0.80); 28/28
    pan142: 12/33 (iou 0.30); 10/26
    pan329: 6/14 (iou 0.39); 6/13
    pan687: 17/21 (iou 0.67); 12/15
    pan730: 10/15 (iou 0.65); 7/11

== A8_refresh
  detector calls 50 over 236 frames = 0.212 per frame (seed-phase calls 7)
  all seven: all 157/187 = 0.840 (iou 0.676); non-anchor 137/159 = 0.862 (iou 0.667); nano on same 129/159 = 0.811; combined on same 147/159 = 0.925
  old three: all 100/104 = 0.962 (iou 0.752); non-anchor 88/92 = 0.957 (iou 0.724); nano on same 82/92 = 0.891; combined on same 87/92 = 0.946
  pan four: all 57/83 = 0.687 (iou 0.581); non-anchor 49/67 = 0.731 (iou 0.589); nano on same 47/67 = 0.701; combined on same 60/67 = 0.896
  all seven diff vs combined, all frames: -0.086 [-0.209, +0.000]
  all seven diff vs combined, non-anchor frames: -0.063 [-0.153, +0.007]
  all seven diff vs nano, all frames: +0.048 [+0.005, +0.116]
  all seven diff vs nano, non-anchor frames: +0.050 [+0.005, +0.115]
  old three diff vs combined, all frames: +0.019 [+0.000, +0.059]
  old three diff vs combined, non-anchor frames: +0.011 [-0.037, +0.065]
  old three diff vs nano, all frames: +0.067 [+0.000, +0.206]
  old three diff vs nano, non-anchor frames: +0.065 [+0.000, +0.194]
  pan four diff vs combined, all frames: -0.217 [-0.373, -0.120]
  pan four diff vs combined, non-anchor frames: -0.164 [-0.211, -0.057]
  pan four diff vs nano, all frames: +0.024 [+0.000, +0.039]
  pan four diff vs nano, non-anchor frames: +0.030 [+0.000, +0.049]
  per burst (hits/scored all; hits/scored non-anchor):
    crow: 28/32 (iou 0.68); 23/27
    bldg: 38/38 (iou 0.81); 34/34
    sparrow: 34/34 (iou 0.76); 31/31
    pan142: 27/33 (iou 0.68); 22/28
    pan329: 6/14 (iou 0.39); 6/12
    pan687: 17/21 (iou 0.70); 14/17
    pan730: 7/15 (iou 0.37); 7/10

== A12_refresh
  detector calls 38 over 236 frames = 0.161 per frame (seed-phase calls 7)
  all seven: all 156/187 = 0.834 (iou 0.666); non-anchor 141/168 = 0.839 (iou 0.653); nano on same 136/168 = 0.810; combined on same 156/168 = 0.929
  old three: all 98/104 = 0.942 (iou 0.747); non-anchor 88/94 = 0.936 (iou 0.723); nano on same 85/94 = 0.904; combined on same 90/94 = 0.957
  pan four: all 58/83 = 0.699 (iou 0.565); non-anchor 53/74 = 0.716 (iou 0.566); nano on same 51/74 = 0.689; combined on same 66/74 = 0.892
  all seven diff vs combined, all frames: -0.091 [-0.207, -0.017]
  all seven diff vs combined, non-anchor frames: -0.089 [-0.174, -0.035]
  all seven diff vs nano, all frames: +0.043 [-0.012, +0.104]
  all seven diff vs nano, non-anchor frames: +0.030 [-0.032, +0.094]
  old three diff vs combined, all frames: +0.000 [-0.026, +0.029]
  old three diff vs combined, non-anchor frames: -0.021 [-0.036, +0.000]
  old three diff vs nano, all frames: +0.048 [-0.026, +0.176]
  old three diff vs nano, non-anchor frames: +0.032 [-0.036, +0.161]
  pan four diff vs combined, all frames: -0.205 [-0.373, -0.106]
  pan four diff vs combined, non-anchor frames: -0.176 [-0.276, -0.111]
  pan four diff vs nano, all frames: +0.036 [+0.000, +0.079]
  pan four diff vs nano, non-anchor frames: +0.027 [-0.044, +0.084]
  per burst (hits/scored all; hits/scored non-anchor):
    crow: 28/32 (iou 0.68); 24/28
    bldg: 37/38 (iou 0.79); 34/35
    sparrow: 33/34 (iou 0.75); 30/31
    pan142: 29/33 (iou 0.67); 27/31
    pan329: 6/14 (iou 0.39); 6/14
    pan687: 16/21 (iou 0.66); 13/18
    pan730: 7/15 (iou 0.37); 7/11

== A6_reseed_trig
  detector calls 61 over 236 frames = 0.258 per frame (seed-phase calls 7)
  all seven: all 134/187 = 0.717 (iou 0.582); non-anchor 106/147 = 0.721 (iou 0.573); nano on same 120/147 = 0.816; combined on same 137/147 = 0.932
  old three: all 92/104 = 0.885 (iou 0.714); non-anchor 72/82 = 0.878 (iou 0.690); nano on same 74/82 = 0.902; combined on same 79/82 = 0.963
  pan four: all 42/83 = 0.506 (iou 0.418); non-anchor 34/65 = 0.523 (iou 0.425); nano on same 46/65 = 0.708; combined on same 58/65 = 0.892
  all seven diff vs combined, all frames: -0.209 [-0.407, -0.057]
  all seven diff vs combined, non-anchor frames: -0.211 [-0.380, -0.079]
  all seven diff vs nano, all frames: -0.075 [-0.224, +0.067]
  all seven diff vs nano, non-anchor frames: -0.095 [-0.255, +0.055]
  old three diff vs combined, all frames: -0.058 [-0.158, +0.029]
  old three diff vs combined, non-anchor frames: -0.085 [-0.161, +0.000]
  old three diff vs nano, all frames: -0.010 [-0.158, +0.176]
  old three diff vs nano, non-anchor frames: -0.024 [-0.161, +0.179]
  pan four diff vs combined, all frames: -0.398 [-0.562, -0.171]
  pan four diff vs combined, non-anchor frames: -0.369 [-0.532, -0.145]
  pan four diff vs nano, all frames: -0.157 [-0.342, +0.000]
  pan four diff vs nano, non-anchor frames: -0.185 [-0.363, +0.000]
  per burst (hits/scored all; hits/scored non-anchor):
    crow: 27/32 (iou 0.68); 19/23
    bldg: 32/38 (iou 0.74); 26/31
    sparrow: 33/34 (iou 0.71); 27/28
    pan142: 13/33 (iou 0.30); 11/26
    pan329: 6/14 (iou 0.39); 6/13
    pan687: 16/21 (iou 0.65); 11/16
    pan730: 7/15 (iou 0.37); 6/10
```
