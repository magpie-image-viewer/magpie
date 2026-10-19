# Why the embedded JPEG box beats the RAW Box below ISO 1600, and a RAW-side fix (eagle, 2026-10-20)

Brief (magpie): merged14 reads fa_p, fa_tile75 and es_n50 from the embedded JPEG below EXIF ISO 1600 because the JPEG box won
there (+2.3 [-0.8, +5.5] on 262 pairs, +3.9 [+0.7, +7.2] with V). Find what in the JPEG helps, rebuild it from the RAW, and
check the RAW-to-JPEG geometry (lens corrections) that the owner is worried about.

Labels: the pair picks are the owner's (**human**). Everything else here (tone curves, kernels, shifts, gains, lens tags) is
**agent-derived** and uses no pick.

## 1. Verdict

The JPEG's advantage is its **tone mapping**, not its sharpening, demosaic, noise reduction, resolution or bit depth. The
shipped RAW Box grey uses the Scoring Tone (`rawcrop.tone_m`): each window is gained so that its own median lands at 0.18,
then clipped and sRGB-encoded. On a dark crop that gain is 1 to 5 stops above the camera's exposure: 22 % of the low-ISO pair
frames have more than 10 % of the box clipped at 255 (JPEG: 2 %), and where the Scoring Tone lifts the crop by 0.5 stop or more
(11 bursts, 72 pairs) the JPEG box wins by 11.1 points (elsewhere 2.2). Clipped highlights flatten the bright side of every
edge, so soft and sharp edges read alike (synthetic: the measured rise is half the true one and its slope with blur halves).

The fix needs no JPEG: the **Exposure Tone**, a fixed two-parameter curve on the absolute linear luma (the crop is as bright as
the camera exposed it), on the shipped shrunk decode. Frozen merged14, 299 pairs below ISO 1600 (40 bursts):

- Exposure Tone RAW Box 84.6 vs JPEG box 85.3: **-0.7 [-2.8, +1.3]**.
- vs the shipped RAW Box 80.9: **+3.7 [+1.2, +6.4]**.
- Field bursts (R + V, 186 pairs): -0.5 [-3.4, +2.2] vs the JPEG and +5.9 [+2.1, +10.5] vs the shipped box.

The cost is under 1 ms per frame on top of today's grey: it replaces `tone_m`, with no extra decode.

Geometry is not a problem on the owner's data. Every frame of the owner's own shooting (22,000 CR3 files, all lenses) has
Distortion Correction, Digital Lens Optimizer, Peripheral Illumination and CA correction Off. On the pair crops the
JPEG-to-RAW shift is 0.02 px median and 0.17 px at most. When Distortion Correction is On (only body samples: RF28-70mm F2 L
on the R5, RF24-70mm F2.8 L on the R1), the JPEG content moves 15-18 px at mid-field and 35-55 px in the corners at 24-28 mm.
That is 10 % of a 490 px AF box and 20-35 % of a 160-300 px eye or head ROI, enough to put a JPEG reading on other content.
DLO and peripheral illumination alone move nothing (at most 0.2 px).

Recommendation: below ISO 1600 read the RAW Box on the Exposure Tone grey and drop the JPEG input, after the held-out refit
in section 6 passes. Until then, keep the JPEG box only when DistortionCorrectionSetting is Off, and fall back to the RAW Box
when it is On.

## 2. Data and method

- Pairs: the owner's picks below EXIF ISO 1600. Sets: C 113 pairs (19 bursts), R 137 (8 bursts), V1+V2 49 (13 bursts); P has
  no burst below 1600. That makes 299 decided pairs in 40 bursts, 236 frames. H is all ISO 6400 and above.
  - The picks are scratch copies of `pairs-card1017-state`, `pairs-afpulse-state`, `_scratch/pair-check/picks-5.csv`
    and `pairs-val*-state`, read with `validate.read_picks`.
  - Raws were read only from these roots: the card, its SSD copy, the offload SSD (park1, park30sep) and the validation
    folders.
- Crop: the judged 480 px pair crop, registered as `pairscore.score_burst` does. The shipped inputs come from `track.measure`
  through `2026-10-19-m14-score.py` (lite).
- Greys: over the RAW Box decode region (`rawgate.box_region`), every pipeline produces a uint8 grey. The library measures
  each one the same way: `cppbox.measure_u8`, then `cppmodel.classify` with the Diffraction Correction for fa_p,
  `diffraction.tile75` and `es_n50`.
  - The JPEG grey reproduces the runtime's JPEG box: fa_p is within 0.005 and tile75 within 0.002 (the decode margin
    differs).
  - The shipped grey reproduces the RAW Box exactly.
- Scores:
  - Univariate in-burst agreement of each box reading.
  - The frozen merged14 model (`merged.burst_explain`, shipped weights, in-burst order by u_hat). It takes the pipeline's
    fa_p, fa_tile75 and es_n50; x_E, sn_ref and the Detail SNR stay as shipped.
  - z-map: J5's mu / sd ('jpeg', as merged14 reads the JPEG box) or MAIN's ('raw'). Both maps agree within 1 point; the
    tables use 'jpeg'.
  - Agreement is paired on the pairs both arms order, with a burst bootstrap (2000 draws). A scene bootstrap is not used
    here: R and V scenes are bursts, and C bursts are near-independent stacks.
- The embedded JPEG is full resolution: 8192 x 5464 on the R5 Mark II, the RAW crop area (sensor 8480 x 5650, crop origin
  272, 176), and 6000 x 4000 on the R1. There is no downscale.
- Owner's settings (tags of all 22,030 CR3 files, exiftool):
  - Picture Style Fine Detail with Sharpness 4, Fineness 1, Threshold 1 on 21,952 files.
  - High ISO NR Off.
  - Quality C-RAW on 21,262 files; lossless RAW only on 690 Fine Detail files and 22 Standard files.
  - Every pair frame below ISO 1600 is C-RAW.

## 3. Ablation (frozen merged14 and single readings; human pairs below ISO 1600)

Pipelines:
- J: the JPEG grey.
- S: shipped (shrunk full decode, MHC demosaic, camera-matrix luma, Scoring Tone).
- F: S without the shrink.
- Bl: bilinear demosaic.
- _u: Canon-fitted unsharp mask.
- _K: 7 x 7 least-squares kernel from the toned RAW grey to the JPEG (Canon's whole linear detail path).
- _tJ: ORACLE tone (the RAW mapped onto the JPEG's own grey levels per window; JPEG-dependent, an ablation only).
- _tC: one global Canon curve, log2 luma to grey, pooled.
- _tCc: the same curve fitted on C frames only.
- _tN: Exposure Tone (log-logistic fit of the Canon curve).
- _tA: absolute exposure, plain sRGB with a single global gain.
- _tB: Scoring Tone with one gain per burst.
- _tCm: Canon curve on the median-normalised luma.
- _tR: Scoring Tone with a soft highlight shoulder.
- J_tS: the JPEG mapped onto the Scoring Tone's levels.

| pipeline | merged14, all 299 | minus S | minus J | minus S, field 186 | minus S, C 113 | fa_p minus S | tile75 minus S | es_n50 minus S |
|---|---|---|---|---|---|---|---|---|
| J | 85.3 [80.8, 89.7] | +4.3 [+1.8, +7.2] | 0 | +6.5 [+2.7, +11.3] | +0.9 [-1.8, +3.6] | +0.3 | +3.3 | +2.0 |
| S (shipped) | 80.9 [75.0, 86.7] | 0 | -4.3 [-7.2, -1.8] | 0 | 0 | 0 | 0 | 0 |
| F (no shrink) | 80.9 | +0.0 [-0.9, +0.9] | -4.3 | +0.0 | +0.0 | +2.3 | -3.7 | +0.0 |
| Bl (bilinear) | 78.3 | -2.7 [-5.1, -0.5] | -7.0 | -2.7 | -2.7 | +1.0 | -3.3 | -0.7 |
| S_u (USM) | 81.3 | +0.3 [-1.7, +2.3] | -4.0 | +1.1 | -0.9 | -0.3 | -1.0 | -0.3 |
| S_tC_K (tone + kernel) | 83.3 | +2.3 [+0.0, +4.5] | -2.0 | +3.8 | +0.0 | +3.3 | +0.3 | +1.7 |
| S_tC (tone, no kernel) | 82.6 | +1.7 [+0.0, +3.3] | -2.7 | +2.2 | +0.9 | +3.0 | +1.7 | +2.3 |
| F_tC | 84.6 | +3.7 [+0.9, +6.9] | -0.7 | +4.3 | +2.7 | +1.0 | -0.7 | +1.3 |
| S_tJ (oracle tone) | 84.6 | +3.7 [+1.4, +6.1] | -0.7 [-3.2, +1.5] | +5.4 [+1.7, +9.6] | +0.9 | +7.4 | +2.0 | +4.7 |
| J_tS (JPEG, RAW tone) | 82.9 | +2.0 [+0.0, +4.5] | -2.3 [-5.4, +0.4] | +2.7 | +0.9 | +2.3 | +0.7 | +0.3 |
| S_tR (soft shoulder) | 81.6 | +0.7 [+0.0, +1.7] | -3.7 | +1.1 | +0.0 | -1.3 | +0.0 | +1.7 |
| S_tB (burst gain) | 80.6 | -0.3 [-2.0, +1.0] | -4.7 | -0.5 | +0.0 | +0.3 | -0.7 | +0.7 |
| F_tCm (Canon, median-normalised) | 80.9 | +0.0 [-2.1, +2.0] | -4.3 | +0.5 | -0.9 | +0.3 | -4.0 | -2.0 |
| S_tA (absolute sRGB) | 82.9 | +2.0 [-0.6, +5.0] | -2.3 | +3.2 | +0.0 | +3.0 | +0.3 | +2.3 |
| S_tCc (curve from C only) | 82.6 | +1.7 [+0.0, +3.8] | -2.7 | +2.7 [+0.5, +6.0] | +0.0 | +2.0 | +1.7 | +3.0 |
| **S_tN (Exposure Tone)** | **84.6 [79.9, 89.2]** | **+3.7 [+1.2, +6.4]** | **-0.7 [-2.8, +1.3]** | **+5.9 [+2.1, +10.5]** | +0.0 | +4.3 | +1.3 | +2.3 |
| F_tN | 81.6 | +0.7 [-2.0, +3.2] | -3.7 | +0.5 | +0.9 | -2.3 | -0.7 | +1.3 |

The single readings on all 299 pairs: J fa_p 77.3, tile75 85.6, es_n50 82.6. S gives 76.9, 82.3 and 80.6.

Reading of the ladder:
- **Tone closes the gap; nothing else does.**
  - The JPEG's own tone on our RAW (S_tJ) recovers 3.7 of 4.3 points.
  - The JPEG pushed through our tone (J_tS) loses 2.3 of them.
- **What matters is the exposure anchor, not the curve shape.**
  - Any curve on the absolute luma helps: tN +3.7, tC +1.7 to +3.7, tA +2.0.
  - Every per-window or per-burst median normalisation helps nothing: tB -0.3, tCm 0, tR +0.7.
  - The per-burst gain (tB) rules out in-burst gain jitter as the cause.
  - The soft shoulder (tR) shows that the clip alone is not the whole story. Lifting a dark window by several stops also
    pushes its edges up the gamma's flat part.
- **Sharpening is not the JPEG's advantage.**
  - The least-squares kernel from our grey to the JPEG is a blur core (centre 0.37, neighbours 0.17-0.20) with a negative
    ring at 2 px (-0.02 to -0.04). Canon's demosaic is softer at 1 px than MHC, and the Fine Detail sharpening lifts
    mid-frequencies.
  - The best-fit unsharp mask has a negative amount (-1.3 at sigma 0.5).
  - Adding either one changes nothing or costs points (S_u +0.3, tone + kernel at most equal to tone alone).
- **Demosaic:** bilinear costs 2.7 points; MHC (shipped) is right. **Shrink vs full decode:** neutral with the Scoring Tone. With
  the Exposure Tone the shrink is needed (F_tN +0.7 vs S_tN +3.7). Darker crops keep more of their noise on the curve's steep
  part, and the shrink takes it off.
- **Noise reduction, 8-bit, resolution:**
  - In-camera High ISO NR is Off on every frame.
  - Both greys are 8-bit.
  - The JPEG is full resolution and sits 0.02 px from the RAW.
  - None of these can explain the gap.
- **C-RAW:** every frame here is C-RAW, so the lossy codec cannot be split out. The JPEG would carry detail the RAW lost if
  Canon rendered it before the C-RAW quantisation. Two results say it does not, here:
  - The oracle tone already recovers the gap.
  - The kernel fit shows no extra fine detail in the JPEG.
- Static cards (C) are flat for every pipeline (about 92 %): the gap is on field bursts.

Where the gap lives (per burst, merged14, J minus S), by how far the Scoring Tone lifts the crop above the camera exposure,
log2((0.18 / window median) / 2.18):
- Below +0.5 stop (29 bursts, 227 pairs): +2.2.
- +0.5 stop or more (11 bursts, 72 pairs): +11.1. Examples:
  - park1 R52_1288+7, +5.1 stops: J 76.9, S 61.5, Exposure Tone 76.9.
  - park30sep R52_1403+9, +0.9 stop: J 64.7, S 52.9, Exposure Tone 64.7.

Multiple comparisons: about 20 pipelines were scored on the same 299 pairs, so a single +3.7 can be luck. The consistent
signal is the sign split: all 17 absolute-exposure variants are above S (+0.7 to +3.7), and all 10 median-normalised ones
(Scoring Tone, burst gain, shoulder, median-normalised Canon curve, each with and without USM or shrink) are at -0.3 to +0.7. S_tN is the pick by principle (the Canon curve in two parameters, fitted without picks), not by its
rank. The held-out refit in section 6 is the acceptance test.

## 4. Geometry (agent-measured; maker-note tags by exiftool)

Method (`2026-10-20-jl-geometry.py`):
- 17 blocks of 384 px per frame: the centre, mid-field (|u| or |v| 0.5), the edges (0.9 on one axis) and the corners
  (0.9, 0.9).
- RAW: full decode, linear luma, mapped on the block's JPEG levels.
- JPEG: the embedded grey of the same JPEG-px region, as the runtime maps it (JPEG px = sensor px - crop origin, no warp).
- Shift: phase correlation with a sub-pixel peak. Blocks with peak < 0.03 or a black block are left out.
- Corner gain: the JPEG linearised by the frame's own central tone curve over the RAW luma, in stops relative to the
  centre. It is rough, +-0.2 stop.

| body | lens | mm | f | dist / DLO / periph | centre px | mid-field max px | edge max px | corner max px | corner gain (stops) |
|---|---|---|---|---|---|---|---|---|---|
| R5 | RF28-70mm F2 L USM | 28 | 2.0 | On / On / On | 0.29 | 17.7 | 28.7 | 51.9 | +0.73 |
| R5 | RF28-70mm F2 L USM | 28 | 2.8 | On / On / On | 0.30 | 16.9 | 26.2 | 47.9 | +0.10 |
| R5 | RF28-70mm F2 L USM | 28 | 5.6 | On / On / On | 1.09 | 16.9 | 30.2 | 55.2 | +0.44 |
| R5 | RF28-70mm F2 L USM | 35 | 4.0 | On / On / On | 0.36 | 10.3 | 18.1 | 35.8 | +0.31 |
| R5 | RF28-70mm F2 L USM | 35 | 4.0 | On / On / On | 0.08 | 3.8 | 14.1 | 14.7 | +0.15 |
| R5 | RF28-70mm F2 L USM | 38 | 2.0 | On / On / On | 0.11 | 4.6 | 6.9 | 11.6 | +0.24 |
| R1 | RF24-70mm F2.8 L IS USM | 24 | 2.8 | On / On / On | 0.77 | 15.7 | 22.8 | 35.2 | +0.22 |
| R1 | RF24-70mm F2.8 L IS USM | 42 | 2.8 | On / On / On | 0.09 | 21.7 | 23.2 | 18.7 | +0.06 |
| R1 | RF24-70mm F2.8 L IS USM | 24 (3 frames) | 2.8 | Off / On / On | <= 0.06 | <= 0.11 | <= 0.11 | <= 0.15 | -0.27..+0.08 |
| R1 | RF24-70mm F2.8 L IS USM | 46-61 (3 frames) | 2.8-5.6 | Off / On / On | <= 0.05 | <= 0.11 | <= 0.14 | <= 0.14 | +0.01..+0.07 |
| R5m2 | RF24-70mm F2.8 L IS USM | 69 | 8.0 | Off / On / On | 0.06 | 0.08 | 0.17 | 0.14 | +0.08 |
| R5m2 | RF70-200mm F2.8 L IS USM | 70 / 200 | 3.2 | Off / On / On | <= 0.17 | <= 0.21 | <= 0.17 | <= 0.14 | +0.30 / +0.55 |
| R8 | RF50mm F1.8 STM | 50 | 2.0 | Off / On / Off | 0.02 | 0.06 | 0.02 | 0.08 | +0.04 |
| R5 | Sigma 14mm F1.8 Art (3 frames) | 14 | 1.8 | Off / Off / Off | <= 0.02 | <= 0.04 | <= 0.03 | <= 0.05 | -0.20..+0.01 |
| R5m2 | RF100-500mm (owner, 4 frames) | 100-500 | 4.5-7.1 | Off / Off / Off | <= 0.11 | <= 0.07 | <= 0.08 | <= 0.10 | -0.04..+0.15 |
| R5m2 | RF70-200mm Z + RF2x (owner, 2) | 400 | 5.6-16 | Off / Off / Off | 0.01 | 0.02 | 0.01 | 0.02 | 0.00 |
| R5m2 | RF50mm F1.4 L VCM, Sigma 85 Art + 1.4x (owner, 3) | 50-85 | 1.4-2.0 | Off / Off / Off | <= 0.07 | <= 0.11 | <= 0.30 | <= 0.15 | -0.05 |
| R5m2 | owner's pair crops below ISO 1600 (236 frames) | 400-700 | | Off / Off / Off | 0.02 median, 0.09 p95, 0.17 max (judged crop) | | | | |

Two frames were not measured: an RP RF35mm (the decoder raised an error) and two dark RF70-200mm Z frames at 70 mm (no block
matched).

- **RF 28-70mm F2.8 IS STM: no frame exists.** It is not on any root: `<raws>` (all subfolders, including body-samples and
  testsets), the offload SSD, or the card's DCIM 100-102 (22,030 CR3 read). The closest proxy is the RF28-70mm F2 L USM on
  the R5 (6 body-sample frames: 28 mm x 3, 35 mm x 2, 38 mm). There is no 70 mm frame with Distortion Correction On. The
  RF24-70mm frames at 61-69 mm have it Off and read <= 0.17 px. The owner may shoot the F2.8 IS STM: 28 mm and 70 mm, with
  Distortion Correction On and Off, and a box at the centre, mid-field and a corner.
- The shift field is a radial pull-in, the barrel correction. Its size depends on the correction, not on the focal length
  alone: the 24-70 at 42 mm with correction On moves 19-23 px everywhere off-centre.
- **Worst case: 55 px in a corner at 28 mm f/5.6, 30 px at the long edge, 17 px at mid-field.** For a 490 px AF box that is
  up to 11 % of its width (most of the box still overlaps). For a 160-300 px eye or head ROI it is 18-34 % in the corners and
  6-11 % at mid-field: another feather, another eye edge.
- **Vignetting correction:** the JPEG's corners are brightened by +0.1 to +0.7 stop (median about +0.2) where Peripheral
  Illumination is On.
  - A linear gain multiplies signal and noise alike, so SNR and contrast ratios do not change.
  - What changes is where the corner sits on the tone curve: section 3's mechanism, at a third of the size of the Scoring
    Tone's median lift. It also raises the JPEG's noise in grey levels by the same factor.
  - The RAW Box is untouched by it. The Exposure Tone sees the uncorrected corner, about 0.2 stop darker than the JPEG.
- **How the runtime maps the box today:**
  - `meta.af_boxes` scales the maker-note AF areas (AFImageWidth x AFImageHeight) to the JPEG size.
  - `track.measure` decodes the JPEG box at those pixels.
  - `rawgate.box_region` and `rawcrop.luma` read the RAW at JPEG px + the crop origin (`rawcrop.info()['crop']`).
  - Nothing reads DistortionCorrectionSetting or warps either image. The AF coordinates are the sensor's (dual-pixel AF on
    the uncorrected image; inferred, not checked), so with correction On it is the JPEG box that sits on other content, not
    the RAW Box.

## 5. Recommendation

**Exposure Tone RAW Box below ISO 1600; no JPEG input.** Pipeline, per frame and target:

1. Decode, shrink, demosaic and luma as shipped: the crxfast full decode of the box window plus pad, `crxfast_shrink_hf`
   with k 1 and the frame noise line, Malvar-He-Cutler, and the camera-matrix luma y = wy . (wb / (white - black)) (raw -
   black). 1.0 is saturation.
2. Exposure Tone in place of `tone_m`:
   - v = (y / C_EXP)^N_EXP
   - grey = round(TOP_EXP v / (v + 1)), clipped to 0..255, uint8
   - No window statistic.
3. `cppbox.measure_u8` as shipped. Then fa_p via `cppmodel.raw_level`, fa_tile75 via `diffraction.tile75(row, 'rb_es_q75')`,
   and `rb_es_n50`.
4. z-map: these three inputs read against J5's mu and sd (`box_src 'jpeg'` path of `merged._box_z`), exactly as the JPEG box
   is read today. x_E, sn_ref and the Detail SNR stay as shipped.

Constants for sparrow (fitted on 236 crops without labels, `fit_nr`; rms 2.5 grey levels to the pooled Canon Fine Detail
curve):

```
EXPOSURE_TONE_ISO_MAX = 1600   # EXIF ISO below this: the RAW Box grey uses the Exposure Tone (replaces JPEG_ISO_MAX's JPEG box)
N_EXP   = 1.10                 # log-logistic contrast
C_EXP   = 0.1058               # linear luma (1.0 = white level, after WB) mapped to TOP_EXP / 2
TOP_EXP = 275.0                # asymptote; grey 255 only above saturation
```

- Cost: 0.9 ms numpy on a 544 x 544 window (the shipped `tone_m` takes 4.0 ms, for its median). The decode is the shipped
  one. In C it is one `powf` and a divide per pixel in the `focuskern` luma kernel.
- Version bumps: `GATE_V` and `CACHE_V`, because the RAW Box values change below ISO 1600; `MODEL_V` too, because the
  JPEG input rule goes. ALGORITHMS.md: the RAW Box row (*Exposure Tone*, proposed name).

**Predicted wins:**
- Field bursts with a dark subject, a dark crop in a bright frame, or a backlit bird.
- Any box where the Scoring Tone lifts the crop by more than half a stop.
- Every lens with Distortion Correction On: the RAW Box has no geometry error.

**Predicted losses:**
- A frame shot with exposure compensation far off (a crop under-exposed by 3 stops sits on the dark toe; untested).
- Highlight Tone Priority or ALO files: the JPEG differs from this curve, but we no longer read the JPEG.
- Other Picture Styles: the curve is the Fine Detail one, but the owner uses Fine Detail on 99.6 % of files.
- Noisy low-ISO crops if the shrink is ever turned off (F_tN lost 3 points).

**Fallback, if the refit kills it:** keep merged14's JPEG box, but only when DistortionCorrectionSetting is Off or the box's
centre lies within 0.3 of the half-diagonal from the image centre. Otherwise use the RAW Box. The table puts the box shift at
<= 1 px at the centre and 4-17 px by |u| 0.5. A correction map (the measured radial field per lens and focal length) is
possible but needs a phase-correlation calibration per lens; it is not worth it when the RAW Box can be read directly.

## 6. Acceptance test and kill criterion

- Test: `2026-10-19-m14-eval.py --what lowiso` with a third input 'etone' below ISO 1600 (the RAW Box rescored with the
  Exposure Tone). It is held out by leave-one-scene-out on H, C, P and R, with stage A and stage B refit, and paired against
  both the shipped shrink and the JPEG box on the same pairs. Also score V (the owner's held-out set) and the 17 low-ISO
  card sweeps (Spearman with the agent-derived geometric u).
- **Kill** if any one of these holds:
  1. vs the JPEG box below ISO 1600 (fit sets): the paired 95 % CI lies entirely below 0, or the point is below -1.5.
  2. vs the shipped shrink: the point is below +1.5.
  3. V below ISO 1600: worse than the JPEG box by more than 3 points.
  4. Sweeps Spearman below ISO 1600 more than 0.01 under the shrink.
  Then keep the JPEG box with the distortion fallback of section 5.
- Not in scope, open:
  - The Exposure Tone at ISO 1600 and above. Today's 1600-3200 band reads the shrink; the same lift-and-clip happens there
    when the crop is dark, but the noise interaction needs the refit.
  - A frame-metered variant: a whole-frame median from a cheap low-resolution decode, in place of the fixed C_EXP.

## 7. Checked, derived, cited, guessed

- Checked numerically:
  - Every table.
  - The runtime reproduction of the JPEG and RAW Box readings.
  - The synthetic edge (`2026-10-20-jl-exposure-tone.py`): true 10-90 rise 2.56 / 5.13 / 7.69 px. The Scoring Tone reads
    1.48 / 2.55 / 3.73 with the sky clipped at 255. The Exposure Tone reads 2.58 / 4.74 / 7.10.
  - The tone timings.
  - Geometry on 33 frames.
- Derived: why a linear vignetting gain leaves SNR unchanged; why window-median gain clips a dark-median window's highlights.
- Cited: Canon manual ranges for Picture Style sharpness (Strength 0-7, Fineness 1-5, Threshold 1-5). Canon publishes no
  mapping to an unsharp mask radius (cam.start.canon Picture Style pages).
- Guessed or inferred:
  - That AF coordinates are uncorrected sensor coordinates.
  - That the mechanism is tone placement plus clipping. The ablation pins it on the exposure anchor; the exact feature
    path inside sharplib was not traced.

## 8. Prototypes (PROTOTYPE, not runtime code)

- `notes/eagle/proto/2026-10-20-jl-extract.py`: pass 1. Per low-ISO pair crop it keeps the shipped inputs and the greys
  (JPEG, shrunk / full / bilinear linear luma) as npz in scratch.
- `notes/eagle/proto/2026-10-20-jl-ablate.py`: pass 2.
  - It holds every pipeline of section 3 and the label-free fits: the Canon curve, the unsharp mask, the 7 x 7 kernel,
    the absolute gain and the Naka-Rushton fit.
  - It runs the library features and the pair evaluation (univariate plus the frozen merged14).
- `notes/eagle/proto/2026-10-20-jl-geometry.py`: the block phase-correlation and gain map per frame, with a radial fit.
- `notes/eagle/proto/2026-10-20-jl-exposure-tone.py`: the recommended tone and its constants, plus the synthetic edge test.

Rerun (scratch cleaned after this run):
1. Run `jl-extract.py` with the five `--set` copies and the scoped roots (about 4 min on two cores).
2. Run `jl-ablate.py --what features`, then `--what eval` (about 2 min).
3. Run the tag survey `exiftool -fast -r -csv` over the three roots (about 30 min).
4. Run `jl-geometry.py --files LIST` (about 1.5 min for 33 frames).
