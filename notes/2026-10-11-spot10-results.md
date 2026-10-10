# Spot 10: within-burst ranking at very high noise, results (2026-10-11)

Human labels: the user's own blind grades (Soft / Mid / Sharp) of 26 frames in 7 runs of consecutive frames from the
2026-10-10 indoor event card (Eye/Face AF), ISO 16000-25600, JPEG noise sigma >= 6. Tooling `analysis-scripts/rawnoise/spot10/`
(raterkit). The user noted the detail was "REALLY hard to find" at this noise: treat the grades as uncertain.

- Grades: soft 0, mid 12, sharp 14 (1 skipped, 4 unanswered).
- Current levels vs grades: every frame the viewer called soft (4) the user graded mid or sharp; noedge 7 -> mid 6, sharp 1;
  frames above sigma 7 (16) -> mid 7, sharp 9. At this noise the levels are too pessimistic.
- Within-run ranking (4 runs with graded variation; wide CIs): top-1 agreement x_E 4/4, lum_r2post / RAW-only / library p
  3/4 (chance 0.56); mean Spearman x_E +0.31, the others about 0.
- Pooled AUC sharp vs rest (n 26): library p 0.738, RAW-only 0.673, Fusion 0.654, lum_r2post 0.649, x_E 0.595; all CIs wide.

Reading: at ISO 20000+ the user rarely sees a soft frame where the viewer says soft or no edge; the Noise Ceiling's
"beyond calibrated noise" / "extrapolated" labels are justified, and within-burst ranking (x_E best here, n tiny) is the
honest use of the readings at this noise.
