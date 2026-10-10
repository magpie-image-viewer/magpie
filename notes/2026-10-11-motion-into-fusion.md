# Motion blur into Fusion: spike results (2026-10-11)

Throwaway scripts: `analysis-scripts/rawnoise/motionfuse/` (run with `MFUSE` and `MAGPIE_SCRATCH` set to the scratch folder; outputs `a_labels.txt`, `b_penalty.txt`, `c_b705.txt` live there). Labels are the user's own human grades and Motion tags (key 5), never agent labels. No runtime change, no version bump.

## Burst 705 (2026-10-10 card, frames 2152 to 2158)
- 2154: mg_p 0.758, Blur Meter 7.2 px (none, 6 tiles, La 5.1 / Lc 2.9). 2156: mg_p 0.903, 17.1 px (slight, 5 tiles, La 8.0 / Lc 3.0). Same shutter 1/300, same focal length.
- Cause: noise gate off (fa_sn 1.1 to 1.7), so Fusion runs the J5 JPEG-only fallback, which reads edge strength only. The smeared hair of 2156 gives steeper tile edges (fa_tile75 0.307 against 0.275) and fa_p 0.903 against 0.758. Motion does not enter p.
- Contact sheet of the AF zones at 100 %: `sheets/b705.png` in the scratch folder. The diagonal hair streaks of 2156 are visible.

## Label counts
1780 labelled frames with a viewer row, 97 Motion tags (64 graded: 27 soft, 34 slight, 3 sharp; 33 ungraded). Round 6/7 and spot 9 pick files carry no Motion tag, so they add none. Counts by ISO are in `a_labels.txt`.

## Option B: p' = p * f(blur)
Chosen by the user ("we shouldn't show smeared images as sharp"). y = graded sharp and not motion-tagged. 1718 frames with p, 1048 positives, 212 bursts, 93 motion-tagged. Parameters picked by pooled AUC on the training bursts, leave one burst out; bootstrap over bursts, 2000 resamples.
- Family: f = exp(-max(0, px - m1) / m0), px the Blur Meter length used only when tiles >= 3 (else f = 1). Grid m1 0 to 25, m0 4 to 60 and no penalty, exposure scale exponent 0, 0.25, 0.5 on exposure / (1/500 s). Exposure scaling never won; the LOBO fit chose (m1 6, m0 60, exponent 0) in 210 of 212 folds.
- AUC pooled: base 0.893 [0.860, 0.919]; B 0.897 [0.867, 0.922]; diff +0.004 [-0.004, +0.012].
- By ISO band, diff: under 1600 +0.007 [-0.001, +0.017]; 1600 to 5000 +0.003 [-0.002, +0.008]; 6400 and over -0.005 [-0.034, +0.017]. 854 table frames -0.005 [-0.011, -0.001] (merged9 is in-sample there); frames outside the table +0.008 [-0.007, +0.021].
- Motion-tagged subset (graded sharp against motion-tagged, 93 tagged): 0.853 [0.760, 0.910] to 0.856 [0.749, 0.921], diff +0.003 [-0.021, +0.020].
- Levels: Spearman with the grade 0.706 to 0.713; balanced accuracy over four grades 0.514 to 0.500; sharp-level precision 0.895 to 0.905, recall of positives 0.736 to 0.682.
- Within burst (sharp against not, 5501 pairs, 93 bursts with both): pair accuracy 0.917 to 0.914 (diff -0.003 [-0.022, +0.023]); top-1 0.860 to 0.871 (diff +0.011 [-0.023, +0.048]). Ordinal pairs 0.891 to 0.890.
- Frames moved down from sharp/likely by the LOBO penalty: 95 of 1312; 8 motion-tagged, 60 graded sharp (cost), 27 graded not sharp. Penalty precision (moved frames that are not positives) 0.37.
- Full-data alternatives (in-sample AUC, base 0.8928; frames moved down, of them motion-tagged, graded sharp): (6, 60) 0.8989, 95, 8, 60; (10, 30) 0.8972, 108, 8, 67; (12, 30) 0.8969, 62, 8, 31; (10, 20) 0.8948, 159, 11, 107; (15, 20) 0.8956, 43, 7, 19.

## Burst 705 before and after
- (6, 60), the AUC optimum: 2154 0.743, 2156 0.750. 2156 still ranks above. Not enough.
- (10, 30): 2154 0.758, 2156 0.713. 2154 ranks above. (10, 20): 0.758 against 0.633. (15, 20) does not fix it (0.758 against 0.813).
- Condition: f(17.1) / f(7.2) < 0.84.

## Short comparison rows
- (a) stacked logistic (logit p, log blur px, log La/Lc, saturated and capped flags, Ln and exposure interactions; a stack on the shipped p, not a refit of the five inputs): pooled diff -0.003 [-0.012, +0.004]; 147 frames moved down, 9 motion, 101 graded sharp. Worse than B.
- (c) within burst: see above; no arm is distinguishable from merged9.

## Blur Meter quality
- AUC of blur px against the Motion tag 0.690 [0.561, 0.779] (tiles >= 3); against graded-sharp non-motion 0.739 [0.611, 0.822].
- 50 of 93 motion-tagged read below 15 px (none); 4 of 1056 graded-sharp frames read 30 px or more.
- Failure modes: small tile floor of 5 to 12 px on sharp frames; defocused large subjects and straight edges read as motion; fewer than 3 tiles gives "blur ?". Details in `a_labels.txt`.

## Reading the result
The reading is weak: the motion tag is only partly visible to it (AUC 0.69), so any penalty strong enough to fix burst 705 also pushes down about 70 graded-sharp frames for 8 motion-tagged ones. AUC does not move beyond the CI. The penalty is a user-visible choice (smeared frames not shown as sharp) rather than an accuracy gain. A better motion reading (eagle's work) would make B far more precise.

## Proposal for a runtime change (if adopted)
- p' = p * exp(-max(0, px - 10) / 30) with px = blur_px, applied only when blur_tiles >= 3 and a reading exists; otherwise p' = p. Constants (m1 10 px, m0 30 px) are chosen so burst 705 flips with the smallest AUC loss among the options (in-sample 0.8972). Exposure and focal length stay out: the fit did not use them.
- Bump MODEL_V in `field/merged.py` (value change).
- UI: the level is still computed from p' with the usual cuts; when p' is below p by a level step, the row shows the level plus a "motion" note ("capped by motion blur 17 px"). The blur chip stays as is. Blind mode hides the note's numbers with the scores.
