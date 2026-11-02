# Magpie backlog of work left open in the notes

> **Historical inventory, not a current work queue.** Built on 2026-10-13 and extended through 2026-10-15; individual
> statuses, versions, code paths and estimates below may be stale. The owner reviewed the separately parked efforts on
> 2026-11-03 and retained only Pan Diff / Motion Seed for possible follow-up. This does not decide the other items in
> this inventory. See [current status](../docs/STATUS.md) and the review below before using an old entry.

Built 2026-10-13 from `magpie/notes/*.md` (2026-09-30 to 2026-10-13, plus the older AF and park1 reports and `notes/eagle/KNOWLEDGE.md`).
Each item was checked against later notes, the git log (`git -C magpie log`, `crxfast` log), `field/`, `viewer/`, `af_viewer.py` and `docs/viewer/ALGORITHMS.md`.
Items that were done, superseded or refuted are not listed; they are counted per note in the last section.

Status values: open (nobody has decided against it), parked-with-reason (the user or magpie parked it), unclear (the record does not settle it).
Size: S under half a day, M a day or two, L several days or needs new data or user time.

Evidence caveat: I read the "next / open / parked / not done / unverified" sections and grepped the rest. Where a status says "checked", I grepped the code or log; otherwise it comes from the notes alone.

## Review, 2026-11-03

The numbers below refer to the numbered entries in each original section. **Historical** means that the old task or
its proposed implementation is no longer a current description; it does not prove that the underlying problem was
solved. **Unverified** means the present review did not establish the outcome, not that the work is still open.
Current functionality and the separately parked-effort decision are in [STATUS.md](../docs/STATUS.md). This is a
documentation and code review, not a fresh run of the original experiments, platform tests or owner's ratings.

| Section | Review |
|---|---|
| Pair Rating / rating tools | **1:** Pair Rating is still a separate experimental page and Split Compare is a viewer mode; integration remains a proposal, not a demonstrated defect ([status](../docs/STATUS.md), [keys](../docs/viewer/KEYS.md)). **5:** the old D0 investigation reported fitted values, but whether that proposal reached the present pipeline is unverified. **6, 10, 12:** merged11, old custom weights and the old level-cut plan are historical; don't apply their numbers to the current level. **13:** the proposed single-frame blind rater is no longer planned; pairs do not replace absolute grades ([pair evidence](../docs/sharpness_algorithms/pair-ratings.md)). **2-4, 7-9, 11, 14-15:** completion or applicability is unverified; Subject pair validation is a separate question, not proof about the old AF-pair task. |
| Sharpness models & fusion | **2:** the proposed exponential motion penalty is not the shipped policy; confirmed smear now caps the level ([status](../docs/STATUS.md)). **3:** the old JPEG-matching score plan conflicts with the current one-shot score; burst readings are advisory. **6:** the old Edge Gated Cross runtime-switch plan is historical; its remaining research code is not proof of a current runtime path. **11:** Subject scoring now uses the Subject ROI and current Fusion chain; the old Subject Score plan is historical. **12-13:** Defocus Map and JPEG-guided masks are no longer planned. **14:** Noise Gate was retired, so its auto-calibration plan is stale; this does not prove all camera noise calibration questions are answered. **16, 18:** old level cuts and named algorithm-approval list cannot be applied unchanged. **1, 4-5, 7-10, 15, 17:** outcome or present relevance is unverified. |
| Subject / tracking | **1:** the old Part Stage Subject-rating plan predates the whole-subject ROI; current Subject levels have not yet been measured against pair ratings. **2, 5:** all-RAW detector input and TAPIR are no longer planned. **4:** Pan Diff and Motion Seed exist experimentally; the old automatic detector-seeding path and its latency remain a possible follow-up, requiring a new baseline. **6:** Crawl is deprecated and hidden, not an ordinary selectable tracker ([status](../docs/STATUS.md)). **11:** B1/B2 were recorded fixed in the [2026-10-13 review](2026-10-13-backlog-status-review.md), though that does not rule out a later regression. **3, 7-10, 12:** old experiments, export failures and alleged tracking defects require revalidation; they are not established current bugs. |
| Motion | **7-8:** Press Mark and `BurstShotNumber` parsing are implemented, and the latter is used for burst grouping ([precap](../field/precap.py), [burst](../field/burst.py)); this does not prove multi-card, Windows or other-format coverage. **1-6:** the old physical checks, data requests and Pan Diff gaps have not been independently re-established here. In particular, Pan Diff estimates pan today; that alone does not validate the proposed field test. |
| RAW view / perf | **5, 11:** experimental full RAW view exists, but the proposed fit-size pruned preview and all-RAW detector/tracker workflow are not established as shipped; the latter is no longer planned. **8:** camera-style lens correction remains absent; the default Exposure Tone replaced the old globally fitted Matched Tone, which remains available ([RAW render](../field/rawrender.py)). **1-4, 6-7, 9-10:** overlap, buffers, decoder parallelism, neighbouring RAW-render prefetch, LL-only output, file size and cross-platform tests need fresh verification. Prefetch of other viewer images is not proof of neighbouring RAW-render prefetch. |
| UI | **3:** mixed historical debt: marks now carry a frame identity ([marks](../af_viewer.py)); the old gated-cross runtime path and its cache claim need re-evaluation, and `PRUNE_HF` is still used. **5:** the near-square `box_kind` heuristic is still present ([burst](../field/burst.py)). **6:** the folder tree deliberately does not traverse symlinked directories ([guide](../docs/viewer/USER-GUIDE.md)); the other ideas are not verified here. **7:** the old FastStone findings were recorded as superseded by a UI replacement. **1-2, 4:** specific display and platform test coverage is unverified. |
| Infra / tooling | **2:** the original task was dropped by its gate in the [2026-10-13 review](2026-10-13-backlog-status-review.md); later, crxfast gained native CR3 opening without LibRaw at runtime ([status](../docs/STATUS.md)). **4:** already recorded as deleted. **7:** native crxfast metadata parsing now replaces the planned Python parser in the normal CR3 path, with an exiftool fallback ([fastmeta](../field/fastmeta.py)). **9:** the fa4-era migration/refit plan is historical. **1, 3, 5-6, 8, 10:** the old Windows pool claim, worker lifetime, hard-coded paths, platform coverage, permissions and research handoff need separate checks; Windows and the NVIDIA/DirectML detector paths remain documented as untested ([Windows](../docs/getting-started/WINDOWS.md), [detector](../docs/getting-started/DETECTOR.md)). |
| Capture / data | **1-3:** later focus-stack and noise studies exist, so the blanket “not shot/untested” wording is stale; completion of each original capture and cross-body validation is unverified. **8:** `BurstShotNumber` and `PowerOnTime` now affect burst grouping, and several other tags are extracted; that does not establish all proposed uses ([burst](../field/burst.py), [metadata](../field/fastmeta.py)). **4-7, 9-10:** AF research, field capture, distance lag and ORF-data claims require separate checks; item 10 is a caveat rather than an implementation task. |
| Later QA and research addenda | Old weight-set and Noise Gate follow-ups predate their removal; don't treat them as present controls. The Compare button still lacks `aria-pressed` in its markup ([viewer](../viewer/index.html)); the old narrow-screen wrap needs a fresh visual check. Pair anchors still blur Bayer planes separately ([pairs](../field/pairs.py)); the magnitude and importance of the proposed quincunx bias remain unverified. Alias overlay/alignment, registration quality and throughput, AutoSubject freeze, and hidden-tab timing need fresh tests; the old reports alone do not establish current failures. |

---

## Pair Rating / rating tools

1. **Integrate Pair Rating into the main viewer and merge the split-compare feature into it.**
   Today Pair Rating is a separate experimental page (`viewer/pairs.html`, `field/pairs.py`) and Split Compare is a viewer mode (key `q`). The idea is one comparison surface inside the viewer that serves both rating and looking.
   Source: user, 2026-10-13. Status: open (future). Size: L.

2. **Finish rating the Pair Rating set.**
   About 35 bursts with 360-430 registered frames are left, 2000-2400 picks, 2-3 hours of the user's time at pr5 pace.
   Source: `notes/2026-10-13-pair-rating-check-2.md` section 7. Status: open (needs the user). Size: L.

3. **Re-rate burst b34 under the current pipeline.**
   This is the open test of the exposure gain and the content gate (c1 above 0.3 expected). pr6 shipped without it.
   Source: `notes/2026-10-13-pair-rating-check-2.md` section 8 item 5. Status: open. Size: S.

4. **Refit the sharp/slight boundary on the pair scale after 20 graded bursts.**
   LIMITS stay 1.5 / 3 / 6 px for now (pr6 kill test). If the user's boundary stays near 3 px, the Blur Scale's first limit is too strict against his own grading.
   Source: `notes/2026-10-13-pair-rating-check-2.md` section 8 item 6. Status: open (waits for data). Size: M.

5. **Fitted per-burst D0 instead of `D_BASE = 0`.**
   Profile likelihood over D0 of 0.5-6 px per burst, as in the prototype `profile`. pr5 chose the base by machine reading but I found no commit that fits D0.
   Source: `notes/2026-10-13-pair-rating-early-check.md` section 6 item 3. Status: unclear (pr5 partly covers it). Size: S.

6. **Build a focus ground truth from the pairs and compare it with the merged11 levels.**
   Both pair-rating checks end with "merged11 levels for these frames: not done". Frames marked motion (key M) must be excluded or labelled separately.
   Source: `notes/2026-10-13-pair-rating-check-2.md` sections 8-9. Status: open. Size: M.

7. **Measure the user's discrimination step W and whether 1.5 px is visible on 100 % crops.**
   Needs capture Set 1 with known blur pairs. Calibration pairs gave a first W75 of about 10 % in disc size; the known-pair test is still missing.
   Source: `notes/2026-10-12-sharpest-region.md` section 10, `notes/eagle/KNOWLEDGE.md` section 6. Status: open (needs capture). Size: M.

8. **Motion vs defocus on the pair scale.**
   Motion frames land on the same axis as slight defocus (burst 7, burst 35). The directional G1 x G2 test was inconclusive with 5 frames; it needs a burst with known motion.
   Source: `notes/2026-10-13-pair-rating-check-2.md` section 6. Status: open (needs data). Size: M.

9. **Presentation-limited judgements (b23, frame 0854).**
   The early check says to treat them as presentation-limited. No later note says whether they were excluded from the fit.
   Source: `notes/2026-10-13-pair-rating-early-check.md` section 6 item 8. Status: unclear. Size: S.

10. **Sensor-limited level defaults: strict preset and px readout.**
    The user wants ratings strict and anchored to the sensor (memory `sensor-limited-sharpness`). Eagle proposed defaults 0.75 / 0.45 / 0.10, presets strict 0.82 and lenient 0.67, and each sharp cut shown in px through a Blur Estimate. Checked: the Model Weights page lets the user save cut sets, but `field/merged.py` `LEVELS` is still 0.67 / 0.34 / 0.10 (merged11 refit) and no Blur Estimate readout exists.
    Source: `notes/2026-10-12-burst46-diagnosis.md` sections 6-8. Status: open (needs the user's decision on the default). Size: M.

11. **Subject veto switch (p = min of AF box p and Subject Fusion p), default off.**
    Eagle measured it as acceptable (854 set -0.008 [-0.050, +0.010], near-miss -0.004) and as the fix for burst 46 frames 0962 and 0963. Checked: no such switch in `field/` or `viewer/`.
    Source: `notes/2026-10-12-burst46-diagnosis.md` section 7 D3. Status: open. Size: S.

12. **Refit the Blur Estimate LOBO on v2 grades; collect 30+ v2 soft and very soft grades.**
    Needed before the Slight and Soft limits can be given in px.
    Source: `notes/2026-10-12-burst46-diagnosis.md` section 9, `notes/eagle/KNOWLEDGE.md` section 6. Status: open (needs grades). Size: M.

13. **Blind rater for unrated frames.**
    About 150 random unrated frames across ISO bands, one crop per frame under a random id, Soft / Mid / Sharp, then Spearman and AUC per reading with burst bootstrap CIs.
    Source: `notes/2026-10-07-blind-rater-parked.md`. Status: parked (user: "for later"; Pair Rating now covers part of the need). Size: M.

14. **Blind folders still show AF settings** (TS, A/D, case, AF area) in headers, info panel, status bar and strip. A rater could be unblinded.
    Source: `notes/VIEWER-HANDOFF.md` open item 1. Status: unclear (older note; the blind-folder hiding commits since may cover it). Size: S.

15. **Eye-label gaps in the park1 box study.**
    A blind second rater on the S3 takeoff loss classes, and a larger inter-rater check of `box_on_bird` (kappa 0.96 over 25 frames).
    Source: `notes/FIELD-PARK1-BOX.md` section 12. Status: open (low priority; needs the user's time). Size: M.

## Sharpness models & fusion

1. **Burst verdict cut at high ISO.**
   The `es_rel >= 0.75` burst verdict calls every frame of park30sep b34 (ISO 12800) sharp. Open question: scale the cut with the burst's es_rel spread or the noise band.
   Source: `notes/eagle/KNOWLEDGE.md` section 6, `notes/2026-10-12-capture-protocol.md` section 1.2. Status: open. Size: M.

2. **Motion penalty in the Fusion p.**
   Proposal: p' = p * exp(-max(0, px - 10) / 30) when `blur_tiles >= 3`, with a "capped by motion blur" note on the level row. The user said smeared frames should not show as sharp. Checked: nothing in `field/merged.py` applies it. AUC does not improve (the reading sees only part of the motion tags), so it is a user-visible policy choice.
   Source: `notes/2026-10-11-motion-into-fusion.md`. Status: open (waits for adoption decision). Size: S.

3. **Burst-aware RAW feature that matches the JPEG within-burst information.**
   The RAW box as measured is the limit for within-burst ranking.
   Source: `notes/2026-10-11-merged10-fix.md`. Status: open. Size: M.

4. **Low-ISO false sharp in the spectral reading (round 3, n 14).**
   Cause not separated: texture energy, sharpening-free RAW detail on soft subjects, or zone-vs-subject mismatch. Capture sets at ISO below 1600 are the way to test it.
   Source: `notes/eagle/KNOWLEDGE.md` section 6. Status: open (needs data). Size: M.

5. **Smear Ellipse / noise-free G1 x G2 increment as a motion reading.**
   Test on the 97 human Motion tags; kill if AUC does not beat 0.690. Smear Ellipse on real labels is still the open question; the static-stack null passed.
   Source: `notes/2026-10-12-raw-signal-for-algos.md` section 5, `notes/2026-10-11-smear-ellipse-eval.md`. Status: open. Size: M.

6. **Edge Gated Cross follow-ups (S1 split-green steepness, S2 edge-gated v1).**
   Reverted from the rating pass on 2026-10-10 and kept behind `MAGPIE_RAW_GATED_CROSS`, off by default. The open question is whether it fixes flat-background tiles; the spike result was mixed.
   Source: `notes/2026-10-07-spike-s1-handoff.md` section 6, `notes/2026-10-10-egc-fb-spike.md`, `notes/2026-10-10-checkpoint-gemini-logic-review.md`. Status: parked-with-reason (user-approved revert; study only if eagle asks). Size: M.

7. **Per-body blue gain g_B and per-plane noise thresholds.**
   Add g_B as a per-body constant (pooled over a folder) or sqrt(b_B / b_G) per frame; z is 5-8 % too high today. Low priority.
   Source: `notes/2026-10-07-blue-channel-noise.md` section 4. Status: open (low priority). Size: S.

8. **NOISE_A table versus per-frame a.**
   Within-band neutral in preview; needs a Fusion refit with the kill criterion of the 2026-10-07 design note. Per-body a ranges disagree between the R1 probe and the v2 spike.
   Source: `notes/eagle/KNOWLEDGE.md` section 6. Status: open. Size: M.

9. **One common green black for G1/G2 features at low signal.**
   On the R1 the strip G2-G1 is +2 to +6 DN while the image G1-G2 is about 0. Untested proposal; test before adopting it in RAW Detail v2.
   Source: `notes/2026-10-06-r1-cross-type-probe.md`. Status: open. Size: S.

10. **Real RAW-edge misfit of an erf (chi2r 3-4).**
    Cause (PSF shape, OLPF, neighbours) not separated.
    Source: `notes/eagle/KNOWLEDGE.md` section 6. Status: open (research, low priority). Size: M.

11. **Subject Score with tile count and Focus Map.**
    Approved on 2026-09-30 and parked. Checked: `SUBJECT_COEF` still has five coefficients, but Subject Fusion now supplies the Subject-mode headline and the Subject Score is secondary, so the original problem (sharp stack frames below the AF box) is largely bypassed.
    Source: `notes/2026-09-30-subject-next-tiles-focusmap.md`, `notes/2026-09-30-handoff.md` item 1. Status: unclear (probably superseded). Size: M.

12. **Defocus Map, to be revisited the week of 2026-10-12.**
    Idea from the user: use a relative blur map as an input to subject / foliage masking, not as a distance readout. Excluded from rating by the user. Code stays in `field/defocus.py`, `field/defocusview.py`.
    Source: `notes/2026-10-07-defocus-map-parked.md`, `notes/2026-10-08-defocus-parked.md`. Status: parked-with-reason (distance swings of a metre; user wanted a revisit this week). Size: L.

13. **JPEG-guided RAW masks.**
    Detect edges and textured tiles in the JPEG, measure in the RAW. The user suggested adapting it by integrating JPEG conversion into crxfast.
    Source: `notes/2026-10-07-jpeg-guided-masks-parked.md`. Status: parked-with-reason (user, 2026-10-07). Size: L.

14. **Noise Gate auto-calibration for other settings and bodies.**
    Rate a few hundred frames of another setting or body and check the threshold against a sweep; run calibration with the numpy backend so it does not need sharplib.
    Source: `notes/NOISE-GATE-AUTO.md` "Next steps". Status: open. Size: M.

15. **Variance-stabilising tone for the library grey.**
    Expected gain small, not tested. Fixed deconvolution before energy ratios was judged not worth it.
    Source: `notes/2026-10-12-raw-signal-for-algos.md` section 5. Status: parked-with-reason (small expected gain). Size: S.

16. **Level cuts on another body and a second label source.**
    The merged11 cuts were fitted on one body and one label source.
    Source: `notes/2026-10-07-level-cuts.md`. Status: open (needs data). Size: M.

17. **Library View grain thresholds and guessed bar ranges.**
    The "grain dominates" cuts (0.4 / 0.5 / 1.0 x expected grain) come from synthetic grain; several bar ranges are faint guesses to calibrate on rated frames.
    Source: `notes/2026-09-30-handoff.md` items 2-3. Status: unclear (Library View changed since). Size: S.

18. **Approval record for "(proposed)" algorithms that run by default** (RAW Edge Width in Fusion, Nearest Subject, Noise Anchor, Anchor Zone, Subject Fusion).
    CLAUDE.md rule 11 says "(proposed)" until approved; no note records approval. Either record it and drop the tag, or amend the rule.
    Source: `notes/2026-10-10-checkpoint-post-gemini-rework.md` R-1. Status: open. Size: S.

## Subject / tracking

1. **Part Stage on human-graded sets.**
   Eye found on 57 % of bird frames (median 1.16 eye-box units); person eye hit rate unmeasured; rating effect not measured because the people card and live ratings were not available. A bird-eye model replaced the classic detector since, but the rating effect is still unmeasured.
   Source: `notes/2026-10-11-part-stage-eval.md`, `notes/2026-10-11-bird-eye-model.md`. Status: open. Size: M.

2. **Detector recall on RAW renders.**
   YOLO11m-seg was trained on processed photos; recall on RAW renders is unmeasured. Step 2 of the parked full-RAW-pipeline plan.
   Source: `notes/2026-10-11-raw-pipeline-parked.md`. Status: parked-with-reason (user: "park that for now"). Size: M.

3. **Unified Target Tracker (`parked/target.py`).**
   Reverted from the default T route on 2026-10-10; to return only when it measures like the other trackers.
   Source: `notes/2026-10-08-unified-tracker-architecture.md`, `notes/2026-10-10-checkpoint-gemini-logic-review.md`. Status: parked-with-reason (no measurements). Size: L.

4. **Motion tracker with Pan Diff target.**
   Bad on the 10 s warm rule for every burst measured. Shipped parts: Pan Diff overlay, Detector Anchor, User Anchors, Motion Seed. Not shipped: tracker, no filmstrip marker for anchored frames, set 0340 has no chain.
   Source: `notes/2026-10-03-motion-tracker-parked.md`, `notes/2026-10-03-pdiff-da.md`. Status: parked-with-reason (latency). Size: L.

5. **TAPIR as a crop refiner on the iGPU, only on low-confidence frames.**
   Open items: the causal-W 0.3 % hit@1 result is probably a bug; TAPNext++ never scored; pan-only crop variant. Scratch of 22 GB deleted.
   Source: `notes/2026-10-06-tapir-parked.md`. Status: parked-with-reason (accuracy and cost; user decision 2026-10-06). Size: L.

6. **Crawl Tracker stays experimental ("parked" label).**
   Open point: whether it stays at all after it lost to the Detector Tracker on a non-independent reference.
   Source: `notes/2026-10-03-tracking-models.md` section 6, `notes/2026-10-06-crawl-track.md`. Status: parked-with-reason. Size: S.

7. **INT8 export script for the Fast CPU detector path, and the broken `tools/det_export_ncnn.py` for s and n models.**
   The tool fails with "unexpected graph: no 3-input Concat cat_22" on s and n; `model_tag` shows `+fast` even when INT8 is missing.
   Source: `notes/2026-10-03-tracking-models.md`, `notes/2026-10-10-det-speed-spike.md`, `notes/2026-10-05-imgcore-handoff.md`. Status: open (not re-checked in code). Size: S.

8. **Two pose models and their filter words.**
   Open point: remove them. `yolo11s-pose.onnx` was deleted locally; the filter words were not checked.
   Source: `notes/2026-10-03-tracking-models.md` section 6. Status: unclear. Size: S.

9. **Tracker detector missed three sharp birds** (park1 R52_0732, field0925 R52_4757 and R52_6742), so the no-bird cap hit them.
   Check threshold, search window around the AF box, input size.
   Source: `notes/HANDOVER.md` open model questions. Status: unclear (older note, detector changed since). Size: S.

10. **Zone-aware tracking drift at frame 524 of burst 0489 not investigated; size chain only tested as an option.**
    Source: `notes/2026-10-03-pdiff-da.md`. Status: unclear (Pan Diff work parked). Size: S.

11. **Follow target versus Rating mode.**
    Recommendation (c): move the Follow switch to the View group with its own icon; fix B1 and B2 follow-logic bugs. Whether B1/B2 and (c) landed is not recorded; the UI was replaced by `e08a9e7` after it.
    Source: `notes/2026-10-05-checkpoint-follow-vs-rating.md` section 7. Status: unclear. Size: S.

12. **Part Stage and Subject veto on "wrong part".**
    The automatic wrongpart level is off since 2026-10-10 (user decision); an outline-soft-head case ("crisp outline, soft head passes") needs a head-region measure, which Part Stage now partly provides.
    Source: `notes/HANDOVER.md`, `field/cppmodel.py:96`. Status: unclear. Size: M.

## Motion

1. **Blur Meter check E3: physical prediction from box displacement between frames.**
   The independent check that the rook reads right; skipped in round 2 and never run.
   Source: `notes/2026-10-04-motion-blur-rating.md` "Next work". Status: open. Size: M.

2. **Split large defocus from motion** (frames 0135, 2293, 2299) and gather more real slow-shutter flying bursts.
   Only one real flying slow-shutter burst exists. Sharp frames read a 5-11 px floor on small tiles.
   Source: `notes/2026-10-04-motion-blur-rating.md`, `notes/2026-10-11-motion-into-fusion.md`. Status: open (needs data; capture Set 5). Size: M.

3. **Panning versus static-camera pair at 1/500 on the same bird** for a field check of motion blur.
   Source: `notes/AF-FIELD-TOOLS.md` open issue 2. Status: open. Size: M (needs shooting).

4. **Global-shift estimate on the preview** to separate panning from a subject moving elsewhere (frozen-box false positives, precision 0.64 on the screen).
   Source: `notes/AF-FIELD-TOOLS.md` open issue 4. Status: open. Size: M.

5. **KLT / Pan Diff gaps.**
   No near-static-background burst evaluated; pan329 gives false blobs; Windows and MSVC builds not run; ASAN and SIMD track counts differ.
   Source: `notes/2026-10-03-motion-klt.md`. Status: open (low priority). Size: S.

6. **Smear cap for exposure and focal length** (`omega_max t f / p`) in the Smear Ellipse and Blur Meter cap.
   Cap matched to V_MAX at 500 mm; unverified on other lenses.
   Source: `notes/2026-10-11-smear-ellipse-eval.md`. Status: unclear. Size: S.

7. **Pre-capture press mark: more cards and the Windows read path.**
   Only one card tested; offsets are +-1 frame; `os.pread` fallback untested; ORF and JPG get no values.
   Source: `notes/2026-10-04-precapture-press-mark.md`. Status: open. Size: S.

8. **Pre-capture frames cannot be flagged from the maker note.** BurstShotNumber, PowerOn times and file numbers might mark them; not checked.
   Source: `notes/r5m2-maker-note-tags.md` "Later use", `notes/AF-FIELD-TOOLS.md` open issue 3. Status: open. Size: S.

## RAW view / perf

All numbers from `notes/2026-10-12-raw-view-perf.md` (checked: none of the "next ideas" appears in the crxfast or magpie log; the viewpass denoise and threaded JPEG encode did merge).

1. **Overlap decode with render and encode** (row-progress signal from crxfast). Expected -15 to -25 ms on full. Status: open. Size: M.
2. **Overlap file open and dark-strip measure (`rawcrop.info`, 13 ms) with the decode** by splitting the crxfast API. Expected up to -9 ms. Status: open. Size: M.
3. **Caller-owned output buffers** for RGB and JPEG bytes. Expected -2 to -5 ms. Status: open. Size: S.
4. **Intra-plane parallelism in the CRX entropy decoder** (35 % of samples, scales 2.15x from 1 to 8 threads). The bitstream may not allow it; a code-hawk run with a bit-identical contract would tell. Status: open (gain unknown). Size: L.
5. **Fit-size RAW preview** (pruned decode, 2x2 binning, encode at 1620 px, about 35 ms estimated, not measured). Status: open. Size: M.
6. **Server prefetch of neighbouring frames' RAW renders.** Costs 10-25 MB per cached JPEG. Status: open. Size: M.
7. **LL-only crxfast output** (1/4 and 1/8 scale planes without demosaic) for trackers, Pan Diff, detector and Focus Map. Decode cost not measured.
   Source: `notes/2026-10-12-raw-signal-for-algos.md` section 5. Status: open. Size: M.
8. **RAW render tone, colour and lens corrections.** One global exposure constant (ISO 400 renders about 16 % darker than the camera JPEG), no picture style, no lens corrections.
   Source: `notes/2026-10-12-raw-view-perf.md`, `notes/2026-10-11-raw-pipeline-parked.md`. Status: open. Size: M.
9. **File size of RAW renders** (6.7-25 MB at q92). The viewpass denoise merged; whether it cut size is not recorded.
   Source: `notes/2026-10-12-raw-view-perf.md`. Status: unclear. Size: S.
10. **Windows / MSVC / macOS builds** of the JPEG export (libjpeg-turbo from vcpkg), of viewpass, and of imgcore's pool; plus libjpeg-turbo other than 3.2.0. Status: open. Size: M.
11. **RAW view as the primary view** (pruned at fit, full or Wiener at 100 %, JPEG for thumbnails) and RAW detection and tracking.
    Source: `notes/2026-10-11-raw-pipeline-parked.md`, `notes/2026-10-11-raw-first.md`. Status: parked-with-reason (user, 2026-10-11; Shift+S RAW view exists as an experiment). Size: L.

## UI

1. **Library View follow-ups from 2026-09-30.**
   Card colours are accents, no layer emphasis on card hover, narrow and portrait layouts and blind mode not exercised by script, loading message still on the image.
   Source: `notes/2026-09-30-handoff.md` item 2. Status: unclear (Library View changed on 2026-10-11 cleanup). Size: S.

2. **UI polish items verified only headless.**
   Full-screen re-entry in a real browser, full screen on Windows and macOS, mask hatching on bright subjects, blind mode in full screen at 1280x800.
   Source: `notes/2026-10-05-imgcore-handoff.md` Next steps 3. Status: open. Size: S.

3. **Post-Gemini checkpoint debt that remained open.**
   - D-1: absolute path in `tools/visualize_raw_algos.py:699` (checked, still present) and in `analysis-scripts/track/` scripts (rule 3).
   - D-5: dead "RAW Detail · Edge Gated" rows (`raw_gated`, `raw_gamma`, `raw_mask_px` not in `FRAME_COLS`; checked, still absent) and γ called "coverage".
   - D-6: RAW Mask layer offered on every CR3.
   - D-7: `PRUNE_HF` / `plane_mask` leftovers.
   - D-10: marks keyed by folder and file name only (a wrapped counter inherits old marks).
   - D-11: `Ratings.history` without caller (checked, still unused).
   - D-14, D-15, D-16: USER-GUIDE rows for Auto-advance and Dock, "Author: jay" on Gemini notes, a stale comment.
   - Cache signature lacks `GATE_V` / `raw_gv` (mixing rows when the gated switch changes).
   Source: `notes/2026-10-10-checkpoint-post-gemini-rework.md`. Status: open. Size: M in total.

4. **Untested viewer cases.**
   Access from another LAN device, portrait frames, Case Auto bursts, error row display, long-run memory.
   Source: `notes/VIEWER-HANDOFF.md` item 2. Status: unclear (older note). Size: S.

5. **`box_kind` treats near-square body boxes as HEAD/EYE** (|w-h| <= 2 %). Fix belongs in `field/`; needs the user's approval.
   Source: `notes/VIEWER-HANDOFF.md` item 4. Status: open. Size: S.

6. **Low-value ideas not built:** a ring around the AF box, a folder tree that follows symlinks, a way to retry cached error rows.
   Source: `notes/VIEWER-HANDOFF.md` item 3. Status: parked-with-reason (never requested). Size: S each.

7. **FastStone-style UI review findings (event hijacking, dead listeners).**
   Declared superseded by the UI replacement `e08a9e7` in the post-Gemini checkpoint, which found no capture-phase handler. No further action found.
   Source: `notes/2026-10-09-checkpoint-faststone-*.md`. Status: unclear (counted as superseded; re-check only if the preview page `viewer/preview_faststone_ui.html` is meant to ship). Size: S.

## Infra / tooling

1. **imgcore: Windows pool shutdown defect.**
   `pool.hpp` joins workers in a function-local static destructor; can deadlock under the loader lock. Fix before any Windows effort (leak the pool or explicit shutdown).
   Source: `notes/2026-10-05-imgcore-handoff.md`. Status: parked-with-reason (no Windows effort planned). Size: S.

2. **imgcore Task 3.4: drop LibRaw (`cam_xyz` table copy).** Go/no-go is field parity of `crxfast_info`; dropped if LibRaw costs under 1 ms.
   Source: `notes/2026-10-05-imgcore-handoff.md`, `notes/2026-10-05-imgcore-plan.md`. Status: unclear (the handoff lists phases 0-5 as done; Task 3.4 outcome not stated). Size: M.

3. **Detector fp16 `_box_pool` workers stay alive while idle.** Source: `notes/2026-10-05-imgcore-handoff.md`. Status: open. Size: S.

4. **Failing test `analysis-scripts/field/test_final_sharp.py`** (relative import, missing crops). Status: done, the script was deleted (2026-10-13).
   Source: `notes/2026-09-30-handoff.md` item 5.

5. **Hard-coded scratchpad paths in `analysis-scripts/field/`** and other scripts.
   Source: `notes/AF-FIELD-TOOLS.md`. Status: open. Size: S.

6. **Pillow fallback in `frame.analyse`; Windows and NVIDIA ncnn and native kernels untested.**
   Source: `notes/HANDOVER.md` Deferred. Status: unclear (older note). Size: M.

7. **Python maker-note parsing instead of exiftool** (about 30 % faster; not needed at 80 files/s). Source: `notes/AF-FIELD-TOOLS.md`. Status: parked-with-reason (not needed). Size: S.

8. **Project permissions proposals** (`.agents/permissions.json` update, Antigravity settings alignment). Source: `notes/2026-10-08-project-permissions.md`. Status: unclear (config outside magpie). Size: S.

9. **Park1 and field0925 cache migration, `refit.py` rerun** with the fa4 subject CSVs. Source: `notes/HANDOVER.md` next steps 1-5. Status: unclear (very old; later fusion models replaced fa4). Size: M.

10. **AF-FINDINGS consolidation and the F28/F30 renumbering; perched validation verdicts recorded in HANDOFF.md.** Source: `notes/VIEWER-HANDOFF.md` "Research work still pending". Status: open (only when the user asks). Size: S.

## Capture / data

1. **Controlled capture protocol (sets 1-7) not shot.**
   Slide stacks with known blur, ISO ladder, dark and flat frames, motion sets, AF box versus eye, RAW and C-RAW back to back, lossless RAW. Memory confirms stack0929 is kept until new controlled stacks exist. This unlocks items in Pair Rating (W), sharpness (ISO cut, low-ISO false sharp), motion and capture below.
   Source: `notes/2026-10-12-capture-protocol.md`. Status: open (needs the user). Size: L.

2. **Untested bodies, shutters, bit depths.** Mechanical shutter, 12 and 13-bit frames, lossless RAW, ISO above 25600, other bodies (R6 Mark III, R8, RP, R1 blue-channel test).
   Source: `notes/2026-10-06-rawdetail-v2-spike.md`, `notes/eagle/KNOWLEDGE.md`, `notes/2026-10-07-blue-channel-noise.md` section 5. Status: open (needs data). Size: M.

3. **Low-ISO focus stack at f/11-16** (ISO 100-400) from the user. Source: `notes/2026-09-30-handoff.md` item 4. Status: open (folded into capture protocol Set 1-2). Size: M.

4. **AF research next tests (ranked in `notes/HANDOFF.md`).**
   Real obstacle at another distance TS -2 vs +2 (about 60 per TS), A/D reversal test (needs a `test=rev` preset in `bird-sim2.html`, about 80 flights), perched moire and hunting hold test (20 holds, 15-20 min), AF hold and saturation, eye detection Auto vs Off, unculled takeoff bursts at 2 settings. Batch 14 needs about 110 darts per arm (or 60 matched pairs).
   Source: `notes/HANDOFF.md`, `notes/AF-BATCH14-ANALYSIS.md` section 10, `notes/AF-WOBBLE-VALIDATION.md` section 11, `notes/AF-FIELD-TOOLS.md`. Status: open (user has not asked; the user has not reviewed the AF updates either). Size: L.

5. **Real unculled bursts for field validation** (10-20 takeoffs per setting, with backgrounds at a clearly different distance and perches with twigs). Source: `notes/AF-FIELD-TOOLS.md` open issue 1. Status: open. Size: L.

6. **Absolute es scale calibrated per lens, f-number, picture style** from in-focus frames, to give single keepers an absolute verdict. Source: `notes/AF-FIELD-TOOLS.md` open issue 6. Status: open. Size: M.

7. **Focus-distance lag at H (15 fps)** and the conflicting JPG lag 0 result from another analyst. Source: `notes/AF-FIELD-TOOLS.md` open issue 5. Status: open. Size: S.

8. **Maker-note fields not yet used.** BurstShotNumber (exact burst split), session splits via PowerOn/Wake/Format file numbers, AFDetectedSubject / AFTrackingTarget / AFEyeUsed as a Subject Source check, IS mode and temperatures. (`AFTrackingArea` is already read in `field/fastmeta.py`.) Source: `notes/r5m2-maker-note-tags.md`. Status: open. Size: S.

9. **ORF path.** AF box of ORF files unchecked (no AF ORF frame); focus tag of the E-M5 II is coarse. Source: `notes/orf-stack-map-coffee-stack.md`. Status: parked-with-reason (no data). Size: S.

10. **Perched-bird fate sample and TS verdict limits** (TS run structure 7 vs 4 runs; check `ts2.txt` leave-one-run-out before quoting). Source: `notes/FIELD-PARK1-BOX.md` section 12. Status: open (caveat, not work). Size: S.

---

## Closed items, counted per note (not listed above)

Counts are items I saw closed in the sections I read; they are not an exhaustive census of each note.

- `2026-10-03-motion-tracker-parked`: 1 shipped (Motion Seed, c75161c).
- `2026-10-03-pdiff-da`: 1 done (Detector Anchor and User Anchors merged).
- `2026-10-03-nano-eval`, `2026-10-05-nano-anchor`: 5 closed (Nano Tracker removed on 2026-10-06 with the Point Tracker).
- `2026-10-05-point-track-spike` to `spike4`, `2026-10-06-breakthrough-a` to `d`, `2026-10-06-h3-refine`: about 12 ideas closed (Point Tracker, XFeat, Leapfrog removed on 2026-10-06; sharplib exports marked deprecated).
- `2026-10-05-tracker-ideas-jay`: 6 ideas closed (same removal).
- `2026-10-05-imgcore-*`: phases 0-7 done (5 closed); highway and FFT spikes refuted for swap, mimalloc below 1.2 %.
- `2026-10-05-ui-polish-*`: 7 open questions answered by the user's decisions on 2026-10-05; UI polish merged.
- `2026-10-06-raw-bit-depth`: 2 done (`RawBitDepth`, `nbits` in `rawcrop.info`).
- `2026-10-06-rawnoise-*`, `rawdetail-v2-spike`: 6 closed (v3 shipped; AUC variants refuted).
- `2026-10-07-level-cuts`, `2026-10-10-fusion-calibration-spike`: 2 closed (superseded by the merged11 refit, cuts 0.67 / 0.34 / 0.10 in force).
- `2026-10-10-checkpoint-gemini-logic-review`, `post-gemini-rework`: 14 B items, 9 M items and 9 D items fixed.
- `2026-10-10-raw-edge-width-spike`: 1 closed (merged into Fusion, merged9).
- `2026-10-11-zone-reach-spike`: refuted (K2 and the AUC point estimate triggered), 1 closed.
- `2026-10-11-wiener-box-handoff`: refuted (no variant passed), 1 closed.
- `2026-10-12-raw-signal-for-algos` section 8: finest CRX level (L0) refuted for Fusion (commit 3d17b82); RAW Box Shrink adopted (merged11).
- `2026-10-12-raw-view-denoise-sharpen`: shipped as `crxfast_viewpass` (merged).
- `2026-10-12-raw-view-perf`: threaded JPEG encode done (1 closed).
- `2026-10-12-burst46-diagnosis`: Model Weights page with named user sets and cut presets shipped (1 closed); direct px hard cap rejected; Defer-to-subject D1 and D2 rejected.
- `2026-10-13-pair-rating-early-check`: 5 of 8 recommendations shipped in pr5 (pacing, anchor ladder by ISO, shaped anchor noise, exposure gain, content gate).
- `2026-10-13-pair-rating-check-2`: 3 of 6 shipped in pr6 (motion mark M, SE_STOP 0.4 with NU 1.0 and PRIOR_SD 5, LIMITS kept after the kill test).
- `2026-10-09-checkpoint-faststone-*`: findings superseded by the UI replacement (see UI item 7).
- Older AF notes (`AF-*`, `FIELD-PARK1-*`, `HANDOVER`, `VIEWER-HANDOFF`): about 10 items closed by later work (field tool, viewer, fa4 refit) that I did not individually re-verify.

## Follow-ups from the debt-cleanup QA (2026-10-13, pre-existing on main, not regressions)

- Library View RAW Detail card: when the card has chips, the head shows only the chips, so "RAW Detail · Edge Gated"
  and the coverage chip never appear with the RAW Mask chip on (`viewer/index.html` `lvCard`, `head = chips.length ? ...`).
  Show the gated title and coverage next to the chip. Size S.
- With the Edge Gated Cross switch off, the RAW Detail card renders nothing on a CR3 (no rows and no note), and the AF
  panel "RAW readings" row is tied to `fr.raw_gate` (the retired Noise Gate) so it never shows. Give the card a note or
  ungated rows; remove or rewire the dead AF row. Size S.
- Switching MAGPIE_RAW_GATED_CROSS off does not invalidate cached rows: until the first pass ends, frames show gated
  rows from the earlier run. Put the switch into the frame cache key or ignore gated columns when the switch is off. Size S.
- docs/viewer/KEYS.md:14 says Rating tools are switched on with `o`; `o` only opens Settings. KEYS.md:54 says the
  Library View state is not remembered across reloads; it is. Size S.

## Follow-ups from the strict-cuts QA (2026-10-14, pre-existing behaviour, not regressions)

- Done (branch `cuts-in-force`): the help overlay and `/api/folder` / `/api/status` `levels` show the cuts in force (the saved
  weight set's own cuts, else the fitted ones). Size S.
- Done (branch `cuts-in-force`): frame `verdict` is the old `es_rel` burst verdict (`field/burst.py verdicts`), not a
  duplicate of `level`; its counts differ by design and it stays as it is. It feeds the burst summary (`sharp`,
  `soft`, `motion`, `bg` shares), `field/report.py`, the ratings CSV `verdict` column and the "Old: es_rel" AF panel row.
  Size S.
- Done (branch `cuts-in-force`): `mg_cuts` was missing from `FRAME_COLS` in `af_viewer.py`, so the frame JSON dropped it;
  it is now sent (the set's cuts, null for the fitted ones). Size S.

## From the Alias Meter spike (2026-10-14, `notes/2026-10-14-alias-meter-spike.md`)

- RAW view: an edge-directed demosaic (optionally guided by the G1-G2 alias map) in place of Malvar-He-Cutler, to
  remove the maze look on fine feather barbs. Display only. Size M.
- Region question: on the Pair Rating crop (head first), plain in-band fine-detail energy S1 beats the AF-box merged11
  by +0.093 within-burst pair accuracy [+0.045, +0.150]; on the AF box it only matches merged11. Partly circular (the
  user judged that crop). Decide which region the levels follow; see KNOWLEDGE section 6.

## From the NN design note (2026-10-14, `notes/2026-10-14-nn-sharpness-design.md`)

- Pair Rating anchors blur each green plane separately (`field/pairs.py` `anchor_plane`). On the green quincunx this
  keeps about 9x too much one-axis content beyond the plane Nyquist at sigma 1.5 px, so the anchors may look slightly
  sharper than their nominal D. Measure the effect on the pair scale; if material, blur on the quincunx and bump the
  pair pipeline version. Size S-M.

## Alias Map follow-ups (2026-10-14)

- Full RAW view (Shift+S) overlay of the Alias Map: needs a full-frame or viewport mask, an endpoint and a canvas
  overlay. Size M.
- QA did not prove pixel alignment of the alias tiles against the Edges layer at several zoom levels (visual check
  only), and did not test an ISO 12800 frame. Size S.

## From the three-levels QA (woodpecker, 2026-10-15; pre-existing on main 02724c7)

- AutoSubject button in the top bar froze the page during the QA run (DevTools calls hung on that tab), on the branch
  and on main. The user expects this is system load (several agents were running); re-test on a quiet machine before
  treating it as a bug.

## From the summary-levels QA (woodpecker, 2026-10-15; merged d311aaf)

- After a weights change the page polls `/api/status` about once a second for 20 s (`S.holdPoll`), also while the tab
  is hidden. Works as designed but wasteful; skip the fast poll while `document.hidden`. Size S.
- The restart reload (`fuIdle`) skips while the tab is hidden and while `S.state === 'running'`; QA once saw ~93 s from
  a restart to the refetch (tab state unknown; 0.9 s with a visible tab). A hidden tab catches up on visibilitychange.
  Check the running-state case. Size S.

## From the rgd QA (woodpecker, 2026-10-15; merged 8761e7e)

- Top-bar badge reads "my weights" while the Weights page names the set in force ("wp-cut075 in force"). Show the set
  name in the badge. Size S.
- Burst Registration rate: one 5-burst folder registered 34 of 43 frames; most misses in one burst at ncc 0.47-0.50
  (limit 0.5). Chained registration (S11 of the RGD spec) is the planned answer; judge it on set P before changing the
  limits. Size M.
- S9: time Burst Registration on a full ~7000-frame shoot (budget 5 min on 8 workers). Size S.
- Off path with an ABI-4 sharplib that lacks the two exports is untested (needs an older build). Size S.

## From the regression pass on main 8e0b832 (woodpecker, 2026-10-15)

- At 1366x768 the top bar wraps to two rows once the subject chips show (Full, Options, Settings, ? move to a second
  row); nothing is clipped. Size S.
- `#t-cmp` (Compare) has no aria-pressed attribute; the Follow and Registered buttons do. Size S.
