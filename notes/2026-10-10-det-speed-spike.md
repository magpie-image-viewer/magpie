# Detector speed spike (fp16, smaller YOLO11), 2026-10-10

Question: can the Detector Tracker run fast enough by default with an fp16 detector and/or a smaller YOLO11 model at the current 640 px input (`DET_LONG`)? Decision fed: keep tracking quality (hit rate CI against the current one includes 0 or is above, lost frames not higher) at half the current ms per frame or less. No verdict here; numbers only. Throwaway script: `analysis-scripts/track/det_speed_eval.py`. Scratch: `magpie-data/_scratch/det-speed/` (models, JSON per condition, `out/report_full.txt`, logs).

## Conditions and models

- Six conditions, all at 640 px, `track.track(..., nn=True)` (the Detector Tracker), the same seed boxes: `m_exact` (current, fp32, baseline), `m_fast` (fp16), `s_exact`, `s_fast`, `n_exact`, `n_fast`. Plus `m_exact2`, a second run of the baseline (noise floor).
- Models: `yolo11{m,s,n}-seg.pt` from the Ultralytics assets release v8.4.0 (`github.com/ultralytics/assets/releases/download/v8.4.0/`). The downloaded m weights have the same sha-256 as the installed `models/yolo11m-seg.pt` (eb9a06f6...), so s and n come from the same source. s sha-256 1caa81c0..., n 55ed65c5.... License: Ultralytics AGPL-3.0 or an Ultralytics enterprise license (as for m; see `NOTICE`).
- Export: ONNX with `ultralytics` (`format=onnx imgsz=640 dynamic=True`), ncnn with a scratch copy of `tools/det_export_ncnn.py`. **The tool as committed fails on s and n** ("unexpected graph: no 3-input Concat cat_22"): it hard-codes the head concat names `cat_22/23/24` of the m graph; the s and n graphs (no C3k blocks) name them `cat_17/18/19`. The scratch copy picks the three 3-input Concats with `0=1` whose inputs are Reshape outputs (last three: box, cls, coef) and nothing else differs. The repository tool is unchanged (a follow-up if s or n are adopted). The files are in the scratch models folder (m ones symlinked); nothing was written to `models/` and no model file is tracked (`.gitignore` covers `models/`, `*.onnx`, `*.ncnn.*`, `*.pt`).
- Detector: ncnn Vulkan on the AMD Radeon 860M (RADV); `exact` = fp32 (`MAGPIE_DET_MODE=exact`), `fast` = fp16 storage/arithmetic. The run logged providers `ncnn-vulkan` and `ncnn-vulkan-fp16`.

## Data

- 7 bursts, 235 frames, from the park1 folders: crow R52_3242..3280 (39), bldg R52_6731..6769 (39), sparrow R52_7519..7556 (38), pan142 R52_0142..0184 (43), pan329 R52_0329..0351 (23), pan687 R52_0687..0711 (25), pan730 R52_0730..0757 (28). The other three bursts of `2026-10-03-nano-eval.md` (dive R52_4151.., pigeon R52_4311.., flyer R52_5525..) are not in the raw folders on this machine, so they are missing. The first frame is the seed frame in every burst.
- Seeds: the m_exact detection in a 3000 px region around the AF box of frame 0 (the whole 8192 px frame at 640 px misses the small birds); pan730 hand-placed (the detector finds nothing there), as in the Nano note. Same boxes for every condition. The seed boxes are in the script.
- ISO: crow 2500, bldg 1600, sparrow 1600, pan142 4000, pan329 8000, pan687 6400, pan730 6400 (frame 0). Bands used per frame: <1600, 1600-6399, >=6400.

## References (agent references, not human truth)

- A: the `m_exact` tracker's own boxes (frames where it has a box, not `out` / `lost`). By construction the baseline scores 1.000, so every difference is at most 0; use it as agreement with the current tracker, not quality.
- B: a detector chain walked over `m_exact` detections in a 3000 px region around the last chain box (best IoU >= 0.3 against the last chain box, else the nearest centre within one box diagonal, else no box). It is a re-implementation: the chain walk of the Nano note is not in the repository. It follows the same detector as the baseline, so it favours the m model and shares its blind spots (pan730: 13 of 28 chain boxes; the crow chain jumps in the burst's hard stretch). Hit rates against it are low for crow (9/39) and pan730 (2/13) for the baseline itself.
- Not available: the Nano-note reference walk (script not in the repository).

## Results

Hit = IoU >= 0.5. Difference: pooled hits over scored frames, paired against `m_exact`, bootstrap over the 7 bursts, 20000 resamples, 95 % CI.

- Reference A (agreement with the m_exact tracker; 214 scored frames):
  - m_exact2 214 (1.000), diff 0 (the baseline is deterministic: boxes, levels and counts identical to the first run).
  - m_fast 202 (0.944), -0.056 [-0.137, +0.000].
  - s_exact 203 (0.949), -0.051 [-0.132, +0.000].
  - s_fast 201 (0.939), -0.061 [-0.162, +0.000].
  - n_exact 176 (0.822), -0.178 [-0.360, -0.038].
  - n_fast 185 (0.864), -0.136 [-0.313, -0.019].
- Reference B (detector chain; 207 scored frames):
  - m_exact 159 (0.768); m_fast 166 (0.802), +0.034 [+0.000, +0.097]; s_exact 166 (0.802), +0.034 [+0.000, +0.097]; s_fast 160 (0.773), +0.005 [+0.000, +0.014]; n_exact 186 (0.899), +0.130 [-0.037, +0.381]; n_fast 185 (0.894), +0.126 [-0.042, +0.378].
- The crow burst decides nearly all differences. In m_exact the tracker loses the crow for 12 frames (R52_3259..3270, reacquired at R52_3271; the small blurred stretch of `notes/burst-track.md` is around there) and reacquires; m_fast, s and n coast or take NCC there and do not go lost. Without the crow burst (6 bursts):
  - A: m_fast 183/187 -0.021 [-0.064, +0.000]; s_exact 184/187 -0.016 [-0.048, +0.000]; s_fast 184/187 -0.016 [-0.048, +0.000]; n_exact 167/187 -0.107 [-0.232, -0.015]; n_fast 176/187 -0.059 [-0.122, -0.005].
  - B: m_fast, s_exact, s_fast 150/168 each, diff 0; n_exact 149/168 -0.006 [-0.053, +0.026]; n_fast 148/168 -0.012 [-0.058, +0.025].
  - So the apparent gain of every non-baseline condition on B is the crow burst, where the baseline's loss is a trajectory effect, not detector quality.
- Per burst (hits / scored, A): the only bursts that differ from m_exact are crow (m_fast 19/27, s_exact 19/27, s_fast 17/27, n 9/27), pan142 (m_fast 30/34, s 31/34, n 28/34), pan687 (n_exact 22/25, n_fast 21/25), pan730 (n_exact 17/28), sparrow (n_fast 37/38). bldg and pan329 are 100 % in all conditions.
- Lost / out / coast frames (235 frames, tracker rows): m_exact lost 12, out 9, coast 12; m_fast 0, 1, 9; s_exact 0, 13, 9; s_fast 0, 19, 11; n_exact 6, 12, 9; n_fast 0, 12, 7. The `out` count (subject left the frame) rises for s (13, 19) against m_fast (1); the cause (edge or small-bird detections missed by s) is not checked.
- Detections per frame (whole frame, 640 px) and recall against the m_exact detections (268 detections, 190 with conf >= 0.5; class equal, IoU >= 0.5):
  - m_fast 1.14 per frame, recall 268/268 (1.000), conf >= 0.5 190/190.
  - s_exact 0.97, 189/268 (0.705), 160/190 (0.842); s_fast 0.97, 188/268 (0.701), 159/190 (0.837).
  - n_exact 0.87, 149/268 (0.556), 124/190 (0.653); n_fast 0.88, 151/268 (0.563), 125/190 (0.658).
  - m_fast detects exactly what m_exact detects (at the 0.5 IoU level) in all 235 frames; fp16 changed boxes slightly in the tracker run only through the trajectory.
- Subject Score level (merged level of `track.measure` on frames tracked in both runs; flips = different level): m_fast 18/213 (0.085), s_exact 21/210 (0.100), s_fast 26/211 (0.123), n_exact 30/205 (0.146), n_fast 26/211 (0.123). Restricted to frames where the two boxes have IoU >= 0.5: m_fast 12/202 (0.059), s_exact 16/203 (0.079), s_fast 16/201 (0.080), n_exact 12/176 (0.068), n_fast 8/185 (0.043). The m_exact2 repeat has 0 flips. Levels were not compared against any rating.
- ISO split (frames; reference B hits, reference A hits; the 1600-6399 and >=6400 bands only differ between conditions):
  - 1600-6399 (127 B-scored, 119 A-scored): m_exact B 93, A 119; m_fast B 100, A 107; s_exact B 100, A 108; s_fast B 94, A 106; n_exact B 120, A 93; n_fast B 119, A 91.
  - >=6400 (53, 68): m_exact B 39, A 68; every other condition B 39, A 68 except n_exact A 56 and n_fast A 67.
  - <1600 (27, 27): all conditions 27 of 27.
  - The ISO split is confounded with the burst (each burst has one ISO); the crow (ISO 2500) falls in the middle band. No ISO effect can be separated from the burst effect with 7 bursts.

## Timing (perf_counter, warm, GPU 860M; **the machine was loaded**)

- The sweep ran while other jobs used the machine (load average 9 to 15 on 16 logical CPUs during the six condition runs; 3.3 to 6.8 during the repeat; another viewer and C++ builds were running). Track ms per frame is a single run per condition and is not isolated. The condition order was fixed (m_exact first at load 9 to 15), so run order and load bias it.
- Pure detector call (`subject.detect`, 1024 x 683 decoded frame at 640 px; 20 frames, 4 interleaved rounds, one process per condition per round; median of the round medians [min, max]), load 3.3 to 6.2:
  - m_exact 113 ms [97, 124]; m_fast 62 ms [58, 66]; s_exact 48 ms [46, 50]; s_fast 30 ms [29, 34]; n_exact 27 ms [24, 28]; n_fast 27 ms [17, 34].
  - n_fast is no faster than n_exact: at this size the n model is bound by something other than arithmetic (dispatch, mask decode in numpy, Python).
- Track, ms per frame (whole `track.track` wall over the 235 frames; includes the seed detection, JPEG decodes, NCC, the tracker's detector calls: 236 calls in every condition, one per frame plus the seed), single run:
  - m_exact 490 (load 9 to 15), m_exact2 257 (load 3.3 to 6.8; the same condition, same boxes), m_fast 301, s_exact 345, s_fast 238, n_exact 265, n_fast 275.
  - Against m_exact2 (the quieter baseline run): m_fast 1.17x, s_exact 1.34x, s_fast 0.93x, n 1.03 to 1.07x of the baseline's time. Against m_exact (loaded): m_fast 0.61, s_exact 0.70, s_fast 0.49, n_exact 0.54, n_fast 0.56. The two baseline runs differ by 1.9x, so the load noise is larger than the effect; the ms-per-frame table cannot decide the half-time criterion. The pure detector call (above) is the cleaner number: fp16 alone 0.55x, s fp32 0.42x, s fp16 0.27x, n 0.24x of the m fp32 call.
  - Whole-frame detector call inside the full pipeline (loaded run): median over 235 frames m_exact 294, m_fast 207, s_exact 224, s_fast 152, n_exact 190, n_fast 194 ms. These include the 8192 px JPEG decode at 1/8 or 1/4 scale, hence far above the pure call.
  - The detector is a minor part of a tracker frame once it is fast: m_fast pure call 62 ms of 301 ms per frame; the rest (JPEG decode of the 8192 px frame, NCC on the grey frame, measure) does not change with the model. This predicts that s_fast cannot get the track much below about 150 to 200 ms per frame by detector speed alone. Unverified: the split of the track time (no profile was taken).

## Caveats

- 7 bursts of 10 (three raw folders absent), one seed per burst, one run each (deterministic baseline). Bursts, not frames, are the bootstrap unit, with 7 of them the CIs are wide, and the upper bound of 0.000 on several differences comes from bootstrap samples that miss the crow and the pan142 bursts (the only bursts where those conditions differ).
- The references are agent references over the same detector family (A is the m model's own tracker; B follows m detections): both favour m, B in addition has no coverage where the m detector is blind (pan730, the crow stretch). Neither is human truth. The tracker trajectory is chaotic in the crow burst: any change of the detector, even fp16 on the same model, changes which frames are lost.
- Pass criterion check as asked (hit rate CI includes 0 or is above; lost not higher): on B, all five variants pass; on A, m_fast, s_exact and s_fast have CIs with an upper bound of +0.000 (include 0), n has CIs below 0. Lost frames are not higher for any variant (m_exact 12 is the highest). The `out` count is higher for s (13 and 19 against 9 for m_exact). These are the numbers, no adoption judgement.
- fp32 ncnn "exact" is not the CPU ONNX model; the ONNX fp32 reference of the viewer's earlier notes is a different backend.
- Not run: higher resolution, the INT8 CPU path, a bird-only model, the Nano tracker.
- Unverified: why the `out` count rises for s; why n_fast is not faster than n_exact (not profiled); that the load did not also change `m_exact2` timings (it ran at lower load than the first six).

## Reproduce

```
python analysis-scripts/track/det_speed_eval.py chain --models <models> --out <scratch>/out
python analysis-scripts/track/det_speed_eval.py run m_exact --models <models> --out <scratch>/out   # also m_exact2 m_fast s_exact s_fast n_exact n_fast
python analysis-scripts/track/det_speed_eval.py micro m_exact --models <models> --out <scratch>/out --tag r1   # per condition, rounds r1..r4
python analysis-scripts/track/det_speed_eval.py report --out <scratch>/out
```

`<models>` holds `yolo11{m,s,n}-seg.onnx` and the `.ncnn.param` / `.ncnn.bin` pairs.

## Decision (user, 2026-10-10)

"Go for the m fp16 model. The rest - drop." YOLO11m-seg in fast mode (ncnn fp16 on the GPU) is the detector for the
tracker. The viewer and `launch.py` already default to `--det-mode fast` (`af_viewer.py` main, `launch.py` step 7), so no
runtime change is needed; a viewer whose saved setting says `exact` must be switched in Settings. The s and n models and
the profiling of the non-detector part of a tracker frame are dropped.
