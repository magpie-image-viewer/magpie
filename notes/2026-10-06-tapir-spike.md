# TAPIR / BootsTAPIR single-click tracker spike (2026-10-06)

Research, throwaway code, no verdict. Branch `tapir-spike`. Code: `analysis-scripts/track/tapir_eval.py` (stages prep, run, report, strips; the report reuses `point_eval3.py` and `point_eval2.py` machinery) and `analysis-scripts/track/tapir_onnx/` (export, ORT, WebGPU and ncnn probes; they expect to be run from a scratch folder with `onnx/` and `ncnn/` subfolders holding copies, plus `TAPNET_DIR` and `TAPIR_CKPT`). Bulk output (frames, `runs.pkl`, `report.txt`, strips, ONNX and ncnn files, venvs) is in `<scratch>/tapir-spike/`.

User goal: try DeepMind TAPIR on the user's labels, on the CPU and on the iGPU. Scope change from the user: no ROCm (no PyTorch ROCm, no MIGraphX); iGPU routes are Vulkan (ncnn via pnnx) and onnxruntime WebGPU only.

All labels are the user's own human labels (`points-2026-10-05`, src user + prop_ok), not agent labels.

## Licences

- tapnet code: Apache License 2.0 (`LICENSE`, "Apache License Version 2.0, January 2004"). Exception: `tapvid3d/` has its own licence (not used).
- Checkpoints: README "License and Disclaimer": "All pre-trained model checkpoints released in this repository and linked from this README (including TAP-Net, TAPIR, BootsTAPIR, TAPNext, TAPNext++, and TRAJAN weights) are also licensed under Apache 2.0." Apache 2.0 is compatible with GPL-3.0-or-later (one way: the combined work is GPL-3). The weights were trained on Kubric and BootsTAP used unlabelled internet video; the README gives no restriction beyond Apache 2.0.
- Tools, from package metadata: torch 2.14.1 (metadata: "Apache-2.0 AND Apache-2.0 WITH LLVM-exception AND BSD-2-Clause AND BSD-3-Clause AND BSL-1.0 AND MIT"), ncnn 1.0.20260526 and pnnx 20260526 (BSD-3), onnxruntime 1.30.0 and onnxruntime-webgpu 1.27.0 (MIT), onnx 1.23.1 (Apache-2.0). The webgpu wheel bundles Dawn; its licence was not checked inside the wheel.

## Method

- Protocol of round 3 (`notes/2026-10-05-point-track-spike3.md`): one click per target at the first visible user label, long run forward, never reseeded; truth = src user + prop_ok; 19 runs, 8 bursts, 777 scored visible rows and 95 occluded rows; hit@1 and hit@3 are shares of the width (1 % and 3 %), median error in % of the width; burst-cluster bootstrap (2000) 95 % CI; paired against H3 `H3_r4_b4_n3_s32` ("H3[L]") on the same rows with burst sign counts n+/n-/n0. No tuning.
- Frames: embedded JPEG decoded at half size (about 4000 px wide), the click maps into it.
- Two input choices (the only choices tested):
  - W: the whole frame downscaled to 512 x 768 (the 3:2 frame, scale about 1/10 of the half-size frame: the target is a few px).
  - C: a window of 25 % of the width, centred on the H3 prediction of every frame (so on the pan-cancelled prediction), resized to 256 x 256. The window follows H3, so C is "TAPIR refines inside the H3 window", not an independent tracker; where H3 is far off the target is outside the window and TAPIR cannot find it (tern, wagtail).
- Models: BootsTAPIR v2 offline (`boots`, pyramid level 1), causal BootsTAPIR run per frame online (`causal`), plain TAPIR panning checkpoint (`tapir`, input C only; no extra convs), TAPNext++ 256 (`tapnextpp`, input C only). Visibility = (1-sigmoid(occ)) * (1-sigmoid(dist)); lost score = 1 - that.

## Long run (777 visible rows, 8 bursts)

hit@1 / hit@3 in % with burst bootstrap 95 % CI, median error in % of the width, paired differences to H3 (percentage points) with sign counts (bursts better / worse / equal):

- H3[L]: hit@1 40.3 [23.4, 57.9], hit@3 56.8 [35.7, 75.7], median 1.46
- boots-W: hit@1 5.1 [0.7, 12.4], hit@3 16.7 [9.2, 24.4], median 5.94. d hit@3 -40.0 [-58.9, -19.6] 1+/7-/0; d hit@1 -35.1 [-53.1, -18.8] 0+/8-/0
- boots-C: hit@1 51.9 [31.3, 72.2], hit@3 68.3 [49.3, 84.3], median 0.83. d hit@3 +11.6 [+2.3, +22.3] 5+/1-/2; d hit@1 +11.6 [+5.9, +18.7] 7+/0-/1
- causal-W: hit@1 0.3, hit@3 1.8 [0.8, 2.6], median 14.36. d hit@3 -55.0 [-73.9, -33.8] 0+/8-/0 (suspicious, see caveats)
- causal-C: hit@1 54.1 [34.8, 73.4], hit@3 67.7 [49.8, 82.9], median 0.78. d hit@3 +10.9 [+1.4, +22.0] 5+/1-/2; d hit@1 +13.8 [+7.6, +20.7] 7+/0-/1
- tapir-C: hit@1 45.0 [28.2, 62.0], hit@3 65.0 [47.2, 80.3], median 1.32. d hit@3 +8.2 [-5.5, +21.7] 5+/2-/1; d hit@1 +4.8 [+1.6, +9.1] 6+/0-/2

src=user rows only (748 rows) give the same picture (the full tables are in `<scratch>/tapir-spike/report.txt`).

Survival (vis frames before the first error >= 3 %, median over 19 runs; share of runs never lost): H3 15.0 / 42.1 %; boots-W 0 / 5.3 %; boots-C 22.0 / 42.1 %; causal-W 0 / 0 %; causal-C 21.0 / 31.6 %; tapir-C 17.0 / 42.1 %.

Recovery within 5 frames after an occlusion episode (19 episodes in 4 bursts; wide CIs): H3 21.1 %; boots-W 21.1 %; boots-C 52.6 %; causal-W 5.3 %; causal-C 63.2 % (d +42.1 [+22.2, +60.1], 0+/4-); tapir-C 52.6 % (d +31.6 [+11.1, +50.0]).

Box tolerance table (0.25 x box diagonal, 323 rows, 3 bursts with a box target): H3 53.3 %; boots-C 68.7 %; causal-C 69.0 %; tapir-C 67.5 %; boots-W 31.9 %; causal-W 2.8 %.

Per burst (hit@3 % / hit@1 % / median), H3 vs boots-C vs causal-C: crow-ground 59/49/1.03 vs 100/57/0.82 vs 100/79/0.60; crow-sky 39/32/11.15 vs 59/49/1.12 vs 58/57/0.35; reeds 70/56/0.37 vs 70/69/0.22 vs 70/68/0.27; sky-birds 100/58/0.84 vs 93/89/0.30 vs 88/79/0.37; soccer 51/20/1.89 vs 69/23/2.07 vs 68/24/1.90; tern 7/1/88.97 vs 12/10/24.68 vs 18/18/24.11; tit-leaves 100/100/0.37 vs 100/100/0.15 vs 100/100/0.21; wagtail 11/10/27.60 vs 30/21/25.76 vs 28/16/25.43. Full table with every column in `report.txt`.

Occlusion output as a lost score (AUC, burst bootstrap CI):
- vs occluded rows (95 occluded vs 777 visible): boots-W 0.573 [0.388, 0.853]; boots-C 0.625 [0.498, 0.804]; causal-W 0.530; causal-C 0.652 [0.527, 0.793]; tapir-C 0.665 [0.542, 0.798]. Weak: the visible flag does not separate the user's occluded rows.
- vs error >= 3 % on visible rows: boots-C 0.983 [0.970, 0.995]; causal-C 0.987 [0.954, 0.997]; tapir-C 0.965 [0.912, 0.997]; boots-W 0.758 [0.579, 0.875]. High, but the C crop follows H3 and a target outside the crop forces a low visibility: partly circular with the crop, and 246 to 272 of 777 rows are lost. Not an independent proof.

## Strips

`<scratch>/tapir-spike/strips/{tern-flight-0807-t2,wagtail-flight-0503-t2,soccer-0613-t2}.png`; green circle user label, blue H3, orange boots-W, magenta boots-C. Seen:
- tern t2: the user's point is on the fish; H3 and boots-C track for 3 frames, then both vanish out of the window (the fish is occluded at f3 and f6 and H3 is far away after that); boots-W jumps to the water after f9 and never returns.
- wagtail t2: boots-C stays on the head to f29, then drifts down the wing; H3 is off the bird from f29; boots-W is off from the first occlusion.
- soccer t2: the user's point is on the head; H3 and boots-C both drift to the left/back of the head from f6 and stay together (the crop follows H3, so TAPIR starts from a wrong window and cannot pull back); boots-W is outside the head.

## Routes, what works, speed

CPU numbers: measured on 2 Zen 5c cores (CPUs 5,7,13,15 with `taskset`, 4 threads) while the other 12 CPUs were busy with other jobs. All are per frame.

- PyTorch CPU (tapnet torch port): works. In the evaluation pass: boots-W 2163 ms (512 x 768, offline model over the whole run), boots-C 240 ms, causal-W 4933 ms, causal-C 558 ms, tapir-C 115 ms (medians over 19 runs, taken partly while the machine was loaded; the first pass ran unpinned).
- ONNX export: the offline model does not export. Error: `Unsupported: ONNX export of operator GridSample with 5D volumetric input` (the 5D `grid_sample` in `map_coordinates_3d` used for the query features). The causal per-frame step exports once the query features are precomputed in PyTorch (opset 17, TorchScript exporter, 297 inputs: the frame, 8 query-feature tensors, 288 state tensors). Exported at 256 x 256 (220 MB) and 512 x 768 (224 MB; needs a patch of the pyramid-size helper to take ints). Workaround for the ORT graph optimiser: `ORT_DISABLE_ALL` (basic level fails with `GetIndexFromName ... Attempting to get index by a name which does not exist: /Concat_40_output_0 for node: /Reshape_39_new_reshape`).
- ORT CPU vs PyTorch (same step): tracks equal within 0.06 px on 6 frames at 512 x 768, logits within 1e-3. ORT CPU: 427 ms per frame at 256 x 256 (torch eager 502 ms) and 3731 ms at 512 x 768 (torch 4006 ms), 4 threads, `exp3.py`.
- onnxruntime WebGPU (vendor neutral: Dawn over Vulkan, runs on RADV on the AMD Radeon 860M): works. The wheel exists for Python 3.14 only, so a separate venv. Output equals CPU (max diff 5e-5 in logits at 256 x 256; 1.7e-6 in the backbone). Whole causal step per call: 127 ms at 256 x 256 (ORT CPU 303 ms in the same script), 1027 ms at 512 x 768 (CPU 2037 ms). Backbone only 256 x 256: 84 ms (CPU 212 ms). Tool: `wgpu.py` (ORT `InferenceSession` with `WebGpuExecutionProvider`, 5 to 10 runs after a warm-up, median not taken: mean of the loop). That the GPU is used: results differ from the CPU at 1e-6 and the GPU load rises; with no ICD the session falls back to the CPU with maxdiff 0.0.
- ncnn Vulkan (vendor neutral, RADV device 0). Whole step: pnnx converts it (2563 layers) but ncnn cannot load it: `layer Tensor.index not exists or registered` (199 advanced-index layers, plus `torch.tile`, `torch.lt`). Backbone only (ResNet + extra convs, 256 x 256): conversion works, but the version with the final permute and L2 normalise gives wrong output on Vulkan and CPU (max diff about equal to the output magnitude) and NaN on CPU; the raw version (NCHW, normalise in numpy) is right on Vulkan (max diff 0.04 against an output max of 1.9, from the extra-conv LayerNorm; the ResNet alone 0.004). Raw backbone timing: ncnn CPU 153 ms (and nondeterministic: NaN or wrong values from run to run with this input, not understood), Vulkan fp32 37.6 ms, Vulkan fp16 18.2 ms (max diff to fp32 0.054). `rawtime.py`. That is the backbone only; the iterative refinement is not converted, so no ncnn tracker.
- Skipped by instruction: ROCm and MIGraphX (AMD only). DirectML would be Windows only.
- TAPNext++: PyTorch port exists, checkpoint 2.5 GB, Apache-2.0. The C run was started (pinned, 2 cores) and cut for time before any result; no TAPNext++ numbers.

## Caveats and unverified

- Input C is not independent of H3 (the window follows the H3 prediction); read it as H3 plus a TAPIR refiner. A fairer "pan-only window" variant (window moved by the pan alone) was not run.
- causal-W is nearly always lost (763 of 777 rows). The offline boots-W is also poor, but 0.3 % hit@1 is much lower; it may be a bug in my causal path at 512 x 768 (resolution pyramid, causal state). The ORT and torch steps agree with each other, so a shared error cannot be excluded. Not investigated.
- Occlusion output, the AUC against the error, is partly circular with the crop (above).
- CPU timings are from 2 Zen 5c cores shared by two Python processes at times; timings of the evaluation pass are not idle numbers.
- 19 runs in 8 bursts; CIs are wide; tern, wagtail and crow-sky dominate the spread.
- Only 4 of the 8 bursts have occlusion episodes (19 episodes).
- TAPNext++ (any input) and plain TAPIR on input W were not run to completion.

## Handoff

- Done: all of the above. Remaining: TAPNext++ C run (`python analysis-scripts/track/tapir_eval.py run --models tapnextpp`, pinned `taskset -c 5,7,13,15`, 4 threads), then `report`; investigate causal-W; a pan-only window variant of C.
- The `tapir_onnx/` scripts are copies for a scratch folder with `onnx/`, `ncnn/` and `ckpt/` subfolders; set `TAPNET_DIR` and `TAPIR_CKPT`.
