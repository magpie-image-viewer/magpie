# Problem statement: detecting and measuring edges in camera RAW files

Revised 2026-10-07 (second version): the techniques tried since the first version are added, and the technique we
want to try next (edges found in the camera JPEG, measured in the RAW) is described at the end. The focus of this
version is **edge detection in the RAW data**: finding the real edges of the subject at high ISO, before any width or
steepness is measured.

## Goal

Given a camera RAW file and a small square zone in it (the autofocus zone, typically 256 x 256 sensor pixels), output
one number that says how sharply that zone is focused, so frames can be ranked sharp to soft. It works for any
subject: birds, mammals, people, foliage, thin wires or twigs against the sky, architecture.

A second use is planned: an absolute "crispness" reading for the very best frames (how thin the sharpest edges are, in
pixels), so that a top level above "sharp" can be shown. That needs an edge width that means the same thing in every
shoot.

The question we want ideas for: **how should we detect the edges that matter directly in the Bayer RAW data, and then
measure their sharpness, so that the result is robust to sensor noise and is not fooled by area, texture or
background?**

## The data

- Canon CR3 files (mostly a 45 MP full-frame stacked-sensor body; others too). 14-bit Bayer mosaic (RGGB), black level
  about 512 to 2048 DN depending on ISO, white level 16383. We decode the mosaic losslessly and work on half-resolution
  planes (R, G1, G2, B, each 128 x 128 for a zone), or on a half-resolution luminance (G1 + G2) / 2.
- ISO 100 to 25600 and above. Much of the material is ISO 1600 to 12800, so noise is a central problem.
- Noise is measured per frame, never taken from a table: variance = a * signal + b. The read-noise term b comes from
  the optically black strip of the same frame. The shot-noise slope a is measured on the frame itself (the residual
  between the two green planes in 32 x 32 tiles, the lower quartile of the tile variance per brightness bin, a
  weighted line through the origin), with a check that texture has not leaked into the estimate; frames where it has
  take the median slope of the folder's frames with the same settings. G1 and G2 carry independent noise, so their
  cross-spectrum is noise-free in expectation.
- The blue plane carries extra noise on the newer bodies (shot-noise gain about 1.14 to 1.3 times green, read-noise
  variance about 1.3 times green), a fixed property of each body.
- Diffraction is known from the aperture: the Airy blur (sigma about 0.42 x wavelength x effective f-number / pixel
  pitch) is subtracted from measured widths.
- The camera's embedded full-size JPEG is also available, demosaiced, noise-reduced and sharpened in camera.
- Frames come in bursts (often 10 to 30 frames of the same scene, with small autofocus movements between frames), and a
  shoot is about 7000 frames, so the measure must be fast: a few milliseconds per zone beyond the decode is the
  target (the edge-width fit below takes about 2 ms per zone; the decode of a zone with its black strip about 30 ms).

## What "sharp" means here

- The user's own judgement of what is visible in the zone: is the subject in focus?
- Motion blur counts as soft.
- The zone often contains a mix: an in-focus subject edge plus out-of-focus background (bokeh). The subject decides.
- A single thin sharp line against flat sky is sharp, even though it covers 5 % of the zone.
- Smooth plumage, skin or flat sky with no edges cannot be judged: the answer should be "no detail" rather than a
  guess.
- The user grades frames sharp / slightly soft / soft / very soft. Repeat grading of the same frames, blind, gives the
  same grade 67 % of the time and is never more than one grade off: that is the ceiling for any measure.

## What exists today and how it does

AUC is "sharp versus the rest" on about 840 frames graded by the user, with a burst-level bootstrap 95 % confidence
interval.

1. **JPEG edge measure (works well).** The steepest edges per tile of the camera JPEG (top 10 % of gradient points
   per tile), with their steepness relative to contrast. It is edge-local, so a thin line on sky reads correctly.
   Its weakness: in-camera noise reduction and sharpening shape the edges, and at high ISO the JPEG smears texture.
   About 0.82 to 0.87 alone.
2. **RAW spectral ratio (v1, our best RAW reading).** The FFT of the whole zone; power in a fine frequency band
   (up to 0.25 cycles per half-res pixel) over power in a coarser reference band, using the cross-spectrum of
   green against red+blue so that independent noise cancels, with a noise-based posterior. AUC 0.879
   [0.847, 0.908]. Together with the JPEG measure and a noise term in a small logistic model (the "Fusion"),
   0.905 leave-one-burst-out.
3. **Variants of the spectral ratio.** G1 x G2 cross-spectrum with the measured noise model and "no detail" / "low
   SNR" states (n1 0.880, n4 0.842); row/column pattern-noise removal; a best-subtile form (128 px subtiles, keep the
   subtiles whose reference-band power is clearly above noise, take the 75th percentile; v2 0.856).

Failure modes of the spectral approach:

- **Area dilution.** One thin sharp line on flat sky reads soft, because the zone-integrated power is dominated by
  the flat area. The edge itself is narrow in the RAW (fitted edge sigma about 0.4 half-res px). On 77 zone tiles of
  this kind that the user judged, the spectral ratio called 30 sharp; the edge-based readings below called 65 to 77
  sharp.
- **Mixed zones.** It averages the in-focus subject with the out-of-focus background instead of finding the subject.
- **Texture versus edges.** Fine texture (foliage, grass) gives high fine-band power whether or not the subject is in
  focus.

## What we tried for edges in RAW, and how it did

All on the same graded frames, as AUC and paired difference against the spectral ratio (v1, 0.879), unless noted.

1. **The JPEG library's edge measure run on a RAW luminance.** On a gamma-encoded RAW grey: 0.765. On the
   Bayer-denoised grey (our own denoiser on the mosaic): 0.826 (0.871 against v1's 0.889 at ISO 1600 to 5000, poor at
   ISO 6400+: 0.661). In a later blind round of 180 frames it agreed with the user best on soft versus sharp (AUC 0.96),
   but that set mixes strata and the differences between readings were not resolved.
2. **Our own edge-width fit.** Gradient on lightly smoothed luminance, keep candidates whose step contrast exceeds k x
   noise sigma (k = 4, 6, 8), non-maximum suppression, top 10 % per tile, sample a profile across each edge (three
   parallel lines averaged), fit an erf step or a blurred line, take the median sigma: 0.62 to 0.64; the 25th
   percentile: 0.665. It reads thin lines on sky correctly (sigma 1.9 px on a dark arc at ISO 250, 9 accepted points)
   and leaf and stalk edges in dense foliage, but out-of-focus background gradients pull the median up.
3. **A defocus-map algorithm** (blur sigma per 4 px cell from edge evidence), run on a variance-stabilised (Anscombe)
   luminance: 0.61 to 0.64. It reads residual noise in flat sky as "maximally sharp", and flat or bokeh cells
   dominate any zone statistic.
4. **Edge Spread (contour-based).** Iso-contours of the luminance, a blur width fitted per contour with an uncertainty,
   the zone scored by its sharpest credible contour: 0.488 (chance). Rescored with robust poolings (median, trimmed
   mean, contrast-weighted median, median of the sharpest 10 / 30 / 50 % of contours, with and without the zone's
   noise state): at best 0.65 to 0.67 against v1's 0.918 on the same 208 frames; within bursts 0.52 to 0.67 against
   0.89. Also slow: 1.4 to 3 s per zone.
5. **Regime voting.** Every reading above plus the JPEG measures, with frames split by measured noise (zone
   signal-to-noise ratio) and content (edge-rich, texture, flat): the best reading per regime, majority and weighted
   votes. No gain over the logistic model. The map of who works where is informative: in the noisiest third of frames
   the spectral readings lead (0.84) and every edge-based reading falls to 0.40 to 0.65; in the cleanest third the
   JPEG and edge readings lead (0.87 to 0.93).
6. In the combined model, no edge reading adds anything over the JPEG measure, while the spectral ratio adds about
   0.04.

Observed problems:

- **Detection is the weak step at high noise.** With a contrast threshold strict enough to reject noise, few real
  edges survive at ISO 6400 and above; with a lenient one, noise and grain become "edges", and the widths of the
  survivors are unstable. Every edge reading collapses in the noisiest third of frames, where the RAW should help most.
- Out-of-focus background edges inside the zone pull the median width up (a sharp subject reads soft); a low
  percentile helps on thin subject edges but is fragile.
- Flat regions produce spurious "sharp" cells in any per-cell map.
- The edge measure mostly duplicates what the JPEG measure already knows. A RAW measure is valuable mainly where it
  sees what the JPEG cannot: true edge width before in-camera sharpening, and fine detail that noise reduction erased.

## What we want to try next: edges found in the JPEG, measured in the RAW

Detection and measurement are split between the two images, each used for what it does well.

- **Detection in the JPEG.** The camera JPEG is denoised and finds edges reliably even at high noise. Our JPEG library
  already returns its edge points (the top 10 % gradient points per tile) with their gradient direction, and the
  tiles it classes as detail.
- **Measurement in the RAW.** At each JPEG edge point, sample RAW luminance profiles across the edge (along the JPEG
  gradient direction), average many profiles along the same edge (the noise falls with the square root of their
  number), fit the step / line model, and gate on the measured noise. The RAW gives the true edge width, free of
  in-camera sharpening and noise reduction.
- **Texture mask for the spectral ratio.** Run the spectral readings only on the tiles the JPEG marks as detailed, not
  on flat sky or bokeh, which removes the area dilution.
- **Content class.** The JPEG maps also tell edge, texture, thin line and flat apart, which can select the measure.
- **Alignment.** JPEG and RAW pixels coincide when the in-camera lens corrections (distortion and the like) are off;
  with them on, edges near the frame borders move by several pixels, so a per-zone local alignment (for example a
  cross-correlation of the JPEG and the RAW luminance) is needed. The correction state is in the maker notes.
- **Selection bias.** The JPEG picks the edges that look sharpest in the JPEG; fine for ranking, possibly biased for
  absolute widths.
- **Possible later route.** Develop our own JPEG-like image from the RAW (in our RAW decoder) to get edge and texture
  maps with known geometry, instead of the camera JPEG.

## Constraints

- numpy and C++ only (no scipy, no scikit-learn). Small learned models (ONNX) are possible, but labelled data is
  scarce: about 840 graded frames, about 300 zone-level picks, 180 blind-graded frames.
- Camera-specific parameters (noise, optics) must come from the file itself (EXIF, maker notes, the black strip, the
  image), not from hard-coded tables, and regimes or thresholds must be expressed in measured noise, not ISO.
- It must output "no detail" when there is nothing to measure, and it must not call noise "sharp".
- Speed: a few milliseconds per zone beyond the RAW decode.

## How a proposal will be judged

- Univariate AUC (sharp versus the rest) on the graded frames, with a burst-level bootstrap 95 % confidence interval,
  paired against the spectral ratio on the same rows, pooled and per measured-noise tertile.
- Within-burst ranking: on bursts with both sharp and less sharp frames, the share of pairs ordered as the user
  ordered them.
- Added value in the small logistic model next to the two JPEG inputs.
- Zone-level picks, where the user chose which of several readings was right on a zone where they disagree. The thin
  line on sky and foliage with out-of-focus background are typical cases there.

## Questions for you

1. **Detection at high noise.** What edge detector would you run on the Bayer data so that real edges survive at
   ISO 6400 to 25600 and noise does not? For example: the agreement of G1 and G2 (independent noise) or of the colour
   planes, matched filters for steps and lines at several scales, a structure tensor, a statistical test per
   candidate (a contrario / number of false alarms) against the measured noise model, or path-following along an edge
   to integrate evidence before deciding.
2. **Using the JPEG as a guide.** Is "detect in the JPEG, measure in the RAW" sound? How would you handle the
   JPEG's own processing (sharpening halos that move the apparent edge, noise reduction that deletes weak edges), the
   alignment, and the bias of measuring only the edges the JPEG found?
3. **Choosing which edges count** (subject versus background, edge versus texture, edge versus noise) without a
   subject segmentation.
4. **Combining many edge measurements in a zone into one number:** median, low percentile, contrast-weighted,
   maximum-likelihood blur estimate over all profiles, something else?
5. **Profile averaging.** How long a stretch of an edge can be averaged before curvature or a change of blur along the
   edge biases the width, and how to fit a blurred step with a non-flat background?
6. **Comparability across scenes** (a thin wire, a bird's eye, a leaf edge), so that an absolute width, or a rank
   against a reference set, means the same thing in every shoot.
7. Should the measure be blur width in pixels, an edge-steepness ratio, a local spectral measure on edges only, or a
   likelihood of "in focus" given a noise and optics model?
