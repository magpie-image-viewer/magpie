# TAPIR point tracker: parked (2026-10-06)

> **Historical, not a current plan (2026-11-03).** The owner is not pursuing TAPIR. The comparison and timings below
> describe the trackers and hardware tested at the time, not a comparison with the current runtime.

Decision by the user on 2026-10-06: "Park tapir, leave a note and remove its leftovers."

## Why parked

- Whole-frame TAPIR / BootsTAPIR (512x768) does not track these bursts: boots-W hit@3 16.7, d hit@3 -40.0 [-58.9, -19.6] vs H3 (user labels, round-3 long run, 777 rows).
- As a refiner on a 25 %-width crop centred on the H3 prediction it helps H3 (causal BootsTAPIR: hit@1 +13.8 [+7.6, +20.7], hit@3 +10.9 [+1.4, +22.0], recovery 63 % vs 21 %), but it stays well below the seed-match methods (XFeat 74.1, Leapfrog Steering 91.5 hit@3) and cannot recover when H3 is off the target.
- Cost: 115-560 ms per frame on CPU; 127 ms per causal step at 256x256 on the iGPU through ORT WebGPU (Python 3.14 wheel only). ncnn runs the backbone only (18 ms fp16); the full step does not load (`Tensor.index` missing).
- The fast tracker work moved to XFeat seed match + Leapfrog Steering + H3 in a single C++ runner (notes/2026-10-06-breakthrough-c.md, -d.md, ptrack-runner).

## If revisited

- Use it only as a crop refiner after the fast tracker, on the iGPU (ORT WebGPU or a fixed ncnn conversion), and only on frames flagged low confidence.
- Open items: the causal-W 0.3 % hit@1 result is probably a bug; TAPNext++ was never scored; a pan-only crop variant would separate H3 from TAPIR.
- Code and full numbers: `analysis-scripts/track/tapir_eval.py`, `analysis-scripts/track/tapir_onnx/`, `notes/2026-10-06-tapir-spike.md`. Licences: tapnet code and all released checkpoints Apache-2.0.

## Leftovers

The scratch folder (venvs, checkpoints including the 2.5 GB TAPNext++ file, runs.pkl, strips; 22 GB) was deleted on 2026-10-06. Re-running needs a fresh venv with torch and the tapnet checkpoints.
