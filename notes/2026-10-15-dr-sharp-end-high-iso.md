# Deep Research problem statement: ranking near-sharp frames at high ISO from RAW data

Written for Gemini Deep Research (2026-10-15). Return a condensed PDF: methods, the evidence behind each (papers with
year, data sets, reported accuracy), and what each needs as input. Prefer peer-reviewed and well-cited sources; flag
anything that is only a blog post or a vendor claim.

## Context

We rate the focus of wildlife and action photographs shot in bursts on Canon full-frame mirrorless bodies (EOS R5
Mark II, R5, R6-class, 24-45 MP, Bayer sensor with a 4-spot optical low-pass filter, CR3 RAW, often C-RAW lossy
compression). Lenses are long telephotos (400-800 mm, f/5.6-f/11, sometimes with extenders), so diffraction is
often comparable to the pixel pitch (Airy disc diameter 1.5-2.5 px). ISO runs from 100 to 25600.

The goal is strict, sensor-limited ratings: how sharp is the frame against what this sensor and lens could resolve.
The user's own limits on a blur-diameter scale (relative to the sharpest frame of the burst) are about 3 px for
"sharp" and about 7 px for "soft".

Measurement works on the RAW Bayer data in the AF box or on a detected subject region (200-800 px across). Current
readings:

- A logistic fusion of several box features (tile-percentile edge contrast, noise-normalised detail, edge steepness)
  with a per-frame noise model (a + b * signal from the optical-black strips).
- "Green Detail": the noise-normalised in-band high-pass energy of the sum of the two green planes after a half-pixel
  shift (noise energy subtracted using the noise model). This beats the fusion on pairwise human picks (pair accuracy
  0.85 vs 0.76) but both are weak at the sharp end.
- The G1 - G2 difference (aliasing above the green-plane Nyquist limit on one axis). Useful as a focal-plane map below
  ISO 6400; it carries no signal at ISO 6400 and above.

## The problem

1. Sharp end: telling "sharp" (blur diameter 1-2 px) from "very sharp" (below 1 px, at the sensor and diffraction
   floor). Pair accuracy is only 0.65-0.73 when both frames are below 3 px. Energy measures saturate there: the
   optical low-pass filter, pixel aperture and diffraction already cap the MTF, so a small extra defocus changes the
   detail energy little.
2. High ISO (6400-25600): the detail band is buried in noise. Noise subtraction with a model makes the reading
   unstable (a 5 % noise-model error swings an alias ratio from positive to negative). Burst-relative verdicts called
   every frame of an ISO 12800 burst sharp.
3. Content dependence: low-contrast or texture-poor subjects read soft when sharp; strong texture on soft subjects
   (fine feathers, grass) reads sharp. We want a reading anchored to the sensor, not to the scene's contrast.

## Questions

1. Which no-reference sharpness or blur-estimation methods stay discriminative near the diffraction / OLPF limit
   (blur below 2 px)? For example: spectral-slope or MTF50-like estimates from natural-image statistics, phase
   congruency, local phase coherence, edge-profile fits with a known PSF floor, kurtosis of band-pass coefficients,
   wavelet-domain ratios across scales. Reported accuracy at small blur?
2. Methods that are robust at low SNR: estimators that use the noise model optimally (maximum-likelihood or Wiener-like
   weighting across frequency bands), cross-spectra between independent noise realisations (the two green planes, or
   consecutive burst frames after registration) to cancel noise bias instead of subtracting a modelled noise floor.
   Any literature on blur or MTF estimation from cross-spectra of two noisy images of the same scene?
3. Contrast-free or scene-normalised measures: ratios of band energies (high band over mid band), estimates of the
   PSF width rather than detail energy, and how well they generalise across textures.
4. Burst-relative methods: given 5-40 registered frames of the same scene, how to estimate relative blur between
   frames (blur-difference estimation, depth-from-defocus style ratios of local spectra) robustly in noise.
5. Effects of Canon C-RAW (lossy CRX coding) on high-frequency content and noise statistics, if documented anywhere.
6. Small CNN or transformer sharpness models trained on RAW or linear data: published accuracy at the sharp end and
   at high ISO, and the training data they used.

## Constraints

- CPU runtime (numpy and C++; no SciPy, no scikit-learn); a small ONNX model is acceptable. About 7000 frames per
  shoot, so per-region cost should be milliseconds.
- No hard-coded per-lens or per-camera tables; parameters come from the file's metadata and the image itself.

## What we want back

- A ranked list of methods with: principle in two or three sentences, inputs, reported accuracy and on what data,
  behaviour at small blur and at low SNR, cost, and failure cases.
- Specific formulas or estimators for noise-bias-free band energy (cross-spectral or split-sample methods).
- Anything specific to Bayer RAW, OLPF sensors or burst sequences.
