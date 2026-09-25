# Eye-check plan (written before any sheet was generated or viewed), 2026-09-24

Analyst: the box agent. Not blind to hypotheses; the sheets show only random panel IDs (no file, setting, time, lens).
Labels are written to `labels_S*.csv` before the key is joined to any setting or covariate.

Seed 20260925 for all draws (numpy default_rng).

## S1 — where the box sits on a perched bird
- Frames: single subject box, perched phase (no-takeoff bursts; takeoff bursts j < t0), WAT on, not degenerate.
- Draw: 40 head (square) boxes and 40 body boxes, at most one frame per burst per class, bursts drawn at random, then a
  random frame inside the burst.
- Panel: wide view (4 x box, min 1,200 px, full-res crop scaled to 360 px) + box region +25 % margin (360 px; 1:1 or
  reduced), box in red.
- Labels (head box): `eye` (box covers the eye), `head` (head/face, eye not inside or not visible), `body`
  (on the body, not the head), `feet_perch`, `off_object` (leaf/twig/grass/branch, no bird part), `other_bird`,
  `unclear`. (body box): `whole` (>= ~80 % of the bird inside), `part_body`, `part_head` (box mainly head/neck),
  `incl_perch` (bird plus a clearly larger area of perch/leaves), `off_object`, `other_bird`, `unclear`.

## S2 — perched box jumps (all of them)
- Frames: every jump (centre moved > 0.5 x (size_prev + size_cur) between 30-fps neighbours, both single boxes) in the
  perched phase: 82 jumps in 36 bursts.
- Panel: previous and jump frame, same crop (union of both boxes + margin, min 1,500 px, scaled to 330 px); previous
  box yellow, current red; plus the current box region (220 px).
- Labels: from-state `prev_on` (previous box on the bird: yes/no/unclear) and destination `same_bird` (the new box is
  on the same bird: re-framing head <-> body, larger/smaller box), `other_bird`, `object` (leaf, twig, branch, grass,
  post, bench), `background` (ground/sky/far), `camera` (the whole view moved: pan / re-framing, box stays on the bird),
  `unclear`.

## S3 — takeoffs: where the box is at the first frame the rater called "not on the bird"
- Frames: all takeoffs of the fate sample (takeoff = yes, t0 >= 1, af_on_bird_pre = yes) whose first-loss frame has a
  single box (fate 'perch' or 'moved' in bx_fate.py): 58 takeoffs.
- Panel: t0-1 and first-loss frame, same crop (centred between the two boxes, >= 2,500 px wide, scaled to 400 px),
  t0-1 box yellow on the second panel; plus the first-loss frame 3 frames later if it exists.
- Labels: `perch` (box on the spot / perch where the bird sat), `near_clutter` (leaf/twig/grass next to the perch),
  `trail` (box just behind the flying bird, bird partly in or touching the box), `other_bird`, `background`, `unclear`;
  and where it is 3 frames later: same set + `on_bird` (re-acquired) + `nobox`.

## S4 — no-subject (orange) frames: where the in-focus points are
- Frames: 40 random multi-point frames: 15 from no-takeoff bursts, 15 from takeoff bursts j <= t0+14 (pre + post), 10 from takeoff bursts j > t0+14;
  at most 2 per burst.
- Panel: frame region around the in-focus points' bounding box (mbox) and the last single box before it (dashed),
  >= 2,000 px, scaled to 400 px.
- Labels: `on_bird` (points on the bird), `near_clutter` (on vegetation/perch next to the bird), `background`,
  `bird_absent` (bird gone from view), `unclear`.

## Analysis of the labels
- Shares with Wilson 95 % CIs (binomial, burst clustering noted where one burst holds many rows).
- S2/S3 destination shares by TS (-2 vs +2 at A/D +2) only as an exploratory, labelled lead.
