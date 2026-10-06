# Problem statement: measuring edge sharpness in camera RAW files

## Goal

Given a camera RAW file and a small square zone in it (the autofocus zone, 256 x 256 sensor pixels), output one
number that says how sharply that zone is focused, so frames can be ranked sharp to soft. It works for any subject:
birds, mammals, people, foliage, thin wires or twigs against the sky, architecture.

The question we want ideas for: **how should we measure the sharpness of edges directly from the Bayer RAW data, so
that the result is robust to sensor noise and is not fooled by area, texture or background?**

## The data

- Canon CR3 files (mostly a 45 MP full-frame body; others too). 14-bit Bayer mosaic (RGGB), black level about 512 to
  2048 DN depending on ISO, white level 16383. We decode the mosaic losslessly and work on half-resolution planes
  (R, G1, G2, B, each 128 x 128 for a zone), or on a half-resolution luminance (G1 + G2) / 2.
- ISO 100 to 25600 and above. Much of the material is ISO 1600 to 12800, so noise is a central problem.
- Noise is measured per frame, not taken from a table: variance = a * signal + b, where the read-noise term b comes
  from the sensor's optically black strip of the same frame and the shot-noise slope a scales with ISO (and is
  measured per camera body). G1 and G2 carry independent noise, so their cross-spectrum is noise-free in expectation.
- The camera's embedded full-size JPEG is also available, demosaiced, noise-reduced and sharpened in camera.
- Frames come in bursts (often 10 to 30 frames of the same scene), and a shoot is about 7000 frames.

## What "sharp" means here

- The user's own judgement of what is visible in the zone: is the subject in focus?
- Motion blur counts as soft.
- The zone often contains a mix: an in-focus subject edge plus out-of-focus background (bokeh). The subject decides.
- A single thin sharp line against flat sky is sharp, even though it covers 5 % of the zone.
- Smooth plumage, skin or flat sky with no edges cannot be judged: the answer should be "no detail" rather than a
  guess.

## What exists today and how it does

1. **JPEG edge measure (works well).** The steepest edges per tile of the camera JPEG (top 10 % of gradient points
   per tile), with their steepness relative to contrast. It is edge-local, so a thin line on sky reads correctly.
   Its weakness: in-camera noise reduction and sharpening shape the edges, and at high ISO the JPEG smears texture.
2. **RAW spectral ratio (v1, our best RAW reading).** The FFT of the whole zone; power in a fine frequency band
   (up to 0.25 cycles per half-res pixel) over power in a coarser reference band, using the cross-spectrum of
   green against red+blue so that independent noise cancels, with a noise-based posterior. AUC 0.879 on about 840
   frames graded by the user (sharp versus the rest); together with the JPEG measure in a small logistic model, AUC
   0.909 (the JPEG alone gives about 0.87).
3. **Variants of the spectral ratio.** G1 x G2 cross-spectrum with the measured noise model and "no detail" / "low
   SNR" states; row/column pattern-noise removal; a best-subtile form (128 px subtiles, keep the subtiles whose
   reference-band power is clearly above noise, take the 75th percentile).

Failure modes of the spectral approach:

- **Area dilution.** One thin sharp line on flat sky reads soft, because the zone-integrated power is dominated by
  the flat area. The edge itself is narrow in the RAW (fitted edge sigma about 0.4 half-res px).
- **Mixed zones.** It averages the in-focus subject with the out-of-focus background instead of finding the subject.
- **Texture versus edges.** Fine texture (foliage, grass) gives high fine-band power whether or not the subject is in
  focus.

## What we tried for edges in RAW, and why it failed

All measured on the same 840 graded frames, as AUC and paired difference against the spectral ratio (v1, 0.879):

- **The JPEG library's edge measure run on a gamma-encoded RAW luminance:** 0.765. On the Bayer-denoised luminance:
  0.826 (close to v1 at ISO 1600 to 5000, poor at ISO 6400+).
- **Our own edge-width fit:** gradient on lightly smoothed luminance, keep candidates whose step contrast exceeds k x
  noise sigma, non-maximum suppression, top 10 % per tile, sample a profile across each edge, fit an erf step (or a
  blurred line), take the median sigma. 0.62 to 0.67.
- **An existing defocus-map algorithm** (blur sigma per 4 px cell from edge evidence), run on a variance-stabilised
  (Anscombe) luminance: 0.61 to 0.64. It reads residual noise in flat sky as "maximally sharp".
- In the combined model, none of these adds anything over the JPEG measure, while the spectral ratio adds 0.04.

Observed problems:

- Out-of-focus background edges inside the zone pull the median width up (a sharp subject reads soft).
- Low-contrast edges at high ISO give unstable widths. A strict noise gate removes them, but then little remains.
- The edge measure mostly duplicates what the JPEG measure already knows. A RAW measure is valuable mainly where it
  sees what the JPEG cannot: true edge width before in-camera sharpening, and fine detail that noise reduction erased.

## Constraints

- Speed: a few milliseconds per zone on one CPU core, beyond about 30 ms to decode the zone. Compiled C++ is
  available. No GPU-vendor dependency.
- numpy and C++ only (no scipy, no scikit-learn). Small learned models (ONNX) are possible, but labelled data is
  scarce: about 840 graded frames and about 300 zone-level picks.
- Camera-specific parameters (noise, optics) must come from the file itself (EXIF, maker notes, the black strip, the
  image), not from hard-coded tables.
- It must output "no detail" when there is nothing to measure, and it must not call noise "sharp".

## How a proposal will be judged

- Univariate AUC (sharp versus the rest) on the graded frames, with a burst-level bootstrap 95 % confidence interval,
  paired against the spectral ratio on the same rows, pooled and per ISO band (< 1600, 1600 to 5000, >= 6400).
- Added value in a small logistic model next to the two JPEG inputs.
- Zone-level picks, where the user chose which of several readings was right on a zone where they disagree. The thin
  line on sky and foliage with out-of-focus background are typical cases there.

## Questions for you

1. What measure of edge sharpness would you build on the Bayer data, and why should it survive noise at ISO 6400 to
   25600?
2. How would you choose which edges count (subject versus background, edge versus texture, edge versus noise) without
   a subject segmentation?
3. How would you combine many edge measurements in a zone into one number: median, low percentile, contrast-weighted,
   maximum-likelihood blur estimate, something else?
4. Is there a way to use the two independent green samples (G1, G2), or the colour channels, to separate real edges
   from noise better than a contrast threshold does?
5. How would you make the measure comparable across scenes (a thin wire, a bird's eye, a leaf edge) so that a rank
   against a reference set of tiles means the same thing?
6. Should the measure be blur width in pixels, an edge-steepness ratio, a local spectral measure on edges only, or a
   likelihood of "in focus" given a noise and optics model?
