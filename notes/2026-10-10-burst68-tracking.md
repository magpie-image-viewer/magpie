# Burst 68 (park30sep) tracking study, 2026-10-10

Research only, no runtime change. Scripts: `analysis-scripts/track/burst68/` (throwaway; env vars `B68_SCRATCH`, `B68_MODELS`, `MAGPIE_SHARPLIB`, `MAGPIE_CANON_CRXFAST`). Bulk outputs (sheets, run JSON) stay in the scratch folder, not in the repository.

## Burst

- Burst 68 of the park30sep folder in the viewer numbering: frames 1232 to 1277 (46 frames), a pigeon landing and flapping.
- Scratch viewer on a folder of symbolic links to the CR3s (read only), `--owner agent`, default settings.
- Seed (Auto Seed, same for every run): box [2682,1635,3520,2288] on the first frame. Its detector pick was already the right bird, so the CPU subject finder seed was not run (not applicable, unverified as an alternative).

## Reference

AGENT reference boxes, not human ratings. Six frames drawn by hand on gridded crops (1262, 1264, 1268, 1272, 1273, 1277); the other frames take the page track box after a visual check. Caveat: on those frames the reference is not independent of the Detector Tracker, so hit rates are biased upward for it.

## The failure (page default: Detector Tracker, YOLO11m fp16, Seed Merge)

The track holds the right pigeon in all 46 frames. The "bad track" is box size and extent:
- 1262 and 1273: NCC fallback frames (score 0.23 and 0.37) keep an oversized wing-spread box while the bird is wing-down.
- 1268 and 1277: box misses the foot or wing tip. 1272: box under-covers the wings.

## Variants (same seed; IoU >= 0.5 against the agent reference; ms per frame is tracker only)

- page (m fp16 + Seed Merge): placed 46, hits 44, median centre error 0 px, mean IoU 0.95, 264 ms. Fails 1262, 1273.
- m fp32 (exact): 46, 45, 2 px, 0.95, 458 ms. Fails 1262.
- m fp16, no merge: 46, 42, 0.93, 219 ms. Fails 1262, 1268, 1272, 1273.
- m fp16 DET_LONG 960: 46, 42, 4 px, 0.91, 794 ms. Fails 1262, 1264, 1271, 1273.
- m fp32 DET_LONG 960: 46, 41, 0.85, 917 ms. Low-confidence yolo frames 1257, 1267, 1269, 1270.
- s fp32: 46, 39, 0.83, 228 ms. s fp16: 46, 38, 0.81, 183 ms (a coast at 1260).
- n fp16: 46, 41, 0.88, 84 ms. n fp32: 46, 40, 0.85, 92 ms.
- Template Tracker (classic): placed 6, hits 1, 681 px, 0.26; lost from 1238 to 1277.
- Crawl: 46, 35, 100 px, 0.62. Pan Diff: 46, 27, 177 px, 0.52.
- Landmark: TrackError at 1238, no output.

Detector recall against the reference (whole frame / region around the reference box): m 44/46 / 46/46 (whole-frame misses 1268, 1269); m 960 46/46 whole; s 42/46 / 46/46; n 24/46 / 41/46. Whole-frame call median: m fp16 123 ms, m fp32 196 ms, m fp16 960 179 ms, n 80 to 90 ms.

## Cause: tracker logic, not a detector miss

`debug_gate.py` (m fp16, forward only): on 1261 the pick is the wing-spread box [3916,1180,5084,2012]. On 1262 the pigeon turns wing-down and the detection [4271,1320,4695,2016] (conf 0.90, bird) has 0.30 times the previous box area, which `DET_SIZE[0] = 0.4` rejects in `_pick_det` (`field/track.py` about line 424; constant at line 68). The NCC fallback then keeps the oversized box (`SIZE_LIM`, `_step` about lines 478 to 480). The same happens on 1272 (0.29) and 1273 (0.23, previous box oversized). Seed Merge (`_merge_ends`, about line 736) repairs 1268 and 1272 but not 1262 and 1273. m fp32 repairs 1273 by luck (its 1272 box differs). Not fixed here.

## Unverified

- CPU subject finder seed not run. Reference is mostly the page track itself (see caveat). One burst only. Landmark failure not investigated.
