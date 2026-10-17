# Away run, 2026-10-17 evening: plan and decisions

The owner is away and asked (verbatim): "Copy all of the needed bursts off the CF Express card. I'll be gone for some
time, run performance metrics, find ways to optimize the browsing experience Faster image processing, faster image
switching, stuff like that. Provide proper loading spinners where necessary (for example when subject detect is running
on a burst), validate accuracy of simplified subject detect model. Do not ask me questions for now, decide for yourself,
we'll correct it when I'm back."

## Jobs (one branch each, reviewed and merged by the lead)

| Job | Branch | Ports | Output |
|---|---|---|---|
| Copy the card bursts | `card1016-copy` | none | Whole bursts of the pair sets and of the R52_0012 burst, copied to the second SSD under `2026-October-16-card/` (DCIM folder names kept so burst keys stay the same); new pair-set files `*-ssd.json` |
| Pair review page (layout A, user-picked) | `pairs-review2` | 8101 | Unified review page for Gap pairs and Rate fully |
| Loading spinners | `viewer-spinners` | 8102 | Spinner in the activity area plus in-place spinners (image, cards, burst strip) |
| Fast detector validation | `detval-fast` | 8103 | `notes/2026-10-17-detector-fast-validation.md`; reference is exact-mode yolo11m-seg (a reference model, not human labels) |
| Browsing speed | `hawk-browse` (code-hawk) | 8104-8109 | Benchmark tool, bit-identical speed-ups, ledger |
| QA | woodpecker | 8110-8119 | Runs after each UI merge |

## Decisions taken without the owner (to confirm when back)

- Card copy destination: the second external SSD, next to the other dated shoot folders; the card stays untouched.
- Spinners follow the standing rule: all loading text stays in the top-bar activity area; in-place spinners only on the
  thing being waited for, shown after a short delay so fast switches do not flash; no layout shift; reduced motion
  respected.
- Speed work is bit-identical only. Lossy options are listed for the owner, not taken.
- The pair viewers on ports 8060 and 8061 are switched to the SSD pair sets only after the burst keys are shown to be
  identical, so the existing picks replay.

## Results

- **Loading spinners**: merged (3a738e7). Woodpecker passed all ten flows with zero console errors. Open, minor:
  - W1: the spinners blink off for about 176 ms between the tracker's seed and track jobs (job hand-over gap); a short
    hold before clearing would hide it.
  - W2: after T the image ring clears once the candidates are ready, while the "Select the subject" banner stays. This is
    intended: the wait is over, the banner asks for input.
  - W3: one unreproduced empty library view at +2.8 s.
  - O1: "TARGET MASK · 2.3 % wide" stays visible in blind mode; it is a mask size, not a score.
- **Pair review page**: merged (pairs-review2, with the QA fixes f033964: pressed-disagree contrast now 5.5-8.2:1 in all
  themes, Results shows a pressed state, V explains when no review is possible). The owner's pair viewers 8060 and 8061
  were restarted on main with the SSD pair sets; picks load. Not tested by QA: replay of the card set's old review rows
  (the QA viewer pointed at the unmounted card).
- **Fast detector validation**: merged (notes/2026-10-17-detector-fast-validation.md). Reference is exact mode (a model,
  not human labels). fast (ncnn fp16) keeps the chosen subject on 99.5 % of frames [98.9, 100] but changes the Subject
  level on 8.6 % [5.2, 12.2], so it fails the downstream rule (<= 1 %); int8, yolo11s and yolo11n fail both rules. The
  default is left unchanged for now. Follow-up spike running: a 1-px mask-perturbation control on exact (is the level
  itself fragile?) and a hybrid (fast detect, fp32 crop re-segmentation).
- **Detector follow-up**: a 1-px change of the exact mask alone changes the level on 4.2-4.7 % of frames, and the hybrid
  (fp32 crop re-segmentation) only drops fast's 8.6 % to 7.3 %. Decision: keep `fast` as default; the instability is in
  the zone choice of the Subject level, parked in `notes/2026-10-17-parked-subject-level-stability.md`.
- **Speed (burst tracking, the owner's main pain point)**: merged hawk-browse (bit-identical), the sharplib track-peaks SIMD
  kernel and the C++ subject measurement (sharplib `subject-measure-cpp`, magpie `field/submeasure.py`); sharplib and
  `field/native` rebuilt; pair viewers restarted. Track wall of bird burst R52_0591 (50 frames, fresh viewer, settled
  folder, POST /api/track, shared host): 33.95 s median before (hawk baseline) -> 20.15 s with the C++ measurement off ->
  16.5 s with it on (4 ABAB pairs, ratios 1.13-1.22; A/A ratios 0.98-0.99). Burst R52_0540 (AF-box seed, no subject
  class): 10.5 s before -> about 12.6 s on both settings in this run (host load drifted; the C++ path neither helps nor
  hurts there). Track replies identical across all runs and both settings.
- **Track regression in Chrome (woodpecker, main 7f4f8d2)**: PASS. Detector warmed up in 0.6 s after the folder settled;
  first T to candidates 439 ms; bird burst track (T, click) done in 19.6 s with spinners and levels; AutoSubject over
  7 bursts done in 75 s; zero console errors, no Traceback; all 18 child processes (pool workers, detector) exit with
  the viewer. Minor, probably pre-existing: the `#lt-trk` tip stays "Select subject" while a subject is kept; on one
  frame the tracker label overlaps the faint SUBJECT label.

## Open for the owner

- Restart the live viewer to pick up the speed-ups (sharplib and `field/native` are rebuilt).
- Lossy track options (measured, not merged): reuse the tracker's detection instead of `segment_box` (bird burst about
  25 s vs 31-45 s at that time, levels identical there, but burst R52_0744 lost its Subject mask on 10 frames); smaller
  tracker detector input (diverged on R52_0744).
- Zoomed prefetch (hammer-browse-6, not merged): held zoomed arrow paints 4x more full frames, up to 900 MB of bitmaps;
  needs a QA pass first.
- Subject level stability: `notes/2026-10-17-parked-subject-level-stability.md`.
- Rerate b531, b208 and b507 in AF-pulse gap mode (8061), then set P can go to the trainer.
