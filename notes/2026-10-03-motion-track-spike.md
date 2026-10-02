# Motion-track spike: pan vectors for the burst tracker (research, no verdict)

Question: in a panning burst 30-50 % of the background moves one way while the bird is near fixed or moves differently. Can a motion field per frame pair, split into a dominant background motion and a foreground cluster, give a subject track that seeds or priors `field/track.py` (`bg_shift`, `_step`, Auto Seed `autoseed_pick`)?

All code is throwaway prototype code in `analysis-scripts/motion/`. Bulk output is in `<scratch>/motion-spike/` (not tracked). Raws were read only (`<raws>`).

## Protocol

- Data: four bursts of the same card, one camera, 400 mm. Burst = `field.burst` grouping, whole burst used.
  - R52_0142: 43 frames, ISO 2000, two pigeons, Flexible Zone AF. 40 frames have an AF box.
  - R52_0340: 23 frames (the burst starts at R52_0329, not R52_0340 as briefed), ISO 12800, Spot AF.
  - R52_0687: 25 frames, ISO 1600.
  - R52_0730: 28 frames, ISO 5000.
- Frames: embedded JPEG, decoded at 1/4 scale, grey (`motionlib.frame_grey`, QS = 4). Motion in px at 1/4 scale unless said.
- Methods per consecutive pair:
  - `global`: existing `track.bg_shift` (global phase correlation, 2x-reduced Hann).
  - `bpc`: block phase correlation (64 px blocks, step 32) after global-shift compensation, numpy.
  - `dis4`, `dis8`, `dis16`: OpenCV DIS (medium preset) at 1/4, 1/8 and 1/16 of full size (the name is the divisor; dis8 and dis16 downscale the 1/4 grey further); `disf8` is DIS ultrafast at 1/8. `fb8`: Farneback at 1/8. OpenCV lives in a scratch venv, research only.
  - `mh`: multi-hypothesis block NCC (own design). Hypotheses are the top 3 global phase-correlation peaks plus the zero shift (subject held fixed by the pan). Per-block ZNCC (24 px blocks, step 12, on the 1/8 grid, +-1 px jitter, integral images). The dominant hypothesis is the background. Blocks won by another hypothesis with ncc >= 0.5 and margin >= 0.15 are foreground.
- Split (flow methods): median vector or RANSAC affine background, outlier threshold tau = 2.5 + 0.05 |median vector| px, cells whose displaced position leaves the frame are dropped. Outlier cells are grouped by 8-neighbour connected components into clusters (min 4 cells; 6 for mh; clusters over 40 % of the frame are dropped). Both splits were run (`med`, `aff`); numbers below are `aff` unless noted. `mh` has one split.
- Seeder pick rule tested: the cluster whose box holds the reference centre (largest), else the nearest centre.
- References:
  - AF box from the maker notes (`fastmeta` / `meta.af_boxes`).
  - Existing classic tracker (`tracker: classic`, nn off) seeded at the first AF-box frame. It loses fast pans, so only 7 to 27 frames per burst have a tracker box (column n).
  - DIS at 1/4 of full size (`dis4`, 1/4 of full size, affine) as the background reference for "bg agree". This is circular for the DIS family (same estimator family); it says "agrees with the finest flow", not "correct".
  - Hit = reference centre inside the cluster box inflated by 16 px.

## Caveats first

- The AF box is a weak proxy: it lags, is small, and in Flexible Zone mode may sit on a wing tip or tail. Hit rates against it understate any estimator, and IoU against it is near zero by construction (cluster boxes cover the whole bird plus fringe).
- No human ratings were used. The only visual check is mine (agent): I looked at four vector-view PNGs and one mh overlay, not a systematic sample. Treat those remarks as agent observations.
- The tracker reference is only available on a minority of pairs, so its hit rates have few rows (n in the table).
- No bootstrap CIs were computed: rows are pairs inside four bursts (pseudo-replicated), so the percentages are descriptive only. Row counts: 36, 22, 15 to 22, 25 pairs with an AF box and a next box.

## Numbers (split = aff, pairs per burst: 0142 36, 0340 22, 0687 ~22, 0730 27)

ms per pair is the estimator on one core (median); the split plus clustering cost is 8 to 10 ms for `aff`, under 1 ms for `med`, 0.3 ms for `mh`.

Background agreement with the DIS4 affine reference (%, within max(3 px, 5 %)):
- global `bg_shift`: 0142 90, 0340 91, 0687 67, 0730 96, at 24 ms.
- dis8: 95 / 100 / 79 / 100. mh: 95 / 100 / 67 / 96. disf8: 88 / 100 / 71 / 100. bpc: 90 / 86 / 67 / 100.
- 0687 is the hard pan for every method (67 to 79 %); the global shift is as good as any.

ms per pair: global 24, bpc 243-269, dis4 188-213, dis8 45-51, dis16 15, disf8 5.6-5.9, fb8 93-103, mh numpy 510-594 (mh C++ prototype 36 ms, see below).

Foreground pick against the AF box (pick hit % / AF box at least half covered by some cluster %):

| burst | dis8 | disf8 | fb8 | bpc | mh |
|---|---|---|---|---|---|
| R52_0142 | 56 / 33 | 46 / 38 | 0 / 0 | 36 / 23 | 44 / 8 |
| R52_0340 | 45 / 32 | 41 / 23 | 64 / 32 | 9 / 9 | 9 / 0 |
| R52_0687 | 38 / 12 | 33 / 17 | 29 / 21 | 46 / 4 | 33 / 4 |
| R52_0730 | 56 / 56 | 52 / 52 | 59 / 56 | 63 / 56 | 22 / 7 |

Pick hit against the classic tracker box (n frames in brackets): dis8 57 (7), 41 (22), 29 (7), 33 (27); disf8 29, 36, 14, 41; mh 14, 9, 14, 15.

Prediction of the next AF-box centre (median px at 1/4 scale; dis8 aff; "fg" = AF centre + cluster vector + bg shift):
- R52_0142: fg 171, constant velocity 25, zero 7, bg 203.
- R52_0340: fg 10, cv 7, zero 5, bg 8.
- R52_0687: fg 141, cv 43, zero 31, bg 140.
- R52_0730: fg 34, cv 56, zero 50, bg 20.
Reading: the cluster vector as I defined it (cluster median plus background shift) does not predict the subject better than "stay put" except on 0730. In the fast pans (0142, 0687) the bird is held near the frame position by the photographer, and dense flow gives the bird background-like vectors (dis8 median error 171 px is mostly sign or aliasing on large shifts), so subject motion in image coordinates is not what the flow reports. This number should not be quoted as flow quality; it says the way I combined vectors is wrong for held-subject pans (the foreground vector is already in image coordinates relative to the background; the sum double counts).

## What the images show (agent observations)

PNGs in `<scratch>/motion-spike/png/` (grey = inlier, yellow = outlier vectors, red = clusters, green = AF box, blue = tracker box):
- `R52_0730_10_dis8_aff.png`: one large red cluster covering the whole bird (wings and body); the AF box (green) and the tracker box (blue) sit on the tail edge inside or at the edge of the cluster. The centre-hit test fails here, the overlap is clear. Dense flow works when the bird is textured and the pan is slow.
- `R52_0142_05_dis8_aff.png`, `R52_0142_30_dis8_aff.png`: two pigeons give two clusters; the pick rule takes the one holding or nearest the AF centre, which is right only when the AF box is on the tracked pigeon.
- `R52_0687_03_dis8_aff.png`: fast pan, one cluster or none; background and subject vectors overlap.
- `montage_0142.png` and `mh_test_0142.png`: four R52_0142 frames with mh foreground cells in red. mh marks the pigeon clearly (a compact cell blob on the bird, wings included) and also a second blob on the other pigeon when it is in frame, but it also marks a vertical strip at the right frame edge (content entering the frame, no match under any hypothesis: should be dropped by an edge margin, not done) and a few scattered cells in blur.

## Failure cases

- Two pigeons (0142): two clusters. Any pick rule needs a reference (AF centre, tracker box). mh finds both because the zero hypothesis fits whichever bird the pan follows and the other gets its own match; dense flow merges or loses the second.
- Large inter-frame shifts (0142, 0687: tens of px at 1/8 scale): dense flow (DIS, Farneback) aliases; `fb8` returns no clusters on 0142 (bg agreement 5 %). Block phase correlation after global compensation is unstable (20 clusters per pair on 0730).
- Frame-edge strip of new content: false foreground in mh and in flow splits; a margin fixes it (not implemented).
- Low contrast or blurred bird (0340 ISO 12800): all estimators weak (best 64 % with fb8, 45 % dis8); mh 9 %.
- Spot AF (0340) box is small, so coverage is low for every method.

## C++ options for a runtime kernel

- OpenCV (DIS, Farneback): Apache-2.0 (compatible with GPL-3.0-or-later) but a large dependency; the brief rules it out. OpenCV DIS timings above are Python bindings with one thread.
- Own sharplib kernel, no new dependency: reuse pocketfft (BSD-3, already bundled) for phase-correlation peaks and an integral-image ZNCC per block. `analysis-scripts/motion/mh_bench.cpp` is a scalar, single-thread C++17 prototype of `mh` (reduce, 4 hypotheses, ZNCC grid 84 x 55 on a 1/8 grid):
  - 63 ms per pair first version, 36 ms per pair after sharing the B-frame integral images across shifts (`taskset` one core, `-O2`, 20 runs, min 35.2 ms).
  - Output cell counts differ from numpy only through border handling; it was not checked bit for bit (research code).
  - Easy further cuts: fewer jitter shifts, SIMD, 1/16 grid for the seeder (4x fewer cells).
- KissFFT (BSD-3) or FFTW (GPL-2.0-or-later, compatible but heavy): no gain over bundled pocketfft.
- Original DIS reference code: research licence, not usable; the OpenCV re-implementation is Apache-2.0.
- Simple option: DIS-like coarse flow reimplemented from the paper (patch inverse search) is about 600 lines; not attempted.

## Recommendation (numbers only, no adoption verdict)

- Estimator: for slow or medium pans a coarse dense flow (DIS at 1/8 of full size, ~50 ms in OpenCV; 15 ms at 1/16) gives a usable bird cluster (hit 38 to 56 % vs AF, 56 % covered on 0730). For held-subject fast pans the zero-shift hypothesis (`mh`) is the one that models the physics (bird fixed, background moves) and is the only one that finds the second pigeon, but its hit rate against the AF centre is low in these bursts and it needs an edge margin; I did not establish whether the AF box or mh is wrong on those pairs.
- Feeding the tracker seeder: candidate boxes = cluster boxes; `autoseed_pick` could prefer the cluster that holds the AF centre, else the nearest; the dominant background hypothesis replaces `bg_shift` as the BG_PEN prior only where it agrees (it matches `bg_shift` in 67 to 100 % of pairs, so little to gain there); the subject-fixed hypothesis could set the `_step` velocity prior to near zero in image coordinates when the pan is held.
- Cost: `bg_shift` 24 ms; dis8 51 ms + 8 ms split (OpenCV); mh 36 ms (own C++ prototype), 0.3 ms to split; mh numpy 500-600 ms (research only).
- Proposed name: Pan Vectors *(proposed)*.

## Unverified

- The mh C++ kernel was timed, not compared to the numpy output cell by cell.
- No labelled ground truth for the subject box; only the AF box, the classic tracker and my own look at a few PNGs.
- Prediction table used one combination rule for the foreground vector; a better rule was not tried.
- Burst R52_0340 starts at R52_0329.

## Files

`analysis-scripts/motion/`: `motionlib.py` (helpers, methods, split, clusters, mh), `find_bursts.py`, `cache_frames.py`, `run_tracker.py`, `evaluate.py`, `summarise.py`, `viz.py`, `mh_bench.cpp`. Order: find_bursts, cache_frames, run_tracker, evaluate, summarise (tables), viz. The scratch folder is the first argument; `MOTION_RAWS` names the raws folder.

## Update: the multi-hypothesis matcher moved to sharplib

The numpy `mh_field` / `mh_split` and the C++ prototype `mh_bench.cpp` in `analysis-scripts/motion` are gone. The matcher is now `sharp_motion_mh` in sharplib (`src/motion.cpp`, 28.8 ms median at 2048x1366 with GCC, against 36 ms for the prototype) and the runtime uses it through `field/motion.py` for the Motion view (Block Vectors; DIS is Flow Vectors, with the optional OpenCV). `evaluate.py` no longer produces the `mh` entry; the numbers above stay as the record of the spike.

Cross-check in the Motion view (four spike bursts, agreement of the Block Vectors background with the Flow Vectors one, tolerance max(8 px, 3 % of the shift) of the full image, since the Block Vectors step in 8 px): 95 % (42 pairs), 77 % (22), 67 % (24), 96 % (27). Per pair through the API: Flow Vectors about 50 ms, Block Vectors about 38 ms. Agent-free: no ratings are involved.
