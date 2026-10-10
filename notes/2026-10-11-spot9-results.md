# Spot 9: RAW rescue of JPEG-noedge face frames, results (2026-10-11)

Human labels: the user's own blind grades of 24 frames of the 2026-10-10 indoor event card (Eye AF on people,
ISO 3200-25600, all JPEG-noedge). Tooling: `analysis-scripts/rawnoise/spot9/` (raterkit). Rescue model: F1 without
fa_tile75 (fa_p, lum_r2post, lum_z2_log10, x_E + noise term), fitted on 785 ISO >= 1600 rows of the 854 set.

- Grades: 24 graded; 19 of 24 were sharp or mid. Rescue items 20, controls (RAW state none) 4.
- Rescue-sharp (p >= 0.78), n 7: sharp or mid 7/7; sharp alone 4/7.
- Rescue-sharp or likely (p >= 0.31), n 11: sharp or mid 0.818 [0.545, 1.000].
- Rescue-soft or unsure, n 9: 7 of 9 graded sharp or mid (missed by the rescue).
- AUC of the rescue p vs sharp: 0.615 [0.333, 0.879]; inside eagle's gate (Ln >= 0.47, se <= 0.35), n 12: 0.812.
- Controls: 3 of 4 graded mid.

Reading: the No-Edge Rule is too pessimistic on these frames (most are mid or sharp), but the rescue p does not rank
them. The user: "we're gonna need an AF zone expansion logic for these. I am failing to see sharpness same as the
library, but most of the time there's an edge very close to the AF zone that we can reach for a sharpness
interrogation." Next: an AF Zone Expansion design (eagle), then a spike on these and the round-7 noedge labels.
