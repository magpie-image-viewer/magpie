# Validator's blind second rating: pre-declaration (written before any panel was viewed)

Written 2026-09-24 by the validator of FIELD-PARK1-BOX.md, before opening any S1/S3 sheet, before reading
`box/eye/labels_S*.csv`, and without reading the `fate` column of `box/eye/key_S3.csv`.
What I already know: the report's aggregate shares (S3: perch 33 %, near_clutter 20 %, trail 11 % ...;
S1: eye 45 %, head 25 %, body 17 %, beside 10 %). I don't know any per-panel label.

## Sample (seeded, fixed now)

Seed: `numpy.random.default_rng(5150924)`.

1. **S3 (takeoff first-loss frames):** the 58 rows of `box/eye/key_S3.csv`, sorted by `pid`; draw 29 without
   replacement (`rng.choice(58, 29, replace=False)`). Half of the census, above the required 20.
2. **S1 (perched square boxes):** the 40 rows of `box/eye/key_S1.csv` with `kind == 'head'`, sorted by `pid`; draw 16
   without replacement with the same generator, after the S3 draw.

`val_sample.py` does the draw and writes `sample_S3.csv`, `sample_S1.csv` (pid, sheet, slot only).

## Stimulus

The analyst's own panels, cut out of `box/eye/S1_NN.jpg` / `S3_NN.jpg` by position (key order; S1: 2 columns,
8 per sheet, 724 x 364 px; S3: 1 column, 4 per sheet, 1208 x 404 px) and enlarged 2x for viewing
(`val_cut.py` -> `panels/`). Same stimulus as the analyst, so disagreement is rater disagreement.
If a panel is ambiguous I may add a larger view from the raw; any such case is flagged `extra=1` and reported.

## Labels (the analyst's category sets from `box/eye/PLAN.md`)

- **S3, first-loss frame:** `perch` (box on the spot / perch where the bird sat), `near_clutter` (leaf/twig/grass next
  to the perch), `trail` (box just behind the flying bird, bird partly in or touching the box), `other_bird`,
  `background`, `unclear`. Plus the +3 frame: same set + `on_bird` + `nobox`.
  Operational boundaries I fix now: `perch` = box centre within about one t0-1 box size of the t0-1 box and on the
  perch / the bird's former spot; `near_clutter` = box moved off the perch spot onto vegetation or ground texture that
  the bird isn't touching; `trail` = the bird is inside or touching the box, or within about half a box of it in the
  direction of flight; `background` = far/out-of-focus area or sky, not next to the perch.
- **S1, square box:** `eye`, `head`, `body`, `feet_perch`, `off_object`, `other_bird`, `unclear`.

## Analysis (fixed now)

- Percent agreement with the analyst, Cohen's kappa (with a bootstrap CI over panels), confusion matrix.
- S3 also collapsed to {perch, clutter-like (near_clutter + background), trail, other}.
- S1 also collapsed to {eye-or-head, not}.
- The labels files are written (`labels_S3_val.csv`, `labels_S1_val.csv`) and hashed before the analyst's labels
  are opened (`val_agree.py` refuses to run if my label files are missing).

## Addendum written during rating (after the first 6 S3 panels, before any analyst label was opened)

The perch / trail boundary needed a tie-break that the rule above didn't give. Applied to all 29 S3 panels:
- `trail` needs the box to have moved from the t0-1 spot in the flight direction (image coordinates, allowing for
  panning) by >= ~0.3 box sizes AND the bird inside, touching, or within ~0.5 box of the box edge;
- a box that stayed within ~0.3 box of the t0-1 spot (or sits on the perch structure) is `perch`, even when the
  bird's tail still touches it.
- Each label carries `alt` (the second-best class) and `conf` (sure / borderline). Lenient agreement counts a match
  of the analyst's label with either my label or my `alt`.
One panel (LBVE) used an extra raw view (`val_extra.py`, 4000 px crop); flagged `extra=1`.

## Addendum 2 (written before viewing any stage-1 sheet): blind re-rating of `box_on_bird`

The report's open issue 2: every takeoff number rests on the stage-1 main rater's `box_on_bird`, calibrated on 25
frames in 3 bursts. Sample: the 85-takeoff fate sample sorted by blind `id`, `numpy.random.default_rng(5150925)`,
draw 8 takeoffs; rate every frame t0 ... t0+14 that exists, from the stage-1 per-frame sheets
(`park_blind/frames/<ID>_f*.jpg`, read only; nothing is written there) and, if needed, the sequence sheet.
Call per frame: yes (the red box overlaps any part of the bird), no, none (no red box), unclear -- the stage-1 rule.
I know t0 (needed to pick frames) but have not seen any per-frame call. Labels -> `bob_val.csv`, hashed before
comparison. Agreement: per frame (yes vs no/none), kappa, and per-takeoff share difference.
