# hawk-browse: browsing and burst-track speed (handoff, 2026-10-17)

Integration branch `hawk-browse` (from main `ea237d0`). Every merged change is a pure speed change: no stored value, level, score or detector output moves, so no version constant was bumped. The full idea ledger, with every verdict and number, is in `<scratch>/hawk-browse/LEDGER.md` (`$MAGPIE_DATA/tmp/hawk-browse/` on the author's machine).

## Goal

1. Measure browsing (image switching, first-pass analysis, burst subject selection) and make it faster without changing any result.
2. After a priority change from the owner: make the burst subject track (T + click, `POST /api/track`) at least 2x faster on a quiet host.

## What is on the branch

| Commit | Change | Measured gain |
|---|---|---|
| `3733f1e`, `bb604a9`, `b6c2a52` | `tools/bench_browse_page.py` (key press to paint in headless Chrome) and `tools/bench_browse.py` (first pass, per-frame requests, burst track), documented in `docs/viewer/DEVELOPMENT.md` "Browsing benchmarks" | tools |
| `0188945` | `rawcrop._demosaic` runs each Malvar filter only on the Bayer sites that use it | pass 1: instructions -7.9 %, cycles faster in 7 of 7 pinned pairs |
| `a2fce83` | `fk_luma_mhc_u16` in `field/native/focuskern.c`: black, gain, demosaic and luma in one C pass (numpy fallback kept) | pass 1: instructions -10.3 % against the same tree with focuskern; luma 15 ms -> 0.8 ms per window |
| `9ab0ed4` | `tone_m` with in-place float32 operations | pass 1: instructions -1.15 % |
| `429e995` | a second detector session (child process) during a burst track, `MAGPIE_DET_SESSIONS` | R52_0540 10.85 s -> 9.05 s; none on R52_0591 |
| `8a64d1a` | burst measurements start during the track even when the seed row has no class | R52_0591 33.2 s -> 26.5 s |
| `aea7781` | detector warm-up once a folder is idle, `MAGPIE_DET_WARM` | first `/api/trackcands` 1.02 s -> 0.34 s |
| `92de52f` | burst measurements run as jobs in the analysis process pool (8 frames at a time), `MAGPIE_TRACK_POOL` | R52_0591 26.1 s -> 23.6 s |

Integration check of `92de52f` against `9ab0ed4` (4 interleaved pairs per burst, fresh viewer per run, folder settled first, user configuration with both native libraries): R52_0591 33.95 s -> 23.90 s (1.42x), R52_0540 10.53 s -> 8.20 s (1.28x). `/api/track` output identical in all 16 pairs. The frozen accuracy check passes 101 of 101 artifacts.

## Pending outside this repository

- **sharplib patch** (bit-identical): `sharp_track_peaks` scores adjacent windows in vector lanes and splits map rows over threads (`VecOps::ncc_block`, new export `sharp_track_peaks_mt`, ABI stays 4). Patch and commit message: `<scratch>/hawk-browse/h10/sharplib-h10.patch`, `COMMIT_MSG.txt`, against sharplib `8fc99da`. ctest 40/40 on scalar, AVX2 and AVX-512 with GCC and Clang; 349 of 349 inputs memcmp-identical for 1, 2, 4 and 8 threads. The tracker on R52_0591 drops from 17.6 s to 6.6 s. With the patched library, the whole track takes 23.8 s on `9ab0ed4` and 19.2 s on this branch, so the original 33.95 s becomes 19.15 s (1.77x). MSVC and NEON were not built. Apply it in `../sharplib`, run its tests and rebuild; Magpie needs no change.
- The owner's 2x target needs the measurement side cut further. With the fast tracker, the track is bound by measurement throughput: about 2.0 s of worker time per frame (box measurement 0.78 s, Subject-mode features 1.28 s). The Subject-mode C++ port is a separate job (branches `subject-measure-cpp`); its gain adds to this branch.

## Not merged (numbers in the ledger)

- `hammer-browse-6`: zoomed-view prefetch of two frames ahead and one behind. Held-key full paints 4x more often (p50 205 ms -> 46 ms), but up to 900 MB of bitmaps (was 540 MB) and noisy numbers. Needs the owner's decision and a woodpecker pass.
- `proto-lossy-track`: lossy track ideas, measured only. Lower detector input for the tracker changes levels and can make the track diverge (R52_0744). Reusing the tracker's detection instead of `segment_box` keeps every level on R52_0591 and R52_0540 but drops 10 Subject masks on R52_0744.
- Rejected: crxfast line-decoder tweaks, glibc malloc tuning, sharing the RAW decode between box and zone measurement, the process pool before speculation existed.

## Findings to follow up

- With `libboxkern` loaded, `ring_lapn` and `box_lapn` differ from the numpy path by up to 9.6e-9 (CLAUDE.md rule 9 says the kernels must be bit-identical).
- `/api/track` asked before a folder has settled measures rows that are still changing, so its output can differ between runs. One settled base run also showed `box_row.raw_sums` differing at about 1e-7 relative.
- `field/native/boxkern.c` already has tile-value and outline-point kernels that `focus_abs` does not use.

## Commands

```sh
source <magpie-data>/agent-env.sh
python tools/bench_browse.py <w2 folder> --scratch <scratch>/bench --port 8104 --stages first,requests,burst
python tools/bench_browse_page.py <w2 folder> --scratch <scratch>/page --port 8105 --modes grid,view,viewz
# accuracy against the frozen baseline (scratch validator, not tracked)
HAWK_PORT=8108 HAWK_TIMING_PORT=8109 python <scratch>/hawk-browse/verity/validate.py check \
    --base-src <scratch>/hawk-browse/verity/base-src --frozen <scratch>/hawk-browse/verity/baseline \
    --cand-src <tree without libboxkern> --scratch <scratch>/val --no-timing
```
