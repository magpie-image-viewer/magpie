# Straight-line motion test: owner tags vs detectors

magpie, 2026-10-25. Owner graded 22 of eagle's 27 card3 picks (`notes/eagle/2026-10-24-card3-straight-lines.md`) in a
scratch viewer and gave smear directions in chat for 10 frames (5 across the lines, 5 along). Grades in
`magpie-data/card3-grading/ratings.csv`, scorer `magpie-data/card3-grading/score.py`. Owner tags = human; L_exp
(camera motion from registration between burst frames) = agent estimate.

| detector | hit (of 10 owner-smeared) | flags on owner-unsmeared or ungraded |
|---|---|---|
| box smear rule | 2 | 3 |
| Blur Meter >= 30 px | 6 | 6 |
| Blur Meter >= 40 px | 4 | 3 (1 owner-sharp: 2790, railing bars; 2 ungraded) |
| L_exp >= 10 px (burst registration, agent) | 9 | 2 |

- Across-line smear of 33-43 px (1/350 and 1/1000 whips) is graded Slight by the owner and missed by the Blur Meter at
  40 px on 4 of 5 frames (39, 2, no reading, 30 at the exposure cap).
- Along-line smear: 1/45 frames with L_exp 225-235 px graded Soft, 116 px Slight; consistent with eagle's card2 Soft
  edge of about 60-70 px blur_px, on a different length scale (registration vs Blur Meter).
- L_exp tracks the owner best, but it reads other frames of the burst: one-shot rule, advisory only. It is a usable
  agent label to build and check a one-frame smear length on static scenes.
