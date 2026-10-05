# Breakthrough spike A: subject-level tracking with the detector (2026-10-06)

Branch `breakthrough-a` (from `f8a56bd`). Research, throwaway code: `analysis-scripts/track/bt_a_cache.py` (YOLO
detection cache) and `analysis-scripts/track/bt_a_eval.py` (methods, long-run scoring, strips). Bulk output in
`<scratch>/breakthrough/a/`. All truth is the user's own labels (src user plus confirmed prop_ok); no agent labels.

User: "You're allowed to track the entire subject, not just the dot that I marked. You can run YOLO with the seeds
that I provided, it will give you decent masks."

## Facts gathered first

- YOLO11m-seg on the whole frame at 1/8 (1024 px long side) finds the labelled subject on 18 of 19 seed frames
  (missed: soccer t1, a player without a detection at that scale); at 1/4 (2048 px) on 18 of 19 as well. Small sky birds
  (sky-birds, crow-sky) are found at both scales with conf 0.68 to 0.88. The tern with the fish is one bird box.
- `segment_box` seeded with a 1/12-width box around the click returns a mask on 14 of 19 targets; it fails where the
  bird box is much flatter than the square seed (crow-sky, sky-birds: IoU under SEG_IOU 0.30). The whole-frame
  detection that contains the click is the better seed box.
- Detector cost on this loaded machine (load average 19): 1/8 whole frame 0.8 to 1.1 s (ncnn Vulkan fp32) or
  0.9 to 1.9 s (onnxruntime CPU, 8 threads); 1/4 whole frame 3 to 4 s. Region passes (640 px) 0.2 to 0.5 s.

## Ideas, ranked

1. **Detection Chain (DC)**: whole-frame YOLO detections cached per frame (1/8 and 1/4); from the seed detection a
   chain is built forward and backward by IoU / centre distance / size against the predicted box (constant
   velocity), class-agnostic; gaps (no match) are bridged by prediction, and the chain re-attaches to the first
   later detection that fits size and trajectory. The dot is carried as its normalised offset in the box. Fixes:
   tern and wagtail (the subject is a confident detection on almost every frame; after occlusion the chain
   re-attaches), crow-ground slide (the box bounds the dot). Cost: the detector per frame (1 s at 1/8 here, ~0.3 s
   on an idle GPU), the chain itself under 1 ms.
2. **Detector Tracker (DT, the mandatory baseline)**: runtime `field.track.track(nn=True)` seeded with the YOLO box
   around the click; dot carried as its relative position in the box; with and without Seed Merge. Fixes: the same
   as 1 by construction; the question is whether its region detector and NCC fallback hold the subject. Cost: as the
   viewer (0.3 to 0.5 s per frame here).
3. **Box-relative plus H3 refinement (DC+H3)**: the box-carried dot is the prediction, H3's 128 px patch NCC
   (search 32 at 1/2 grey) refines it, with the search clamped inside the subject box. Fixes: the dot's drift inside
   the box when the subject turns (soccer head) while the box stops the slide onto background. Cost: +2 ms per step.
4. **Mask-relative coordinates (DC-mask)**: the dot as a position relative to the mask centroid and principal axes
   (or the mask bounding box, tighter than the detection box), with a fallback to the box when the mask is missing.
   Fixes: a flapping wing changes the box but less the body mask; the eye stays near the mask's head end. Cost: none
   beyond the cache.
5. **Subject-normalised NCC (DC+nH3)**: the H3 refinement run on a crop of the subject box resized to a fixed size
   (scale-normalised), template from the seed crop, patch size a share of the box. Fixes: scale change on approaching
   birds and the V5 finding that smaller patches help small subjects. Cost: +3 ms per step.
6. **Confidence switch DC / H3**: use the box-carried dot only when the chain holds a confident detection (conf,
   IoU with the prediction) and H3 otherwise; and the reverse: reset H3 at the box-carried dot after a gap. Fixes:
   bursts where the detector is wrong (reeds: the two birds) but H3 is right. Cost: none.
7. **Mask-supported flow (DC+KLT)**: the dot moved by the median (or similarity fit) of the cached KLT tracks inside
   the mask of the current frame, re-anchored to the box when fewer than 3 tracks. Round 6 lesson: the crawl mask was
   bad; a YOLO mask may hold better tracks. Cost: none (KLT cached).
8. **Bidirectional chain with appearance link (DC-bi)**: a second chain seeded at the far end of the burst from the
   detection that best matches the seed's colour histogram inside the mask; per frame the better link wins (Seed
   Merge rule). Fixes: a gap the forward chain never re-attaches across. Cost: 2x chain (negligible).

Order of testing: 2 (mandatory), 1, 3, 4, 6, 5, 7, 8. Ideas 5, 7 and 8 only if 1 to 4 leave the subject found but the
dot wrong.

## Protocol

Round 3 long run: one click per target at the first visible user label, carried forward, never reseeded. 19 runs,
8 bursts, 777 scored visible rows, 95 occluded rows. Hit@1 / hit@3 (error below 1 % / 3 % of the width), median
error, first-loss survival, recovery within 5 frames after an occlusion (19 episodes, 4 bursts), box tolerance
(0.25 x box diagonal, 3 bursts). Paired against H3 (`H3_r4_b4_n3_s32`, round 3 results) on the same rows, burst
bootstrap 95 % CI (2000 draws), per-burst sign counts. Config picks LOBO on pooled hit@3 (ties hit@1, median) with
the in-sample pick beside.

## What was tested

Code: `analysis-scripts/track/bt_a_cache.py` (YOLO11m-seg detections per frame at 1/8 and 1/4 scale, cached to
`<scratch>/breakthrough/a/det/<burst>.pkl`) and `analysis-scripts/track/bt_a_eval.py` (stages `dt`, `chain`,
`report`, `strips`, `timing`). Both are research, throwaway. Nothing under `field/` or `viewer/` changed.

Families, 164 configs per run, all fixed before any result was seen:

- DT (2): the runtime tracker `field/track.track(..., nn=True)` seeded with a detector box around the click (the
  user box for box targets), dot as box-relative position. `DT_0` plain, `DT_1` with the Seed Merge (idea 2, the
  seed mask and class passed in).
- DC (18): Detection Chain (idea 1). Per frame, link the previous box to the detection with the best gated score
  (IoU, centre distance, size ratio), coast on decayed velocity when no detection passes the gate, reattach to a
  detection with confidence at least 0.5 after at most 5 coasted frames. Scales `s8`, `s4`, `sb` (both, best
  confidence); pan compensation `p0`/`p1`; dot carried by box-relative position `dbox`, mask-bbox-relative `dmb`,
  or mask principal axes `dax` (idea 3).
- DH (108): H3 patch search (128 px patch at 1/2 scale) in a radius `R16`/`R32` around the chain dot (idea 4), with
  a snap-to-box grid `c0`/`c15`/`c30`. The snap never fires (the search radius, 32-64 full px, is always below the
  snap threshold of the box side), so `c*` triplets are identical and the family has 36 distinct configs.
- DK (36): median KLT move of corners inside the mask (`r0`) or within 2 % width of the dot (`r2`), re-anchored to
  the chain dot when the KLT dot drifts further than 0.5 box side (idea 5).

Not tested: bidirectional smoothing, confidence-gated switching between H3 and the chain, normalised NCC on the
mask (ideas 6-8). Agent B covers the offline and learned directions.

## Results (long run, 777 visible rows, 8 bursts, paired vs H3)

`[L]` = LOBO pick, `[i]` = in-sample pick. `d` = paired gain vs H3, burst bootstrap 95 % CI, then n+/n-/n0 bursts.

- H3: hit@1 40.3 [23.4, 57.9], hit@3 56.8 [35.7, 75.7], median 1.46 % of width.
- DT_0: hit@1 29.3, hit@3 48.0 [31.5, 66.4], median 3.38; d hit@3 -8.8 [-29.5, +12.1] 4+/3-/1; d hit@1 -10.9
  [-22.7, -0.2].
- DT_1: hit@1 33.1, hit@3 52.1 [33.9, 70.1], median 2.71; d hit@3 -4.6 [-24.9, +20.1] 4+/3-/1.
- DC[L] (`DC_s8_p1_dax` / `DC_sb_p1_dax`): hit@1 35.6, hit@3 72.7 [59.2, 85.8], median 1.39; d hit@3 +16.0
  [+5.7, +32.2] 6+/1-/1; d hit@1 -4.6 [-24.9, +17.2]. DC[i] (`DC_sb_p1_dax`): 36.0 / 73.4 / 1.38; d +16.6 [+6.4, +32.3].
- DH[L] = DH[i] (`DH_DC_s8_p1_dax_R16_c0`, every fold): hit@1 39.8, hit@3 75.0 [61.2, 88.0], median 1.40; d hit@3
  +18.3 [+8.3, +33.5] 6+/0-/2; d hit@1 -0.5 [-17.6, +19.3] 4+/3-/1.
- DK[L] (unstable picks `DK_DC_s8_p0_dax_r2`, `DK_DC_s8_p1_dax_r2`, `DK_DC_sb_p1_dax_r2`): hit@1 38.7, hit@3 61.6
  [47.7, 75.6]; d hit@3 +4.9 [-21.8, +29.2] 5+/2-/1. DK[i] (`DK_DC_s8_p1_dax_r2`): hit@1 47.9, hit@3 74.6 [61.9, 87.8],
  median 1.07; d hit@3 +17.9 [+7.0, +34.2] 6+/0-/2; d hit@1 +7.6 [-6.5, +21.9].
- src=user rows only (748): DH[L] d hit@3 +16.8 [+8.4, +29.5]; DC[L] +14.4 [+5.7, +28.1]; DK[i] +16.4 [+7.1, +30.6].

In-sample DC ranking: pan on and mask axes dominate (`sb_p1_dax` 73.4, `s8_p1_dax` 73.1, `s4_p1_dax` 71.6);
`dmb` 61.6-64.6; `dbox` 59.8-62.0; `p0` variants 49.7-64.5. DH over DC adds +1.6 to +2.3 hit@3 and +3 to +4 hit@1;
R16 beats R32.

Per burst hit@3 % (H3 / DT_0 / DT_1 / DC[L] / DH[L] / DK[L] / DK[i]):

- crow-ground-0930 (91): 59.3 / 19.8 / 19.8 / 79.1 / 80.2 / 51.6 / 82.4
- crow-sky-0930 (76): 39.5 / 53.9 / 53.9 / 57.9 / 59.2 / 57.9 / 57.9
- reeds-two-birds-0705 (151): 69.5 / 75.5 / 75.5 / 78.1 / 83.4 / 80.8 / 80.8
- sky-birds-0731 (102): 100 / 38.2 / 49.0 / 97.1 / 100 / 28.4 / 100
- soccer-0613 (148): 50.7 / 30.4 / 30.4 / 57.4 / 60.8 / 54.1 / 54.1
- tern-flight-0807 (67): 7.5 / 17.9 / 19.4 / 29.9 / 29.9 / 46.3 / 46.3
- tit-leaves-0924 (61): 100 for every method
- wagtail-flight-0503 (81): 11.1 / 53.1 / 77.8 / 81.5 / 81.5 / 80.2 / 80.2

First-loss survival (visible frames before the first error >= 3 %, median over 19 runs; share never lost):
H3 15 / 42.1 %; DT 3 / 15.8 %; DC 10 / 15.8 %; DH 10 / 26.3 %; DK[i] 13 / 26.3 %. The chain methods lose earlier but
re-find the target; H3 holds longer and then stays lost.

Recovery after occlusion (19 episodes, 4 bursts, back within 3 % at most 5 frames after visible again): H3 21.1 %;
DT 68.4 [50.0, 89.5] (d +47.4, median delay 0); DC[i] / DH / DK 63.2 [29.8, 100] (d +42.1 [+22.7, +64.7], delay 1);
DC[L] 57.9.

Box tolerance (0.25 x box diagonal, 323 rows, crow-ground, reeds, wagtail): H3 53.3; DT_0 58.8; DT_1 65.3; DC[L]
84.2 (d +31.0 [+17.6, +70.4] 3+/0-); DH 83.0; DK[i] 84.5.

Subject box IoU vs the user box (3 box targets, 138 rows after the seed), median and share >= 0.5: DT_0 0.20 /
48.6 %; DT_1 0.69 / 59.4 %; DC_* 0.70-0.72 / 65-67 %. Per target: crow-ground t2 0.12-0.15 (the user box is the
head, the detector box is the whole crow, so low by construction), reeds t3 0.81-0.84, wagtail t3 0.72-0.74 (DT_0
0.02: the runtime tracker loses the wagtail at once).

Timing (`perf_counter`, wagtail, load average 19-29 so all are upper bounds): chain link 0.02 ms, dot carry 0.01 ms,
DH R32 5.5-10.4 ms, DK 0.3-0.55 ms per step. Detector (ncnn Vulkan, exact fp32): 510-1204 ms per frame at 1/8,
1904-3675 ms at 1/4 while caching; 576 / 2212 ms on crow-sky. Fast mode (fp16) on crow-sky: 317 / 900 ms per
frame, top-box IoU vs exact median 0.998 (min 0.990, 100 % >= 0.9), confidence difference median 0.002-0.004 (max
0.05), same detection count on all 48 frames. The runtime tracker DT ran at 400-2100 ms per frame under contention.

## Strips (`<scratch>/breakthrough/a/strips/`, H3 blue, best `DH_DC_s8_p1_dax_R16_c0` red with its box, DT_0 orange, user green)

- tern t2: the chain holds the whole tern (box flaps with the wings) but the dot stays far from the fish; H3 lost
  at once.
- wagtail t2: best near the eye on most frames; H3 off from frame 3.
- soccer t2: best drifts over the top of the head and the back; H3 off to the side.
- crow-ground t1: best near the eye, better than H3 and DT, off by about one beak width mid-burst.
- crow-ground t2: best inside the user head box; the detector box is the whole crow.
- reeds t2: best often about one head width off the eye while H3 sits on it on most frames; the burst-level gain
  comes from the other targets of that burst.

## Failures

- The DT baseline (runtime tracker with a detector seed) is below H3 on hit@3 and hit@1 even with the Seed Merge;
  it wins only on recovery and on the two flight bursts.
- The dot carry is the weak link: subjects are found (box tolerance 83-85 %) but the exact point is not (hit@1 is
  flat vs H3 for DC and DH, +7.6 with a wide CI for DK[i]). Tern stays at 29.9-46.3, soccer at 54-61.
- DK LOBO is unstable (three different picks across folds, LOBO 61.6 vs in-sample 74.6), so the DK number is not
  trustworthy.
- Crow-ground t2 box IoU is low by construction (head box vs whole-animal detection).
- The snap grid in DH never fires; 72 of its 108 configs are duplicates.

## Unverified

- Timings were measured under a load average of 19-29 with two other agents running; nothing was measured on an idle
  machine.
- Fast-mode detector agreement was checked on one burst (crow-sky, 48 frames, one subject); all reported numbers use
  exact fp32 detections.
- The occlusion recovery set is small (19 episodes, 4 bursts) and three of the four bursts are the box-target bursts.
- Only one burst (tern) has a dot on a part that moves against the subject axes (the fish); the mask-axes carry is
  untested on more such cases.

## Commands

```sh
export MAGPIE_SHARPLIB=<sharplib build> MAGPIE_MODELS=<repo>/models OMP_NUM_THREADS=6
taskset -c 0,1,2,8,9,10 python analysis-scripts/track/bt_a_cache.py --bursts <bursts> --out <scratch>/breakthrough/a
taskset -c 0,1,2,8,9,10 python analysis-scripts/track/bt_a_eval.py dt --labels <labels> --root <bursts> --root3 <point-spike3> --out <scratch>/breakthrough/a --jobs 6
taskset -c 0,1,2,8,9,10 python analysis-scripts/track/bt_a_eval.py chain ... --jobs 6
python analysis-scripts/track/bt_a_eval.py report ...
python analysis-scripts/track/bt_a_eval.py strips ... --best DH_DC_s8_p1_dax_R16_c0
python analysis-scripts/track/bt_a_eval.py timing ...
```
