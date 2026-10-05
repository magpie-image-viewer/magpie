# Point and box carry spike, round 3 (2026-10-05)

Research, throwaway code: `analysis-scripts/track/point_eval3.py` (reuses `point_eval.py` and `point_eval2.py`; the only change to earlier code is an optional `extra` hook in `point_eval.klt_run` that keeps the KLT RANSAC affine, defaults unchanged). Bulk output (caches, pickles, full `report3.txt`, strips, timings) is in `<scratch>/point-spike3/`. No verdicts here; the numbers are for the orchestrator.

Erratum for the round-2 note (`2026-10-05-point-track-spike2.md`, methods line): M1 is the Pan Diff box carry through `motion.anchor`, not "pan + KLT local vector". Round 3 does not rerun M1.

Goal (user): "the point was to cancel out the pan as much as we can and track the subject's path."

## Protocol

- Truth: the user's labels from a read-only snapshot of the labelling file. Headline set: `src` in {user, prop_ok}. `src=user` alone is reported beside it.
- `prop` rows are unconfirmed Pan Diff proposals that the user moved on from without confirming. They are not truth and are dropped (74 visible rows). `prop_ok` rows are proposals the user confirmed (29 visible rows).
- Rows: the snapshot has 982 label rows, the same as round 2. After dropping `prop` and the seed row of each run: 777 scored visible rows (748 with `src=user`) and 95 occluded rows, 19 targets, 8 bursts. Round 2's long-run table used 1496 forward and backward rows with several seeds; round 3 is forward only from the first visible label, so the row count is not comparable.
- Headline: the long run. Seed at the first visible label, never reseed. Hit = error below 1 % or 3 % of the image width. Where a box target exists in the burst the tolerance is also 0.25 x box diagonal (3 bursts, 323 rows).
- Config picks: leave-one-burst-out (LOBO) on pooled hit@3 (ties hit@1, then median error), in-sample pick beside. CIs: cluster bootstrap over the 8 bursts (2000 draws). Sign counts n+/n-/n0 are over bursts, with every paired CI. All paired columns are "column minus H3[L]" unless stated.
- Adoption bar from the brief: LOBO paired gain over H3 (long-run visible hit@3 with recovery) with the CI clear of 0. Nothing below meets it.

## Part A, long run (777 rows; hit@1 / hit@3 %, held-out picks; CI in brackets)

- S0 (image static): 3.2 / 17.8 [6.3, 32.7]
- M0 (Pan Diff pan): 15.4 / 31.4 [12.6, 51.5]
- M0a (KLT affine pan): 15.4 / 32.4 [13.9, 52.2]
- H2: 27.0 / 47.2 [28.4, 64.3]
- M2[L]: 30.0 / 47.1; M3[L]: 41.3 / 51.5 [28.2, 73.9]; H1[L]: 30.5 / 51.1
- H3[L] (H3_r4_b4_n3_s32): 40.3 [23.4, 57.9] / 56.8 [35.7, 75.7], median error 1.46 %
- M3a[L] (M3 with affine prediction): 31.1 / 41.1; H3a[L] (H3 with affine): 40.0 / 53.8 [38.2, 67.7]
- T3pan[L] (B5, M3 with the seed bank): 34.6 / 46.1; T3h2[L] (B5 on the H2 prediction): 30.1 / 47.1
- Oracle (best of all columns per row): 57.4 / 72.1 [53.7, 87.2]

Paired hit@3 against H3[L]: every method is below it; the CI is clear of 0 (below) only for S0 (-39.0 [-60.5, -22.0], 0+/8-), M0 (-25.4 [-38.3, -8.2], 1+/6-/1), M0a (-24.3 [-36.0, -8.5]) and T3h2 (-9.7 [-20.5, -0.6]). H3a: -3.0 [-15.5, +7.3], 1+/2-/5 equal. The oracle is +15.3 [+5.0, +27.9], 5+/0-/3, so the methods fail on different rows. The in-sample picks give H3a +0.8 [-4.0, +7.7] (1+/2-/5 equal) and T3h2 -0.8 [-2.1, +0.1].

- src=user only (748 rows): H3[L] 41.3 / 57.9; H3a[L] 41.0 / 54.8; M3[L] 42.8 / 52.9. Same ordering.
- Box tolerance (0.25 x diagonal, 323 rows, 3 bursts): H3[L] 53.3 [12.3, 69.5] %, H3a[L] 52.9 (-0.3 [-1.2, 0.0]), M3[L] 45.8, T3pan[L] 49.8, oracle 61.6. The box result rests on 3 bursts.
- First-loss survival (visible frames before the first error of 3 % or more, median over 19 runs): H3[L] 15, H3a[L] 13, H1[L] 9, H2 8, M2[L] 8, M3[L] 4, M0 3. Share never lost: H3[L] 42.1 [17.6, 68.4] %, H3a[L] 36.8 %.
- Recovery after occlusion (19 episodes in only 4 bursts; recovered = within 3 % on a visible row at most 5 frames after the first visible row): H3[L] 21.1 [0.0, 47.4] %, M0a 26.3, M3[L] 26.3, H3a[L] 26.3, T3pan[L] 21.1 (never recovers 52.6 %, the lowest), oracle 68.4. No paired CI is clear of 0 against H3[L] except the oracle. Median delay is infinite for every real method, so "delay" is mostly "never".
- Affine versus translation pan (B4): M0a vs M0 hit@3 32.4 vs 31.4, no difference; H3a vs H3 above, no difference. The affine fit is weak on the sky bursts.
- B5 template update policy (T3): no setting beats H3; the best T3pan config in sample (alpha 100 %, tau 50 %) is 48.0 hit@3, the best T3h2 (alpha 30 %, tau 50 %) is 56.0, equal to H3.

## Lost score

Target: H3[L] error of 3 % or more on visible rows (777 rows, 336 lost). AUC with burst-bootstrap CI: fb 0.649 [0.375, 0.872]; NCC score 0.559; log peak ratio 0.711; tracker disagreement H3 vs M2 ("dis") 0.839 [0.573, 0.971]; numpy logistic LOBO on the four features 0.731 [0.467, 0.918]. The logistic is worse than the single feature "dis", which is a small-sample effect, not a better score. Flag at 80 % training recall: recall 70.2 % [36.5, 94.2], false alarm on good rows 28.6 % [8.8, 50.2], occluded rows called visible (false recovery) 29.5 % [7.1, 38.2].

## B1, simulated anchors, bidirectional carry (H3 base, per-frame link choice)

Anchors every N frames from the first visible label (the seed alone for "seed only"); only non-anchor visible rows are scored, so rows differ per N (777, 764, 744, 704, 624). `near` = nearer anchor link (as `motion.anchor`), `conf` = link with the lower lost probability (LOBO model), `winterp` = linear interpolation in the pan-cancelled world through the affine, `interp` = linear in the image. Hit@1 / hit@3 %:

- seed only (1.0 click per target): conf 40.3 / 56.8; winterp 15.4 / 32.4; interp 3.2 / 17.8
- N = 40 (1.7 clicks): near 51.0 / 62.3; conf 49.2 / 58.6; link-oracle 54.7 / 66.1; winterp 30.0 / 47.6; interp 10.3 / 31.0
- N = 20 (2.7 clicks): near 66.5 / 78.8; conf 66.8 / 79.2; winterp 41.3 / 67.6
- N = 10 (4.8 clicks): near 69.7 / 84.2; conf 71.6 / 83.7; winterp 55.8 / 82.2; interp 37.9 / 65.3
- N = 5 (9.1 clicks): near 78.0 / 90.2; conf 78.5 / 89.3; winterp 74.2 / 91.7; interp 54.8 / 85.9
- conf minus winterp hit@1: N=40 +19.2 [+0.7, +32.8] 6+/1-/1; N=20 +25.5 [+12.6, +38.2] 7+/0-/1; N=10 +15.8 [+8.3, +23.7] 7+/0-/1; N=5 +4.3 [-2.1, +12.9] 4+/3-/1.
- conf minus near: no systematic difference (within 1 to 2 points); the link-oracle is 3 to 5 points above both, so a better link score has headroom. near with M3 as the carry is lower than with H3 at every N.
- The curve of hit@1 against clicks per target: 40 % (1), 49 % (1.7), 67 % (2.7), 72 % (4.8), 79 % (9.1). Gain per added click is large up to about 3 clicks per target of 45 frames and flattens after about 5. The CIs are wide (about +/-17 points), so this is a shape, not a threshold.

## B2, offline trajectory solver (second-order Viterbi)

Candidates per frame: the links of the neighbouring anchors (H3, M2, M0a), the pan-cancelled interpolation, the static point, the top 4 NCC peaks of the anchor template bank within 10 % of the width of the pan-predicted point, and an occluded state. Unary cost 1 - NCC; the occluded state costs c_occ and sits at the nearer link's point; pairwise cost lam x min(|world-path acceleration| in % width, 3) in the cumulative affine or Pan Diff world; anchors are hard single states. Configs: lam in {0, 0.2, 0.5, 1, 2}, c_occ in {0.5, 0.8, 1.0}, affine or translation world (27 configs: lam 0 only in the affine world). Picked LOBO per N on hit@3, rows identical to B1.

- hit@3 % (held-out pick vs `conf` vs `winterp`): seed only 48.1 / 56.8 / 32.4; N=40 49.7 / 58.6 / 47.6; N=20 62.4 / 79.2 / 67.6; N=10 72.9 / 83.7 / 82.2; N=5 86.4 / 89.3 / 91.7.
- Paired DP minus conf hit@3: seed only -8.6 [-25.7, +7.6] 2+/6-; N=40 -8.9 [-18.9, +3.9] 2+/6-; N=20 -16.8 [-28.7, -5.3] 1+/6-/1; N=10 -10.8 [-17.5, -3.9] 1+/5-/2; N=5 -2.9 [-7.3, +0.0] 2+/4-/2. DP minus winterp: seed only +15.7 [-6.3, +33.9]; N=40 +2.1; N=20 -5.2; N=10 -9.4 [-16.3, -0.7]; N=5 -5.3.
- The solver does not beat the per-frame better-link rule. The configs that do best are the ones with the cheapest occluded state (c_occ 0.5), because that state is the nearer link's point, so the solver falls back to B1 on most frames: it claims "occluded" on 56.6 % of visible rows for seed only, 41 % at N=40, 14 % at N=5 (and on 71.6 % / 60 % / 20 % of the 95 occluded truth rows). The NCC unary is a weak match score (a correct point on a deforming subject often scores below 0.5), which is the likely reason; the pairwise term in the pan-cancelled world gives no visible gain (affine and translation worlds tie at lam > 0).
- A circularity caveat: the unary term uses templates cut at the user's anchors, so with anchors it measures similarity to the labelled appearance, the quantity the labels measure.

## B3, online re-acquisition (seed only, long run)

Trigger: LOBO lost probability above the burst's 80 %-recall threshold or above 0.5. Search: bank of the seed template and the last confident template, window of 15 % of the width around the last confident point carried through the affine; accept at NCC >= tau and a jump from the carried point of at most max(2, 1.5 x frames) % of the width; both trackers restart at an accepted point. Configs (tau 0.5, 0.65, 0.8) x (flag, 0.5) = 6, picked LOBO; 777 rows.

- base H3: hit@1 40.3 / hit@3 56.8 [35.7, 75.7]
- held-out pick: 41.8 / 58.3 [39.2, 75.9]; gain +1.5 [-1.8, +6.9], 1+/1-/6 equal
- in-sample pick (tau 0.8, flag): 42.1 / 60.5 [40.5, 78.6]; gain +3.7 [-1.8, +14.0], 1+/1-/6 equal
- other configs: gain between -0.3 and +3.2, every CI includes 0 except (0.8, 0.5) +2.2 [+0.0, +7.2], 1+/0-/7 equal
- the in-sample config accepted 21 re-acquisitions over 19 runs; 17 on visible rows, of which 10 landed within 3 % (6 of those 17 were already within 3 % under the base alone)
- Not clear of 0. The gain is concentrated in one or two bursts (6 or 7 of 8 bursts have no change).

## Timings (time.perf_counter, one process, this machine)

- Pan Diff 43.2 ms per frame (round 2 meta); KLT library 71.1 ms per frame in round 2 meta; KLT + RANSAC affine 29.6 ms library, 29.8 ms wall per frame this round (the round 2 figure was measured while other jobs ran, so the 71 ms is not a like-for-like comparison). Medians over 8 bursts.
- Per tracker step (ms, median of 20 steps per burst): M0a 0.00, M2_r4 0.10, M3 s96 3.82, M3a s96 8.39, H1 s64 6.44, H3 s32 4.32, H3a s32 4.44, T3pan 8.41, T3h2 3.86. Frame decode and the cached greys are not included.
- B2 solve and B3 search: per-burst wall times of the whole stage are in `<scratch>/point-spike3/dp.out` (99 to 214 s for 27 configs over 5 anchor sets) and `reacq.out` (3 to 111 s for 6 configs). A single wide NCC search was not timed separately.

## Strips (green = user dot or box; dark green = prop_ok)

`<scratch>/point-spike3/strips3/`: tern t2, wagtail t2, wagtail t3 (box), soccer t2. Colours: M0 white, M0a grey, M2_r4 cyan, M3 pick magenta, H3 blue, H3a red, T3pan orange, B2 solver (seed only) yellow with a filled square when it claims occluded. Looked at all four. What they show: on the tern the head dives and the fish occludes (f6, f36); every method drifts off the fish after the first occlusion or deformation and the solver sits at the seed. On wagtail t2 H3 holds for 3 frames, then the bird passes over a blurred background and the pan-cancelled prediction runs to the left of the bird. On wagtail t3 (box) the methods leave the frame at f3 and never come back (the camera pans fast). On soccer t2 the dots drift from the user's point on the head to the back of the skull (a coherent but wrong trajectory; the head rotates), and the solver claims occluded on the frames where the cheap state beats a wrong NCC.

## Caveats and unverified

- Eight bursts, 19 targets; all CIs are wide, many "no difference" statements are "cannot see a difference".
- Recovery has 19 episodes in 4 bursts; the box result has 3 bursts.
- The long run is forward only, so row counts are not comparable with round 2 (1496).
- The short-horizon secondary table was not rerun; round 2's short-horizon numbers stand, and B1 with N = 5 and N = 10 is the nearest equivalent.
- Round-2 M1 (Pan Diff box carry) is not in the round 3 tables.
- The anchors in B1/B2 are placed at the first visible truth row every N frames, which is the user clicking perfectly; real clicks have error.
- DP was run with a small grid; a tuned occluded-state model, a motion prior on speed, or richer unary terms are untested.
- The B3 acceptance, B2 candidate and affine ok rules use constants chosen once (RQ_V0 2, RQ_V1 1.5, MIN_INL 10, DP window 10 %, B3 window 15 %); they were not swept.
- Method lost-score AUC is measured on the same rows the H3 pick is scored on; the dis feature uses M2, a different tracker, so it is not circular, but the CI covers 0.57 to 0.97.
- All labels are human labels (the user's). No agent labels are used.

## Reproduce

`MAGPIE_SHARPLIB=<sharplib>/build python analysis-scripts/track/point_eval3.py <stage> --labels <scratch>/point-spike3/points.snapshot.csv --root <scratch>/point-spike2 --out <scratch>/point-spike3` with stages in the order affine, run, anchors, dp, reacq, report, timing, strips.
