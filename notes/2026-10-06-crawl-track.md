# Crawl-seeded tracking context (spike 6, research)

Branch `crawl-track`, from `b943710`. Code: `analysis-scripts/track/point_eval6.py` (research, throwaway). Bulk outputs: `<scratch>/crawl-track/` (`report6.txt`, `seeds6.txt`, `timing6.txt`, `results6_c*.pkl`, `images6/`).

Question from the user: sharplib has a Region Crawler that grows a mask around a subject. Seed it from one click, and use the crawled region as tracking context.

All truth is human labels (src user plus confirmed prop_ok). No agent labels are used.

## Crawler facts

- Export: `sharp_crawl_at(rgb, prior, box[4], grow, dilate, max_side, out, mask)`. Python access through `field.track._load()` and `track._CrawlRes`.
- Input: an RGB frame (the viewer runs it on the 1/4 frame, `CS = 4`), a BOX (not a point), an optional prior mask (NULL = the ellipse inscribed in the box), and grow / dilate / max_side.
- Output: `sharp_crawl_res` (`box`, `conf`, `area`, `seed_area`, `iou`, `cover`, `rgb`, `ring`, `ms`) and a mask stretched over `out->box`. The mask is the largest connected component that meets the prior and never leaves the dilated seed bbox.
- Seeding from a point: not native. I use a small box centred on the click (side as a percentage of the image width) and grow the mask by repeating the crawl with the previous mask as prior ("grow loop", up to 4 crawls). Two seed configs were kept from a 36-config exploration over side, dilate, grow and crawl count: `a` = side 4.0 %, dilate 0.5, grow 2.0, 4 crawls; `b` = side 2.0 %, dilate 1.0, grow 2.0, 4 crawls.
- Cost: 70 to 660 ms per seed (median about 220 ms for config `a`), measured by the library `ms` field (see `seeds6.txt`).
- Failure: the seed returns nothing on 4 of 19 targets with config `a` (crow-sky t2, sky-birds t1 and t2, tern t2), 5 with config `b`. These are small, low-contrast subjects against sky or water. Those runs have no mask; the methods fall back to background carry.

## Methods

Context = the dense KLT tracks (cell 16, round 4 per-step segmentation) inside the carried mask. Identity is by the mask, not by track id.

- C0: crawl once at the seed frame. The dot moves by a distance-weighted translation or real-scale similarity fit of the in-mask tracks (all in-mask, or only those not background-consistent, K = 3 or 6). The mask box is moved by the same fit. Fewer than 3 context tracks: coast (background affine plus residual velocity).
- C1: C0 plus a re-crawl every N frames seeded at the current dot (mode d) or with the carried mask as prior (mode p). A new mask is accepted when its 64x64 raster IoU with the carried mask is at least ov.
- C2: the C0 or C1 prediction, then H3 patch refinement (`pe.M3`, 128 px) centred on it.
- C3: masked normalised cross-correlation of the crawled region (template capped at 128 px) around the prediction, applied only above a score floor.
- Box targets: the user's box is carried by the region fit; the mask bbox is also reported as a free box.

## Protocol

Round 3 long run: one click per target at the first visible user label, forward over the burst, never reseeded. 19 runs, 8 bursts, 777 scored visible rows. Hit radii 1 % and 3 % of image width (hit@1, hit@3), compared with H3 (`H3_r4_b4_n3_s32`) on the same rows. Burst bootstrap 95 % CI and per-burst sign counts (plus / minus / zero). Parameters chosen leave-one-burst-out (LOBO) on long-run hit@3, in-sample picks beside.

Configs searched: C0 36 (seed a/b x model T/S x sigma 0/3/6 x context all/n3/n6), C1 12 (N 5/10/20 x mode d/p x ov 0.3/0.5), C2 4 (base C0 or C1 x R 16/32), C3 8 (base x R 8/16 x floor 0/0.3). Total 60, each family at most 36. The C1 to C3 bases are the in-sample best of the earlier family, so their LOBO numbers carry a mild leak (the base was chosen on all bursts).

## Results (long run, held-out picks, 777 rows)

- H3: hit@1 40.3, hit@3 56.8 [35.7, 75.7], median error 1.46 % width.
- C0: hit@3 39.9, paired vs H3 -16.9 [-31.6, -1.9], signs 2+/4-/2 zero.
- C1: hit@3 48.8, paired -8.0 [-24.6, +8.7], signs 3+/4-/1.
- C2: hit@1 44.8, hit@3 59.6 [46.1, 74.0], paired +2.8 [-4.9, +13.9], signs 2+/4-/2. paired hit@1 +4.5 [-10.5, +17.9].
- C3: hit@3 51.6, paired -5.1 [-22.5, +10.8], signs 3+/4-/1.
- Earlier rounds for reference: G hit@3 46.6 (paired -10.2), GH 45.3 (paired -11.5).
- In-sample picks: C0 `C0_a_T0_a0` hit@3 51.6; C1 `C1(C0_a_T0_a0)_N10_md_o50` 51.6; C2 `C2(C1(...))_S16` 59.6; C3 `C3(C1(...))_R16_f0` 56.9 (paired +0.1 [-20.6, +22.6]).
- Runs where the seed worked (15 of 19, 599 rows): C2 paired +5.5 [-4.1, +22.9]; C1 -1.7; C3 +0.3; C0 -13.2.
- First-loss survival (median visible frames before an error of 3 %): H3 15, C2 14, C0, C1, C3 8.
- Recovery within 5 frames (19 episodes, 4 bursts): H3 21.1 %, C2 26.3 % (paired +5.3 [-16.7, +28.6]), C0 15.8 %, C1 and C3 21.1 %.
- Box tolerance (0.25 x diagonal, 3 box bursts): H3 53.3 %, C2 57.9 % (+4.6 [-4.4, +23.5]), C3 47.4 %, C0 44.0 %, C1 44.6 %.
- C0 dimension means are flat (about 47 to 48 % hit@3). The only clear signal: translation, sigma 0 and all in-mask context win on hit@1.

Per burst (hit@3 %, H3 / C2): crow-ground 59.3 / 47.3, crow-sky 39.5 / 39.5 (C3 52.6), reeds 69.5 / 68.9, sky-birds 100 / 90.2, soccer 50.7 / 50.0, tern 7.5 / 47.8, tit 100 / 100, wagtail 11.1 / 33.3. The crawler methods win where H3 fails outright (tern, wagtail, via the seeded mask carrying through) and lose on crow-ground, where the carried mask drifts. C0 is far worse than H3 on crow-ground (hit@1 7.7 vs 49.5) and soccer.

## Decision rule

No C method has a LOBO paired gain over H3 on long-run hit@3 with a CI clear of 0. C2 is the closest (+2.8, CI includes 0) and it is essentially H3 with a better centre: the patch refinement does the work, the mask context adds little. No C method becomes the tracker candidate.

## Mask as subject outline

Looked at the sheets for tern t2, wagtail t2, soccer t2, reeds t2 and crow-ground t1, t2, t3 (`images6/`).

- Mask bbox vs user box IoU at the seed (three box targets): crow-ground t2 0.63 (a and b), wagtail t3 0.45 (a) and 0.34 (b), reeds t3 0.20 (a) and 0.15 (b).
- Carried over time: free-box IoU with the user box, median 0.29 (C3), at least 0.5 on 23.2 % of rows (C2 mask bbox 23.2 %, C3 carried box 23.2 %, H3 fixed size 21.7 %).
- Pictures: the crawl takes the dark part of the object plus similarly coloured neighbours. crow-ground: the head and beak plus a wedge of ground and the red object; the mask is a large patch of the head, not the head outline, and after f5 the carried mask lags and slides off the head onto grass. wagtail t2: a loose blob that includes water. soccer t2: head plus orange vest and background. reeds t2: a plausible bird silhouette with wing and reed spillover. tern t2: the seed fails, no mask.
- Verdict: not usable as a subject outline here. It is at best a coarse blob; spillover into similar neighbours is common, and no re-crawl rescues the carried mask (C1 accepts 16 of 88 crawls, rejects 57).

## Timings

- Seed crawl: 70 to 660 ms (library `ms`, `seeds6.txt`).
- Per step, one process, wagtail runs (3 runs, 118 steps, `perf_counter`; KLT tracks read from cache): C0 0.4 ms, C1 23.0 ms (includes a re-crawl every 10 frames), C2 30.5 ms, C3 34.4 ms. See `timing6.txt`.
- The KLT itself is the round 4 cost: dense KLT cell 16 147 ms per frame, segmentation about 86 ms per step (`timing4.txt` of point-spike4). That dominates; the crawler adds a few tens of ms per step.

## Unverified

- Timing is one burst, one process, while other spikes ran on the machine.
- The C1 to C3 bases are in-sample picks (mild leak). Only 19 runs in 8 bursts; CIs are wide, and a gain of a few points could not be seen.
- Seed configs came from a 36-config exploration on the same 19 targets (only two kept), so seed success rates are in-sample.
- The seed box size uses image width, not subject size; a tiny subject (sky-birds, tern) may need a different side. Not explored.
- The crow-sky C3 hit@3 jump (52.6 vs 39.5) is one burst, not a pattern.
