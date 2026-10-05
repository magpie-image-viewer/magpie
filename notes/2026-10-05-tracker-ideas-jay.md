# Point and box tracker: ideas, evaluation critique, coherence (jay, 2026-10-05)

Design review, not a checkpoint audit. Base: main at `6b062f9` (merge of `point-spike2`). Read only; nothing was run.
Sources: `notes/2026-10-05-point-track-spike.md` (round 1), `notes/2026-10-05-point-track-spike2.md` (round 2),
`analysis-scripts/track/point_eval.py`, `point_eval2.py`, `label_points.py`, `field/motion.py`, `field/track.py`,
`af_viewer.py` (motion and track endpoints), `docs/viewer/ALGORITHMS.md`, `../sharplib/include/sharp/klt.h`,
`notes/2026-10-03-motion-klt.md`, `notes/2026-10-03-tracking-models.md`, `notes/2026-10-03-motion-tracker-parked.md`.

The user's goal, as stated: "the point was to cancel out the pan as much as we can and track the subject's path", and
"AF point as a seed is gonna be unreliable, we need to be able to target it manually on arbitrary points". So the
target is a user-placed dot (or box) on one or a few frames, carried through an offline burst.

Evidence tags: **verified** = I read the line myself; **inferred** = reasoning from the code or numbers, not run;
**unverified** = from memory (model licences in particular).

## 1. What the spike actually measures (chain map)

```mermaid
flowchart LR
  JPG[embedded JPEG] -->|tjdec.decode_gray 1/4, 1/2| G[grey cache]
  G --> PD[Pan Diff sharp_pdiff_*<br/>phase-corr pan, translation only]
  G --> KLT[sharplib KLT sharp_klt_*<br/>1/8 working scale, RANSAC affine bg]
  PD -->|steps.pan| M0[M0 pan only]
  PD -->|motion.anchor user=1 box| M1[M1 box carry]
  KLT -->|median of tracks within r| M2[M2_rN]
  G -->|numpy FFT NCC 1/2 grey| M3[M3 patch]
  M2 --> H1[H1 = KLT predict + patch]
  PD --> H2[H2 = pan + KLT residual / const-vel when < 3 tracks]
  H2 --> H3[H3 = H2 predict + patch]
  KLT -. affine a6, blobs, blob ids .-x DROP[discarded in klt_run]
```

- `klt_run` keeps `x, y, bg, ms` only; the RANSAC affine `a[6]` and the moving-point blobs and their ids are dropped
  (`analysis-scripts/track/point_eval.py:148-182`, verified).
- The pan used by M0, H2 and every "pan-cancelled" path is the Pan Diff phase-correlation translation from
  `pdiff.pkl steps[k]['pan']` (`point_eval.py:254-275`, verified), not the KLT background affine.
- M3 cuts a new template at the current point on every frame (update every frame) and pulls back toward the seed
  template only when the seed matches within `SEED_NEAR` 8 half-px with `sc2 >= 0.6` and `sc2 >= sc - 0.1`
  (`point_eval.py:362-433`, verified).
- No method coasts, re-acquires or uses a second anchor: the long-run carry steps through every frame, occluded
  ones included (`point_eval.py:468-491`, verified).

## 2. Ranked ideas

Ranking weighs expected gain on the observed failure (long-run drift, tern and wagtail near zero, no recovery
after occlusion) against cost. ms figures are per frame on top of what the spike already caches (pan, KLT, grey).

### 1. Multiple user anchors, bidirectional carry with blend

- **What.** The user clicks the target on a few frames (2-5 per burst). Each segment between two anchors is tracked
  forward from the left anchor and backward from the right one; per frame the two estimates are blended, weighted by
  distance to each anchor and by each run's confidence (fb error, NCC score, peak ratio), or the better one wins as in
  Seed Merge.
- **Why.** Every long-run failure in round 2 is drift accumulation: survival medians 7.5-14 frames, at most 37 % of
  runs reaching the end. Anchors bound the drift to half a segment. It also matches the user's own requirement
  ("target it manually on arbitrary points"). The labelling tool and the viewer already store several anchors per
  burst (`motion_anchors.json`, one per frame, `af_viewer.py:2773`, verified).
- **Cost.** Small development: two runs of an existing tracker and a merge, about 2x the tracker cost (M3 3 ms,
  H1 7-10 ms per frame), no new library code.
- **Risk.** Low. The blend can average two wrong estimates on a frame where both drift; take the better-confidence
  one when they disagree by more than the tolerance rather than the mean.
- **Test.** Simulate anchors from the existing `src=user` labels: use every Nth labelled frame (N = 5, 10, 20, 40)
  as an anchor, score the rest. Report hit@1 and survival against clicks per burst (a cost curve). Exclude anchor
  frames from scoring. Can run on the cached ctx from `point_eval2.py` with no new decode.

### 2. Offline trajectory solve: Viterbi over per-frame candidates

- **What.** Per frame, collect K candidate positions: the M2/H2 prediction, the top-k NCC peaks against a fixed
  anchor template bank (the library already returns k peaks, `field/track.py:224` `peaks`, `sharp_track_peaks`),
  the image-static candidate (zero image motion, "camera follows subject"), the M0 pan candidate, a KLT blob centre
  plus the anchor offset, and a detector box centre plus offset where boxes exist; plus one explicit "occluded"
  state. Unary cost from appearance against the bank; pairwise cost from the change of pan-cancelled world velocity
  (a smooth subject path, which is the user's stated goal); anchors are hard constraints. Solve by dynamic
  programming over the whole burst.
- **Why.** It is the offline answer to all three observed failures at once: drift (anchors and the global optimum
  stop small errors compounding), occlusion (the occluded state carries through, and the path re-enters where the
  appearance returns), and the tern/wagtail case (the image-static candidate is present every frame).
- **Cost.** Medium development (a candidate generator and a K x K DP; the harness needs a whole-burst
  `solve(ctx, anchors)` entry next to the step functions). Runtime: k-peak NCC over a wider window, about 5-15 ms per
  frame in numpy, less in `sharp_track_peaks`; the DP itself is under 1 ms per frame for K <= 16.
- **Risk.** Medium: unary and pairwise weights need tuning, which repeats the tune-on-the-judged-labels problem
  (section 3); fit the two weights LOBO only. Fails when the true position is in no candidate; include the
  propagated prediction always.
- **Test.** Same simulated anchors as idea 1; add occlusion-recovery metrics (section 3); compare to idea 1 alone.

### 3. Re-acquisition from a fixed template bank

- **What.** Keep the anchor templates (and only high-confidence updates) in a bank that never drifts. When the
  carried track flags lost (fb error, ratio, score) or the occluded state wins, search a wide window centred on the
  pan prediction, the image-static position and nearby KLT blobs; accept a return when the bank score and the peak
  ratio clear a threshold fitted on labels.
- **Why.** No method has any recovery today, so "never recovers" in the notes holds by construction. 155 `occl` user
  rows exist in the long runs; after each, every method keeps carrying the occluder or background.
- **Cost.** Small to medium; 3-10 ms on lost frames only.
- **Risk.** False re-acquisition on similar texture (the Template Tracker's documented failure: "its template scores
  as high on background as on a returning subject", `docs/viewer/ALGORITHMS.md:90`, verified). Gate by world-path
  plausibility (idea 4) and by the anchor bank, not the last template.
- **Test.** Frames-to-recover after each labelled `occl` run, recovered-within-k-frames share, false-recovery count
  (a return accepted while the label is still `occl`).

### 4. Better pan cancellation and a smoothed subject path in world coordinates

- **What.** (a) Use the KLT RANSAC affine background already computed per step (`sharp_klt_step.a[6]`, dropped in
  `klt_run`) evaluated at the point, instead of the global phase-correlation translation; this handles zoom, roll and
  the parallax of a wide pan. (b) Exclude the subject's own region from the background fit when the subject is large
  (soccer, near birds). (c) Two pan hypotheses per frame, background-follow and held-by-pan (the KLT already seeds the
  zero shift for "a subject held still by the pan", `klt.h`), scored as candidates in idea 2. (d) Offline smoothing of
  the world-coordinate path (an RTS smoother or a cubic spline over anchors and confident frames) instead of the
  one-step constant-velocity prior of H2.
- **Why.** This is literally the user's goal. The current "pan" is translation only (`field/motion.py` track result,
  verified via the code-io report and `point_eval.py:254-275`). H2 mode f uses its prior only when fewer than 3 KLT
  tracks are near the point, so "the constant-velocity prior adds nothing" (round-2 flags) tests a gate that rarely
  opens, not the value of a motion model (inferred from `point_eval2.py:137-156`).
- **Cost.** (a) is cheap: the affine is already computed, under 0.1 ms to apply; keep it in `klt_run`. (d) is under
  1 ms per frame offline.
- **Risk.** The affine fit is noisy on sky (few corners); fall back to the phase-correlation pan when the inlier
  count is low.
- **Test.** M0 with the affine pan against M0 with the translation pan, per burst; then H2 with a smoother. The
  subject-motion share per burst (tern 84 %, wagtail 93 %, tit 0 %) says where it should show.

### 5. Subject-relative coordinates

- **What.** Express the dot as a normalised offset inside a tracked subject region: the Detector Tracker box or mask
  (`field/track.py` `track(..., tracker='combined')`, which re-acquires on a detection of REACQ_CONF 0.65,
  `field/track.py:71`, verified), or, without a detector, a KLT moving-point blob or a Pan Diff blob. Then refine the
  dot with a small patch search inside the box.
- **Why.** The box is the thing that survives occlusion and re-entry today (the combined tracker has re-acquisition
  and Seed Merge); the dot inherits that. For birds the dot is usually on the head or eye, a stable offset within the
  body box for a few frames.
- **Cost.** Small for the offset (a few lines); the detector run is the cost (it already runs for the viewer's
  tracking; offline in the harness, run `track.track` once per burst with a scratch state).
- **Risk.** Wing beats and pose change the box extent, so the offset jumps; use the mask centroid and principal axis,
  not the box, and let the patch refinement correct. No detector class for some subjects.
- **Test.** Run the combined tracker seeded from the user's first box (box targets) or a detector hit containing the
  first dot, on the 8 label bursts; score the dots. Not circular: truth is the human dots.

### 6. Local similarity or affine fit from KLT tracks

- **What.** Fit a similarity (scale, rotation, shift) or affine to the KLT track displacements within radius r of
  the point (RANSAC or IRLS), apply it to the point, instead of the median translation (M2). Optionally warp the M3
  template with it.
- **Why.** Rotation and scale of the subject (banking birds, a player turning) move an off-centre dot differently
  from the median of points around it. The round-2 KLT-scaled box size did not help (IoU 75.8 vs 77.2), which argues
  that scale is not the main loss, so rotation is the open question.
- **Cost.** Under 1 ms per frame. Small development.
- **Risk.** Few tracks (fewer than 3-4) make the fit unstable; fall back to the median.
- **Test.** Paired against M2 and H1 on short horizon h=1,3,5 and long run.

### 7. Template update policy

- **What.** Update the working template only on frames where the score, ratio and fb error are all confident; blend
  slowly (alpha 0.1-0.3) rather than replace; keep the anchor template(s) as a fixed reference and take the best of
  the bank. This is the classic template-update rule (Matthews, Ishikawa, Baker 2004: update, then correct against the
  first template).
- **Why.** M3 replaces the template every frame, so a wrong step becomes the new truth; the seed pull-back is only
  within 8 half-px. This is the main driver of drift in M3 and H3 (inferred).
- **Cost.** Negligible. Small development.
- **Risk.** A strict gate freezes the template through real appearance change (wing beat); measure update rate.
- **Test.** M3 and H3 variants with gated updates; long-run survival is the measure that should move.

### 8. Appearance features robust to blur and light

- **What.** Match on a gradient-magnitude or Laplacian image, or a census or rank transform, or a small colour
  histogram back-projection as a second unary term; coarse-to-fine scale.
- **Why.** Burst frames vary in motion blur (the very thing Magpie measures) and in light as the subject turns.
  Plain grey NCC loses to blur; gradient NCC loses less to illumination; colour separates a bird from the sky.
- **Cost.** 1-3 ms per frame. The grey cache has no colour; colour needs the 1/4 RGB decode.
- **Risk.** Gradient images amplify noise at 1/2 scale on dark frames.
- **Test.** As unary terms in idea 2 or as M3 variants; per-burst paired.

### 9. Failure detection that predicts error, not occlusion

- **What.** A combined lost score: disagreement between two independent trackers (M2 against M3, which differ in
  mechanism), fb error, score, ratio, track count, fed to a small logistic fit (numpy). Target: error above 3 % on
  `vis` frames, plus `occl`.
- **Why.** The anchors (idea 1), the solver (2) and re-acquisition (3) all need a usable confidence. Round-2 AUCs are
  0.53-0.68 against occlusion only.
- **Cost.** None at runtime beyond running two trackers.
- **Risk.** Overfitting with 8 bursts; LOBO the fit.
- **Test.** Directly from `results2.pkl` (every method's per-row prediction is stored), no new run.

### 10. Learned track-any-point models (last, research only)

- **What.** A point tracker trained for the job, run on a crop around the subject at modest resolution through
  onnxruntime on CPU. Candidates: TAPIR and BootsTAP (google-deepmind/tapnet), believed Apache-2.0; PIPs++, believed
  MIT; RAFT or SEA-RAFT optical flow, believed BSD-3; LocoTrack, licence unknown. CoTracker is believed CC-BY-NC, not
  GPL-compatible, so excluded. All licences are **unverified** and need checking for both code and weights before any
  use. They output an occlusion flag per frame, which is exactly the missing piece.
- **Why.** They handle occlusion and re-entry by design, and their query-from-any-frame form fits multiple anchors.
- **Cost.** Large: ONNX export, crop logic, CPU time likely 50-300 ms per frame at useful resolution (inferred), a
  new model download path under `MAGPIE_MODELS`.
- **Risk.** Export problems, CPU speed, domain gap (small fast birds against sky), weight licences.
- **Test.** Offline in `analysis-scripts/` only, on the same labels, against ideas 1-3.

What field/ and sharplib already offer for these ideas:
- `sharp_track_match` and `sharp_track_peaks` (weighted NCC, multi-scale, k peaks), bound in `field/track.py:196`,
  `:224` (verified via code-io, signatures in the report): a C replacement for the numpy FFT NCC of M3 and the
  candidate source of idea 2.
- `motion.anchor(r, cands, user)` takes a list of user anchors as hard chain entries and runs both ways from each
  (`field/motion.py:767-780`, verified): the box-level form of idea 1 already exists in production.
- `_merge_ends` Seed Merge (`field/track.py:689`, verified): per-frame best-link merge of two tracks from opposite
  ends, the pattern for idea 1's merge.
- Combined tracker re-acquisition by detection (`field/track.py:71-72`, `:523-538`, verified): the box layer for
  idea 5.
- sharplib KLT (`klt.h`, ABI struct ids in `core.h`): affine background and moving blobs, not bound in field/.

## 3. Evaluation critique

Can the harness see the benefit of these ideas? Mostly not, as built.

- **Short horizon is a one-step accuracy test.** Every `vis` row is a reseed from truth (`point_eval2.py:291-311`), so
  h=1,3,5 measures step error and cannot see drift control, re-acquisition, anchors or a whole-burst solve. It is the
  basis of the LOBO parameter choice, so configurations are picked for a property the long run does not reward.
- **Survival credits no recovery.** It stops at the first frame above 3 % (`point_eval.py`, carry). Re-acquisition and
  anchors show nothing on it. "Methods never recover" is true by construction: none has a recovery mechanism.
- **Missing metrics.** Frames-to-recover after occlusion, share recovered within k frames, false recovery during
  `occl`, hit@1 against clicks per burst (anchor cost curve), and error on frames between anchors.
- **Missing baselines.** (a) Image-static (the dot stays at the same image position): for tern and wagtail the
  photographer follows the subject, so this may beat M0 there. (b) Oracle best-of-methods per row, from the stored
  predictions, as an upper bound on any selector or solver. (c) Anchors-only linear interpolation in world
  coordinates as the floor for idea 1.
- **Pooled long-run hit@1 is weighted by run length** and, given no recovery, is close to a survival measure; report
  per-run and per-burst medians beside it.
- **CIs over 8 bursts (3 for boxes) are fragile.** A percentile bootstrap over 3 clusters can draw the same burst
  three times; the box and held-out CIs (for example `[-34.2, -10.9]` over 3 bursts) should not be read as
  significance. Add per-burst sign counts ("better on 6 of 8 bursts").
- **Selection bias from excluding `prop_ok`.** `prop_ok` rows are frames where the Pan Diff proposal was right and the
  user confirmed it; dropping them removes frames that favour M1 and M0, which biases those two down, most in the
  held-out set (new rows labelled with proposals shown). Report `src in {user, prop_ok}` as the main truth (both are
  human-confirmed) and keep `prop` out.
- **Tuning on the judged labels.** Round 1's sweep was tuned on the clicks it was scored on; round 2 fixed that with
  LOBO, but LOBO picks by short-horizon hit@1 and then the long run reuses those picks. Any idea with weights (2, 3, 9)
  must be fitted LOBO on the long-run measure.
- **Tolerance.** 1 % of width (82 px) is not tied to the subject or to the measurement zone; a small far bird may be
  under 82 px wide, so a hit can be off the bird. Add a tolerance relative to the target box or the AF zone size.
- **Lost-flag AUC targets the wrong event.** Positives are `occl` and negatives `vis` (`point_eval2.py:965-986`,
  verified). A useful flag predicts tracking error; score error > 3 % on `vis` frames as positives too.
- **Timing table omits the KLT and pan cost.** It excludes the cached KLT and Pan Diff steps (round-2 note line 87);
  round 1 measured them at 15.6-156.9 ms (KLT) and 38.5-90.2 ms (Pan Diff) per frame, which dominate any patch cost.

Misleading points in the round-2 headline and the brief:
- The long-run gain attributed to the hybrid comes from the patch: M3 alone gives 39.2 and H3 40.8;
  H[L] - M3[L] is -2.5 [-15.8, +7.9]. "H3 41 % vs KLT 28 %" is a patch-vs-KLT result, not a hybrid result.
- H3 is built on the H2 prediction (pan plus KLT residual), not the KLT prediction (`point_eval2.py:137-156`).
- The round-2 note line 12 says M1 is "pan + KLT local vector"; the code carries the box with Pan Diff through
  `motion.anchor` as in round 1 (`point_eval2.py:13`, `:222-234`, verified). Mismatch in the note.
- "H2 adds nothing" tests a fallback gate (fewer than 3 tracks), not a motion prior (see idea 4).

## 4. Coherence with the runtime

Severity per the checkpoint scale: break, mismatch, drift, debt.

- **debt — KLT has no field/ binding.** The only ctypes binding is in `analysis-scripts/track/point_eval.py:80-145`
  ("layout of the old magpie branch motion-klt"), with hand-copied struct layouts that do not go through
  `imgapi.check_struct`; `grep sharp_klt field/` is empty (verified). Any runtime use needs a binding in field/ with
  `check_struct` on the `SHARP_STRUCT_KLT_*` ids, a `hasattr` probe (CLAUDE.md, sharplib section), and ALGORITHMS.md
  rows (rule 11). Fix: bind in field/ when (and only when) a runtime point tracker is approved.
- **drift risk — two pan definitions.** Pan Diff's phase-correlation translation and the KLT RANSAC affine background
  are both "the pan". A point tracker that uses the KLT affine (idea 4) must name it separately in ALGORITHMS.md and
  not change Pan Diff's `pan` field. Fix: one named "Background Fit" glossary entry if adopted.
- **mismatch-to-be — a viewer point anchor is snapped to a box.** `POST /api/motion/anchor` with `point` stores a box:
  the smallest Pan Diff blob containing it, else the frame's subject box, else a box 1/12 of the width
  (`af_viewer.py:4555-4561`, verified); `manchors_of` returns boxes only and drops `kind`
  (`af_viewer.py:2792-2803`, verified). A point tracker that reuses this store would lose the clicked position.
  Fix: store the raw point beside the snapped box (`pt: [x, y]`) and keep `kind`; reuse the same file, Ctrl+click,
  `u` and Shift+U rather than a second anchor store.
- **reuse — Seed Merge and User Anchor.** Bidirectional carry exists twice already: `motion.anchor` runs both ways
  from each user anchor (`field/motion.py:767-780`), and `_merge_ends` merges a far-end track per frame by link
  quality (`field/track.py:689-700`). A point tracker should reuse the merge rule (best link, then nearer seed) for
  consistency.
- **reuse — Anchor Zone and Mask Check.** Both take "the single AF box" as the anchor (ALGORITHMS.md glossary). A
  user dot track is the natural replacement anchor for frames with an unreliable AF point, which is the user's stated
  reason. Plan the hand-off when a runtime tracker is designed.
- **known failure, same mode.** ALGORITHMS.md:90 documents that the Template Tracker never re-acquires because its
  template scores as high on background; the spike's M3 shows the same behaviour. Ideas 3 and 7 address it in both.
- **debt — ALGORITHMS.md table defects** (verified):
  - lines 95-97: rows for Pan Diff, Detector Anchor and User Anchor written in switches-table form sit inside the
    glossary, duplicating the real glossary rows at 100-102;
  - the switches table has no rows for Pan Diff, Detector Anchor or User Anchor (only Motion Seed, line 328);
  - line 291, Region Crawler in the switches table, repeats the glossary text instead of a switch;
  - line 279, Sensor Optics, has 4 cells;
  - sharplib's KLT ("Point Trails and Motion Blobs (prototype)") has no entry, which is fine while it is research-only
    and must change before any runtime use.
  Fix: move rows 95-97 to the switches table and correct 279 and 291.
- `field/track.py` `VERSION = 't9'`, `TRACKERS = ('combined', 'classic', 'crawl')` (line 77, 81): a new point tracker
  that changes tracked boxes or levels bumps `VERSION` (rule 9 analogue); `motion.MOTION_V` 6 for Pan Diff results.

## 5. Not checked

- No runs: every number above is from the two spike notes; ms estimates for new ideas are inferred.
- Model and weight licences for TAPIR, BootsTAP, PIPs++, LocoTrack, RAFT, SEA-RAFT and CoTracker are from memory and
  unverified.
- `point_eval2.py` beyond line 360 was read only in the report-stage parts cited (choose, AUC).
- The viewer page side of User Anchor (`viewer/index.html` around 6766 and 9698) was located, not traced.
- No woodpecker run; nothing here needed runtime confirmation.
