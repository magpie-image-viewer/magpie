# Point carry spike, round 4: grid motion segmentation (method G)

Branch `point-spike4` (from `d47e438`). Script: `analysis-scripts/track/point_eval4.py` (research, throwaway). Hook: `klt_run(..., params)` in `point_eval.py` (default unchanged). No runtime code, no version constant touched. Bulk output: scratch folder `_scratch/point-spike4/` (report4.txt, timing4.txt, results4.pkl, images4/, cache4/).

Question from the user: "how hard is it to set a grid of pixels on the image and check which ones move uniformly and which ones do not?" Seed a dense grid, split background (uniform) from non-uniform points, group the non-uniform ones, carry the user's single dot with its group.

## Protocol

- Labels: the round 3 snapshot (982 rows, human labels; copied unchanged). Truth = src user + prop_ok. 19 targets, 8 bursts, one click per target (the first visible row), long run forward, never reseeded. Scored: 777 visible rows (748 src=user), 95 occluded rows. Same rows and the same H3 results as round 3 (`results3.pkl`, read only), so every paired difference is on identical rows.
- Dense grid: sharplib `sharp_klt_*` with `cell` 16 or 8 (1/4 grey px) and `reduce` 2, forward-backward checked by the library. Caveats: points exist only on textured cells (min_eig), tracks are persistent (empty cells are re-seeded by the library), so the grid is not uniform and sky or water bursts have few points (median pairs per step at cell 16: crow-sky 25, sky-birds 40, tern 124).
- Background per step k to k+1: numpy RANSAC affine (200 affine + 100 translation hypotheses, inlier 0.06 % of the width, refit on inliers; scored on a 3000-point subset when there are more). Residual = motion minus the background prediction. Moving = residual above max(K x sigma of the inlier residuals, 0.03 % of the width), K in {3, 6}.
- Groups: connected components of moving points joined when closer than 2.2 grid cells and residual vectors differ by at most max(threshold, 0.35 x the larger residual); components under 3 points are noise. Identity over steps: the group of the next step that holds at least 2 of the old group's track ids.
- Carry: dot attached to the group whose nearest point is within seed radius {3, 8, 100} % of the width (none: background target, carried by the background affine). Fit of the group's points: whole group (median translation) or Gaussian weight by distance to the dot (sigma 3 or 6 % of the width), translation T or similarity S (scale clipped to 0.9 .. 1.1 per step). Vanished group: coast with the last residual velocity; after N = 3 frames re-attach to the nearest moving group within 8 % of the width of the coasted point (G-reacq), N = 0 never.
- G+H3 (GH): the H3 patch search (patch 128, radius 32, drift correction) centred on G's prediction.
- Grid: 2 cells x 2 K x 2 models x 3 sigmas x 3 seed radii x 2 N = 144 configs per family. Pick: leave-one-burst-out on pooled long-run hit@3 (ties hit@1, median), in-sample pick beside. Bootstrap: 2000 burst resamples; paired against H3[L] (the round 3 pick) with +/-/0 burst sign counts.

## Result: G and G+H3 do not beat H3

Long run, held-out picks, 777 visible rows, 8 bursts (95 % CI over bursts, paired minus H3[L]):

- H3[L]: hit@1 40.3 [23.4, 57.9], hit@3 56.8 [35.7, 75.7], median error 1.46 %.
- G[L]: hit@1 25.5 [13.6, 39.9], hit@3 46.6 [31.5, 62.5], median 3.24 %. Paired hit@3 -10.2 [-23.3, +3.7], 2+/4-/2 bursts; hit@1 -14.8 [-24.2, -5.2], 1+/6-/1.
- GH[L]: hit@1 30.4 [16.1, 48.2], hit@3 45.3 [30.0, 61.0], median 3.49 %. Paired hit@3 -11.5 [-23.7, +1.1], 1+/4-/3; hit@1 -9.9 [-16.0, -1.6], 1+/5-/2.
- Oracle (best of all columns per row): hit@3 72.5, so the methods fail on different rows, but no selector exists yet (see the lost score).
- In-sample picks (G_d16_k6_S6_s3_n0, GH_d16_k6_S3_s100_n3): G hit@3 49.9 / hit@1 28.6, GH 53.9 / 31.7, still below H3 in-sample 56.8 / 40.3. src=user rows only: G[L] hit@3 -10.4 [-24.0, +4.7], GH[L] -11.9 [-24.5, +1.1] vs H3[L].

The adoption test (LOBO paired hit@3 gain over H3 with a CI clear of 0) fails for both: the sign is negative and the CIs cross 0 at best.

Per burst, held-out (hit@1 / hit@3 / median error %):
- tern: H3 1.5 / 7.5 / 88.97, G 14.9 / 22.4 / 9.07, GH 13.4 / 22.4 / 28.69. G helps here (the only clear win).
- wagtail: H3 9.9 / 11.1 / 27.6, G 4.9 / 9.9 / 29.0, GH 4.9 / 8.6 / 31.1. Both fail.
- soccer: H3 20.3 / 50.7 / 1.89, G 9.5 / 31.1 / 3.61, GH 7.4 / 27.7 / 4.98.
- reeds: H3 56.3 / 69.5 / 0.37, G 37.7 / 56.3 / 2.02, GH 33.8 / 60.9 / 1.31.
- crow-ground: H3 49.5 / 59.3, G 9.9 / 72.5, GH 35.2 / 59.3. crow-sky: H3 31.6 / 39.5, G 31.6 / 39.5. sky-birds: H3 57.8 / 100, G 31.4 / 50.0. tit-leaves: H3 100 / 100, G 78.7 / 100, GH 100 / 100.

Survival: first-loss median 9 (G), 12 (GH), 15 (H3) visible frames; never lost 15.8 % (G), 21.1 % (GH), 42.1 % (H3). Recovery within 5 frames after an occlusion (19 episodes in 4 bursts): G 26.3 [10.0, 44.4], GH 21.1, H3 21.1; paired vs H3 +5.3 [-11.1, +20.0] and 0.0, both CIs cross 0. Box tolerance (0.25 x diagonal, 323 rows, 3 bursts): G 54.2 [9.9, 78.0], GH 50.8, H3 53.3; paired +0.9 [-6.0, +15.4] and -2.5 [-4.0, 0.0].

Dimensions (mean in-sample hit@3 over the configs with that value, G / GH): cell 16 beats cell 8 (45.6 vs 35.4 / 50.4 vs 44.6); the denser grid is worse and costs 3.6 times the KLT time. K 3 vs 6 matters little for G (41.9 / 39.2), more for GH (49.8 / 45.2). Seed radius has no effect (40.5 for all three). Re-attach N = 3 helps G (42.3 vs 38.7). Local weighting (sigma 3) beats the whole group (42.3 vs 38.8). Similarity vs translation: +1.9 for G, -0.9 for GH, noise.

## Identity, seed and the lost score

- Group at the seed: 13 of 19 runs (G pick), 15 of 19 (GH pick). The rest are background targets: no moving point within the seed radius of the dot.
- Steps in coast: 21.1 % (G pick), 22.3 % (GH pick); in background mode 31.6 % / 21.1 %. Re-attachments: 0 for the G pick (its N is 0), 14 for the GH pick. Soccer and reeds have 50 to 150 groups per step, so a nearest-group re-attach has many wrong candidates.
- Lost score (error >= 3 % width, 777 rows): "dot's group vanished" AUC 0.548 [0.454, 0.647] for the error of G[L], 0.584 [0.465, 0.718] for H3[L]; group size 0.605 / 0.578; group spread 0.557 / 0.582. Only the disagreement between G and H3[L] predicts: AUC 0.965 [0.927, 0.990] for the error of G[L] (partly circular: G[L] is one side of the disagreement), 0.917 [0.792, 0.988] for the error of H3[L] (the fair test; round 3 got 0.839 [0.573, 0.971] for its disagreement feature). A LOBO logistic on the four G features reaches 0.944 [0.895, 0.982] for G[L] and 0.779 [0.519, 0.950] for H3[L], below the disagreement alone. Group vanishing carries no information: groups are rebuilt per step, so they split, merge and vanish all the time.

## Moving mask quality (can it be shown as a subject mask?)

Share of the grid called moving, median over steps (cell 16, K 3 / K 6): crow-ground 11.3 / 7.0 %, reeds 23.8 / 13.9 %, soccer 34.3 / 18.3 %, tit-leaves 36.5 / 14.5 %, wagtail 31.9 / 20.0 %, crow-sky 26.8 / 3.1 %, sky-birds 47.5 / 29.8 %, tern 82.5 / 70.6 %. The full table (also cell 8, grouped share, groups per step, points per step, steps with an own background fit) is in report4.txt.

- Soccer (the best case): the mask covers the players, but it also covers stretches of ground and the goal frame when the camera pans (the affine does not fit the parallax of a close goal net), and several people merge into one group when they overlap; group colours change from frame to frame, identity is only by track ids.
- Tern: water ripples and the reflection move non-uniformly, so 70 to 83 % of the points are called moving and the groups are noise; the bird has few points. Not usable.
- Wagtail: the bird is a small blob of a few tens of points on a flapping silhouette; it splits into several groups and is mixed with moving water.
- Reeds: swaying stems give dozens of groups (up to 156 per step); the bird is one of many.
- A dense grid mask is good when the subject is large and textured and the background rigid (soccer, tit-leaves, crow-ground), and unusable on water, reeds and small birds. As a "free subject box": IoU with the user box over 138 box rows is median 0.000, with 0.0 % of rows at IoU >= 0.5 (G pick group box) and 1.4 % (GH pick); the dot's group is a 3 to 13 point fragment of a 900 to 2000 px wide user box. Carrying the user's box with the dot gives IoU >= 0.5 on 19.6 % (G, scale accumulated), 22.5 % (G, fixed size), 21.0 % (GH) and 21.7 % (H3) of rows, median 0 for all.

## Timings (time.perf_counter, one machine)

- Dense KLT: cell 16 147 ms per frame (library; 149 wall), about 6460 point pairs per step (median over bursts of the mean); cell 8 536 ms per frame, about 21300 pairs. Segmentation (numpy RANSAC + grouping): 86 ms per step at cell 16 (median; 74 mean), 164 ms at cell 8.
- Carry step with the cached segmentation: G pick 0.15 ms, GH pick 5.9 ms, H3 5.0 ms.
- So G costs about 230 ms per frame at cell 16 before the carry, against 5 ms for the H3 step, for a worse result.

## Images (scratch `images4/`)

`<burst>-t2-frames.png` (nine frames with all grid points: background grey, one colour per group, the dot's group larger; crosses: blue H3, orange G+H3, red G, green ring user) and `<burst>-t2-mask.png` (crops around the user item with the group points and the group box carried to that frame): tern, wagtail, soccer, reeds. All eight were looked at; the observations are in the mask section above.

## Caveats and unverified

- The grid is on textured cells only. A uniform lattice (a numpy LK on a regular grid) was not tried.
- 19 runs in 8 bursts, two bursts with one or two runs. CIs are wide; the gap to H3 is inside the CI for hit@3 and outside for hit@1.
- Tern t2 is the only run where G is much better than H3; with one run per burst that is an anecdote.
- Box carry with the group's accumulated scale was not better than fixed size.
- Free-box IoU uses the dot's group only; a union of nearby groups was not tried.
- Wall time of the dense stage was measured with four bursts in parallel; the per-frame numbers are the library's own timer and agree with the wall numbers within 5 %.

## Reproduce

```
python analysis-scripts/track/point_eval4.py {dense,seg,run,report,timing,images} --labels <scratch>/point-spike4/points.snapshot.csv --root <scratch>/point-spike2 --root3 <scratch>/point-spike3 --out <scratch>/point-spike4 --jobs 8
```
The run stage took 281 s with 8 processes.
