# NN training speed on the local CPU (spike, 2026-10-15)

Feeds the question: which round-3 training strategies of `2026-10-15-nn-v2-handoff.md` (sections 1.1, 3, 4) can run on this machine.
No training for results was done; every number below is a timing of random-input steps.

## Machine and protocol

- CPU: AMD Ryzen AI 7 PRO 350 (Zen 5, 8 cores, 16 threads), Radeon 860M iGPU (gfx1152), no CUDA, Linux.
- Software: torch 2.14.1+cpu (default `torch.get_num_threads()` = 8), onnxruntime 1.31.0, venv in scratch
  (`magpie-data/_scratch/nn-design/venv-cpu`, 1.1 GB). Raw timings: `magpie-data/_scratch/nn-design/cpu-speed/*.json`.
- Script: `analysis-scripts/nn/cpu_speed.py` (throwaway). Models: Architecture A (84,523 parameters) with every hidden
  channel count times k (k = 1, 2, 4, 8). Input is `[B, 2, 272, 272]` random float32 (the real planes are 271 x 271).
- Step = forward + backward + AdamW update. Each number is the median of 20 steps after 5 warmups. B = 2 is one pair
  (two crops), B = 16 is 8 pairs.
- ONNX: opset 17 export (legacy TorchScript exporter, dynamic H and W), onnxruntime CPU provider, 8 intra-op threads,
  batch 1, 272 x 272 plane window (a 480 px crop), median of 20 after 5 warmups.
- One timing run was done in sequence with nothing else heavy running, but a single run: k = 8 at B = 2 is clearly noisy
  (1878 ms at 8 threads versus 1135 ms at 16 threads) and should not be trusted to better than a factor 1.5.

## Results

| k | parameters | GFLOP per crop forward | train ms, B=2, 8 thr | B=2, 16 thr | B=16, 8 thr | B=16, 16 thr | ORT CPU forward ms, 8 thr |
|---|---|---|---|---|---|---|---|
| 1 | 84,523 | 1.54 | 42.8 | 67.8 | 400.7 | 521.3 | 9.0 |
| 2 | 336,723 | 6.07 | 92.4 | 145.7 | 882.5 | 1101.8 | 17.0 |
| 4 | 1,344,163 | 24.11 | 279.3 | 562.9 | 2781.2 | 2838.4 | 95.9 |
| 8 | 5,371,203 | 96.10 | 1877.9 (noisy) | 1135.0 | 9783.1 | 9189.7 | 362.3 |

(GFLOP counts a multiply-add as 2 FLOP, from `torch.utils.flop_counter`.)

- 16 threads are not faster than 8 (the 16 are SMT siblings): slower at B = 2 for k = 1 to 4, equal at B = 16. Use 8 threads.
- Training cost per crop at B = 16, 8 threads: 25.0 ms (k = 1), 55.2 ms (k = 2), 173.8 ms (k = 4), 611 ms (k = 8).
- Check against the kit note: 20,000 steps of Architecture A at B = 2 is 20,000 x 42.8 ms = 14 min, in line with
  "about 30 min" in `TRAINING-WINDOWS.md` (that figure probably included evaluation).

## Loader

The pair trainer (`train_pairs.py` in `nn-train-export`) precomputes `network_input` for every valid frame once: 2.25 ms per
frame (median of 40), 672 valid frames, so 1.5 s in total, then keeps tensors in memory. Loading does not dominate at any
width; at k = 1 and B = 2 the data cost per step is a memory index. `pairs.csv` has 1669 rows, 1167 of them real
frame-vs-frame pairs (a, b below 30) over 575 distinct frames. (The brief says 1108 pairs; I use 1108 below as
instructed. The 1167 count would add 5 %.) I did not time the full `train_pairs.py` loop; its design is one optimizer step
per epoch over all frames, not a per-pair step.

## Wall-time estimates (this CPU, 8 threads, timings above)

Arithmetic: steps x ms per step. Pair-sampled: 120 epochs x 1108 pairs. Frame-deduplicated: each epoch scores each of the
575 distinct frames once (cost = 575 x per-crop B = 16 time) and takes one step on a loss over all pairs, as `train_pairs.py`
does. 5-fold CV multiplies by 5. Evaluation passes are not included (forward only, roughly one third of a training pass).

| k | 20,000 steps, B=2 | 20,000 steps, B=16 | 120 epochs of 1108 pairs, B=2 (132,960 steps) | 120 epochs, 8 pairs/step (16,680 steps) | 120 epochs frame-deduplicated | same, 5 folds |
|---|---|---|---|---|---|---|
| 1 | 14 min | 2.2 h | 1.6 h | 1.9 h | 29 min | 2.4 h |
| 2 | 31 min | 4.9 h | 3.4 h | 4.1 h | 1.1 h | 5.3 h |
| 4 | 1.6 h | 15.5 h | 10.3 h | 12.9 h | 3.3 h | 16.7 h |
| 8 | 10.4 h (noisy; 6.3 h with the 16 thr time) | 54 h | 69 h | 45 h | 11.7 h | 59 h |

Reading: a 1 to 2 M model (k = 4, 1.3 M) fits S1 locally if training shares frame passes (3.3 h per run, 17 h for 5 folds,
overnight). Per-pair sampling costs about 4 times more because each pair scores 2 crops where the deduplicated epoch
scores 0.52 crops per pair. The 5.4 M model (k = 8) costs 12 h per single run with deduplication and about 2 to 3 days per
5-fold or per-pair run: not practical for S1 sweeps here, only for one final run. The 4070 laptop (Windows kit) is the
place for k = 8. Memory for a deduplicated k = 8 epoch as one graph (575 crops) does not fit in RAM; it needs gradient
accumulation over chunks (same compute).

## Does 5 M parameters fit the 100 ms inference budget?

No, not with this architecture scaled by width. k = 8 (5.37 M, 96 GFLOP per 272 x 272 crop) takes 362 ms on 8 threads
with onnxruntime CPU: over the 100 ms target, inside the 500 ms CPU fallback bound. k = 4 (1.34 M, 24 GFLOP) takes 96 ms,
just inside 100 ms. The cost is FLOPs, not parameters: widening multiplies FLOPs by k squared, with the high-resolution
early layers dominating. A 5 M variant that puts its parameters in the low-resolution layers (deeper at stride 8 and
above, narrow at full resolution) would cost far fewer FLOPs; I did not test one. The k = 4 jump (24 to 96 GFLOP gives
5.6x time, versus 2x for k = 2) suggests onnxruntime leaves its fast kernels at larger widths, so ORT times are
not linear in FLOPs and each candidate must be timed.

## iGPU check (PyTorch ROCm on gfx1152): no, not usable out of the box

Evidence (about 5 minutes, nothing installed):
- `/dev/kfd` and `/dev/dri/renderD128` exist (the amdgpu driver is loaded; lspci: "Krackan [Radeon 840M / 860M Graphics]").
- No ROCm userland: no `/opt/rocm`, no `rocminfo`, `rocm-smi` or `clinfo`. Only Mesa Vulkan (`vulkan-radeon`) is installed.
- The official PyTorch ROCm wheels (`download.pytorch.org/whl/rocm7.2`, torch 2.14.1+rocm7.2) are built for a fixed arch list; I
  did not download one (multi-GB) to confirm gfx1152 is outside it.
- AMD's nightly index lists a `gfx1152` folder, but it holds only the ROCm SDK libraries (`rocm_sdk_libraries_gfx1152`,
  637 MB) and no `torch` wheel. A torch wheel exists only for `gfx1151` and `gfx110X-all`; using those on gfx1152 would need
  an unsupported `HSA_OVERRIDE_GFX_VERSION` trick plus several GB of disk (33 GB free) and a Python 3.12 venv (system is 3.14).
- Not tried by running it. Even if it worked, this iGPU (8 CUs) is unlikely to beat 8 Zen 5 cores by a clear margin for
  conv training; I recommend not spending time on it. Status: unverified by execution.

## Unverified items

- Single timing run; k = 8 at B = 2 is noisy; the 8 vs 16 thread order flips there.
- Estimates use random inputs and a synthetic loss (mean of two output channels); real steps add the pooling head,
  Bradley-Terry loss and data indexing (small).
- No deduplicated-epoch measurement with a real graph over 575 crops; the 575 x per-crop figure assumes linear scaling
  from B = 16.
- The ORT k = 4 anomaly (95.9 ms) was measured once.
- Original GPU speedup (4070 laptop) not measured.

## Rerun

    <scratch>/nn-design/venv-cpu/bin/python -I analysis-scripts/nn/cpu_speed.py --part train --out train.json
    ... --part onnx --tmp <scratch>/cpu-speed --out onnx.json
    ... --part loader --data <scratch>/nn-train-export --out loader.json
