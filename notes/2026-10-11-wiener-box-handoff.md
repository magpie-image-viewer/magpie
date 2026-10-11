# Wiener Box spike: handoff (sparrow, 2026-10-11)

Branch `wiener-box` (from main c68097a). Spike per `notes/eagle/2026-10-11-demosaic-sharpen-review.md` section 5. Human grades only (the 854 set: 835 usable rows, 47 bursts). Nothing is adopted; no version constant is bumped.

## What is on the branch

- `field/boxwn.py`: the variants (`VARIANTS`), the Wiener window geometry, the denoiser call (sharplib `sharp_raw_denoise_grey`, nscale through a local ctypes struct, no sharplib change), numpy Richardson-Lucy (Gaussian, 10 iterations), USM, bilinear fallback for frames without a finite Frame Noise slope.
- `field/rawgate.py` `_noise_read`: the one full decode is widened to the Wiener window; the Frame Noise band is cut back to its own rows, so the noise estimate is unchanged. The dict now also returns `wide` and `wn`.
- `analysis-scripts/rawnoise/wienerbox/`: throwaway scripts `w1_rows.py` (features per variant, `--bench N`), `w2_fit.py` (leave-one-burst-out refit, the merged10-fix protocol, kill checklist), `w4_maze.py` (maze check).
- Scratch `<scratch>/wiener-box/`: `wb_<variant>.part*.csv`, `w2_fit.txt` (all tables), `w3_bench.log`, `w4_maze.txt`, `w5_decode.py`.

## Numbers (all rows; paired vs merged10b; burst bootstrap 95 % CI, 1000 draws, seed 20261006)

- Binary pair accuracy: merged9n 0.933, merged10b 0.918, bil 0.923 (+0.005 [-0.003, +0.013]), WN1_none 0.921 (+0.003), WN1_usm 0.921, WN1_rl 0.920, WN1_rlf 0.922, WN05_none 0.922, WN05_rl 0.924 (+0.006 [-0.009, +0.017]).
- Pooled AUC: merged9n 0.908, merged10b 0.914, bil 0.916, WN1 variants 0.906-0.908, WN05_none 0.908, WN05_rl 0.912.
- ISO >= 6400 (12 bursts, criterion 2 does not apply): WN1 variants lose 0.013-0.015 pooled AUC vs merged10b, WN05 variants about 0.010, bil +0.003.
- Edge tiles missing of 835: merged10b 1, bil 16, every WN variant 0. On the 147 soft rows (grade <= 1): bil 3, WN 0.
- Kill checklist: [1] FAIL for every variant (best +0.006, CI crosses 0); [2] PASS in the one band with >= 20 bursts; [3] FAIL for every sharpened variant (best +0.003 for WN05_rl over WN05_none); [4] PASS (below).
- Timing (numpy RL, one thread, `perf_counter`, 12 frames over ISO, includes `cppbox.measure_u8`): bil 7.3 ms, WN1_none 9.7, WN1_usm 9.8, WN1_rl 16.6, WN1_rlf 14.3, WN05_none 7.7, WN05_rl 13.7. Widening the shared decode costs about +1 ms (`_noise_read` median 42.1 ms vs 41.0 ms on main, 12 frames, noisy). A C++ RL port is not needed for the 30 ms target.
- Maze check (24 flat windows, ISO >= 3200, gradient orientation, 16 bins): the Wiener greys show MORE orientation structure than bilinear (peak share median WN1_none 0.195, WN1_rl 0.147, WN05_rl 0.119, bil 0.090; flat 0.0625). The excess sits in axis-aligned bins (0, 8, 12), not diagonals: probably the uint8 staircase of the smooth denoised field in flat sky, not demosaic maze. Two WN1_none windows are fully constant (peak 0). The flattest-window test may be unfair to a smooth grey; read it as unresolved.

## Remaining if magpie wants to continue

- Nothing from this spike passes the criteria, so burst 705, docs, version bumps and the viewer smoke were not done.
- The edge-tile gain (16 missing tiles with bil, 0 with the Wiener grey) is real but not worth the model refit on this data.
- `w4_maze.py`: run `sh <scratch>/wiener-box/py.sh analysis-scripts/rawnoise/wienerbox/w4_maze.py 24`.
