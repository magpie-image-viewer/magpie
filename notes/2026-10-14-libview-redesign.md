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

## Open (parked by the user: "lets decide on the heatmaps later")

- The heatmap of each row. To be decided in an interactive playground page with mock data in the viewer's colours. Until
  then the overlay draws the outline only (display maps keep their existing libview layer).

## Implementation

- Job A (server): `GET /api/libview/rows`, branch `libview-rows-api`.
- Job B (page): after job A and the Registered compact-bars fix are merged.
