# Sharpness v2: an absolute, noise-robust focus measure for the AF box

Date: 2026-09-25. Code: `analysis-scripts/fieldlib/sharp2.py` (new). Analysis scripts: `analysis-scripts/sharp2/`.
Caches and all raw outputs: `$MAGPIE_DATA/_sharp2_cache/` (called `$C` below).
`field/sharp.py`, `af_field.py` and the other listed files are unchanged.

## Bottom line

- **The new edge-width measure does not beat `es` on the user's own field ratings.** On
  `anchor2_joined.csv` (112 park1 frames rated sharp vs slight/soft, 90 bursts), the pre-declared
  sharp2 statistic `w_at25` reaches AUC 0.716 [0.620, 0.813]. The old `es` (sharp.py `box_es60`)
  reaches 0.828 [0.738, 0.905]. The paired difference is −0.112 [−0.217, −0.007]. No sharp2 statistic
  beats `es` overall or in any ISO band.
- **On the screen set with known focus error, sharp2 is the better measure**:
  - it stays invariant to noise and low contrast;
  - it is monotonic in |focus error| at every stress level;
  - its mixed-stress AUC is 0.929 [0.917, 0.941], against 0.824 [0.808, 0.841] for `es`.

  At clean, normal contrast the two are equivalent.
- **Useful result: the `es` threshold calibrated on the screen transfers to the field.** The cut is
  `es ≥ 0.187`: the Youden-optimal split between in-focus and out-of-focus on screen dev. Applied
  unchanged to anchor2, it gives:
  - sensitivity 0.81 [0.72, 0.90];
  - specificity 0.73 [0.59, 0.87];
  - balanced accuracy 0.77 [0.69, 0.86].

  The sharp2 width cut does not transfer: balanced accuracy 0.61 [0.52, 0.70].
- **Proposal:** keep `es` (box_es60) as the primary field sharpness score, with the absolute cut 0.187.
  Use sharp2 only where `es` is NaN (a low-contrast box, 1.5–5 % of field frames) and label those
  frames "thin-evidence". `analysis-scripts/fieldlib/sharp2.py rate()` implements this.

## 1. Data

**Screen ground-truth set.** Script: `analysis-scripts/sharp2/build_set.py`. Output: `$C/set.pkl`, with crops in `$C/crops/`.

Frame selection:
- af_field blind-validation frames of batches 4, 5, 6, 7 and 10–15, joined to the GT with `validate_screen.load` (analysis-scripts/fieldlib);
- single AF box, status and focus_state ok, AF overlap ≥ 0.25.

Error measure and labels:
- The error is taken at the box: `err = (z_focus − z_box)/(DOF/2)`.
- In focus means |err| ≤ 1 (≤ DOF/2). Out of focus means |err| > 2.

Sampling and split:
- Sampling is capped per takeoff per |err| bin.
- The split into dev and test is by takeoff (md5 parity).
- Batch 15 (in-camera JPEG) is its own group, jpg15.

| group / split | stills | takeoffs | in | out |
|---|---|---|---|---|
| cr3 dev | 3455 | 296 | 1583 | 909 |
| cr3 test | 2929 | 259 | 1382 | 703 |
| jpg15 dev | 333 | 41 | 212 | 40 |
| jpg15 test | 393 | 43 | 228 | 53 |

**Noise.** Script: `analysis-scripts/sharp2/noise_fields.py`. Outputs: `$C/noise_iso*.npy` and `$C/noise_tiles.csv`.

Method:
- Use smooth 256² tiles from park1 frames.
- Take the residual = tile − Gaussian blur (σ 8).
- Reject tiles whose std exceeds 1.2 × the MAD std.
- Park1 was shot with Fine Detail, sharpness 4 and NR Off, the same as the screen.

| ISO | tiles / frames | residual std (grey levels, median) |
|---|---|---|
| 1600 | 361 / 137 | 2.29 |
| 3200 | 344 / 125 | 2.70 |
| 6400 | 128 / 78 | 3.88 |
| 12800 | 106 / 65 | 5.70 |

How the noise is injected (`evalset.noisy`): the residual tiles are tiled with random flips, added to
the 8-bit crop, then rounded and clipped.

Limits of the noise model:
- The noise is added after JPEG processing and in-camera sharpening, so it is not re-sharpened.
- Its std depends on grey level: at ISO 12800 it is 4.6–6.5 across grey bins, and the model uses one pool per ISO.
- Lag-1 autocorrelation is 0.52–0.59, and tiling preserves it.
- The screen scene is one focal plane on a monitor, and there is ~3.1 camera px per monitor pixel.

**Stress levels** (level codes in all tables):

| code | meaning |
|---|---|
| 0 | clean |
| 3200 / 6400 / 12800 | clean plus park1 noise at that ISO |
| 100000 | contrast × 0.35 about the crop mean (a dark bird in shade) |
| 112800 | contrast × 0.35 plus ISO 12800 noise |
| 200000 | "clutter": outside the central half-width × half-height of the box (25 % of the area), the crop is replaced by a Gaussian σ 4 blur, so only part of the box stays sharp |
| 212800 | clutter plus ISO 12800 noise |

The clutter levels are defined in `evalpts.py stressed()`. They were added after anchor2 showed that
field boxes contain defocused background.

**Field ground truth (held out).** File: `$MAGPIE_RAWS/park1-work/anchor/anchor2_joined.csv`.
- The user's own ratings, answering: "is the bird inside the whole AF box sharp, any part counts".
- Scored as sharp (75) against slight + soft (37); motion and nobird are excluded.
- All scores were recomputed on the af_field AF box (`field/park1/frames.csv` mbox, `sharp.region` crop).
  Recomputed `es` matches the file exactly (median |diff| 0).
- Clusters for the bootstrap are park1 bursts.
- No blind-key files were opened. The agent-rater field test is void and is not reported.

## 2. Candidates and screen results

Evaluation code:
- `evalset.py` runs the candidates on the cached crops at each level.
- `metrics.py` and `pts_metrics.py` compute AUC (in vs out, NaN = least sharp) with a takeoff-cluster
  bootstrap, the in-focus width shift under noise, mixed-level AUC, within-takeoff AUC and the NaN share.
- `evalpts.py` dumps per-edge-point widths so that summary statistics can be compared offline (`stats.py`).

Candidates tried:

| round | candidates | result |
|---|---|---|
| 1 | old es25/40/60; ratio prototype (σ_s 1–2.5 × gate 3–5); adaptive σ_s; scale-space fit | es25 collapses under noise (AUC at ISO 12800: 0.598); es40 mixed-level 0.913 |
| 2 | erf edge-profile fit | clearly best |
| 3 | tangent averaging (TANG 4/6/8), detection scales (2,4) / (2,4,6), R 10/14, gate 3/4, R² 0.9/0.95, SP 0.7/1 | all within CI of each other; defaults kept: SP 1, scales (2,4), gate 4, R 14, TANG 6, R² ≥ 0.95 |

In round 1, the ratio prototype `ratio_s1.5_g3` reached 0.940 at level 0. `scale_a` reached 0.953
clean but only 0.724 at low contrast. Round-3 outputs: `$C/m_dev3_cr3.txt`.

**Summary statistic.** The median width works on the screen but fails in the field. The screen is
one plane, while field boxes contain defocused background. The statistic was therefore chosen among
tail statistics on screen dev only, by a rule written down before anchor2 was scored (`$C/choice_predeclared.txt`):
- highest mixk, the AUC with each still at one random level out of all eight;
- ties broken by clutter AUC, then by the NaN share.

Winner: `w_at25`, the width reached by the sharpest 0.25 box side of edge length.

Screen results, cr3, AUC in vs out [95 % CI over takeoffs]. Commands:
`python3 analysis-scripts/sharp2/pts_metrics.py $C/pts_all_v1.pkl $C/pts_dev_clut.pkl --split dev --group cr3 --boot 200 --old $C/ev_dev3.pkl $C/ev_dev_clut_old.pkl --calib`
(outputs `$C/m_pts_dev_cr3.txt`), and the same with `--split test` and `pts_test_clut.pkl` / `ev_test_old.pkl` (outputs `$C/m_pts_test_cr3.txt`).

| statistic | clean | ISO 12800 | low contr. + 12800 | clutter | mixk (all 8 levels) | NaN in focus, low contr. + 12800 |
|---|---|---|---|---|---|---|
| **dev** | | | | | | |
| sharp2 w_at25 | 0.947 [0.933, 0.957] | 0.946 | 0.939 | 0.922 [0.906, 0.935] | **0.929 [0.917, 0.941]** | 0.013 |
| sharp2 p10 | 0.954 | 0.950 | 0.936 | 0.919 | 0.927 [0.914, 0.941] | 0.007 |
| sharp2 at0.5 | 0.951 | 0.951 | 0.930 | 0.912 | 0.924 [0.911, 0.937] | 0.022 |
| sharp2 median w | 0.948 | 0.945 | 0.943 | 0.894 | 0.867 [0.850, 0.886] | 0.007 |
| es (box_es60) | 0.940 [0.929, 0.950] | 0.943 | 0.742 | 0.874 [0.858, 0.891] | 0.824 [0.808, 0.841] | 0.409 |
| es40 | 0.949 | 0.874 | 0.787 | 0.909 | 0.835 [0.814, 0.850] | 0.037 |
| **test** | | | | | | |
| sharp2 w_at25 | 0.941 [0.925, 0.955] | 0.937 | 0.933 | 0.908 [0.888, 0.923] | **0.912 [0.895, 0.926]** | — |
| es (box_es60) | 0.925 [0.909, 0.941] | 0.927 | 0.745 | 0.858 [0.838, 0.875] | 0.806 [0.788, 0.824] | — |

For the in-camera JPEG group (jpg15), `es` is better at clean contrast:
- test clean: es 0.989 vs w_at25 0.895;
- test mixk: 0.820 vs 0.841, which overlap.

Output: `$C/m_pts_test_jpg15.txt`.

**Calibration.** Median by GT |err| bin, screen dev cr3. Command:
`python3 analysis-scripts/sharp2/calib.py --split dev` (output `$C/calib_dev.txt`).

| level | 0–0.5 | 0.5–1 | 1–1.5 | 1.5–2 | 2–3 | 3–5 | >5 | monotonic |
|---|---|---|---|---|---|---|---|---|
| **w_at25 (px)** | | | | | | | | |
| clean | 1.87 | 2.05 | 2.17 | 2.83 | 4.43 | 7.20 | 12.2 | yes |
| ISO 12800 | 1.82 | 2.05 | 2.17 | 2.86 | 4.28 | 7.31 | 11.4 | yes |
| low contr. + 12800 | 1.91 | 2.15 | 2.35 | 2.96 | 4.21 | 6.66 | 10.3 | yes |
| clutter | 2.95 | 3.25 | 3.50 | 4.40 | 5.99 | 9.12 | 13.5 | yes |
| **es** | | | | | | | | |
| clean | 0.250 | 0.234 | 0.214 | 0.190 | 0.149 | 0.109 | 0.093 | yes |
| ISO 12800 | 0.252 | 0.234 | 0.217 | 0.196 | 0.171 | 0.157 | 0.161 | no |
| low contr. + 12800 | 0.245 | 0.234 | 0.222 | 0.209 | 0.198 | 0.181 | 0.172 | yes (NaN 33–98 %) |
| clutter | 0.188 | 0.174 | 0.136 | 0.117 | 0.096 | 0.080 | 0.078 | yes |

The bins hold 295, 265, 204, 163, 134, 82 and 32 takeoffs at level 0. What the table shows:
- `w_at25` in focus holds at 1.8–1.9 px through noise and low contrast.
- `es` compresses at high noise: out-of-focus boxes read 0.16 at ISO 12800, against 0.09 clean.
- `es` goes NaN on low-contrast boxes.
- Clutter hits both measures.

## 3. Held-out field test (anchor2, user ratings)

Command: `python3 analysis-scripts/sharp2/anchor_eval.py --scores-cache $C/anchor2_scores_v1.csv --boot 2000 --out-csv $C/anchor2_eval_v1.csv`
(output `$C/anchor2_eval_v1.txt`). Nothing was tuned on anchor2. The rule that chose the statistic
was fixed beforehand (§2). The other rows are shown for completeness and are not a basis for any choice.

AUC for sharp vs slight + soft, with a burst-cluster bootstrap of 2000 resamples:

| subset (n, sharp) | es | w_at25 (primary) | diff w_at25 − es | p10 | median w |
|---|---|---|---|---|---|
| all (112, 75) | 0.828 [0.738, 0.905] | 0.716 [0.620, 0.813] | **−0.112 [−0.217, −0.007]** | 0.696 | 0.567 |
| stratified rows only (90, 61) | 0.862 [0.774, 0.933] | 0.756 [0.650, 0.853] | −0.106 [−0.196, −0.019] | 0.757 | 0.624 |
| ISO ≤1600 (29, 20) | 0.894 | 0.811 | −0.083 [−0.326, +0.122] | 0.833 | 0.764 |
| ISO 1601–3200 (32, 21) | 0.771 | 0.697 | −0.074 [−0.286, +0.136] | 0.706 | 0.645 |
| ISO 3201–6399 (28, 16) | 0.870 | 0.766 | −0.104 [−0.361, +0.113] | 0.729 | 0.453 |
| ISO ≥6400 (23, 18) | 0.811 | 0.711 | −0.100 [−0.333, +0.119] | 0.678 | 0.433 |

Per ISO band, n is 23–32, so the minimum detectable AUC difference (80 % power) is about 0.3. The band rows cannot
separate the measures. The pooled rows can: `es` is better.

**Screen-calibrated thresholds carried to the field.** Command:
`python3 analysis-scripts/sharp2/thresh_transfer.py` (output `$C/thresh_transfer.txt`). The cuts come
from screen dev only; anchor2 is used only to test them.

| measure | screen cut (clean) [takeoff CI] | anchor2 sensitivity | anchor2 specificity | anchor2 balanced accuracy |
|---|---|---|---|---|
| es ≥ cut | 0.187 [0.175, 0.190] | 0.81 [0.72, 0.90] | 0.73 [0.59, 0.87] | **0.77 [0.69, 0.86]** |
| w_at25 ≤ cut | 3.27 px [2.76, 3.51] | 0.63 [0.51, 0.75] | 0.59 [0.44, 0.74] | 0.61 [0.52, 0.70] |

With the cut pooled over all stress levels, `es` gets 0.180 and balanced accuracy 0.77; `w_at25` gets
3.56 px and 0.60. For comparison, the cut 0.20 that the coordinator read off anchor2 itself (in-sample)
gives 0.74.

**Post-hoc observations (leads, not tested hypotheses).** Script: `anchor_explore.py`, output `$C/anchor2_explore.txt`.
- Among frames rated sharp, `es` is ISO-flat: medians 0.233, 0.233, 0.235 and 0.220 across the four
  bands. `w_at25` is not: 2.07 and 1.87 px at ISO ≤3200, 3.16 and 3.63 px above. The screen with
  injected noise shows no such shift (−0.5 % [−2.6, +1.0] at ISO 12800, test). So the field shift is
  not the noise itself. Two possible causes: high-ISO light conditions (motion, haze, lower subject
  contrast), or fit selection on real bird texture.
- The edge fit accepts only clean step edges (R² ≥ 0.95) and rejects 18–78 % of profiles in the field (median per rating × band).
  Fine feather texture, which `es` sees through its top-10 % gradient ratio, may be what the user
  judges as sharp.
- `es` has an edge for both the head crops (AUC 0.88 vs 0.76) and the body crops (0.74 vs 0.66).
  Among the anchor2 frames, the RF1.4× extender frames number only 15.

## 4. Field checks without labels

**Burst R52_6464–6484**, script `field_check.py --set park1 --from R52_6464 --to R52_6484`:
- sharp2 separates the soft run 6464–6472 from the sharp run 6473–6482. Median w is 11.5–22.8 vs 5.8–8.5; w_s10 is 9.5–30.7 vs 3.2–6.3.
- `es` did not separate this burst.
- This is one burst and was judged by eye, so it is a lead only.

**gdrive keepers** (`$C/fc_gdrive_v1.csv`), median sharp2 w by optics:

| optics | median w (px) |
|---|---|
| RF100-500 | 7.2 |
| RF100-500 + 1.4× | 9.6 |
| RF100-500 + 2× | 9.2 |
| RF70-200 | 7.5 |

On the screen, the in-focus median w is ~4. Field widths are therefore about twice the screen's, and a
width cut must come from a per-optics field reference.

**`es` by optics on all field frames.** Command: `python3 analysis-scripts/sharp2/field_es_dist.py`, output `$C/field_es_dist.txt`.

| set, optics | frames | es NaN | median | p95 | share ≥ 0.187 |
|---|---|---|---|---|---|
| park1, RF100-500 | 5959 | 1.5 % | 0.210 | 0.283 | 0.69 |
| park1, RF100-500 + 1.4× | 1419 | 2.2 % | 0.197 | 0.242 | 0.61 |
| gdrive, RF100-500 + 2× | 282 | 5.0 % | 0.174 | 0.263 | 0.38 |
| gdrive, RF70-200 | 79 | 0 % | 0.180 | 0.224 | 0.43 |

The gdrive frames are keepers, yet only 38 % of the +2× frames and 43 % of the RF70-200 frames pass
0.187. The screen cut is probably too strict for slower or longer optics. This is a lead: there are no
ratings on gdrive.

## 5. Rating proposal (`analysis-scripts/fieldlib/sharp2.py rate(o, es)`)

| verdict | condition | status |
|---|---|---|
| sharp | `es` ≥ ES_CUT (0.187) | cut calibrated on the screen; held-out field balanced accuracy 0.77 [0.69, 0.86] (RF100-500 ± 1.4×) |
| soft | `es` < ES_CUT | same |
| thin-evidence | `es` NaN (under 60 grey levels of local contrast), sharp2 `w_at25` exists; lean = sharp if `w_at25` ≤ 3.27 px | screen only |
| cannot-tell | both NaN (flat or empty box, fewer than 15 fit-able edge points) | — |

How the thin-evidence lean performs on the screen (`rule_eval.py`, outputs `$C/rule_{dev,test}_{cr3,jpg15}.txt`):
- On cr3 test, balanced accuracy at low contrast rises from 0.672 to 0.865 (+0.193 [+0.171, +0.217]).
  At low contrast + 12800 it rises by +0.101 [+0.082, +0.121].
- At the other levels the change is ≤ ±0.006.
- On jpg15 test the lean hurts: −0.090 [−0.168, −0.011] at low contrast + 12800. The width cut does not
  carry across processing pipelines.
- This is why those frames are labelled thin-evidence rather than sharp or soft.

What the screen can calibrate, and what needs the field:
- **The screen calibrates:**
  - the ranking and its invariance to noise, contrast and clutter;
  - the monotonic response to |focus error|;
  - the `es` cut, which transferred to RF100-500 ± 1.4× in park1.
- **The field is needed for:**
  - Per-optics cuts. Proposed, untested: scale ES_CUT by each optics' `es` p95 over many bursts
    relative to bare RF100-500 (0.283). This would give about 0.16 for +1.4× and 0.17 for +2×.
    Validating it needs rated frames per optics.
  - Any width cut, because widths scale with lens, aperture and extender.
  - Whether texture or edges match the user's judgement.

## 6. Limits

- anchor2 is small: 112 labelled frames in 90 bursts, and only 15 with the 1.4× extender. Per-band CIs
  are ±0.2 AUC, and one rater gave all the ratings.
- The screen is one focal plane at f/1.4 on a monitor, so field background clutter is only simulated
  (clutter stress). The injected noise is post-processing noise.
- The anchor2 `sel` = disagree rows (28) were picked where `es` and w disagreed. The stratified-only row
  is the unbiased one; it gives the same answer.
- sharp2 costs ~0.4–0.5 s per box under load (numpy). `es` is cheaper.
- anchor round 1 (`anchor_joined.csv`, head-only crops) was superseded by anchor2 and not scored.
