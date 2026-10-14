# Library View redesign: decisions (2026-10-14)

Settled with the user in a grilling session. The "Library numbers" section of the AF panel (`libSect` in `viewer/index.html`)
is removed and merged into Library View.

User's words: "library numbers can be removed outright and merged into library view. Secondly I want each algo to be
displayed in the library view, along with its score and the weight of their scores. I want each of their names seen on the
screen, and I want a toggleable visual representation of the area that they're evaluating, and where they're detecting."

## Decisions

1. Entry: a separate mode on `v`, as today. The normal view keeps its AF panel, without the Library numbers section.
2. Layout: image on the left, a fixed algorithm panel on the right.
3. Rows, each with the algorithm's two-word name:
   - score terms: AF box edges, RAW Detail, Edge Width, RAW noise, Green Detail, Band Ladder;
   - rules: Noise Ceiling, No-Edge Rule;
   - display maps: Band Detail, Texture, Alias, Defocus, Noise map.
4. Score-term rows: name plus a signed bar of the logit contribution, with the number at the end. Sorted by the effective
   weight at the frame's noise. Hover explains the weight (base, noise slope, user factor).
5. Rule rows: a status badge ("within range" / "FIRED: reason").
6. Display-map rows: a greyed bar of the map's own value, marked display only.
7. Green Detail and Band Ladder without a burst term (unregistered, burst too small): the row is greyed, the reason on hover.
8. Overlay: one row at a time. It draws the outline of the area the algorithm evaluates plus a heatmap of where it detects,
   and dims the image outside. The selection sticks to the algorithm when the weight order changes between frames.
9. Keys: Up/Down move the selected row (the overlay follows), Left/Right change frames, Esc removes the overlay.
10. Zoom: starts at full frame and keeps the normal mode's zoom behaviour; `Z` uses the selected row's area as its target.
11. Status (detector, motion blur, model): a small footer line, detail on hover.
12. Blind mode: rows and overlays work; bars, values, p and the level are hidden.

## Heatmaps (chosen by the user, 2026-10-14)

User: "All these views should be from sharplib with accurate measurement representations." Every map comes from a sharplib
export that shares its kernel with the scored function (scalars stay bit-identical). Maps are diagnostics: tips and footers
say "diagnostic map, not the score" where the map differs from the scored value.

- AF box edges: tile grid (the exact tiles behind es_q75). A typical AF box holds one edge tile, so this is informative on large boxes only.
- RAW Detail: smooth heat (per-tile Parseval sums, about 5e-7 relative to the scored sums; up to 28 ms per frame, on demand).
- Edge Width: edge dots coloured by block width (core edge pixels plus 16x16 plane blocks).
- RAW Noise: flat patches, outline only.
- Green Detail: signed gain/loss tiles against the burst reference.
- Band Ladder: outline only.
- Rules and display-map rows: unchanged.

Exports: `sharp_raw_box_heat_*` (heatbox), `sharp_raw_mosaic_heat_edge`, `sharp_raw_mosaic_heat_green`. Python wrappers:
`field/heatlib_box.py`, `field/heatlib_eg.py` (heat is unavailable when the export is missing; no fallback).

Open: the endpoint `GET /api/libview/heat` and the page painting. Extreme-ISO bursts (12800, 25600, 51200, 3 scenes each)
come later for the Band Ladder and NN high-noise test.

## Implementation

- Job A (server): `GET /api/libview/rows`, branch `libview-rows-api`.
- Job B (page): after job A and the Registered compact-bars fix are merged.
