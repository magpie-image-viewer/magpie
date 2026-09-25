# Illustrative crop strips: selection rule (written 2026-09-24, before any strip was generated or viewed)

Seed 20260926 (numpy default_rng), one draw per class in the order below, from bursts in `box/bursts_box.csv` /
`box/fate_takeoffs.csv` with the eye classes of `box/eye/labels_S3.csv`. Illustrations only: no number in the report
rests on them.

| Strip | Class | Eligible | Frames shown |
|---|---|---|---|
| A | perched, square box moving over the bird + head<->body flicker | no-takeoff bursts, >= 20 frames, pooled flips >= 3/s | 12 consecutive frames starting at a random j |
| B | takeoff, box left on the perch | fate sample, fly, S3 class `perch` | t0-2 .. t0+9 |
| C | takeoff, box goes to clutter next to the perch | fate sample, S3 class `near_clutter` | t0-2 .. t0+9 |
| D | takeoff, box follows the bird | fate sample, hop, `followed` | t0-2 .. t0+9 |
| E | no subject box (orange in-focus points) | no-takeoff or pre-t0 bursts with >= 3 multi frames | 12 frames centred on the first multi frame |
| F | the WAT-off jay B190 (guide check b), fixed, not drawn | B190 | all 13 frames (R52_1170-1182) |

Panel per frame: top = wide crop, fixed for the strip (centred on the reference box: t0-1 for takeoffs, the first
frame otherwise; side max(1500, 5 x box), scaled to 320 px); bottom = 1:1 crop 320 px around the frame's own box (or
the in-focus points). Red = subject box, orange = in-focus points of a no-subject frame, yellow dashed = reference box.
Label: file, frame relative to t0 (or j), rater box_on_bird (Y/N/-) where rated.
