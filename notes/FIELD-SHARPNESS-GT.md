# Field sharpness ground truth: the old af_field measure against blind agent ratings, and a stage-2 REF audit

> Correction (2026-09-25): every blind rater in this report (stage 1, stage 2, perched) is a Claude agent. Earlier versions called their ratings "human"; they are agent ratings, not human ground truth. The only human ratings are the user's own (the anchor set in `SHARPNESS-V2.md` and the viewer ratings in `field/_viewer/ratings_user.csv`).

Date: 2026-09-25. Data: park1 (Canon R5 II, electronic shutter, WAT on; HighISONoiseReduction Off, Fine Detail, Sharpness 4).

This report checks the old `af_field` edge-steepness sharpness measure (`es`, `es_rel` and the frame verdict) against the blind agent head-sharpness ratings (the raters were Claude agents, not people) of park1. It also audits how the stage-2 REF images were chosen, and prepares a blind re-rating set for them, which has not been launched.

The user approved on 2026-09-25 that the analyst opens the park1 blind keys. The keys were read in place only. No key and no blind-ID-to-burst map was copied into the repo or into any rater folder. Nothing was written into `park_blind/`, `park_blind/stage2/` or `park_blind2/`.

Every keyed intermediate lives in `$MAGPIE_RAWS/park1-work/sharp_audit/`. It is keyed by burst number `B` and real file name, and holds no blind IDs. This report contains only aggregate numbers.

## 1. Summary

1. **`es` separates rated-sharp from rated-soft heads well up to ISO 3200 and poorly above.**
   - At ISO ≤ 1600 and 1601–3200, overall AUC is 0.841 [0.752, 0.923] and 0.828 [0.749, 0.901].
   - At ISO 3201–6399 and ≥ 6400, it falls to 0.671 [0.536, 0.797] and 0.652 [0.571, 0.728].
   - The drop from ≤ 1600 to ≥ 6400 is −0.190 [−0.299, −0.069].
   - Within-burst ranking follows the same pattern: 0.810 and 0.920 at the low bands, 0.652 and 0.615 at the high bands (CIs down to 0.40–0.48).
   - The drop holds within near and far halves of focus distance and within bare-lens frames.
   - It is clearest in the perched data: ≤ 3200 0.89–0.91, > 3200 0.61–0.66.
2. **`es_rel` is worse than raw `es` overall:** 0.670 [0.617, 0.722] against 0.752 [0.701, 0.800]. At ISO ≥ 3200 it is close to chance (0.585–0.586).
3. **The verdict `sharp` is almost always given.**
   - Sensitivity is 0.936 [0.913, 0.957] and specificity 0.300 [0.232, 0.370] (balanced accuracy 0.618).
   - At ISO > 3200 specificity is 0.15: about 85 % of the heads that raters call soft still get the verdict `sharp`.
4. **Rater ceiling.** A single agent rater, scored against the other raters' majority, reaches a balanced accuracy of 0.77 (stage 2) to 0.80 (perched).
   - `es` at ISO ≤ 3200 is at or above that level.
   - At ISO > 3200 it is well below it.
5. **Stage-2 REF audit.**
   - 57 of 87 REFs were the `max es_rel` fallback. 28 of those 57 crops missed the head, against 0 of the 30 REFs that came from a stage-1 1:1 sharp call (Fisher p 3.8e-7).
   - Only 28 of the 57 fallback REFs got any sharp call.
   - The share of REFs not verified sharp differs by arm: TS +2 13/24 (0.54), TS −2 14/45 (0.31); Fisher p 0.075. This is a lead.
   - Bursts with an unverified REF have fewer ordinary frames rated sharp: 0.386 against 0.666, diff −0.280 [−0.433, −0.121], stratified permutation p < 0.001. This is selection by burst quality, not a demonstrated anchoring effect.
6. **Re-rating set built, not launched.** `park_blind3/` holds 57 fallback REFs and 20 sharp controls: 1:1 crops of 1024 px (1.069 MP), re-centred on the best head estimate, with a context image and instructions. All blinding checks pass.
7. **Snapshot of the in-progress v2 candidates (a lead only).** None of the candidates in `analysis-scripts/sharp2/cands.py` at 04:16 beats `es` on these labels at any ISO band. `analysis-scripts/fieldlib/sharp2.py` did not exist when this report was written; the harness is ready for it (section 7).

## 2. Data and join

### 2.1 Rating sources

| Source | What was rated | Rows |
|---|---|---|
| S2f | stage-2 ordinary 1:1 images (raters S1–S4), crops placed at the stage-1 marked head cells, frames t0−2 … t0+14 | 710 |
| S2r | stage-2 REF images (anchored: the rater was told it is the best pre-takeoff frame); never used as a label | 105 |
| PA | perched pass A (Q1–Q4), 1024 px crop at the AF box | 710 |
| PBc | perched pass B controls (same frame as a pass-A image) | 31 |
| PBr | perched pass B rescues (crop moved off the AF box toward the head) | 31 |
| V | perched validator's blind re-rating (38 images) | 38 |

The join (`sharp_audit/join.py`, output in `join.txt`) uses these inputs:
- the frozen rating copies in `park1-blindkey/*_final/`;
- the keys `blind_key_frames.csv`, `stage2_key.csv`, `perched/key_images.csv`, `perched/key_passB.csv` and `perched/key_bursts.csv`;
- the stage-1 main-rater frame rows (`park/phaseB/common.py stage1()`);
- the stage-2 crop geometry, recomputed by `park/phaseB/posthoc.py geometry()` with the same code as `stage2.py`.

Every rating row found a keyed frame:
- stage 2: 815/815 rows, 673 frames, 87 bursts;
- perched: 810/810 rows, 620 frames, 124 bursts;
- total: 1,625 rows, 1,394 judged (sharp or soft), 1,293 frames, 211 bursts.

`af_field` values come from `field/park1/frames.csv` (7,389 rows; file names are unique across `100EOSR5`/`101EOSR5`).

### 2.2 Instrument-assisted raters

The rater session transcripts were scanned (`sharp_audit/rater_tools.py`, `rater_tools2.py`; IDs masked in the outputs). Some raters had computed a sharpness number on the images they rated:
- **Q3:** `sh.py` on 22 of 36 pass-A bursts and 6 pass-B bursts. All Q3 rows are excluded, 206 rows.
- **S4:** `sh.py` lapstd/gradp99 and `sh2.py` p995grad/contrast, an es-like measure, at orders 11, 12, 13, 14, 15, 18 and 20.
- **S2:** order 26, in a second session.

Together these are 92 stage-2 rows and 206 perched rows. Such rows would bias the AUC of a gradient measure upward, so they are excluded from the main label set. The `withinstr` set keeps them, as a sensitivity check.

### 2.3 Where the measure looks

`es` is measured on the AF box, not necessarily on the head. The main set therefore keeps only ratings whose head lies at the measured box:
- **PA, PBc and V (pass-A strata):** frames with a head or body subject box.
- **S2f:** frames where the stage-1 main rater said `box_on_bird = yes` AND the marked head target lies inside the AF box grown by the `sharp.region` ring margin, min(0.5 × larger side, 400) px. 593 of 710 rows pass.
- **Rescues (PBr, V-P) and frames without a box** are never in the main set.

### 2.4 Label sets

For each frame, share = sharp / (sharp + soft) over the set's ratings. The label is sharp if the share is > 0.5, soft if < 0.5, and a tie at 0.5; ties are dropped.

| Set | Rows used | Judged frames with finite es (bursts) | sharp / soft / tie |
|---|---|---|---|
| main | S2f, PA, PBc, V; no instrument rows; head at box | 794 (171) | 565 / 220 / 9 |
| withinstr | main with the instrument rows | 985 (197) | 694 / 276 / 15 |
| all | every source except S2r; any head position | 1,103 (203) | 742 / 344 / 17 |

The main set covers 407 perched, 110 pre-t0 and 277 post-t0 frames. By frame ISO band:

| ISO band | Frames | Bursts | Sharp share |
|---|---|---|---|
| ≤ 1600 | 167 | 34 | 0.726 |
| 1601–3200 | 240 | 53 | 0.769 |
| 3201–6399 | 122 | 32 | 0.730 |
| ≥ 6400 | 265 | 63 | 0.667 |

The `es` floor was 60 for 787 of the main-set frames. The verdicts were sharp 692, soft 78, bg 14 and motion 10.

## 3. How well es and es_rel rank rated sharpness

Method (`analysis-scripts/sharp2/field_ratings_eval.py`):
- AUC = Mann–Whitney probability that a rated-sharp frame scores above a rated-soft one; ties count 0.5.
- 95 % CIs come from 2,000 cluster-bootstrap resamples over bursts (1-s-gap bursts of `park/an/load.py`), seed 20260925.
- The band difference is a paired bootstrap on the same resamples.
- Within-burst AUC pools all sharp-vs-soft pairs inside the same burst. It is banded by the burst's median ISO.

### 3.1 Main set

| Score | Overall AUC | ≤ 1600 | 1601–3200 | 3201–6399 | ≥ 6400 | ≥ 6400 − ≤ 1600 |
|---|---|---|---|---|---|---|
| es | **0.752 [0.701, 0.800]** | 0.841 [0.752, 0.923] | 0.828 [0.749, 0.901] | 0.671 [0.536, 0.797] | 0.652 [0.571, 0.728] | −0.190 [−0.299, −0.069] |
| es_rel | 0.670 [0.617, 0.722] | 0.768 [0.666, 0.888] | 0.763 [0.683, 0.849] | 0.586 [0.434, 0.734] | 0.585 [0.507, 0.666] | −0.184 [−0.328, −0.059] |
| box_es25 | 0.726 [0.669, 0.778] | 0.850 | 0.823 | 0.724 | 0.591 [0.490, 0.683] | −0.259 [−0.384, −0.133] |
| box_es40 | 0.752 [0.700, 0.800] | 0.853 | 0.836 | 0.708 | 0.633 [0.536, 0.719] | −0.220 [−0.341, −0.097] |
| box_es60 | 0.752 [0.701, 0.800] | 0.841 | 0.826 | 0.671 | 0.654 [0.573, 0.730] | −0.188 [−0.297, −0.067] |
| box_lapn | 0.667 [0.607, 0.723] | 0.761 | 0.696 | 0.620 | 0.632 | −0.129 [−0.263, +0.013] |

- Frames per band: 164, 238, 122 and 261.
- Bursts per band: 34, 53, 32 and 63.

Within-burst ranking AUC (main set):

| Score | All | ≤ 1600 | 1601–3200 | 3201–6399 | ≥ 6400 |
|---|---|---|---|---|---|
| es | 0.741 [0.665, 0.818] (607 pairs, 85 bursts) | 0.810 [0.699, 0.949] (16) | 0.920 [0.876, 0.974] (25) | 0.652 [0.403, 0.847] (18) | 0.615 [0.484, 0.759] (218 pairs, 26) |
| es_rel | 0.740 [0.663, 0.816] | 0.798 | 0.920 | 0.652 | 0.619 [0.488, 0.766] |

Within a burst, `es_rel` ranks exactly like `es`: it is `es` divided by a constant per `af_field` burst. The overall gap between the two comes from dividing out between-burst differences that the raters do see.

### 3.2 Sensitivity sets and strata

| Set / stratum | es overall | es ≤ 1600 | es ≥ 6400 | es_rel overall | es within-burst |
|---|---|---|---|---|---|
| main | 0.752 | 0.841 | 0.652 | 0.670 | 0.741 |
| withinstr | 0.736 [0.689, 0.781] | 0.780 | 0.680 | 0.676 | 0.737 |
| all | 0.707 [0.663, 0.753] | 0.763 | 0.628 | 0.646 | 0.713 |
| main, perched only | 0.805 [0.734, 0.864] | 0.888 | 0.660 | 0.692 | 0.786 |
| main, stage 2 only | 0.676 [0.603, 0.750] | 0.727 | 0.646 | 0.644 | 0.717 |

Main set, perched only:
- By band: 0.888, 0.910, 0.609 and 0.660; the ≥ 6400 − ≤ 1600 difference is −0.227 [−0.457, −0.044].
- Within burst: 0.946 (≤ 1600) and 0.970 (1601–3200), against 0.543 and 0.565 at the high bands.

Main set, stage 2 only:
- By band: 0.727, 0.669, 0.725 and 0.646; the difference is −0.081 [−0.275, +0.140].
- Stage 2 has few low-ISO bursts (9 at ≤ 1600).

The instrument-assisted rows do not inflate the result (withinstr 0.736 against main 0.752). Taking every head position (the all set) lowers the AUC, as expected when the rated head is not at the measured box.

ISO split crossed with other factors (main set; median focus distance 12.6 m):

| Stratum | ISO ≤ 3200 | ISO > 3200 |
|---|---|---|
| near (≤ 12.6 m) | 0.810 [0.719, 0.899] | 0.729 [0.653, 0.798] |
| far | 0.874 [0.811, 0.932] | 0.616 [0.503, 0.724] |
| bare lens | 0.825 [0.759, 0.884] | 0.682 [0.606, 0.753] |
| 1.4× extender | 0.864 (8 bursts) | 0.557 [0.337, 0.737] |
| perched | 0.898 [0.845, 0.948] | 0.642 [0.500, 0.763] |
| post-t0 | 0.724 [0.560, 0.878] | 0.665 [0.571, 0.749] |
| pre-t0 | 0.595 (19 bursts) | 0.651 |

The high-ISO loss is present at both distances and without the extender. In flight frames (pre-t0, post-t0), `es` is mediocre at every ISO: 0.60–0.72.

These strata are post hoc. ISO also goes with light, time of day and species, so "noise" is the likely mechanism but has not been isolated (section 5).

## 4. The af_field verdict as a sharp call (main set)

| Stratum | Frames | TP / FN / TN / FP | Sensitivity | Specificity | PPV | NPV | Balanced accuracy |
|---|---|---|---|---|---|---|---|
| all | 788 | 529 / 36 / 67 / 156 | 0.936 [0.913, 0.957] | 0.300 [0.232, 0.370] | 0.772 [0.722, 0.818] | 0.650 [0.544, 0.750] | 0.618 [0.583, 0.655] |
| ≤ 1600 | 164 | 113 / 6 / 18 / 27 | 0.950 | 0.400 [0.226, 0.650] | 0.807 | 0.750 | 0.675 |
| 1601–3200 | 240 | 173 / 10 / 31 / 26 | 0.945 | 0.544 [0.403, 0.690] | 0.869 | 0.756 | 0.745 |
| 3201–6399 | 122 | 81 / 8 / 5 / 28 | 0.910 | 0.152 [0.048, 0.259] | 0.743 | 0.385 | 0.531 |
| ≥ 6400 | 262 | 162 / 12 / 13 / 75 | 0.931 | 0.148 [0.078, 0.224] | 0.684 | 0.520 | 0.539 [0.504, 0.581] |

Other sets and subsets:
- **withinstr:** sensitivity 0.938, specificity 0.290.
- **all:** sensitivity 0.910, specificity 0.352.
- **Perched only, ≥ 6400:** specificity 0.074 [0.000, 0.182].

The verdict is `sharp` when `es_rel` ≥ 0.75. Because `es_rel` is relative to the burst's own 75th percentile, a burst that is soft throughout still gets mostly `sharp` verdicts. Of the soft-rated frames in bursts where more than two thirds of the rated frames are soft, 0.783 have the verdict `sharp` (`descriptives.txt` §4).

**For future reads, a `sharp` verdict above ISO 3200 carries almost no information.** A `soft` verdict is more informative, but still wrong half the time at high ISO (NPV 0.39–0.52).

## 5. Why es fails at high ISO (descriptive)

Median `es` and `es_rel` by label (main set, `descriptives.txt` §1):

| ISO band | es sharp | es soft | es_rel sharp | es_rel soft | Verdict sharp among soft |
|---|---|---|---|---|---|
| ≤ 1600 | 0.224 | 0.180 | 0.967 | 0.803 | 0.600 |
| 1601–3200 | 0.220 | 0.159 | 0.958 | 0.732 | 0.473 |
| 3201–6399 | 0.204 | 0.181 | 0.938 | 0.888 | 0.848 |
| ≥ 6400 | 0.194 | 0.179 | 0.948 | 0.908 | 0.862 |

- **Sharp heads:** `es` falls with ISO (0.224 to 0.194).
- **Soft heads:** `es` stays at 0.18. The gap shrinks from 0.04–0.06 to 0.015–0.023.
- **Mechanism (consistent, not isolated):** noise steepens the local-range-normalised gradient of blurred edges, and fine detail on sharp heads drowns in grain. Park1 is shot with high-ISO noise reduction off and Sharpness 4, which amplifies grain.

## 6. How good can any measure look against these labels

`descriptives.txt` §2 measures agreement among raters on shared images (main-quality rows, no instrument raters).

| Material | Pairs | Comparisons | Agreement | Cohen κ | One rater vs the others' majority (balanced accuracy) |
|---|---|---|---|---|---|
| stage 2 (S1–S4 calibration bursts) | 6 | 122 | 0.754 | 0.515 | 0.769 (sensitivity 0.784, specificity 0.755) |
| perched (Q1, Q2, Q4) | 3 | 89 | 0.865 | 0.528 | 0.802 (sensitivity 0.903, specificity 0.700) |

- **Balanced accuracy of a binary call equals its AUC,** so a single agent rater scores about 0.77–0.80 on this scale.
- **Low ISO:** `es` (0.83–0.84 overall, 0.89–0.91 perched) is at or above that level.
- **High ISO:** `es` (0.65–0.67) is clearly below it.
- **Main-set labels are mostly single-rater,** so the observed AUCs are attenuated by label noise. A perfect measure would not score 1.0 here.

## 7. Reusable harness, scorer and a snapshot of the v2 candidates

### 7.1 Harness

`analysis-scripts/sharp2/field_ratings_eval.py` reads only `sharp_audit/frames_rated.csv` (no keys). It takes:
- `--scores CSV` with `file[,dir]` and score columns;
- `--cols`, `--flip` (for columns where lower = sharper), `--set main|all|withinstr`;
- `--binary COL=VALUE`, `--by COL`, `--frames` (a subset table), `--boot` and `--seed`.

It prints five tables:
1. overall AUC;
2. AUC by ISO band, with the paired ≥ 6400 − ≤ 1600 difference;
3. within-burst AUC by band;
4. the binary call (sensitivity, specificity, PPV, NPV, balanced accuracy, all with CIs);
5. AUC split by any column.

### 7.2 Scorer

`analysis-scripts/sharp2/field_ratings_score.py` decodes each rated frame that has a measured box. It uses `af_bird.read_cr3` on `$MAGPIE_RAWS/park1/<dir>/<file>`, then the `field/sharp.py region(mbox)` grey crop through `field/tjdec.py`, the same path as `field_check.py`. On that crop it runs:
- `old` (`sharp.measures`);
- any `evalset.grid` candidate matched by `--cands`;
- `analysis-scripts/fieldlib/sharp2.py focus()`, if that file exists.

Sanity check: `old.box_es60` reproduces `frames.csv box_es60`. The median absolute difference is 0, the correlation 0.999, and 15 of 1,102 frames differ by more than 0.005 (max 0.047).

When `analysis-scripts/fieldlib/sharp2.py` appears, run:

```
cd <repo> && export PYTHONDONTWRITEBYTECODE=1
python3 analysis-scripts/sharp2/field_ratings_score.py --cands '^old$|^sharp2$' --out $MAGPIE_RAWS/park1-work/sharp_audit/scores_sharp2.csv
python3 analysis-scripts/sharp2/field_ratings_eval.py --scores $MAGPIE_RAWS/park1-work/sharp_audit/scores_sharp2.csv --cols es,sharp2.<key> [--flip sharp2.<key>] --set main
```

Use `--flip` if the key is a width, where lower = sharper. Repeat with `--set all` and `--set withinstr`.

### 7.3 Snapshot of the v2 candidates (a lead only)

These candidates are another analyst's work in progress. The snapshot is `cands.py` at 04:16; its sha256 is in `sharp_audit/scores_cands_sha.txt`. Width scores are flipped, so higher AUC is better.

| Score | Overall | ≤ 1600 | 1601–3200 | 3201–6399 | ≥ 6400 | Within-burst ≥ 6400 |
|---|---|---|---|---|---|---|
| es | 0.752 | 0.841 | 0.828 | 0.671 | 0.652 [0.571, 0.728] | 0.615 |
| scale_a.w | 0.747 [0.697, 0.792] | 0.815 | 0.815 | 0.670 | 0.660 [0.572, 0.741] | 0.546 |
| fitr_p1.0_r2.5_g4_q0.95.w | 0.691 [0.633, 0.748] | 0.744 | 0.737 | 0.707 | 0.569 [0.491, 0.658] | 0.523 |
| ratio_s1.5_g3.w | 0.672 [0.614, 0.729] | 0.782 | 0.752 | 0.636 | 0.538 [0.464, 0.615] | 0.491 |
| ratio_s2.0_g3.w | 0.656 [0.598, 0.713] | 0.767 | 0.720 | 0.644 | 0.518 [0.444, 0.594] | 0.495 |

- On the agent raters' labels, none of these candidates is better than `es` at high ISO. The ratio candidates are at chance at ≥ 6400.
- No paired test between candidates was run. The CIs overlap, so this is a lead only.
- It should be re-run on the final `analysis-scripts/fieldlib/sharp2.py`.

## 8. Stage-2 REF audit

REF rule (`park/an/stage2.py` lines 120–129):
- **Candidates:** frames max(0, t0−8) … t0−1 with a single AF box.
- **Choice:** the stage-1 main rater's latest frame called sharp at source `1to1`; if there is none, the candidate with the highest `es_rel`.
- **Crop:** 768 px around the stage-1 1:1 centre `BL.centres()`. That centre is the box centre for a head box, or a head position predicted from a nearby head box for a body box.

`sharp_audit/ref_audit.py` classifies each of the 87 bursts. A REF counts as **missing the head** when a stage-2 rater gave `cant_judge` with `not_in_crop`/`cut_off` on it, or when the rater-marked head target of the same or nearest ordinary frame lies outside the REF crop (`crops_geometry.csv`).

### 8.1 REF source × arm × ISO band (bursts)

| REF source | Arm | ≤ 1600 | 1601–3200 | 3201–6399 | ≥ 6400 | Total |
|---|---|---|---|---|---|---|
| max es_rel | TS +0 | 1 | 6 | 2 | 2 | 11 |
| max es_rel | TS +2 | 3 | 4 | 1 | 11 | 19 |
| max es_rel | TS −2 | 4 | 4 | 3 | 16 | 27 |
| stage-1 sharp 1to1 | TS +0 | 0 | 1 | 2 | 4 | 7 |
| stage-1 sharp 1to1 | TS +2 | 1 | 0 | 2 | 2 | 5 |
| stage-1 sharp 1to1 | TS −2 | 1 | 4 | 3 | 10 | 18 |
| **All** | | 10 | 19 | 13 | 45 | 87 |

- **Arms:** TS −2 45 bursts (39 at A/D +2, 6 at A/D +0), TS +2 24, TS +0 18.
- **Timing:** REF frames lie 1–8 frames before t0, median 2.
- **ISO does not predict the REF source:** es_rel REFs are 29/45 at ISO ≥ 6400 and 28/42 below; Fisher p 1.0.

### 8.2 What the REF frames were

| REF source | ISO band | n | Median ISO | Median es | Median es_rel | Verdict sharp |
|---|---|---|---|---|---|---|
| max es_rel | ≤ 1600 | 8 | 1600 | 0.217 | 1.031 | 1.00 |
| max es_rel | 1601–3200 | 14 | 3200 | 0.261 | 1.143 | 0.93 |
| max es_rel | 3201–6399 | 6 | 4000 | 0.246 | 1.135 | 1.00 |
| max es_rel | ≥ 6400 | 29 | 10000 | 0.217 | 1.055 | 1.00 |
| stage-1 sharp 1to1 | ≤ 1600 | 2 | 1600 | 0.198 | 0.846 | 0.50 |
| stage-1 sharp 1to1 | 1601–3200 | 5 | 2000 | 0.208 | 0.915 | 1.00 |
| stage-1 sharp 1to1 | 3201–6399 | 7 | 5000 | 0.196 | 0.875 | 0.86 |
| stage-1 sharp 1to1 | ≥ 6400 | 16 | 6400 | 0.193 | 0.925 | 0.94 |

- Each es_rel REF is by construction the top `es` frame of its window (median 8 candidates).
- The rater-chosen REFs have lower `es` and `es_rel` than the es_rel-chosen ones in every band.
- **So picking the highest `es` did not pick what the agent raters called sharp.** This fits section 3: within-burst AUC is 0.62–0.65 at high ISO, and 29 of the 57 es_rel REFs are at ISO ≥ 6400.

### 8.3 Did the REF hold the head, and was it judged sharp

| REF source | REF box | Head missed | Head in crop |
|---|---|---|---|
| max es_rel | body | 19 | 17 |
| max es_rel | head | 9 | 12 |
| stage-1 sharp 1to1 | body | 0 | 10 |
| stage-1 sharp 1to1 | head | 0 | 20 |

Head missed: es_rel REFs 28/57 against stage-1 REFs 0/30; Fisher p 3.8e-7. Stage-1 REFs are frames where a rater had already found and judged the head at 1:1, so their centre is right by selection.

Rater calls, per burst:

| REF source | Anchored call on the REF image | Unanchored call on the same frame as an ordinary image | Stage-1 main rater on that frame |
|---|---|---|---|
| max es_rel (57) | sharp 25, soft 4, tie 1, cant_judge only 27 | sharp 8, soft 6, cant_judge 5, not shown 38 | cant_judge (wide) 19, sharp (wide) 2, not rated 36 |
| stage-1 sharp 1to1 (30) | sharp 28, soft 2 | sharp 28, soft 2 | sharp (1to1) 30 |

- Of the 57 es_rel REFs, 28 got at least one sharp call (anchored or unanchored) and 8 at least one soft call. 20 got only `cant_judge`.
- In 28 of the 57 bursts, another frame of the same candidate window was rated sharp in stage 2 as an ordinary image. For those bursts a verified-sharp pre-takeoff frame existed but was not used.
- 19 es_rel REF frames had been seen by the stage-1 main rater in the wide view and called `cant_judge`.

### 8.4 Arm balance and the burst-quality link (post hoc)

A REF is **unverified** when it came from es_rel AND either missed the head or got no sharp call. This applies to 36 of 87 bursts.

| Arm | Unverified | Share |
|---|---|---|
| TS −2 | 14 / 45 | 0.311 |
| TS +0 | 9 / 18 | 0.500 |
| TS +2 | 13 / 24 | 0.542 |

Fisher tests, TS −2 against TS +2:
- unverified: p 0.075;
- es_rel source: 27/45 against 19/24, p 0.179;
- head missed: 10/45 against 10/24, p 0.103.

These imbalances are **leads**; none reaches 0.05.

`ref_anchor.py` uses the burst as the unit. It takes the share of a burst's ordinary stage-2 images rated sharp by non-instrument raters (74 bursts, median 5 images). The permutation shuffles labels within arm × ISO half.
- Unverified-REF bursts: 0.386 (27 bursts) against 0.666 (47): diff −0.280 [−0.433, −0.121], p < 0.001 (20,000 permutations).
- es_rel REF bursts against stage-1 REF bursts: 0.469 against 0.721, diff −0.252 [−0.389, −0.110], p 0.002.
- By arm: TS −2 0.287 against 0.674, TS +2 0.414 against 0.643.

The direction is the opposite of leniency: a soft or missing REF did not make raters call more frames sharp. The REF source marks burst quality. A stage-1 rater found a sharp pre-takeoff head at 1:1 in exactly the bursts that are sharper overall. Whether the REF also anchored individual calls cannot be separated from this selection with the present data; the re-rating set is built to answer the REF part.

## 9. Blind re-rating set (prepared, not launched)

**Superseded in part by the rebuild in section 13:** the set now has 97 items, with 20 soft controls added, new IDs and a new key. The recipe below still applies.

Build: `sharp_audit/rerate_build.py` (output in `rerate_build.txt`). Check: `sharp_audit/rerate_check.py` (output in `rerate_check.txt`, ALL CHECKS PASS).

Folder: `$MAGPIE_RAWS/park1-work/park_blind3/`. It holds 154 JPEGs, `INSTRUCTIONS.md` and `ASSIGNMENT.csv`. Key: `$MAGPIE_RAWS/park1-blindkey/ref_rerate_key.csv`.

### 9.1 Items (77)

- **57 `max es_rel` REF frames.**
- **20 controls.** These are frames that stage-2 raters called sharp as ordinary images, unanimously and without instrument use. They are at t0−2 … t0+2, are not among the 57, and come one per burst. They were drawn with the public seed 20260925 to an ISO quota matching the 57: ≤ 1600 3, 1601–3200 5, 3201–6399 2, ≥ 6400 10.

### 9.2 Rated image

- True 1:1, 1024 × 1024 px plus a 20 px ID strip, which is 1.069 MP. That is below the ~1.15 MP limit at which agent image viewers downscale. There is no 1,400 px cap and no downscaling.
- No AF box is drawn.

### 9.3 Centre = best head estimate of that frame

| Rule | ref_esrel | control |
|---|---|---|
| stage2_target: the rater-marked head target of this very frame (its stage-2 crop) | 19 | 20 |
| nearest_target: the target of the nearest marked frame within 5 frames, shifted by the AF-box displacement | 27 | 0 |
| predicted_head: the old REF centre (no marked frame within 5) | 11 | 0 |
| stage1_zones: stage-1 head cells of this frame | 0 | 0 |

- The new centre is a median 322 px (IQR 127–431) from the old REF centre.
- The 1024 px side gives 512 px of margin, against 384 px for the old 768 px REF.
- For the 11 predicted-head items, the head can still be outside the crop. The context image and `target_zone` catch that.

### 9.4 Context image and instructions

**Context image** (`<ID>_context.jpg`, not rated): 3 × 3 crop sides around the crop, downscaled to 1024 px. It shows a grey 3 × 3 grid with zone letters, and the rated crop is the yellow centre cell.

**Instructions:**
- The scale is the same as stage 2: sharp / soft (with blur type) / cant_judge ("unsure"), with the stage-2 reason codes plus `target_zone`.
- The sharp criterion is the stage-2 wording in absolute terms, because there is no REF.
- "Noise at high ISO is not blur."
- New: an explicit ban on scripts and computed measurements, because of the section 2.2 finding.

**ASSIGNMENT.csv:** three placeholder rater lists T1–T3. Each holds all 77 items in its own random order. Rename the codes before launch if needed.

### 9.5 Blinding

- IDs are 5 letters from `secrets`. They never contain a stage-1, stage-2 or perched ID, nor `TS` or `AD`.
- Item order and file write order come from a secrets-drawn seed, which is stored only in the key.
- JPEGs are written by PIL without EXIF; exiftool shows only File/JFIF/Composite groups.
- Every file and the folder share one mtime (1790000000).
- There are no subfolders, and no file names or burst numbers appear in the text files.

### 9.6 Key to pixel check

- All 77 rated images against fresh raw crops at the keyed rectangle: r min 0.9986, median 0.9997.
- 10 mismatched key rows: r max 0.162.

sha256 values:
- key: `7245990e…`;
- ASSIGNMENT: `d9129155…`;
- INSTRUCTIONS: `408ecc2f…`.

### 9.7 Planned analysis once rated (declared here, before any rating)

1. For the 57 REFs and the 20 controls, report the sharp share among judged items with a bootstrap CI.
2. Report the `cant_judge` share, and `not_in_crop` in particular, by centre rule.
3. The controls measure how often these raters call a known-sharp frame sharp in absolute terms.
4. Bursts whose REF is re-rated soft or unjudgeable are the "REF not sharp" set for a phase-B sensitivity re-run.
5. Adding ~10 soft controls before launch would also measure specificity. That was not requested, so it was not done. A rebuild would mint new IDs; this is fine because nothing has been rated.

## 10. What this means for phase B and perched C1

### 10.1 Phase B (stage-2 TS −2 vs TS +2 sharp share)

1. **The REF was a verified sharp frame in only 51 of 87 bursts.** In the other 36, raters compared frames against a REF that missed the head (28) or that nobody called sharp.
   - The rule "comparable to the REF, or clearly crisp in absolute terms" therefore became an absolute judgement in those bursts.
   - The rater notes confirm this ("frames judged in absolute terms").
2. **These bursts lean toward TS +2** (0.54 against 0.31, p 0.075, a lead). They are also the bursts with a low sharp share (section 8.4).
   - The published post hoc runs that drop REF-miss bursts moved the TS +2 − TS −2 difference from +0.026 to −0.096 to −0.138, all with CIs spanning about ±0.3 (FIELD-PARK1-ANALYSIS §8.8, `posthoc.txt`).
   - The phase-B contrast was inconclusive before and remains so. The REF problem adds a plausible arm-correlated nuisance, not a directional bias that can be corrected.
3. **The `es_rel` fallback should not be used to pick a "sharp" reference.** At the ISO where most of these bursts were shot, within-burst ranking by `es` is 0.62–0.65.
   - Any future REF should be a human-verified frame, or there should be no REF at all.

### 10.2 Perched C1 (stage-2 pre-t0 vs perched)

1. **C1's bracket 0.59–0.66 hinges on the REF-frame copies** (49 of 151 pre-t0 images).
   - The validator showed that REF copies chosen by a stage-1 sharp call are sharp 0.93 of the time, while es_rel fallbacks are sharp 0.50 of the time.
   - This audit agrees: unanchored calls on es_rel REF frames were sharp 8, soft 6, cant_judge 5.
2. **The re-rating will say whether the fallback REF frames were sharp.** That decides whether dropping them (0.591) or keeping them (0.664) is closer to the truth.
   - Until then, report t0−2 and t0−1 separately, as the validator recommends.
3. **Rater calibration differs between the two arms of C1.** The single-rater balanced accuracy is 0.77 in stage 2 against 0.80 perched, and κ is 0.52–0.53 on shared images in both. This fits the declared "different raters and protocol" caveat.

### 10.3 For any measure-based substitute (af_field, v2)

- An automatic sharp/soft label is usable as a proxy for the raters only at ISO ≤ 3200 and on perched frames, where the AUC is 0.83–0.91.
- On flight frames and at ISO > 3200 it is not a substitute for rating.

## 11. Reproduction

All commands are run with `export PYTHONDONTWRITEBYTECODE=1`. The `sharp_audit` scripts are run from `$MAGPIE_RAWS/park1-work/sharp_audit/`, and the harness from `<repo>/`.

| Output | Command |
|---|---|
| `join.txt`, `ratings_long.csv`, `frames_rated.csv` | `python3 join.py > join.txt` |
| `rater_tools.txt`, `rater_tools2.txt` | `python3 rater_tools.py > rater_tools.txt; python3 rater_tools2.py > rater_tools2.txt` |
| `eval_main.txt/.csv` | `python3 analysis-scripts/sharp2/field_ratings_eval.py --cols es,es_rel,box_es25,box_es40,box_es60,box_lapn --binary verdict=sharp --by phase --out-csv $S/eval_main.csv > $S/eval_main.txt` |
| `eval_all`, `eval_withinstr` | the same with `--set all` / `--set withinstr --cols es,es_rel` |
| `descriptives.txt`, `frames_rated_{perched,stage2}.csv` | `python3 descriptives.py > descriptives.txt` |
| `eval_main_perched.txt`, `eval_main_stage2.txt` | `field_ratings_eval.py --frames $S/frames_rated_<sub>.csv --cols es,es_rel --binary verdict=sharp --by ext` |
| `eval_main_strata.txt` | `frames_rated_strata.csv` (built by the inline snippet: `iso2` × `dist2` / `ext` / `phase` columns), then `field_ratings_eval.py --frames $S/frames_rated_strata.csv --cols es,es_rel --by iso_x_dist --by iso_x_ext --by iso_x_phase` |
| `scores_v2cands.csv` | `python3 analysis-scripts/sharp2/field_ratings_score.py --out $S/scores_v2cands.csv --cands '^old$\|^ratio_s2.0_g3$\|^ratio_s1.5_g3$\|^scale_a$\|^fitr_p1.0_r2.5_g4_q0.95$\|^sharp2$' -j 14` |
| `eval_v2cands_{main,all}.txt` | `field_ratings_eval.py --set <set> --scores $S/scores_v2cands.csv --cols es,old.box_es60,$W --flip $W`, where W = the four `.w` columns |
| `ref_audit.txt`, `ref_audit.csv` | `python3 ref_audit.py > ref_audit.txt` |
| `ref_anchor.txt` | `python3 ref_anchor.py > ref_anchor.txt` |
| `park_blind3/`, the key, `rerate_build.txt` | `python3 rerate_build.py > rerate_build.txt` (refuses to run again once the key exists) |
| `rerate_check.txt` | `python3 rerate_check.py > rerate_check.txt` |

Here `$S` = `$MAGPIE_RAWS/park1-work/sharp_audit`.

## 12. Limitations

- **Labels:**
  - Main-set labels are mostly from one rater per frame, with κ about 0.52.
  - The stage-2 labels depend on a geometric "head at box" rule, not on a verified head position in the measured box.
- **Stage-2 crops:** 37 % of the stage-2 crops exceed 1.15 MP and may have been downscaled for the rater. Downscaling hides blur, which would add label noise in stage 2 (FIELD-PARK1-PERCHED §4).
- **The ISO effect is not isolated:** ISO goes with light and time of day. It is shown within distance halves and without the extender, not within species or light.
- **Flight frames:** the flight-frame AUCs rest on 50–63 bursts per phase with wide CIs.
- **v2 candidates:** that comparison is a snapshot of work in progress, without paired tests.
- **Which REFs were sharp is unknown until `park_blind3/` is rated.**

## 13. Rebuild of the re-rating set with soft controls (2026-09-25)

The user chose to add soft controls so that the re-rating can measure specificity as well as sensitivity. `park_blind3/` had not been shown to any rater. It was rebuilt from scratch with `python3 rerate_build.py --rebuild`, which:
- deleted the 154 old JPEGs, `INSTRUCTIONS.md` and `ASSIGNMENT.csv` from `park_blind3/`;
- deleted the old key;
- minted new IDs.

**Items: 97.**
- 57 `max es_rel` REFs.
- 20 sharp controls, the same frames as before.
- 20 soft controls: frames that the stage-2 raters called soft as ordinary 1:1 images.
  - The call was unanimous among non-instrument raters.
  - The frames are at t0−2 … t0+2, are not among the 57, and come one per burst.
  - They were drawn with the public seed 20260925 to the same ISO quota as the sharp controls: ≤ 1600 3, 1601–3200 5, 3201–6399 2, ≥ 6400 10.
  - All soft controls are centred on their own stage-2 marked head target, using the same 1024 px crop recipe.

**Instructions and assignment:**
- `INSTRUCTIONS.md` keeps the rules: eye only, no scripts or measurements, sharp / soft / cant_judge (unsure).
- It now names the output files `ratings_T1.csv`, `ratings_T2.csv` and `ratings_T3.csv` and defines their columns: rater, order, id, rating, blur, reason, target_zone, notes.
- `ASSIGNMENT.csv` gives each of T1–T3 all 97 items, each list in its own random order. The Spearman r of item positions between raters lies between −0.18 and +0.06.

**Checks (`rerate_check.py` → `rerate_check.txt`): ALL CHECKS PASS.**
- The folder holds only the 194 JPEGs, `INSTRUCTIONS.md` and `ASSIGNMENT.csv`.
- No text leaks.
- One mtime for every file and the folder.
- exiftool shows only File/JFIF/Composite groups.
- Rated images are 1024 × 1044 (1.069 MP).
- Key-to-pixel r: min 0.9985 over all 97 items; mismatched rows r max 0.263.
- 0 IDs reused from the discarded build.
- sha256 values: key `a511fa2e…`, ASSIGNMENT `423c1a12…`, INSTRUCTIONS `cbadad82…`.

**Planned analysis, adding to section 9.7:** the soft controls give the raters' specificity in absolute terms. The REF sharp share is to be read against both control rates.

