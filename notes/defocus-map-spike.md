# Defocus Map spike (2026-09-28)

Status: prototype. The library calls and the Python binding exist; nothing in the viewer or `af_field.py` calls them. All labels used here are proxies: YOLO masks (confidence at least 0.5) for subject and background, and the analysis band `fa_band == sharp` for the in-focus floor calibration. None of them is a human rating.

## Method

**Defocus Map** (`sharp_defocus_map_u8` in r52-sharplib `src/defocus.cpp`, binding `field/defocus.py`):

- The map is |distance from the focus plane| only; blur does not tell front from behind.
- Estimator (method 1, the default, "range ratio"). Per pyramid level:
  - G = |gradient of the sigma-1 smoothed image|^2;
  - the noise term gn2 = p25(G) / ln(4/3), measured from the gradients;
  - A = local max minus min of the smoothed image in a 13 x 13 window;
  - S = A / (sqrt(2 pi) sqrt(G - gn2)), taken at the gradient peak;
  - blur sigma = sqrt(max(S^2 - 1.0833, 0)) * 2^level.
- Each 4 x 4 px cell takes the finest level whose S lies in [0.3, 2.2].
- Cells without evidence (flat sky, smooth plumage, very strong blur) stay empty (NaN). For separation, empty cells count as blurred.
- The older edge-ratio estimator (method 0) fails on in-camera JPEGs, because in-camera sharpening clamps the ratio (AUC about 0.5). It is kept only for comparison.
- An edge-aware filled (dense) map is available, but it shows blob and diamond artifacts. The sparse map separates better.

**Thin-lens conversion** (`to_mm`): |d| = s c / K with K = f^2 / (N (s - f)), and the blur circle c = 4 sqrt(sigma^2 - floor^2) x pitch.

**Defocus Cue** (`sharp_subject_dfx_rgb`, prototype copy of the Region Crawler in `src/subject_defocus.cpp`; `src/subject.cpp` is unchanged):

- A unary term: a 16-bin histogram of log sigma per low-resolution cell, in the same way as the texture term. The last bin holds the unmeasured cells.
- Pairwise weights times exp(-pw (delta log sigma)^2).
- The histograms are refitted each GrabCut round.
- Parameters {w, a, pw, lo, hi, gate}; the best measured values are (3.0, 1.0, 0.3, 0.7, 25.0, 0.0).

## Optics inputs from the CR3

Tags used:

- `LensModel`;
- `FocalLength`;
- `FNumber`;
- the focus distance: the maker-note float `0x4058`, else `FocusDistanceUpper` / `FocusDistanceLower`;
- `FocalPlaneXResolution` / `FocalPlaneYResolution` with unit 2, which gives a pitch of 4.40 um;
- `Model`.

Correction and processing tags read: `DigitalLensOptimizer` 0, `ChromaticAberrationSetting` 0, `DistortionCorrection` 0, `PeripheralIlluminationCorr` 1, `Sharpness` 4, `PictureStyle`.

Gaps (values that cannot be derived):

- The files carry no MTF, focus-breathing or AA-filter data. Breathing is about 5 % at 500 mm and 10 m, and nothing in the file gives it.
- The position dependence of the floor cannot be calibrated from this data, since almost all AF boxes lie within 0.25 of the half-diagonal from the centre.
- RF100-500 with the 1.4x extender at f/9 has no calibration frames.
- There is no generic fallback for an unseen lens.

## In-focus floor: EXIF-only against calibrated

The EXIF-only floor is the diffraction Airy sigma, 0.42 x 0.55 um x N / pitch. The calibrated floor is the median sigma inside the AF box of frames the analysis rates sharp, per lens and f-number, computed leave-one-burst-out.

| Lens | N | EXIF floor (px) | Calibrated floor (px) | Frames |
|---|---|---|---|---|
| RF100-500 | 5.6 | 0.294 | 1.575 | 8 |
| RF100-500 | 6.3 | 0.331 | 2.093 | 7 |
| RF100-500 | 7.1 | 0.373 | 1.529 | 427 |
| RF100-500 + 1.4x | 10 | 0.525 | 1.728 | 37 |
| RF70-200 Z + 2x | 5.6 | 0.294 | 2.045 | 174 |

The EXIF-only value is 3 to 7 times too small. The JPEG pipeline (demosaic, noise reduction, sharpening) sets the floor, not diffraction.

## Subject and background separation

Data: 653 frames with a focus distance and a calibrated floor, 68 bursts. Protocol:

- the subject is the YOLO mask core, and the background lies outside the dilated mask;
- the AUC is pooled over cells, with weight 1/n per frame and region;
- the differences are paired burst-bootstrap 95 % CIs with B = 200.

| AUC | sigma px | thin lens | thin + EXIF floor | thin + calibrated floor | px + calibrated floor | sigma / calibrated floor |
|---|---|---|---|---|---|---|
| pooled | 0.7653 | 0.7151 | 0.7124 | 0.7548 | 0.7704 | 0.7696 |
| ISO < 1600 | 0.8225 | | | | 0.8224 | 0.8242 |
| ISO 1600-5000 | 0.7558 | | | | 0.7609 | 0.7606 |
| ISO >= 6400 | 0.7510 | | | | 0.7553 | 0.7530 |

Paired differences (pooled):

- thin lens minus sigma px: -0.0488 [-0.0719, -0.0280];
- px + calibrated floor minus sigma px: +0.0049 [+0.0020, +0.0073];
- sigma / calibrated floor minus sigma px: +0.0042 [+0.0023, +0.0062];
- per-ISO-band floor minus sigma px: +0.0029 [-0.0016, +0.0075];
- thin + calibrated floor minus thin lens: +0.0383 [+0.0175, +0.0628].

The px + calibrated floor difference by ISO band:

- < 1600: -0.0012 [-0.0088, +0.0043];
- 1600-5000: +0.0049 [-0.0000, +0.0120];
- >= 6400: +0.0041 [+0.0005, +0.0076].

Per-frame AUC (thin lens): median 0.794; 14.4 % of frames lie below 0.6. On field0925 the per-frame median is 0.849.

Findings:

- Pixel sigma separates better than millimetres, because the millimetre conversion mixes frames with different subject distances.
- The calibrated floor adds a small but significant gain.
- The lens term gives +0.038 over the pure thin-lens model, but the millimetre map still stays below the pixel map.

## Frames looked at

- R52_7195 (park1, box on the flank): box 1.14 px, subject 1.41, background 2.91. Thirds along the subject: 1.45 / 1.08 / 1.68.
- R52_7196: box 1.40, subject 1.53, background 2.61. Thirds: 1.58 / 1.36 / 1.61.
- Neither frame shows a clear head-against-flank falloff. In both, the in-focus ground band at the bird's distance is visible, and the background rises blurred.
- The smooth grey flank reads partly as high sigma. This is an artifact of textureless areas.
- 9580 (black pigeon): the dark, textureless plumage reads as blurred.
- 7314 and 7647: the subject sigma is large. These frames may be real misfocus with a sharp background, which is a failure of the proxy, not of the map.
- field0925 6906 (crow on the ground): the ground in the same plane is as sharp as the crow, so defocus cannot separate them. The far background is blurred.
- field0925 5237 (flying bird on sky): the AUC is high only because the empty sky counts as blurred.

## Defocus Cue in the Region Crawler

Data: 719 frames with YOLO confidence at least 0.5, 72 bursts. The measure is the IoU against the YOLO mask, with failures counted as 0.

| Variant | Mean IoU | Median IoU | Frames below 0.3 |
|---|---|---|---|
| base (colour only) | 0.592 | 0.711 | 27.1 % |
| w = 1 | 0.610 | 0.753 | |
| w = 2 | 0.618 | 0.768 | |
| w = 3 | 0.620 | 0.768 | |
| w = 4 | 0.621 | 0.761 | |
| pw = 0.3 alone | 0.597 | 0.723 | |
| w = 3, pw = 0.3 | 0.628 | 0.769 | 24.1 % |

- pw = 1 and pw = 3 were worse on a 40-frame subset.
- The histogram-separation gate hurt: gate 0.2 gives a mean of 0.615.
- With w = 0 and pw = 0 the output is identical to the base.
- Leave-one-burst-out selection picked w = 3, pw = 0.3 in all 72 folds. The change in mean IoU is +0.0360 [+0.0027, +0.0663] (burst bootstrap, B = 1000).
- By ISO band: < 1600 +0.0456 [+0.0154, +0.0862]; 1600-5000 +0.0291 [-0.0094, +0.0704]; >= 6400 +0.0401 [-0.0275, +0.1118].
- 79 frames gain more than 0.2 and 29 lose more than 0.2.

38 frames where colour alone fails (base below 0.3) and the cue fixes them. Examples:

| Frame | Base IoU | With the cue |
|---|---|---|
| park1 7181 | 0.24 | 0.99 |
| park1 6623 | 0.09 | 0.98 |
| park1 6601-6624 | about 0.1 | 0.94-0.98 |
| park1 7311 | 0.25 | 0.97 |
| park1 6702 | 0 | 0.89 |
| field0925 7241 | 0 | 0.87 |
| field0925 3981 | 0 | 0.71 |

In park1 6623 the colour-only mask kept only the beak; with the cue it covers the whole bird.

Regressions:

- field0925 5631 and 5634, and park1 6546 and 6548 (a bird on sky with a rail) go from about 0.9 to 0, because the finder then reports no subject.
- park1 6555 and 7048-7053: the mask leaks into a sharp grass band in the same plane as the bird.

## Timing

Measured on one thread pinned to one core, 60 frames:

- AF box plus a 50 % margin: median 0.39 Mpx, 12 ms; p90 223 ms.
- Full subject search region: median 1.93 Mpx, 66 ms; p90 913 ms; max 1627 ms at 45 Mpx.
- About 32-34 ms per Mpx.

## Next steps

1. Wire the Defocus Cue into the Camera finder behind a switch and bump `CAMERA_V`.
2. Fix the two regressions:
   - frames of a bird on sky that turn into "no subject";
   - the leak into a sharp ground band in the same plane.
3. Add a texture-against-blur confidence, so that textureless plumage does not read as blurred.
4. Calibrate the floor per position in the frame once frames with off-centre boxes exist.
5. Add a "Defocus map" viewer overlay: a server endpoint plus page code. It was skipped in this spike because it is not cheap.
