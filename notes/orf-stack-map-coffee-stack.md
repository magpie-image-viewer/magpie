# Stack Map on the ORF coffee stack

Written with the ORF work (branch `orf-support`). Olympus E-M5 II, OLYMPUS M.60mm F2.8 Macro at f/5.6, manual focus,
30 frames, 9 focus tags (185 to 225 mm in steps of 5 mm; 2 to 4 frames per tag), developed with rawpy to 4608 x 3456.
The 30 frames are one burst. The raws were read only, from a folder of symbolic links.

## Method

`field/stackmap.py`, display and analysis only, no stored number changes.

- Shot: consecutive frames within 0.5 mm of the same focus tag. Depth index: the shot's rank by object distance.
- Object distance: from `optics.magnification` (lens-spec table for the macro lens, so focus breathing is in it).
- Coverage of a step: mean depth of field of the two shots divided by the object-distance step. At 1 or more the
  sharp zones touch; below 1 there is a gap of step minus depth of field.
- Image evidence: the whole-frame focus map (`focusmap.compute`, chunk 288 px, which is 512 px scaled by
  4608 / 8192) of every frame; per shot the highest p of its frames; per chunk the shot with the highest p (depth
  index, when it reaches p 0.5). Overlap of neighbouring shots: share of the smaller shot's sharp chunks that the
  other shot has sharp too.

## Numbers

Optics (E-M5 II, CoC 0.01498 mm, pitch 3.75 um), per shot: tag, object distance, m, depth of field
- 185 and 190 mm: 95.0 mm, m 1.00 (both clamped at the 1:1 minimum distance, so the same object distance), 0.335 mm
- 195: 112.6 mm, 0.73, 0.54 mm
- 200: 121.6 mm, 0.65, 0.66 mm
- 205: 129.3 mm, 0.59, 0.78 mm
- 210: 136.3 mm, 0.54, 0.89 mm
- 215: 142.9 mm, 0.50, 0.99 mm
- 220: 149.3 mm, 0.47, 1.10 mm
- 225: 155.4 mm, 0.45, 1.21 mm

Focus shift per shot (object distance): 0 (the two clamped shots), 17.6, 9.0, 7.7, 7.0, 6.6, 6.3, 6.1 mm. Line fit:
8.0 mm per depth index, mean depth of field 0.76 mm, coverage ratio 0.095. Every step has a gap of 5 to 17 mm
(coverage 0.02 to 0.19). The 17.6 mm step is the model's jump out of the clamp; the true step near 1:1 is not
known (the spec table has no data between the minimum distance and 5 times it beyond the blend).

Image evidence:
- Sharp chunks (p >= 0.5) per shot, 192 chunks: 1, 0, 6, 5, 3, 4, 2, 4, 1. Sharp anywhere in the stack: 11.5 % of the
  chunks. The optics predict 9.5 % (coverage ratio), so the two agree on the total.
- Neighbouring shots share sharp chunks in 0.0 to 0.67 of the cases (mean 0.23 over six pairs). Overlap is not
  zero although the optics predict none, which is within the noise of one or two chunks per shot.
- The depth-index map of the frame is coherent: the outer parts of the subject sit at depth 2 to 3, the ring in the
  middle at 5 to 8, one chunk at 0. It is not random noise; the shots do sample different depths.

Reading: the stack is a coarse survey, not a gapless stack. Steps of 5 mm on the tag are 6 to 9 mm in object space
against a depth of field under 1.2 mm. Both the optics and the images say about a tenth of the depth is sharp.

## Limits and what is unverified

- The magnification is a spec-sheet estimate (no maker-note tag). The first two shots are clamped. The absolute
  step values move with the table; the ratio of about 0.1 does not depend on it much, because a change in m
  changes step and depth of field alike.
- The focus tag of the E-M5 II is coarse (5 mm) and its reference point is not known.
- Frames of one shot differ a lot in p (for example 0739 and 0740, p max 0.86 and 0.16), so the best frame of the shot
  is used. That may favour chance sharpness and inflate overlap.
- Few chunks have qualifying 160 px tiles (the map counts 3 to 62 of 192). A 192 px chunk gives twice the evidence
  (about 60 chunks with p on the sharpest frames against 34) but the map is still sparse where the subject is small.
- No headless Chrome: the page overlay and hotkey tip were checked by a node syntax check and the API only.
- No AF ORF frame was available, so the AF box of an ORF is unchecked.
