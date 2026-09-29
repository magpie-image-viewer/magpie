# Subject Score on extreme frames: Box Ellipse and the best-variant refit (2026-09-30)

## What changed

- A tracked subject with no detector mask now gets a Box Ellipse (the ellipse inscribed in its tracked box) as the mask. The features and the score are the same as for a detector mask. A detector mask, when one exists, still wins. The source is shown in the page text and in tracked.json (`src`: `mask`, `ellipse`, `box`).
- `cppmodel.SUBJECT_VARIANT` is `'best'`. `'all'` stays selectable by changing the constant (its coefficients are in docs/viewer/FOCUS-MODEL.md).
- `SUBJECT_COEF['yolo']` is refitted for `best`. `track.VERSION` is `t8`. CACHE_V and SM_V are unchanged on purpose: the cached `fa_sm_*` features hold every variant, and the bands are computed at serve time. The tracked stamp hashes the coefficients and the variant, so stored selections re-measure.

## Refit

Ridge logistic (lam 0.01, Newton, standardised features), plain numpy. Training set: 226 usable rated frames (47 bursts) plus 149 measured stack frames at weight 0.05. Stack labels are agent labels from a RAW band-pass curve, not human ratings.

- Shipped coefficients on `best` (no refit): rated frames 0.814 [0.737, 0.874]; stacks 0.889 [0.841, 0.934].
- Refit, leave-one-burst-out (a stack is one group): rated frames 0.794 [0.718, 0.862]; stacks 0.896 [0.841, 0.943].
- Rated-frames-only refit: rated 0.803 [0.726, 0.869]; stacks 0.886 [0.818, 0.944].
- Stack weight 0.25 or more kills the sharp band on the rated frames (AUC 0.779 and lower), so 0.05 is the smallest shift that keeps the stack gain.
- On the original `all` variant the shipped model had 0.854 [0.766, 0.913] in-sample. Moving from `all` to `best` costs about 0.04 AUC on rated frames, as the earlier evaluation already showed.

## Real code path on the 7 stacks (348 frames, 305 labelled, 32 sharp)

- Sources: ellipse 106, mask 86, box only 156 (noedge frames, unchanged handling).
- AUC with missing frames as p = 0: 0.870 [0.789, 0.943]. AUC on frames with a score only (149): 0.759 [0.666, 0.856].
- No sharp-labelled frame reaches the sharp band (26 soft, 6 unsure). No soft frame reaches 0.8; 3 reach 0.5. No false sharps.
- Peak error per stack (frames): stack 2: 24, 3: 4, 4: 4, 5: 5, 6: 26, 7: 1, 8: 25. This is worse than the study's ellipse run (2 frames), because half of the frames are noedge and carry no score.
- Rule check on the 32 sharp frames: subject p lower than AF-box p by more than 0.05 on 16, equal on 15, higher on 1.
- Timing of the ellipse path (`track_subject` with no detector network, 1600x1200 JPEG): about 117 ms per frame, median of 20. The detector run is extra when a network is used.

## Limit and recommendation

The five-coefficient model cannot lift sharp owl frames at ISO 12800 to p >= 0.8 under any fit. The sharpest-zone features of a sharp noisy frame (c about 0.19) barely differ from a soft one (c about 0.18). The separator is the tile count (tiles_q about 59 for sharp frames against 5 to 9 for soft ones). A stack-only fit still puts the sharp median at p 0.34 with 1 of 32 at or above 0.8. A tile-count feature is the next step.
