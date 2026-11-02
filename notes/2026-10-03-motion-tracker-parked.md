# Motion tracker (Pan Diff target): parked

> **Historical plan, Pan Diff / Motion Seed retained for possible follow-up (2026-11-03).** Motion Seed has shipped on
> the experimental Pan Diff path. The old Auto Seed latency results and restart steps need a fresh baseline and data
> check before use. See [current Pan Diff routing](../docs/viewer/ALGORITHMS.md#pan-diff-view-only-experimental-off-by-default)
> and [current status](../docs/STATUS.md).

Status: parked on 2026-10-03. Main at 0660533 keeps what is merged (Pan Diff overlay, Detector Anchor, User Anchors, `MOTION_V` 5). Nothing below is merged. Reason: the no-selection path has no seed that passes the bar, and the automatic Auto Seed fallback fails the user's cost rule.

Update (2026-10-03): the user accepted the 0340 trade-off, and the whole-burst seed (B2-BT-box, the Task 2 section below) shipped as the Motion Seed on branch `pdiff-wbseed` (c75161c, `MOTION_V` 6, switch `MAGPIE_MOTION_WBSEED`). It replaces the frame-0 auto seed only when there is no user anchor, detector chain or selection/subject seed. The runtime matches the spike row for row on all sets (hits against the detector reference, not human ground truth: b2 9/16, 0340 1/12, held-out 48/106). The automatic Auto Seed (Task 3) stays parked.

Labels: "detector reference" means the detector's box per frame, not human ground truth. Only the 0730 eye points are human labels. Hit = IoU >= 0.3 with the reference, or the reference centre inside the box.

## What works (merged)
- User Anchors (Ctrl+click / Ctrl+drag): hard chain entries; on 0489 a bird anchor gives 37/38 (detector reference).
- Detector Anchor with a selection (the burst's tracked selection is the chain): 0489 37/38 (v2 26/38), 0730 eye 22/23 (v2 16/23, human), 0687 24/24, 0142 falls back to v2 (0/20). Details in `notes/2026-10-03-pdiff-da.md`. Circular on the detector reference: it agrees with the detector family it follows.

## What fails: no selection
Root cause on burst 246 (b2 = R52_2242..2263): the library auto seed looks at frame 0 only. On b2 the bird is perched on frame 0, so it has no Pan Diff blob and the seed lands on background. b2 hit 0/16.

Further findings from the burst 246 spike (branch `pdiff-wbseed-spike`, commits 81c50cf, a54598a, c3a9adc; throwaway probes):
- The User Anchor gate was clamped beyond the chain ends (DOMDIAG variants outside the chain span were tried in c3a9adc; none fixed b2 without a seed).
- `JUMP_K` 2.0 instead of 1.0 is a small free gain; not adopted.

## Whole-burst seed spike (Task 2, failed the bar; shipped later as the Motion Seed)
Idea (user): pick the object that stands out against a background that barely moves or drifts steadily in one direction; leaf flicker is background. Bar: b2 better than 0/16, no regression vs main (A = the current frame-0 seed) on 0489, 0730, 0687, 0142, 0340.

Round 4 (4ea3fac), coherent translation scores C1..C3 on blob-id tracks: best C2-box total 149 vs A 139, but b3 (R52_2264..2282) 0/19 vs A 10/19 (the bird track oscillates: oscillation 0.50, straightness 0.55). Chain mode was worse everywhere.

Round 5 (548383a), motion against a background model:
- BT: background step = median step of other tracks within W/8 (at least 3 neighbours, else 0). Cost below 25 ms per burst.
- BP: block phase correlation, 128 px blocks on 2048x1366 greys. Cost 0.3..2.2 s per burst, unreliable on large pans.
- Score B1 = D * Dst * duration * size consistency * (1 - edge), D = |sum(step - bg)| / W * 1000, Dst = D / sum|step - bg|; B2 = B1 * sqrt(area share).

Best variant B2-BT-box vs A (detector reference unless noted):
- b2: 9/16 (A 0/16)
- b3: 13/19 (A 10/19); b3a: 13/15 (A 10/15)
- 0489: 24/38 (A 22/38)
- 0730: 22/22 (A 21/22); eye labels (human) 23/23 (A 16/23)
- 0687: 24/24 (A 22/24)
- 0142: 17/20 (A 15/20)
- 0340: 1/12 (A 7/12), the one regression. The seed is a foliage track near the top; the bird is nearly still in 340..351 (its track has net movement 25, size consistency 0.19). Genuine miss.
- Held-out sets: 48/106 (A 32/106)
- Total 171 vs A 139
- Cost of the gain: more frames marked ok after the target has left (b2 tail 2258..2263: 6, A 2; 0340 340..351: 12, A 2).

Verdict: fails the hard bar on 0340. No post-hoc tuning was done.

## Automatic Auto Seed when `n` is on with no selection (Task 3, failed the cost rule)
Measured on branch `pdiff-autoseed-perf` (6e85d50, `analysis-scripts/motion/autoseed_perf.py` and `autoseed_perf_page.mjs`). Server-side simulation of the job (POST /api/autoseed, POST /api/track, poll /api/motion), scratch viewer, 222 frames, 16 cores, headless Chrome for switch latency.

User's rule: bad if image switching is more than 10 % slower at median or p90, or the anchored track takes more than about 10 s warm, or it competes with the first pass or the subject detector.

- Time to the anchored track, warm (first pass done, burst never tracked): b2 22.4 s, b3 16.2 s, 0489 25.3 s, 29-frame burst 11.9 s, 44-frame burst 47.2 s, 13-frame burst 11.4 s. Track dominates (8.9..42.1 s); autoseed 1.0..3.3 s; overlay 1.1..3.6 s. Every burst is above 10 s. Repeat on a tracked burst: 0.7..2.7 s (autoseed re-detects each time).
- Cold (fresh viewer and state): job 18.7..28.5 s, 26.3..33.6 s after the folder opens.
- CPU and memory: mean 0.9..2.6 cores, peak up to 8.7 cores (44-frame burst 7.9), 11..113 CPU-s per job; main-process RSS grows 0.1..0.9 GB per burst and is not given back (1.8 GB after six bursts, 3.0 GB peak).
- First pass: 9.05 s without the job, 9.15 s with it (4 runs): no measurable competition. The detector session opens lazily at the first Auto Seed (cold autoseed 3.2..4.6 s vs warm 1.0..1.6 s).
- Image switch latency, 20 switches x 3 runs, overlay off, job running on another burst vs no job:
  - 400 ms pacing: prvw median -5.0 %, p90 +21.4 % (22.5 -> 27.3 ms); 1:1 median -18.2 %, p90 +17.3 % (18.5 -> 21.7 ms). The absolute p90 change is a few ms, within one 60 Hz frame.
  - 0 ms pacing: prvw p90 +131 %, 1:1 median +70.8 %, but runs of the same condition varied widely on a loaded machine (load average up to 29), so these are noisy.
  - Only the first 0.7..11 s of each job overlapped the switches.

Verdict: bad on the 10 s warm rule for every burst measured; the p90 switch latency also exceeds +10 % at 400 ms pacing, by a few ms. The motion-tracker effort is parked.

## Burst grouping (Task 1, related)
R52_2278 | R52_2279 are grouped into one burst. The CR3 header, CTMD and maker notes carry no pre-capture or drive marker that exiftool decodes; the cadence is a uniform 33 ms and the CTMD clock is continuous. A rule that splits after the first 15 frames (R5 II pre-capture, 0.5 s at 30 fps) would be invented, so `field/burst.py` is unchanged. Probe: branch `burst-split` (6324fec, throwaway).

## If resumed
- A seed that passes on 0340 needs a cue for a nearly still subject (the detector on a few frames across the burst, not only frame 0), not motion alone.
- Auto Seed must get below 10 s warm: the track step is the cost (8.9..42.1 s); caching or tracking only the frames the overlay needs is the first thing to try.
- Branches to read: `pdiff-wbseed-spike` (548383a), `pdiff-autoseed-perf` (6e85d50), `burst-split` (6324fec). Scratch sheets of round 5 (B2-BT-box on b2, b3, 0489, 0340) were in the session scratchpad and are not kept.
