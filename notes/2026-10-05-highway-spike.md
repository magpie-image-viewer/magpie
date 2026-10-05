# Google Highway spike (imgcore plan Task 6.1), 2026-10-05

Decision: stop after Step 2. sharplib keeps its hand-written per-ISA dispatch. The spike stays on sharplib branch
`highway` (commit `451ac65`, Highway 1.4.0) as a record; it is not merged.

## What was tried

- The `vecops` family (conv_h, conv_v, sqsum2, neg, rr_select, argmax2d, argmax_scratch) moved to one
  `src/vecops_hwy.cpp` with `foreach_target.h` dynamic dispatch, targets EMU128 (scalar), SSE2, AVX2, AVX3.
- No `MulAdd`, `-ffp-contract=off` unchanged, same reduction order.
- `sharp_set_isa` forced a target through `hwy::SetSupportedTargetsForTest` under a mutex.

## Results (Ryzen AI 7 PRO 350, GCC 16, taskset one core, median of 20, two rounds)

- Bit identity: identical to today's build at scalar, AVX2 and AVX-512 (FNV hash over all seven functions; NaN
  payloads canonicalised, today's build already differs in NaN payload between scalar and AVX). ctest 28/28,
  `parity.py check --isa all` 123 OK.
- Sum of the nine benchmark cases at 2048x1366, ms, today vs Highway:
  - scalar: 62.96 / 50.87 vs 51.35 / 51.17 (noisy on both sides; sqsum2 +16-25 %).
  - AVX2: 22.38 / 22.63 vs 23.32 / 22.83 (+1-4 %).
  - AVX-512: 21.04 / 20.91 vs 22.16 / 21.23 (+1.5-5.3 %; argmax with payload up to +9 %).
- End to end (`isa_test bench 2048 1366 30`, defocus map stage, best of 10): within about 1 % at every ISA.
- The first scalar port was 1.2-2x slower; one-lane Highway loops had to be replaced by plain loops and a load hoisted
  by hand to get back to parity.
- Build: configure and build 36 s vs 25 s wall; `libsharp.so` +127 KB (+3.4 %). Clang 22 builds; MSVC untested.

## Why stop

- No speed gain anywhere; AVX-512 and some scalar cases are slower by more than the plan's 3 % gate in the
  microbenchmark, even though the end-to-end stage is within noise.
- Forcing an ISA at run time needs Highway's test API (`SetSupportedTargetsForTest`), which is global state; using it
  in the runtime path of `sharp_set_isa` is not acceptable for a thread-safe library.
- The NEON path was dropped in the spike; keeping ARM would need more work, not less.
- The maintenance gain (one source instead of per-ISA files) does not outweigh a new dependency, slower builds and
  hand-tuning of the scalar target.

## Code size

- sharplib is already single-source per family: one `*_impl.inl` compiled once per ISA, per-ISA wrapper files of
  5-30 lines, and its own vector layer `src/simd.h` (369 lines).
- The vecops spike removed 478 lines (`vecops_impl.inl` 416, wrappers 48, `vecops.h` 14 net) and added 504
  (`vecops_hwy.cpp`) plus 24 in CMake: about +50 lines net.
- A full port touches about 2600 lines of family sources (kernels 1601, vecops 416, denoise 403, rawfeat 176). At
  best it removes `simd.h`, the wrappers and the hand-written dispatch, about 400-500 lines; the kernels are
  rewritten, not shrunk. Net saving estimate: 300-400 lines of about 3000 (10-15 %).

Revisit if sharplib needs an ARM or SVE path with real users, or Highway gains a supported runtime target override.
