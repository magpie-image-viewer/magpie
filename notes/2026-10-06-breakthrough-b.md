# Breakthrough push, idea agent B: offline and global inference, learned features (2026-10-06)

Branch `breakthrough-b` (from `f8a56bd`). Research, throwaway code in `analysis-scripts/track/bt_b_*.py`. Bulk output under `<scratch>/breakthrough/b/`. No runtime code, no version constant and no viewer file is touched. All truth is the user's own labels (src `user` and `prop_ok`); no agent labels anywhere.

Angle: the whole burst is available offline. Instead of chaining frame to frame (every tracker so far, H3 included, drifts by accumulation and never returns after an occlusion), match every frame directly to the seed frame with features that survive pose change and blur, then solve for one consistent path. Idea agent A covers detector-driven subject tracking; the TAPIR spike runs separately. Neither is repeated here.

## Ideas, ranked (mechanism, failure mode it targets, cost, licence)

1. **Semantic Seed Match** (DINOv2 ViT-S/14 patch features). Encode a crop around the pan-predicted point in every frame; the clicked point's patch descriptor (seed frame) is matched by cosine similarity against every patch of the crop; the best patch, refined by the 128 px NCC of H3, is the point. No chaining, so no drift; an occluded frame simply has a low best similarity and the next visible frame matches the seed again (recovery for free). Targets: crow eye to beak slide (an eye patch is semantically an eye, not a beak), tern and wagtail never recovering, soccer head rotation. Cost: ViT-S/14 at 448 px is about 100 to 300 ms per frame on CPU (to measure); features are cached per frame. Licence: DINOv2 code and weights Apache-2.0 (GPL-3.0 compatible).
2. **Auto Anchors**. Round 3 showed that user anchors every 20 frames lift hit@1 from 40 to 67 %. Replace the user's extra clicks with the frames where idea 1 (or idea 3) matches the seed with a high margin; run the existing bidirectional H3 carry between those pseudo-anchors (`near` link rule). Targets: drift between confident frames, recovery after occlusion. Cost: idea 1 plus two H3 runs per segment. Licence: as idea 1.
3. **Sparse Seed Match** (XFeat keypoints and descriptors, seed frame against every frame, with the clicked point expressed as an offset from its nearest matched keypoints in the seed frame, local similarity fit). Targets: scale and rotation change (banking tern, turning head) that translation NCC cannot follow. Cost: XFeat about 30 to 80 ms per frame on CPU at 1/4 scale. Licence: XFeat code and weights Apache-2.0.
4. **Candidate Path** (offline shortest path over a candidate graph). Per frame, candidates from ideas 1 and 3, the H3 chain and the top NCC peaks; unary cost from the seed similarity (not NCC alone, which is what sank the round 3 Viterbi); pairwise cost from pan-cancelled motion; no cheap occluded state, instead skip edges whose cost grows with the gap. Targets: a single wrong confident match in idea 1 (a second eye, the other bird) that a motion prior can veto. Cost: negligible beyond the candidates.
5. **Mask Gate** (YOLO11-seg mask from the user's seed as an input signal). Restrict the match region of ideas 1, 3 and 4 to the subject mask carried by the detector, or to the union of detections, so that background patches cannot win. Targets: soccer net parallax, crow-ground grass. Cost: the detector, about 100 ms per frame on CPU. Licence: YOLO11 weights AGPL-3.0 (already in the project).
6. **Scale-Rotation NCC**. Plain NCC of the seed patch over a small scale and rotation pyramid, searched globally (or in the mask) against each frame. No model, cheap. Targets: the same as idea 3 with no learned feature. Cost: a few ms per scale and angle.
7. **Dense Semantic Flow**. DINOv2 features of frame t and t+1 matched densely inside the subject mask; the dot moves with the local flow. Chained, so it drifts like KLT; low rank, kept only as a comparison for idea 1.
8. **Learned Optical Flow** (RAFT-small, BSD-3). Chained; heavy on CPU at this resolution; lowest rank, not planned unless everything above fails.

Ideas 1 to 4 are tested first, in that order. Ideas 5 and 6 are add-ons to the winner. The numbers below say which were reached.

## Protocol

As CONTEXT.md and round 3: long run, one click per target at the first visible user label, never reseeded, forward over the burst. 19 targets, 8 bursts, 777 scored visible rows, 95 occluded rows. Hit@1 and hit@3 (error below 1 % and 3 % of the image width), box targets also within 0.25 x box diagonal. Paired against H3 (`H3_r4_b4_n3_s32`) on the same rows; burst bootstrap 95 % CI, 2000 draws; per-burst signs; LOBO pick on pooled hit@3 (ties hit@1, then median), in-sample pick beside; configs counted. Survival, never-lost share, recovery within 5 frames (19 episodes, 4 bursts). Timing with `time.perf_counter`.

## Results

Scoring: `analysis-scripts/track/bt_b_eval.py` reproduces the round 3 H3 line on the same rows (hit@1 40.3, hit@3 56.8 [35.7, 75.7], median 1.46, survival 15, never-lost 42.1 %, recovery 21.1 %, per-burst hit@3 identical). The box tolerance column counts a hit within 3 % of the width *or* 0.25 x box diagonal (46.2 for H3 here; round 3 printed 53.3 with another rule, so compare that column only within this note).

### Idea 3, Sparse Seed Match (XFeat): `bt_b_xfeat.py`, 10 configs, all designed before any result

Keypoints: XFeat on the 1/4 grey (2048 x 1366, three identical channels), top 4096 per frame, cached (`cache/<burst>/xfeat.npz`); 1.5 to 2.2 s per frame with 2 threads under a load average of 20 to 29 (other spikes running). Matching per frame on cached keypoints (`time.perf_counter`, medians over the 19 runs, 2 processes under the same load): 17 ms (RS 1.5, no bank, no refine), 56 ms for the pick `XF_r1.5_b1_R0_t` (the bank grows the seed set, so the mutual-NN step grows), 67 ms (RS 3, bank); the real NCC refine adds 25 to 55 ms (42 to 122 ms for the R32 configs after the bug fix). The keypoint pass itself (1.5 to 2.2 s per frame here) is the cost that matters for a runtime; it was measured with 2 torch threads on a machine running three other spikes, so it is an upper bound.

LOBO pick on pooled hit@3 is `XF_r1.5_b1_R0_t` for every held-out burst (in-sample the same): seed set = keypoints within 1.5 % of the width of the click, bank growth on, no NCC refine, translation proposal.

- `XF[L]` = `XF[i]`: hit@1 56.6, hit@3 74.1 [60.7, 88.2], median 0.77 %, box tolerance 61.8; paired vs H3 d hit@3 +17.4 [-7.4, +46.8], signs 4+/3-/1=; d hit@1 +16.3 [-5.5, +37.1]; survival 30 frames, never-lost 42.1 %, recovery 89.5 % (17 of 19 episodes; H3 21.1 %).
- Per burst hit@3 (XF[L] vs H3): crow-ground 31.9 vs 59.3; crow-sky 97.4 vs 39.5; reeds 68.9 vs 69.5; sky-birds 66.7 vs 100; soccer 70.3 vs 50.7; tern 100 vs 7.5; tit 100 vs 100; wagtail 85.2 vs 11.1.
- Other configs (hit@1 / hit@3 / d hit@3 vs H3): r1.5 b0 R0 41.7 / 52.9 / -3.9; r1.5 b0 R32 40.0 / 52.9 / -3.9; r1.5 b1 R32 47.6 / 70.1 / +13.4; r3 b0 R0 41.3 / 60.7 / +4.0; r3 b0 R32 40.2 / 61.3 / +4.5; r3 b1 R0 47.1 / 66.4 / +9.7; r3 b1 R32 45.7 / 64.7 / +8.0; r3 b0 R32 s 34.0 / 56.2 / -0.5; r3 b1 R32 s 16.9 / 32.0 / -24.7.

Reading: the bank (seed set grows with the keypoints near every accepted point) is what carries the hard bursts; the plain seed set alone is at H3 level. The NCC refine of H3 on top of the XFeat point hurts (R32 below R0 in every pair): the keypoint offsets already land within 1 % and the 128 px NCC pulls the point to the nearest high-contrast edge. The similarity fit (`_s`) is worse than the translation median at every setting. The two bursts that lose, read from the per-run match counts (`#aux`): crow-ground has no XFeat keypoint within 1.5 % of the click in the seed frame for any of its three targets (seed set empty, 38 to 44 of 44 frames coast on the background affine, median matches 0), so the method there is pure coasting and worse than the H3 chain; reeds t3 is the same (48 of 48 frames coast). sky-birds t2 is the opposite failure: 77 to 100 matches at the frames where it is lost from frame 18 on, so the grown bank matched confidently somewhere else (a second bird, to be checked on the strip). soccer and wagtail lose frames with 18 to 56 matches, also confident wrong proposals, not coasting. The gain CI includes zero at 8 bursts, 3 bursts negative: not adoptable as is by the rule, but the recovery and the tern, wagtail and crow-sky numbers are the largest single-method change of the whole spike series.

### Idea 2, Auto Anchors from the XFeat matches: `bt_b_anchor.py`, 12 configs (2 sources x tau 4, 8, 16 matches x spacing 5, 10 frames), designed before the result

Pseudo-anchors = frames where the XFeat matcher accepted a proposal with at least tau matches, greedy by match count, at least nmin frames apart; the round 3 H3 carry runs forward from every anchor and backward from the next one (nearer-anchor link). Cost on top of the matcher: 13 to 25 ms per frame (H3 carry on the cached KLT). Pseudo-anchors per run: median 8 (0 to 13) at spacing 5, 3 (0 to 6) at spacing 10.

- LOBO `AA[L]` (pick `AA_XF_r1.5_b1_R0_t_t4_n5` for seven held-out bursts, `t16_n5` for wagtail): hit@1 53.3, hit@3 69.1 [61.8, 77.9], median 0.88, box tolerance 58.2; d hit@3 vs H3 +12.4 [-5.3, +31.6], signs 4+/1-/3=; d hit@1 +13.0 [-1.3, +26.8]; survival 13, never-lost 26.3 %, recovery 63.2 %.
- In-sample `AA[i]` (`t4_n5`): 53.7 / 69.6 [63.2, 78.1] / 0.86; d hit@3 +12.9 [-5.1, +32.8].
- Per burst hit@3 (AA[L] vs H3): crow-ground 59.3 vs 59.3 (no anchors, pure H3); crow-sky 76.3 vs 39.5; reeds 69.5 vs 69.5; sky-birds 68.6 vs 100; soccer 65.5 vs 50.7; tern 82.1 vs 7.5; tit 100 vs 100; wagtail 45.7 vs 11.1.
- The RS 3 source is worse at every setting (hit@3 56.5 to 60.7); spacing 10 is worse than 5 at every setting (62.3 vs 69.1 to 69.6); tau 4 vs 8 vs 16 changes nothing at spacing 5 (the accepted frames have far more than 16 matches or none).

Reading: the anchors repair the crow-ground loss of the plain matcher (no matches, so pure H3) and keep most of the tern, crow-sky and wagtail gain, but the H3 segments between anchors give back part of it (tern 82 instead of 100, wagtail 46 instead of 85): H3 drifts even over 5 frames there. sky-birds stays lost because the wrong anchors there are confident. The CI again includes zero, with only one burst negative.

### Post hoc configs (designed after the two results above; counted as such, not part of the pre-registered grids)

Two follow-ups from the readings above, each a one-line change, run on the same rows with the same protocol. They are post hoc: the LOBO pick now runs over 14 anchor configs and 12 matcher configs that include them, so the LOBO line is not an honest held-out estimate for these two ideas; the burst bootstrap CI and the signs are still the paired numbers.

**Anchor forward fill** (`AA_*_fwd`, `bt_b_anchor.py`): every frame where the XFeat matcher accepted a proposal with at least tau matches is its own anchor (spacing 1); frames with no match get the H3 carry forward from the last accepted frame instead of the matcher's background coast. In other words the matcher wins where it has matches and H3 bridges the gaps, which removes the matcher's crow-ground and reeds coasting loss without giving back the matched frames to H3 drift. Cost 7 to 9 ms per frame over the matcher; 47 of 73 frames are their own anchor at the median.

- `AA_XF_r1.5_b1_R0_t_t2_n1_fwd`: hit@1 61.8, hit@3 79.3 [72.3, 90.1], median 0.70 %, box tolerance 73.8; d hit@3 vs H3 +22.5 [-0.9, +49.9], signs 5+/1-/2=; d hit@1 +21.5 [+5.0, +38.6] (the hit@1 CI is clear of zero, the hit@3 CI touches it by 0.9 points); survival 30, never-lost 47.4 %, recovery 89.5 %.
- `t4_n1_fwd`: 61.1 / 77.5 [69.6, 89.3] / 0.71; d hit@3 +20.7 [-2.8, +48.5] 4+/1-/3=; d hit@1 +20.8 [+4.2, +38.3].
- Per burst hit@3 (`t2_n1_fwd` vs H3): crow-ground 74.7 vs 59.3 (the only burst where a method beats both H3 and the plain matcher); crow-sky 97.4 vs 39.5; reeds 69.5 vs 69.5; sky-birds 66.7 vs 100 (the one negative burst); soccer 70.3 vs 50.7; tern 100 vs 7.5; tit 100 vs 100; wagtail 85.2 vs 11.1.

**Jump gate on the matcher** (`XF_*_g1.5`, `_g3`, `bt_b_xfeat.py`): a proposal farther than 1.5 or 3 % of the width from the pan-predicted point is rejected (bank not grown, frame coasts). Meant for the confident wrong matches of sky-birds, soccer and wagtail. It fails badly: hit@3 42.0 (g1.5) and 47.0 (g3), d hit@3 -14.8 [-29.3, -1.5] and -9.8 [-24.2, +5.2], 1+/6-/1=. The fast bursts (tern, wagtail, crow-sky) legitimately jump more than 3 % per frame against the pan prediction, so the gate kills exactly the frames where the matcher was right. Dropped.

### Idea 1, Semantic Seed Match (DINOv2): `bt_b_dino.py`, 3 of the 9 pre-registered configs run (time), all designed before any result

Every frame is matched to the seed frame, never chained. The clicked point's descriptor is a T x T block of DINOv2 ViT-S/14 patch tokens from a crop of side S full px around the click (crop resized to 518 px, so one patch is S/37 full px); in every later frame the same crop, centred at the pan-carried previous match, is encoded and the block is correlated by cosine similarity over all patch positions; the best position wins, refined (R32) or not (R0) by the 128 px NCC of H3. When the best similarity is below 0.5 and `glob` is on, a whole-frame coarse map (1022 x 686 input, one patch = 112 full px, cached per frame) is searched and accepted above 0.4. Thresholds fixed once before the first run, not swept. Cost: coarse maps 8 to 14 s per frame on CPU (one-time cache, three other spikes on the machine); the run itself 1.1 to 1.2 s per frame median (`perf_counter`, 3 processes x 2 torch threads pinned to 3 cores): one ViT-S forward of a 518 x 518 crop per frame. The three configs run: `SM_S1024_T3_R32_g1` (the pre-declared default), `SM_S2048_T3_R32_g1`, `SM_S1024_T3_R0_g1`.

- LOBO `SM[L]` = in-sample `SM[i]` (pick `SM_S2048_T3_R32_g1` for every held-out burst): hit@1 58.4, hit@3 86.7 [78.4, 95.8], median 0.75 %, box tolerance 82.9; d hit@3 vs H3 +30.0 [+4.4, +57.9], signs 6+/1-/1=; d hit@1 +18.1 [-1.0, +38.5]; survival 32, never-lost 63.2 %, recovery 100 % (19 of 19 episodes).
- `SM_S1024_T3_R32_g1`: 53.7 / 84.4 [74.0, 93.4] / 0.91; d hit@3 +27.7 [-0.3, +54.8] 6+/1-/1=. `SM_S1024_T3_R0_g1`: 57.4 / 83.4 [72.3, 93.5] / 0.70; d hit@3 +26.6 [-2.0, +53.8].
- Per burst hit@3 (SM[L] vs H3): crow-ground 85.7 vs 59.3; crow-sky 100 vs 39.5; reeds 72.2 vs 69.5; sky-birds 67.6 vs 100; soccer 93.9 vs 50.7; tern 100 vs 7.5; tit 100 vs 100; wagtail 92.6 vs 11.1.

Reading: the hit@3 paired gain CI is clear of zero at the burst level (lower bound +4.4) with six bursts up and one down; that is the adoption rule of the brief met for the first time in the spike series, by a method whose configs were all declared before the run and with the LOBO pick equal to the in-sample pick. The gain is in hit@3, not hit@1 (58 vs 40, CI touching zero): the semantic patch lands on the right part (eye, fish, head) within 1 to 2 % but not on the pixel; the NCC refine does not fix that (R32 vs R0 differ by one point either way). The one loss is sky-birds (the only burst where H3 was perfect): the point stays on the labelled crow (unlike XFeat, which jumped to the second crow) but on the wing or back, 1 to 2 % off, as the crow banks; one patch of 55 full px (S2048 / 37) is coarse for a bird that fills 3 % of the frame. The ViT forward per frame is the cost that matters: 1.1 s at this setting, and the crop could be smaller for small subjects.

### Idea 4, Candidate Path (Viterbi over the Semantic Seed Match candidates): `bt_b_path.py`, 6 configs (WU 5, 20, 50 x CAP 1, 3), designed before the result

Per frame, up to 4 local similarity peaks (plus the global crop's peaks when one was tried) of `SM_S1024_T3_R32_g1`, the pre-declared default source (declared before the DINO result; the better `S2048` source was not re-run as the source, see unverified). Unary cost (1 - similarity) x WU, pairwise cost the pan-cancelled jump in % of the width capped at CAP, no occluded state. 0.02 ms per frame on top of the candidates.

- LOBO `CP[L]` (pick `CP_wu50_cap1` for six held-out bursts, `wu5_cap3` soccer, `wu20_cap1` tern): hit@1 58.3, hit@3 84.8 [73.7, 94.4], median 0.69, box tolerance 94.9; d hit@3 vs H3 +28.1 [+0.9, +54.4] 6+/1-/1=; d hit@1 +18.0 [+1.0, +38.5]; survival 15, never-lost 57.9 %, recovery 94.7 %.
- In-sample `CP[i]` (`wu50_cap1`): 59.5 / 85.3 [74.1, 94.4] / 0.67; d hit@3 +28.6 [+1.2, +55.1]; d hit@1 +19.2 [+1.8, +38.7]. All six configs within 84.6 to 85.3 hit@3.
- Per burst hit@3 (CP[L] vs the `SM[L]` pick `S2048`, vs H3; the report prints per-burst lines for the picks only, so the `S1024` source's own per-burst values are not listed): crow-ground 90.1 (SM 85.7; H3 59.3); crow-sky 100 (100); reeds 90.1 (72.2; H3 69.5); sky-birds 50.0 (67.6); soccer 79.1 (93.9); tern 89.6 (100); tit 100; wagtail 93.8 (92.6).

Reading: against its own source (pooled hit@3 84.4) the path solver adds 0.4 to 0.9 points, and moves the gain around: reeds and crow-ground gain (the motion prior vetoes the cheek and feather jumps there), sky-birds, soccer and tern lose (the robust cap lets the path follow a wrong but consistent candidate once the bird banks). Both hit@1 and hit@3 paired CIs clear zero at the LOBO pick, but the pooled difference to the plain Semantic Seed Match is within noise; the path is a wash on this set, not a second breakthrough. The box tolerance column (94.9 vs 82.9) is the largest change and comes from the box targets (sky-birds, crow-sky) where a consistent path on the subject counts.

### Strips (`bt_b_strips.py`, `<scratch>/breakthrough/b/strips/<burst>_t<n>.png`)

Every third frame from the seed, a crop of +-3.5 % of the width around the user's label (green circle; blue X H3). Two renders were looked at: first with red X `XF_r1.5_b1_R0_t` and orange X `AA_XF_r1.5_b1_R0_t_t2_n1_fwd` (orange hides red wherever the matcher had matches, since the two points are then the same), then the final files with red X `SM_S2048_T3_R32_g1`, orange X the anchor fill and magenta X the XFeat matcher. Observations on the XFeat methods first:

- tern t2 (fish in the beak): H3 is on the wing by frame 3 and never returns; the matcher and the anchor fill sit on the beak-fish junction for the whole burst, within 1 to 2 % of the label but on the beak side of it, not on the fish body. A hit at 3 %, mostly a miss at 1 %.
- wagtail t2 (eye): the matcher follows the eye through the occlusion (frame 26) and to frame 29, then from frame 32 on it sits on the breast and the wing root, 2 to 4 % below the eye, as the bird turns towards the camera; the eye region has no stable XFeat keypoints at that pose. The 85 % wagtail number is carried by the other targets.
- soccer t2 (head point on the hair): H3, matcher and anchor fill all slide 1 to 2 % along the curls once the head turns away (frame 15 on); no method holds a textureless point on rotating hair; the matcher is nearer than H3 but still off.
- crow-ground t1 (eye of a black crow): the matcher wanders 1 to 2 % around the eye (zero or a handful of matches, coasting); H3 is outside the crop (more than 3.5 % away) from frame 3 on; the anchor fill is between the two. Hits at 3 %, none at 1 %.
- reeds t2 (eye of the chick): all three methods within 1 % to frame 33; from frame 36 on (open beak, head tilt) the matcher and the anchor fill slide to the cheek 1 to 1.5 % below the eye while H3 stays on the eye. The one place where H3 is better than the matcher, and the reason reeds is a tie.
- sky-birds t2 (crow among several crows): the matcher jumps to the other crow in the frame from frame 6 on (confident wrong, 77 to 100 matches: the second crow has the same keypoints) and the anchor fill follows it; H3 stays 1 to 2 % off the labelled crow and hits at 3 %. The one negative burst for both methods, and a textbook case for a motion-prior veto (idea 4).

The Semantic Seed Match (red, final render) on the same six: tern, the red X sits on the fish body itself in every visible frame, where XFeat sat on the beak; wagtail, on the eye in every frame except 26 to 32 (the turn towards the camera), where it is 1 to 2 % above the head, then back on the eye at 35 (a recovery without an anchor); soccer, 1 to 2 % below the label on the curls like every method, but it stays on the back of the head to frame 54 where XFeat leaves for the second player; crow-ground, on the eye to frame 15, then 1 to 2 % below it on the black cheek (hit at 3 %, miss at 1 %); reeds, on the eye to frame 33, then the cheek like the others; sky-birds, on the labelled crow throughout (never the other crow) but on the wing or back 1 to 2 % off from frame 21 on. The strips agree with the numbers: the semantic match finds the right part and recovers, and its error is a within-part offset of 1 to 2 %, not a loss.

Bug found during the run: the first pass passed the whole `(n, H, W)` grey stack to the NCC helpers, so `R32` silently equalled `R0`; fixed (`g2[k]`) and the six `R32` configs rerun. The numbers above are from the fixed run; the first-pass report is kept as `report_xfeat_v1_nccbug.txt` in scratch.

## Licences of what was pulled in (all under the private venv in scratch, nothing in the repository venv)

- XFeat (`verlab/accelerated_features`, code and weights): Apache-2.0, compatible with GPL-3.0-or-later.
- DINOv2 ViT-S/14 with registers (`facebookresearch/dinov2`, code and weights): Apache-2.0, compatible.
- torch 2.14.1 CPU wheel: BSD-3, compatible.
- YOLO11-seg (idea 5, not reached): AGPL-3.0, already the project's detector licence.
- RAFT (idea 8, not reached): BSD-3.

## Failures and things that did not work

- The NCC refine (H3's 128 px template) on top of any seed-match point makes it worse: the learned match lands within 1 % and the NCC pulls it to the nearest edge.
- The similarity (scale and rotation) fit of the XFeat offsets is worse than the translation median at every setting; with only a handful of matches the fit is unstable.
- The jump gate (post hoc) kills the fast bursts and is dropped.
- The SSD stalled once around 01:22 (a written `coarse.npy` vanished, a log became unreadable for a minute); the coarse save was made atomic (`.tmp.npy` then `os.replace`) and the caches were rebuilt. No result was taken from the stalled pass.
- First-pass XFeat numbers (`report_xfeat_v1_nccbug.txt`) had the NCC refine silently off; superseded.

## Unverified

- The DINO coarse maps (49 x 73 x 384, whole frame at 1/8 of the width) are built on 1/2 RGB resized to 518 x 1036: whether the semantic map resolution (one cell = 112 full px) is fine enough for a 1 % hit was not checked separately from the end-to-end number.
- Keypoint timing (1.5 to 2.2 s per frame) was measured under a load average of 20 to 35 with three other spikes on the machine; a quiet-machine number is not available.
- The sky-birds "second crow" reading comes from the strip and the match counts, not from a per-frame match plot.
- Only 3 of the 9 pre-registered Semantic Seed Match configs were run (S 1024 and 2048 at T3; R 0 and 32; glob on): the T1 and T5 blocks, S 512 and `glob=0` are untested. The Candidate Path uses the `S1024` source declared before the DINO result; it was not re-run on the `S2048` winner. An oracle screen (crop centred at the truth) was planned and not run.
- No Auto Anchors run from the DINO source (`AA_SM_*`); with recovery already at 100 % the anchor idea has nothing left to repair there, but the H3 fill between confident DINO frames might lift hit@1 and was not measured.
- Ideas 5 (Mask Gate), 6 (Scale-Rotation NCC), 7 and 8 were not reached.

## Summary line

Pre-registered, LOBO = in-sample, paired against H3 on 777 visible rows, burst bootstrap 2000 draws: Semantic Seed Match `SM_S2048_T3_R32_g1` hit@3 86.7 vs 56.8, d +30.0 [+4.4, +57.9], 6+/1-/1=, recovery 100 %, 1.1 s per frame on CPU. Candidate Path on top: 84.8, d +28.1 [+0.9, +54.4], a wash against its source. XFeat Sparse Seed Match 74.1, d +17.4 [-7.4, +46.8] (not clear); its post hoc anchor forward fill 79.3, d +22.5 [-0.9, +49.9]. No adoption verdict is given here.
