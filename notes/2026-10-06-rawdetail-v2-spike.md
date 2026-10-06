# rawdetail v2 spike (throwaway prototype)

Branch `rawdetail-v2`. Code: `analysis-scripts/rawnoise/rawdetail_v2.py` (prototype, throwaway) and the `eval_*.py` / `summarize_*.py` scripts beside it. Scratch outputs: `$MAGPIE_SCRATCH/rawnoise/v2/`. Scripts read `MAGPIE_SCRATCH`, `MAGPIE_RAWS`, `MAGPIE_SAMPLES`.

All labels here are synthetic or agent-made. No human labels exist locally. No verdict is given; numbers only.

## What v2 computes (one shared `rawcrop.sensor` decode)

1. Per-frame noise (review-2 estimator): quincunx G1 residual (G1 minus mean of 4 diagonal G2, variance / 1.25), 64 px tiles, q25 per mean bin (16 log-spaced bins) divided by chi-square factor 0.970, weighted fit through the origin on (mean, var - b), b fixed to the Dark Strip (mean of obv G1 and G2). Measured on band rows outside the AF box +/- 64 px. Pooled by median. High-band noise factor NF measured as q25 of G1 high-band spectral power over q25 of quincunx variance, divided by NF_WHITE 0.95.
2. G1xG2 cross-spectrum (plane FFTs, half-pixel phase, Hann, fx=0 / fy=0 lines dropped), z per band, state detail / lowsnr / nodetail (z = 3).
3. T64 tile ratio.
4. Blur radius, profile likelihood over sigma 0..8 (0.1) and beta 0.5..4.5 (0.2); state measured / lowerbound / unknown (z_REF < 3 unknown; measured needs z_hi >= 5, not at grid edge, width <= 1.5; lowerbound if lo >= 0.75).
5. v1 values in the same row (`lum_r2post`, `lum_z2_log10`, `v1_z_B2`).

Hann factors (sd of z on pure white noise, 200-1500 draws): window 240: ref 1.87, b2 1.90, tile REF 1.70, pooled tile 1.95; window 512: 1.97, 1.92, 1.69, 1.89. Set: ref 1.90, b2 1.90, fine 1.80, tile 1.70, pool 1.92 (theory about 1.94). NF_WHITE 0.95 from 1176 white tiles (gain recovered 2.95 for true 3.0).

## Pool key (correction 2)

- Key: (camera model, ISO, shutter mode, bit depth).
- Shutter mode: Canon MakerNotes FileInfo tag 0x0093, index 23 (exiftool `ShutterMode`: Mechanical, Electronic First Curtain, Electronic), read with `field.fastmeta.meta(cr3.read_head(path))`. `ContinuousDrive` and `Quality` come from the same call.
- Bit depth: `ceil(log2(white + 1))` from the decoder (`rawcrop.info['white']`).
- Columns: `noise_a` (raw DN), `a_norm = a / (white - black_G1) * 1e4`, per-frame `a_frame`, `nf_frame`, pooled `a`, `nf`.
- Local data: only Electronic and 14-bit frames, plus 16 Electronic First Curtain frames. No Mechanical, 12-bit or 13-bit frame exists locally; those cases are untested.
- ISO in `rawcrop.info` is the maker-note ISO (R1 reads 80000 / 102400 where EXIF says 65535).

## Test A: null windows

Synthetic (white noise 2500 DN, 60 windows per cell, sizes 240 / 512, ISO 400-25600, with and without pattern noise): v1 called sharp 5-20 %; v2 called 0 % (all nodetail, 1 lowsnr in 2400); sigma 0 %. sd of z_B2: v2 0.86-1.14; v1 0.98-2.62, growing with ISO. Full table in `synth_summary.txt`.

Real (R5 Mark II, 172 single-box park1 frames, ISO >= 1600, pooled a):

| windows | n | v1 sharp | v2 sharp | sigma sharp | sd z_B2 v2 | sd z_B2 v1 |
|---|---|---|---|---|---|---|
| Dark Strip | 95 | 55 (0.58) | 0 | 0 | 1.03 | 2.59 |
| flat sky, all | 153 | 22 (0.14) | 3 | 2 | 1.45 | 3.13 |
| flat sky, RAW-verified (<0.05) | 128 | 14 (0.11) | 0 | 0 | 1.03 | 1.46 |

Unfiltered flat sky: 3 detail, 3 lowsnr; those boxes are not flat (RAW block std/mean up to 0.25); sd z_REF 9.02 there (0.98 on verified).

## Test B: synthetic blur ladder (agent-made scenes, synthetic noise)

7 scenes (review-5 scenes 27, 73, 23 plus 4 low-ISO frames, sharpness unchecked), sigma 0-3 px, 20 reps. AUC sharp (sigma <= 0.5) vs soft (>= 1.5), scene bootstrap. At ISO 400-12800 every feature has AUC 0.97-1.00. At ISO 25600: lum_r2post 1.00, lum_z2 0.97, r2post_v2 0.98 [0.97, 1.00], raw_tr2 0.99, -sigma 0.98 (coverage 0.91). Spearman with true sigma, ISO 400: lum_r2post -0.87, r2post_v2 -0.86, raw_tr2 -0.94, -sigma -0.95 (lower at ISO 25600). Soft called sharp about 0 for all. Sharp called sharp: v1 about 1.0, v2 1.0 (0.89 at ISO 25600), sigma 0.56-0.68. The ladder is easy; it could not separate the features. Pattern noise (row/column sd 0.05 sqrt(b)) is too small to show G x RB vs G1 x G2 differences.

Assumptions: a = 2.6 ISO / 1000; OBV table from real ISO 1600 / 6400 / 12800; ISO 25600 = 4x the ISO 12800 values (b proportional to gain^2, assumed); ISO 400 = the ISO 1600 values (assumed).

## Test C: focus stacks (stack0929, 380 frames, 8 stacks), AGENT PROXY

Proxy: JPEG DoG band-pass energy (sigma 1 and 2 half-px) in the AF box, noise-floor corrected like `analysis-scripts/stacks/rawcurve.py` (which is RAW-based; this is a JPEG variant). Circular risk: proxy and features read the same scene contrast. Stacks split by time gap > 10 s or iso / fnum / focal length change; 7 of 8 are at ISO 12800, one at ISO 1600. The 30-frame stack is stack 0 here.

Mean per-stack Spearman with the proxy and median peak error (frames), stack-level bootstrap 95 % CI, 8 stacks:

| feature | mean rho | median peak error |
|---|---|---|
| lum_r2post | -0.17 [-0.27, -0.09] | 26 [7, 35] |
| lum_z2_log10 | 0.05 [-0.07, 0.16] | 0 [0, 1] |
| r2post_v2 | -0.35 [-0.51, -0.19] | 0 [0, 4] |
| raw_tr2 | 0.16 [-0.09, 0.42] | 8.5 [4, 16] |
| -sigma | 0.53 [0.42, 0.70] | 1.0 [0, 1.5] |

Cautions: v2 states over all frames: nodetail 303, lowsnr 56, detail 21, so r2post_v2 is mostly the constant prior -1.5; its "peak error 0" is an argmax tie landing on frame 0 where proxy peaks are at frames 1-9, and its negative rho is not a signal of anticorrelation worth reading. -sigma coverage is 0.10-0.30 (measured/lowerbound only), so its rho rests on few frames (stack 6: rho 1.00 on 5 frames). raw_tr2 coverage 0.16-0.57. Per-stack lines in `stacks_summary.txt`. The proxy peak sits at frames 1-9 in 6 of 8 stacks, which may reflect the sweep direction or the proxy; not checked visually.

## Test D: cross-body samples (45 frames: raw-samples 20 + one C-RAW R5 Mark II park1 frame per ISO)

a / (ISO/1000): R1 1.29-1.62; R5 2.61-3.69 (2.61-3.63 at ISO 12800 across frames); R5 Mark II 1.97-3.48 (2.5-2.7 typical). sd z_B2 on Dark Strip windows (3 per frame): v2 0.19-1.92, v1 0.31-8.19. All frames Electronic, 14-bit. Agent visual check on 13 panels (`bodyimg/`: JPEG crop, tile z map, hi/ref ratio clipped 0-1, so mostly dark): v2 states plausible; sharp text boxes show high REF z; R5 ISO 1600 sign judged moderately soft by v2 and looks so. This is an agent judgement.

## Pooling by key (R5 Mark II, 172 AF frames, all Electronic 14-bit)

a / (ISO/1000) is 2.5-2.7 for ISO >= 500 (median over frames 2.633, sd 0.190); ISO 100-320 give 2.8-3.6 with n = 1-2 per key. Per-frame a vs pooled: relative sd 0.042 (159 frames, keys n >= 3). Pooled vs own a at the AF box: median |dz_B2| 0.86, max 153; r2post_v2 median |d| 0.000, max 0.012; state changes 0 of 172. a_norm per 1e4 range grows from 0.18 (ISO 100) to 22.3 (ISO 12800); b from 19 to 7930. Per-key rows (n, a/(ISO/1000), per-frame sd, a_norm, b) are in `real_summary.txt`. The pooled nf column prints nan there (not stored in the rows; cosmetic).

## Electronic First Curtain vs Electronic (cam0929-card1, R5 Mark II)

16 EFC and 181 Electronic frames; only 6 EFC frames had an AF box and only ISO 12800 matched (n = 6 vs 8): a/(ISO/1000) 2.581 vs 2.582; b 8687 vs 7904 (about +10 %); nf 0.994 vs 0.982. Mechanical vs electronic is untestable locally.

## Test F: cost (ms per frame, perf_counter, loaded machine, load average 17-30)

| step | median | p90 |
|---|---|---|
| decode | 780 | 1680 |
| noise | 40 | 190 |
| cross | 11.5 | 84 |
| tiles | 10.7 | 114 |
| fit | 9.8 | 34 |
| noise_apply | 2.8 | 26 |

v1 about 22 ms.

## Test E: skipped

`base/selected.csv` does not exist (the disagreement base builder had not finished).

## Not built / unverified

- The earlier box-window a estimate was not built, per correction 1.
- Mechanical shutter, 12-bit and 13-bit (R5 H drive) never exercised.
- ISO 400 and 25600 OBV values and b proportional to gain^2 are assumptions.
- Timings from a loaded machine.
- Test C proxy is JPEG-side and agent-made; no human labels.
