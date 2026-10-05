# Point carry spike: carry a manual point through a burst by motion (2026-10-05)

Research spike, numbers only, no verdict. Script: `analysis-scripts/track/point_eval.py` (throwaway prototype; stages
`prep`, `run`, `report`, `timing`, `strips`). Bulk outputs (grey caches, `results.pkl`, `report.txt`, strips) live in
the scratch folder of the job, not in the repository.

Question: does a local point tracker keep a manually placed point on its feature better than the camera pan alone
(M0) and better than the Pan Diff box carry of the labelling tool (M1)? The answer feeds the choice of the point carry
for the labelling tool and a possible viewer "Point Track" (proposed).

## Labels (human ground truth)

The user's own clicks, placed blind (no proposals), labelling tool, 2026-10-05: 811 rows, 8 bursts, 16 targets (dots).
Columns `burst,file,frame_idx,target,x,y,state,ts`; x, y full-resolution pixels of the unrotated embedded JPEG; state
`vis` or `occl`. Error is measured on `vis` frames only. These are human labels, not agent labels.

Bursts: crow-ground-0930, crow-sky-0930, reeds-two-birds-0705, sky-birds-0731, soccer-0613, tern-flight-0807,
tit-leaves-0924, wagtail-flight-0503.

## Methods (all from the same seed, same frames)

- M0: pan only. The point moves with the Pan Diff background shift (`motion.track`, 1/4 grey, `steps[k]['pan']`).
- M1: Pan Diff box carry, the labelling tool's dot method. 96 px full-res box centred on the seed, `motion.anchor`
  with one user anchor, point = box centre + seed offset. When the track is lost there is no point; for the error
  rows the M0 point stands in (a user would fall back on the pan). The lost share is reported separately.
- M2_r1/r2/r4/r8: KLT local vectors (sharplib `sharp_klt_*`, 1/4 grey). The point moves by the median displacement of
  the KLT tracks within r = 1, 2, 4, 8 % of the image width that live in both frames; fewer than 3 tracks: the pan.
- M3_p`P`_s`S`_`mode`: numpy patch tracker on the 1/2 grey. Template = P x P patch (1/2 px) at the last position,
  cut from the frame the point is in; search window radius S (1/2 px) around the prediction; normalised cross
  correlation (FFT, integral-image local variance), parabola sub-pixel peak. Modes: `u` template updated every frame;
  `d` as `u` plus drift correction (the seed template is also matched within 8 half px of the result and taken when
  its score is at least 0.6 and within 0.1 of the update score); `g` as `d` with the map weighted by a Gaussian
  (sigma 24 half px) around the pan prediction; `k` as `d` with the window centred on the M2_r2 prediction instead of
  the pan.
- M4: forward-backward check on M2 and M3: carry one step on, search the template cut at the new point back near the
  back prediction (radius 16 half px) and compare with the start; for M2 the median of the tracks near the new point.
  The flag "lost" is evaluated at 0.25, 0.5 and 1 % of the width, and for M3 the NCC score < 0.5.

## Protocol

- Long run: seed = the click on the first vis frame, run forward to the last frame; also from the last vis frame
  backward. 32 runs (16 targets x 2 directions), 1360 vis frames after the seed.
- Short horizon: seed on every vis frame k, both directions, measure at k+/-1, 3, 5 where that frame is vis:
  1320 / 1238 / 1174 rows (3732 pooled).
- Metrics on vis frames: Euclidean error in full-res px and % of the width, median error, hit@1 % and hit@3 % of the
  width, survival (frames before the first vis frame with error > 3 % of the width). occl frames: no error; lost-flag
  rates only.
- CI: cluster bootstrap 95 % (2000 resamples), over bursts (8) and over targets (16), the same resample for paired
  differences (M2-M0, M3-M0, M3-M1, M2-M1 and any other pair on the same rows).
- 1 % of the width = 82 px.
- Caveat: the parameter sweep (patch, search, radius) is read off the same 811 clicks it is judged on, so the best
  rows are optimistic. Sweeps were small (about 20 methods, 2 minutes for the full run on 8 processes).

## Click noise and subject motion

- Click-noise estimate, from vis step pairs where the NCC of the matched 64 px patch is >= 0.95: n = 164, median
  |click step - matched displacement| 5.0 px (single-click scale about 3.5 px, p25 2.6, p75 11.3). Restricting to the
  pairs whose displacement also agrees with the pan within 3 px: n = 45, median 3.4 px (single click about 2.4 px).
  Read: the clicks are good to a few px, well below the 1 % limit of 82 px.
- Subject-motion share: in 30.3 % of 660 vis steps the click moves more than 1 % of the width more than the pan
  predicts (15.3 % for more than 3 %). Per burst: tit-leaves 0 %, sky-birds 6 %, crow-ground 14 %, reeds-two-birds
  14 %, crow-sky 22 %, soccer 50 %, tern-flight 84 %, wagtail-flight 93 %. In tern and wagtail the pan is not the
  subject's motion, and Pan Diff's pan itself is unreliable there (the subject fills much of the frame).

## Short horizon, pooled h = 1, 3, 5 (3732 rows), bootstrap over bursts

median err px, hit@1 %, hit@3 %, [95 % CI]; paired difference of hit@1 % against M0 in points.

- M0: 70.7 [28.0, 226.2] px; hit@1 52.7 [30.9, 71.1]; hit@3 72.5 [51.2, 88.4]
- M1: 97.6 [47.9, 230.7]; hit@1 44.7 [26.4, 60.9]; hit@3 72.5; vs M0 -8.0 [-12.0, -4.5]
- M2_r1: 47.9 [21.3, 172.1]; hit@1 59.0 [40.3, 74.2]; vs M0 +6.3 [+1.3, +12.1]
- M2_r2: 24.2 [11.7, 46.3]; hit@1 72.6 [58.0, 82.0]; hit@3 82.6; vs M0 +19.9 [+8.4, +33.7]
- M2_r4: 29.0 [18.2, 43.0]; hit@1 73.6 [63.6, 81.2]; hit@3 86.3 [78.0, 92.0]; vs M0 +20.9 [+7.3, +37.4]
- M2_r8: 53.7 [24.3, 116.0]; hit@1 59.0; vs M0 +6.3 [+0.3, +19.2]
- M3_p32_s64_d: 177.0; hit@1 18.3; vs M0 -34.5 [-49.0, -19.0]
- M3_p64_s64_d: 131.2; hit@1 35.2; vs M0 -17.6 [-27.1, -9.4]
- M3_p128_s64_d: 22.8 [6.3, 173.0]; hit@1 65.2 [41.0, 84.8]; vs M0 +12.4 [+5.3, +17.5]
- M3_p128_s96_d: 19.1 [6.2, 108.1]; hit@1 68.6 [46.7, 84.4]; vs M0 +15.9 [+6.3, +23.1]
- M3_p256_s64_d: 21.9 [6.7, 149.3]; hit@1 66.5 [44.1, 84.7]; vs M0 +13.8 [+6.4, +18.3]
- M3_p128_s32_k (window centred on the M2_r2 prediction): 20.2 [7.3, 55.1]; hit@1 72.2 [57.4, 83.3]; hit@3 82.6;
  vs M0 +19.5 [+9.3, +30.2]
- M3_p128_s64_g: hit@1 61.0; vs M0 +8.3 [+2.9, +13.5]. M3_p64_s64_g: 52.1; vs M0 -0.6 [-5.7, +2.4].
- M3_p128_s32_d: 60.8; vs M0 +8.1 [+1.9, +13.9]. M3_p64_s32_d: 50.1; vs M0 -2.6 [-7.9, +0.5]. M3_p64_s128_d: 19.1.

Paired differences of hit@1 %, pooled h, bursts:

- M2_r2 - M1 +27.9 [+18.6, +39.5]; M2_r4 - M1 +28.9 [+17.8, +42.3]
- M3_p128_s64_d - M1 +20.5 [+12.7, +26.3]; M3_p128_s32_k - M1 +27.5 [+19.1, +37.2]
- M3_p128_s64_d - M0 +12.4; M2_r4 - M0 +20.9 (above). M3_p128_s64_d against M2_r4 and M2_r2 was not tabulated
  (the table prints against M0 and M1 only; the point estimates are 65.2 vs 73.6 and 72.6).

By horizon (hit@1 %, bursts): h = 1: M0 69.7, M2_r4 86.4 [77.9, 91.6], M3_p128_s64_d 71.4 (+1.7 vs M0 [+0.6, +2.8]),
M1 57.3. h = 3: M0 47.5, M2_r4 71.0, M3_p128_s64_d 63.6, M1 38.4. h = 5: M0 39.2, M2_r4 61.9, M3_p128_s64_d 59.9,
M1 37.1.

Bootstrap over the 16 targets gives the same ordering with similar CIs (pooled h: M2_r4 +20.9 [+9.8, +33.9] vs M0,
M3_p128_s64_d +12.4 [+3.9, +20.7], M2_r2 +19.9 [+9.6, +31.7], M3_p128_s32_k +19.5 [+9.3, +30.2], M1 -8.0 [-13.8, -1.9]).

Kill criterion (a method beating M0 on short-horizon hit@1 % with the paired CI clear of 0): met by M2_r1, M2_r2,
M2_r4, M2_r8, M3_p128/p256 variants and M3_p128_s32_k over bursts and over targets (M3_p128_s64_d at h = 1 has
a +1.7 [-2.7, +5.9] CI over targets, so not clear there). Not met by M1, which is worse than M0 (CI clear of 0).

## Long run (vis frames after the seed), both directions (1360 frames), bootstrap over bursts

hit@1 %, hit@3 %, median err px [95 % CI]; paired hit@3 difference against M0.

- M0: 19.0 [6.2, 32.8], 34.6 [16.3, 53.1], 437 px
- M1: 17.3, 34.6 (+0.0 [-0.4, +0.4]); lost on 91 % of long-run vis frames, so the same as M0
- M2_r2: 34.0 [14.5, 54.5], 42.9 (+8.3 [-1.9, +15.1])
- M2_r4: 30.4 [15.6, 49.4], 47.4 [30.1, 61.4] (+12.8 [+2.4, +22.1]), 287 px
- M3_p128_s64_d: 40.7 [13.6, 68.0], 51.9 [25.5, 77.3] (+17.3 [+2.4, +31.7]), 200 px
- M3_p128_s96_d: 41.6 [17.5, 65.8], 51.2 (+16.5 [+4.3, +28.8])
- M3_p256_s64_d: 39.8, 51.2 (+16.5 [+3.5, +31.1])
- M3_p128_s32_k: 28.7, 45.6 (+11.0 [-0.8, +20.6])
- M3_p32 / p64_s64: below M0 (p32_d hit@3 13.6, -21.0 [-34.9, -8.9]; p64_d 25.8, -8.8 [-22.4, +2.5])

Split: forward 680 frames: M3_p128_s96_d hit@3 +23.5 [+9.7, +36.7] vs M0, M2_r4 +17.9 [+3.5, +30.6]; backward 680 frames:
M2_r2 +12.1 [-1.7, +21.3], M3_p128_s64_d +14.3 [-3.0, +29.9], M2_r4 +7.6 [+0.6, +14.2]. Backward CIs include 0 for
most methods.

Survival (frames before the first vis frame above 3 % of the width, median, 32 runs; share surviving to the end):

- M0 3.5 (12 %); M1 3.5 (12 %); M2_r2 8.5 [3.0, 24.5] (22 %); M2_r4 9.0 [6.0, 30.0] (19 %);
  M3_p128_s64_d 7.0 [2.0, 51.0] (28 %); M3_p128_s96_d 11.5 [2.0, 46.0] (25 %); M3_p256_s64_d 9.0 (25 %);
  M3_p128_s32_k 8.5 [2.0, 30.0] (25 %); M3_p32_d 2.0 (0 %); M3_p64_d 2.0 (9 %).

Long-run CIs are wide (8 bursts, 32 runs) and most differences against M0 have CIs that reach 0 or span large median
differences. The long run is dominated by burst type: see the per-burst table.

## Per burst (short horizon pooled: hit@1 % / median px / long-run survival median frames)

- crow-ground (252 rows): M0 63/55/6; M1 47/88/5; M2_r2 76/38/6; M2_r4 75/41/6; M3_p128_s64_d 83/9/16;
  M3_p128_s96_d 81/9/20
- crow-sky (406): M0 60/43/8; M1 43/100/8; M2_r2 66/28/9; M2_r4 66/29/10; M3_p128_s64_d 63/47/8; M3_p256_s64_d 67/17/8
- reeds-two-birds (832): M0 68/28/28; M1 58/52/28; M2_r2 80/11/39; M2_r4 74/21/33; M3_p128_s64_d 85/4/44;
  M3_p128_s32_k 83/5/52
- sky-birds (588): M0 70/47/21; M1 65/59/21; M2_r2 82/25/26; M2_r4 83/27/26; M3_p128_s64_d 94/20/51
- soccer (794): M0 26/168/2; M1 23/180/2; M2_r2 76/31/12; M2_r4 75/37/17; M3_p128_s64_d 41/122/5;
  M3_p128_s96_d 57/55/10; M3_p128_s32_k 68/45/12
- tern-flight (346): M0 6/869/0; M1 6/876/0; M2_r2 36/615/2; M2_r4 58/57/4; M2_r8 55/67/4; M3 (all) 2-7/>800/0
  except M3_p128_s32_k 34/618/2
- tit-leaves (354): M0 100/6/61; M1 86/7/61; M2 all 100; M3_p128_s64_d 100/4/61; M3_p32 22/129/2; M3_p64_d 61/48/18
- wagtail-flight (160): M0 2/811/1; M2_r4 21/279/4; M2_r8 19/427/2; M2_r2 13/487/1; M3_p128_s32_k 14/512/1;
  M3_p128_s96_d 13/710/2; the others 2-6

Wins against M0 on hit@1 % (8 bursts), M2_r4: 7 of 8 (tit-leaves ties at 100); M2_r2: 7 of 8 (tit ties); M3_p128_s64_d: 6 of 8
(crow-ground, crow-sky, reeds, sky-birds, soccer, wagtail up; tern equal, tit tie at 100).

Reading: M2 gains where the subject moves a lot or the pan is unreliable (soccer, tern, wagtail); M3 with a large
patch gains most where the scene is textured and the pan is good (crow-ground, reeds, sky-birds), loses in tern and
wagtail where the pan prediction is wrong by more than the search window, and M3 with a 32 or 64 patch jumps to wrong
matches on leaves and repetitive texture (tit-leaves 22 %).

## Lost flags (M4), long runs, 248 occl frames, 1360 vis frames

Share of flagged frames on occl vs vis frames; recall of err > 3 % and false-alarm rate on err <= 1 % (vis):

- M1 lost state: occl 98 %, vis 91 %; recall 97 %, false alarms 83 %. Lost is almost always set: the box carry of an
  arbitrary point is lost on 91 % of long-run vis frames and 45 % of short-horizon rows.
- M2_r2, fb > 0.5 % or fewer than 3 tracks: occl 56 %, vis 38 %; recall 60 %, false alarms 3 %.
- M2_r4: occl 50 %, vis 24 %; recall 42 %, false alarms 1 %.
- M3_p128_s64_d, fb > 1 %: occl 50 %, vis 34 %; recall 58 %, false alarms 7 %. fb > 0.25 %: occl 61 %, vis 43 %,
  recall 64 %, false alarms 16 %. Score < 0.5: occl 18 %, vis 14 %, recall 28 %, false alarms 0 %.
- M3_p128_s32_k, fb > 0.5 %: occl 42 %, vis 32 %; recall 51 %, false alarms 6 %.
- M3_p32 and p64 flag nearly everything (fb > 0.25 %: 91-96 % on occl, 74-95 % on vis).

The flags separate occl from vis frames only weakly (occl flagged 1.3 to 2 times as often as vis for M2 and M3_p128).
The M3 `g` score is taken on the weighted map, so its score rows are not comparable with the other modes.

## Timing (ms per frame step, warm cache, single process, `time.perf_counter`, first forward run of every target, at most 40 steps)

- M0 0.00 (the pan comes from Pan Diff); M1 0.67 per step of the run (one `motion.anchor` call of about 50 ms
  spread over the run)
- M2_r1/r2/r4/r8: 0.20 / 0.28 / 0.31 / 0.33
- M3: p32_s64 d 2.46; p64_s64 d 2.35; p128_s64 d 3.29 (u 2.60); p128_s32 d 2.03; p128_s96 d 6.91; p256_s64 d 5.31;
  p64_s128 d 7.83; p64_s32 d 1.22; p128_s64 g 3.71; p128_s32 k 2.41 (includes the M2 step)
- Inputs that the point methods reuse: Pan Diff per frame 38.5 to 90.2 ms (8 bursts), KLT per frame 15.6 to 156.9 ms
  (`prep` stage, measured once per burst). The point step is small next
  to both.

## Strips

Three side-by-side strips (every 5th frame of the long forward run of the target with the most vis clicks, crop around
the user's click; green circle = click, cross = M0 white, M1 yellow, M2_r4 cyan, M3_p128_s64_d magenta); looked at by
the coder, in the scratch folder under `strips/`:

- soccer-0613 target 2: M3 holds the seed for the first step and then loses it (no magenta in the crop after f0, point
  has gone away); M2_r4 follows the ear for 10 frames (f5, f10) then drifts down and left while the head turns away
  and the user's click stays on the same hair feature; no M0 or M1 point is inside the crop.
- reeds-two-birds-0705 target 2: M3 (p128) sits on the eye in every frame f0 to f70 through the head turn and the
  background change; M2_r4 stays within the crop for f5 to f25, then drifts out; M0 (white) is off the eye by 40 to 60 px from f5 and leaves the crop after f30.
- wagtail-flight-0503 target 2: only M3 at f20 and M2_r4 at f25 are in the crop; everything else is out of the frame,
  the wagtail moves much faster than the pan predicts, then the occl frame f30.

## Choices not fixed by the brief

- M2 radius and M3 patch, search, mode grids (listed above); M2_r8, p256, s32/s96, `g`, `k` added after the first
  sweep to probe leads (larger patches and the KLT prior).
- M1 lost: M0 point stands in for the error rows.
- Click noise from NCC matched step pairs.
- The M3 `g` score is read from the weighted map.

## Unverified

- Best parameters are chosen on the data they are judged on (no held-out burst).
- The motion of the click on the first vis frame is the seed; a click error in the seed shifts every method alike.
- The M3 `g` variant's flag rates are not comparable with `d`.
- Drift correction (`d` vs `u`) makes almost no difference except for small patches on the long run.
