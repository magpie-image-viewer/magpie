# Library View artefacts: crosshatch at high ISO, blown highlights (eagle 2026-10-25)

Owner reports (2026-10-25, human): R52_1684 (card2-bursts-2026-10-24/102EOSR5, ISO 20000) "looks blocky, akin to moire
patterns; that whole burst looks sharp"; R52_2054 (same folder, ISO 2500) "blows out details hard". Owner grades of the two
bursts (Band Octave grading, **human**): 1681-1684 sharp, 1685 slight; 2052-2054 sharp. Everything below is agent
measurement at main 1e61d18. Scripts and images: `<magpie-data>/eagle-libview/` (`stages.py`, `sweep.py`, `s<frame>/`,
`replay-<frame>/` from `tools/debug_replay.py`). Prototype: `notes/eagle/proto/2026-10-25-plane-nr-crosshatch.py`.

## 1. What the Library View shows

- The crop layer is `dbg['crop']` (`field/libview.py:500`), made by `libview._grey` (`field/libview.py:635-657`): for a CR3 (the
  default decode, `af_viewer.py:6578-6579`) it is `rawcrop.box_grey` with the frame's Box Shrink plan
  (`field/rawcrop.py:759-782`): crxfast full decode, Wiener shrink of the finest 5/3 level of each Bayer plane
  (`crxfast/src/shrink.cpp`), Malvar-He-Cutler demosaic, camera-matrix luma, Scoring Tone (`rawcrop.tone_m`, `:738`).
- That is exactly the grey `rawgate.box_features` measures for rb_* (`field/rawgate.py:361`, called at `:483` with the same
  `shrink_plan`). Since 90883a9 the picture is the model's RAW Box input. The only other caller is libheat.
- Not the embedded JPEG, not a half-res bin, not the 'denoise' panel (that is a separate optional cell, `field/denoise.py`).
- The canvas draws it with smoothing off at zoom >= 1 (`viewer/index.html:13280`, nearest neighbour).

## 2. Crosshatch / moire (R52_1684, neighbour 1683)

- Stage walk (zoom 400 %, `s1684/`): embedded JPEG clean; raw CFA, G1, G2 planes: white noise, no structure; full decode
  without shrink: white noise; pruned decode (the pre-90883a9 picture): strongest grid; shrunk grey (picture = model):
  grid plus speckle. First stage: the per-plane L0 removal / shrink, made visible by the demosaic.
- Spectrum of the box (Hann): a copy of the baseband at the row / column Bayer carriers (0.5, 0), (0, 0.5) with a notch at
  0.25 cyc/px. Carrier over notch power: JPEG 0.09 / 0.12, full decode 0.22 / 0.29, pruned 2.27 / 2.59, shrunk (model) 0.79 /
  1.37 (1684 / 1683). (0.5, 0.5) is not involved (MHC luma cancels G1 - G2 there).
- Cause (derived, checked on synthetic data): each Bayer plane is denoised on its own, so its residual noise becomes
  low-frequency but stays independent of the other planes; MHC (and any full-res demosaic) puts plane differences R - G,
  B - G onto the row / column carriers: a 2-px crosshatch whose strength wanders in blotches. Synthetic flat mosaic, sd 20 DN,
  per-plane box low-pass then MHC: carrier / mid ring 16.8 (raw 0.77; same low-pass after the demosaic 2.1).
- Not the cause: JPEG DCT blocks (JPEG is clean), Wiener tile seams (no 8/16 px periodicity), C-RAW decode (full decode
  clean), 2x2 binning (no bin in the path), decimation of the 5/3 (cycle spinning over 4 plane shifts keeps the carrier:
  1.56 / 2.72). Nearest-neighbour display at non-integer zoom adds beating but the texture is in the pixels.
- Prevalence (102EOSR5, 186 frames with an owner box): carrier over notch > 1 on 8 / 8 frames at ISO >= 5000, 20-24 % below.

### Does the model see it

- Removing the carriers (Gaussian notches, sd 0.04 cyc/px, at the three Bayer frequencies) from the model grey: es_n50 and
  es_c50 move by <= 0.0008, tiles by <= 1, box p by <= 0.016; fa_tile75 (raw es_q75) -0.011 / -0.012 on 2054 / 2053; noise
  sigma -4..-6 %. 1684 / 1683 have 0 qualified tiles with or without it. Weak: the score barely sees the crosshatch.
- The tile test is hit by the decimated shrink's speckle instead: cycle spinning gives tiles 0 -> 2 (1684) and 0 -> 9 (1683),
  noise sigma -15 %. Not a candidate yet, an observation (two frames).
- ew_s / x_E, tdf / tdm (Band Ratio = tdm - tdf), raw_cut, lum_z2_log10 read the Bayer planes (G1 x G2), never `box_grey`
  (only `rawgate.py:361`, `libview.py:654`, `libheat.py:101` call it): unaffected.
- 1684: replay Fusion p 0.926 sharp, 1683 0.905 sharp (owner sharp): no harm on this burst.

## 3. Blown highlights (R52_2054, neighbour 2053)

- Scoring Tone: gain = 0.18 / median of the window, clip at 1, sRGB (`rawcrop.tone_m`). The box (576 px, face under a black hat)
  has median luma 0.013, gain 13.5: everything above 0.074 linear clips. 23.2 % (2054) / 24.1 % (2053) of the box is 255 (the
  whole face); JPEG 0.003 %; RAW max 13373 / 12660 DN vs white 16383 (no sensor clip). Image: `s2054/jpeg-vs-clip.png`.
- In the model: sn_ref 2.66 / 2.58 > 1.70, so the RAW Box (rb_*) is the score's box input on this clipped grey.
  Unclipped arms (shrunk luma, gain capped so p99.9 < white; and the Exposure Tone of 5aq): es_n50 0.207 -> 0.183 / 0.183
  (2054), 0.214 -> 0.179 / 0.182 (2053): the clip boundary is a fake steep edge. es_q75 0.338 -> 0.317 / 0.351, 0.292 -> 0.316 /
  0.358; noise sigma 7.4 -> 3.0 / 2.3. Box p 0.34 -> 0.32 / 0.40. Both frames stay sharp (Fusion p 1.0).
- Not from 90883a9 (the tone is unchanged; the pruned picture clipped the same way). Known since 5aq (22 % of low-ISO frames
  with > 10 % at 255); below sn_ref 1.70 the JPEG box replaced it, at and above it the clip stays.
- Prevalence (102EOSR5): > 10 % clipped on 4 / 41 frames at ISO 1600-5000 (burst 2047-2054), 1 / 137 below 1600 (JPEG box
  there), 0 / 8 above 5000.

## 4. Fix proposals (not tested on pairs)

1. Crosshatch: a carrier notch on the RAW Box grey in `rawcrop.box_grey` (display and score together, so the picture stays the
   input): value change, GATE_V bump. Expected effect on pairs ~0 (readings move <= 0.012). Display-only alternative: notch only
   the picture, at the cost of the picture != input rule. Longer term: a demosaic-aware shrink (common-mode / chroma pooling across
   planes) instead of four independent plane shrinks.
2. Clip: cap the Scoring Tone gain so the window's p99.9 stays below white (soft shoulder or the gain cap). Value change for
   rb_* above sn_ref 1.70. Caution: Exposure Tone lost 4.2 points at ISO 3201-6399 (5ar); test the gain cap alone.
3. Kill rule for both: the Order Stability table recomputed from RAWs (validate.py), paired scene bootstrap per set and ISO band;
   kill on a CI wholly below 0 in any band, or any top-5 flip, or a diagnostic case failing.
