# Demosaic, denoise and sharpening for our own RAW luminance of the AF box (eagle, 2026-10-11)

Question (the user): reprocess the RAW ourselves; review existing demosaicking and sharpening; pick the best and the fastest
for one application: the 8-bit grey of the AF box (+32 px) that the C++ library box measurement reads (fa_p, fa_tile75,
edge tiles; `field/cppbox.measure_u8`), so that within-burst ranking recovers what the camera JPEG gives.

Labels: all accuracy numbers below use the user's own grades (**human**, the 854 set, 835 usable rows, 47 bursts).
Prototype code: `notes/eagle/proto/2026-10-11-demosaic-sharpen.py` (pipelines), `notes/eagle/proto/2026-10-11-demosaic-sharpen-eval.py`
(metrics). Raw outputs in scratch `_scratch/eagle/demosaic/` (`rows.csv`, `eval_*.txt`). No runtime code changed.

## 1. Answer

1. The demosaic does not matter for this measurement; noise handling does. Bilinear, Malvar-He-Cutler (MHC) and a
   Hamilton-Adams edge-directed green give the same fa_p pair accuracy within 0.01 on all 835 rows (0.790 to 0.796).
   Fancier edge-directed methods (PPG, AHD, RCD, LMMSE, AMaZE) refine the same choice HA makes; nothing here suggests they
   would move the box measure, and they cost more.
2. The best pipeline is: the sharplib Bayer Wiener denoiser (`sharp_raw_denoise_grey`, already ours, GPL-3.0-or-later),
   which also does the luminance reconstruction, then mild deconvolution sharpening (Richardson-Lucy, Gaussian PSF sigma
   0.7 sensor px, 10 iterations; or an unsharp mask, nearly equal). Pipeline name in the tables: `WN_rl` / `WN_usm`.
   - fa_tile75 within-burst binary pair accuracy, all rows: WN_rl 0.874 vs JPEG 0.848 (+0.026 [+0.001, +0.050]) vs the
     shipped pruned RAW (PMHC_none) 0.749 (+0.125 [+0.095, +0.157]). It beats the JPEG.
   - fa_p: WN_rl 0.805 vs JPEG 0.831 (-0.026 [-0.069, +0.042]) vs PMHC_none 0.743 (+0.062 [-0.029, +0.120]).
     The library p model was fitted on JPEG greys; on a denoised grey (noise sigma 1.1 against the JPEG 3.3) it loses at
     ISO >= 6400 (burst 106). Expect a refit of the merged form (or a partial denoise strength) to fix part of this.
3. Fastest acceptable: full decode + bilinear (or green-only) luma, no sharpening (`BIL_none`). fa_p 0.796 (+0.053
   [-0.007, +0.089] vs PMHC_none), tile75 0.792 (+0.043 [+0.013, +0.084]), 16 of 835 frames lose the edge tile (JPEG 0).
   Cost: a 3x3 normalised convolution, cheaper than MHC.
4. Do not sharpen without denoising. USM or RL on a noisy (not denoised) luma raise the library noise sigma 2x, make the
   edge test fail (MHC_rl: 203 of 835 frames without a tile) and lower tile75 accuracy. Sharpening on the pruned decode
   lowers fa_p accuracy (-0.042 to -0.049, CI excludes 0).
5. The pruned decode (merged10's input) is the main cause of the within-burst loss, not the demosaic: full-decode MHC
   alone gains +0.049 fa_p / +0.033 tile75 pair accuracy over the pruned one.

Ranked recommendation:
1. `WN + RL` (or `WN + USM`): best. Port cost: none for the denoiser (exists in C++, AVX2/AVX-512 builds), a separable
   Gaussian RL of 10 iterations (20 separable blurs of radius 3, about 0.3 ms on a 256 x 256 box in C++, estimated).
2. `WN` alone: tile75 equal to the JPEG (+0.001), half the gain of (1). Use if sharpening adds risk.
3. `BIL_none` full decode: fastest; closes about 60 % of the fa_p gap and 40 % of the tile75 gap.
Not recommended: MHC/HA/any demosaic + sharpening without denoise; anything on the pruned decode.

## 2. Observation model

Per frame, AF box window, sensor px:

    mosaic = CFA( scene * h_lens * h_defocus * h_OLPF * h_pixel ) + n,   var n = a m + b  (Frame Noise, Dark Strip)

The library measure takes local steepest gradients relative to the local contrast in tiles, gated by its own noise
estimate of the grey (`noise_sigma`). What decides the within-burst ranking:
- the steepness signal: frequencies 0.1 to 0.35 cycles/sensor px, where defocus of 1 to 1.5 px changes the MTF most;
- the noise in the gradient: it adds a positive bias to the steepest gradient (a max over noisy samples) that is the same
  for sharp and soft frames, so it compresses the sharp-soft difference, and it makes the edge-tile test fail.
JPEG: camera demosaic + NR + sharpening (Picture Style Standard, sharpness "slightly high", strength 4 per EXIF reading on
the original R5) raise the steepness band and lower the noise. Our plain luma had neither; the pruned decode lowered the
noise by removing the finest wavelet band, which also removes the steepness signal (pruned medians fa_p 0.112 vs JPEG
0.337, raw-first note).
Why the demosaic cannot matter much: the luma is about 0.6 G; G sits on a quincunx at full density; bilinear, MHC and HA
differ above about 0.35 cycles/px and on coloured edges, where the OLPF (fitted on the R5 Mark II, Canon spec) already
removed most of the signal. The tests confirm: differences 0.01 or less.

## 3. Review of existing methods (for this application)

Licence note: the project is GPL-3.0-or-later, so GPL-3 code (RawTherapee, darktable, RCD repository) is compatible; we
still write our own code from the papers. Sources: RawTherapee `rtengine/*.cc` headers, RawPedia, darktable manual,
IPOL MHC article (URLs in section 7).

Demosaic:
- Bilinear: independent channel interpolation, zipper and false colour on coloured edges. Luma loses some 0.3 to 0.5
  cyc/px (synthetic: 10-90 % width 3.07 vs truth 2.56 sensor px). Lowest noise of the full-decode luma (library sigma
  3.4 vs MHC 5.4: the 3x3 average is a low-pass). Cost about 6 ops/px. Licence: trivial. Best fastest pick.
- Malvar-He-Cutler 2004 (current runtime, `field/rawcrop.py`): 5x5 linear, Laplacian cross-channel correction, within
  5 % of the optimal linear filter; sharper (synthetic width 2.64) but amplifies noise (sigma 5.4). About 13 MAC/px.
  Patent US7502505 (Microsoft); our implementation is from the paper. No ranking gain over bilinear here.
- Hamilton-Adams 1997 (Kodak patent US5629734, expired): directional green from gradients plus own-colour Laplacian;
  colour differences for R/B. The core of PPG, AHD, RCD, LMMSE. Same result as MHC here (fa_p 0.790), noise sigma 5.5.
  Risk: direction decisions on noise make maze texture at high ISO (directional methods fake small edges).
- PPG (Lin 2004): HA-like with a gradient pattern; fast; darktable: "other algorithms generally yield better results".
- VNG (Chang 1999): 8-direction gradient thresholds; stable against maze, loses high-frequency detail; slower.
- AHD (Hirakawa-Parks 2005): two directional candidates, homogeneity map selection, iterative cleanup; slow; RawPedia
  "slow and inferior"; zipper on McMaster.
- DCB (Gozdz, BSD): iterative; close to AMaZE; good on no-AA sensors (not ours).
- LMMSE (Zhang-Wu 2005): directional LMMSE of colour differences fused optimally; darktable and RawPedia: best of these
  for high ISO and against maze patterns. If a demosaic were to matter, this one.
- RCD (Sanz Rodriguez 2017, GPL-3): directional discrimination with ratio correction in a low-pass domain; darktable
  default, cost close to PPG; its author: it follows edges and smooths, "acutance in noisy areas needs exactly the
  opposite". For a noise-sensitive steepness measure this is a risk, not a gain.
- AMaZE (Martinec, GPL-3): most accurate on low-noise data, slowest, colour overshoot. No case here.
- Menon 2007 (DDFAPD): directional filtering + a posteriori decision + refinement; moderate cost.
- IGV (Sanz Rodriguez / Li-Randhawa high-order interpolation, GPL-3): for high ISO and moire.
- Luminance-only / frequency-domain: the Bayer luma lives at baseband, chroma at the CFA carriers (Alleysson et al.); a
  low-pass "diamond" in the frequency plane recovers luma without any demosaic. The sharplib Wiener denoiser works this
  way (64 x 64 tiles, pooled bins inside the luma diamond), so it is our luminance-only method and a denoiser in one.

Green imbalance and maze (green-pair rule, KNOWLEDGE section 0): directional demosaics pick directions from G1 vs G2
differences; a G1/G2 gain offset (crosstalk) turns into maze texture that the library would read as fine edges. RawTherapee
and darktable fight it with green equilibration. Bilinear and the Wiener (tile plane means taken out per plane) do not
choose directions, so they cannot make maze; not measured on our frames (open item 4 in section 6).

Sharpening:
- Unsharp mask (darktable `sharpen`: radius 2, amount 0.5 on Lab L; Canon Picture Style strength / fineness / threshold
  is a USM with a coring threshold): gain 1 + k (1 - exp(-2 pi^2 s^2 f^2)); raises noise by the same factor at high f.
- RawTherapee Capture Sharpening (Weyrich 2019/2020): Richardson-Lucy in linear data right after demosaic, Gaussian PSF
  whose sigma is estimated from the image (cap 2.0), a contrast blend mask that skips flat areas, near-white pixels
  masked, corner boost. The mask is what keeps noise from exploding; our prototype had no mask, which is why RL hurt the
  non-denoised pipelines.
- Wiener / RL with a measured or diffraction PSF (`field/diffraction.py`): with the denoiser in front, a Wiener
  deconvolution and RL behave alike; a PSF from the file (aperture, pitch, OLPF sigma ~0.5 px) is better founded than a
  fixed 0.7. Not tested here.
- darktable "diffuse or sharpen": PDE on wavelets, high cost, noise blow-up at higher orders. Not suitable.

Denoise placement: on the Bayer mosaic before luma (our Wiener) is right: the noise is still independent per pixel with
the known model `a m + b`, which a Wiener gain needs; after demosaic the noise is correlated and the model breaks.

## 4. Prototype and experiment

Pipelines (`2026-10-11-demosaic-sharpen.py`), per frame: box + 32 px from `merged_v2.csv`, window decoded by crxfast
(full, or pruned for PMHC) with 8 sensor px of extra margin; black / white balance / camera matrix from the file;
demosaic; linear luma; sharpening; Scoring Tone M (median to 0.18, sRGB gamma; USM is applied after the gamma, RL before);
uint8; `cppbox.measure_u8`. J = the JPEG grey of the same region through the same library call. fa_p = library p with the
Diffraction Correction (`p1_fit.corrected`), tile75 = es_q75 corrected (missing tile ranks lowest).
- PMHC: pruned decode + MHC (merged10's RAW box input). MHC, BIL, HA: full decode.
- WN: `field/denoise.window` + `denoise.grey` (one thread), region + 8 px.
- usm: s 1.0 px, k 1.0 in gamma. rl: Gaussian s 0.7 px, 10 iterations, linear, no mask.

Synthetic check (`--test`, checked numerically): tilted grey edge, Gaussian blur sigma 1.0 px (10-90 % width 2.56 px),
Poisson-Gaussian noise. Width after demosaic: bilinear 3.07, MHC 2.64, HA 2.72. Flat-area sd relative to the mosaic sd
0.0055: bilinear 0.0043, MHC 0.0048, HA 0.0050. RL and USM bring the width to 2.21 / 2.10 and double the flat sd.

Results, within-burst binary pair accuracy (sharp vs not sharp), human grades, bootstrap over bursts (1000, seed
20261006). Columns: fa_p acc, delta vs J [CI]; tile75 acc, delta vs J [CI]; frames without a tile.

All 835 rows, 47 bursts:
- J: fa_p 0.831; tile75 0.848; 0
- PMHC_none: 0.743, -0.088 [-0.130, -0.012]; 0.749, -0.099 [-0.130, -0.079]; 1
- MHC_none: 0.792, -0.039 [-0.056, -0.001]; 0.782, -0.066 [-0.096, -0.030]; 65
- BIL_none: 0.796, -0.035 [-0.051, +0.003]; 0.792, -0.055 [-0.083, -0.025]; 16
- HA_none: 0.790, -0.040; 0.781, -0.067; 65
- MHC_rl: 0.766; 0.735; 203 (sharpening without denoise)
- WN_none: 0.784, -0.047 [-0.097, +0.027]; 0.848, +0.001 [-0.029, +0.035]; 0
- WN_usm: 0.794, -0.037 [-0.074, +0.027]; 0.871, +0.023 [-0.001, +0.049]; 0
- WN_rl: 0.805, -0.026 [-0.069, +0.042]; 0.874, +0.026 [+0.001, +0.050]; 0
Pooled AUC (sharp vs rest) of tile75: J 0.821, PMHC 0.734, BIL 0.784, WN_rl 0.865; of fa_p: J 0.791, PMHC 0.781, BIL 0.821,
WN_rl 0.808.

Bursts at ISO 1600 to 3200 (518 rows, 23 bursts):
- J: fa_p 0.837; tile75 0.877
- PMHC_none: 0.740; 0.784
- BIL_none: 0.804; 0.821
- WN_rl: 0.829, -0.008 [-0.036, +0.069]; 0.905, +0.029 [-0.001, +0.053]

The six loss bursts of merged10 (81, 69, 79, 106, 65, 78; 297 rows):
- J: 0.851; 0.841. PMHC_none 0.738; 0.754. BIL_none 0.800; 0.779. WN_rl 0.809; 0.873 (+0.032 [+0.008, +0.058] vs J).
- Per burst fa_p (J / PMHC / WN_rl): 81 0.80 / 0.74 / 0.76; 69 0.89 / 0.73 / 0.84; 79 0.87 / 0.74 / 0.94;
  78 0.55 / 0.66 / 0.87; 65 0.93 / 0.85 / 0.87; 106 (ISO 8000) 0.80 / 0.76 / 0.60.

ISO >= 6400 (181 rows, 11 bursts, CIs about 0.3 wide): fa_p J 0.800, PMHC 0.756, MHC 0.779, WN_rl 0.687; tile75 J 0.699,
PMHC 0.584, BIL 0.657, WN_rl 0.706. The fa_p loss of WN sits in burst 106.

Cost (numpy prototype, one thread, includes the window decode; relative only): PMHC / MHC / BIL / HA 28 to 33 ms,
+1 ms USM, +13 ms RL (numpy); WN 73 ms, most of it the denoiser's own wider decode (rows from the dark strip to the
window) done a second time in the prototype; the C++ denoiser is about 26 ms per 864 x 864 one thread, so about
2 to 3 ms for a 256 x 256 box. In runtime the decode can be shared with the RAW box read (rawgate already reads the
dark strip rows).

What is checked numerically: the synthetic widths and noise; all accuracy numbers above. Derived only: the reasons in
section 2. Cited: section 3 facts (section 7). Guess: that a refit removes the WN fa_p loss at ISO >= 6400.

## 5. Spike protocol for sparrow (magpie briefs it)

Goal: RAW box input = full decode, Bayer Wiener denoise, mild sharpening; feed the merged form; beat or match merged9n
within-burst and keep the pooled AUC.

Steps:
1. A runtime-shaped function `rawcrop.box_grey_wn(path, R)` (spike branch only): full crxfast window decode shared with the
   dark-strip read, `sharp_raw_denoise_grey` on the window (Frame Noise slope `a`, Dark Strip read noise), RL sharpening
   in C++ or numpy (Gaussian sigma s, 10 iterations, linear), Scoring Tone M, uint8. Also the variant `bil` (full decode,
   bilinear luma, no denoise, no sharpening) as the fast fallback.
2. Parameter grid, small: denoiser strength `nscale` in {0.5, 1.0}; sharpening in {none, USM s 1.0 k 1.0, RL s 0.7 it 10,
   RL with s from the file: sqrt(0.5^2 + 0.29^2 + sigma_airy^2) px (OLPF, pixel, diffraction; KNOWLEDGE section 7)}.
   Six variants at most.
3. Features on the 835 rows; refit the merged10 form (LOBO over bursts, ridge lambda 5, fit rows ISO >= 1600, same
   protocol as `analysis-scripts/rawnoise/rawscore/qlib.py`): RAW fa_p, RAW tile75, RAW noise sigma as Ln. Also a refit of
   the library p on the new grey is NOT in scope (it is sharplib's model); report fa_p as is.
4. Report, against merged9n and merged10b, paired, bootstrap over bursts: within-burst binary and ordinal pair accuracy,
   top-1, pooled AUC; per ISO band (< 1600, 1600-5000, >= 6400); frames without a tile; timing per frame (C++ path,
   one thread, warm, median of 10 frames over ISO).
5. Maze check (green-pair rule): on 20 flat-sky crops at ISO 3200 to 12800, the orientation histogram of the gradients in
   the WN and BIL greys (maze shows as peaks at 0 / 90 degrees and a G1-G2 checker); and the edge-tile count on frames
   graded soft, which must not rise.

Win cases: thin lines and small edges on noisy backgrounds at ISO 1600-3200 (bursts 69, 78, 79); frames where the JPEG
NR flattened the texture. Loss cases: ISO >= 6400 fa_p (burst 106): the library p model was fitted on JPEG greys; heavy
denoise makes soft texture look clean. Smooth subjects with only weak edges (Wiener shrinks low-contrast detail).

Kill criteria:
- Kill if the best variant's within-burst binary pair accuracy of the refit merged form is not above merged10b by at least
  +0.010 with CI lower bound > 0 (it lost -0.015 to merged9n).
- Kill if pooled AUC falls more than 0.01 below merged10b in any ISO band with at least 20 bursts.
- Kill the sharpening step if it does not add at least +0.005 pair accuracy over WN alone.
- Kill if the C++ path costs more than 30 ms per frame median (one thread), the budget of the pruned path plus the
  denoiser.
- Fall back to `bil` if WN fails on time but `bil` meets the first two criteria.

## 6. Risks and open items

1. The library p model (`cppmodel`, sharplib) was fitted on JPEG greys; a denoised grey is out of its training range
   (noise sigma 1.1 vs 3.3). The merged refit absorbs scale but not shape; a library p refit may be needed later.
2. The denoiser needs a Dark Strip and a Frame Noise slope; frames without them need the `bil` fallback.
3. RL without a contrast mask amplifies residual noise; with the denoiser in front it was benign here, but a high-ISO
   frame with a weak denoise (`nscale` 0.5) may need the RawTherapee-style mask.
4. Maze / G1-G2 imbalance not measured on these frames (step 5 of the spike).
5. Only the R5 Mark II rows were tested; R1, R5, R6 Mark III use the same code path but their OLPF and noise differ.

## 7. Sources

- RawTherapee code headers (GPL-3.0-or-later): https://raw.githubusercontent.com/RawTherapee/RawTherapee/dev/rtengine/rcd_demosaic.cc,
  https://raw.githubusercontent.com/RawTherapee/RawTherapee/dev/rtengine/amaze_demosaic_RT.cc,
  https://raw.githubusercontent.com/RawTherapee/RawTherapee/dev/rtengine/demosaic_algos.cc (IGV, DCB BSD block),
  https://raw.githubusercontent.com/RawTherapee/RawTherapee/dev/rtengine/capturesharpening.cc
- RCD repository (GPL-3.0): https://github.com/LuisSR/RCD-Demosaicing; author on noise: https://discuss.pixls.us/t/about-rcd-and-other-demosaicing-methods/22126
- RawPedia demosaicing and preprocessing (green equilibration, maze): https://rawpedia.pixls.us/demosaicing/, https://rawpedia.pixls.us/preprocessing/, https://rawpedia.pixls.us/capture_sharpening/
- darktable demosaic, sharpen, diffuse: https://docs.darktable.org/usermanual/development/en/module-reference/processing-modules/demosaic/,
  https://docs.darktable.org/usermanual/development/en/module-reference/processing-modules/sharpen/,
  https://docs.darktable.org/usermanual/development/en/module-reference/processing-modules/diffuse/
- Malvar-He-Cutler (IPOL, Getreuer): https://www.ipol.im/pub/art/2011/g_mhcd/article.pdf; patent https://patents.google.com/patent/US7502505
- Hamilton-Adams patent: https://patents.google.com/patent/US5629734; VNG patent https://patents.google.com/patent/US6421084
- LMMSE (Zhang, Wu 2005): https://www.comp.polyu.edu.hk/~cslzhang/paper/LMMSEdemosaicing.pdf
- AHD (Hirakawa, Parks 2005): https://read.qxmd.com/read/15762333/adaptive-homogeneity-directed-demosaicing-algorithm
- Menon 2007: https://www.research.unipd.it/handle/11577/2452626
- LibRaw licence: https://www.libraw.org/; dcraw: https://dechifro.org/dcraw/
- Canon R5 Mark II low-pass filter: https://www.usa.canon.com/support/p/eos-r5-mark-ii; Picture Style Standard: https://global.canon/en/imaging/picturestyle/style/standard.html;
  sharpness parameters: https://cam.start.canon/en/C013/manual/html/UG-04_Shooting-1_0240.html; R5 Standard 4/2/3 (EXIF reading, not Canon): https://exiftool.org/forum/index.php?msg=86216
