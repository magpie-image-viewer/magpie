# Deep Research result and review: Canon Dual Pixel RAW on the EOS R5 Mark II

Problem statement: `notes/2026-10-15-dr-dual-pixel-raw.md`. The result came back from Gemini Deep Research on
2026-10-15 as pasted text (tables flattened, formulas as inline LaTeX, some `[cite: n]` markers without a reference
list). Below is a condensed record of its claims and magpie's review. Treat every claim as unverified unless the
"checked" column says otherwise.

## Claims of the report, condensed

1. Availability
   - DPRAW was added in firmware 1.3.0; 1.3.1 and 1.3.2 fixed reboots and lockups with DPRAW (with AEB and the
     continuous self-timer).
   - Continuous shooting is allowed but forced to Low-Speed Continuous (about 3 fps); H+ and H switch to L.
   - Mechanical shutter and EFCS only; electronic shutter, pre-continuous capture, multiple exposure, HDR and focus
     bracketing are disabled.
   - RAW and C-RAW both work; the 1.6x crop works; the RAW buffer drops from about 70 to 28 frames.
   - Source given: the product manual section UG-03_Shooting-1_0530 (not seen by us).
2. File layout
   - The CR3 holds the full image (A+B) in the main RAW track and one half (A) in a further track (the report says
     track 5, with CMP1 / CDI1 / IAD1 boxes in its CRAW sample description); B = (A+B) - A.
   - Both tracks are CRX coded, 14 bit; C-RAW makes both lossy.
   - A carries about half the light (-1 EV), with no digital gain applied.
3. Decoders
   - LibRaw: `rawparams.shot_select` (0 = A+B, 1 = A) from 0.21 on; `unprocessed_raw` exports the Bayer data.
   - rawpy: `rawpy.imread(path, shot_select=1)`.
   - DPRSplit (LibRaw LLC) splits CR2 / CR3 DPRAW into DNG pairs.
   - rawspeed, darktable, RawTherapee and dcraw do not decode the second image.
4. Geometry
   - Every pixel is split left / right (sensor long axis, landscape), the same for all Bayer channels; no cross-type
     split on the R5 Mark II. Disparity is horizontal only.
   - Disparity d = alpha x c / p, with c the blur-disc diameter and p the pixel pitch (4.39 um). For a uniform circular
     pupil the half-disc centroids are 4/(3 pi) of the pupil diameter apart, so alpha = 0.424; the report quotes
     0.35-0.45 for real lenses (attributed to Punnappurath et al., no page or table).
   - Disparity scales with 1/N and vanishes in the noise beyond about f/8-f/11; it depends on the exit-pupil distance,
     and drops toward the frame corners where vignetting cuts the pupil ("cat's eye").
5. Pitfalls
   - The A and B halves are shaded unequally toward the left and right frame edges: match on high-passed or
     contrast-normalised data, not raw brightness.
   - Lens corrections (peripheral illumination, distortion) are computed for A+B and must not be applied before
     matching.
   - Extenders: a 1.4x costs 1 EV and a 2x costs 2 EV of aperture, so the disparity per unit of defocus halves with a 2x;
     the exit pupil also moves.
   - Sign: the shift between A and B flips sign across the focal plane (front vs back focus).

## Review (magpie, 2026-10-15)

Checked on our side:

- The repository's rawpy 0.27.1 (LibRaw 0.22.1) has `imread(pathOrFile, shot_select=0)`, documented as "select which
  image to extract from RAW files that contain multiple images (e.g., Dual Pixel RAW)". So the fallback decoder can read
  the second image today; crxfast does not need a port before a first spike.

Plausible and useful (consistent with the dual-pixel literature and with how LibRaw and DPRSplit handle DPRAW):

- The A+B plus A layout and B = (A+B) - A.
- The left / right split, the same for all channels; horizontal-only disparity, so the green planes suffice.
- Disparity about 0.42 x the blur-disc diameter for a full circular pupil, falling with f-number, extenders and field
  height.
- Match on high-passed data; never on corrected data.

Errors:

- The B formula in the report's code is wrong. Both tracks carry the black pedestal, so (A+B) - A removes it:
  B = (A+B) - A + black. The report clips (A+B) - A to [black, white], which cuts off the darkest values of B.
- The sign-convention paragraph contradicts itself (which pupil half reaches which photodiode). Take the sign from a
  focus ladder, not from the text.

Unsourced, do not rely on:

- Black level "512 at low gain, 2048 at high ISO": no source; we use the measured Dark Strip anyway.
- "Track 1 JPEG 6000 x 4000": probably wrong; our CR3 files carry a full-size preview.
- "Track 4 CTMD stores gyro telemetry": no source. The level tags we know (RollAngle / PitchAngle, 0.1 degree, no yaw)
  are too coarse for motion (see KNOWLEDGE).
- alpha 0.35-0.45 "measured by Punnappurath et al.": no page or table. Our own focus ladder will measure alpha.
- The readout explanation (summing at the floating diffusion in electronic-shutter mode): speculation, not needed.
- The burst limits (L only, about 3 fps, 28-frame buffer): sourced to a manual section we have not seen. The user noted
  on 2026-10-15 that firmware 1.3.2 may add DPRAW bursts; confirm on the camera.

## What it means for the project

- Test frames: shoot DPRAW at f/4-f/5.6, without an extender, so the disparity is large; lens corrections do not change
  the RAW data. A focus ladder (known front and back misses) calibrates alpha and the sign.
- If the camera allows DPRAW in L continuous, a short DPRAW burst gives physical defocus labels inside a burst, and
  motion blur (no disparity) can be told from defocus on the same frames.
- First spike (after the user's DPRAW frames arrive): read A with rawpy `shot_select=1`, form B with the black level
  added back, high-pass both green planes, measure the horizontal A-B shift on the AF box or registered crop, and plot it
  against the ladder's known focus offsets. No runtime code before that.
