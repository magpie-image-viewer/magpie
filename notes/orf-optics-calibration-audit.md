# Per-camera calibration audit: pixel and micrometre constants

Written with the ORF work (branch `orf-support`). The rule: a camera- or lens-dependent number comes from the
file (EXIF or maker notes) and the opened image, not from a fixed default. This lists every constant in the
runtime that is expressed in pixels or micrometres, and says whether it depends on the camera.

## Now derived from the file

- Pixel pitch (`field/optics.py` `pitch_from_diag`, `af_viewer.py` `SCALE.pitch`): sensor diagonal divided by the
  diagonal of the opened image. ORF uses the maker-note `FocalPlaneDiagonal`; Canon uses the EXIF focal-plane
  resolution (tags 0xa20e and 0xa20f, unit tag 0xa210) times the image size it refers to
  (`optics.diag_from_resolution`). No tag: the pitch is unknown. Any crop or downscale of the image gives the right pitch.
- Circle of confusion (`optics.coc_mm`): 0.03 mm scaled by sensor diagonal over full-frame diagonal. Exactly
  0.03 mm within 1 % of full frame, so every Canon full-frame value is unchanged in kind.
- Magnification and effective f-number (`optics.magnification`, `optics.n_eff`): thin lens from the focal length and
  the focus distance tags, only for a distance of at least 4 f; otherwise unknown. No maker-note magnification tag exists
  in the Canon or Olympus notes read here, so none is used.
- Noise gate `iso_eq` (`field/rawgate.py`): uses the sensor diagonal when the row has one (ORF).

## Still fixed, and camera independent on purpose

- `LAMBDA_UM` 0.55 and `AIRY_K` 0.42 (`field/blurscale.py`, `field/lensfloor.py`): physics of the Airy disc.
- `LIMITS_PX` (1.5, 3.0, 6.0) in `field/blurscale.py`: the Blur Scale grades are defined in image pixels at
  100 %, as a viewer looks at the image. They are not micrometres. On a 3.75 um sensor the same grade is a
  smaller blur on the sensor than on a 4.39 um one. That is the intended scale, and the panel shows the pitch.
- `CHUNK` (512 px in `field/focusmap.py`), `BLOCKS_ACROSS`, `BLOCK_MIN_PX`, `BLOCK_MAX_PX`
  (`field/defocusview.py`), defocus `STEP` 4 px, `MARGIN` values: analysis grid sizes in pixels of the
  analysed image. They scale with nothing on purpose. For ORF at 4608 px (against 8192 px for Canon) the 512 px
  chunk covers a larger part of the frame; Phase C reads this as a known limit for the Stack Map.
- Tile size 160 px and `MIN_EDGES` in the sharpness code: fixed in pixels. The numbers were tuned on 8192 px
  Canon frames; ORF frames are measured at their own pixel size and no ORF value has been validated.

## Camera dependent, table or guess (still open)

- `optics.SENSOR_MM`, `optics.LENS_SPEC`, the focus-breathing blend and the default sensor are removed. There is no
  table keyed by camera or lens model in the optics code. Missing tags give unknown values, and the callers handle them.
- `rawgate.CAMERAS` and `REF_PITCH_UM` (R5 Mark II, 36 mm over 8192 px): the reference photosite for `iso_eq`.
- `orf.AF_BOX_FRAC` 0.06: last fallback only, the AF box side of an Olympus `AFPointSelected` frame, as a fraction
  of the image height, used when the file gives no size (no rectangle in the point, no `AFAreas`). Otherwise the
  size comes from the file (see the `field/orf.py` docstring).
- `burst.COC` 0.03: no longer used (replaced by `optics.coc_mm`); left in place for reference.
- `lensfloor` floor-group `airy_px`: (fixed, CAL_V lf2) now uses the median effective f-number N (1 + m) of the measured frames; it was the plain f-number, because a floor group mixes distances and has no
  single magnification. At high magnification the floor is underestimated. The group floor is measured, so this
  only affects the diffraction lower bound.

## Not audited

The Canon-only models (`cppmodel`, `MODEL_V`) were tuned on R5 Mark II frames and carry no per-camera
parameters; ORF frames use the box backend and the gate without them being calibrated for that sensor.
