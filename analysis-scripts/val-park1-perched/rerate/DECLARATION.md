# Validator's blind re-rating: declaration (written before drawing the sample and before opening any rater file)

Written 2026-09-25 ~00:33 EEST. At this point the validator has read FIELD-PARK1-PERCHED.md (aggregate
numbers only) and the headers of key_images.csv / key_bursts.csv / key_passB.csv. No rater CSV
(perched_ratings_Q*, passB_ratings_Q*) has been opened, and no per-image rater call has been seen.

## Sample rule (seed 31415926, numpy default_rng)

- Stratum N: 10 images drawn without replacement from the 29 pass-A images with box_state = none
  (key_images.csv).
- Stratum S: 22 images drawn without replacement from the 591 pass-A images with box_state in {head, body}.
- Stratum P: 6 pass-B rescue images drawn without replacement from the 31 kind = rescue rows of
  key_passB.csv (box-off by the A2 definition), rated on the pass-B crop.
- Draw order: rng = default_rng(31415926); N = rng.choice(29 sorted (id,image) rows, 10, replace=False);
  S = rng.choice(591 sorted rows, 22, replace=False); P = rng.choice(31 sorted rescue rows, 6, replace=False);
  presentation order = rng.permutation(38). Rows sorted by (id, image) before drawing.
- Total 38 images (32 pass A, of which 10 none; 6 pass-B rescues).

## Procedure

- Copies of the 38 crops go to val-perched/rerate/blind/ as r01.jpg ... r38.jpg in presentation order,
  plus the burst's wide sheet as r01_wide.jpg etc. The mapping r?? -> (id, image, stratum) goes to
  rerate/map.csv, which I will not open until my ratings are written.
  (The label burned into each crop shows the burst ID and image number; that does not tell box state.)
- For each item I view the wide sheet first (target ring) and then the crop, and write
  rating (sharp/soft/cant_judge), blur, clutter_sharp, reason, as in RATING-INSTRUCTIONS.md, to
  rerate/my_ratings.csv, before opening map.csv or any rater file.
- I do not look through all five crops of each burst (the raters did); limitation: my absolute
  criterion lacks the within-burst reference.
- Analysis: agreement (sharp/soft/cant_judge and sharp vs soft among both-judged) with the list
  rater (calibration bursts: majority of the four; pass-B: the pass-B rater), Cohen kappa, and
  sharp share per stratum mine vs theirs.
