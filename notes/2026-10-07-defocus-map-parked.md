# Defocus Map: parked (2026-10-07)

> **Historical, not a current plan (2026-11-03).** The Defocus Map view was removed after this note was written.
> The relative-blur masking idea was not established, and the owner is not pursuing it. See
> [current status](../docs/STATUS.md).

Status: parked by the user, to revisit the week of 2026-10-12. The code stays in place
(`field/defocus.py`, `field/defocusview.py`, the viewer's map view, `field/lensfloor.py`). Not
removed, not used for any level.

## Why it is parked

The map shows distance swings of a metre or more inside one bird's back. Diffraction correction
does not fix that: diffraction is a uniform floor at a given f-number and only shifts every cell
by the same amount. The swings come from:

- Distance scales with the square of the focus distance. At 500 mm f/7.1, 20 m, one pixel of
  excess blur sigma is about 0.19 m; at 40 m about 0.8 m. Per-cell scatter of 0.5-1 px (noise,
  plumage texture) is already metres.
- `to_mm` uses sqrt(sigma^2 - floor^2), which amplifies small sigma differences near the floor,
  where sharp cells sit.
- Front/back ambiguity: blur size does not tell the side of focus.
- No uncertainty per cell; one distance per cell is shown.
- Input is the in-camera JPEG grey, so sharpening and noise reduction vary with texture.

## Idea to explore (user, 2026-10-07)

Use the map as an input to a masking algorithm that separates the subject from foliage and
background, rather than as a distance readout. A relative blur map (sharper vs softer than the
subject's own blur) may be enough for that, without converting to millimetres.

## If it is rebuilt

- Per-edge blur fits with their own sd (the Edge Spread machinery, on RAW).
- Cells within error of the floor read "in depth of field", not a distance.
- Distances shown as bands or with their range.
- Diffraction (Airy sigma 0.42 lambda N / pitch) folded into the floor as part of the planned
  diffraction-and-noise work.
