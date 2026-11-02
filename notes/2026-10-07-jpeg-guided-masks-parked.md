# JPEG-guided RAW masks (parked), 2026-10-07

> **Historical, not a current plan (2026-11-03).** The CR3 score now uses the RAW Box at every noise level and the
> owner is not pursuing JPEG-guided masks. The specific mask experiment was not independently disproved; the old
> 854-frame validation set is retired. See [current status](../docs/STATUS.md).

Parked by the user: "let's keep the jpeg guided masks for later, maybe they can be adapted by integrating JPEG conversion into crxfast."

## Idea

Detection in the JPEG, measurement in the RAW. The camera JPEG is denoised and finds edges reliably even at high noise; the RAW gives the true edge width without in-camera sharpening or noise reduction. The C++ library already returns the JPEG edge points (top 10 % gradient points per tile) that the Library View draws.

- Edge mask: take the JPEG edge points and their gradient direction, sample RAW luminance profiles across each edge, average many profiles along the same edge (noise falls with the square root of the count), fit the erf / line model of the Edge Width spike (e2), gate on measured noise.
- Texture mask: run the spectral readings (v1 family) only on the tiles the JPEG marks as detailed, not on flat sky or bokeh.
- Content class: the JPEG maps also tell edge, texture, thin line and flat apart, which a regime vote can use.

## Expected gains

- Removes the noise-versus-edge confusion of RAW-side edge detection at high noise.
- More signal per edge through profile averaging.
- v1 stops paying for flat regions in the AF box.
- Thin lines on flat backgrounds (where v1 reads 30 of 77 flat-background tiles right and the edge readings 65 to 77) get RAW widths without RAW-side detection.

## Risks and conditions

- Alignment: JPEG and RAW align when the in-camera corrections (distortion and similar lens corrections) are off; with them on, edges shift by several pixels near the borders, so a per-box local alignment is needed. Read the correction state from the maker notes.
- Selection bias: the JPEG picks edges that look sharpest in the JPEG; fine for ranking, not for absolute widths.

## Possible route

Integrate a JPEG conversion (or the edge and texture maps directly) into crxfast, so the masks come from our own development of the RAW, with known geometry, instead of the camera JPEG.

## Before starting

Have eagle design the measurement (alignment, profile averaging, noise gate, masked v1), then a sparrow spike on the 854 set, the round-2 tiles and the round-4 picks, with burst bootstrap CIs and paired differences against v1 and Fusion.
