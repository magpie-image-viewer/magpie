# Noise-matched Reference Swatches

Date: 2026-09-28. Branch `swatch-noise`. Display only: no focus value, band or ratings column changes, so `CACHE_V`, `MODEL_V` and `SCALE_V` stay as they are.

## Problem

A blur-scale swatch is a sharp reference crop blurred by the grade's disc. The disc also removes most of the reference's noise. A Soft swatch (4.5 px disc) keeps about a quarter of the reference's noise variance, so it looks much smoother than a real soft frame of the same ISO. At ISO 6400 and above a real soft frame is still grainy, and grain can pass for fine detail, so a clean swatch invites calling a soft frame sharper than it is.

## Method

The swatch gets the noise of the frame on screen (the target) after the blur. The code is in `field/blurscale.py` (`noise_model`, `frame_noise`, `add_noise`) and `BlurScale.swatch` in `af_viewer.py`.

1. **Noise model per frame.** `frame_noise` decodes a 512 x 512 region around the AF box and `noise_model` measures three things, in YCbCr:
   - the box noise estimate: the same estimator as the stored `fa_sn` (std of the sigma-1 high-pass residual divided by 0.62, median over the flattest quarter of the unclipped 16 px blocks);
   - a level curve: the same estimate per luma bin (0, 40, 80, 130, 180, 230, 256) over the region's flat blocks (lowest 35 % of local range, at least 12 blocks per bin), scaled so that its box value equals the stored `fa_sn`. JPEG noise in these files peaks at luma 40 to 80 and is about 40 % lower in highlights and deep shadows, so one sigma per frame is not enough;
   - a noise power spectrum on a 32 px grid: the median over the flattest 32 px tiles (4 to 64 of them) of the Hann-windowed spectrum after removing a quadratic trend, each tile normalised to unit luma power. Cb and Cr keep their power relative to Y.
2. **Calibration.** The estimator's 0.62 assumes a residual share that does not hold for white noise: the sigma-1 high-pass keeps 87 % of white noise, so the raw estimate reads 1.39 times the true sigma. `noise_model` converts with the measured spectrum: true sigma = estimate x 0.62 / sqrt(mean(psd x |1 - G|^2)). On synthetic white noise of sigma 2.67 this gives 2.64 (the uncorrected value was 3.72).
3. **Reference noise (design step 1).** Instead of denoising the reference, `add_noise` subtracts in the spectrum what the reference still carries after the blur: per frequency and channel, added power = max(0, target power - reference power x |disc OTF|^2), both at the swatch's median luma. Measured: the disc keeps 57 % of the reference noise variance at 2.25 px and 24 % at 4.5 px (median over the 54 comparisons). That residue is not negligible at small grades, so it has to be accounted for, and the subtraction does that without a denoise step that would also soften the reference's detail.
4. **Grain synthesis.** Seeded Gaussian white noise, filtered by the zero-phase filter sqrt(added power): the amplitude spectrum of the target's noise with random phase. The seed comes from the target's file signature, so the grain is the same for all grades of a frame and does not flicker. The noise is then scaled per pixel by the level curve at that pixel's luma and converted back to RGB.

## Validation

Throwaway scripts (`validate.py`, `summ.py`, `lat.py`, kept in scratch storage, not in the repository). Data: a field shoot of 2026-09-25, 54 frames in band *soft* from 36 bursts. For each burst the reference is the band-*sharp* frame with the highest `fa_p`. The bands are the viewer's own algorithm output, not human ratings. Swatches are compared at 256 px with a 256 px crop of the real soft frame. Sigma is the library noise estimator; HF share is the noise-spectrum power at f >= 0.25 cycles/px over the power at 0.05 to 0.25, reported as swatch divided by real frame. The difference column is the mean |log(swatch sigma / real sigma)|, matched minus clean, with a paired burst-bootstrap 95 % CI (negative: matched is closer to the real frame).

| ISO band | Frames / bursts | Disc | Clean sigma ratio | Matched sigma ratio | Clean HF ratio | Matched HF ratio | Diff, 95 % CI |
|---|---|---|---|---|---|---|---|
| all | 54 / 36 | 2.25 | 0.62 | 1.00 | 0.37 | 0.79 | -0.180 [-0.278, -0.079] |
| all | 54 / 36 | 4.5 | 0.29 | 0.94 | 0.14 | 0.83 | -0.828 [-0.966, -0.677] |
| all | 54 / 36 | 6.0 | 0.22 | 0.93 | 0.24 | 0.96 | -1.084 [-1.243, -0.916] |
| <1600 | 19 / 12 | 4.5 | 0.31 | 0.85 | 0.30 | 1.16 | -0.651 [-0.912, -0.367] |
| 1600-5000 | 20 / 13 | 2.25 | 0.62 | 1.02 | 0.43 | 0.81 | -0.102 [-0.260, +0.075] |
| 1600-5000 | 20 / 13 | 4.5 | 0.28 | 0.99 | 0.15 | 0.85 | -0.808 [-1.036, -0.551] |
| >=6400 | 15 / 11 | 4.5 | 0.31 | 0.92 | 0.01 | 0.64 | -1.077 [-1.238, -0.953] |
| >=6400 | 15 / 11 | 6.0 | 0.21 | 0.93 | 0.02 | 0.73 | -1.454 [-1.633, -1.321] |

Sigma ratios are medians; the matched interquartile range at 4.5 px is 0.78 to 1.07 over all frames. Matched swatches are within about 10 % of the real soft frames' noise in every ISO band; clean ones have a quarter to a third of it at the Soft grade. The only CI that crosses zero is 1600-5000 at 2.25 px, where the clean swatch still keeps most of the reference's noise. At ISO 6400 and above the grain is still somewhat too coarse (HF ratio 0.64 at 4.5 px): the JPEG's own noise reduction leaves low-frequency blotches in the flat tiles, and the median spectrum picks them up.

An earlier version (v1) scaled the level curve with all blocks of a luma bin (textured bins read up to 3 times too high), subtracted the reference's noise as a variance (it removed all of the added noise on some frames) and had no detrend (grain too coarse, HF ratio about 0.46). Flat blocks for the level curve, a quadratic detrend, the median spectrum and spectral subtraction fixed those. Shrinking the noise region from 768 to 512 px changed no median by more than 0.09 and cut the model time from 85 to 55 ms.

Side-by-side images (real soft frame, clean swatch, matched swatch at 4.5 px) were saved for two frames per ISO band in the scratch folder `swatch-noise/validate/` (`side_lt1600_*`, `side_1600-5000_*`, `side_ge6400_*`).

## Latency

Machine load about 8 on 16 cores. Minimum of 7 runs.

| Step | Time |
|---|---|
| Noise model of one frame (512 px region decode and statistics) | 52 ms (50 ms with `libfocuskern`) |
| 4 swatches at 96 px, clean / matched | 12.6 / 13.4 ms |
| 4 swatches at 256 px, clean / matched | 94 / 93 ms |
| Grain field per swatch | about 0.5 ms |

The model is computed once per frame and kept in an LRU of 64. In a headless viewer test the first matched swatch of a new frame (two noise models, reference crop, blur) took 0.13 to 0.2 s, and repeats 1 ms.

## Limits and untested

- The sigma metric is the same estimator family as the model's input, so the sigma agreement is partly by construction; the HF share is an independent check of the grain.
- No human perception test: whether matched swatches make ratings more consistent is not measured.
- Only Canon R5 Mark II JPEGs from one shoot. Other cameras, other picture styles and in-camera noise-reduction settings are untested.
- Tested on Linux only; the code is numpy only and has no platform-specific parts.
- `snapshot` / the ratings CSV does not record which noise setting was shown.
