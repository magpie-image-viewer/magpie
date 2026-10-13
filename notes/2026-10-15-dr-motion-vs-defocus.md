# Deep Research problem statement: telling motion blur from defocus in a single RAW frame

Written for Gemini Deep Research (2026-10-15). Return a condensed PDF: methods, the evidence behind each (papers with
year, data sets, reported accuracy), and what each needs as input. Prefer peer-reviewed and well-cited sources; flag
anything that is only a blog post or a vendor claim.

## Context

We rate the focus of wildlife and action photographs shot in bursts on Canon full-frame mirrorless bodies (EOS R5
Mark II, R5, R6-class, 24-45 MP, Bayer sensor with a 4-spot optical low-pass filter, CR3 RAW, often C-RAW lossy
compression). Lenses are mostly long telephotos (400-800 mm, f/5.6-f/11, sometimes with a 1.4x or 2x extender).
ISO runs from 100 to 25600; a large share of frames are ISO 3200-12800, so noise is heavy.

The software reads the RAW Bayer data directly (no camera JPEG, no demosaic for measurement). It measures sharpness in
the camera's AF box or on a detected subject region, typically 200-800 px across. It already has:

- A noise model per frame (shot + read noise, a + b * signal, measured from the optical-black strips and flat areas).
- In-band fine-detail energy on the green planes, noise-normalised (sum of the two green planes after a half-pixel
  shift, high-pass, minus expected noise energy).
- The difference of the two green planes (G1 - G2), which isolates content above the green-plane Nyquist limit on one
  axis (aliasing), used as a focal-plane map.
- Edge-width readings (error-function fit across strong edges) and an orientation-resolved "Smear Ellipse" (second
  moments of local gradient energy) that was designed but never validated on real labels.
- Burst context: 5-40 frames of the same scene within a second or two; the sharpest frames of a burst are the reference.
- Human labels: pairwise "which frame is sharper" picks and per-frame grades; the user can tag a frame as motion blur.

## The problem

A frame can be soft because the subject is out of the focal plane (defocus) or because the subject or camera moved
during the exposure (motion: subject motion at 1/1000-1/4000 s on a fast bird, or camera shake at slow shutter speeds
with a long lens). Our readings measure "how much fine detail is missing" and cannot tell the two causes apart. The
user wants to know which, because the fix in the field differs (AF settings vs shutter speed / stabilisation), and a
motion-blurred frame of a sharp-focused subject may still be useful.

## Questions

1. Which single-image methods separate linear motion blur from defocus blur, and how robust are they at low SNR
   (per-pixel SNR 3-20 in the detail band) and on small regions (200-800 px)? Candidates we know of: blur-kernel
   anisotropy from gradient statistics, cepstrum / power-spectrum zero patterns, directional edge-width differences,
   local Radon or autocorrelation, learned classifiers. Which work on noisy, natural, textured subjects (feathers, fur)
   rather than on test charts?
2. Can the Bayer mosaic itself help (for example: defocus and motion have different effects on aliasing above the
   plane Nyquist limit, or on the relation between the two green planes)? Any literature on blur-type classification
   on raw mosaics?
3. Burst methods: given 5-40 near-identical frames, does inter-frame registration (subject displacement between
   frames, local optical flow) predict intra-frame motion blur reliably enough to label it? What is the known relation
   between frame-to-frame displacement and exposure-time smear?
4. Camera-side hints: which Canon maker-note or EXIF fields (IS mode, gyro or stabiliser status, shutter speed, focal
   length, subject-tracking data) have been shown to predict shake or subject-motion blur? Is any of it documented
   publicly (for example by ExifTool's Canon tag tables)?
5. Partial motion: wings or a head moving while the body is still. Methods that give a spatial map of motion vs
   defocus rather than one label per frame.
6. Evaluation: public data sets with ground-truth blur type on real photographs (not synthetic), and the accuracy
   reported on them.

## Constraints

- Runtime is CPU only (a GPU is optional and vendor-neutral), numpy and C++; no SciPy, no scikit-learn. About 7000
  frames per shoot must process in minutes, so per-region cost should be milliseconds, not seconds.
- Small neural networks are acceptable if they run through ONNX Runtime on CPU.
- Results must not depend on the lens or camera model through hard-coded tables; anything camera-specific must come
  from the file's metadata or the image itself.

## What we want back

- A ranked list of methods with: principle in two or three sentences, inputs, reported accuracy and on what data,
  behaviour at low SNR, cost, and failure cases (texture, hair or fur, edges of one orientation only).
- Anything specific to Bayer RAW or to burst sequences.
- Known pitfalls (for example: anisotropic scene texture mistaken for motion; rolling-shutter effects with electronic
  shutter).
